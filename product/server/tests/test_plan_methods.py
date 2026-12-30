from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

from boxgrid import db
from boxgrid.plan_generate import _distances, _distances_for_method


def _connect(client: TestClient) -> sqlite3.Connection:
    return db.connect(client.app.state.settings.db_path)


def _set_profile(client: TestClient, profile: dict) -> None:
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO user_profiles (user_id, profile_json, updated_at) "
            "VALUES ('u_local', ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET profile_json = excluded.profile_json",
            (json.dumps(profile, ensure_ascii=False),
             datetime.now(UTC).isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def _monday(day: date) -> date:
    return day - timedelta(days=day.isoweekday() - 1)


def test_onboarding_defaults_training_method_and_persists_choice(client):
    body = {
        "profile": {
            "goal": {"type": "general"},
            "improve": ["endurance"],
            "level": {"weekly_km": 40, "days_per_week": 5},
        }
    }
    assert client.post("/api/onboarding", json=body).status_code == 200
    profile = client.get("/api/profile").json()["profile"]
    assert profile["training_method"] == "balanced"

    body["profile"]["training_method"] = "hansons"
    assert client.post("/api/onboarding", json=body).status_code == 200
    profile = client.get("/api/profile").json()["profile"]
    assert profile["training_method"] == "hansons"


def test_onboarding_rejects_unknown_and_ineligible_hansons(client):
    base = {
        "goal": {"type": "general"},
        "improve": ["endurance"],
        "level": {"weekly_km": 40, "days_per_week": 5},
    }
    r = client.post("/api/onboarding", json={"profile": {**base, "training_method": "magic"}})
    assert r.status_code == 422

    bad_days = {**base, "level": {"weekly_km": 40, "days_per_week": 4}, "training_method": "hansons"}
    assert client.post("/api/onboarding", json={"profile": bad_days}).status_code == 422
    bad_volume = {**base, "level": {"weekly_km": 20, "days_per_week": 5}, "training_method": "hansons"}
    assert client.post("/api/onboarding", json={"profile": bad_volume}).status_code == 422


def test_put_profile_updates_training_method_and_validates_value(client):
    r = client.put("/api/profile", json={"profile": {"training_method": "hansons"}})
    assert r.status_code == 200
    assert r.json()["profile"]["training_method"] == "hansons"

    r = client.put("/api/profile", json={"profile": {"training_method": "unknown"}})
    assert r.status_code == 422
    assert client.get("/api/profile").json()["profile"]["training_method"] == "hansons"


def test_generate_week_hansons_uses_hansons_structure_and_paces(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "training_method": "hansons",
        "level": {"weekly_km": 40, "days_per_week": 5},
        "paces": {
            "E": {"fast": 300, "slow": 330},
            "M": {"fast": 260, "slow": 270},
            "T": {"fast": 250, "slow": 260},
            "I": {"fast": 230, "slow": 240},
        },
    })
    r = client.post("/api/plans/generate/week")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["training_method"] == "hansons"
    assert "汉森" in body["draft"]["plan_name"]

    sessions = body["draft"]["weeks"][0]["sessions"]
    kinds = [s["type"] for s in sessions]
    assert kinds == ["interval", "easy", "tempo", "easy", "rest", "long", "rest"]
    by_type = {s["type"]: s for s in sessions if s["type"] != "easy"}
    assert by_type["tempo"]["target_pace"] == "4:20-4:30"
    assert by_type["interval"]["target_pace"] == "3:50-4:00"
    assert by_type["long"]["target_pace"] == "5:00-5:30"


def test_generate_week_hansons_rejects_ineligible_profile(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "training_method": "hansons",
        "level": {"weekly_km": 40, "days_per_week": 4},
    })
    r = client.post("/api/plans/generate/week")
    assert r.status_code == 422
    assert "汉森训练法" in r.json()["detail"]

    _set_profile(client, {
        "goal": {"type": "general"},
        "training_method": "hansons",
        "level": {"weekly_km": 20, "days_per_week": 5},
    })
    r = client.post("/api/plans/generate/week")
    assert r.status_code == 422
    assert "30" in r.json()["detail"]


