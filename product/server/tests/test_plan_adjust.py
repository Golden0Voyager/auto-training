from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import Any

import pytest

from boxgrid.plan_adjust import compute_fingerprint, load_snapshot
from boxgrid.plans import SESSION_FIELDS

TODAY = date(2026, 12, 31)
NOW = "2026-12-31T00:00:00+00:00"


def _insert_user(conn, user_id: str = "u1") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
        (user_id, f"{user_id}@example.com", NOW),
    )
    conn.commit()


def _session(
    sid: str,
    day_offset: int,
    stype: str = "easy",
    km: float | None = 8.0,
    **extra: Any,
) -> dict[str, Any]:
    day = TODAY + timedelta(days=day_offset)
    data: dict[str, Any] = {
        "id": sid,
        "plan_id": "p1",
        "user_id": "u1",
        "week_index": 1,
        "day_of_week": day.isoweekday(),
        "date": day.isoformat(),
        "session_type": stype,
        "distance_km": km,
        "duration_min": None,
        "target_pace": "5:40-6:00",
        "intensity": "hard" if stype in ("tempo", "interval", "race") else "easy",
        "notes": None,
        "source": "generated_race",
        "external_id": None,
        "confirmed": True,
        "completed_activity_id": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    data.update(extra)
    return data


def _make_plan(
    conn,
    plan_id: str = "p1",
    user_id: str = "u1",
    sessions: list[dict[str, Any]] | None = None,
    **plan_extra: Any,
) -> None:
    _insert_user(conn, user_id)
    plan = {
        "id": plan_id,
        "user_id": user_id,
        "source": "generated_race",
        "name": "全马周期",
        "goal_type": None,
        "race_date": "2027-03-01",
        "target_time": None,
        "start_date": "2026-12-01",
        "end_date": "2027-03-01",
        "current_week": 1,
        "status": "active",
        "external_id": None,
        "read_only": 0,
        "raw_json": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    plan.update(plan_extra)
    conn.execute(
        "INSERT INTO training_plans (id, user_id, source, name, goal_type, race_date,"
        " target_time, start_date, end_date, current_week, status, external_id,"
        " read_only, raw_json, created_at, updated_at) VALUES"
        " (:id, :user_id, :source, :name, :goal_type, :race_date, :target_time,"
        " :start_date, :end_date, :current_week, :status, :external_id,"
        " :read_only, :raw_json, :created_at, :updated_at)",
        plan,
    )
    for s in sessions or []:
        row = {k: s.get(k) for k in SESSION_FIELDS}
        row["plan_id"] = plan_id
        row["user_id"] = user_id
        row["confirmed"] = 1 if row["confirmed"] else 0
        conn.execute(
            "INSERT INTO plan_sessions (id, plan_id, user_id, week_index, day_of_week,"
            " date, session_type, distance_km, duration_min, target_pace, intensity,"
            " notes, source, external_id, confirmed, completed_activity_id,"
            " created_at, updated_at) VALUES (:id, :plan_id, :user_id, :week_index,"
            " :day_of_week, :date, :session_type, :distance_km, :duration_min,"
            " :target_pace, :intensity, :notes, :source, :external_id, :confirmed,"
            " :completed_activity_id, :created_at, :updated_at)",
            row,
        )
    conn.commit()


def _insert_activity(
    conn,
    act_id: int,
    started_at: str,
    km: float,
    user_id: str = "u1",
    sport: str = "run",
) -> None:
    conn.execute(
        "INSERT INTO activities (id, user_id, source, external_id, started_at, sport,"
        " distance_m, created_at, updated_at) VALUES (?, ?, 'test', ?, ?, ?, ?, ?, ?)",
        (act_id, user_id, f"ext-{act_id}", started_at, sport, km * 1000.0, NOW, NOW),
    )
    conn.commit()


def test_load_snapshot_fields_and_baseline_from_28d(conn) -> None:
    _make_plan(conn, sessions=[_session("s1", -2, "tempo", 10.0)])
    _insert_activity(conn, 1, "2026-12-28T22:00:00+08:00", 12.0)
    _insert_activity(conn, 2, "2026-12-01T08:00:00+08:00", 40.0)
    _insert_activity(conn, 3, "2026-12-29T08:00:00+08:00", 999.0, sport="ride")

    snap = load_snapshot(conn, "u1", "p1", TODAY)

    assert snap["plan"]["id"] == "p1"
    assert snap["plan"]["read_only"] is False
    assert len(snap["sessions"]) == 1
    assert snap["sessions"][0]["confirmed"] is True
    assert [a["id"] for a in snap["past_activities"]] == [1]
    assert snap["past_activities"][0]["local_date"] == "2026-12-28"
    # 28 天窗口 [12-04, 12-31] 内只有 12km（12-01 的 40km 不在窗口内，骑行 999km 不算）
    assert snap["baseline_weekly_km"] == 3.0


def test_load_snapshot_baseline_falls_back_to_profile_and_pure_select(conn) -> None:
    from boxgrid.profile_service import save_profile

    _make_plan(conn, sessions=[_session("s1", -1, "easy", 8.0)])
    save_profile(conn, "u1", {"level": {"weekly_km": 36}})
    before_sessions = [
        tuple(dict(r).values())
        for r in conn.execute("SELECT * FROM plan_sessions").fetchall()
    ]
    snap = load_snapshot(conn, "u1", "p1", TODAY)
    after_sessions = [
        tuple(dict(r).values())
        for r in conn.execute("SELECT * FROM plan_sessions").fetchall()
    ]
    assert snap["baseline_weekly_km"] == 36.0
    assert before_sessions == after_sessions


def test_load_snapshot_unknown_plan_raises_keyerror(conn) -> None:
    with pytest.raises(KeyError):
        load_snapshot(conn, "u1", "missing", TODAY)


def test_compute_fingerprint_order_independent_and_sensitive(conn) -> None:
    _make_plan(conn, sessions=[_session("b", 2), _session("a", 1)])
    s1 = load_snapshot(conn, "u1", "p1", TODAY)
    s2 = copy.deepcopy(s1)
    s2["sessions"].reverse()

    assert compute_fingerprint(s1) == compute_fingerprint(s2)
    assert len(compute_fingerprint(s1)) == 64

    variants = []
    v1 = copy.deepcopy(s1)
    v1["sessions"][0]["distance_km"] = 12.0
    variants.append(v1)
    v2 = copy.deepcopy(s1)
    v2["past_activities"] = [{
        "id": 99, "started_at": NOW, "distance_m": 5000.0, "local_date": "2026-12-30"
    }]
    variants.append(v2)
    v3 = copy.deepcopy(s1)
    v3["paces"] = {"E": {"fast": 300, "slow": 330}}
    variants.append(v3)

    base = compute_fingerprint(s1)
    for variant in variants:
        assert compute_fingerprint(variant) != base
