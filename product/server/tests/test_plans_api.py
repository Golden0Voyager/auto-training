from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from boxgrid import db


def _week_start() -> date:
    today = date.today()
    return today - timedelta(days=today.isoweekday() - 1)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _session(day: int, type_: str, km: float | None, **extra) -> dict:
    session = {
        "day_of_week": day,
        "date": None,
        "type": type_,
        "distance_km": km,
        "duration_min": None,
        "target_pace": None,
        "intensity": "easy",
        "notes": None,
        **extra,
    }
    return session


@pytest.fixture()
def sample_draft() -> dict:
    start = _week_start()
    return {
        "plan_name": "10K 训练",
        "start_date": start.isoformat(),
        "race_date": (start + timedelta(days=55)).isoformat(),
        "weeks": [
            {
                "week_index": 1,
                "focus": "适应",
                "sessions": [
                    _session(1, "easy", 8),
                    _session(
                        3,
                        "tempo",
                        10,
                        target_pace="5:30-5:50",
                        intensity="hard",
                        notes="节奏跑",
                    ),
                ],
            }
        ],
    }


def _connect(client):
    return db.connect(client.app.state.settings.db_path)


def _insert_plan(
    conn,
    *,
    plan_id: str,
    user_id: str = "u_local",
    source: str = "garmin_scheduled",
    name: str = "Garmin 课表",
    read_only: int = 1,
    status: str = "active",
    external_id: str | None = "scheduled",
    raw_json: str | None = '{"raw": true}',
) -> str:
    now = _now()
    start = _week_start()
    conn.execute(
        "INSERT INTO training_plans "
        "(id, user_id, source, name, start_date, end_date, current_week, "
        "status, external_id, read_only, raw_json, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            plan_id,
            user_id,
            source,
            name,
            start.isoformat(),
            (start + timedelta(days=27)).isoformat(),
            1,
            status,
            external_id,
            read_only,
            raw_json,
            now,
            now,
        ),
    )
    for offset, session_type, distance in (
        (1, "easy", 8),
        (3, "long", 16),
    ):
        session_date = start + timedelta(days=offset)
        conn.execute(
            "INSERT INTO plan_sessions "
            "(id, plan_id, user_id, week_index, day_of_week, date, session_type, "
            "distance_km, duration_min, target_pace, intensity, notes, source, "
            "external_id, confirmed, created_at, updated_at) "
            "VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (
                f"{plan_id}:{offset}",
                plan_id,
                user_id,
                session_date.isoweekday(),
                session_date.isoformat(),
                session_type,
                distance,
                None,
                None,
                "easy" if session_type == "easy" else "moderate",
                None,
                source,
                f"external-{offset}",
                now,
                now,
            ),
        )
    conn.commit()
    return plan_id


@pytest.fixture()
def synced_garmin_plan(client) -> str:
    conn = _connect(client)
    try:
        return _insert_plan(conn, plan_id="garmin_scheduled:u_local")
    finally:
        conn.close()


def test_confirm_draft_creates_active_plan(client, sample_draft):
    r = client.post("/api/plans", json={"draft": sample_draft})
    assert r.status_code == 200
    active = client.get("/api/plans/active").json()["plan"]
    assert active["name"] == sample_draft["plan_name"]
    assert len(active["sessions"]) == 2


def test_confirm_draft_links_same_day_activity(client):
    today = date.today()
    now = _now()
    conn = _connect(client)
    try:
        cursor = conn.execute(
            "INSERT INTO activities "
            "(user_id, source, external_id, started_at, sport, distance_m, "
            "duration_s, created_at, updated_at) "
            "VALUES ('u_local', 'garmin', 'plan-match', ?, 'run', 8000, 3000, ?, ?)",
            (f"{today.isoformat()}T07:00:00", now, now),
        )
        activity_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    draft = {
        "plan_name": "今日计划",
        "start_date": _week_start().isoformat(),
        "race_date": None,
        "weeks": [{
            "week_index": 1,
            "focus": None,
            "sessions": [_session(today.isoweekday(), "easy", 8)],
        }],
    }
    r = client.post("/api/plans", json={"draft": draft})
    assert r.status_code == 200
    session = r.json()["plan"]["sessions"][0]
    assert session["completed_activity_id"] == activity_id

    conn = _connect(client)
    try:
        classification = conn.execute(
            "SELECT * FROM activity_classifications WHERE activity_id = ?",
            (activity_id,),
        ).fetchone()
        assert classification["source"] == "planned_match"
        assert classification["confidence"] == "high"
    finally:
        conn.close()


