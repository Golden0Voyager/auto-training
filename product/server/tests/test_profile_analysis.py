from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import boxgrid.api as api
from boxgrid import db
from boxgrid.activity_classifier import set_manual_classification
from boxgrid.profile_analysis import analyze_profile
from boxgrid.profile_service import load_profile, save_profile


def _iso(days_ago: float) -> str:
    moment = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


def _insert_run(
    conn,
    external_id,
    days_ago=None,
    distance_m=10000,
    duration_s=3600,
    pace=360,
    load=40,
    sport="run",
    started_at=None,
):
    started_at = started_at or _iso(days_ago)
    cur = conn.execute(
        "INSERT INTO activities (user_id, source, external_id, started_at, sport, "
        "distance_m, duration_s, avg_pace_s_per_km, training_load, created_at, updated_at) "
        "VALUES ('u_local', 'garmin', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            external_id,
            started_at,
            sport,
            distance_m,
            duration_s,
            pace,
            load,
            started_at,
            started_at,
        ),
    )
    conn.commit()
    return cur.lastrowid


def _seed_weeks(conn, weeks, per_week=4, distance_m=10000):
    offsets = [1, 3, 5, 6]
    ids = []
    for week in range(weeks):
        for idx in range(per_week):
            days_ago = week * 7 + offsets[idx % len(offsets)]
            distance = distance_m
            duration = 3600
            if week == 0 and idx == per_week - 1:
                distance = 24000
                duration = 7200
            ids.append(
                _insert_run(
                    conn,
                    f"seed-{week}-{idx}",
                    days_ago=days_ago,
                    distance_m=distance,
                    duration_s=duration,
                )
            )
    return ids


@pytest.fixture()
def seeded_profile(conn):
    return save_profile(
        conn,
        "u_local",
        {
            "goal": {"type": "general"},
            "improve": ["endurance"],
            "level": {"weekly_km": 40, "days_per_week": 4},
            "onboarding_completed_at": datetime.now(timezone.utc).isoformat(),
        },
    )


@pytest.fixture()
def seeded_runs(conn):
    return _seed_weeks(conn, weeks=8)


def _keys(items):
    return {item["key"] for item in items}


def test_analysis_reports_endurance_and_consistency(conn, seeded_profile, seeded_runs):
    result = analyze_profile(conn, "u_local")
    keys = {x["key"] for x in result["strengths"]}
    assert "endurance" in keys
    assert "consistency" in keys
    assert all(item["evidence"] for item in result["strengths"])


def test_analysis_returns_expected_sections(conn, seeded_profile, seeded_runs):
    result = analyze_profile(conn, "u_local")
    assert set(result) == {"strengths", "weaknesses", "metrics", "overrides"}
    assert result["overrides"] == {}


def test_every_finding_has_concrete_evidence(conn, seeded_profile, seeded_runs):
    result = analyze_profile(conn, "u_local")
    items = result["strengths"] + result["weaknesses"]
    assert items
    for item in items:
        assert item["label"]
        assert item["confidence"] in {"low", "medium", "high"}
        assert isinstance(item["evidence"], list) and item["evidence"]
        assert all(isinstance(line, str) and line for line in item["evidence"])


def test_metrics_include_volume_and_load(conn, seeded_profile, seeded_runs):
    metrics = analyze_profile(conn, "u_local")["metrics"]
    assert metrics["endurance_weekly_km"] == pytest.approx(43.5)
    assert metrics["endurance_longest_km"] == pytest.approx(24.0)
    assert metrics["consistency_weeks_with_runs"] == 8
    assert metrics["load_7d_km"] == pytest.approx(54.0)
    assert metrics["load_ratio"] == pytest.approx(54.0 / 43.5, abs=0.01)


def test_endurance_weakness_when_volume_is_low(conn, seeded_profile):
    for week in range(8):
        for idx in range(2):
            _insert_run(
                conn,
                f"low-{week}-{idx}",
                days_ago=week * 7 + 1 + idx * 2,
                distance_m=5000,
                duration_s=1800,
            )
    result = analyze_profile(conn, "u_local")
    endurance = next(
        item for item in result["weaknesses"] if item["key"] == "endurance"
    )
    assert endurance["evidence"]
    assert endurance["confidence"] != "low"


