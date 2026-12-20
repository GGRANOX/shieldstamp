"""Re-create tests/fixtures/regtest_stamp.json from a real stamp on the running regtest network."""

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shieldstamp import core, zcrypto  # noqa: E402
from shieldstamp.rpc import ZcashRPC  # noqa: E402

lab, ver = ZcashRPC("http://127.0.0.1:18332"), ZcashRPC("http://127.0.0.1:18342")
DOCS = {
    "thesis-draft-v3.md": "# Thesis draft v3\n\nAuthors: lab group 4\nMain result: WER 11.2% with 40% less compute.\n"
                          "Acknowledgements.",  # last line without newline on purpose
    "dataset.csv": "".join(f"{i},{i * i}\n" for i in range(1, 301)),
    "analysis.py": "print(42)\n",
}
with tempfile.TemporaryDirectory() as d:
    paths = []
    for name, text in DOCS.items():
        (Path(d) / name).write_text(text)
        paths.append(Path(d) / name)
    res = core.stamp(lab, paths)
time.sleep(2)
other_acct = lab.call("z_getnewaccount")["account"]
other_ua = lab.call("z_getaddressforaccount", other_acct, ["orchard"], 0)["address"]
src = lab.call("z_getaddressforaccount", 0, ["orchard"], 0)["address"]
op = lab.call("z_sendmany", src, [{"address": other_ua, "amount": 0, "memo": b"not a stamp".hex()}], 1, None, "FullPrivacy")
other_txid = lab.wait_op(op)["txid"]
while not lab.call("getrawtransaction", other_txid, 1).get("blockhash"):
    time.sleep(1)
time.sleep(3)  # let the verifier node receive the block
blk = ver.call("getblock", res.block_hash, 1)
r0 = res.receipts[0]
# the stamp account is the last-but-one account created
stamp_acct = other_acct - 1
ufvk = lab.call("z_exportviewingkey", lab.call("z_getaddressforaccount", stamp_acct, ["orchard"], 0)["address"])
assert zcrypto.uivk_from_ufvk(ufvk) == r0["disclosure"]["orchard_uivk"]
fx = {
    "docs": DOCS,
    "receipts": {r["document"]["name"]: r for r in res.receipts},
    "raw_tx": ver.call("getrawtransaction", res.txid, 0),
    "block": {"hash": res.block_hash, "height": blk["height"], "time": blk["time"], "tx": blk["tx"]},
    "other_txid": other_txid,
    "other_raw_tx": ver.call("getrawtransaction", other_txid, 0),
    "ufvk_stamp_account": ufvk,
    "uivk_other_account": zcrypto.uivk_from_ufvk(lab.call("z_exportviewingkey", other_ua)),
}
out = Path(__file__).resolve().parent.parent / "tests/fixtures/regtest_stamp.json"
out.write_text(json.dumps(fx, indent=1) + "\n")
print(f"wrote {out}: stamp {res.txid} in block {res.height}")
