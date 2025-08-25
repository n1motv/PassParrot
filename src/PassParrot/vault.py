
from __future__ import annotations
import time
from typing import List, Dict
from .model import Entry
from .paths import vault_path, ensure_dirs
from pathlib import Path
from .crypto import read_vault, write_vault
from .security_audit import audit_vault
try:
    from zxcvbn import zxcvbn as zxc_analyze
except Exception:
    zxc_analyze = None

class Vault:
    def __init__(self, username: str, vault_name: str):
        self.username = username
        self.vault_name = vault_name
        self._entries: List[Entry] = []
        self.settings = {"auto_lock_minutes": 5, "clipboard_clear_seconds": 25}
        self._dirty = False
        self.path = vault_path(username, vault_name)
        
    def load(self, master_password: str, keyfile_bytes: bytes | None):
        """
        Charge le coffre depuis self.path en utilisant le format v2 (header+AEAD).
        Compat v1: tentative automatique de migration si ancien format JSON.
        """
        try:
            data = read_vault(Path(self.path), master_password, keyfile_bytes)
        except FileNotFoundError:
            # coffre inexistant → initialiser vide
            data = {"entries": [], "settings": {"auto_lock_minutes": 5, "clipboard_clear_seconds": 25}}
        self._from_dict(data)

    def save(self, master_password: str, keyfile_bytes: bytes | None):
        """
        Sauvegarde atomique au format v2. Crée backups si besoin avant (optionnel).
        """
        data = self._to_dict()   # suppose que tu as déjà ces helpers
        write_vault(Path(self.path), data, master_password, keyfile_bytes)

    def all(self) -> List[Entry]:
        return list(self._entries)

    def add(self, e: Entry):
        e.created_at = e.updated_at = time.time()
        self._entries.append(e); self._dirty = True

    def update(self, e: Entry) -> bool:
        e.updated_at = time.time()
        for i, cur in enumerate(self._entries):
            if cur.id == e.id:
                self._entries[i] = e; self._dirty = True; return True
        return False

    def delete(self, entry_id: str) -> bool:
        for i, cur in enumerate(self._entries):
            if cur.id == entry_id:
                self._entries.pop(i); self._dirty = True; return True
        return False

    def find(self, text: str) -> List[Entry]:
        t = (text or "").lower().strip()
        if not t: return self.all()
        out = []
        for e in self._entries:
            hay = " ".join([e.title, e.username, e.url, e.notes, " ".join(e.tags), e.full_name or "", e.email or "", e.phone or ""]).lower()
            if t in hay: out.append(e)
        return out

    def audit(self, *, online: bool = True, timeout: float = 2.5) -> Dict[str, any]:
        """
        Audit avancé conservant la compatibilité:
        - weak: [ids], reused: {seed:[...]} , scores: {id:0..4}
        + details, groups, meta
        """
        return audit_vault(self._entries, online=online, timeout=timeout)

    # ─────────────────────────────────────
    # (Dé)sérialisation
    # ─────────────────────────────────────
    def _to_dict(self) -> Dict[str, any]:
        return {
            "entries": [e.to_dict() for e in self._entries],
            "settings": dict(self.settings),
        }

    def _from_dict(self, data: Dict[str, any]):
        self._entries = []
        for raw in data.get("entries", []):
            try:
                e = Entry.from_dict(raw)
                self._entries.append(e)
            except Exception:
                # on ignore une entrée corrompue plutôt que planter
                pass
        self.settings = dict(data.get("settings", self.settings))

