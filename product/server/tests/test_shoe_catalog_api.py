def test_match_endpoint_returns_full_model(client):
    response = client.get(
        "/api/shoe-models/match",
        params={"brand": "Qiaodan", "name": "飞影PB4", "generation": "4.0"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "matched"
    assert body["model"]["spec"]["paceSweet"] == {"fast": 240, "slow": 330}
    assert body["model"]["measurements"]
    assert body["model"]["sources"]


def test_ambiguous_and_not_found_are_explicit(client):
    conn = client.app.state.db
    conn.execute(
        "INSERT INTO shoe_models (id,brand_id,brand_name,series,series_key,generation,variant,release_year,surface,category,spec_json,confidence,reviewed_at,schema_version) "
        "SELECT 'anta.c202v6pro',brand_id,brand_name,series,series_key,generation,'pro',release_year,surface,category,spec_json,confidence,reviewed_at,schema_version "
        "FROM shoe_models WHERE id = 'anta.c202v6'"
    )
    conn.commit()
    ambiguous = client.get(
        "/api/shoe-models/match",
        params={"brand": "Anta", "name": "C202", "generation": "6"},
    )
    assert ambiguous.status_code == 200
    assert ambiguous.json()["status"] == "ambiguous"
    assert len(ambiguous.json()["candidates"]) == 2
    variants = {candidate["variant"] for candidate in ambiguous.json()["candidates"]}
    assert variants == {"standard", "pro"}
    missing = client.get(
        "/api/shoe-models/match", params={"brand": "Nike", "name": "不存在的鞋"}
    )
    assert missing.status_code == 200
    assert missing.json()["status"] == "not_found"
    assert missing.json()["model"] is None


def test_create_user_shoe_from_matched_model(client):
    response = client.post(
        "/api/shoes",
        json={"model_id": "qiaodan.pb4", "nickname": "比赛鞋", "size": "43"},
    )
    assert response.status_code == 201
    assert response.json()["shoe"]["model_id"] == "qiaodan.pb4"
    assert client.get("/api/bootstrap").json()["shoes"][0]["model"] is not None


def test_create_rejects_unknown_model(client):
    response = client.post("/api/shoes", json={"model_id": "not.real"})
    assert response.status_code == 404


def test_match_requires_name(client):
    response = client.get("/api/shoe-models/match", params={"brand": "Qiaodan"})
    assert response.status_code == 422


def test_match_requires_login(client):
    client.cookies.clear()
    response = client.get(
        "/api/shoe-models/match", params={"brand": "Qiaodan", "name": "飞影 PB 4.0"}
    )
    assert response.status_code == 401
