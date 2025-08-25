# src/PassParrot/storage.py
from __future__ import annotations
import json, pathlib, time, os
from typing import Dict, Any
from base64 import b64encode, b64decode
from .crypto import new_kdf_params, KdfParams, kdf_key, encrypt_json, decrypt_json
from .registry import user_vault_path

def save_vault(username: str, vault_name: str, data: Dict[str, Any], master_password: str, keyfile_bytes: bytes):
    kdf = new_kdf_params()
    key = kdf_key(master_password, keyfile_bytes, kdf)
    nonce, ct = encrypt_json(data, key)
    blob = {"format": 2, "kdf": kdf.to_json(), "nonce": b64encode(nonce).decode(), "ct": b64encode(ct).decode(), "saved_at": int(time.time())}
    path = user_vault_path(username, vault_name)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(blob, separators=(",", ":")), encoding="utf-8")
    try: os.chmod(tmp, 0o600)
    except Exception: pass
    os.replace(tmp, path)

def load_vault(username: str, vault_name: str, master_password: str, keyfile_bytes: bytes) -> Dict[str, Any]:
    path = user_vault_path(username, vault_name)
    if not path.exists():
        return {"entries": [], "settings": {"auto_lock_minutes": 5, "clipboard_clear_seconds": 25}, "vaults":{"active":vault_name}}

    txt = path.read_text(encoding="utf-8")
    try:
        blob = json.loads(txt)
    except Exception:
        raise ValueError("Corrupted vault file")

    # --- Fallback legacy (ancien coffre en clair) ---
    if isinstance(blob, dict) and "format" not in blob and (
        "entries" in blob or "settings" in blob
    ):
        # On retourne tel quel ; au prochain save(), il sera chiffré (format 2).
        return {
            "entries": blob.get("entries", []),
            "settings": blob.get("settings", {"auto_lock_minutes": 5, "clipboard_clear_seconds": 25}),
            "vaults": {"active": vault_name}
        }

    # --- Format chiffré v2 ---
    if blob.get("format") != 2:
        raise ValueError("Unsupported vault format")

    kdf = KdfParams.from_json(blob["kdf"])
    key = kdf_key(master_password, keyfile_bytes, kdf)
    nonce = b64decode(blob["nonce"]); ct = b64decode(blob["ct"])
    return decrypt_json(nonce, ct, key)
