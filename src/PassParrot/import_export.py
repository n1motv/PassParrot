# src/PassParrot/import_export.py
from __future__ import annotations
import csv, json, pathlib
from typing import List
from .model import Entry
from pathlib import Path
import json, hashlib, os
from typing import Iterable, List
from .model import Entry

# Si tu utilises déjà cryptography dans export_encrypted:
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"AEX1"  # même en-tête que pour l'export
SALT_LEN = 16
NONCE_LEN = 12

def export_csv_logins(path: pathlib.Path, entries: List[Entry]):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["title","username","password","url","notes","tags"])
        for e in entries:
            if e.type != "login": continue
            w.writerow([e.title, e.username, e.password, e.url, e.notes, ";".join(e.tags)])

def import_csv_logins(path: pathlib.Path) -> List[Entry]:
    out = []
    with path.open("r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            out.append(Entry(type="login", title=row.get("title",""), username=row.get("username",""),
                             password=row.get("password",""), url=row.get("url",""), notes=row.get("notes",""),
                             tags=[t for t in (row.get("tags","") or "").split(";") if t]))
    return out

def export_json_all(path: pathlib.Path, entries: List[Entry]):
    data = [e.to_dict() for e in entries]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

# --- Remplace complètement ta fonction export_encrypted par celle-ci ---
def export_encrypted(path: Path, entries: List[Entry], export_password: str, keyfile_bytes: bytes):
    """
    Format binaire compatible avec import_encrypted():
    [ MAGIC(4) | SALT(16) | NONCE(12) | CIPHERTEXT+TAG(...) ]

    - Clé = Scrypt(password + sha256(keyfile), salt, N=2^15, r=8, p=1, len=32)
    - Chiffrement = AES-GCM, AAD = MAGIC
    """
    # 1) JSON clair
    payload = {"entries": [e.to_dict() for e in entries]}
    plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    # 2) KDF (identique à import_encrypted._kdf)
    salt = os.urandom(SALT_LEN)
    keyfile_hash = hashlib.sha256(keyfile_bytes or b"").digest()
    pwd_bytes = (export_password or "").encode("utf-8") + keyfile_hash
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
    key = kdf.derive(pwd_bytes)

    # 3) AES-GCM (nonce 12, AAD = MAGIC)
    nonce = os.urandom(NONCE_LEN)
    ct = AESGCM(key).encrypt(nonce, plaintext, associated_data=MAGIC)  # ct inclut le tag

    # 4) Ecriture binaire: MAGIC + salt + nonce + ct
    blob = MAGIC + salt + nonce + ct
    path.write_bytes(blob)


def _kdf(password: str, keyfile_bytes: bytes, salt: bytes) -> bytes:
    # Doit être **identique** à l’export
    # (Exemple : concaténer password + SHA256(keyfile), puis Scrypt)
    keyfile_hash = hashlib.sha256(keyfile_bytes or b"").digest()
    pwd_bytes = (password or "").encode("utf-8") + keyfile_hash
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
    return kdf.derive(pwd_bytes)

def import_encrypted(path: Path, password: str, keyfile_bytes: bytes) -> List[Entry]:
    data = path.read_bytes()
    if len(data) < len(MAGIC) + SALT_LEN + NONCE_LEN + 16:
        raise ValueError("Invalid file.")
    if data[:4] != MAGIC:
        raise ValueError("Unknown format.")

    off = 4
    salt  = data[off:off+SALT_LEN]; off += SALT_LEN
    nonce = data[off:off+NONCE_LEN]; off += NONCE_LEN
    ct    = data[off:]  # ciphertext + tag (AESGCM les gère ensemble)

    key = _kdf(password, keyfile_bytes, salt)
    try:
        payload = AESGCM(key).decrypt(nonce, ct, associated_data=MAGIC)
    except Exception:
        raise ValueError("Wrong password or corrupted file.")

    obj = json.loads(payload.decode("utf-8"))
    items = obj.get("items") or obj.get("entries") or []
    return [Entry(**e) for e in items]
