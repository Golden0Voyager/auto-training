from boxgrid.api import get_source
from tests.fakes import FakeGarminSource


def test_export_contains_data_but_not_token(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    assert client.post("/api/sync/garmin").status_code == 200
    assert client.post(
        "/api/connections/garmin/token", json={"token": "secret-token"}
    ).status_code == 200

    r = client.get("/api/export")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["id"] == "u_local"
    assert body["shoes"]
    assert body["profile"]["name"]
    assert "secret-token" not in r.text


def test_delete_account_removes_data_and_session(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    assert client.post("/api/sync/garmin").status_code == 200

    assert client.delete("/api/account").status_code == 200
    assert client.get("/api/bootstrap").status_code == 401
