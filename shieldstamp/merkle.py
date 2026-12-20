"""Salted Merkle tree over document hashes.

Every document gets its own random 32-byte salt, so the Merkle path given to a
verifier reveals nothing about the other documents in the same batch (their
leaves look like random 32-byte strings).
"""

from __future__ import annotations

import hashlib

LEAF_TAG = b"shieldstamp/leaf/v1"
NODE_TAG = b"shieldstamp/node/v1"


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def leaf_hash(salt: bytes, doc_sha256: bytes) -> bytes:
    if len(salt) != 32 or len(doc_sha256) != 32:
        raise ValueError("salt and document hash must be 32 bytes")
    return sha256(LEAF_TAG + salt + doc_sha256)


def node_hash(left: bytes, right: bytes) -> bytes:
    return sha256(NODE_TAG + left + right)


def build(leaves: list[bytes]) -> tuple[bytes, list[list[dict]]]:
    """Return (root, paths). paths[i] is a list of {"side": "L"|"R", "hash": hex} from leaf i up."""
    if not leaves:
        raise ValueError("need at least one leaf")
    paths: list[list[dict]] = [[] for _ in leaves]
    level = list(leaves)
    members = [[i] for i in range(len(leaves))]  # which original leaves sit under each node
    while len(level) > 1:
        nxt, nxt_members = [], []
        for j in range(0, len(level), 2):
            if j + 1 == len(level):  # odd node is carried up unchanged
                nxt.append(level[j])
                nxt_members.append(members[j])
                continue
            left, right = level[j], level[j + 1]
            for i in members[j]:
                paths[i].append({"side": "R", "hash": right.hex()})
            for i in members[j + 1]:
                paths[i].append({"side": "L", "hash": left.hex()})
            nxt.append(node_hash(left, right))
            nxt_members.append(members[j] + members[j + 1])
        level, members = nxt, nxt_members
    return level[0], paths


def root_from_path(leaf: bytes, path: list[dict]) -> bytes:
    h = leaf
    for step in path:
        sib = bytes.fromhex(step["hash"])
        if len(sib) != 32:
            raise ValueError("bad sibling hash")
        if step["side"] == "R":
            h = node_hash(h, sib)
        elif step["side"] == "L":
            h = node_hash(sib, h)
        else:
            raise ValueError("bad side")
    return h


# ----------------------------------------------------------------------------- line-level tree
# A document's leaf commits to the Merkle root over its lines, so ONE line can later be
# disclosed with a proof while every other line stays hidden. Each line has its own salt,
# derived from a per-document secret seed that never leaves the full receipt.

import hmac  # noqa: E402

LINE_TAG = b"shieldstamp/line/v1"


def split_lines(data: bytes) -> list[bytes]:
    """Lines including their trailing newline; the last line may have none. Empty file -> one empty line."""
    lines = data.splitlines(keepends=True)
    return lines or [b""]


def line_salt(seed: bytes, index: int) -> bytes:
    return hmac.new(seed, b"line" + index.to_bytes(8, "big"), "sha256").digest()


def line_leaf(salt: bytes, index: int, line: bytes) -> bytes:
    if len(salt) != 32:
        raise ValueError("line salt must be 32 bytes")
    return sha256(LINE_TAG + salt + index.to_bytes(8, "big") + sha256(line))


def lines_tree(data: bytes, seed: bytes) -> tuple[bytes, list[bytes], list[list[dict]]]:
    """Return (lines_root, lines, paths) for a document."""
    lines = split_lines(data)
    leaves = [line_leaf(line_salt(seed, i), i, ln) for i, ln in enumerate(lines)]
    root, paths = build(leaves)
    return root, lines, paths
