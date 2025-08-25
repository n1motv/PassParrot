# src/PassParrot/auth.py
from __future__ import annotations
import pathlib
from dataclasses import dataclass
from typing import Optional
from .registry import verify_user, create_user, list_users, get_theme, set_theme
from .secmem import wipe_str

@dataclass
class Session:
    username: str
    master_password: str
    keyfile_bytes: bytes

    def logout(self):
        wipe_str(self.master_password)
        self.master_password = ""
        self.keyfile_bytes = b""

def read_keyfile(path: pathlib.Path) -> bytes:
    return path.read_bytes()

__all__ = ["Session","verify_user","create_user","list_users","get_theme","set_theme","read_keyfile"]
