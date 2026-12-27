from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from boxgrid import db
from boxgrid.today import SHOE_ROLE_BY_SESSION, local_today

TZ = ZoneInfo("Asia/Shanghai")


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(TZ).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(client):
    return db.connect(client.app.state.settings.db_path)


def _started_at(day: date, hour: int = 7) -> str:
    return f"{day.isoformat()}T{hour:02d}:00:00"


def _insert_activity(
    conn,
    *,
    external_id: str,
    started_at: str,
    distance_m: float | None = 8000,
    load: float | None = 40,
    sport: str = "run",
    user_id: str = "u_local",
) -> int:
    now = _now()
    cursor = conn.execute(
        "INSERT INTO activities "
        "(user_id, source, external_id, started_at, sport, name, distance_m, "
        "duration_s, training_load, created_at, updated_at) "
        "VALUES (?, 'garmin', ?, ?, ?, 'test', ?, 3000, ?, ?, ?)",
        (
            user_id,
            external_id,
            started_at,
            sport,
            distance_m,
            load,
            now,
            now,
        ),
    )
    return cursor.lastrowid


def _classify(conn, activity_id: int, run_type: str = "easy") -> None:
    conn.execute(
        "INSERT INTO activity_classifications "
        "(activity_id, run_type, intensity, confidence, source, updated_at) "
        "VALUES (?, ?, ?, 'high', 'manual', ?)",
        (activity_id, run_type, "hard" if run_type == "hard" else "easy", _now()),
    )


def _session(day: date, type_: str, km: float | None = 8) -> dict:
    return {
        "day_of_week": day.isoweekday(),
        "date": day.isoformat(),
        "type": type_,
        "distance_km": km,
        "duration_min": None,
        "target_pace": None,
        "intensity": "easy",
        "notes": None,
    }


def _draft(day: date, type_: str = "easy", km: float | None = 8) -> dict:
    return {
        "plan_name": "今日计划",
        "start_date": (
            day - timedelta(days=day.isoweekday() - 1)
        ).isoformat(),
        "race_date": None,
        "weeks": [
            {"week_index": 1, "focus": None, "sessions": [_session(day, type_, km)]}
        ],
    }


def _create_plan(client, draft: dict) -> dict:
    response = client.post("/api/plans", json={"draft": draft})
    assert response.status_code == 200
    return response.json()["plan"]


@pytest.fixture()
def active_plan_today_easy(client) -> dict:
    return _create_plan(client, _draft(_today(), "easy", 8))


def _insert_foreign_plan(conn) -> str:
    now = _now()
    start = _today() - timedelta(days=_today().isoweekday() - 1)
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) "
        "VALUES ('u_other', 'other@example.com', ?)",
        (now,),
    )
    conn.execute(
        "INSERT INTO training_plans "
        "(id, user_id, source, name, start_date, status, read_only, "
        "created_at, updated_at) "
        "VALUES ('manual:u_other:1', 'u_other', 'manual', '别人的计划', ?, "
        "'active', 0, ?, ?)",
        (start.isoformat(), now, now),
    )
    session_id = "manual:u_other:1:s001"
    conn.execute(
        "INSERT INTO plan_sessions "
        "(id, plan_id, user_id, week_index, day_of_week, date, session_type, "
        "distance_km, intensity, source, confirmed, created_at, updated_at) "
        "VALUES (?, 'manual:u_other:1', 'u_other', 1, 1, ?, 'easy', 8, "
        "'easy', 'manual', 1, ?, ?)",
        (session_id, start.isoformat(), now, now),
    )
    conn.commit()
    return session_id


def test_today_returns_session_check_and_shoe_role(
    client, active_plan_today_easy
):
    body = client.get("/api/today").json()
    assert body["session"]["type"] == "easy"
    assert body["shoe_role"] == "DAILY"
    assert body["check"]["status"] in {
        "on_track",
        "adjust",
        "insufficient_data",
    }
    assert body["date"] == _today().isoformat()
    assert body["mode"] == "planned"
    assert body["plan"]["id"] == active_plan_today_easy["id"]
    assert body["session"]["id"] == active_plan_today_easy["sessions"][0]["id"]


def test_today_generates_for_new_user(client):
    body = client.post("/api/today/generate").json()
    assert body["mode"] == "generated_today"
    assert body["session"]["type"] in {"easy", "rest"}
    assert body["plan"] is None
    assert body["check"] is None

    conn = _connect(client)
    try:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM training_plans WHERE user_id = 'u_local'"
            ).fetchone()[0]
            == 0
        )
    finally:
        conn.close()


