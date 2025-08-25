import pytest

try:
    from PassParrot.registry import totp_enabled, totp_enforce, totp_generate, totp_set, totp_provisioning_uri, verify_totp_code
except Exception:
    totp_enabled = totp_enforce = totp_generate = totp_set = totp_provisioning_uri = verify_totp_code = None


@pytest.mark.skipif(any(f is None for f in [totp_generate, totp_set, totp_enabled, totp_enforce, totp_provisioning_uri, verify_totp_code]), reason="Registry TOTP indisponible")
def test_totp_flow(username):
    # Génère un secret (active)
    totp_generate(username)
    assert totp_enabled(username) is True
    # Enforce
    totp_set(username, enabled=True, enforce=True)
    assert totp_enforce(username) is True
    # URI de provisioning au bon format
    uri = totp_provisioning_uri(username)
    assert isinstance(uri, str) and uri.startswith("otpauth://totp/")
    # Un code invalide doit être refusé
    assert verify_totp_code(username, "000000") is False
