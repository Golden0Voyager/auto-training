from types import SimpleNamespace

from boxgrid.api import get_conn, get_source
from tests.fakes import FakeGarminSource


def test_bootstrap_empty(client):
    r = client.get("/api/bootstrap")
    assert r.status_code == 200
    body = r.json()
    assert body["profile"]["name"]
    assert body["shoes"] == []
    assert body["activities"] == []


def test_sync_endpoint_uses_fake_source(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    r = client.post("/api/sync/garmin")
    assert r.status_code == 200
    assert r.json()["activities"] == 2

    body = client.get("/api/bootstrap").json()
    assert len(body["shoes"]) == 2


def test_sync_auth_error_returns_401(client, monkeypatch):
    import boxgrid.api as api

    assert client.post(
        "/api/connections/garmin/token", json={"token": "{}"}
    ).status_code == 200

    def boom(*args, **kwargs):
        raise api.SyncAuthError("token expired")

    monkeypatch.setattr(api, "load_garmin_client_from_token", boom)
    r = client.post("/api/sync/garmin")
    assert r.status_code == 401
    assert "token expired" in r.json()["detail"]


def test_patch_shoe_persists_life(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    client.post("/api/sync/garmin")
    target = client.get("/api/bootstrap").json()["shoes"][0]

    r = client.patch("/api/shoes/" + target["id"], json={"life_km": 500})
    assert r.status_code == 200
    assert r.json()["shoe"]["life_km"] == 500


def test_patch_shoe_rejects_invalid_life(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    client.post("/api/sync/garmin")
    target = client.get("/api/bootstrap").json()["shoes"][0]

    for value in (0, -1, True, "500", "abc"):
        r = client.patch("/api/shoes/" + target["id"], json={"life_km": value})
        assert r.status_code == 422
    after = client.get("/api/bootstrap").json()["shoes"][0]
    assert after["life_km"] == target["life_km"]


def test_get_conn_returns_distinct_connections(client):
    request = SimpleNamespace(app=client.app)
    gen1 = get_conn(request)
    conn1 = next(gen1)
    gen2 = get_conn(request)
    conn2 = next(gen2)
    assert conn1 is not conn2
    conn1.close()
    conn2.close()
    gen1.close()
    gen2.close()
