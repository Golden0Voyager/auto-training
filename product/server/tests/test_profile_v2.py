from boxgrid import profile_service


def test_onboarding_saves_and_calibrates(client):
    body = {"profile": {
        "goal": {"type": "race", "race_distance": "10k"},
        "improve": ["endurance"],
        "level": {"weekly_km": 40, "longest_km": 18, "pb_distance_km": 10,
                  "pb_time_s": 2700, "days_per_week": 4},
        "timezone": "Asia/Shanghai",
    }}
    r = client.post("/api/onboarding", json=body)
    assert r.status_code == 200
    p = client.get("/api/profile").json()
    assert p["needs_onboarding"] is False
    assert p["profile"]["paces"]["T"] == {"fast": 265, "slow": 275}
    assert p["profile"]["paces_calibrated"] is True


def test_onboarding_requires_goal(client):
    r = client.post("/api/onboarding", json={"profile": {"improve": [], "level": {}}})
    assert r.status_code == 422


def test_profile_needs_onboarding_for_new_user(client):
    p = client.get("/api/profile").json()
    assert p["needs_onboarding"] is True
    assert client.get("/api/bootstrap").json()["needs_onboarding"] is True


def test_onboarding_without_pb_keeps_default_paces(client):
    body = {"profile": {
        "goal": {"type": "general"},
        "improve": [],
        "level": {"weekly_km": 20, "days_per_week": 3},
    }}
    assert client.post("/api/onboarding", json=body).status_code == 200
    p = client.get("/api/profile").json()
    assert p["needs_onboarding"] is False
    assert p["profile"]["paces"] == profile_service.DEFAULT_PROFILE["paces"]
    assert p["profile"]["paces_calibrated"] is False
    assert p["profile"]["timezone"] == "Asia/Shanghai"
    assert client.get("/api/bootstrap").json()["needs_onboarding"] is False


def test_onboarding_rejects_invalid_answers(client):
    base = {
        "goal": {"type": "general"},
        "improve": [],
        "level": {"weekly_km": 20, "days_per_week": 3},
    }
    for patch in (
        {"goal": {"type": "ultra"}},
        {"goal": {"type": "race"}},
        {"improve": "endurance"},
        {"level": {"weekly_km": -1, "days_per_week": 3}},
        {"level": {"weekly_km": 20, "days_per_week": 0}},
        {"level": {"weekly_km": 20, "days_per_week": 8}},
    ):
        body = {**base, **patch}
        assert client.post("/api/onboarding", json={"profile": body}).status_code == 422


def test_put_profile_merges_and_preserves_onboarding(client):
    body = {"profile": {
        "goal": {"type": "race", "race_distance": "10k"},
        "improve": ["endurance"],
        "level": {"weekly_km": 40, "pb_distance_km": 10, "pb_time_s": 2700,
                  "days_per_week": 4},
    }}
    assert client.post("/api/onboarding", json=body).status_code == 200

    r = client.put("/api/profile", json={"profile": {"name": "新名字"}})
    assert r.status_code == 200
    p = client.get("/api/profile").json()
    assert p["needs_onboarding"] is False
    assert p["profile"]["name"] == "新名字"
    assert p["profile"]["goal"]["type"] == "race"
    assert p["profile"]["paces"]["T"] == {"fast": 265, "slow": 275}
    assert p["profile"]["onboarding_completed_at"]


def test_calibrate_paces_10k():
    paces = profile_service.calibrate_paces(10, 2700)
    assert paces["E"] == {"fast": 335, "slow": 350}
    assert paces["M"] == {"fast": 295, "slow": 305}
    assert paces["T"] == {"fast": 265, "slow": 275}
    assert paces["I"] == {"fast": 245, "slow": 255}


def test_calibrate_paces_without_pb_returns_defaults():
    assert profile_service.calibrate_paces(None, None) == profile_service.DEFAULT_PROFILE["paces"]
    assert profile_service.calibrate_paces(10, None) == profile_service.DEFAULT_PROFILE["paces"]


def test_save_profile_merges_top_level_fields(conn):
    profile_service.save_profile(conn, "u_local", {
        "name": "A",
        "onboarding_completed_at": "2026-12-26T00:00:00+00:00",
        "analysis_overrides": {"stability": "ok"},
    })
    saved = profile_service.save_profile(conn, "u_local", {"cadence": 182})
    assert saved["name"] == "A"
    assert saved["cadence"] == 182
    assert saved["onboarding_completed_at"] == "2026-12-26T00:00:00+00:00"
    assert saved["analysis_overrides"] == {"stability": "ok"}
    assert profile_service.load_profile(conn, "u_local") == saved
