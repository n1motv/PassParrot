# src/PassParrot/registry.py
from __future__ import annotations
import os, json, pathlib, time, sys, binascii
from typing import Dict, Any
from base64 import b64encode, b64decode
from platformdirs import user_data_dir

try:
    from argon2.low_level import hash_secret, verify_secret, Type
    HAVE_ARGON2 = True
except Exception:
    HAVE_ARGON2 = False

try:
    import pyotp
    HAVE_PYOTP = True
except Exception:
    HAVE_PYOTP = False

APP_NAME = "PassParrot"
ORG_NAME = "Aegis"

# ---------- Portable mode controls ----------
_PORTABLE_FLAG = "PassParrot.portable"       # si présent à côté de l'exécutable → portable auto
_CFG_NAME      = "PassParrot_portable.json"  # JSON à côté de l'exécutable: {"storage_dir": "E:/AegisData"}
_DEFAULT_DIRNAME = ".PassParrot"             # sous-dossier utilisé quand le flag est présent

def _exe_dir() -> pathlib.Path:
    """Répertoire contenant l'exécutable/script lancé (pas sys._MEIPASS)."""
    try:
        return pathlib.Path(sys.argv[0]).resolve().parent
    except Exception:
        return pathlib.Path.cwd()

def _read_cfg_storage_dir(exe_dir: pathlib.Path) -> pathlib.Path | None:
    """Lit PassParrot_portable.json (près de l'exécutable) et renvoie storage_dir si défini."""
    cfg = exe_dir / _CFG_NAME
    if not cfg.exists():
        return None
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        p = pathlib.Path(str(data.get("storage_dir", "")).strip()).expanduser()
        return p if str(p) else None
    except Exception:
        return None

def storage_root() -> pathlib.Path:
    """
    Racine de stockage (mode portable pris en charge) :
      1) ENV PassParrot_DIR
      2) PassParrot.portable → <exe>/.PassParrot
      3) PassParrot_portable.json → storage_dir
      4) user_data_dir(APP_NAME, ORG_NAME)
    """
    env = os.getenv("PassParrot_DIR")
    if env:
        return pathlib.Path(env).expanduser().resolve()

    exe = _exe_dir()
    # Flag simple : tout à côté de l'exe
    if (exe / _PORTABLE_FLAG).exists():
        return (exe / _DEFAULT_DIRNAME).resolve()

    # Fichier de config : dossier choisi
    cfg_dir = _read_cfg_storage_dir(exe)
    if cfg_dir:
        return cfg_dir.resolve()

    # Fallback : emplacement standard par utilisateur
    return pathlib.Path(user_data_dir(APP_NAME, ORG_NAME)).resolve()

def base_dir() -> pathlib.Path:
    """
    Ancienne API: racine applicative. Désormais mappée sur storage_root().
    Crée le dossier si nécessaire.
    """
    p = storage_root()
    p.mkdir(parents=True, exist_ok=True)
    return p

# ---------- Registry (users.json) ----------
def registry_path() -> pathlib.Path:
    # On garde le nom historique au niveau racine (pas /state/) pour compatibilité.
    return base_dir() / "users.json"

def load_registry() -> Dict[str, Any]:
    path = registry_path()
    if not path.exists():
        return {"users": {}}
    return json.loads(path.read_text(encoding="utf-8"))

def save_registry(reg: Dict[str, Any]):
    path = registry_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    os.replace(tmp, path)

# ---------- KDF / Vérification ----------
def _argon2_hash(pw: str, salt: bytes) -> str:
    if HAVE_ARGON2:
        #            secret           salt   t   m (KiB)   p   hash_len  type
        return hash_secret(pw.encode("utf-8"), salt, 3, 262_144, 4, 32,  Type.ID).decode()
    # Fallback PBKDF2 si Argon2 indisponible
    import hashlib
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 600_000, dklen=32)
    return "pbkdf2$" + binascii.hexlify(dk).decode()

def _argon2_verify(stored: str, pw: str, salt: bytes) -> bool:
    if stored.startswith("pbkdf2$"):
        import hashlib
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 600_000, dklen=32)
        return "pbkdf2$" + binascii.hexlify(dk).decode() == stored
    if HAVE_ARGON2:
        try:
            return verify_secret(stored.encode(), pw.encode(), Type.ID)
        except Exception:
            return False
    return False

# ---------- API publique (inchangée) ----------
def create_user(username: str, master_password: str, keyfile_bytes: bytes) -> None:
    reg = load_registry()
    if username in reg["users"]:
        raise ValueError("User already exists.")
    salt = os.urandom(16)
    verifier = _argon2_hash(master_password, salt)
    fp = b64encode(os.urandom(8)).decode()
    reg["users"][username] = {
        "created_at": int(time.time()),
        "salt": b64encode(salt).decode(),
        "verifier": verifier,
        "keyfile_required": True,
        "keyfile_fingerprint": fp,
        "vaults": {"default": {}},
        "theme": "dark",
        "profile": {"display_name": username, "avatar": None},
        "totp": {"enabled": False, "enforce": False, "secret_b32": None},
    }
    save_registry(reg)