def test_endurance_low_confidence_below_two_weeks(conn, seeded_profile):
    for idx in range(3):
        _insert_run(
            conn,
            f"short-{idx}",
            days_ago=1 + idx * 2,
            distance_m=15000,
            duration_s=5400,
        )
    result = analyze_profile(conn, "u_local")
    endurance = next(
        item for item in result["weaknesses"] if item["key"] == "endurance"
    )
    assert endurance["confidence"] == "low"


def test_recent_local_run_counts_in_load_windows(conn, seeded_profile):
    local_now = datetime.now(ZoneInfo("Asia/Shanghai"))
    started_at = (local_now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S")
    _insert_run(conn, "recent-local", started_at=started_at)
    metrics = analyze_profile(conn, "u_local")["metrics"]
    assert metrics["load_7d_km"] == pytest.approx(10.0)
    assert metrics["load_28d_weekly_km"] == pytest.approx(2.5)
    assert metrics["endurance_longest_km"] == pytest.approx(10.0)
    assert metrics["consistency_weeks_with_runs"] == 1


def test_speed_strength_with_pb(conn, seeded_profile):
    save_profile(
        conn,
        "u_local",
        {"level": {"weekly_km": 40, "pb_distance_km": 10, "pb_time_s": 2700}},
    )
    result = analyze_profile(conn, "u_local")
    speed = next(item for item in result["strengths"] if item["key"] == "speed")
    assert "PB" in speed["evidence"][0]
    assert speed["confidence"] == "high"


def test_speed_strength_from_hard_frequency(conn, seeded_profile):
    for week in range(4):
        activity_id = _insert_run(
            conn,
            f"hard-{week}",
            days_ago=week * 7 + 2,
            distance_m=8000,
            duration_s=2400,
        )
        set_manual_classification(conn, "u_local", activity_id, "interval")
    result = analyze_profile(conn, "u_local")
    speed = next(item for item in result["strengths"] if item["key"] == "speed")
    assert "hard" in speed["evidence"][-1]


def test_single_hard_run_in_one_week_is_not_strength(conn, seeded_profile):
    activity_id = _insert_run(
        conn, "solo-hard", days_ago=2, distance_m=8000, duration_s=2400
    )
    set_manual_classification(conn, "u_local", activity_id, "interval")
    result = analyze_profile(conn, "u_local")
    speed = next(item for item in result["weaknesses"] if item["key"] == "speed")
    assert speed["confidence"] == "low"
    assert result["metrics"]["hard_runs_per_week"] == pytest.approx(0.25)


def test_speed_weakness_without_pb_or_hard(conn, seeded_profile):
    for week in range(4):
        _insert_run(conn, f"easy-{week}", days_ago=week * 7 + 2)
    result = analyze_profile(conn, "u_local")
    speed = next(item for item in result["weaknesses"] if item["key"] == "speed")
    assert speed["evidence"]


def test_unclassified_never_counts_as_hard(conn, seeded_profile):
    for week in range(4):
        for idx in range(2):
            _insert_run(
                conn,
                f"unclassified-{week}-{idx}",
                days_ago=week * 7 + 1 + idx * 2,
                distance_m=5000,
                duration_s=1800,
                pace=None,
                load=None,
            )
    result = analyze_profile(conn, "u_local")
    assert "speed" in _keys(result["weaknesses"])
    assert result["metrics"]["hard_runs_28d"] == 0
    rows = conn.execute(
        "SELECT DISTINCT run_type FROM activity_classifications"
    ).fetchall()
    assert [row["run_type"] for row in rows] == ["unclassified"]


def test_consistency_weakness_when_few_weeks_have_runs(conn, seeded_profile):
    for week in (0, 3, 6):
        _insert_run(conn, f"sparse-{week}", days_ago=week * 7 + 2)
    result = analyze_profile(conn, "u_local")
    consistency = next(
        item for item in result["weaknesses"] if item["key"] == "consistency"
    )
    assert "3" in consistency["evidence"][0]


def test_load_high_ratio_creates_weakness(conn, seeded_profile):
    for week in (1, 2, 3):
        _insert_run(conn, f"base-{week}", days_ago=week * 7 + 2)
    for idx in range(6):
        _insert_run(conn, f"spike-{idx}", days_ago=1 + idx * 0.8)
    result = analyze_profile(conn, "u_local")
    load = next(item for item in result["weaknesses"] if item["key"] == "load")
    assert load["label"] == "负荷偏高"
    assert load["evidence"]


def test_load_low_ratio_creates_weakness(conn, seeded_profile):
    for week in (1, 2, 3):
        for idx in range(6):
            _insert_run(
                conn,
                f"base-{week}-{idx}",
                days_ago=week * 7 + 1 + idx * 0.8,
            )
    result = analyze_profile(conn, "u_local")
    load = next(item for item in result["weaknesses"] if item["key"] == "load")
    assert load["label"] == "负荷偏低"
    assert load["evidence"]


def test_load_in_range_adds_no_finding(conn, seeded_profile):
    for week in range(4):
        _insert_run(conn, f"steady-{week}", days_ago=week * 7 + 2)
    result = analyze_profile(conn, "u_local")
    assert "load" not in _keys(result["strengths"])
    assert "load" not in _keys(result["weaknesses"])


@pytest.mark.parametrize(
    ("race_distance", "longest_km", "expect_weakness"),
    [
        ("10k", 6.0, True),
        ("10k", 8.0, False),
        ("half", 20.0, False),
        ("full", 20.0, True),
        (42.195, 20.0, True),
    ],
)
def test_race_readiness_compares_longest_to_target(
    conn, seeded_profile, race_distance, longest_km, expect_weakness
):
    save_profile(
        conn,
        "u_local",
        {"goal": {"type": "race", "race_distance": race_distance}},
    )
    _insert_run(
        conn,
        "longest",
        days_ago=3,
        distance_m=longest_km * 1000,
        duration_s=int(longest_km * 360),
    )
    result = analyze_profile(conn, "u_local")
    keys = _keys(result["weaknesses"])
    assert ("race_readiness" in keys) is expect_weakness
    if expect_weakness:
        item = next(x for x in result["weaknesses"] if x["key"] == "race_readiness")
        assert item["evidence"]


def test_no_race_goal_skips_race_readiness(conn, seeded_profile):
    _insert_run(conn, "short", days_ago=3, distance_m=5000, duration_s=1800)
    result = analyze_profile(conn, "u_local")
    assert "race_readiness" not in _keys(result["strengths"])
    assert "race_readiness" not in _keys(result["weaknesses"])


def test_analysis_recomputes_classifications_first(conn, seeded_profile):
    save_profile(
        conn,
        "u_local",
        {
            "paces_calibrated": True,
            "paces": {
                "E": {"fast": 300, "slow": 330},
                "M": {"fast": 260, "slow": 275},
                "T": {"fast": 250, "slow": 260},
                "I": {"fast": 225, "slow": 238},
            },
        },
    )
    for week in range(4):
        _insert_run(
            conn,
            f"fast-{week}",
            days_ago=week * 7 + 2,
            distance_m=8000,
            duration_s=1800,
            pace=240,
            load=None,
        )
    assert (
        conn.execute("SELECT COUNT(*) FROM activity_classifications").fetchone()[0]
        == 0
    )
    result = analyze_profile(conn, "u_local")
    assert "speed" in _keys(result["strengths"])
    assert result["metrics"]["hard_runs_28d"] == 4
    assert (
        conn.execute("SELECT COUNT(*) FROM activity_classifications").fetchone()[0]
        == 4
    )


def test_empty_user_gets_low_confidence_weaknesses(conn):
    result = analyze_profile(conn, "u_local")
    assert {"endurance", "speed", "consistency"} <= _keys(result["weaknesses"])
    endurance = next(item for item in result["weaknesses"] if item["key"] == "endurance")
    assert endurance["confidence"] == "low"
    assert all(item["evidence"] for item in result["weaknesses"])


def test_self_reported_level_is_low_confidence_baseline_without_watch(conn):
    save_profile(
        conn,
        "u_local",
        {
            "goal": {"type": "general"},
            "level": {"weekly_km": 40, "longest_km": 18, "days_per_week": 4},
            "onboarding_completed_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    result = analyze_profile(conn, "u_local")
    items = {
        item["key"]: item
        for item in result["strengths"] + result["weaknesses"]
    }
    assert {"endurance", "load", "consistency"} <= set(items)
    for key in ("endurance", "load", "consistency"):
        assert items[key]["confidence"] == "low"
        assert any("自报" in line for line in items[key]["evidence"])
    assert not any(
        item["confidence"] == "high"
        for item in result["strengths"] + result["weaknesses"]
    )
    assert result["metrics"]["self_reported_baseline"] is True
    assert result["metrics"]["self_reported_weekly_km"] == 40.0
    assert result["metrics"]["self_reported_days_per_week"] == 4.0


def test_self_reported_level_does_not_override_sufficient_history(conn):
    save_profile(
        conn,
        "u_local",
        {"goal": {"type": "general"}, "level": {"weekly_km": 80}},
    )
    _seed_weeks(conn, weeks=8)
    result = analyze_profile(conn, "u_local")
    endurance = next(
        item for item in result["strengths"] if item["key"] == "endurance"
    )
    assert endurance["confidence"] == "high"
    assert not any("自报" in line for line in endurance["evidence"])
    assert "self_reported_baseline" not in result["metrics"]


def _db_conn(client):
    return db.connect(client.app.state.settings.db_path)


def _seed_api_user(client):
    conn = _db_conn(client)
    try:
        save_profile(
            conn,
            "u_local",
            {
                "goal": {"type": "general"},
                "level": {"weekly_km": 20, "days_per_week": 3},
                "onboarding_completed_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        _insert_run(conn, "api-easy", days_ago=2)
    finally:
        conn.close()


def test_get_analysis_returns_payload(client):
    _seed_api_user(client)
    r = client.get("/api/profile/analysis")
    assert r.status_code == 200
    body = r.json()
    assert {"strengths", "weaknesses", "metrics", "overrides"} <= set(body)
    assert "speed" in _keys(body["weaknesses"])


def test_patch_analysis_override_hides_and_persists(client):
    _seed_api_user(client)
    r = client.patch(
        "/api/profile/analysis", json={"key": "speed", "accepted": False}
    )
    assert r.status_code == 200
    body = r.json()
    assert "speed" not in _keys(body["weaknesses"])
    assert body["overrides"]["speed"]["accepted"] is False

    conn = _db_conn(client)
    try:
        stored = load_profile(conn, "u_local")["analysis_overrides"]
    finally:
        conn.close()
    assert stored["speed"]["accepted"] is False

    again = client.get("/api/profile/analysis").json()
    assert "speed" not in _keys(again["weaknesses"])


def test_patch_analysis_override_can_be_restored(client):
    _seed_api_user(client)
    client.patch("/api/profile/analysis", json={"key": "speed", "accepted": False})
    r = client.patch(
        "/api/profile/analysis", json={"key": "speed", "accepted": True}
    )
    assert r.status_code == 200
    assert "speed" in _keys(r.json()["weaknesses"])
    assert "speed" not in r.json()["overrides"]


def test_patch_analysis_override_preserves_profile_fields(client):
    _seed_api_user(client)
    before = client.get("/api/profile").json()["profile"]
    r = client.patch(
        "/api/profile/analysis", json={"key": "speed", "accepted": False}
    )
    assert r.status_code == 200
    after = client.get("/api/profile").json()["profile"]
    assert after["goal"] == before["goal"]
    assert after["level"] == before["level"]
    assert after["onboarding_completed_at"] == before["onboarding_completed_at"]
    assert after["analysis_overrides"]["speed"]["accepted"] is False


def test_patch_analysis_maps_value_error_to_422(client, monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("unknown analysis key")

    monkeypatch.setattr(api, "set_analysis_override", boom)
    r = client.patch(
        "/api/profile/analysis", json={"key": "speed", "accepted": False}
    )
    assert r.status_code == 422


def test_patch_analysis_rejects_unknown_key(client):
    r = client.patch(
        "/api/profile/analysis", json={"key": "stability", "accepted": False}
    )
    assert r.status_code == 422