def test_copy_plan_does_not_rematch_same_day_activity(client, synced_garmin_plan):
    now = _now()
    conn = _connect(client)
    try:
        target = conn.execute(
            "SELECT date, distance_km FROM plan_sessions "
            "WHERE plan_id = ? ORDER BY date, id LIMIT 1",
            (synced_garmin_plan,),
        ).fetchone()
        cursor = conn.execute(
            "INSERT INTO activities "
            "(user_id, source, external_id, started_at, sport, distance_m, "
            "duration_s, created_at, updated_at) "
            "VALUES ('u_local', 'garmin', 'copy-match', ?, 'run', ?, 3000, ?, ?)",
            (
                f"{target['date']}T07:00:00",
                int(target["distance_km"] * 1000),
                now,
                now,
            ),
        )
        activity_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    active = client.get("/api/plans/active").json()["plan"]
    original = next(
        session for session in active["sessions"]
        if session["date"] == target["date"]
    )
    assert original["completed_activity_id"] == activity_id

    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    assert all(
        session["completed_activity_id"] is None for session in copied["sessions"]
    )

    conn = _connect(client)
    try:
        unchanged = conn.execute(
            "SELECT completed_activity_id FROM plan_sessions WHERE id = ?",
            (original["id"],),
        ).fetchone()
        assert unchanged["completed_activity_id"] == activity_id
    finally:
        conn.close()


def test_confirm_undated_draft_without_start_date_returns_422(client):
    draft = {
        "plan_name": "无日期计划",
        "start_date": None,
        "race_date": None,
        "weeks": [{
            "week_index": 1,
            "focus": None,
            "sessions": [_session(1, "easy", 8)],
        }],
    }
    r = client.post("/api/plans", json={"draft": draft})
    assert r.status_code == 422
    assert "开始日期" in r.json()["detail"]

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


def test_confirm_dead_plan_without_resolvable_dates_returns_422(client):
    draft = {
        "plan_name": "死计划",
        "start_date": _week_start().isoformat(),
        "race_date": None,
        "weeks": [{
            "week_index": 1,
            "focus": None,
            "sessions": [_session(None, "easy", 8)],
        }],
    }
    r = client.post("/api/plans", json={"draft": draft})
    assert r.status_code == 422
    assert "可用的日期" in r.json()["detail"]


def test_confirm_undated_draft_with_start_date_resolves_today(client):
    today = date.today()
    start = _week_start()
    draft = {
        "plan_name": "有日期计划",
        "start_date": start.isoformat(),
        "race_date": None,
        "weeks": [{
            "week_index": 1,
            "focus": None,
            "sessions": [_session(today.isoweekday(), "easy", 8)],
        }],
    }
    r = client.post("/api/plans", json={"draft": draft})
    assert r.status_code == 200
    plan = r.json()["plan"]
    assert plan["start_date"] == start.isoformat()

    body = client.get("/api/today", params={"date": today.isoformat()}).json()
    assert body["session"]["type"] == "easy"
    assert body["session"]["date"] == today.isoformat()


def test_confirm_undated_draft_with_current_week_sets_start(client):
    today = date.today()
    draft = {
        "plan_name": "按当前周",
        "start_date": None,
        "current_week": 1,
        "race_date": None,
        "weeks": [{
            "week_index": 1,
            "focus": None,
            "sessions": [_session(today.isoweekday(), "easy", 8)],
        }],
    }
    r = client.post("/api/plans", json={"draft": draft})
    assert r.status_code == 200
    plan = r.json()["plan"]
    assert plan["start_date"] == _week_start().isoformat()
    assert plan["current_week"] == 1

    body = client.get("/api/today", params={"date": today.isoformat()}).json()
    assert body["session"]["type"] == "easy"


