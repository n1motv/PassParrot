import pathlib, pytest

try:
    from PassParrot.import_export import export_csv_logins, import_csv_logins, export_json_all, export_encrypted, import_encrypted
except Exception:
    export_csv_logins = import_csv_logins = export_json_all = export_encrypted = import_encrypted = None


def test_csv_export_import_cycle(new_vault, make_entry, tmp_path):
    if None in (export_csv_logins, import_csv_logins):
        pytest.skip("Helpers CSV indisponibles")
    v = new_vault
    e = make_entry(title="Example", username="user1", password="s3cret", url="https://ex.com")
    v.add(e)
    csv_path = tmp_path / "logins.csv"
    export_csv_logins(csv_path, v.all())
    assert csv_path.exists() and csv_path.stat().st_size > 0
    # Réimport dans un autre coffre
    v2 = type(v)(v.username, "csv")
    v2.path = str(tmp_path / "csv_vault.aeg")
    for ent in import_csv_logins(csv_path):
        v2.add(ent)
    assert len(v2.all()) == 1
    assert v2.all()[0].username == "user1"


def test_json_export(new_vault, tmp_path):
    if export_json_all is None:
        pytest.skip("export_json_all indisponible")
    json_path = tmp_path / "vault.json"
    export_json_all(json_path, new_vault.all())
    assert json_path.exists() and json_path.stat().st_size > 0


def test_encrypted_export_roundtrip(new_vault, tmp_path, master_password, keyfile_bytes):
    if None in (export_encrypted, import_encrypted):
        pytest.skip("export/import chiffré indisponibles")
    v = new_vault
    enc_path = tmp_path / "vault.aegexp"
    pw = "ExportPW!"
    export_encrypted(enc_path, v.all(), pw, keyfile_bytes)
    assert enc_path.exists()
    # Réimporte
    entries = import_encrypted(enc_path, pw, keyfile_bytes)
    assert isinstance(entries, list)
