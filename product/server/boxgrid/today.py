from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .activity_classifier import load_classifications
from .plan_check import check_today, check_week
from .plans import get_active_plan, list_plan_sessions
from .profile_service import load_profile

SHOE_ROLE_BY_SESSION = {
    "race": "RACE",
    "interval": "SPEED",
    "tempo": "SPEED",
    "long": "LONG",
    "easy": "DAILY",
    "recovery": "RECOVERY",
}

CHOICES = frozenset({"planned", "easy", "rest"})
SESSION_PRIORITY = {
    "race": 0,
    "interval": 1,
    "tempo": 2,
    "long": 3,
    "easy": 4,
    "recovery": 5,
}

DEFAULT_TIMEZONE = "Asia/Shanghai"
RECENT_ACTIVITY_LIMIT = 5
ACTIVITY_LOOKBACK_DAYS = 90
ACTIVITY_LIMIT = 200
LOAD_WINDOW_DAYS = 28
LOAD_SPIKE_RATIO = 1.5
NO_RUN_EASY_MINUTES = 25
DEFAULT_EASY_MINUTES = 40


def _zone(profile: dict) -> tzinfo:
    name = None
    if isinstance(profile, dict):
        name = profile.get("timezone")
    if not isinstance(name, str) or not name:
        name = DEFAULT_TIMEZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        pass
    try:
        return ZoneInfo(DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone(timedelta(hours=8))


def local_today(profile: dict, now_utc: datetime | None = None) -> date:
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(_zone(profile)).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _activity_date(activity: dict, tz: tzinfo) -> date | None:
    value = activity.get("started_at")
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        return value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone(tz).date()
    return parsed.date()


def _run_activities(
    conn: sqlite3.Connection,
    user_id: str,
    since: date,
    limit: int = ACTIVITY_LIMIT,
) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM activities "
        "WHERE user_id = ? AND sport = 'run' AND started_at >= ? "
        "ORDER BY started_at DESC LIMIT ?",
        (user_id, since.isoformat(), limit),
    ).fetchall()
    return [dict(row) for row in rows]


def _recent_runs(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM activities WHERE user_id = ? AND sport = 'run' "
        "ORDER BY started_at DESC LIMIT ?",
        (user_id, RECENT_ACTIVITY_LIMIT),
    ).fetchall()
    activities = [dict(row) for row in rows]
    classifications = load_classifications(
        conn, [activity["id"] for activity in activities]
    )
    for activity in activities:
        activity["classification"] = classifications.get(activity["id"])
    return activities


def _check_inputs(
    conn: sqlite3.Connection, user_id: str, today: date
) -> tuple[list[dict], dict]:
    since = today - timedelta(days=ACTIVITY_LOOKBACK_DAYS)
    activities = _run_activities(conn, user_id, since)
    classifications = load_classifications(
        conn, [activity["id"] for activity in activities]
    )
    return activities, classifications


def _session_date(plan: dict, session: dict) -> date | None:
    parsed = _as_date(session.get("date"))
    if parsed is not None:
        return parsed
    start = _as_date(plan.get("start_date"))
    if start is None:
        return None
    week = session.get("week_index")
    day = session.get("day_of_week")
    if isinstance(week, bool) or not isinstance(week, int):
        return None
    if isinstance(day, bool) or not isinstance(day, int):
        return None
    anchor = start - timedelta(days=start.isoweekday() - 1)
    return anchor + timedelta(days=(week - 1) * 7 + day - 1)


def _session_type(session: dict) -> str:
    value = session.get("session_type") or session.get("type")
    return value if isinstance(value, str) else ""


def _today_session(plan: dict, today: date) -> dict | None:
    candidates = [
        session
        for session in plan.get("sessions", [])
        if _session_date(plan, session) == today
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda session: (
            SESSION_PRIORITY.get(_session_type(session), len(SESSION_PRIORITY)),
            str(session.get("id") or ""),
        ),
    )


def _session_payload(session: dict, fallback_date: date | None = None) -> dict:
    session_date = session.get("date")
    if session_date is None and fallback_date is not None:
        session_date = fallback_date.isoformat()
    return {
        "id": session.get("id"),
        "plan_id": session.get("plan_id"),
        "date": session_date,
        "type": _session_type(session),
        "distance_km": session.get("distance_km"),
        "duration_min": session.get("duration_min"),
        "target_pace": session.get("target_pace"),
        "intensity": session.get("intensity"),
        "notes": session.get("notes"),
        "confirmed": bool(session.get("confirmed", False)),
    }


