from boxgrid.api import get_source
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
