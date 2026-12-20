"""Minimal JSON-RPC client for zcashd (regtest, testnet or mainnet)."""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
from decimal import Decimal


class RPCError(RuntimeError):
    pass


class ZcashRPC:
    def __init__(self, url: str, user: str = "stamp", password: str = "regtest-only", timeout: float = 120):
        self.url = url
        self.auth = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.timeout = timeout
        # Local RPC must never go through an HTTP proxy.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, method: str, *params, retries: int = 30):
        """JSON-RPC call; waits for the node to come back if it is restarting."""
        for attempt in range(retries):
            try:
                return self._call(method, *params)
            except (ConnectionError, urllib.error.URLError) as exc:
                if isinstance(exc, urllib.error.HTTPError) or attempt == retries - 1:
                    raise
                time.sleep(2)

    def _call(self, method: str, *params):
        body = json.dumps({"jsonrpc": "1.0", "id": "ss", "method": method, "params": list(params)}).encode()
        req = urllib.request.Request(
            self.url, data=body, headers={"Authorization": f"Basic {self.auth}", "Content-Type": "text/plain"}
        )
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read(), parse_float=Decimal)
        except urllib.error.HTTPError as exc:  # zcashd returns 500 with a JSON error body
            data = json.loads(exc.read(), parse_float=Decimal)
        if data.get("error"):
            raise RPCError(f"{method}: {data['error'].get('message')}")
        return data["result"]

    def wait_op(self, opid: str, wait: float = 180) -> dict:
        deadline = time.time() + wait
        while time.time() < deadline:
            res = self.call("z_getoperationresult", [opid])
            if res:
                r = res[0]
                if r["status"] == "success":
                    return r["result"]
                raise RPCError(f"operation failed: {r.get('error', {}).get('message')}")
            time.sleep(0.5)
        raise RPCError("operation timed out")


def from_env(default_url: str) -> ZcashRPC:
    import os

    return ZcashRPC(
        os.environ.get("SS_RPC_URL", default_url),
        os.environ.get("SS_RPC_USER", "stamp"),
        os.environ.get("SS_RPC_PASSWORD", "regtest-only"),
    )
