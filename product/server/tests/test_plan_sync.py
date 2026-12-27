import json
import pathlib
from datetime import datetime, timedelta, timezone

import pytest

from boxgrid import db
from boxgrid.api import get_source
from boxgrid.garmin_source import SyncAuthError
from boxgrid.plan_sync import (
    PlanSyncResult,
    get_active_plan,
    normalize_scheduled_workout,
    sync_garmin_plans,
)
from tests.fakes import FakeGarminSource

FIX = pathlib.Path(__file__).parent / "fixtures"

STRENGTH_KEYS = {"strength_training"}
RUNNING_KEYS = {"running"}


class FakePlanSource:
    def __init__(self, scenario="strength_only", plans=None, tasks=None, details=None):
        self.scenario = scenario
        self.items = json.loads(
            (FIX / "garmin_scheduled_workouts.json").read_text()
        )
        self.plans = plans if plans is not None else {"trainingPlanList": []}
        self.tasks = tasks or []
        self.details = details or {}
        self.detail_calls = []
        self.scheduled_calls = []

    def fetch_active_plans(self, cdate):
        return self.plans

    def fetch_training_plan_tasks(self, plan_id):
        return self.tasks

    def fetch_scheduled_workouts(self, start, end):
        self.scheduled_calls.append((start, end))
        if self.scenario == "empty":
            return []
        if self.scenario == "strength_only":
            return [
                item
                for item in self.items
                if item["workout"]["sportType"]["sportTypeKey"] in STRENGTH_KEYS
            ]
        if self.scenario == "running":
            return [
                item
                for item in self.items
                if item["workout"]["sportType"]["sportTypeKey"] in RUNNING_KEYS
            ]
        return list(self.items)

    def fetch_scheduled_workout_detail(self, scheduled_id):
        self.detail_calls.append(str(scheduled_id))
        return self.details.get(str(scheduled_id))


@pytest.fixture()
def fake_plan_source():
    return FakePlanSource("strength_only")


ACTIVE_PLANS = {
    "trainingPlanList": [
        {
            "trainingPlanId": 424242,
            "trainingPlanName": "半马 12 周",
            "startDate": "2026-12-21",
            "endDate": "2027-03-14",
            "currentWeek": 2,
        }
    ]
}

ACTIVE_TASKS = [
    {
        "taskId": 7001,
        "taskDate": "2026-12-22",
        "workout": {
            "workoutId": 8001,
            "workoutName": "轻松跑 8K",
            "sportType": {"sportTypeKey": "running"},
            "estimatedDistanceInMeters": 8000,
            "estimatedDurationInSecs": 2880,
            "avgTrainingSpeed": 2.7778,
            "description": "放松跑",
        },
    },
    {
        "taskId": 7002,
        "taskDate": "2026-12-23",
        "workout": {
            "workoutId": 8002,
            "workoutName": "力量核心",
            "sportType": {"sportTypeKey": "strength_training"},
            "estimatedDurationInSecs": 1800,
        },
    },
    {
        "taskId": 7003,
        "taskDate": "2026-12-24",
        "workout": {
            "workoutId": 8003,
            "workoutName": "长距离 18K",
            "sportType": {"sportTypeKey": "running"},
            "estimatedDistanceInMeters": 18000,
            "estimatedDurationInSecs": 6300,
        },
    },
    {
        "taskId": 7004,
        "taskDate": "2026-12-28",
        "workout": {
            "workoutId": 8004,
            "workoutName": "轻松跑 10K",
            "sportType": {"sportTypeKey": "running"},
            "estimatedDistanceInMeters": 10000,
            "estimatedDurationInSecs": 3600,
        },
    },
    {
        "taskId": 7005,
        "taskDate": "2026-12-26",
        "workoutName": "节奏跑 5K",
        "sportTypeKey": "running",
        "distanceInMeters": 5000,
        "durationInSecs": 1800,
    },
]


def _insert_activity(conn, external_id="act-1"):
    now = "2026-12-29T07:00:00"
    cur = conn.execute(
        "INSERT INTO activities (user_id, source, external_id, started_at, sport, "
        "distance_m, duration_s, created_at, updated_at) "
        "VALUES ('u_local', 'garmin', ?, ?, 'run', 10000, 3600, ?, ?)",
        (external_id, now, now, now),
    )
    conn.commit()
    return cur.lastrowid


