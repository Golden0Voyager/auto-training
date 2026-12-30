from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from boxgrid import db
from boxgrid.plan_generate import _long_curve, _phases, _volume_curve

HARD_TYPES = {"tempo", "interval"}


def _connect(client):
    return db.connect(client.app.state.settings.db_path)


def _set_profile(client, profile: dict) -> None:
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO user_profiles (user_id, profile_json, updated_at) "
            "VALUES ('u_local', ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET profile_json = excluded.profile_json",
            (json.dumps(profile, ensure_ascii=False),
             datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def _monday(day: date) -> date:
    return day - timedelta(days=day.isoweekday() - 1)


def _race_profile(weeks: int = 12, **overrides) -> dict:
    race_day = _monday(date.today()) + timedelta(weeks=weeks - 1, days=6)
    profile = {
        "goal": {
            "type": "race",
            "race_distance": "full",
            "race_date": race_day.isoformat(),
        },
        "level": {"weekly_km": 40, "days_per_week": 4, "longest_km": 24},
        "paces": {"M": {"fast": 260, "slow": 275}},
    }
    profile.update(overrides)
    return profile


def _generate(client) -> dict:
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    return r.json()


def test_phases_split_training_weeks():
    assert _phases(12) == (
        ["base"] * 4 + ["build"] * 4 + ["peak"] * 2 + ["taper"] * 2
    )
    assert _phases(4) == ["base", "build", "taper", "taper"]


def test_volume_curve_progression_down_weeks_and_taper():
    phases = _phases(12)
    volumes = _volume_curve(phases, 40)
    assert volumes[0] == 40
    for index in range(1, len(volumes)):
        phase = phases[index]
        previous = volumes[index - 1]
        if phase == "taper":
            assert volumes[index] < previous
        elif (index + 1) % 4 == 0 and phase in ("base", "build"):
            assert abs(volumes[index] - previous * 0.8) < 1e-6
        else:
            assert previous < volumes[index] <= previous * 1.12 + 1e-6
    assert max(volumes) <= 40 * 1.5 + 1e-6
    assert volumes[-1] < volumes[-2] < max(volumes)


def test_long_curve_progression_cap_and_race_week():
    longs = _long_curve(_phases(12), 24, 32)
    assert longs[0] == 24
    assert longs[1] == 25
    assert longs[-1] is None
    peak = max(km for km in longs if km is not None)
    assert peak <= 32
    assert longs[3] < longs[2]


def test_generate_race_builds_periodized_plan(client):
    _set_profile(client, _race_profile())
    body = _generate(client)
    weeks = body["draft"]["weeks"]
    assert body["meta"]["weeks"] == 12
    assert len(weeks) == 12
    assert "基础期" in weeks[0]["focus"]
    assert "减量期" in weeks[-2]["focus"]
    assert "比赛周" in weeks[-1]["focus"]

    race_day = body["draft"]["race_date"]
    race_sessions = [
        s for s in weeks[-1]["sessions"] if s["type"] == "race"
    ]
    assert len(race_sessions) == 1
    assert race_sessions[0]["date"] == race_day
    assert race_sessions[0]["distance_km"] == 42.195

    for week in weeks:
        kinds = [s["type"] for s in week["sessions"]]
        assert len(kinds) == 7
        assert kinds.count("rest") >= 1
        assert len([k for k in kinds if k in HARD_TYPES]) <= 2


def test_generate_race_includes_strength_when_habit(client):
    profile = _race_profile()
    profile["level"]["strength"] = True
    _set_profile(client, profile)
    weeks = _generate(client)["draft"]["weeks"]
    for week in weeks[:-1]:
        kinds = [s["type"] for s in week["sessions"]]
        assert kinds.count("strength") == 1
        assert kinds.count("rest") >= 1


def test_generate_race_requires_race_goal(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 40, "days_per_week": 4},
    })
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 422


def test_generate_race_rejects_short_horizon_and_past_date(client):
    _set_profile(client, _race_profile(weeks=2))
    assert client.post("/api/plans/generate/race").status_code == 422

    profile = _race_profile()
    profile["goal"]["race_date"] = (date.today() - timedelta(days=1)).isoformat()
    _set_profile(client, profile)
    assert client.post("/api/plans/generate/race").status_code == 422


def test_generate_race_truncates_beyond_sixteen_weeks(client):
    _set_profile(client, _race_profile(weeks=20))
    body = _generate(client)
    assert body["meta"]["weeks"] == 16
    assert len(body["draft"]["weeks"]) == 16
    assert any("16 周" in warning for warning in body["meta"]["warnings"])
    for week in body["draft"]["weeks"]:
        assert "比赛周" not in week["focus"]
        assert "减量期" not in week["focus"]
        assert all(s["type"] != "race" for s in week["sessions"])


def test_generate_race_warns_on_aggressive_target(client):
    profile = _race_profile()
    profile["goal"]["target_time"] = "2:50:00"
    _set_profile(client, profile)
    body = _generate(client)
    assert any("目标激进" in warning for warning in body["meta"]["warnings"])


def test_confirm_generated_race_plan_activates(client):
    _set_profile(client, _race_profile())
    body = _generate(client)
    draft = body["draft"]
    r = client.post("/api/plans", json={"draft": draft, "source": "generated_race"})
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert plan["source"] == "generated_race"
    assert plan["status"] == "active"
    assert plan["race_date"] == draft["race_date"]
    assert len(plan["sessions"]) == 12 * 7

    active = client.get("/api/plans/active").json()["plan"]
    assert active["id"] == plan["id"]
