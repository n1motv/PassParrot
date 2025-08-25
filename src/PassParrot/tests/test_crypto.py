import os, json, pathlib, pytest

# On supporte deux implémentations possibles
rv = wv = None
errors = []
for modname in ("PassParrot.crypto", "PassParrot.crypto_vault"):
    try:
        mod = __import__(modname, fromlist=["read_vault", "write_vault"])
        rv, wv = getattr(mod, "read_vault", None), getattr(mod, "write_vault", None)
        if callable(rv) and callable(wv):
            break
    except Exception as e:
        errors.append((modname, e))

if rv is None or wv is None:
    pytest.skip(f"Module crypto introuvable: {errors!r}")


def test_roundtrip(tmp_path):
    path = tmp_path / "vault_v2.aeg"
    payload = {"entries": [{"id": "1", "title": "site"}], "settings": {"auto_lock_minutes": 5}}
    kf = os.urandom(32)
    wv(path, payload, "secret-pass", kf)
    assert path.exists() and path.stat().st_size > 0
    out = rv(path, "secret-pass", kf)
    assert out == payload


def test_wrong_password(tmp_path):
    path = tmp_path / "vault_v2.aeg"
    wv(path, {"entries": [], "settings": {}}, "correct", os.urandom(16))
    with pytest.raises(Exception):
        _ = rv(path, "wrong", b"x"*16)


def test_tamper_detection(tmp_path):
    path = tmp_path / "vault_v2.aeg"
    kf = os.urandom(16)
    wv(path, {"entries": [], "settings": {}}, "pw", kf)
    raw = bytearray(path.read_bytes())
    if len(raw) > 32:  # flip a byte
        raw[-20] ^= 0xFF
    path.write_bytes(bytes(raw))
    with pytest.raises(Exception):
        _ = rv(path, "pw", kf)


def test_tmp_cleanup(tmp_path):
    path = tmp_path / "vault_v2.aeg"
    wv(path, {"entries": [], "settings": {}}, "pw", os.urandom(8))
    assert list(tmp_path.glob("*.tmp")) == []