def _session_rows(conn):
    return {
        row["external_id"]: row
        for row in conn.execute("SELECT * FROM plan_sessions").fetchall()
    }


def test_sync_strength_only_does_not_create_running_sessions(conn, fake_plan_source):
    result = sync_garmin_plans(conn, "u_local", fake_plan_source)
    assert result.sessions == 2
    assert result.running_sessions == 0
    assert result.strength_sessions == 2
    assert result.active_plan_found is False


def test_sync_running_missing_distance_degrades(conn, fake_plan_source):
    result = sync_garmin_plans(conn, "u_local", fake_plan_source)
    rows = conn.execute("SELECT distance_km FROM plan_sessions").fetchall()
    assert any(row["distance_km"] is None for row in rows)


def test_strength_only_creates_readable_read_only_plan(conn, fake_plan_source):
    result = sync_garmin_plans(conn, "u_local", fake_plan_source)
    assert isinstance(result, PlanSyncResult)

    plan = conn.execute(
        "SELECT * FROM training_plans WHERE id = ?", (result.plan_id,)
    ).fetchone()
    assert plan["user_id"] == "u_local"
    assert plan["source"] == "garmin_scheduled"
    assert plan["read_only"] == 1
    assert plan["status"] == "active"
    assert plan["name"]
    assert plan["start_date"] == "2026-12-28"
    assert plan["end_date"] == "2026-12-30"

    rows = conn.execute("SELECT * FROM plan_sessions").fetchall()
    assert {row["user_id"] for row in rows} == {"u_local"}
    assert {row["session_type"] for row in rows} == {"strength"}
    assert {row["plan_id"] for row in rows} == {result.plan_id}


def test_sync_running_sessions_normalizes_fields(conn):
    source = FakePlanSource("running")
    result = sync_garmin_plans(conn, "u_local", source)

    assert result.sessions == 2
    assert result.running_sessions == 2
    assert result.strength_sessions == 0

    rows = _session_rows(conn)
    interval = rows["9201"]
    assert interval["session_type"] == "interval"
    assert interval["date"] == "2026-12-29"
    assert interval["day_of_week"] == 2
    assert interval["distance_km"] == 10.0
    assert interval["duration_min"] == 60.0
    assert interval["target_pace"] == "6:00"
    assert interval["intensity"] == "hard"
    assert interval["notes"] == "热身 2 km + 6×800 m"

    tempo = rows["9202"]
    assert tempo["session_type"] == "tempo"
    assert tempo["date"] == "2026-12-31"
    assert tempo["distance_km"] is None
    assert tempo["duration_min"] == 50.0
    assert tempo["target_pace"] is None
    assert source.detail_calls == ["9202"]


def test_missing_distance_uses_detail_when_available(conn):
    source = FakePlanSource(
        "running",
        details={
            "9202": {
                "calendarDate": "2026-12-31",
                "workoutScheduleId": 9202,
                "workout": {
                    "workoutName": "节奏跑",
                    "sportType": {"sportTypeKey": "running"},
                    "estimatedDistanceInMeters": 12000,
                    "estimatedDurationInSecs": 3000,
                },
            }
        },
    )
    sync_garmin_plans(conn, "u_local", source)
    row = _session_rows(conn)["9202"]
    assert row["distance_km"] == 12.0


def test_detail_failure_does_not_abort_sync(conn):
    class DetailBoomSource(FakePlanSource):
        def fetch_scheduled_workout_detail(self, scheduled_id):
            raise RuntimeError("detail unavailable")

    result = sync_garmin_plans(conn, "u_local", DetailBoomSource("running"))
    assert result.sessions == 2
    assert result.errors
    assert _session_rows(conn)["9202"]["distance_km"] is None


def test_normalize_scheduled_workout_type_mapping():
    base = json.loads((FIX / "garmin_scheduled_workouts.json").read_text())[2]
    cases = {
        "轻松跑 8K": "easy",
        "间歇跑 6x800": "interval",
        "节奏跑 10K": "tempo",
        "周日长距离 24K": "long",
    }
    for name, expected in cases.items():
        item = json.loads(json.dumps(base))
        item["workout"]["workoutName"] = name
        session = normalize_scheduled_workout(item)
        assert session["session_type"] == expected

    strength = json.loads(
        (FIX / "garmin_scheduled_workouts.json").read_text()
    )[0]
    assert normalize_scheduled_workout(strength)["session_type"] == "strength"