def test_today_uses_profile_timezone():
    now = datetime(2026, 12, 26, 16, 30, tzinfo=timezone.utc)
    assert local_today({"timezone": "Asia/Shanghai"}, now) == date(
        2026, 12, 27
    )


def test_local_today_defaults_and_falls_back_to_shanghai():
    now = datetime(2026, 12, 26, 16, 30, tzinfo=timezone.utc)
    assert local_today({}, now) == date(2026, 12, 27)
    assert local_today({"timezone": "Not/AZone"}, now) == date(2026, 12, 27)


def test_today_without_plan_has_no_check(client):
    body = client.get("/api/today").json()
    assert body["mode"] == "no_plan"
    assert body["plan"] is None
    assert body["session"] is None
    assert body["check"] is None
    assert body["shoe_role"] is None
    assert body["recent_activities"] == []


def test_today_without_session_returns_rest(client):
    tomorrow = _today() + timedelta(days=1)
    _create_plan(client, _draft(tomorrow, "easy", 8))

    body = client.get("/api/today").json()
    assert body["mode"] == "planned"
    assert body["session"]["type"] == "rest"
    assert body["session"]["id"] is None
    assert body["check"]["status"] == "on_track"
    assert body["shoe_role"] is None


def test_today_uses_date_query(client):
    tomorrow = _today() + timedelta(days=1)
    _create_plan(client, _draft(tomorrow, "interval", 10))

    body = client.get(f"/api/today?date={tomorrow.isoformat()}").json()
    assert body["date"] == tomorrow.isoformat()
    assert body["session"]["type"] == "interval"
    assert body["shoe_role"] == "SPEED"


def test_today_recent_activities_are_last_five_runs(client):
    today = _today()
    conn = _connect(client)
    try:
        activity_ids = []
        for index in range(6):
            activity_ids.append(
                _insert_activity(
                    conn,
                    external_id=f"run-{index}",
                    started_at=_started_at(today - timedelta(days=index)),
                )
            )
        _insert_activity(
            conn,
            external_id="ride-0",
            started_at=_started_at(today, hour=8),
            sport="other",
        )
        for activity_id in activity_ids:
            _classify(conn, activity_id)
        conn.commit()
    finally:
        conn.close()

    body = client.get("/api/today").json()
    recent = body["recent_activities"]
    assert body["mode"] == "no_plan"
    assert [item["external_id"] for item in recent] == [
        "run-0",
        "run-1",
        "run-2",
        "run-3",
        "run-4",
    ]
    assert all(item["sport"] == "run" for item in recent)
    assert all(
        item["classification"]["run_type"] == "easy" for item in recent
    )


def test_shoe_role_mapping_covers_plan_types():
    assert SHOE_ROLE_BY_SESSION == {
        "race": "RACE",
        "interval": "SPEED",
        "tempo": "SPEED",
        "long": "LONG",
        "easy": "DAILY",
        "recovery": "RECOVERY",
    }


def test_generate_today_no_run_in_last_week_is_short_easy(client):
    today = _today()
    conn = _connect(client)
    try:
        _insert_activity(
            conn,
            external_id="old-run",
            started_at=_started_at(today - timedelta(days=10)),
            load=40,
        )
        conn.commit()
    finally:
        conn.close()

    body = client.post("/api/today/generate").json()
    assert body["mode"] == "generated_today"
    assert body["session"]["type"] == "easy"
    assert 20 <= body["session"]["duration_min"] <= 30
    assert body["shoe_role"] == "DAILY"


def test_generate_today_rests_after_load_spike(client):
    today = _today()
    conn = _connect(client)
    try:
        for index, day_offset in enumerate((2, 5, 20, 27)):
            _insert_activity(
                conn,
                external_id=f"run-{index}",
                started_at=_started_at(today - timedelta(days=day_offset)),
                load=100 if day_offset < 7 else 20,
            )
        conn.commit()
    finally:
        conn.close()

    body = client.post("/api/today/generate").json()
    assert body["mode"] == "generated_today"
    assert body["session"]["type"] == "rest"
    assert body["shoe_role"] is None