def test_list_plans_includes_copy_and_omits_raw_json(
    client, synced_garmin_plan, sample_draft
):
    created = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]

    r = client.get("/api/plans")
    assert r.status_code == 200
    plans = r.json()["plans"]
    ids = {plan["id"] for plan in plans}
    assert {created["id"], copied["id"], synced_garmin_plan} <= ids
    assert all("raw_json" not in plan for plan in plans)
    assert all("sessions" in plan for plan in plans)

    listed_copy = next(plan for plan in plans if plan["id"] == copied["id"])
    assert listed_copy["source"] == "manual"
    assert listed_copy["read_only"] is False


def test_activate_plan_from_list_switches_current(
    client, synced_garmin_plan, sample_draft
):
    created = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]

    assert client.post(f"/api/plans/{copied['id']}/activate").status_code == 200
    active = client.get("/api/plans/active").json()["plan"]
    assert active["id"] == copied["id"]
    assert active["id"] != created["id"]

    plans = client.get("/api/plans").json()["plans"]
    assert {plan["id"] for plan in plans} >= {created["id"], copied["id"]}


def test_copy_read_only_plan_is_editable(client, synced_garmin_plan):
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    assert copied["read_only"] is False
    r = client.patch(
        f"/api/plans/{copied['id']}/sessions/{copied['sessions'][0]['id']}",
        json={"distance_km": 12},
    )
    assert r.status_code == 200


def test_confirm_draft_persists_plan_sessions_and_current_plan(
    client, sample_draft
):
    plan = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]
    start = date.fromisoformat(sample_draft["start_date"])

    assert plan["source"] == "upload"
    assert plan["read_only"] is False
    assert plan["status"] == "active"
    assert plan["name"] == sample_draft["plan_name"]
    assert plan["start_date"] == sample_draft["start_date"]
    assert plan["race_date"] == sample_draft["race_date"]
    assert plan["end_date"] == (start + timedelta(days=2)).isoformat()
    assert plan["current_week"] == 1
    assert plan["sessions"][0]["date"] == start.isoformat()
    assert plan["sessions"][1]["date"] == (start + timedelta(days=2)).isoformat()
    assert {s["source"] for s in plan["sessions"]} == {"upload"}
    assert all(s["confirmed"] is True for s in plan["sessions"])

    conn = _connect(client)
    try:
        row = conn.execute(
            "SELECT profile_json FROM user_profiles WHERE user_id = 'u_local'"
        ).fetchone()
        assert json.loads(row["profile_json"])["current_plan_id"] == plan["id"]
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM plan_sessions WHERE user_id = 'u_local'"
            ).fetchone()[0]
            == 2
        )
    finally:
        conn.close()


