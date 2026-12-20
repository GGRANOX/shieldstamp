"""The on-chain message: an encrypted Orchard memo that commits to a Merkle root."""

from __future__ import annotations

import re

PREFIX = "SHIELDSTAMP1"
_RE = re.compile(r"^SHIELDSTAMP1 ([0-9a-f]{64}) ([1-9][0-9]{0,5})$")


def encode(root: bytes, count: int) -> bytes:
    return f"{PREFIX} {root.hex()} {count}".encode()


def decode(memo: bytes) -> tuple[bytes, int] | None:
    """Parse a 512-byte memo (zero padded). Returns (root, count) or None."""
    text = memo.rstrip(b"\x00")
    try:
        m = _RE.match(text.decode("ascii"))
    except UnicodeDecodeError:
        return None
    if not m:
        return None
    return bytes.fromhex(m.group(1)), int(m.group(2))
