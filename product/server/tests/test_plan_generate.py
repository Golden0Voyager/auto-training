from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from boxgrid import db

HARD_TYPES = {"tempo", "interval"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _connect(client):
    return db.connect(client.app.state.settings.db_path)


def _set_profile(client, profile: dict) -> None:
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO user_profiles (user_id, profile_json, updated_at) "
            "VALUES ('u_local', ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET profile_json = excluded.profile_json",
            (json.dumps(profile, ensure_ascii=False), _now()),
        )
        conn.commit()
    finally:
        conn.close()


def _add_run(client, days_ago: int, km: float) -> None:
    started = (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO activities (user_id, source, external_id, started_at, sport, "
            "distance_m, duration_s, created_at, updated_at) "
            "VALUES ('u_local', 'garmin', ?, ?, 'run', ?, 3000, ?, ?)",
            (f"run-{days_ago}-{km}", started, km * 1000, _now(), _now()),
        )
        conn.commit()
    finally:
        conn.close()


def _generate(client) -> dict:
    r = client.post("/api/plans/generate/week")
    assert r.status_code == 200, r.text
    return r.json()


def _kinds(body: dict) -> list[str]:
    return [s["type"] for s in body["draft"]["weeks"][0]["sessions"]]


def test_generate_week_uses_self_reported_baseline(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 30, "days_per_week": 4},
        "paces": {"E": {"fast": 300, "slow": 330}, "T": {"fast": 250, "slow": 260}},
    })
    body = _generate(client)
    assert body["meta"]["basis"] == "self_reported"
    assert body["meta"]["target_weekly_km"] == 30

    sessions = body["draft"]["weeks"][0]["sessions"]
    assert len(sessions) == 7
    assert [s["type"] for s in sessions] == [
        "tempo", "easy", "rest", "easy", "long", "rest", "rest",
    ]
    by_type: dict[str, list[dict]] = {}
    for session in sessions:
        by_type.setdefault(session["type"], []).append(session)
    assert by_type["long"][0]["distance_km"] == 10.5
    assert by_type["tempo"][0]["distance_km"] == 4.5
    assert all(s["distance_km"] == 7.5 for s in by_type["easy"])
    assert by_type["tempo"][0]["target_pace"] == "4:10-4:20"
    assert by_type["easy"][0]["target_pace"] == "5:00-5:30"
    assert all(s["distance_km"] is None for s in by_type["rest"])

    dates = [date.fromisoformat(s["date"]) for s in sessions]
    assert dates[0] >= date.today()
    assert all(
        later - earlier == timedelta(days=1)
        for earlier, later in zip(dates, dates[1:], strict=False)
    )


def test_generate_week_scales_recent_volume_by_ten_percent(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 50, "days_per_week": 4},
    })
    for ago in (2, 9, 16, 23):
        _add_run(client, ago, 20)
    body = _generate(client)
    assert body["meta"]["basis"] == "recent_28d"
    assert body["meta"]["baseline_weekly_km"] == 20
    assert body["meta"]["target_weekly_km"] == 22


def test_generate_week_low_volume_has_no_hard_sessions(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 50, "days_per_week": 5},
    })
    _add_run(client, 3, 10)
    body = _generate(client)
    kinds = _kinds(body)
    assert body["meta"]["basis"] == "recent_28d"
    assert not HARD_TYPES & set(kinds)
    assert kinds.count("rest") >= 1


def test_generate_week_without_data_returns_422(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 0, "days_per_week": 3},
    })
    r = client.post("/api/plans/generate/week")
    assert r.status_code == 422
    assert "数据不足" in r.json()["detail"]


def test_generate_week_recovery_goal_has_no_hard_sessions(client):
    _set_profile(client, {
        "goal": {"type": "recovery"},
        "level": {"weekly_km": 40, "days_per_week": 5},
    })
    kinds = _kinds(_generate(client))
    assert not HARD_TYPES & set(kinds)
    assert kinds.count("rest") >= 1


def test_generate_week_limits_to_six_run_days(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 60, "days_per_week": 7},
    })
    body = _generate(client)
    kinds = _kinds(body)
    assert kinds.count("rest") == 1
    assert body["meta"]["run_days"] == 6
    assert len([k for k in kinds if k in HARD_TYPES]) <= 2
    assert all(
        not (a in HARD_TYPES and b in HARD_TYPES)
        for a, b in zip(kinds, kinds[1:], strict=False)
    )


def test_generate_week_includes_race_date_for_race_goal(client):
    _set_profile(client, {
        "goal": {"type": "race", "race_distance": "full", "race_date": "2027-03-01"},
        "level": {"weekly_km": 30, "days_per_week": 3},
    })
    body = _generate(client)
    assert body["draft"]["race_date"] == "2027-03-01"


def test_confirm_generated_week_plan_activates(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 30, "days_per_week": 4},
    })
    draft = _generate(client)["draft"]
    r = client.post("/api/plans", json={"draft": draft, "source": "generated_week"})
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert plan["source"] == "generated_week"
    assert plan["status"] == "active"
    assert len(plan["sessions"]) == 7

    active = client.get("/api/plans/active").json()["plan"]
    assert active["id"] == plan["id"]

    today = client.get("/api/today").json()
    assert today["mode"] == "planned"
    assert today["session"]["type"] == "tempo"
