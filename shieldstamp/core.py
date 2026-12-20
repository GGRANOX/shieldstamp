"""Stamping and verification logic.

stamp():  hash files -> salted Merkle tree -> one shielded Orchard transaction whose
          encrypted memo holds the root -> one receipt per file.
verify(): file + receipt + the verifier's OWN node -> a list of checks, all of which
          must pass. Nothing in the receipt is trusted without being checked against
          the chain or recomputed locally.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import memo as M
from . import merkle, zcrypto

RECEIPT_FORMAT = "shieldstamp-receipt/2"
EXCERPT_FORMAT = "shieldstamp-excerpt/1"


def file_sha256(path: Path) -> bytes:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.digest()


def utc(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


# ----------------------------------------------------------------------------- stamping


@dataclass
class StampResult:
    txid: str
    block_hash: str
    height: int
    block_time: int
    root: bytes
    receipts: list[dict] = field(default_factory=list)


def stamp(rpc, files: list[Path], from_account: int = 0, confirmations: int = 1, wait: float = 900,
          network: str = "regtest", on_event=lambda *a, **k: None) -> StampResult:
    """Timestamp `files` in one shielded transaction from the wallet behind `rpc`."""
    docs = []
    for p in files:
        data = p.read_bytes()
        seed = os.urandom(32)
        lines_root, lines, _ = merkle.lines_tree(data, seed)
        docs.append({"name": p.name, "size": len(data), "sha256": hashlib.sha256(data).digest(),
                     "salt": os.urandom(32), "line_seed": seed, "lines_root": lines_root, "lines": len(lines)})
    # The document leaf commits to the root over its salted lines (which covers every byte).
    leaves = [merkle.leaf_hash(d["salt"], d["lines_root"]) for d in docs]
    root, paths = merkle.build(leaves)
    on_event("hashed", docs=docs, root=root)

    # A fresh account per stamp: its viewing key opens this one note and nothing else.
    account = rpc.call("z_getnewaccount")["account"]
    stamp_addr = rpc.call("z_getaddressforaccount", account, ["orchard"], 0)["address"]
    ufvk = rpc.call("z_exportviewingkey", stamp_addr)
    uivk = zcrypto.uivk_from_ufvk(ufvk)
    src = rpc.call("z_getaddressforaccount", from_account, ["orchard"], 0)["address"]
    on_event("account", account=account, address=stamp_addr, uivk=uivk)

    memo_bytes = M.encode(root, len(docs))
    # FullPrivacy: Orchard -> Orchard only. No transparent parts, nothing readable on chain.
    opid = rpc.call("z_sendmany", src, [{"address": stamp_addr, "amount": 0, "memo": memo_bytes.hex()}],
                    1, None, "FullPrivacy")
    txid = rpc.wait_op(opid)["txid"]
    on_event("sent", txid=txid, memo=memo_bytes)

    deadline = time.time() + wait
    while True:
        info = rpc.call("getrawtransaction", txid, 1)
        if info.get("blockhash") and int(info.get("confirmations", 0)) >= confirmations:
            break
        if time.time() > deadline:
            raise TimeoutError(f"{txid} not confirmed after {wait} s")
        time.sleep(1)
    header = rpc.call("getblockheader", info["blockhash"])
    res = StampResult(txid, info["blockhash"], int(header["height"]), int(header["time"]), root)
    on_event("mined", height=res.height, block_time=res.block_time, block_hash=res.block_hash)

    for d, path in zip(docs, paths):
        res.receipts.append({
            "format": RECEIPT_FORMAT,
            "network": network,
            "document": {"name": d["name"], "size": d["size"], "sha256": d["sha256"].hex(), "lines": d["lines"]},
            "commitment": {"salt": d["salt"].hex(), "line_seed": d["line_seed"].hex(),
                           "lines_root": d["lines_root"].hex(), "merkle_path": path, "root": root.hex(),
                           "batch_size": len(docs)},
            "anchor": {"txid": txid, "block_hash": res.block_hash, "height": res.height,
                       "block_time": res.block_time},
            "disclosure": {"orchard_uivk": uivk},
        })
    return res


# ----------------------------------------------------------------------------- verifying


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


@dataclass
class Verdict:
    checks: list[Check]
    receipt: dict

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)


def _fetch_raw(rpc, txid: str, block_hash: str) -> str:
    try:
        return rpc.call("getrawtransaction", txid, 0)
    except Exception:
        # Nodes without txindex: read the transaction from the claimed block instead.
        block = rpc.call("getblock", block_hash, 2)
        for tx in block.get("tx", []):
            if isinstance(tx, dict) and tx.get("txid") == txid and tx.get("hex"):
                return tx["hex"]
        raise


def _chain_checks(rpc, add, receipt: dict, root: bytes, min_confirmations: int,
                  deadline_time: int | None, deadline_height: int | None) -> None:
    """Checks 3-5 (+ deadlines): shared by full-file and excerpt verification."""
    anc = receipt["anchor"]
    # 3. The transaction bytes come from the verifier's own node; txid is recomputed (ZIP-244).
    try:
        raw = _fetch_raw(rpc, anc["txid"], anc["block_hash"])
    except Exception as exc:
        add("transaction on chain", False, f"{anc['txid'][:16]}… not found: {exc}")
        return
    try:
        dec = zcrypto.decrypt(receipt["disclosure"]["orchard_uivk"], raw)
    except zcrypto.CryptoError as exc:
        add("transaction on chain", False, f"cannot parse or decrypt: {exc}")
        return
    if dec.get("network") != receipt.get("network"):
        add("network", False, f"key is for {dec.get('network')}, receipt says {receipt.get('network')}")
    add("transaction on chain", dec["txid"] == anc["txid"],
        f"txid {dec['txid'][:16]}… recomputed from raw bytes (v5, {dec['orchard_actions']} Orchard actions)")

    # 4. The transaction is in the claimed block, and that block is in the best chain.
    block = rpc.call("getblock", anc["block_hash"], 1)
    in_block = anc["txid"] in block["tx"]
    best = rpc.call("getblockhash", int(block["height"])) == anc["block_hash"]
    conf = int(block.get("confirmations", 0))
    height, btime = int(block["height"]), int(block["time"])
    same = height == int(anc["height"]) and btime == int(anc["block_time"])
    add("mined in block", in_block and best and conf >= min_confirmations and same,
        f"block {height} at {utc(btime)}, {conf} confirmation{'s' if conf != 1 else ''}"
        + ("" if in_block else ", tx NOT in this block") + ("" if best else ", block NOT in best chain")
        + ("" if same else ", receipt height/time wrong"))

    # 5. The disclosed key opens a note in that transaction whose memo commits to the root.
    found = None
    for d in dec["decrypted"]:
        parsed = M.decode(d["memo"])
        if parsed:
            found = (d, parsed)
            if parsed[0] == root:
                break
    if not found:
        add("encrypted memo", False, "the disclosed viewing key opens no ShieldStamp note in this transaction")
    else:
        d, (mroot, count) = found
        add("encrypted memo", mroot == root,
            f"Orchard action {d['action']} decrypts to SHIELDSTAMP1 {mroot.hex()[:16]}… (batch of {count})"
            + ("" if mroot == root else ", root does NOT match"))

    if deadline_time is not None:
        add("before deadline", btime <= deadline_time, f"block time {utc(btime)} vs deadline {utc(deadline_time)}")
    if deadline_height is not None:
        add("before deadline height", height <= deadline_height, f"block {height} vs deadline block {deadline_height}")


def _batch_root(add, com: dict, lines_root: bytes) -> bytes | None:
    try:
        root = merkle.root_from_path(merkle.leaf_hash(bytes.fromhex(com["salt"]), lines_root), com["merkle_path"])
    except (ValueError, KeyError) as exc:
        add("merkle path", False, f"invalid: {exc}")
        return None
    add("merkle path", root.hex() == com.get("root"),
        f"salted leaf -> root {root.hex()[:16]}… ({len(com['merkle_path'])} steps)"
        + ("" if root.hex() == com.get("root") else ", does NOT match the receipt root"))
    return root


def verify(rpc, path: Path, receipt: dict, min_confirmations: int = 1,
           deadline_time: int | None = None, deadline_height: int | None = None) -> Verdict:
    checks: list[Check] = []

    def add(name, ok, detail):
        checks.append(Check(name, bool(ok), detail))
        return ok

    if receipt.get("format") != RECEIPT_FORMAT:
        add("receipt format", False, f"unknown format {receipt.get('format')!r}")
        return Verdict(checks, receipt)
    doc, com = receipt["document"], receipt["commitment"]

    # 1. The file is the one that was stamped: every line, recomputed with the line salts.
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    try:
        lines_root, lines, _ = merkle.lines_tree(data, bytes.fromhex(com["line_seed"]))
    except (ValueError, KeyError) as exc:
        add("document hash", False, f"invalid receipt: {exc}")
        return Verdict(checks, receipt)
    same = digest == doc["sha256"] and lines_root.hex() == com.get("lines_root")
    add("document hash", same, f"sha256 {digest[:16]}…, {len(lines)} salted lines "
        + ("match the receipt" if same else f"do NOT match (receipt sha256 {doc['sha256'][:16]}…)"))

    # 2. Its salted leaf is in the committed Merkle tree (recomputed here, receipt root not trusted).
    root = _batch_root(add, com, lines_root)
    if root is None:
        return Verdict(checks, receipt)
    _chain_checks(rpc, add, receipt, root, min_confirmations, deadline_time, deadline_height)
    return Verdict(checks, receipt)


# ----------------------------------------------------------------------------- excerpts


def make_excerpt(path: Path, receipt: dict, line_numbers: list[int]) -> dict:
    """Disclose chosen lines (1-based) of a stamped file. Hidden lines stay hidden: the excerpt
    carries only the chosen lines' own salts, never the document's line seed or its hash."""
    com = receipt["commitment"]
    data = path.read_bytes()
    seed = bytes.fromhex(com["line_seed"])
    lines_root, lines, paths = merkle.lines_tree(data, seed)
    if lines_root.hex() != com["lines_root"]:
        raise ValueError("this file is not the one in the receipt")
    out = []
    for n in sorted(set(line_numbers)):
        if not 1 <= n <= len(lines):
            raise ValueError(f"line {n} out of range 1..{len(lines)}")
        i = n - 1
        out.append({"line": n, "text": lines[i].decode("utf-8", "replace"), "bytes_hex": lines[i].hex(),
                    "salt": merkle.line_salt(seed, i).hex(), "path": paths[i]})
    return {
        "format": EXCERPT_FORMAT,
        "network": receipt["network"],
        "document": {"name": receipt["document"]["name"], "lines": len(lines)},
        "disclosed": out,
        "commitment": {"salt": com["salt"], "merkle_path": com["merkle_path"], "root": com["root"],
                       "batch_size": com["batch_size"]},
        "anchor": receipt["anchor"],
        "disclosure": receipt["disclosure"],
    }


def verify_excerpt(rpc, excerpt: dict, min_confirmations: int = 1,
                   deadline_time: int | None = None, deadline_height: int | None = None) -> Verdict:
    checks: list[Check] = []

    def add(name, ok, detail):
        checks.append(Check(name, bool(ok), detail))
        return ok

    if excerpt.get("format") != EXCERPT_FORMAT or not excerpt.get("disclosed"):
        add("excerpt format", False, f"unknown format {excerpt.get('format')!r} or no lines")
        return Verdict(checks, excerpt)
    total = int(excerpt["document"]["lines"])
    roots = set()
    try:
        for d in excerpt["disclosed"]:
            i = int(d["line"]) - 1
            leaf = merkle.line_leaf(bytes.fromhex(d["salt"]), i, bytes.fromhex(d["bytes_hex"]))
            # The path length and shape pin the line's position in a tree of `total` lines.
            ok_pos = 0 <= i < total and _path_matches_index(d["path"], i, total)
            roots.add(merkle.root_from_path(leaf, d["path"]).hex() if ok_pos else "bad-position")
    except (ValueError, KeyError) as exc:
        add("disclosed lines", False, f"invalid: {exc}")
        return Verdict(checks, excerpt)
    lines_ok = len(roots) == 1 and "bad-position" not in roots
    shown = ", ".join(str(d["line"]) for d in excerpt["disclosed"])
    add("disclosed lines", lines_ok, f"line {shown} of {total} -> lines root "
        + (f"{next(iter(roots))[:16]}…" if lines_ok else "INCONSISTENT"))
    if not lines_ok:
        return Verdict(checks, excerpt)
    root = _batch_root(add, excerpt["commitment"], bytes.fromhex(next(iter(roots))))
    if root is None:
        return Verdict(checks, excerpt)
    _chain_checks(rpc, add, excerpt, root, min_confirmations, deadline_time, deadline_height)
    return Verdict(checks, excerpt)


def _path_matches_index(path: list[dict], index: int, total: int) -> bool:
    """Recompute which sides a leaf at `index` in a tree of `total` leaves must see (odd nodes carry up)."""
    expected, i, n = [], index, total
    while n > 1:
        if i % 2 == 0:
            if i + 1 < n:
                expected.append("R")
        else:
            expected.append("L")
        i, n = i // 2, (n + 1) // 2
    return [s.get("side") for s in path] == expected
