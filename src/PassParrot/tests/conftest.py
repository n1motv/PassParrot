import os, uuid, inspect, pathlib, time, pytest

# Modules du projet (on tolère l'absence de certains pour skipper proprement)
try:
    import PassParrot.paths as PP_paths
except Exception:
    PP_paths = None

try:
    from PassParrot.model import Entry
except Exception:
    Entry = None

try:
    from PassParrot.vault import Vault
except Exception:
    Vault = None


@pytest.fixture(scope="session")
def tmp_root(tmp_path_factory):
    return tmp_path_factory.mktemp("pp_storage")


@pytest.fixture(autouse=True)
def redirect_storage(tmp_root):
    """Redirige le stockage vers un dossier temporaire (ne touche pas aux vraies données)."""
    if PP_paths is not None:
        try:
            if hasattr(PP_paths, "write_portable_dir"):
                PP_paths.write_portable_dir(tmp_root)
            if hasattr(PP_paths, "write_portable_flag"):
                PP_paths.write_portable_flag(True)
        except Exception:
            pass
    yield


@pytest.fixture
def username():
    return "alice"


@pytest.fixture
def master_password():
    return "Tr0ub4dor&Horse"


@pytest.fixture
def keyfile_bytes():
    return os.urandom(64)


def _default_entry_dict():
    return {
        "id": uuid.uuid4().hex,
        "title": "GitHub",
        "username": "alice@example.com",
        "password": "SuperSecret123!",
        "url": "https://github.com/login",
        "notes": "Test entry",
        "tags": ["dev", "work"],
        "full_name": "Alice A.",
        "email": "alice@example.com",
        "phone": "+33123456789",
        "created_at": time.time(),
        "updated_at": time.time(),
    }


@pytest.fixture
def make_entry():
    """Fabrique une Entry via from_dict si dispo, sinon via le constructeur."""
    def _mk(**overrides):
        if Entry is None:
            pytest.skip("PassParrot.model.Entry indisponible")
        raw = _default_entry_dict()
        raw.update(overrides or {})
        fd = getattr(Entry, "from_dict", None)
        if callable(fd):
            return fd(raw)
        try:
            sig = inspect.signature(Entry)
            kwargs = {k: v for k, v in raw.items() if k in sig.parameters}
            return Entry(**kwargs)
        except Exception as ex:
            pytest.fail(f"Impossible de construire Entry: {ex}")
    return _mk


@pytest.fixture
def new_vault(tmp_root, username, master_password, keyfile_bytes):
    if Vault is None:
        pytest.skip("PassParrot.vault.Vault indisponible")
    v = Vault(username, "test")
    # Force le chemin du coffre dans le tmp
    v.path = str(pathlib.Path(tmp_root) / f"{username}_test_vault.aeg")
    return v
