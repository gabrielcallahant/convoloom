from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Iterable


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8", errors="replace"))


_WS = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    return _WS.sub(" ", (text or "").strip().lower())


def content_fingerprint(parts: Iterable[str]) -> str:
    joined = "\n".join(normalize_text(p) for p in parts)
    return sha256_text(joined)


def simhash64(text: str) -> int:
    """64-bit SimHash over character 3-grams (CJK + Latin)."""
    t = normalize_text(text)
    if not t:
        return 0
    grams = [t[i : i + 3] for i in range(max(1, len(t) - 2))]
    if not grams:
        grams = [t]
    vec = [0] * 64
    for g in grams:
        hv = int(hashlib.md5(g.encode("utf-8")).hexdigest(), 16)
        for bit in range(64):
            if hv & (1 << bit):
                vec[bit] += 1
            else:
                vec[bit] -= 1
    out = 0
    for bit, v in enumerate(vec):
        if v >= 0:
            out |= 1 << bit
    return out


def hamming64(a: int, b: int) -> int:
    return (a ^ b).bit_count()
