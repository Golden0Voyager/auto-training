from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from boxgrid import db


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
             datetime.now(timezone.utc).isoformat()),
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
