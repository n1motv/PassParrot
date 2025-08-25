# src/PassParrot/secmem.py
from __future__ import annotations
from typing import Optional

def wipe_bytes(b: Optional[bytearray]):
    if not b: return
    for i in range(len(b)):
        b[i] = 0
    del b[:]

def wipe_str(s: Optional[str]):
    # Python strings are immutable; we can only drop references.
    return None