def test_confirm_marks_explicit_upload_confirmed(client, sample_draft):
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES (?, 'u_local', 'plan.png', "
            "'image/png', 'parsed', ?, NULL, ?, ?)",
            (
                "upload_explicit",
                json.dumps(sample_draft, ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.post(
        "/api/plans",
        json={"draft": sample_draft, "upload_id": "upload_explicit"},
    )
    assert r.status_code == 200
    plan = r.json()["plan"]
    assert plan["external_id"] == "upload_explicit"

    conn = _connect(client)
    try:
        row = conn.execute(
            "SELECT status FROM plan_uploads WHERE id = 'upload_explicit'"
        ).fetchone()
        assert row["status"] == "confirmed"
    finally:
        conn.close()


def test_confirm_without_upload_id_confirms_single_matching_upload(
    client, sample_draft
):
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES ('upload_match', 'u_local', "
            "'plan.png', 'image/png', 'parsed', ?, NULL, ?, ?)",
            (json.dumps(sample_draft, ensure_ascii=False), now, now),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.post("/api/plans", json={"draft": sample_draft})
    assert r.status_code == 200
    assert r.json()["plan"]["external_id"] == "upload_match"

    conn = _connect(client)
    try:
        row = conn.execute(
            "SELECT status FROM plan_uploads WHERE id = 'upload_match'"
        ).fetchone()
        assert row["status"] == "confirmed"
    finally:
        conn.close()


def test_confirm_without_upload_id_skips_multiple_parsed_uploads(
    client, sample_draft
):
    now = _now()
    conn = _connect(client)
    try:
        conn.executemany(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES (?, 'u_local', 'plan.png', "
            "'image/png', 'parsed', ?, NULL, ?, ?)",
            [
                (
                    "upload_one",
                    json.dumps(sample_draft, ensure_ascii=False),
                    now,
                    now,
                ),
                (
                    "upload_two",
                    json.dumps(sample_draft, ensure_ascii=False),
                    now,
                    now,
                ),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    r = client.post("/api/plans", json={"draft": sample_draft})
    assert r.status_code == 200
    assert r.json()["plan"]["external_id"] is None

    conn = _connect(client)
    try:
        statuses = {
            row["id"]: row["status"]
            for row in conn.execute(
                "SELECT id, status FROM plan_uploads ORDER BY id"
            ).fetchall()
        }
        assert statuses == {
            "upload_one": "parsed",
            "upload_two": "parsed",
        }
    finally:
        conn.close()


def test_confirm_without_upload_id_leaves_unrelated_upload_parsed(
    client, sample_draft
):
    other_draft = {
        "plan_name": "全马训练",
        "start_date": None,
        "race_date": None,
        "weeks": [
            {
                "week_index": 1,
                "focus": None,
                "sessions": [_session(1, "long", 30)],
            }
        ],
    }
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES ('upload_other', 'u_local', "
            "'plan.png', 'image/png', 'parsed', ?, NULL, ?, ?)",
            (json.dumps(other_draft, ensure_ascii=False), now, now),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.post("/api/plans", json={"draft": sample_draft})
    assert r.status_code == 200
    assert r.json()["plan"]["external_id"] is None

    conn = _connect(client)
    try:
        row = conn.execute(
            "SELECT status FROM plan_uploads WHERE id = 'upload_other'"
        ).fetchone()
        assert row["status"] == "parsed"
    finally:
        conn.close()


def test_confirm_explicit_upload_requires_parsed_status(client, sample_draft):
    now = _now()
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES ('upload_failed', 'u_local', "
            "'plan.png', 'image/png', 'failed', NULL, '解析失败', ?, ?)",
            (now, now),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.post(
        "/api/plans",
        json={"draft": sample_draft, "upload_id": "upload_failed"},
    )
    assert r.status_code == 422

    conn = _connect(client)
    try:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM training_plans WHERE user_id = 'u_local'"
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT status FROM plan_uploads WHERE id = 'upload_failed'"
            ).fetchone()["status"]
            == "failed"
        )
    finally:
        conn.close()


def test_confirm_invalid_draft_returns_422(client):
    r = client.post("/api/plans", json={"draft": {"weeks": []}})
    assert r.status_code == 422


def test_confirm_unknown_upload_id_returns_404(client, sample_draft):
    r = client.post(
        "/api/plans",
        json={"draft": sample_draft, "upload_id": "upload_missing"},
    )
    assert r.status_code == 404


def test_active_plan_omits_raw_json(client, synced_garmin_plan):
    plan = client.get("/api/plans/active").json()["plan"]
    assert plan["id"] == synced_garmin_plan
    assert "raw_json" not in plan
    assert plan["read_only"] is True


def test_active_plan_prefers_current_plan_id(client, sample_draft):
    created = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]

    conn = _connect(client)
    try:
        _insert_plan(
            conn,
            plan_id="garmin_active:u_local:1",
            source="garmin_active",
            name="Garmin 训练计划",
        )
    finally:
        conn.close()

    plan = client.get("/api/plans/active").json()["plan"]
    assert plan["id"] == created["id"]
    assert plan["source"] == "upload"


def test_active_plan_ignores_missing_current_plan_id(
    client, synced_garmin_plan
):
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO user_profiles (user_id, profile_json, updated_at) "
            "VALUES ('u_local', ?, ?)",
            (json.dumps({"current_plan_id": "missing_plan"}), _now()),
        )
        conn.commit()
    finally:
        conn.close()

    plan = client.get("/api/plans/active").json()["plan"]
    assert plan["id"] == synced_garmin_plan


def test_active_plan_falls_back_when_current_plan_archived(
    client, sample_draft, synced_garmin_plan
):
    created = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]

    conn = _connect(client)
    try:
        conn.execute(
            "UPDATE training_plans SET status = 'archived' WHERE id = ?",
            (created["id"],),
        )
        conn.commit()
    finally:
        conn.close()

    plan = client.get("/api/plans/active").json()["plan"]
    assert plan["id"] == synced_garmin_plan
    assert plan["status"] == "active"


def test_active_plan_falls_back_to_upload_then_manual(client):
    conn = _connect(client)
    try:
        _insert_plan(
            conn,
            plan_id="manual:u_local:1",
            source="manual",
            name="手写计划",
            read_only=0,
            external_id=None,
        )
        _insert_plan(
            conn,
            plan_id="upload:u_local:1",
            source="upload",
            name="上传计划",
            read_only=0,
            external_id=None,
        )
    finally:
        conn.close()

    plan = client.get("/api/plans/active").json()["plan"]
    assert plan["id"] == "upload:u_local:1"


def test_activate_plan_sets_current_plan_id(client, sample_draft, synced_garmin_plan):
    created = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]
    assert client.get("/api/plans/active").json()["plan"]["id"] == created["id"]

    r = client.post(f"/api/plans/{synced_garmin_plan}/activate")
    assert r.status_code == 200
    assert r.json()["plan"]["id"] == synced_garmin_plan
    assert client.get("/api/plans/active").json()["plan"]["id"] == synced_garmin_plan

    conn = _connect(client)
    try:
        row = conn.execute(
            "SELECT profile_json FROM user_profiles WHERE user_id = 'u_local'"
        ).fetchone()
        assert (
            json.loads(row["profile_json"])["current_plan_id"]
            == synced_garmin_plan
        )
    finally:
        conn.close()


def test_activate_missing_or_foreign_plan_returns_404(
    client, synced_garmin_plan
):
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO users (id, email, created_at) "
            "VALUES ('u_other', 'other@example.com', ?)",
            (_now(),),
        )
        _insert_plan(
            conn,
            plan_id="manual:u_other:1",
            user_id="u_other",
            source="manual",
            read_only=0,
            external_id=None,
        )
    finally:
        conn.close()

    assert client.post("/api/plans/missing/activate").status_code == 404
    assert client.post("/api/plans/manual:u_other:1/activate").status_code == 404


def test_copy_plan_is_manual_copy_and_leaves_original(
    client, synced_garmin_plan
):
    conn = _connect(client)
    try:
        original_sessions = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM plan_sessions WHERE plan_id = ? ORDER BY id",
                (synced_garmin_plan,),
            ).fetchall()
        ]
    finally:
        conn.close()

    r = client.post(f"/api/plans/{synced_garmin_plan}/copy")
    assert r.status_code == 200
    copied = r.json()["plan"]
    assert copied["id"] != synced_garmin_plan
    assert copied["source"] == "manual"
    assert copied["read_only"] is False
    assert "副本" in copied["name"]
    assert len(copied["sessions"]) == len(original_sessions)
    assert {s["source"] for s in copied["sessions"]} == {"manual"}
    assert not (
        {s["id"] for s in copied["sessions"]}
        & {s["id"] for s in original_sessions}
    )
    assert [
        (s["date"], s["session_type"], s["distance_km"])
        for s in copied["sessions"]
    ] == [
        (s["date"], s["session_type"], s["distance_km"])
        for s in original_sessions
    ]

    conn = _connect(client)
    try:
        original = conn.execute(
            "SELECT * FROM training_plans WHERE id = ?", (synced_garmin_plan,)
        ).fetchone()
        assert original["read_only"] == 1
        assert original["source"] == "garmin_scheduled"
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM plan_sessions WHERE plan_id = ?",
                (synced_garmin_plan,),
            ).fetchone()[0]
            == len(original_sessions)
        )
    finally:
        conn.close()


