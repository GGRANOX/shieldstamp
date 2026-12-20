"""Thin wrapper around the Rust `zs-crypto` binary (librustzcash + orchard)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


class CryptoError(RuntimeError):
    pass


def binary() -> str:
    env = os.environ.get("ZS_CRYPTO")
    if env:
        return env
    for p in (_ROOT / "zs-crypto/target/release/zs-crypto", _ROOT / "zs-crypto/target/debug/zs-crypto"):
        if p.exists():
            return str(p)
    found = shutil.which("zs-crypto")
    if found:
        return found
    raise CryptoError("zs-crypto binary not found: run `cargo build --release` in zs-crypto/")


def _run(*args: str, stdin: str | None = None) -> dict:
    proc = subprocess.run([binary(), *args], input=stdin, capture_output=True, text=True, timeout=120)
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise CryptoError(f"zs-crypto failed: {proc.stderr.strip() or proc.stdout.strip()}") from exc
    if not out.get("ok"):
        raise CryptoError(out.get("error", "unknown error"))
    return out


def uivk_from_ufvk(ufvk: str) -> str:
    return _run("uivk", "-", stdin=ufvk)["uivk"]


def txid(raw_hex: str) -> str:
    return _run("txid", "-", stdin=raw_hex)["txid"]


def decrypt(uivk: str, raw_hex: str) -> dict:
    """Returns {"txid", "orchard_actions", "decrypted": [{"action", "value_zat", "memo": bytes}], ...}."""
    out = _run("decrypt", uivk, "-", stdin=raw_hex)
    for d in out["decrypted"]:
        d["memo"] = bytes.fromhex(d.pop("memo_hex"))
    return out