def verify_user(username: str, master_password: str) -> bool:
    reg = load_registry()
    u = reg["users"].get(username)
    if not u:
        return False
    salt = b64decode(u["salt"])
    if u["verifier"].startswith("pbkdf2$"):
        import hashlib
        dk = hashlib.pbkdf2_hmac("sha256", master_password.encode(), salt, 600_000, dklen=32)
        return "pbkdf2$" + binascii.hexlify(dk).decode() == u["verifier"]
    return _argon2_verify(u["verifier"], master_password, salt)

def list_users() -> list[str]:
    reg = load_registry()
    return sorted(reg["users"].keys())

def set_theme(username: str, theme: str):
    reg = load_registry()
    if username in reg["users"]:
        reg["users"][username]["theme"] = theme
        save_registry(reg)

def get_theme(username: str) -> str:
    reg = load_registry()
    u = reg["users"].get(username)
    return (u or {}).get("theme", "dark")

def user_vault_path(username: str, vault_name: str) -> pathlib.Path:
    """
    Emplacement du fichier coffre (par utilisateur) compatible mode portable.
    Exemple:
      <root>/users/<username>/<vault_name>.bin
    """
    d = base_dir() / "users" / username
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{vault_name}.bin"

def default_keyfile_path(username: str) -> pathlib.Path:
    """
    Emplacement du keyfile par défaut (par utilisateur) compatible mode portable.
    Exemple:
      <root>/users/<username>/key.aegiskey
    """
    d = base_dir() / "users" / username
    d.mkdir(parents=True, exist_ok=True)
    return d / "key.aegiskey"

# ---------- (Facultatif) Helpers pour Settings / CLI ----------
def write_portable_flag(on: bool) -> None:
    """Crée/supprime le flag PassParrot.portable à côté de l’exécutable."""
    flag = _exe_dir() / _PORTABLE_FLAG
    if on:
        flag.touch(exist_ok=True)
    else:
        try:
            flag.unlink()
        except FileNotFoundError:
            pass

def write_portable_dir(dirpath: pathlib.Path) -> None:
    """Écrit PassParrot_portable.json à côté de l’exécutable."""
    cfg = _exe_dir() / _CFG_NAME
    cfg.write_text(json.dumps({"storage_dir": str(pathlib.Path(dirpath).resolve())}, indent=2), encoding="utf-8")

# -------- TOTP (2FA) helpers --------

def totp_info(username: str) -> dict:
    u = load_registry()["users"].get(username) or {}
    return u.get("totp", {}) or {}

def totp_enabled(username: str) -> bool:
    t = totp_info(username)
    return bool(t.get("enabled") and t.get("secret_b32"))

def totp_enforce(username: str) -> bool:
    t = totp_info(username)
    return bool(t.get("enforce"))

def totp_generate(username: str) -> str:
    """Génère un secret, active 2FA (enabled=True, enforce=False par défaut) et le sauvegarde. Retourne le secret base32."""
    if not HAVE_PYOTP:
        raise RuntimeError("pyotp not installed. pip install pyotp")
    reg = load_registry()
    u = reg["users"].get(username)
    if not u:
        raise ValueError("Unknown user")
    secret = pyotp.random_base32()
    u["totp"] = {"enabled": True, "enforce": u.get("totp", {}).get("enforce", False), "secret_b32": secret}
    save_registry(reg)
    return secret

def totp_set(username: str, *, enabled: bool | None = None, enforce: bool | None = None, secret_b32: str | None = None) -> None:
    reg = load_registry()
    u = reg["users"].get(username)
    if not u:
        raise ValueError("Unknown user")
    t = u.get("totp", {}) or {}
    if enabled is not None: t["enabled"] = bool(enabled)
    if enforce is not None: t["enforce"] = bool(enforce)
    if secret_b32 is not None: t["secret_b32"] = secret_b32
    u["totp"] = t
    save_registry(reg)

def verify_totp_code(username: str, code: str) -> bool:
    if not HAVE_PYOTP:
        return False
    t = totp_info(username)
    secret = t.get("secret_b32")
    if not (t.get("enabled") and secret):
        return False
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit():
        return False
    totp = pyotp.TOTP(secret)
    # tolère +/-30s de dérive
    return bool(totp.verify(code, valid_window=1))

def totp_provisioning_uri(username: str) -> str:
    """URI otpauth:// pour générer le QR (Google Authenticator, etc.)."""
    if not HAVE_PYOTP:
        raise RuntimeError("pyotp not installed")
    t = totp_info(username)
    secret = t.get("secret_b32")
    if not (t.get("enabled") and secret):
        raise ValueError("TOTP not enabled for this user")
    label = f"{APP_NAME}:{username}"
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=label, issuer_name=APP_NAME)
