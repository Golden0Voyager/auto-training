from fastapi.testclient import TestClient

from boxgrid import auth, db
from boxgrid.api import get_source
from tests.fakes import FakeGarminSource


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


def test_bootstrap_requires_login(client):
    anonymous = TestClient(client.app)
    assert anonymous.get("/api/bootstrap").status_code == 401


def test_two_users_do_not_see_each_other(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    assert client.post("/api/sync/garmin").status_code == 200
    mine = client.get("/api/bootstrap").json()
    assert mine["shoes"]
    assert mine["activities"]

    other = _client_for(client.app, "u_other", "other@example.com")
    theirs = other.get("/api/bootstrap").json()
    assert theirs["shoes"] == []
    assert theirs["activities"] == []


def test_profile_is_per_user(client):
    body = {"profile": {"name": "A 跑者", "cadence": 176}}
    assert client.put("/api/profile", json=body).status_code == 200
    assert client.get("/api/profile").json()["profile"]["name"] == "A 跑者"

    other = _client_for(client.app, "u_other", "other@example.com")
    assert other.get("/api/profile").json()["profile"]["name"] == "跑者"
