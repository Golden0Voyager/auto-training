from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from boxgrid import plans
from boxgrid.plan_adjust import (
    FingerprintMismatchError,
    apply_plan_adjustment,
    preview_plan_adjustment,
)
from boxgrid.plans import SESSION_FIELDS
from boxgrid.profile_service import load_profile, save_profile

TODAY = date(2026, 12, 31)
NOW = "2026-12-31T00:00:00+00:00"


def _setup_user(conn, user_id: str = "u1") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
        (user_id, f"{user_id}@example.com", NOW),
    )
    conn.commit()


def _mk_session(sid: str, offset: int, stype: str = "easy", km: float | None = 10.0) -> dict[str, Any]:
    day = TODAY + timedelta(days=offset)
    return {
        "id": sid,
        "week_index": 1,
        "day_of_week": day.isoweekday(),
        "date": day.isoformat(),
        "session_type": stype,
        "distance_km": km,
        "duration_min": None,
        "target_pace": "5:40-6:00",
        "intensity": "easy",
        "notes": None,
        "source": "generated_race",
        "external_id": None,
        "confirmed": True,
        "completed_activity_id": None,
        "created_at": NOW,
        "updated_at": NOW,
    }


def _mk_plan(
    conn,
    plan_id: str,
    sessions: list[dict],
    read_only: int = 0,
    source: str = "generated_race",
    status: str = "active",
    user_id: str = "u1",
) -> None:
    _setup_user(conn, user_id)
    conn.execute(
        "INSERT INTO training_plans (id, user_id, source, name, start_date, end_date,"
        " current_week, status, read_only, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (plan_id, user_id, source, f"计划{plan_id}", "2026-12-01", "2027-03-01", 1, status, read_only, NOW, NOW),
    )
    for s in sessions:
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


def _add_run(conn, act_id: int, offset: int, km: float) -> None:
    day = (TODAY + timedelta(days=offset)).isoformat()
    conn.execute(
        "INSERT INTO activities (id, user_id, source, external_id, started_at, sport,"
        " distance_m, created_at, updated_at) VALUES (?, 'u1', 'test', ?, ?, 'run', ?, ?, ?)",
        (act_id, f"ext-{act_id}", f"{day}T07:00:00+08:00", km * 1000.0, NOW, NOW),
    )
    conn.commit()


def _session_km(conn, sid: str) -> float | None:
    row = conn.execute("SELECT distance_km FROM plan_sessions WHERE id = ?", (sid,)).fetchone()
    return row["distance_km"] if row else None


def _plan_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM training_plans").fetchone()["n"]


def test_save_profile_commit_false_can_rollback(conn) -> None:
    _setup_user(conn)
    save_profile(conn, "u1", {"current_plan_id": "temp"}, commit=False)
    assert conn.in_transaction is True
    conn.rollback()
    assert load_profile(conn, "u1").get("current_plan_id") != "temp"
    # 默认 commit=True 保持提交行为
    save_profile(conn, "u1", {"current_plan_id": "saved"})
    assert conn.in_transaction is False


def test_copy_plan_public_behavior_unchanged(conn) -> None:
    _mk_plan(conn, "p1", [_mk_session("s1", 2, "easy", 8.0)])
    copied = plans.copy_plan(conn, "u1", "p1")
    assert copied["id"] != "p1"
    assert copied["source"] == "manual"
    assert copied["read_only"] is False
    assert len(copied["sessions"]) == 1
    assert copied["sessions"][0]["distance_km"] == 8.0


def test_apply_editable_updates_in_place_and_keeps_current_pointer(conn) -> None:
    sessions = [
        _mk_session("past1", -4, "easy", 10.0),
        _mk_session("past2", -3, "easy", 10.0),
        _mk_session("fut1", 1, "easy", 10.0),
        _mk_session("fut2", 2, "easy", 10.0),
    ]
    _mk_plan(conn, "p_other", [_mk_session("o1", 1, "easy", 5.0)])
    _mk_plan(conn, "p1", sessions)
    save_profile(conn, "u1", {"current_plan_id": "p_other"})
    _add_run(conn, 1, -4, 6.0)  # past actual = 6km / planned 20km = 0.3 → 七折

    preview = preview_plan_adjustment(conn, "u1", "p1", "conservative", today=TODAY)
    assert preview["requires_copy"] is False
    assert len(preview["changes"]) == 2
    assert _session_km(conn, "fut1") == 10.0  # preview 不改库

    res = apply_plan_adjustment(conn, "u1", "p1", "conservative", preview["base_fingerprint"], today=TODAY)
    assert res["plan_id"] == "p1"
    assert res["applied_count"] == 2
    assert _session_km(conn, "fut1") == 7.0
    assert _session_km(conn, "past1") == 10.0
    assert load_profile(conn, "u1")["current_plan_id"] == "p_other"  # 不偷切当前计划