def test_copy_plan_clears_completed_activity_link(client, synced_garmin_plan):
    now = _now()
    conn = _connect(client)
    try:
        cursor = conn.execute(
            "INSERT INTO activities "
            "(user_id, source, external_id, started_at, sport, distance_m, "
            "duration_s, created_at, updated_at) VALUES ('u_local', 'garmin', "
            "'copy-link', ?, 'run', 8000, 3000, ?, ?)",
            (now, now, now),
        )
        activity_id = cursor.lastrowid
        session_id = conn.execute(
            "SELECT id FROM plan_sessions WHERE plan_id = ? ORDER BY id LIMIT 1",
            (synced_garmin_plan,),
        ).fetchone()["id"]
        conn.execute(
            "UPDATE plan_sessions SET completed_activity_id = ? WHERE id = ?",
            (activity_id, session_id),
        )
        conn.commit()
    finally:
        conn.close()

    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    assert all(s["completed_activity_id"] is None for s in copied["sessions"])

    conn = _connect(client)
    try:
        original = conn.execute(
            "SELECT completed_activity_id FROM plan_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        assert original["completed_activity_id"] == activity_id
    finally:
        conn.close()


def test_update_missing_session_on_read_only_plan_returns_404(
    client, synced_garmin_plan
):
    r = client.patch(
        f"/api/plans/{synced_garmin_plan}/sessions/missing",
        json={"distance_km": 5},
    )
    assert r.status_code == 404


def test_update_read_only_plan_returns_409(client, synced_garmin_plan):
    conn = _connect(client)
    try:
        session_id = conn.execute(
            "SELECT id FROM plan_sessions WHERE plan_id = ? ORDER BY id LIMIT 1",
            (synced_garmin_plan,),
        ).fetchone()["id"]
    finally:
        conn.close()

    r = client.patch(
        f"/api/plans/{synced_garmin_plan}/sessions/{session_id}",
        json={"distance_km": 12},
    )
    assert r.status_code == 409


def test_update_session_updates_fields(client, synced_garmin_plan):
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    session_id = copied["sessions"][0]["id"]
    new_date = copied["sessions"][0]["date"]
    r = client.patch(
        f"/api/plans/{copied['id']}/sessions/{session_id}",
        json={
            "week_index": 2,
            "day_of_week": 5,
            "date": new_date,
            "session_type": "tempo",
            "distance_km": 12.5,
            "duration_min": 70,
            "target_pace": "5:40-6:00",
            "intensity": "hard",
            "notes": "改成节奏跑",
            "confirmed": True,
        },
    )
    assert r.status_code == 200
    session = r.json()["session"]
    assert session["id"] == session_id
    assert session["week_index"] == 2
    assert session["day_of_week"] == 5
    assert session["date"] == new_date
    assert session["session_type"] == "tempo"
    assert session["distance_km"] == 12.5
    assert session["duration_min"] == 70
    assert session["target_pace"] == "5:40-6:00"
    assert session["intensity"] == "hard"
    assert session["notes"] == "改成节奏跑"
    assert session["confirmed"] is True

    conn = _connect(client)
    try:
        row = conn.execute(
            "SELECT * FROM plan_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        assert row["distance_km"] == 12.5
        assert row["session_type"] == "tempo"
        assert row["plan_id"] == copied["id"]
        assert row["user_id"] == "u_local"
    finally:
        conn.close()


def test_update_missing_plan_or_session_returns_404(
    client, synced_garmin_plan
):
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    other = client.post("/api/plans", json={"draft": {
        "plan_name": "别的计划",
        "start_date": _week_start().isoformat(),
        "race_date": None,
        "weeks": [{"week_index": 1, "focus": None, "sessions": [
            _session(1, "easy", 5),
        ]}],
    }}).json()["plan"]

    assert (
        client.patch(
            f"/api/plans/missing/sessions/{copied['sessions'][0]['id']}",
            json={"distance_km": 3},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/plans/{copied['id']}/sessions/missing",
            json={"distance_km": 3},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/plans/{copied['id']}/sessions/{other['sessions'][0]['id']}",
            json={"distance_km": 3},
        ).status_code
        == 404
    )


def test_update_session_rejects_invalid_fields(client, synced_garmin_plan):
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    url = f"/api/plans/{copied['id']}/sessions/{copied['sessions'][0]['id']}"

    assert client.patch(url, json={"bogus": 1}).status_code == 422
    assert client.patch(url, json={"distance_km": -1}).status_code == 422
    assert client.patch(url, json={"day_of_week": 8}).status_code == 422
    assert client.patch(url, json={"date": "not-a-date"}).status_code == 422
    assert client.patch(url, json={"session_type": "party"}).status_code == 422


def test_copy_and_update_foreign_plan_returns_404(client, synced_garmin_plan):
    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO users (id, email, created_at) "
            "VALUES ('u_other', 'other@example.com', ?)",
            (_now(),),
        )
        _insert_plan(
            conn,
            plan_id="manual:u_other:1",
            user_id="u_other",
            source="manual",
            read_only=0,
            external_id=None,
        )
        session_id = conn.execute(
            "SELECT id FROM plan_sessions WHERE plan_id = 'manual:u_other:1' "
            "ORDER BY id LIMIT 1"
        ).fetchone()["id"]
    finally:
        conn.close()

    assert client.post("/api/plans/manual:u_other:1/copy").status_code == 404
    assert (
        client.patch(
            f"/api/plans/manual:u_other:1/sessions/{session_id}",
            json={"distance_km": 4},
        ).status_code
        == 404
    )


def test_delete_account_removes_v2_rows(client, sample_draft):
    plan = client.post("/api/plans", json={"draft": sample_draft}).json()["plan"]
    session_id = plan["sessions"][0]["id"]
    now = _now()

    conn = _connect(client)
    try:
        conn.execute(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES ('upload_delete', 'u_local', "
            "'plan.png', 'image/png', 'parsed', NULL, NULL, ?, ?)",
            (now, now),
        )
        cursor = conn.execute(
            "INSERT INTO activities "
            "(user_id, source, external_id, started_at, sport, distance_m, "
            "duration_s, created_at, updated_at) VALUES ('u_local', 'garmin', "
            "'delete-me', ?, 'run', 8000, 3000, ?, ?)",
            (now, now, now),
        )
        activity_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO activity_classifications "
            "(activity_id, run_type, intensity, confidence, source, updated_at) "
            "VALUES (?, 'easy', 'easy', 'high', 'heuristic', ?)",
            (activity_id, now),
        )
        conn.execute(
            "INSERT INTO today_choices "
            "(id, user_id, date, plan_session_id, choice, shoe_id, created_at) "
            "VALUES ('choice_delete', 'u_local', ?, ?, 'planned', NULL, ?)",
            (date.today().isoformat(), session_id, now),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.delete("/api/account")
    assert r.status_code == 200

    conn = _connect(client)
    try:
        for table in (
            "training_plans",
            "plan_sessions",
            "plan_uploads",
            "today_choices",
        ):
            assert (
                conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE user_id = 'u_local'"
                ).fetchone()[0]
                == 0
            )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM activity_classifications "
                "WHERE activity_id = ?",
                (activity_id,),
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM users WHERE id = 'u_local'"
            ).fetchone()[0]
            == 0
        )
    finally:
        conn.close()
    assert client.get("/api/bootstrap").status_code == 401
