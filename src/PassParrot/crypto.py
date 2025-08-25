# src/PassParrot/crypto_vault.py
from __future__ import annotations
import os, json, dataclasses
from dataclasses import dataclass
from typing import Any, Dict, Tuple, Optional
from base64 import b64encode, b64decode
from pathlib import Path

# ───────────────────────────────────────────────
# Dépendances KDF / AEAD
# ───────────────────────────────────────────────
try:
    from argon2.low_level import hash_secret_raw, Type as ArgonType
    HAVE_ARGON2 = True
except Exception:
    HAVE_ARGON2 = False

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

# ───────────────────────────────────────────────
# Paramètres / constantes
# ───────────────────────────────────────────────
MAGIC = b"PPVLT2"          # Magic bytes pour PassParrot Vault v2
VERSION = 2                # version de format
NONCE_LEN = 12             # AES-GCM
SALT_LEN = 16
HKDF_SALT_LEN = 16
KEY_LEN = 32               # 256 bits

# Argon2id : mémoire en KiB (ici 256 MiB), time_cost >= 3,
# parallelism ~ nb coeurs (min 2, max 8 pour éviter surconsommation)
_DEFAULT_TIME = 3
_DEFAULT_MEM  = 262_144    # 256 * 1024 KiB
_DEFAULT_PAR  = max(2, min(os.cpu_count() or 4, 8))


@dataclass
class KdfParams:
    salt: bytes
    time_cost: int = _DEFAULT_TIME
    memory_cost: int = _DEFAULT_MEM
    parallelism: int = _DEFAULT_PAR
    algorithm: str = "argon2id"
    version: int = 1  # version interne des params KDF

    def to_json(self) -> Dict[str, Any]:
        d = dataclasses.asdict(self)
        d["salt"] = b64encode(self.salt).decode()
        return d

    @staticmethod
    def from_json(d: Dict[str, Any]) -> "KdfParams":
        return KdfParams(
            salt=b64decode(d["salt"]),
            time_cost=int(d.get("time_cost", _DEFAULT_TIME)),
            memory_cost=int(d.get("memory_cost", _DEFAULT_MEM)),
            parallelism=int(d.get("parallelism", _DEFAULT_PAR)),
            algorithm=str(d.get("algorithm", "argon2id")),
            version=int(d.get("version", 1)),
        )


def _new_kdf_params() -> KdfParams:
    return KdfParams(salt=os.urandom(SALT_LEN))


def _argon2id_key(password: str, params: KdfParams) -> bytes:
    pw = (password or "").encode("utf-8")
    if HAVE_ARGON2 and params.algorithm == "argon2id":
        return hash_secret_raw(
            secret=pw,
            salt=params.salt,
            time_cost=params.time_cost,
            memory_cost=params.memory_cost,
            parallelism=params.parallelism,
            hash_len=KEY_LEN,
            type=ArgonType.ID,
        )
    # Fallback robuste : PBKDF2-HMAC-SHA256 (itérations hautes)
    from hashlib import pbkdf2_hmac
    return pbkdf2_hmac("sha256", pw, params.salt, 600_000, KEY_LEN)


def _mix_with_keyfile(base_key: bytes, keyfile_bytes: Optional[bytes], hkdf_salt: bytes) -> bytes:
    """Mixe la clé dérivée du mot de passe avec le contenu du keyfile via HKDF-SHA256."""
    if keyfile_bytes:
        ikm = base_key + keyfile_bytes  # IKM : base_key || keyfile
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=KEY_LEN,
            salt=hkdf_salt,
            info=b"passparrot-vault",
        )
        mixed = hkdf.derive(ikm)
        # best effort nettoyage
        del ikm
        return mixed
    return base_key


def _derive_final_key(password: str, keyfile_bytes: Optional[bytes], params: KdfParams, hkdf_salt: bytes) -> bytes:
    base = _argon2id_key(password, params)
    try:
        return _mix_with_keyfile(base, keyfile_bytes, hkdf_salt)
    finally:
        # best effort
        del base


def _encrypt_bytes(data: bytes, key: bytes) -> Tuple[bytes, bytes]:
    nonce = os.urandom(NONCE_LEN)
    ct = AESGCM(key).encrypt(nonce, data, None)
    return nonce, ct


def _decrypt_bytes(nonce: bytes, ciphertext: bytes, key: bytes) -> bytes:
    return AESGCM(key).decrypt(nonce, ciphertext, None)