def test_apply_read_only_garmin_copies_and_switches(conn) -> None:
    sessions = [
        _mk_session("gp1", -3, "easy", 10.0),
        _mk_session("gfut1", 1, "easy", 10.0),
        _mk_session("gfut2", 2, "easy", 10.0),
    ]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    save_profile(conn, "u1", {"current_plan_id": "g1"})
    _add_run(conn, 1, -3, 5.0)  # ratio 5/10 = 0.5 → 0.7

    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)
    assert preview["requires_copy"] is True
    assert _plan_count(conn) == 1

    res = apply_plan_adjustment(conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY)
    new_id = res["plan_id"]
    assert new_id != "g1"
    assert res["applied_count"] == 2
    new_plan = plans.get_plan(conn, "u1", new_id)
    assert new_plan["read_only"] is False
    assert new_plan["source"] == "manual"
    assert load_profile(conn, "u1")["current_plan_id"] == new_id
    # 原 Garmin 计划完全未变
    assert _session_km(conn, "gfut1") == 10.0
    new_kms = sorted(s["distance_km"] for s in new_plan["sessions"] if s["date"] >= TODAY.isoformat())
    assert new_kms == [7.0, 7.0]


def test_apply_fingerprint_mismatch_and_no_partial_copy(conn) -> None:
    sessions = [_mk_session("gfut1", 1, "easy", 10.0)]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)

    # preview 后补录一条回看期活动 → 指纹过期
    _add_run(conn, 99, -2, 8.0)
    with pytest.raises(FingerprintMismatchError):
        apply_plan_adjustment(conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY)
    assert _plan_count(conn) == 1  # 没留下副本
    assert _session_km(conn, "gfut1") == 10.0


def test_apply_rolls_back_everything_on_late_failure(conn, monkeypatch) -> None:
    sessions = [
        _mk_session("gp1", -3, "easy", 10.0),
        _mk_session("gfut1", 1, "easy", 10.0),
    ]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)

    def boom(*args, **kwargs):
        raise RuntimeError("injected failure before profile save")

    monkeypatch.setattr("boxgrid.plan_adjust.save_profile", boom)
    with pytest.raises(RuntimeError, match="injected failure"):
        apply_plan_adjustment(conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY)
    # 回滚后：无新计划、原课次未改、无残留未提交事务
    assert _plan_count(conn) == 1
    assert _session_km(conn, "gfut1") == 10.0
    assert conn.in_transaction is False


def test_apply_rejects_when_local_date_crosses_midnight(conn) -> None:
    from datetime import timedelta as td

    sessions = [
        _mk_session("past_missed", -1, "easy", 10.0),
        _mk_session("f_day6", 6, "easy", 10.0),
        _mk_session("f_day7", 7, "easy", 10.0),
    ]
    _mk_plan(conn, "p_date", sessions)
    preview = preview_plan_adjustment(conn, "u1", "p_date", "conservative", today=TODAY)
    with pytest.raises(FingerprintMismatchError):
        apply_plan_adjustment(
            conn,
            "u1",
            "p_date",
            "conservative",
            preview["base_fingerprint"],
            today=TODAY + td(days=1),
        )


def test_read_only_apply_consumes_preview_atomically(conn) -> None:
    sessions = [
        _mk_session("gp1", -3, "easy", 10.0),
        _mk_session("gfut1", 1, "easy", 10.0),
    ]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    save_profile(conn, "u1", {"current_plan_id": "g1"})
    _add_run(conn, 1, -3, 4.0)
    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)

    res = apply_plan_adjustment(conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY)
    assert _plan_count(conn) == 2
    # 用同一 fingerprint 重放只读计划的 apply → 409 领域异常，且不再生成副本
    with pytest.raises(FingerprintMismatchError):
        apply_plan_adjustment(conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY)
    assert _plan_count(conn) == 2
    assert load_profile(conn, "u1")["current_plan_id"] == res["plan_id"]


def test_read_only_copy_preserves_today_completed_session(conn) -> None:
    today_done = _mk_session("today_done", 0, "easy", 10.0)
    fut = _mk_session("fut_easy", 2, "easy", 10.0)
    p1 = _mk_session("g_done:past1", -4, "easy", 10.0)
    p2 = _mk_session("g_done:past2", -3, "easy", 10.0)
    # ratio = actual 10km / planned 40km（past 20 + today 10 + fut 10 中 past=20 → 10/30=0.33）< 0.7
    _mk_plan(conn, "g_done", [today_done, fut, p1, p2], read_only=1, source="garmin_scheduled")
    _add_run(conn, 77, 0, 10.0)
    conn.execute("UPDATE plan_sessions SET completed_activity_id = 77 WHERE id = 'today_done'")
    conn.commit()

    preview = preview_plan_adjustment(conn, "u1", "g_done", "conservative", today=TODAY)
    changed_ids = {c["session_id"] for c in preview["changes"]}
    assert "today_done" not in changed_ids

    res = apply_plan_adjustment(conn, "u1", "g_done", "conservative", preview["base_fingerprint"], today=TODAY)
    new_plan = plans.get_plan(conn, "u1", res["plan_id"])
    copy_today = next(s for s in new_plan["sessions"] if s["date"] == TODAY.isoformat())
    assert copy_today["distance_km"] == 10.0
    assert copy_today["completed_activity_id"] == 77


def _mk_extra_session(conn, s: dict, plan_id: str) -> None:
    row = {k: s.get(k) for k in SESSION_FIELDS}
    row["plan_id"] = plan_id
    row["user_id"] = "u1"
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