def test_generate_today_normal_load_is_standard_easy(client):
    today = _today()
    conn = _connect(client)
    try:
        for index, day_offset in enumerate((1, 10, 20)):
            _insert_activity(
                conn,
                external_id=f"run-{index}",
                started_at=_started_at(today - timedelta(days=day_offset)),
                load=40,
            )
        conn.commit()
    finally:
        conn.close()

    body = client.post("/api/today/generate").json()
    assert body["session"]["type"] == "easy"
    assert 30 <= body["session"]["duration_min"] <= 50


def test_today_choice_records_planned_choice(
    client, active_plan_today_easy
):
    session_id = active_plan_today_easy["sessions"][0]["id"]
    response = client.post(
        "/api/today/choice",
        json={"plan_session_id": session_id, "choice": "planned"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["choice"] == "planned"
    assert body["plan_session_id"] == session_id
    assert body["date"] == _today().isoformat()

    conn = _connect(client)
    try:
        rows = conn.execute(
            "SELECT * FROM today_choices WHERE user_id = 'u_local'"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["plan_session_id"] == session_id
        assert rows[0]["choice"] == "planned"
        assert rows[0]["shoe_id"] is None
    finally:
        conn.close()


def test_today_choice_easy_changes_effective_session_and_shoe_role(client):
    plan = _create_plan(client, _draft(_today(), "interval", 10))
    session_id = plan["sessions"][0]["id"]

    assert client.post(
        "/api/today/choice",
        json={"plan_session_id": session_id, "choice": "easy"},
    ).status_code == 200

    body = client.get("/api/today").json()
    assert body["session"]["type"] == "easy"
    assert body["session"]["planned_type"] == "interval"
    assert body["shoe_role"] == "DAILY"
    assert body["choice"]["choice"] == "easy"
    assert body["check"]["status"] in {
        "on_track",
        "adjust",
        "insufficient_data",
    }


def test_today_choice_rest_clears_shoe_role(client, active_plan_today_easy):
    session_id = active_plan_today_easy["sessions"][0]["id"]

    assert client.post(
        "/api/today/choice",
        json={"plan_session_id": session_id, "choice": "rest"},
    ).status_code == 200

    body = client.get("/api/today").json()
    assert body["session"]["type"] == "rest"
    assert body["session"]["planned_type"] == "easy"
    assert body["session"]["distance_km"] is None
    assert body["shoe_role"] is None
    assert body["choice"]["choice"] == "rest"
    assert body["check"]["status"] == "on_track"


def test_today_choice_persists_latest_for_date(client, active_plan_today_easy):
    session_id = active_plan_today_easy["sessions"][0]["id"]

    client.post(
        "/api/today/choice",
        json={"plan_session_id": session_id, "choice": "easy"},
    )
    client.post(
        "/api/today/choice",
        json={"plan_session_id": session_id, "choice": "rest"},
    )

    first = client.get("/api/today").json()
    second = client.get("/api/today").json()
    assert first["choice"]["choice"] == "rest"
    assert second["choice"]["choice"] == "rest"
    assert second["session"]["type"] == "rest"


def test_today_choice_shoe_id_survives_get(client, active_plan_today_easy):
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO user_shoes "
            "(id, user_id, nickname, status, created_at, updated_at) "
            "VALUES ('shoe_pick', 'u_local', '比赛鞋', 'active', ?, ?)",
            (now, now),
        )
        conn.commit()
    finally:
        conn.close()

    session_id = active_plan_today_easy["sessions"][0]["id"]
    assert client.post(
        "/api/today/choice",
        json={
            "plan_session_id": session_id,
            "choice": "planned",
            "shoe_id": "shoe_pick",
        },
    ).status_code == 200

    body = client.get("/api/today").json()
    assert body["shoe_role"] == "DAILY"
    assert body["choice"]["shoe_id"] == "shoe_pick"
    assert body["session"]["type"] == "easy"



    response = client.post("/api/today/choice", json={"choice": "rest"})
    assert response.status_code == 200
    assert response.json()["choice"] == "rest"
    assert response.json()["plan_session_id"] is None


def test_today_choice_rejects_unknown_choice(client):
    response = client.post("/api/today/choice", json={"choice": "hard"})
    assert response.status_code == 422


def test_today_choice_foreign_or_missing_session_returns_404(client):
    conn = _connect(client)
    try:
        foreign_session = _insert_foreign_plan(conn)
    finally:
        conn.close()

    assert (
        client.post(
            "/api/today/choice",
            json={"plan_session_id": "missing", "choice": "planned"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/today/choice",
            json={"plan_session_id": foreign_session, "choice": "planned"},
        ).status_code
        == 404
    )


def test_today_choice_foreign_shoe_returns_404(client):
    now = _now()
    conn = _connect(client)
    try:
        _insert_foreign_plan(conn)
        conn.execute(
            "INSERT INTO user_shoes "
            "(id, user_id, nickname, created_at, updated_at) "
            "VALUES ('shoe_other', 'u_other', '别人的鞋', ?, ?)",
            (now, now),
        )
        conn.commit()
    finally:
        conn.close()

    response = client.post(
        "/api/today/choice",
        json={"choice": "easy", "shoe_id": "shoe_other"},
    )
    assert response.status_code == 404


def test_plan_check_returns_week_check(client, active_plan_today_easy):
    response = client.get(f"/api/plans/{active_plan_today_easy['id']}/check")
    assert response.status_code == 200
    check = response.json()["check"]
    assert check["status"] in {
        "on_track",
        "adjust",
        "insufficient_data",
    }
    assert check["metrics"]["planned_week_km"] == 8
    assert set(check) == {"status", "reasons", "evidence", "metrics"}


def test_today_matches_undated_session_by_week_and_day(client):
    today = _today()
    monday = today - timedelta(days=today.isoweekday() - 1)
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO training_plans "
            "(id, user_id, source, name, start_date, current_week, status, "
            "read_only, created_at, updated_at) "
            "VALUES ('manual:u_local:undated', 'u_local', 'manual', "
            "'无日期计划', ?, 1, 'active', 0, ?, ?)",
            (monday.isoformat(), now, now),
        )
        conn.execute(
            "INSERT INTO plan_sessions "
            "(id, plan_id, user_id, week_index, day_of_week, date, "
            "session_type, distance_km, intensity, source, confirmed, "
            "created_at, updated_at) "
            "VALUES ('manual:u_local:undated:s1', "
            "'manual:u_local:undated', 'u_local', 1, ?, NULL, 'easy', 7, "
            "'easy', 'manual', 1, ?, ?)",
            (today.isoweekday(), now, now),
        )
        conn.commit()
    finally:
        conn.close()

    body = client.get("/api/today").json()
    assert body["session"]["type"] == "easy"
    assert body["session"]["date"] == today.isoformat()
    assert body["shoe_role"] == "DAILY"


def test_plan_check_selects_requested_week(client):
    today = _today()
    monday = today - timedelta(days=today.isoweekday() - 1)
    next_monday = monday + timedelta(days=7)
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO training_plans "
            "(id, user_id, source, name, start_date, current_week, status, "
            "read_only, created_at, updated_at) "
            "VALUES ('manual:u_local:weeks', 'u_local', 'manual', "
            "'两周计划', ?, 1, 'active', 0, ?, ?)",
            (monday.isoformat(), now, now),
        )
        conn.executemany(
            "INSERT INTO plan_sessions "
            "(id, plan_id, user_id, week_index, day_of_week, date, "
            "session_type, distance_km, intensity, source, confirmed, "
            "created_at, updated_at) VALUES (?, 'manual:u_local:weeks', "
            "'u_local', ?, ?, ?, 'easy', ?, 'easy', 'manual', 1, ?, ?)",
            [
                (
                    "manual:u_local:weeks:s1",
                    1,
                    today.isoweekday(),
                    today.isoformat(),
                    8,
                    now,
                    now,
                ),
                (
                    "manual:u_local:weeks:s2",
                    2,
                    next_monday.isoweekday(),
                    next_monday.isoformat(),
                    12,
                    now,
                    now,
                ),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    current = client.get(
        "/api/plans/manual:u_local:weeks/check"
    ).json()["check"]
    following = client.get(
        f"/api/plans/manual:u_local:weeks/check"
        f"?date={next_monday.isoformat()}"
    ).json()["check"]
    assert current["metrics"]["planned_week_km"] == 8
    assert following["metrics"]["planned_week_km"] == 12


def test_plan_check_404_for_missing_and_foreign_plan(client):
    conn = _connect(client)
    try:
        _insert_foreign_plan(conn)
    finally:
        conn.close()

    assert client.get("/api/plans/missing/check").status_code == 404
    assert (
        client.get("/api/plans/manual:u_other:1/check").status_code == 404
    )
