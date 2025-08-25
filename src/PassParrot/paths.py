# src/PassParrot/paths.py
from __future__ import annotations
import os, json, sys, shutil
from pathlib import Path

# Fichiers de contrôle (à côté de l'exécutable) pour le mode portable
_PORTABLE_FLAG = "PassParrot.portable"          # si présent → portable auto (stockage à côté de l'exe)
_CFG_NAME      = "PassParrot_portable.json"     # sinon, ce JSON peut pointer vers un dossier choisi

DEFAULT_DIRNAME = ".PassParrot"     # nom de dossier par défaut (si on pose tout à côté de l'exe)

def _exe_dir() -> Path:
    """
    Répertoire 'de l'app' :
    - en PyInstaller : sys._MEIPASS est un temp ; on préfère le dossier du binaire (argv[0]).
    - en dev : argv[0] → script lancé.
    """
    try:
        return Path(sys.argv[0]).resolve().parent
    except Exception:
        return Path.cwd()

def _read_cfg_storage_dir(exe_dir: Path) -> Path | None:
    cfg = exe_dir / _CFG_NAME
    if not cfg.exists():
        return None
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        p = Path(data.get("storage_dir", "")).expanduser()
        return p if str(p) else None
    except Exception:
        return None

def detect_portable_dir() -> Path | None:
    exe = _exe_dir()
    # 1) Flag simple : PassParrot.portable → on stocke dans <exe>/<DEFAULT_DIRNAME>
    if (exe / _PORTABLE_FLAG).exists():
        return exe / DEFAULT_DIRNAME
    # 2) Fichier de config : pointage vers un répertoire choisi
    p = _read_cfg_storage_dir(exe)
    if p:
        return p
    return None

def storage_root() -> Path:
    """
    Racine du stockage :
    - ENV PassParrot_DIR → prioritaire
    - portable (flag/config) → utilisé
    - sinon HOME/.PassParrot
    """
    env = os.getenv("PassParrot_DIR")
    if env:
        return Path(env).expanduser().resolve()

    p = detect_portable_dir()
    if p:
        return p.resolve()

    return (Path.home() / DEFAULT_DIRNAME).resolve()

def ensure_dirs() -> Path:
    root = storage_root()
    (root / "vaults").mkdir(parents=True, exist_ok=True)
    (root / "keys").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    return root

def vault_path(username: str, vault_name: str) -> Path:
    root = ensure_dirs()
    safe_user  = username.replace("/", "_")
    safe_vault = vault_name.replace("/", "_")
    return root / "vaults" / f"{safe_user}__{safe_vault}.bin"

def default_keyfile_path(username: str) -> Path:
    root = ensure_dirs()
    safe_user = username.replace("/", "_")
    return root / "keys" / f"{safe_user}.aegiskey"

def users_db_path() -> Path:
    return ensure_dirs() / "state" / "users.json"

# --- Outils de config portable depuis les Settings ---
def write_portable_dir(dirpath: Path) -> None:
    """
    Écrit un fichier de config à côté de l'exécutable, pour forcer le stockage dans 'dirpath'.
    """
    exe = _exe_dir()
    cfg = exe / _CFG_NAME
    cfg.write_text(json.dumps({"storage_dir": str(Path(dirpath).resolve())}, indent=2), encoding="utf-8")

def write_portable_flag(on: bool) -> None:
    exe = _exe_dir()
    flag = exe / _PORTABLE_FLAG
    if on:
        flag.touch()
    else:
        try:
            flag.unlink()
        except FileNotFoundError:
            pass

def migrate_storage(old_root: Path, new_root: Path, overwrite: bool = False) -> None:
    """
    Copie vaults/keys/state vers new_root. Ne supprime pas l'ancien.
    """
    old_root = old_root.resolve()
    new_root = new_root.resolve()
    for sub in ("vaults", "keys", "state"):
        src = old_root / sub
        dst = new_root / sub
        dst.mkdir(parents=True, exist_ok=True)
        if src.exists():
            for p in src.iterdir():
                dfile = dst / p.name
                if dfile.exists() and not overwrite:
                    continue
                if p.is_file():
                    shutil.copy2(p, dfile)