def test_normalize_scheduled_workout_requires_date_and_sport():
    with pytest.raises(ValueError):
        normalize_scheduled_workout(
            {"workout": {"sportType": {"sportTypeKey": "running"}}}
        )
    with pytest.raises(ValueError):
        normalize_scheduled_workout({"calendarDate": "2026-12-29", "workout": {}})


def test_sync_active_plan_normalizes_tasks(conn):
    source = FakePlanSource(plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS)
    result = sync_garmin_plans(conn, "u_local", source)

    assert result.active_plan_found is True
    assert result.sessions == 5
    assert result.running_sessions == 4
    assert result.strength_sessions == 1
    assert source.scheduled_calls == []

    plan = conn.execute("SELECT * FROM training_plans").fetchone()
    assert plan["source"] == "garmin_active"
    assert plan["external_id"] == "424242"
    assert plan["read_only"] == 1
    assert plan["status"] == "active"
    assert plan["name"] == "半马 12 周"
    assert plan["start_date"] == "2026-12-21"
    assert plan["end_date"] == "2027-03-14"
    assert plan["current_week"] == 2
    assert plan["id"] == result.plan_id

    rows = conn.execute(
        "SELECT * FROM plan_sessions ORDER BY date, external_id"
    ).fetchall()
    assert [row["session_type"] for row in rows] == [
        "easy",
        "strength",
        "long",
        "tempo",
        "easy",
    ]
    assert rows[0]["day_of_week"] == 2
    assert rows[0]["week_index"] == 1
    assert rows[-1]["date"] == "2026-12-28"
    assert rows[-1]["week_index"] == 2
    assert rows[3]["target_pace"] == "6:00"


def test_incomplete_active_plan_falls_back_to_scheduled(conn):
    source = FakePlanSource(
        "strength_only",
        plans={"trainingPlanList": [{"trainingPlanName": "Broken plan"}]},
    )
    result = sync_garmin_plans(conn, "u_local", source)

    assert result.active_plan_found is False
    assert result.sessions == 2
    assert result.strength_sessions == 2
    assert result.errors
    assert len(source.scheduled_calls) == 1
    plan = conn.execute("SELECT * FROM training_plans").fetchone()
    assert plan["source"] == "garmin_scheduled"


def test_active_parse_failure_keeps_last_known_good_plan(conn):
    sync_garmin_plans(
        conn, "u_local", FakePlanSource(plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS)
    )

    broken = FakePlanSource(
        "empty",
        plans={"trainingPlanList": [{"trainingPlanName": "Broken plan"}]},
    )
    result = sync_garmin_plans(conn, "u_local", broken)

    assert result.active_plan_found is False
    assert result.errors
    assert any("kept previous active plan" in error for error in result.errors)
    statuses = _garmin_statuses(conn)
    assert statuses["garmin_active"] == "active"
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM plan_sessions WHERE source = 'garmin_active'"
        ).fetchone()[0]
        == 5
    )


def test_partial_active_tasks_keep_valid_sessions(conn):
    broken = {
        "taskDate": "not-a-date",
        "workoutName": "坏课",
        "sportType": {"sportTypeKey": "running"},
    }
    source = FakePlanSource(plans=ACTIVE_PLANS, tasks=[ACTIVE_TASKS[0], broken])
    result = sync_garmin_plans(conn, "u_local", source)

    assert result.active_plan_found is True
    assert result.sessions == 1
    assert result.errors
    assert conn.execute("SELECT COUNT(*) FROM plan_sessions").fetchone()[0] == 1


def test_no_active_plan_and_no_scheduled_workouts_returns_empty(conn):
    source = FakePlanSource("empty", plans={"trainingPlanList": []})
    result = sync_garmin_plans(conn, "u_local", source)

    assert result.plan_id is None
    assert result.sessions == 0
    assert result.running_sessions == 0
    assert result.strength_sessions == 0
    assert result.active_plan_found is False
    assert conn.execute("SELECT COUNT(*) FROM training_plans").fetchone()[0] == 0


