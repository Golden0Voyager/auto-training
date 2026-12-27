from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .profile_service import load_profile

RUNNING_TYPES = {"easy", "long", "tempo", "interval", "race", "recovery"}
HARD_TYPES = {"tempo", "interval", "race"}
DISTANCE_TOLERANCE_RATIO = 0.20
DISTANCE_TOLERANCE_MIN_KM = 2.0
DEFAULT_TIMEZONE = "Asia/Shanghai"
ACTIVITY_LIMIT = 2000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _zone(profile: dict) -> tzinfo:
    name = profile.get("timezone") if isinstance(profile, dict) else None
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


def _local_date(value: Any, tz: tzinfo) -> date | None:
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


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _session_type(session: dict) -> str:
    value = session.get("session_type") or session.get("type")
    return value.strip().lower() if isinstance(value, str) else ""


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
    if not 1 <= day <= 7:
        return None
    anchor = start - timedelta(days=start.isoweekday() - 1)
    return anchor + timedelta(days=(week - 1) * 7 + day - 1)


def _planned_intensity(session_type: str) -> str:
    if session_type == "long" or session_type in {"strength", "cross"}:
        return "moderate"
    if session_type in HARD_TYPES:
        return "hard"
    return "easy"


def _distance_ok(planned_km: float, actual_km: float) -> bool:
    tolerance = max(planned_km * DISTANCE_TOLERANCE_RATIO, DISTANCE_TOLERANCE_MIN_KM)
    return abs(actual_km - planned_km) <= tolerance + 1e-9


def _activity_rows(
    conn: sqlite3.Connection, user_id: str, tz: tzinfo
) -> list[dict]:
    rows = conn.execute(
        "SELECT id, started_at, distance_m FROM activities "
        "WHERE user_id = ? AND sport = 'run' "
        "ORDER BY started_at DESC, id DESC LIMIT ?",
        (user_id, ACTIVITY_LIMIT),
    ).fetchall()
    activities: list[dict] = []
    for row in rows:
        local_day = _local_date(row["started_at"], tz)
        if local_day is None:
            continue
        distance_m = _number(row["distance_m"])
        activities.append(
            {
                "id": row["id"],
                "date": local_day,
                "distance_km": (
                    distance_m / 1000.0 if distance_m is not None else None
                ),
                "started_at": row["started_at"] or "",
            }
        )
    return activities


def _linked_activity_ids(
    conn: sqlite3.Connection, user_id: str, plan_id: str
) -> set[int]:
    rows = conn.execute(
        "SELECT DISTINCT completed_activity_id FROM plan_sessions "
        "WHERE user_id = ? AND plan_id = ? AND completed_activity_id IS NOT NULL",
        (user_id, plan_id),
    ).fetchall()
    return {row["completed_activity_id"] for row in rows}


def _classification_source(
    conn: sqlite3.Connection, activity_id: int
) -> str | None:
    row = conn.execute(
        "SELECT source FROM activity_classifications WHERE activity_id = ?",
        (activity_id,),
    ).fetchone()
    return row["source"] if row else None


def _write_planned_classification(
    conn: sqlite3.Connection,
    activity_id: int,
    session_type: str,
) -> None:
    conn.execute(
        """
        INSERT INTO activity_classifications
          (activity_id, run_type, intensity, confidence, source, updated_at)
        VALUES (?, ?, ?, 'high', 'planned_match', ?)
        ON CONFLICT(activity_id) DO UPDATE SET
          run_type = excluded.run_type,
          intensity = excluded.intensity,
          confidence = excluded.confidence,
          source = excluded.source,
          updated_at = excluded.updated_at
        """,
        (activity_id, session_type, _planned_intensity(session_type), _now()),
    )


def _candidate_for_session(
    session_day: date,
    planned_km: float | None,
    activities: list[dict],
    used: set[int],
) -> dict | None:
    candidates = [
        activity
        for activity in activities
        if activity["id"] not in used and activity["date"] == session_day
    ]
    if not candidates:
        return None

    if planned_km is None or planned_km <= 0:
        return candidates[0] if len(candidates) == 1 else None

    scored: list[tuple[float, str, int, dict]] = []
    for activity in candidates:
        actual_km = activity["distance_km"]
        if actual_km is None:
            continue
        if not _distance_ok(planned_km, actual_km):
            continue
        scored.append(
            (
                abs(actual_km - planned_km),
                str(activity["started_at"]),
                activity["id"],
                activity,
            )
        )
    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    return scored[0][3]


def match_plan_activities(
    conn: sqlite3.Connection, user_id: str, plan_id: str | None = None
) -> int:
    profile = load_profile(conn, user_id)
    tz = _zone(profile)

    if plan_id is None:
        plan_rows = conn.execute(
            "SELECT * FROM training_plans WHERE user_id = ? AND status = 'active'",
            (user_id,),
        ).fetchall()
    else:
        plan_rows = conn.execute(
            "SELECT * FROM training_plans WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        ).fetchall()
    if not plan_rows:
        return 0

    activities = _activity_rows(conn, user_id, tz)
    if not activities:
        return 0
    matched = 0

    with conn:
        for plan_row in plan_rows:
            plan = dict(plan_row)
            used = _linked_activity_ids(conn, user_id, plan["id"])
            sessions = conn.execute(
                "SELECT * FROM plan_sessions WHERE plan_id = ? AND user_id = ? "
                "ORDER BY date IS NULL, date, week_index, day_of_week, external_id",
                (plan["id"], user_id),
            ).fetchall()
            for session_row in sessions:
                session = dict(session_row)
                if session["completed_activity_id"] is not None:
                    continue
                session_type = _session_type(session)
                if session_type not in RUNNING_TYPES:
                    continue
                session_day = _session_date(plan, session)
                if session_day is None:
                    continue
                candidate = _candidate_for_session(
                    session_day,
                    _number(session.get("distance_km")),
                    activities,
                    used,
                )
                if candidate is None:
                    continue

                cursor = conn.execute(
                    "UPDATE plan_sessions SET completed_activity_id = ?, "
                    "updated_at = ? WHERE id = ? AND user_id = ? "
                    "AND completed_activity_id IS NULL",
                    (candidate["id"], _now(), session["id"], user_id),
                )
                if cursor.rowcount == 0:
                    continue
                used.add(candidate["id"])
                matched += 1

                source = _classification_source(conn, candidate["id"])
                if source != "manual":
                    _write_planned_classification(
                        conn, candidate["id"], session_type
                    )

    return matched
