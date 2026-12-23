from fastapi.testclient import TestClient

from boxgrid import auth, db


def _client_for(app, user_id: str, email: str) -> TestClient:
    conn = db.connect(app.state.settings.db_path)
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at, email_verified_at) "
        "VALUES (?, ?, '2026-12-22T00:00:00+00:00', '2026-12-22T00:00:00+00:00')",
        (user_id, email),
    )
    raw = auth.create_session(conn, user_id)
    conn.close()
    other = TestClient(app)
    other.cookies.set(auth.SESSION_COOKIE, raw)
    return other


def test_garmin_token_is_encrypted_and_hidden(client):
    r = client.post("/api/connections/garmin/token", json={"token": "secret-token"})
    assert r.status_code == 200

    conn = db.connect(client.app.state.settings.db_path)
    row = conn.execute(
        "SELECT encrypted_token FROM connections WHERE user_id = 'u_local' AND provider = 'garmin'"
    ).fetchone()
    conn.close()
    assert row["encrypted_token"]
    assert row["encrypted_token"] != "secret-token"

    listed = client.get("/api/connections")
    assert listed.status_code == 200
    assert "secret-token" not in listed.text


def test_sync_without_connection_returns_400(client):
    other = _client_for(client.app, "u_other", "other@example.com")
    r = other.post("/api/sync/garmin")
    assert r.status_code == 400
    assert "Garmin" in r.json()["detail"]
