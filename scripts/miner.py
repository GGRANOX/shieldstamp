"""Local block producer for the regtest demo: one block every N seconds.

zcashd v6.20 can abort when a block arrives while its wallet is building an
Orchard transaction (wallet anchor race), so before each block the miner waits
until the lab wallet has no z_sendmany operation running. Testnet and mainnet
do not need this file.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shieldstamp.rpc import ZcashRPC  # noqa: E402

interval = float(sys.argv[1]) if len(sys.argv) > 1 else 5
miner = ZcashRPC("http://127.0.0.1:18362")
wallets = [ZcashRPC("http://127.0.0.1:18332")]


def busy():
    for w in wallets:
        try:
            if any(op["status"] in ("queued", "executing") for op in w.call("z_getoperationstatus")):
                return True
        except Exception:
            return True
    return False


while True:
    time.sleep(interval)
    quiet = 0
    while quiet < 3:
        quiet = 0 if busy() else quiet + 1
        time.sleep(0.15)
    miner.call("generate", 1)
    print(f"[miner {time.strftime('%H:%M:%S')}] block {miner.call('getblockcount')}", flush=True)
