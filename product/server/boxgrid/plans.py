from __future__ import annotations

import json
import math
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from .plan_match import match_plan_activities
from .plan_parser import INTENSITIES, SESSION_TYPES, validate_plan_draft
from .profile_service import load_profile, save_profile

SOURCE_PRIORITY = {
    "garmin_active": 0,
    "garmin_scheduled": 1,
    "upload": 2,
    "manual": 3,
    "generated_today": 4,
    "generated_week": 5,
    "generated_race": 6,
}

PLAN_FIELDS = (
    "id",
    "user_id",
    "source",
    "name",
    "goal_type",
    "race_date",
    "target_time",
    "start_date",
    "end_date",
    "current_week",
    "status",
    "external_id",
    "read_only",
    "created_at",
    "updated_at",
)

SESSION_FIELDS = (
    "id",
    "plan_id",
    "user_id",
    "week_index",
    "day_of_week",
    "date",
    "session_type",
    "distance_km",
    "duration_min",
    "target_pace",
    "intensity",
    "notes",
    "source",
    "external_id",
    "confirmed",
    "completed_activity_id",
    "created_at",
    "updated_at",
)

EDITABLE_SESSION_FIELDS = frozenset(
    {
        "week_index",
        "day_of_week",
        "date",
        "session_type",
        "distance_km",
        "duration_min",
        "target_pace",
        "intensity",
        "notes",
        "confirmed",
    }
)

DEFAULT_PLAN_NAME = "训练计划"
COPY_SUFFIX = "（副本）"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _as_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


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


def _session_payload(row: sqlite3.Row) -> dict:
    data = {field: row[field] for field in SESSION_FIELDS}
    data["confirmed"] = bool(data["confirmed"])
    return data


def _sessions_for_plan(
    conn: sqlite3.Connection, user_id: str, plan_id: str
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT * FROM plan_sessions
        WHERE plan_id = ? AND user_id = ?
        ORDER BY date IS NULL, date, week_index, day_of_week, external_id
        """,
        (plan_id, user_id),
    ).fetchall()
    return [_session_payload(row) for row in rows]


def _plan_payload(
    conn: sqlite3.Connection, user_id: str, row: sqlite3.Row
) -> dict:
    data = {field: row[field] for field in PLAN_FIELDS}
    data["read_only"] = bool(data["read_only"])
    data["sessions"] = _sessions_for_plan(conn, user_id, row["id"])
    return data


def list_plan_sessions(
    conn: sqlite3.Connection, user_id: str, plan_id: str
) -> list[dict]:
    _plan_row(conn, user_id, plan_id)
    return _sessions_for_plan(conn, user_id, plan_id)


def list_plans(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT * FROM training_plans
        WHERE user_id = ?
        ORDER BY
          CASE status
            WHEN 'active' THEN 0
            WHEN 'draft' THEN 1
            WHEN 'completed' THEN 2
            ELSE 3
          END,
          created_at DESC,
          id
        """,
        (user_id,),
    ).fetchall()
    return [_plan_payload(conn, user_id, row) for row in rows]


def _draft_sessions(draft: dict) -> list[dict]:
    start = _as_date(draft.get("start_date"))
    anchor = (
        start - timedelta(days=start.isoweekday() - 1) if start else None
    )
    sessions: list[dict] = []
    position = 0
    for week in draft["weeks"]:
        week_index = week["week_index"]
        for item in week["sessions"]:
            position += 1
            session_date = _as_date(item.get("date"))
            day_of_week = item.get("day_of_week")
            if session_date is None and anchor is not None and day_of_week:
                offset = (week_index - 1) * 7 + day_of_week - 1
                session_date = anchor + timedelta(days=offset)
            sessions.append(
                {
                    "position": position,
                    "week_index": week_index,
                    "day_of_week": day_of_week,
                    "date": (
                        session_date.isoformat() if session_date else None
                    ),
                    "session_type": item["type"],
                    "distance_km": item["distance_km"],
                    "duration_min": item["duration_min"],
                    "target_pace": item["target_pace"],
                    "intensity": item["intensity"],
                    "notes": item["notes"],
                }
            )
    return sessions


def _session_dates(sessions: list[dict]) -> list[str]:
    return [s["date"] for s in sessions if s["date"]]


