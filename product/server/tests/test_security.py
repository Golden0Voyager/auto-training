from boxgrid.security import decrypt_secret, encrypt_secret, hash_token


def test_token_hash_is_stable_and_not_plaintext():
    h = hash_token("raw")
    assert h == hash_token("raw")
    assert "raw" not in h


def test_secret_roundtrip(monkeypatch):
    monkeypatch.setenv("BOXGRID_SECRET_KEY", "dev-secret")
    value = encrypt_secret("garmin-token")
    assert value != "garmin-token"
    assert decrypt_secret(value) == "garmin-token"