def test_generate_race_hansons_caps_long_runs_and_keeps_quality_block(client):
    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    _set_profile(client, {
        "goal": {
            "type": "race",
            "race_distance": "full",
            "race_date": race_day.isoformat(),
        },
        "training_method": "hansons",
        "level": {"weekly_km": 50, "days_per_week": 6, "longest_km": 24},
        "paces": {
            "E": {"fast": 300, "slow": 330},
            "M": {"fast": 260, "slow": 270},
            "T": {"fast": 250, "slow": 260},
            "I": {"fast": 230, "slow": 240},
        },
    })
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["training_method"] == "hansons"
    assert "汉森" in body["draft"]["plan_name"]

    weeks = body["draft"]["weeks"]
    normal_week = weeks[0]["sessions"]
    kinds = [s["type"] for s in normal_week]
    assert kinds == ["interval", "easy", "tempo", "easy", "easy", "long", "rest"]
    tempo = next(s for s in normal_week if s["type"] == "tempo")
    assert tempo["target_pace"] == "4:20-4:30"

    long_distances = [
        s["distance_km"]
        for week in weeks[:-1]
        for s in week["sessions"]
        if s["type"] == "long" and s["distance_km"] is not None
    ]
    assert long_distances
    assert max(long_distances) <= 26
    for week in weeks[:-1]:
        week_kinds = [s["type"] for s in week["sessions"]]
        assert {"interval", "tempo", "long"} <= set(week_kinds)

    race_week_kinds = [s["type"] for s in weeks[-1]["sessions"]]
    assert "race" in race_week_kinds
    assert "interval" not in race_week_kinds
    assert "tempo" not in race_week_kinds
    assert "long" not in race_week_kinds


def test_generate_week_balanced_meta_marks_method(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 30, "days_per_week": 4},
    })
    body = client.post("/api/plans/generate/week").json()
    assert body["meta"]["training_method"] == "balanced"


def test_hansons_week_caps_long_run_by_race_distance(client):
    caps = {"full": 26.0, "half": 16.0, "other": 14.0}
    for kind, cap in caps.items():
        _set_profile(client, {
            "goal": {
                "type": "race",
                "race_distance": kind,
                "race_date": "2027-06-01",
            },
            "training_method": "hansons",
            "level": {"weekly_km": 90, "days_per_week": 5},
        })
        body = client.post("/api/plans/generate/week").json()
        long_sessions = [
            s for s in body["draft"]["weeks"][0]["sessions"]
            if s["type"] == "long"
        ]
        assert long_sessions
        assert long_sessions[0]["distance_km"] <= cap, kind


def test_hansons_race_caps_long_run_when_easy_runs_overflow(client):
    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    _set_profile(client, {
        "goal": {
            "type": "race",
            "race_distance": "half",
            "race_date": race_day.isoformat(),
        },
        "training_method": "hansons",
        "level": {"weekly_km": 80, "days_per_week": 6, "longest_km": 16},
        "paces": {"E": {"fast": 300, "slow": 330}, "M": {"fast": 260, "slow": 270}},
    })
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    long_distances = [
        s["distance_km"]
        for week in r.json()["draft"]["weeks"][:-1]
        for s in week["sessions"]
        if s["type"] == "long" and s["distance_km"] is not None
    ]
    assert long_distances
    assert max(long_distances) <= 16


def test_hansons_rejected_for_recovery_goal(client):
    base = {
        "goal": {"type": "recovery"},
        "training_method": "hansons",
        "level": {"weekly_km": 40, "days_per_week": 5},
    }
    assert client.post("/api/onboarding", json={"profile": base}).status_code == 422
    _set_profile(client, base)
    r = client.post("/api/plans/generate/week")
    assert r.status_code == 422
    assert "通用均衡" in r.json()["detail"]


