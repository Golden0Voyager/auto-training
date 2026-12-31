from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .plans import SESSION_FIELDS
from .profile_service import load_profile

STRATEGIES = ("conservative", "catch_up")
QUALITY_CATCH_UP_TYPES = {"tempo", "interval", "long"}
HARD_RUN_TYPES = {"tempo", "interval", "race"}
EDITABLE_KEYS = (
    "session_type", "distance_km", "duration_min", "target_pace", "intensity", "notes",
)
COMPLETION_LOW_RATIO = 0.70
VOLUME_SURGE_RATIO = 1.30
CONSERVATIVE_LOW_SCALE = 0.70
CONSERVATIVE_SURGE_SCALE = 0.90
MIN_RUN_DISTANCE_KM = 2.0
MAX_CATCH_UP = 1
CATCH_UP_VOLUME_CAP_RATIO = 1.05
DEFAULT_SESSION_NOTES = {
    "easy": "轻松跑", "long": "长距离", "tempo": "乳酸阈值",
    "interval": "间歇", "rest": "休息", "strength": "力量训练",
}
DEFAULT_NOTES_VALUES = frozenset(DEFAULT_SESSION_NOTES.values()) | {
    "节奏跑", "马拉松配速节奏", "比赛日",
}
PACE_KEY_BY_TYPE = {"easy": "E", "long": "E", "tempo": "T", "interval": "I"}
INTENSITY_BY_TYPE = {
    "easy": "easy", "long": "moderate", "tempo": "hard", "interval": "hard", "rest": "easy",
}


class FingerprintMismatchError(Exception):
    """Raised when plan or completion state changed since preview."""


def _as_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _zone(profile: dict) -> tzinfo:
    name = profile.get("timezone") if isinstance(profile, dict) else None
    if not isinstance(name, str) or not name:
        name = "Asia/Shanghai"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Shanghai")


def _local_date(value: Any, tz: tzinfo) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone(tz).date()
    return parsed.date()


def _fmt_pace(seconds: Any) -> str | None:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    total = int(round(seconds))
    if total <= 0:
        return None
    return f"{total // 60}:{total % 60:02d}"


def _pace_band(paces: Any, key: str) -> str | None:
    band = paces.get(key) if isinstance(paces, dict) else None
    if not isinstance(band, dict):
        return None
    fast = _fmt_pace(band.get("fast"))
    slow = _fmt_pace(band.get("slow"))
    if fast is None or slow is None:
        return None
    return f"{fast}-{slow}"


def load_snapshot(
    conn: sqlite3.Connection, user_id: str, plan_id: str, today: date
) -> dict[str, Any]:
    """Read snapshot via pure SELECT queries. Never writes or commits."""
    plan_row = conn.execute(
        "SELECT * FROM training_plans WHERE id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchone()
    if plan_row is None:
        raise KeyError(plan_id)

    profile = load_profile(conn, user_id)
    tz = _zone(profile)
    past_start = today - timedelta(days=7)
    past_end = today - timedelta(days=1)
    baseline_start = today - timedelta(days=27)

    session_rows = conn.execute(
        "SELECT * FROM plan_sessions WHERE plan_id = ? AND user_id = ? "
        "ORDER BY date IS NULL, date, week_index, day_of_week, external_id, id",
        (plan_id, user_id),
    ).fetchall()
    sessions: list[dict[str, Any]] = []
    for row in session_rows:
        item = {field: row[field] for field in SESSION_FIELDS}
        item["confirmed"] = bool(item["confirmed"])
        sessions.append(item)

    act_rows = conn.execute(
        "SELECT id, started_at, distance_m FROM activities "
        "WHERE user_id = ? AND sport = 'run' "
        "ORDER BY started_at DESC, id DESC LIMIT 2000",
        (user_id,),
    ).fetchall()
    past_activities: list[dict[str, Any]] = []
    baseline_m = 0.0
    for row in act_rows:
        local_day = _local_date(row["started_at"], tz)
        if local_day is None:
            continue
        raw_m = row["distance_m"]
        dist_m = (
            float(raw_m)
            if isinstance(raw_m, (int, float)) and not isinstance(raw_m, bool)
            else 0.0
        )
        if baseline_start <= local_day <= today:
            baseline_m += dist_m
        if past_start <= local_day <= past_end:
            past_activities.append(
                {
                    "id": row["id"],
                    "started_at": row["started_at"] or "",
                    "distance_m": row["distance_m"],
                    "local_date": local_day.isoformat(),
                }
            )
    past_activities.sort(key=lambda item: item["id"])

    baseline_weekly_km: float | None = None
    if baseline_m > 0:
        baseline_weekly_km = round(baseline_m / 1000.0 / 4.0, 1)
    else:
        level = profile.get("level") if isinstance(profile, dict) else None
        weekly = level.get("weekly_km") if isinstance(level, dict) else None
        if isinstance(weekly, (int, float)) and not isinstance(weekly, bool) and weekly > 0:
            baseline_weekly_km = round(float(weekly), 1)

    classifications: dict[str, dict[str, Any]] = {}
    act_ids = [a["id"] for a in past_activities]
    if act_ids:
        placeholders = ",".join("?" for _ in act_ids)
        cls_rows = conn.execute(
            f"SELECT activity_id, run_type, intensity, source "
            f"FROM activity_classifications WHERE activity_id IN ({placeholders})",
            act_ids,
        ).fetchall()
        for row in cls_rows:
            classifications[str(row["activity_id"])] = {
                "run_type": row["run_type"],
                "intensity": row["intensity"],
                "source": row["source"],
            }

    paces = profile.get("paces") if isinstance(profile, dict) else None
    return {
        "plan": {
            "id": plan_row["id"],
            "name": plan_row["name"],
            "source": plan_row["source"],
            "status": plan_row["status"],
            "read_only": bool(plan_row["read_only"]),
            "race_date": plan_row["race_date"],
            "updated_at": plan_row["updated_at"],
        },
        "sessions": sessions,
        "past_activities": past_activities,
        "classifications": classifications,
        "paces": dict(paces) if isinstance(paces, dict) else {},
        "baseline_weekly_km": baseline_weekly_km,
    }


def compute_fingerprint(snapshot: dict[str, Any]) -> str:
    canonical = {
        "plan": snapshot["plan"],
        "sessions": sorted(snapshot["sessions"], key=lambda s: str(s["id"])),
        "past_activities": sorted(
            snapshot["past_activities"], key=lambda a: int(a["id"])
        ),
        "classifications": snapshot["classifications"],
        "paces": snapshot["paces"],
        "baseline_weekly_km": snapshot["baseline_weekly_km"],
    }
    raw = json.dumps(
        canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
