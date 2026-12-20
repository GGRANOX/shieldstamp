"""Create the lab's funding account and give it regtest coins from the miner (shielded, Orchard)."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shieldstamp.rpc import ZcashRPC  # noqa: E402

miner = ZcashRPC("http://127.0.0.1:18362")
lab = ZcashRPC("http://127.0.0.1:18332")
verifier = ZcashRPC("http://127.0.0.1:18342")

for r in (miner, lab):
    if not r.call("z_listaccounts"):
        r.call("z_getnewaccount")
maddr = miner.call("z_getaddressforaccount", 0, ["orchard"], 0)["address"]
laddr = lab.call("z_getaddressforaccount", 0, ["orchard"], 0)["address"]

for _ in range(60):
    if all(len(r.call("getpeerinfo")) >= 2 for r in (miner, lab, verifier)):
        break
    time.sleep(1)

miner.call("generate", 110)
op = miner.call("z_shieldcoinbase", "*", maddr, None, 100, None, "AllowLinkingAccountAddresses")
miner.wait_op(op["opid"])
miner.call("generate", 1)
time.sleep(2)
op = miner.call("z_sendmany", maddr, [{"address": laddr, "amount": 1, "memo": b"faucet: lab funding".hex()}],
                1, None, "FullPrivacy")
miner.wait_op(op)
miner.call("generate", 1)
time.sleep(3)
rows = lab.call("z_listunspent", 1, 9999999, False, [laddr])
print(f"lab funded: {sum(float(r['amount']) for r in rows):.8f} TAZ at height {lab.call('getblockcount')}")
print(f"verifier sees height {verifier.call('getblockcount')}")