def test_generate_race_hansons_rejects_ineligible_profile(client):
    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    profile = {
        "goal": {
            "type": "race",
            "race_distance": "full",
            "race_date": race_day.isoformat(),
        },
        "training_method": "hansons",
        "level": {"weekly_km": 20, "days_per_week": 5},
    }
    _set_profile(client, profile)
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 422
    assert "汉森训练法" in r.json()["detail"]


def test_distances_never_negative_when_reservations_exceed_budget():
    pattern = ["interval", "easy", "tempo", "easy", "easy", "long", "rest"]
    distances = _distances_for_method(pattern, 30, 24, "hansons", long_cap=26.0)
    assert all(value > 0 for value in distances.values())
    total = (
        distances["easy"] * pattern.count("easy")
        + distances["long"]
        + distances["tempo"]
        + distances["interval"]
    )
    assert total <= 30 + 1e-6

    small = _distances(["tempo", "easy", "rest", "long", "rest", "rest", "rest"], 10, 9)
    assert all(value >= 0 for value in small.values())


def test_generate_race_hansons_keeps_distances_non_negative(client):
    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    _set_profile(client, {
        "goal": {
            "type": "race",
            "race_distance": "full",
            "race_date": race_day.isoformat(),
        },
        "training_method": "hansons",
        "level": {"weekly_km": 30, "days_per_week": 6, "longest_km": 24},
    })
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    for week in r.json()["draft"]["weeks"]:
        for session in week["sessions"]:
            if session["type"] in ("easy", "long", "tempo", "interval"):
                assert session["distance_km"] > 0, week["focus"]


def _week_sessions_km(week: dict) -> float:
    return round(
        sum(s["distance_km"] or 0 for s in week["sessions"] if s["type"] != "race"), 1
    )


def test_generate_week_reports_actual_volume_when_caps_limit_target(client):
    _set_profile(client, {
        "goal": {"type": "race", "race_distance": "half", "race_date": "2027-06-01"},
        "training_method": "hansons",
        "level": {"weekly_km": 90, "days_per_week": 5},
    })
    body = client.post("/api/plans/generate/week").json()
    week = body["draft"]["weeks"][0]
    sessions_km = _week_sessions_km(week)
    assert sessions_km < 90
    assert body["meta"]["target_weekly_km"] == sessions_km
    assert f"{sessions_km:.1f}" in week["focus"]
    warnings = body["meta"]["warnings"]
    assert any("90" in warning and "上限" in warning for warning in warnings)
    assert abs(
        sum(s["distance_km"] or 0 for s in week["sessions"]) - sessions_km
    ) < 0.1


def test_generate_week_balanced_reaches_target_when_no_cap_blocks(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "level": {"weekly_km": 60, "days_per_week": 5},
    })
    body = client.post("/api/plans/generate/week").json()
    week = body["draft"]["weeks"][0]
    sessions_km = round(sum(s["distance_km"] or 0 for s in week["sessions"]), 1)
    assert body["meta"]["target_weekly_km"] == 60
    assert abs(sessions_km - 60) <= 0.1
    assert not body["meta"].get("warnings")


def test_generate_race_reports_actual_volume_when_caps_limit_target(client):
    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    _set_profile(client, {
        "goal": {
            "type": "race",
            "race_distance": "half",
            "race_date": race_day.isoformat(),
        },
        "training_method": "hansons",
        "level": {"weekly_km": 90, "days_per_week": 5, "longest_km": 16},
    })
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    body = r.json()
    weeks = body["draft"]["weeks"]
    actual = [_week_sessions_km(week) for week in weeks]
    assert body["meta"]["peak_weekly_km"] == max(actual)
    warnings = body["meta"]["warnings"]
    assert any("上限" in warning for warning in warnings)
    for week, km in zip(weeks, actual, strict=True):
        assert f"{km:.1f}" in week["focus"]


