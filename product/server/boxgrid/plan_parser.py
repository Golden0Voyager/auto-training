from __future__ import annotations

import math
from datetime import date
from typing import Any

from .documents import extract_document
from .vision import VisionClient


MAX_WEEKS = 30
MAX_SESSIONS_PER_WEEK = 14
SESSION_TYPES = {
    "easy",
    "long",
    "tempo",
    "interval",
    "race",
    "strength",
    "rest",
    "cross",
}
INTENSITIES = {"easy", "moderate", "hard"}


def parse_plan_document(
    client: VisionClient,
    filename: str,
    mime: str,
    data: bytes,
) -> dict:
    if not data:
        raise ValueError("文件为空")
    images, text = extract_document(data, mime)
    if not images and not text:
        raise ValueError("未从文件中提取到计划内容")
    try:
        raw = client.parse(images, text)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("计划解析失败，请手动录入") from exc
    return validate_plan_draft(raw)


def validate_plan_draft(draft: dict) -> dict:
    if not isinstance(draft, dict):
        raise ValueError("计划草稿必须是 JSON 对象")
    weeks = draft.get("weeks")
    if not isinstance(weeks, list) or not weeks:
        raise ValueError("计划至少需要一周")
    if len(weeks) > MAX_WEEKS:
        raise ValueError("计划最多 30 周")

    normalized_weeks = []
    seen_indexes = set()
    for week in weeks:
        if not isinstance(week, dict):
            raise ValueError("week 必须是 JSON 对象")
        week_index = _bounded_int(
            week.get("week_index"), "week_index", 1, MAX_WEEKS
        )
        if week_index in seen_indexes:
            raise ValueError("week_index 不能重复")
        seen_indexes.add(week_index)
        sessions = week.get("sessions")
        if sessions is None:
            sessions = []
        if not isinstance(sessions, list):
            raise ValueError("week.sessions 必须是数组")
        if len(sessions) > MAX_SESSIONS_PER_WEEK:
            raise ValueError("每周最多 14 节课")
        normalized_weeks.append(
            {
                "week_index": week_index,
                "focus": _optional_str(week.get("focus"), "week.focus"),
                "sessions": [_normalize_session(item) for item in sessions],
            }
        )

    return {
        "plan_name": _optional_str(draft.get("plan_name"), "plan_name"),
        "start_date": _optional_date(draft.get("start_date"), "start_date"),
        "race_date": _optional_date(draft.get("race_date"), "race_date"),
        "weeks": normalized_weeks,
    }


def _normalize_session(session: Any) -> dict:
    if not isinstance(session, dict):
        raise ValueError("session 必须是 JSON 对象")
    session_type = session.get("type")
    if not isinstance(session_type, str):
        raise ValueError("session.type 无效")
    session_type = session_type.strip().lower()
    if session_type not in SESSION_TYPES:
        raise ValueError(f"session.type 不支持: {session_type}")
    return {
        "day_of_week": _optional_bounded_int(
            session.get("day_of_week"), "session.day_of_week", 1, 7
        ),
        "date": _optional_date(session.get("date"), "session.date"),
        "type": session_type,
        "distance_km": _optional_number(
            session.get("distance_km"), "session.distance_km"
        ),
        "duration_min": _optional_number(
            session.get("duration_min"), "session.duration_min"
        ),
        "target_pace": _optional_str(
            session.get("target_pace"), "session.target_pace"
        ),
        "intensity": _optional_enum(
            session.get("intensity"), INTENSITIES, "session.intensity"
        ),
        "notes": _optional_str(session.get("notes"), "session.notes"),
    }


def _optional_str(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} 必须是字符串或 null")
    value = value.strip()
    return value or None


def _optional_enum(
    value: Any, allowed: set[str], field: str
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} 无效")
    value = value.strip().lower()
    if value not in allowed:
        raise ValueError(f"{field} 不支持: {value}")
    return value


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


def _bounded_int(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} 必须是 {minimum}-{maximum} 的整数")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{field} 必须是整数")
        value = int(value)
    if not minimum <= value <= maximum:
        raise ValueError(f"{field} 必须是 {minimum}-{maximum} 的整数")
    return value


def _optional_bounded_int(
    value: Any, field: str, minimum: int, maximum: int
) -> int | None:
    if value is None:
        return None
    return _bounded_int(value, field, minimum, maximum)