def _rest_session(plan_id: str | None, today: date) -> dict:
    return {
        "id": None,
        "plan_id": plan_id,
        "date": today.isoformat(),
        "type": "rest",
        "distance_km": None,
        "duration_min": None,
        "target_pace": None,
        "intensity": "easy",
        "notes": None,
        "confirmed": True,
    }


def _generated_session(
    today: date, session_type: str, duration_min: int | None
) -> dict:
    return {
        "id": None,
        "plan_id": None,
        "date": today.isoformat(),
        "type": session_type,
        "distance_km": None,
        "duration_min": duration_min,
        "target_pace": None,
        "intensity": "easy",
        "notes": None,
        "confirmed": False,
    }


def _today_or_raise(today: date) -> date:
    parsed = _as_date(today)
    if parsed is None:
        raise ValueError("日期无效")
    return parsed


def latest_choice(
    conn: sqlite3.Connection, user_id: str, today: date
) -> dict | None:
    row = conn.execute(
        "SELECT * FROM today_choices "
        "WHERE user_id = ? AND date = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (user_id, today.isoformat()),
    ).fetchone()
    return dict(row) if row is not None else None


def _effective_session(
    session: dict, choice: dict | None
) -> tuple[dict, str | None]:
    session_type = _session_type(session)
    role = SHOE_ROLE_BY_SESSION.get(session_type)
    if choice is None or choice.get("choice") == "planned":
        return session, role

    if choice.get("choice") == "easy":
        effective = dict(session)
        effective["planned_type"] = session_type
        effective["type"] = "easy"
        effective["intensity"] = "easy"
        effective["target_pace"] = None
        return effective, SHOE_ROLE_BY_SESSION["easy"]

    if choice.get("choice") == "rest":
        effective = dict(session)
        effective["planned_type"] = session_type
        effective["type"] = "rest"
        effective["distance_km"] = None
        effective["duration_min"] = None
        effective["target_pace"] = None
        effective["intensity"] = "easy"
        return effective, None

    return session, role


def get_today(
    conn: sqlite3.Connection, user_id: str, today: date
) -> dict:
    day = _today_or_raise(today)
    profile = load_profile(conn, user_id)
    choice = latest_choice(conn, user_id, day)
    plan = get_active_plan(conn, user_id)
    payload = {
        "date": day.isoformat(),
        "mode": "no_plan",
        "plan": plan,
        "session": None,
        "check": None,
        "shoe_role": None,
        "choice": choice,
        "recent_activities": _recent_runs(conn, user_id),
    }
    if plan is None:
        return payload

    payload["mode"] = "planned"
    session = _today_session(plan, day)
    if session is None:
        base = _rest_session(plan["id"], day)
    else:
        base = _session_payload(session, day)

    effective, role = _effective_session(base, choice)
    payload["session"] = effective
    payload["shoe_role"] = role

    if _session_type(effective) == "rest":
        payload["check"] = check_today(
            effective, [], {}, profile, day
        ).to_dict()
        return payload

    activities, classifications = _check_inputs(conn, user_id, day)
    payload["check"] = check_today(
        effective, activities, classifications, profile, day
    ).to_dict()
    return payload


def _load_metrics(
    activities: list[dict], today: date, tz: tzinfo
) -> dict[str, Any]:
    run_last_7 = False
    load_7d = 0.0
    load_28d = 0.0
    baseline_load = False
    for activity in activities:
        activity_day = _activity_date(activity, tz)
        if activity_day is None:
            continue
        age = (today - activity_day).days
        if age < 0 or age >= LOAD_WINDOW_DAYS:
            continue
        load = _number(activity.get("training_load"))
        if age < 7:
            run_last_7 = True
        if load is None:
            continue
        load_28d += load
        if age < 7:
            load_7d += load
        else:
            baseline_load = True
    weekly_average = load_28d / (LOAD_WINDOW_DAYS / 7)
    load_spike = (
        baseline_load
        and load_28d > 0
        and load_7d > LOAD_SPIKE_RATIO * weekly_average
    )
    return {
        "run_last_7d": run_last_7,
        "load_7d": load_7d,
        "load_28d": load_28d,
        "load_spike": load_spike,
    }


