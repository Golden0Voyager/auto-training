from __future__ import annotations

from datetime import datetime, timedelta, timezone

from boxgrid.plan_match import match_plan_activities

DAY = "2026-12-28"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _insert_plan(conn, plan_id="manual:u_local:match") -> str:
    now = _now()
    conn.execute(
        "INSERT INTO training_plans "
        "(id, user_id, source, name, start_date, status, read_only, "
        "created_at, updated_at) "
        "VALUES (?, 'u_local', 'manual', '匹配计划', ?, 'active', 0, ?, ?)",
        (plan_id, DAY, now, now),
    )
    conn.commit()
    return plan_id


def _insert_session(
    conn,
    plan_id,
    session_id="manual:u_local:match:s1",
    *,
    session_type="easy",
    distance_km=10,
    date_value=DAY,
    day_of_week=1,
    week_index=1,
):
    now = _now()
    conn.execute(
        "INSERT INTO plan_sessions "
        "(id, plan_id, user_id, week_index, day_of_week, date, session_type, "
        "distance_km, intensity, source, confirmed, created_at, updated_at) "
        "VALUES (?, ?, 'u_local', ?, ?, ?, ?, ?, 'easy', 'manual', 1, ?, ?)",
        (
            session_id,
            plan_id,
            week_index,
            day_of_week,
            date_value,
            session_type,
            distance_km,
            now,
            now,
        ),
    )
    conn.commit()
    return session_id


def _insert_activity(
    conn,
    external_id="act-1",
    *,
    started_at=f"{DAY}T07:00:00",
    distance_m=10000.0,
) -> int:
    now = _now()
    cursor = conn.execute(
        "INSERT INTO activities "
        "(user_id, source, external_id, started_at, sport, distance_m, "
        "duration_s, created_at, updated_at) "
        "VALUES ('u_local', 'garmin', ?, ?, 'run', ?, 3000, ?, ?)",
        (external_id, started_at, distance_m, now, now),
    )
    conn.commit()
    return cursor.lastrowid


def _link(conn, session_id):
    return conn.execute(
        "SELECT completed_activity_id FROM plan_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()["completed_activity_id"]


def _classification(conn, activity_id):
    return conn.execute(
        "SELECT * FROM activity_classifications WHERE activity_id = ?",
        (activity_id,),
    ).fetchone()


def test_same_day_run_links_and_writes_planned_match(conn):
    plan_id = _insert_plan(conn)
    session_id = _insert_session(conn, plan_id)
    activity_id = _insert_activity(conn)

    assert match_plan_activities(conn, "u_local", plan_id) == 1

    assert _link(conn, session_id) == activity_id
    classification = _classification(conn, activity_id)
    assert classification is not None
    assert classification["run_type"] == "easy"
    assert classification["confidence"] == "high"
    assert classification["source"] == "planned_match"


def test_distance_outside_tolerance_is_not_linked(conn):
    plan_id = _insert_plan(conn)
    session_id = _insert_session(conn, plan_id, distance_km=10)
    _insert_activity(conn, distance_m=5000)

    assert match_plan_activities(conn, "u_local", plan_id) == 0
    assert _link(conn, session_id) is None


def test_two_runs_same_day_picks_closest_distance(conn):
    plan_id = _insert_plan(conn)
    session_id = _insert_session(conn, plan_id, distance_km=10)
    far_id = _insert_activity(conn, "far", distance_m=8000)
    near_id = _insert_activity(conn, "near", distance_m=10300)

    assert match_plan_activities(conn, "u_local", plan_id) == 1
    assert _link(conn, session_id) == near_id
    assert _link(conn, session_id) != far_id


def test_unclassified_activity_gets_planned_type(conn):
    plan_id = _insert_plan(conn)
    session_id = _insert_session(
        conn, plan_id, session_type="tempo", distance_km=10
    )
    activity_id = _insert_activity(conn)
    now = _now()
    conn.execute(
        "INSERT INTO activity_classifications "
        "(activity_id, run_type, intensity, confidence, source, updated_at) "
        "VALUES (?, 'unclassified', 'easy', 'low', 'heuristic', ?)",
        (activity_id, now),
    )
    conn.commit()

    match_plan_activities(conn, "u_local", plan_id)

    classification = _classification(conn, activity_id)
    assert classification["run_type"] == "tempo"
    assert classification["intensity"] == "hard"
    assert classification["source"] == "planned_match"
    assert classification["confidence"] == "high"
    assert _link(conn, session_id) == activity_id


def test_matching_is_idempotent_and_keeps_one_link(conn):
    plan_id = _insert_plan(conn)
    session_id = _insert_session(conn, plan_id)
    activity_id = _insert_activity(conn)

    assert match_plan_activities(conn, "u_local", plan_id) == 1
    assert match_plan_activities(conn, "u_local", plan_id) == 0

    assert _link(conn, session_id) == activity_id
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM activity_classifications "
            "WHERE activity_id = ? AND source = 'planned_match'",
            (activity_id,),
        ).fetchone()[0]
        == 1
    )


def test_existing_link_is_not_reassigned(conn):
    plan_id = _insert_plan(conn)
    session_id = _insert_session(conn, plan_id)
    first_id = _insert_activity(conn, "first", distance_m=10000)
    second_id = _insert_activity(conn, "second", distance_m=11000)
    conn.execute(
        "UPDATE plan_sessions SET completed_activity_id = ? WHERE id = ?",
        (first_id, session_id),
    )
    conn.commit()

    match_plan_activities(conn, "u_local", plan_id)

    assert _link(conn, session_id) == first_id
    assert _classification(conn, second_id) is None


def test_manual_classification_is_preserved(conn):
    plan_id = _insert_plan(conn)
    _insert_session(conn, plan_id)
    activity_id = _insert_activity(conn)
    now = _now()
    conn.execute(
        "INSERT INTO activity_classifications "
        "(activity_id, run_type, intensity, confidence, source, updated_at) "
        "VALUES (?, 'interval', 'hard', 'high', 'manual', ?)",
        (activity_id, now),
    )
    conn.commit()

    match_plan_activities(conn, "u_local", plan_id)

    classification = _classification(conn, activity_id)
    assert classification["run_type"] == "interval"
    assert classification["source"] == "manual"


def test_undated_session_resolves_from_start_date(conn):
    plan_id = _insert_plan(conn)
    start = datetime.fromisoformat(DAY).date()
    monday = start - timedelta(days=start.isoweekday() - 1)
    session_day = monday + timedelta(days=2)
    session_id = _insert_session(
        conn,
        plan_id,
        date_value=None,
        day_of_week=3,
        week_index=1,
    )
    activity_id = _insert_activity(
        conn, started_at=f"{session_day.isoformat()}T07:00:00"
    )

    assert match_plan_activities(conn, "u_local", plan_id) == 1
    assert _link(conn, session_id) == activity_id