def _start_date(draft: dict, sessions: list[dict]) -> str | None:
    if draft.get("start_date"):
        return draft["start_date"]
    dates = _session_dates(sessions)
    return min(dates) if dates else None


def _end_date(draft: dict, sessions: list[dict]) -> str | None:
    dates = _session_dates(sessions)
    if dates:
        return max(dates)
    return draft.get("race_date")


def _current_week(start_date: str | None, sessions: list[dict]) -> int:
    start = _as_date(start_date)
    if start is None:
        dates = _session_dates(sessions)
        start = _as_date(min(dates)) if dates else None
    max_week = max((s["week_index"] for s in sessions), default=1)
    if start is None:
        return 1
    delta = (date.today() - start).days
    return min(max_week, max(1, delta // 7 + 1))


def _draft_current_week(draft: dict) -> int | None:
    if not isinstance(draft, dict):
        return None
    value = draft.get("current_week")
    if value is None:
        return None
    return _bounded_int(value, "current_week", 1, 30)


def _start_for_week(current_week: int) -> str:
    today = date.today()
    monday = today - timedelta(days=today.isoweekday() - 1)
    return (monday - timedelta(days=(current_week - 1) * 7)).isoformat()


def _parsed_draft(value: Any) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def _resolve_upload(
    conn: sqlite3.Connection,
    user_id: str,
    upload_id: str | None,
    draft: dict,
    normalized: dict,
    source: str,
) -> str | None:
    if source != "upload":
        return None
    explicit = upload_id
    if explicit is None and isinstance(draft, dict):
        candidate = draft.get("upload_id")
        if isinstance(candidate, str) and candidate:
            explicit = candidate
    if explicit:
        row = conn.execute(
            "SELECT id, status FROM plan_uploads WHERE id = ? AND user_id = ?",
            (explicit, user_id),
        ).fetchone()
        if row is None:
            raise KeyError(explicit)
        if row["status"] != "parsed":
            raise ValueError("上传记录状态不可确认")
        return row["id"]

    rows = conn.execute(
        "SELECT id, parsed_json FROM plan_uploads "
        "WHERE user_id = ? AND status = 'parsed'",
        (user_id,),
    ).fetchall()
    if len(rows) != 1:
        return None
    if _parsed_draft(rows[0]["parsed_json"]) != normalized:
        return None
    return rows[0]["id"]


def create_plan(
    conn: sqlite3.Connection,
    user_id: str,
    draft: dict,
    source: str = "upload",
    read_only: bool = False,
    upload_id: str | None = None,
) -> dict:
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source 无效")
    explicit_week = _draft_current_week(draft)
    normalized = validate_plan_draft(draft)
    sessions = _draft_sessions(normalized)
    has_undated = any(session["date"] is None for session in sessions)
    if has_undated and not normalized["start_date"]:
        if explicit_week is None:
            raise ValueError(
                "计划有未指定日期的课程，请提供开始日期或当前周次"
            )
        normalized["start_date"] = _start_for_week(explicit_week)
        sessions = _draft_sessions(normalized)
    if not any(session["date"] for session in sessions):
        raise ValueError(
            "计划没有可用的日期，请补充开始日期或课程日期"
        )
    start_date = _start_date(normalized, sessions)
    end_date = _end_date(normalized, sessions)
    current_week = (
        explicit_week
        if explicit_week is not None
        else _current_week(start_date, sessions)
    )
    plan_id = f"{source}:{user_id}:{uuid4().hex}"
    resolved_upload = _resolve_upload(
        conn, user_id, upload_id, draft, normalized, source
    )
    now = _now()

    with conn:
        conn.execute(
            """
            INSERT INTO training_plans (
              id, user_id, source, name, goal_type, race_date, target_time,
              start_date, end_date, current_week, status, external_id,
              read_only, raw_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, NULL, ?, NULL, ?, ?, ?, 'active', ?, ?, NULL, ?, ?)
            """,
            (
                plan_id,
                user_id,
                source,
                normalized["plan_name"] or DEFAULT_PLAN_NAME,
                normalized["race_date"],
                start_date,
                end_date,
                current_week,
                resolved_upload,
                1 if read_only else 0,
                now,
                now,
            ),
        )
        for session in sessions:
            conn.execute(
                """
                INSERT INTO plan_sessions (
                  id, plan_id, user_id, week_index, day_of_week, date,
                  session_type, distance_km, duration_min, target_pace,
                  intensity, notes, source, external_id, confirmed,
                  completed_activity_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1, NULL, ?, ?)
                """,
                (
                    f"{plan_id}:s{session['position']:03d}",
                    plan_id,
                    user_id,
                    session["week_index"],
                    session["day_of_week"],
                    session["date"],
                    session["session_type"],
                    session["distance_km"],
                    session["duration_min"],
                    session["target_pace"],
                    session["intensity"],
                    session["notes"],
                    source,
                    now,
                    now,
                ),
            )
        if resolved_upload:
            conn.execute(
                "UPDATE plan_uploads SET status = 'confirmed', updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (now, resolved_upload, user_id),
            )

    save_profile(conn, user_id, {"current_plan_id": plan_id})
    match_plan_activities(conn, user_id, plan_id)
    row = _plan_row(conn, user_id, plan_id)
    return _plan_payload(conn, user_id, row)


def get_active_plan(
    conn: sqlite3.Connection, user_id: str
) -> dict | None:
    profile = load_profile(conn, user_id)
    current_id = profile.get("current_plan_id")
    if isinstance(current_id, str) and current_id:
        row = conn.execute(
            "SELECT * FROM training_plans "
            "WHERE id = ? AND user_id = ? AND status = 'active'",
            (current_id, user_id),
        ).fetchone()
        if row is not None:
            return _plan_payload(conn, user_id, row)

    rows = conn.execute(
        "SELECT * FROM training_plans WHERE user_id = ? AND status = 'active'",
        (user_id,),
    ).fetchall()
    if not rows:
        return None
    row = min(
        rows,
        key=lambda item: (
            SOURCE_PRIORITY.get(item["source"], 99),
            item["created_at"] or "",
            item["id"],
        ),
    )
    return _plan_payload(conn, user_id, row)


def activate_plan(
    conn: sqlite3.Connection, user_id: str, plan_id: str
) -> dict:
    row = _plan_row(conn, user_id, plan_id)
    save_profile(conn, user_id, {"current_plan_id": plan_id})
    return _plan_payload(conn, user_id, row)


def get_plan(conn: sqlite3.Connection, user_id: str, plan_id: str) -> dict:
    row = _plan_row(conn, user_id, plan_id)
    return _plan_payload(conn, user_id, row)


def _copy_plan_rows(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id: str,
    *,
    preserve_completed: bool = False,
) -> str:
    original = _plan_row(conn, user_id, plan_id)
    copy_id = f"manual:{user_id}:{uuid4().hex}"
    now = _now()
    conn.execute(
        """
        INSERT INTO training_plans (
          id, user_id, source, name, goal_type, race_date, target_time,
          start_date, end_date, current_week, status, external_id,
          read_only, raw_json, created_at, updated_at
        ) VALUES (?, ?, 'manual', ?, ?, ?, ?, ?, ?, ?, 'active', NULL, 0, NULL, ?, ?)
        """,
        (
            copy_id,
            user_id,
            f"{original['name']}{COPY_SUFFIX}",
            original["goal_type"],
            original["race_date"],
            original["target_time"],
            original["start_date"],
            original["end_date"],
            original["current_week"],
            now,
            now,
        ),
    )
    rows = conn.execute(
        """
        SELECT * FROM plan_sessions
        WHERE plan_id = ? AND user_id = ?
        ORDER BY date IS NULL, date, week_index, day_of_week, external_id
        """,
        (plan_id, user_id),
    ).fetchall()
    for position, row in enumerate(rows, start=1):
        conn.execute(
            """
            INSERT INTO plan_sessions (
              id, plan_id, user_id, week_index, day_of_week, date,
              session_type, distance_km, duration_min, target_pace,
              intensity, notes, source, external_id, confirmed,
              completed_activity_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?, ?, ?, ?, ?)
            """,
            (
                f"{copy_id}:s{position:03d}",
                copy_id,
                user_id,
                row["week_index"],
                row["day_of_week"],
                row["date"],
                row["session_type"],
                row["distance_km"],
                row["duration_min"],
                row["target_pace"],
                row["intensity"],
                row["notes"],
                row["external_id"],
                row["confirmed"],
                row["completed_activity_id"] if preserve_completed else None,
                now,
                now,
            ),
        )
    return copy_id


def copy_plan(conn: sqlite3.Connection, user_id: str, plan_id: str) -> dict:
    with conn:
        copy_id = _copy_plan_rows(conn, user_id, plan_id)
    copied = _plan_row(conn, user_id, copy_id)
    return _plan_payload(conn, user_id, copied)


def _bounded_int(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} 必须是 {minimum}-{maximum} 的整数")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{field} 必须是 {minimum}-{maximum} 的整数")
        value = int(value)
    if not minimum <= value <= maximum:
        raise ValueError(f"{field} 必须是 {minimum}-{maximum} 的整数")
    return value


def _optional_number(value: Any, field: str) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} 必须是数字或 null")
    if not math.isfinite(value):
        raise ValueError(f"{field} 必须是有限数字")
    if value < 0:
        raise ValueError(f"{field} 不能为负数")
    return value