def generate_today(
    conn: sqlite3.Connection, user_id: str, today: date
) -> dict:
    day = _today_or_raise(today)
    profile = load_profile(conn, user_id)
    since = day - timedelta(days=LOAD_WINDOW_DAYS - 1)
    activities = _run_activities(conn, user_id, since)
    metrics = _load_metrics(activities, day, _zone(profile))

    if not metrics["run_last_7d"]:
        session = _generated_session(day, "easy", NO_RUN_EASY_MINUTES)
    elif metrics["load_spike"]:
        session = _generated_session(day, "rest", None)
    else:
        session = _generated_session(day, "easy", DEFAULT_EASY_MINUTES)

    return {
        "date": day.isoformat(),
        "mode": "generated_today",
        "plan": None,
        "session": session,
        "check": None,
        "shoe_role": SHOE_ROLE_BY_SESSION.get(session["type"]),
        "recent_activities": _recent_runs(conn, user_id),
    }


def record_choice(
    conn: sqlite3.Connection,
    user_id: str,
    today: date,
    plan_session_id: str | None,
    choice: str,
    shoe_id: str | None,
) -> dict:
    day = _today_or_raise(today)
    if not isinstance(choice, str) or choice not in CHOICES:
        raise ValueError("choice 必须是 planned、easy 或 rest")

    if plan_session_id is not None:
        if not isinstance(plan_session_id, str) or not plan_session_id:
            raise ValueError("plan_session_id 无效")
        owned = conn.execute(
            "SELECT id FROM plan_sessions WHERE id = ? AND user_id = ?",
            (plan_session_id, user_id),
        ).fetchone()
        if owned is None:
            raise KeyError(plan_session_id)

    if shoe_id is not None:
        if not isinstance(shoe_id, str) or not shoe_id:
            raise ValueError("shoe_id 无效")
        owned_shoe = conn.execute(
            "SELECT id FROM user_shoes WHERE id = ? AND user_id = ?",
            (shoe_id, user_id),
        ).fetchone()
        if owned_shoe is None:
            raise KeyError(shoe_id)

    choice_id = f"choice_{uuid4().hex}"
    created_at = _now()
    with conn:
        conn.execute(
            "INSERT INTO today_choices "
            "(id, user_id, date, plan_session_id, choice, shoe_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                choice_id,
                user_id,
                day.isoformat(),
                plan_session_id,
                choice,
                shoe_id,
                created_at,
            ),
        )
    return {
        "id": choice_id,
        "date": day.isoformat(),
        "plan_session_id": plan_session_id,
        "choice": choice,
        "shoe_id": shoe_id,
        "created_at": created_at,
    }


def _plan_row(
    conn: sqlite3.Connection, user_id: str, plan_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM training_plans WHERE id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchone()
    if row is None:
        raise KeyError(plan_id)
    return row


def _week_bounds(day: date) -> tuple[date, date]:
    start = day - timedelta(days=day.isoweekday() - 1)
    return start, start + timedelta(days=6)


def _sessions_for_week(
    plan: dict, sessions: list[dict], day: date
) -> list[dict]:
    start, end = _week_bounds(day)
    dated: list[dict] = []
    resolved_any = False
    for session in sessions:
        resolved = _session_date(plan, session)
        if resolved is None:
            continue
        resolved_any = True
        if start <= resolved <= end:
            dated.append(session)
    if resolved_any:
        return dated

    start_date = _as_date(plan.get("start_date"))
    current_week = plan.get("current_week")
    if start_date is not None:
        anchor = start_date - timedelta(days=start_date.isoweekday() - 1)
        target_week = (day - anchor).days // 7 + 1
    elif isinstance(current_week, int) and not isinstance(current_week, bool):
        target_week = current_week
    else:
        target_week = 1
    week_sessions = [
        session
        for session in sessions
        if session.get("week_index") == target_week
    ]
    return week_sessions or sessions


def check_plan_week(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id: str,
    today: date,
) -> dict:
    day = _today_or_raise(today)
    row = _plan_row(conn, user_id, plan_id)
    plan = dict(row)
    sessions = list_plan_sessions(conn, user_id, plan_id)
    week_sessions = _sessions_for_week(plan, sessions, day)
    profile = load_profile(conn, user_id)
    activities, classifications = _check_inputs(conn, user_id, day)
    return check_week(
        week_sessions,
        activities,
        classifications,
        profile,
        day,
        plan_race_date=plan.get("race_date"),
    ).to_dict()