def test_resync_replaces_sessions_and_relinks_completed(conn):
    source = FakePlanSource("running")
    sync_garmin_plans(conn, "u_local", source)
    activity_id = _insert_activity(conn)
    conn.execute(
        "UPDATE plan_sessions SET completed_activity_id = ? WHERE external_id = '9201'",
        (activity_id,),
    )
    conn.commit()

    sync_garmin_plans(conn, "u_local", source)
    assert _session_rows(conn)["9201"]["completed_activity_id"] == activity_id
    assert conn.execute("SELECT COUNT(*) FROM plan_sessions").fetchone()[0] == 2

    source.items[2]["workoutScheduleId"] = 9301
    sync_garmin_plans(conn, "u_local", source)
    rows = _session_rows(conn)
    assert "9201" not in rows
    assert rows["9301"]["completed_activity_id"] == activity_id
    assert conn.execute("SELECT COUNT(*) FROM plan_sessions").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM training_plans").fetchone()[0] == 1


def test_resync_removes_stale_scheduled_sessions(conn):
    source = FakePlanSource("running")
    sync_garmin_plans(conn, "u_local", source)
    source.items.pop(2)
    result = sync_garmin_plans(conn, "u_local", source)

    assert result.sessions == 1
    assert set(_session_rows(conn)) == {"9202"}


def test_sync_never_writes_other_users_rows(conn):
    conn.execute(
        "INSERT INTO users (id, email, created_at) VALUES ('u_other', 'o@example.com', '2026-12-22T00:00:00')"
    )
    conn.commit()
    sync_garmin_plans(conn, "u_local", FakePlanSource("strength_only"))

    assert {row["user_id"] for row in conn.execute("SELECT user_id FROM training_plans")} == {
        "u_local"
    }
    assert {row["user_id"] for row in conn.execute("SELECT user_id FROM plan_sessions")} == {
        "u_local"
    }


def test_new_active_plan_archives_previous_active_plan(conn):
    first = FakePlanSource(plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS)
    sync_garmin_plans(conn, "u_local", first)
    assert first.scheduled_calls == []

    second_plans = json.loads(json.dumps(ACTIVE_PLANS))
    second_plans["trainingPlanList"][0]["trainingPlanId"] = 434343
    second_plans["trainingPlanList"][0]["trainingPlanName"] = "全马 16 周"
    sync_garmin_plans(
        conn, "u_local", FakePlanSource(plans=second_plans, tasks=ACTIVE_TASKS)
    )

    statuses = {
        row["external_id"]: row["status"]
        for row in conn.execute("SELECT * FROM training_plans").fetchall()
    }
    assert statuses == {"424242": "completed", "434343": "active"}


def test_missing_active_plan_archives_previous(conn):
    sync_garmin_plans(conn, "u_local", FakePlanSource(plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS))
    sync_garmin_plans(conn, "u_local", FakePlanSource("running"))

    statuses = {
        row["source"]: row["status"]
        for row in conn.execute("SELECT * FROM training_plans").fetchall()
    }
    assert statuses["garmin_active"] == "completed"
    assert statuses["garmin_scheduled"] == "active"
    active = get_active_plan(conn, "u_local")
    assert active["source"] == "garmin_scheduled"


def test_plan_sync_api_and_active_plan(client):
    client.app.dependency_overrides[get_source] = lambda: FakePlanSource("running")

    r = client.post("/api/plans/sync-garmin")
    assert r.status_code == 200
    body = r.json()
    assert body["sessions"] == 2
    assert body["running_sessions"] == 2
    assert body["strength_sessions"] == 0
    assert body["active_plan_found"] is False
    assert body["errors"] == []

    r = client.get("/api/plans/active")
    assert r.status_code == 200
    plan = r.json()["plan"]
    assert plan["source"] == "garmin_scheduled"
    assert plan["read_only"] is True
    assert plan["sessions"]
    assert len(plan["sessions"]) == 2
    assert {session["session_type"] for session in plan["sessions"]} == {
        "interval",
        "tempo",
    }


def test_active_plan_api_prefers_garmin_active(client):
    client.app.dependency_overrides[get_source] = lambda: FakePlanSource("running")
    assert client.post("/api/plans/sync-garmin").status_code == 200
    assert client.get("/api/plans/active").json()["plan"]["source"] == "garmin_scheduled"

    client.app.dependency_overrides[get_source] = lambda: FakePlanSource(
        plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS
    )
    assert client.post("/api/plans/sync-garmin").status_code == 200

    plan = client.get("/api/plans/active").json()["plan"]
    assert plan["source"] == "garmin_active"
    assert plan["read_only"] is True
    assert len(plan["sessions"]) == 5


