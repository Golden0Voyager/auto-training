def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok"}


def test_login_page(client):
    r = client.get("/login")
    assert r.status_code == 200
    assert "登录" in r.text