# ───────────────────────────────────────────────
# Format de fichier v2
# [ MAGIC(6) | HLEN(4 big endian) | HJSON | NONCE | CIPHERTEXT ]
# HJSON =
# { "version":2,
#   "kdf":{...},                      # cf. KdfParams
#   "hkdf":{"salt":Base64,"algo":"HKDF-SHA256","info":"passparrot-vault"},
#   "aead":{"algo":"AES-256-GCM","nonce_len":12}
# }
# ───────────────────────────────────────────────
def _build_header(params: KdfParams, hkdf_salt: bytes) -> bytes:
    header = {
        "version": VERSION,
        "kdf": params.to_json(),
        "hkdf": {
            "salt": b64encode(hkdf_salt).decode(),
            "algo": "HKDF-SHA256",
            "info": "passparrot-vault",
        },
        "aead": {"algo": "AES-256-GCM", "nonce_len": NONCE_LEN},
    }
    hjson = json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hjson


def _parse_header(buf: bytes) -> Tuple[KdfParams, bytes, int, int]:
    if not buf.startswith(MAGIC) or len(buf) < len(MAGIC) + 4:
        raise ValueError("Not a PPVLT2 file")
    off = len(MAGIC)
    hlen = int.from_bytes(buf[off:off+4], "big")
    off += 4
    hjson = buf[off:off+hlen]
    meta = json.loads(hjson.decode("utf-8"))
    if int(meta.get("version", 0)) != VERSION:
        raise ValueError("Unsupported vault version")
    kdf = KdfParams.from_json(meta["kdf"])
    hkdf_salt = b64decode(meta["hkdf"]["salt"])
    off += hlen
    return kdf, hkdf_salt, off, hlen


def _atomic_write(path: Path, raw: bytes) -> None:
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)  # atomic sur le même volume


# ───────────────────────────────────────────────
# API publique
# ───────────────────────────────────────────────
def write_vault(path: Path, payload: Dict[str, Any], password: str, keyfile_bytes: Optional[bytes]) -> None:
    params = _new_kdf_params()
    hkdf_salt = os.urandom(HKDF_SALT_LEN)
    key = _derive_final_key(password, keyfile_bytes, params, hkdf_salt)

    try:
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        nonce, ct = _encrypt_bytes(data, key)
        header = _build_header(params, hkdf_salt)

        raw = bytearray()
        raw += MAGIC
        raw += len(header).to_bytes(4, "big")
        raw += header
        raw += nonce
        raw += ct

        _atomic_write(Path(path), bytes(raw))
    finally:
        # best effort
        del key


def read_vault(path: Path, password: str, keyfile_bytes: Optional[bytes]) -> Dict[str, Any]:
    buf = Path(path).read_bytes()

    # v2 ?
    try:
        kdf, hkdf_salt, off, _ = _parse_header(buf)
        nonce = buf[off:off+NONCE_LEN]
        ct = buf[off+NONCE_LEN:]
        key = _derive_final_key(password, keyfile_bytes, kdf, hkdf_salt)
        try:
            pt = _decrypt_bytes(nonce, ct, key)
            return json.loads(pt.decode("utf-8"))
        finally:
            del key
    except Exception:
        # tentative de migration v1 (JSON encapsulé) → facultatif
        try:
            obj = json.loads(buf.decode("utf-8"))
            # attendu: {"kdf":{...},"hkdf":{"salt":...}?,"nonce":"...","ct":"..."} ou similaire
            if not isinstance(obj, dict) or "kdf" not in obj or "nonce" not in obj or "ct" not in obj:
                raise ValueError("Unknown legacy format")

            kdf = KdfParams.from_json(obj["kdf"])
            hkdf_b64 = obj.get("hkdf", {}).get("salt")
            hkdf_salt = b64decode(hkdf_b64) if hkdf_b64 else b"\x00" * HKDF_SALT_LEN

            key = _derive_final_key(password, keyfile_bytes, kdf, hkdf_salt)
            try:
                nonce = b64decode(obj["nonce"])
                ct = b64decode(obj["ct"])
                pt = _decrypt_bytes(nonce, ct, key)
                return json.loads(pt.decode("utf-8"))
            finally:
                del key
        except Exception as ex:
            raise ValueError("Invalid password or corrupted vault") from ex