def test_active_plan_api_empty(client):
    r = client.get("/api/plans/active")
    assert r.status_code == 200
    assert r.json() == {"plan": None}


def test_plan_sync_auth_error_returns_401(client):
    class AuthErrorSource(FakePlanSource):
        def fetch_active_plans(self, cdate):
            raise SyncAuthError("token expired")

    client.app.dependency_overrides[get_source] = lambda: AuthErrorSource()
    r = client.post("/api/plans/sync-garmin")
    assert r.status_code == 401
    assert "token expired" in r.json()["detail"]


def test_activity_sync_runs_classification(client):
    class RecentRunSource(FakeGarminSource):
        def fetch_activities(self, start_date, end_date):
            started = (
                datetime.now(timezone.utc) - timedelta(days=2)
            ).strftime("%Y-%m-%d %H:%M:%S")
            return [
                {
                    "activityId": 555111,
                    "startTimeLocal": started,
                    "activityType": {"typeKey": "running"},
                    "activityName": "easy 8k",
                    "distance": 8000.0,
                    "duration": 2880.0,
                    "averageSpeed": 2.7778,
                    "activityTrainingLoad": 50,
                }
            ]

        def fetch_activity_detail(self, activity_id):
            return {"summary": {}, "splits": None}

        def fetch_activity_gear(self, activity_id):
            return []

        def fetch_gear(self):
            return []

    client.app.dependency_overrides[get_source] = lambda: RecentRunSource()
    r = client.post("/api/sync/garmin")
    assert r.status_code == 200

    conn = db.connect(client.app.state.settings.db_path)
    try:
        row = conn.execute(
            "SELECT ac.source FROM activity_classifications ac "
            "JOIN activities a ON a.id = ac.activity_id "
            "WHERE a.external_id = '555111' AND a.user_id = 'u_local'"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row["source"] == "heuristic"


def test_resync_drops_completed_link_when_session_moves(conn):
    source = FakePlanSource("running")
    sync_garmin_plans(conn, "u_local", source)
    activity_id = _insert_activity(conn, "act-moved")
    conn.execute(
        "UPDATE plan_sessions SET completed_activity_id = ? WHERE external_id = '9201'",
        (activity_id,),
    )
    conn.commit()

    source.items[2]["calendarDate"] = "2027-01-05"
    sync_garmin_plans(conn, "u_local", source)

    row = _session_rows(conn)["9201"]
    assert row["date"] == "2027-01-05"
    assert row["completed_activity_id"] is None


def _garmin_statuses(conn):
    return {
        row["source"]: row["status"]
        for row in conn.execute(
            "SELECT source, status FROM training_plans "
            "WHERE source IN ('garmin_active', 'garmin_scheduled')"
        )
    }


def test_scheduled_then_active_leaves_single_active_plan(conn):
    sync_garmin_plans(conn, "u_local", FakePlanSource("running"))
    assert _garmin_statuses(conn) == {"garmin_scheduled": "active"}

    sync_garmin_plans(
        conn, "u_local", FakePlanSource(plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS)
    )

    statuses = _garmin_statuses(conn)
    assert statuses == {"garmin_scheduled": "completed", "garmin_active": "active"}
    assert list(statuses.values()).count("active") == 1
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM plan_sessions WHERE source = 'garmin_scheduled'"
        ).fetchone()[0]
        == 2
    )


def test_scheduled_sync_while_active_plan_exists_is_archived(conn):
    sync_garmin_plans(
        conn, "u_local", FakePlanSource(plans=ACTIVE_PLANS, tasks=ACTIVE_TASKS)
    )

    class ActiveFetchErrorSource(FakePlanSource):
        def fetch_active_plans(self, cdate):
            raise RuntimeError("active plans temporarily unavailable")

    result = sync_garmin_plans(conn, "u_local", ActiveFetchErrorSource("running"))

    assert result.active_plan_found is False
    assert result.sessions == 2
    assert result.errors
    statuses = _garmin_statuses(conn)
    assert statuses == {"garmin_active": "active", "garmin_scheduled": "archived"}
    assert list(statuses.values()).count("active") == 1
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM plan_sessions WHERE source = 'garmin_active'"
        ).fetchone()[0]
        == 5
    )
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM plan_sessions WHERE source = 'garmin_scheduled'"
        ).fetchone()[0]
        == 2
    )
