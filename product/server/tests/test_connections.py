from fastapi.testclient import TestClient

from boxgrid import auth, db
from boxgrid.security import decrypt_secret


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


def test_get_source_persists_refreshed_token(client, monkeypatch):
    import boxgrid.api as api

    assert client.post(
        "/api/connections/garmin/token", json={"token": "old-token"}
    ).status_code == 200

    monkeypatch.setattr(
        api,
        "load_garmin_client_from_token",
        lambda token_json, is_cn: (object(), "new-token"),
    )
    monkeypatch.setattr(api, "GarminSource", lambda client: "source")

    conn = db.connect(client.app.state.settings.db_path)
    source = api.get_source(user={"id": "u_local"}, conn=conn)
    row = conn.execute(
        "SELECT encrypted_token FROM connections WHERE user_id = 'u_local' AND provider = 'garmin'"
    ).fetchone()
    conn.close()

    assert source == "source"
    assert decrypt_secret(row["encrypted_token"]) == "new-token"


def test_ticket_endpoint_stores_exchanged_token(client, monkeypatch):
    import json
    from types import SimpleNamespace

    import boxgrid.api as api

    fake = SimpleNamespace(
        get_user_profile=lambda: {"id": "123"},
        client=SimpleNamespace(
            dumps=lambda: json.dumps({"di_token": "t", "di_refresh_token": "r"})
        ),
    )
    monkeypatch.setattr(api, "load_garmin_client_from_ticket", lambda *a, **k: fake)

    r = client.post(
        "/api/connections/garmin/ticket",
        json={"ticket": "ST-test", "service_url": "https://sso.garmin.com/sso/embed"},
    )
    assert r.status_code == 200
    assert r.json()["profile_id"] == "123"

    conn = db.connect(client.app.state.settings.db_path)
    row = conn.execute(
        "SELECT encrypted_token FROM connections WHERE user_id = 'u_local' AND provider = 'garmin'"
    ).fetchone()
    conn.close()
    assert decrypt_secret(row["encrypted_token"]).startswith('{"di_token": "t"')


def test_ticket_endpoint_rejects_unknown_service(client):
    r = client.post(
        "/api/connections/garmin/ticket",
        json={"ticket": "ST-test", "service_url": "https://evil.example/callback"},
    )
    assert r.status_code == 400


def test_token_endpoint_stores_garmin_region_per_user(client):
    assert client.post(
        "/api/connections/garmin/token",
        json={"token": "cn-token", "is_cn": True},
    ).status_code == 200
    other = _client_for(client.app, "u_other", "other@example.com")
    assert other.post(
        "/api/connections/garmin/token",
        json={"token": "intl-token", "is_cn": False},
    ).status_code == 200

    conn = db.connect(client.app.state.settings.db_path)
    rows = {
        row["user_id"]: row["garmin_is_cn"]
        for row in conn.execute(
            "SELECT user_id, garmin_is_cn FROM connections WHERE provider = 'garmin'"
        )
    }
    conn.close()
    assert rows == {"u_local": 1, "u_other": 0}


def test_get_source_uses_each_users_garmin_region(client, monkeypatch):
    import boxgrid.api as api

    used = []

    def fake_loader(token_json, is_cn):
        used.append((token_json, is_cn))
        return token_json, token_json

    monkeypatch.setattr(api, "load_garmin_client_from_token", fake_loader)
    monkeypatch.setattr(api, "GarminSource", lambda client: client)

    client.post(
        "/api/connections/garmin/token",
        json={"token": "cn-token", "is_cn": True},
    )
    other = _client_for(client.app, "u_other", "other@example.com")
    other.post(
        "/api/connections/garmin/token",
        json={"token": "intl-token", "is_cn": False},
    )

    conn = db.connect(client.app.state.settings.db_path)
    assert api.get_source(user={"id": "u_local"}, conn=conn) == "cn-token"
    assert api.get_source(user={"id": "u_other"}, conn=conn) == "intl-token"
    conn.close()
    assert used == [("cn-token", True), ("intl-token", False)]


def test_get_source_legacy_connection_falls_back_to_env_region(client, monkeypatch):
    import boxgrid.api as api

    client.post("/api/connections/garmin/token", json={"token": "old-token"})
    conn = db.connect(client.app.state.settings.db_path)
    conn.execute(
        "UPDATE connections SET garmin_is_cn = NULL "
        "WHERE user_id = 'u_local' AND provider = 'garmin'"
    )
    conn.commit()

    monkeypatch.setenv("GARMIN_IS_CN", "true")
    used = []

    def fake_loader(token_json, is_cn):
        used.append(is_cn)
        return token_json, token_json

    monkeypatch.setattr(api, "load_garmin_client_from_token", fake_loader)
    monkeypatch.setattr(api, "GarminSource", lambda client: client)

    assert api.get_source(user={"id": "u_local"}, conn=conn) == "old-token"
    conn.close()
    assert used == [True]


def test_ticket_endpoint_stores_china_region(client, monkeypatch):
    import json
    from types import SimpleNamespace

    import boxgrid.api as api

    fake = SimpleNamespace(
        get_user_profile=lambda: {"id": "123"},
        client=SimpleNamespace(
            dumps=lambda: json.dumps({"di_token": "t", "di_refresh_token": "r"})
        ),
    )
    seen = []
    monkeypatch.setattr(
        api,
        "load_garmin_client_from_ticket",
        lambda ticket, service_url, is_cn: seen.append(is_cn) or fake,
    )

    r = client.post(
        "/api/connections/garmin/ticket",
        json={"ticket": "ST-test", "service_url": "https://sso.garmin.cn/sso/embed"},
    )
    assert r.status_code == 200
    conn = db.connect(client.app.state.settings.db_path)
    row = conn.execute(
        "SELECT garmin_is_cn FROM connections "
        "WHERE user_id = 'u_local' AND provider = 'garmin'"
    ).fetchone()
    conn.close()
    assert seen == [True]
    assert row["garmin_is_cn"] == 1
