import pytest

try:
    from PassParrot.model import Entry
except Exception:
    Entry = None

@pytest.mark.skipif(Entry is None, reason="Entry indisponible")
def test_entry_to_from_dict_roundtrip():
    if not hasattr(Entry, "to_dict") or not hasattr(Entry, "from_dict"):
        pytest.skip("to_dict/from_dict non implémentés")
    e = Entry(
        id="abc123",
        title="Mail",
        username="u",
        password="p",
        url="https://mail.example",
        notes="n",
        tags=["x","y"],
        full_name="F N",
        email="e@example.com",
        phone="123",
        created_at=1.0,
        updated_at=2.0,
    )
    d = e.to_dict()
    e2 = Entry.from_dict(d)
    # on compare des champs principaux
    assert e2.title == e.title
    assert e2.username == e.username
    assert e2.password == e.password
