import pytest

def test_vault_crud_cycle(new_vault, make_entry, master_password, keyfile_bytes):
    v = new_vault
    # Vide initial -> save/load
    v.save(master_password, keyfile_bytes)
    v.load(master_password, keyfile_bytes)
    assert v.all() == []

    # Add
    e1 = make_entry(title="Gmail", username="alice", password="p@ssw0rd", url="https://mail.google.com")
    v.add(e1)
    assert len(v.all()) == 1

    # Update
    e1.password = "NewP@ssw0rd!"
    assert v.update(e1) is True
    v.save(master_password, keyfile_bytes)

    # Reload & check
    v.load(master_password, keyfile_bytes)
    all_entries = v.all()
    assert len(all_entries) == 1
    assert all_entries[0].password == "NewP@ssw0rd!"

    # Find
    assert len(v.find("gmail")) == 1
    assert len(v.find("nope")) == 0

    # Reuse detection
    e2 = make_entry(title="GitHub", username="alice", password="NewP@ssw0rd!", url="https://github.com")
    v.add(e2)
    audit = v.audit()
    assert isinstance(audit, dict)
    assert "reused" in audit and audit["reused"]

    # Delete
    assert v.delete(e1.id) is True
    assert len(v.all()) == 1