def test_generate_race_balanced_volume_focus_matches_sessions(client):
    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    _set_profile(client, {
        "goal": {
            "type": "race",
            "race_distance": "full",
            "race_date": race_day.isoformat(),
        },
        "level": {"weekly_km": 40, "days_per_week": 4, "longest_km": 24},
    })
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    body = r.json()
    for week in body["draft"]["weeks"]:
        claimed = float(re.search(r"周量约 ([\d.]+) km", week["focus"]).group(1))
        assert abs(claimed - _week_sessions_km(week)) <= 0.5, week["focus"]
    assert not any("上限" in warning for warning in body["meta"]["warnings"])


def test_hansons_week_long_cap_uses_other_cap_for_non_race_goal(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "training_method": "hansons",
        "level": {"weekly_km": 60, "days_per_week": 5},
    })
    body = client.post("/api/plans/generate/week").json()
    long_sessions = [
        s for s in body["draft"]["weeks"][0]["sessions"] if s["type"] == "long"
    ]
    assert long_sessions
    assert long_sessions[0]["distance_km"] <= 14


def _sunday_race_profile(weeks: int, run_days: int, method: str = "hansons") -> dict:
    race_day = _monday(date.today()) + timedelta(weeks=weeks - 1, days=6)
    profile = {
        "goal": {
            "type": "race",
            "race_distance": "half",
            "race_date": race_day.isoformat(),
        },
        "training_method": method,
        "level": {"weekly_km": 60, "days_per_week": run_days},
    }
    return profile


def test_generate_race_sunday_race_keeps_run_days_and_rest(client):
    for run_days in (5, 6):
        _set_profile(client, _sunday_race_profile(12, run_days))
        r = client.post("/api/plans/generate/race")
        assert r.status_code == 200, r.text
        race_week = r.json()["draft"]["weeks"][-1]["sessions"]
        kinds = [s["type"] for s in race_week]
        assert kinds.count("race") == 1
        assert kinds[6] == "race"
        running = [k for k in kinds if k not in ("rest", "strength")]
        assert len(running) == run_days, kinds
        assert kinds.count("rest") == 7 - run_days, kinds
        assert all(s["distance_km"] is None for s in race_week if s["type"] == "rest")


def test_generate_race_sunday_race_balanced_keeps_run_days(client):
    _set_profile(client, _sunday_race_profile(12, 4, method="balanced"))
    r = client.post("/api/plans/generate/race")
    assert r.status_code == 200, r.text
    kinds = [s["type"] for s in r.json()["draft"]["weeks"][-1]["sessions"]]
    assert kinds.count("race") == 1
    assert kinds[6] == "race"
    running = [k for k in kinds if k not in ("rest", "strength")]
    assert len(running) == 4, kinds
    assert kinds.count("rest") >= 3


def test_hansons_tempo_notes_match_marathon_pace(client):
    _set_profile(client, {
        "goal": {"type": "general"},
        "training_method": "hansons",
        "level": {"weekly_km": 40, "days_per_week": 5},
    })
    week = client.post("/api/plans/generate/week").json()["draft"]["weeks"][0]
    tempo_week = next(s for s in week["sessions"] if s["type"] == "tempo")
    assert tempo_week["notes"] == "马拉松配速节奏"

    race_day = _monday(date.today()) + timedelta(weeks=11, days=6)
    _set_profile(client, {
        "goal": {"type": "race", "race_distance": "full", "race_date": race_day.isoformat()},
        "training_method": "hansons",
        "level": {"weekly_km": 40, "days_per_week": 5, "longest_km": 16},
    })
    race = client.post("/api/plans/generate/race").json()["draft"]["weeks"][0]
    tempos = [s for s in race["sessions"] if s["type"] == "tempo"]
    assert tempos and all(s["notes"] == "马拉松配速节奏" for s in tempos)

    _set_profile(client, {
        "goal": {"type": "general"},
        "training_method": "balanced",
        "level": {"weekly_km": 40, "days_per_week": 4},
    })
    balanced = client.post("/api/plans/generate/week").json()["draft"]["weeks"][0]
    t_bal = next(s for s in balanced["sessions"] if s["type"] == "tempo")
    assert t_bal["notes"] == "乳酸阈值"