def _optional_str(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} 必须是字符串或 null")
    value = value.strip()
    return value or None


def _optional_date(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} 必须是 YYYY-MM-DD 或 null")
    value = value.strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field} 必须是 YYYY-MM-DD 或 null") from exc


def _validate_session_fields(fields: dict) -> dict:
    if not isinstance(fields, dict):
        raise ValueError("fields 必须是对象")
    unknown = set(fields) - EDITABLE_SESSION_FIELDS
    if unknown:
        raise ValueError(f"不支持编辑字段: {', '.join(sorted(unknown))}")

    clean: dict[str, Any] = {}
    for key, value in fields.items():
        if key == "week_index":
            clean[key] = _bounded_int(value, "week_index", 1, 30)
        elif key == "day_of_week":
            clean[key] = (
                None
                if value is None
                else _bounded_int(value, "day_of_week", 1, 7)
            )
        elif key == "date":
            clean[key] = _optional_date(value, "date")
        elif key == "session_type":
            if not isinstance(value, str):
                raise ValueError("session_type 无效")
            session_type = value.strip().lower()
            if session_type not in SESSION_TYPES:
                raise ValueError(f"session_type 不支持: {value}")
            clean[key] = session_type
        elif key in ("distance_km", "duration_min"):
            clean[key] = _optional_number(value, key)
        elif key == "target_pace":
            clean[key] = _optional_str(value, "target_pace")
        elif key == "intensity":
            if value is None:
                clean[key] = None
                continue
            if not isinstance(value, str):
                raise ValueError("intensity 无效")
            intensity = value.strip().lower()
            if intensity not in INTENSITIES:
                raise ValueError(f"intensity 不支持: {value}")
            clean[key] = intensity
        elif key == "notes":
            clean[key] = _optional_str(value, "notes")
        elif key == "confirmed":
            if not isinstance(value, bool):
                raise ValueError("confirmed 必须是布尔值")
            clean[key] = 1 if value else 0
    return clean


def update_session(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id: str,
    session_id: str,
    fields: dict,
) -> dict:
    row = conn.execute(
        "SELECT * FROM plan_sessions "
        "WHERE id = ? AND plan_id = ? AND user_id = ?",
        (session_id, plan_id, user_id),
    ).fetchone()
    if row is None:
        raise KeyError(session_id)
    plan = _plan_row(conn, user_id, plan_id)
    if plan["read_only"]:
        raise PermissionError("read-only plan")

    clean = _validate_session_fields(fields)
    if not clean:
        return _session_payload(row)

    clean["updated_at"] = _now()
    assignments = ", ".join(f"{key} = ?" for key in clean)
    params = list(clean.values()) + [session_id, plan_id, user_id]
    conn.execute(
        f"UPDATE plan_sessions SET {assignments} "
        "WHERE id = ? AND plan_id = ? AND user_id = ?",
        params,
    )
    conn.commit()
    updated = conn.execute(
        "SELECT * FROM plan_sessions WHERE id = ? AND user_id = ?",
        (session_id, user_id),
    ).fetchone()
    return _session_payload(updated)
