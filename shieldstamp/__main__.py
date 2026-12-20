"""ShieldStamp command line.

  stamp   FILE... [--out DIR]               timestamp files privately (lab wallet node)
  verify  FILE RECEIPT [--deadline ISO]     check a receipt against YOUR OWN node
  excerpt FILE RECEIPT --lines 3,5-6         disclose chosen lines only (others stay hidden)
  verify-excerpt EXCERPT [--deadline ISO]   check an excerpt against YOUR OWN node
  inspect TXID                              what a chain observer sees (no keys)

Node: --rpc URL, or SS_RPC_URL / SS_RPC_USER / SS_RPC_PASSWORD.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import core, zcrypto
from .rpc import ZcashRPC

LAB = "http://127.0.0.1:18332"
VERIFIER = "http://127.0.0.1:18342"


def rpc_from(args, default):
    import os

    return ZcashRPC(args.rpc or os.environ.get("SS_RPC_URL", default),
                    os.environ.get("SS_RPC_USER", "stamp"), os.environ.get("SS_RPC_PASSWORD", "regtest-only"))


def cmd_stamp(args) -> int:
    rpc = rpc_from(args, LAB)
    files = [Path(f) for f in args.files]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    def ev(kind, **kw):
        if kind == "hashed":
            for d in kw["docs"]:
                print(f"  hashed  {d['name']:<28} sha256 {d['sha256'].hex()[:16]}…  salt {d['salt'].hex()[:8]}…")
            print(f"  merkle root {kw['root'].hex()}")
        elif kind == "account":
            print(f"  fresh Orchard account #{kw['account']}  {kw['address'][:30]}…")
        elif kind == "sent":
            print(f"  sent shielded tx {kw['txid']}")
            print(f"  encrypted memo: {kw['memo'].decode()}")
            print("  waiting for a block…", flush=True)
        elif kind == "mined":
            print(f"  mined in block {kw['height']} at {core.utc(kw['block_time'])}")

    print(f"STAMP {len(files)} file(s) in one shielded transaction")
    res = core.stamp(rpc, files, from_account=args.from_account, confirmations=args.confirmations,
                     network=args.network, on_event=ev)
    for r in res.receipts:
        p = out / f"{r['document']['name']}.shieldstamp.json"
        p.write_text(json.dumps(r, indent=2) + "\n")
        print(f"  receipt {p}")
    return 0


def parse_deadline(s: str | None) -> int | None:
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def cmd_verify(args) -> int:
    rpc = rpc_from(args, VERIFIER)
    receipt = json.loads(Path(args.receipt).read_text())
    print(f"VERIFY {args.file} with {Path(args.receipt).name} on my own node")
    v = core.verify(rpc, Path(args.file), receipt, min_confirmations=args.min_confirmations,
                    deadline_time=parse_deadline(args.deadline), deadline_height=args.deadline_height)
    for c in v.checks:
        print(f"  {'✓' if c.ok else '✗'} {c.name:<22} {c.detail}")
    if v.ok:
        a = receipt["anchor"]
        print(f"VERIFIED: {receipt['document']['name']} existed no later than block {a['height']} "
              f"({core.utc(a['block_time'])})")
        return 0
    print("NOT VERIFIED")
    return 1


def parse_lines(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


def cmd_excerpt(args) -> int:
    receipt = json.loads(Path(args.receipt).read_text())
    ex = core.make_excerpt(Path(args.file), receipt, parse_lines(args.lines))
    out = Path(args.out or f"{receipt['document']['name']}.excerpt.json")
    out.write_text(json.dumps(ex, indent=2) + "\n")
    hidden = ex["document"]["lines"] - len(ex["disclosed"])
    print(f"EXCERPT of {receipt['document']['name']}: {len(ex['disclosed'])} line(s) disclosed, {hidden} hidden")
    for d in ex["disclosed"]:
        print(f"  line {d['line']}: {d['text'].rstrip()}")
    print(f"  wrote {out} (no document hash, no line seed, no other line)")
    return 0


def cmd_verify_excerpt(args) -> int:
    rpc = rpc_from(args, VERIFIER)
    ex = json.loads(Path(args.excerpt).read_text())
    print(f"VERIFY EXCERPT {Path(args.excerpt).name} on my own node")
    v = core.verify_excerpt(rpc, ex, min_confirmations=args.min_confirmations,
                            deadline_time=parse_deadline(args.deadline), deadline_height=args.deadline_height)
    for c in v.checks:
        print(f"  {'✓' if c.ok else '✗'} {c.name:<22} {c.detail}")
    if v.ok:
        a, n = ex["anchor"], ex["document"]["lines"]
        for d in ex["disclosed"]:
            print(f"  \u201c{d['text'].rstrip()}\u201d")
        print(f"VERIFIED: line(s) {', '.join(str(d['line']) for d in ex['disclosed'])} of {ex['document']['name']} "
              f"existed no later than block {a['height']} ({core.utc(a['block_time'])}); "
              f"{n - len(ex['disclosed'])} other lines stay hidden")
        return 0
    print("NOT VERIFIED")
    return 1


def cmd_inspect(args) -> int:
    rpc = rpc_from(args, VERIFIER)
    info = rpc.call("getrawtransaction", args.txid, 1)
    o = info.get("orchard", {})
    print(f"PUBLIC VIEW of {args.txid} (what anyone on the network sees)")
    print(f"  block {info.get('height')}, version {info.get('version')}, size {info.get('size')} bytes")
    print(f"  transparent inputs {len(info.get('vin', []))}, outputs {len(info.get('vout', []))}")
    print(f"  sapling spends {len(info.get('vShieldedSpend', []))}, outputs {len(info.get('vShieldedOutput', []))}")
    acts = o.get("actions", [])
    print(f"  orchard actions {len(acts)}, value balance {o.get('valueBalance')} (= the fee)")
    if acts:
        print(f"  action 0 encCiphertext {acts[0].get('encCiphertext', '')[:48]}… (580 bytes, unreadable)")
    print("  sender, receiver, amounts and memos: not visible")
    if args.key:
        dec = zcrypto.decrypt(args.key, rpc.call("getrawtransaction", args.txid, 0))
        print(f"  trial decryption with the given key: {len(dec['decrypted'])} note(s) open")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="shieldstamp", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rpc", help="zcashd JSON-RPC URL")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stamp")
    s.add_argument("files", nargs="+")
    s.add_argument("--out", default="receipts")
    s.add_argument("--from-account", type=int, default=0)
    s.add_argument("--confirmations", type=int, default=1)
    s.add_argument("--network", default="regtest", choices=["regtest", "test", "main"])
    v = sub.add_parser("verify")
    v.add_argument("file")
    v.add_argument("receipt")
    v.add_argument("--min-confirmations", type=int, default=1)
    v.add_argument("--deadline", help="ISO time, e.g. 2026-12-20T18:59:00Z: block time must not be later")
    v.add_argument("--deadline-height", type=int)
    e = sub.add_parser("excerpt")
    e.add_argument("file")
    e.add_argument("receipt")
    e.add_argument("--lines", required=True, help="1-based, e.g. 3 or 3,5-6")
    e.add_argument("--out")
    ve = sub.add_parser("verify-excerpt")
    ve.add_argument("excerpt")
    ve.add_argument("--min-confirmations", type=int, default=1)
    ve.add_argument("--deadline")
    ve.add_argument("--deadline-height", type=int)
    i = sub.add_parser("inspect")
    i.add_argument("txid")
    i.add_argument("--key", help="optional UIVK to try (shows how many notes it opens)")
    args = ap.parse_args(argv)
    return {"stamp": cmd_stamp, "verify": cmd_verify, "excerpt": cmd_excerpt,
            "verify-excerpt": cmd_verify_excerpt, "inspect": cmd_inspect}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
