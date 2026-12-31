from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import Any

import pytest

from boxgrid.plan_adjust import build_adjustment, compute_fingerprint, load_snapshot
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


def _snap(sessions: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "plan": {"id": "p1", "name": "测试", "source": "manual", "status": "active",
                 "read_only": False, "race_date": "2027-03-01", "updated_at": NOW},
        "sessions": sessions,
        "past_activities": [],
        "classifications": {},
        "paces": {"E": {"fast": 330, "slow": 360}, "T": {"fast": 285, "slow": 290}, "I": {"fast": 270, "slow": 275}},
        "baseline_weekly_km": 30.0,
    }
    base.update(extra)
    return base


def test_conservative_low_completion_scales_to_070_and_respects_protected() -> None:
    sessions = [
        _session("past1", -3, "easy", 10.0),
        _session("past2", -2, "tempo", 10.0),
        _session("today_done", 0, "interval", 10.0, completed_activity_id=88),
        _session("race_day", 5, "race", 42.2),
        _session("future_e", 1, "easy", 10.0, duration_min=60),
        _session("tiny", 2, "easy", 2.5, notes="自定义备注"),
        _session("future_t", 3, "tempo", 10.0, target_pace="4:45-4:50", intensity="hard"),
        _session("after_win", 7, "easy", 10.0),
    ]
    snap = _snap(sessions, past_activities=[
        {"id": 1, "started_at": NOW, "distance_m": 10000.0, "local_date": "2026-12-28"},
        {"id": 2, "started_at": NOW, "distance_m": 2000.0, "local_date": "2026-12-29"},
    ])
    res = build_adjustment(snap, "conservative", TODAY)
    by_id = {c["session_id"]: c for c in res["changes"]}

    assert "past1" not in by_id and "past2" not in by_id
    assert "today_done" not in by_id and "race_day" not in by_id and "after_win" not in by_id
    assert by_id["future_e"]["after"]["distance_km"] == 7.0
    assert by_id["future_e"]["after"]["duration_min"] is None
    assert by_id["future_e"]["before"]["distance_km"] == 10.0
    # 2.5 * 0.7 = 1.75 < 2.0 → rest；自定义 notes 保留
    assert by_id["tiny"]["after"]["session_type"] == "rest"
    assert by_id["tiny"]["after"]["distance_km"] is None
    assert by_id["tiny"]["after"]["target_pace"] is None
    assert by_id["tiny"]["after"]["notes"] == "自定义备注"
    # past1(10)+past2(10)=20 计划跑量，actual=12 → ratio=0.6 < 0.7 → 系数 0.70
    assert res["meta"]["completion_ratio"] == 0.6
    assert by_id["future_e"]["after"]["distance_km"] == 7.0
    assert by_id["future_t"]["after"]["session_type"] == "tempo"
    assert by_id["future_t"]["after"]["distance_km"] == 7.0


def test_conservative_scales_at_low_ratio_and_surge_ratio() -> None:
    # planned past = 20km (2 sessions of 10km)
    past = [_session("p1", -4, "easy", 10), _session("p2", -3, "easy", 10)]
    # ratio = 8/20 = 0.40 < 0.70 → scale 0.70
    res_low = build_adjustment(_snap(
        past + [_session("f1", 1, "easy", 10.0)],
        past_activities=[{"id": 1, "started_at": NOW, "distance_m": 8000.0, "local_date": "2026-12-27"}],
    ), "conservative", TODAY)
    assert res_low["changes"][0]["after"]["distance_km"] == 7.0
    assert res_low["meta"]["completion_ratio"] == 0.4
    assert any("七折" in w for w in res_low["meta"]["warnings"])

    # ratio = 30/20 = 1.5 > 1.3 → scale 0.90
    res_high = build_adjustment(_snap(
        past + [_session("f1", 1, "easy", 10.0)],
        past_activities=[{"id": 1, "started_at": NOW, "distance_m": 30000.0, "local_date": "2026-12-27"}],
    ), "conservative", TODAY)
    assert res_high["changes"][0]["after"]["distance_km"] == 9.0


def test_guardrails_yesterday_load_and_consecutive_hard() -> None:
    sessions = [
        _session("y_run", -1, "long", 20.0, completed_activity_id=50),
        _session("t_hard", 0, "tempo", 10.0),
        _session("t_easy", 1, "easy", 8.0),
        _session("hard_a", 2, "interval", 10.0),
        _session("hard_b", 3, "tempo", 8.0),
        _session("hard_c", 4, "interval", 8.0),
        _session("long_after", 5, "long", 20.0),
        _session("hard_after_long", 6, "tempo", 8.0),
    ]
    # 昨天实际活动 id=50（20km）关联到昨天的 long 课：past_planned=20km、actual=20km → ratio=1.0 不触发缩量
    acts = [{"id": 50, "started_at": "2026-12-30T07:00:00+08:00", "distance_m": 20000.0, "local_date": "2026-12-30"}]
    # 分类为 manual easy 时不算昨天负荷 → t_hard 完全不变
    snap_no_load = _snap(sessions, past_activities=acts, classifications={
        "50": {"run_type": "easy", "intensity": "easy", "source": "manual"}
    })
    res_no = build_adjustment(snap_no_load, "conservative", TODAY)
    assert "t_hard" not in {c["session_id"] for c in res_no["changes"]}

    # manual run_type=long 触发昨天负荷 → 今天降级；连续 hard_a/hard_b → hard_b 降 easy，hard_c 保留；tempo 后 long 不误降
    snap = _snap(sessions, past_activities=acts, classifications={
        "50": {"run_type": "long", "intensity": "moderate", "source": "manual"}
    })
    res = build_adjustment(snap, "conservative", TODAY)
    by_id = {c["session_id"]: c for c in res["changes"]}
    assert by_id["t_hard"]["after"]["session_type"] == "easy"
    assert by_id["t_hard"]["after"]["intensity"] == "easy"
    assert by_id["t_hard"]["after"]["target_pace"] == "5:30-6:00"
    assert by_id["t_hard"]["after"]["notes"] == "轻松跑"
    assert "hard_b" in by_id and by_id["hard_b"]["after"]["session_type"] == "easy"
    assert "hard_c" not in by_id  # hard_b 已降 easy，不连锁误伤第 3 天
    assert "long_after" not in by_id
    assert "hard_after_long" not in by_id  # long 后一天接 tempo 允许


def test_build_adjustment_invalid_strategy_raises() -> None:
    with pytest.raises(ValueError):
        build_adjustment(_snap([_session("s1", 1)]), "weird", TODAY)
