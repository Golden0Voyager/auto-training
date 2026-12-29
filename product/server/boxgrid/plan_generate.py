from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from .profile_service import load_profile

LOOKBACK_DAYS = 28
VOLUME_INCREASE = 0.10
LONG_SHARE = 0.35
LONG_MAX_SHARE = 0.45
TEMPO_SHARE = 0.15
INTERVAL_SHARE = 0.12
EASY_MAX_KM = 14.0
HARD_MIN_WEEKLY_KM = 20.0
DEFAULT_RUN_DAYS = 3

PATTERNS = {
    1: ["easy", "rest", "rest", "rest", "rest", "rest", "rest"],
    2: ["easy", "rest", "rest", "long", "rest", "rest", "rest"],
    3: ["tempo", "easy", "rest", "long", "rest", "rest", "rest"],
    4: ["tempo", "easy", "rest", "easy", "long", "rest", "rest"],
    5: ["tempo", "easy", "rest", "interval", "easy", "rest", "long"],
    6: ["tempo", "easy", "rest", "interval", "easy", "easy", "long"],
}

SESSION_NOTES = {
    "easy": "轻松跑",
    "long": "长距离",
    "tempo": "乳酸阈值",
    "interval": "间歇",
    "rest": "休息",
}
INTENSITY_BY_TYPE = {
    "easy": "easy",
    "long": "moderate",
    "tempo": "hard",
    "interval": "hard",
    "rest": "easy",
}
PACE_KEY_BY_TYPE = {"easy": "E", "long": "E", "tempo": "T", "interval": "I"}


def _baseline_weekly_km(
    conn: sqlite3.Connection, user_id: str, today: date, profile: dict
) -> tuple[float, str]:
    since = (today - timedelta(days=LOOKBACK_DAYS - 1)).isoformat()
    row = conn.execute(
        "SELECT SUM(distance_m) AS total_m FROM activities "
        "WHERE user_id = ? AND sport = 'run' AND started_at >= ?",
        (user_id, since),
    ).fetchone()
    total_m = row["total_m"] if row else None
    if total_m:
        return total_m / 1000.0 / (LOOKBACK_DAYS / 7), "recent_28d"

    level = profile.get("level") if isinstance(profile, dict) else None
    weekly = level.get("weekly_km") if isinstance(level, dict) else None
    if isinstance(weekly, (int, float)) and not isinstance(weekly, bool) and weekly > 0:
        return float(weekly), "self_reported"
    raise ValueError("数据不足：先同步最近跑步，或在档案里填写当前周跑量")


def _run_days(profile: dict) -> int:
    level = profile.get("level") if isinstance(profile, dict) else None
    days = level.get("days_per_week") if isinstance(level, dict) else None
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 7:
        return DEFAULT_RUN_DAYS
    return min(days, 6)


def _goal_type(profile: dict) -> str:
    goal = profile.get("goal") if isinstance(profile, dict) else None
    value = goal.get("type") if isinstance(goal, dict) else None
    return value if isinstance(value, str) else "general"


def _race_date(profile: dict) -> str | None:
    goal = profile.get("goal") if isinstance(profile, dict) else None
    if not isinstance(goal, dict) or goal.get("type") != "race":
        return None
    value = goal.get("race_date")
    return value if isinstance(value, str) and value else None


def _format_pace(seconds: Any) -> str | None:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    total = int(round(seconds))
    if total <= 0:
        return None
    return f"{total // 60}:{total % 60:02d}"


def _pace_band(paces: dict, key: str) -> str | None:
    band = paces.get(key) if isinstance(paces, dict) else None
    if not isinstance(band, dict):
        return None
    fast = _format_pace(band.get("fast"))
    slow = _format_pace(band.get("slow"))
    if fast is None or slow is None:
        return None
    return f"{fast}-{slow}"


def _distances(pattern: list[str], target_km: float) -> dict[str, float]:
    counts = {kind: pattern.count(kind) for kind in ("easy", "long", "tempo", "interval")}
    distances = {
        "long": target_km * LONG_SHARE if counts["long"] else 0.0,
        "tempo": target_km * TEMPO_SHARE if counts["tempo"] else 0.0,
        "interval": target_km * INTERVAL_SHARE if counts["interval"] else 0.0,
    }
    easy_total = target_km - sum(distances.values())
    each_easy = easy_total / counts["easy"] if counts["easy"] else 0.0
    if each_easy > EASY_MAX_KM and counts["long"]:
        distances["long"] = min(
            distances["long"] + (each_easy - EASY_MAX_KM) * counts["easy"],
            target_km * LONG_MAX_SHARE,
        )
        each_easy = EASY_MAX_KM
    distances["easy"] = each_easy
    return distances


def generate_week_draft(
    conn: sqlite3.Connection, user_id: str, today: date
) -> dict[str, Any]:
    profile = load_profile(conn, user_id)
    baseline, basis = _baseline_weekly_km(conn, user_id, today, profile)
    increase = VOLUME_INCREASE if basis == "recent_28d" else 0.0
    target = baseline * (1 + increase)

    pattern = list(PATTERNS[_run_days(profile)])
    if target < HARD_MIN_WEEKLY_KM or _goal_type(profile) == "recovery":
        pattern = [
            "easy" if kind in ("tempo", "interval") else kind for kind in pattern
        ]
    distances = _distances(pattern, target)
    paces = profile.get("paces") if isinstance(profile, dict) else {}

    sessions = []
    for offset, kind in enumerate(pattern):
        day = today + timedelta(days=offset)
        distance = round(distances[kind], 1) if kind != "rest" else None
        pace_key = PACE_KEY_BY_TYPE.get(kind)
        sessions.append(
            {
                "day_of_week": day.isoweekday(),
                "date": day.isoformat(),
                "type": kind,
                "distance_km": distance,
                "duration_min": None,
                "target_pace": _pace_band(paces, pace_key) if pace_key else None,
                "intensity": INTENSITY_BY_TYPE[kind],
                "notes": SESSION_NOTES[kind],
            }
        )

    draft = {
        "plan_name": "滚动 7 天计划",
        "start_date": today.isoformat(),
        "race_date": _race_date(profile),
        "weeks": [
            {
                "week_index": 1,
                "focus": f"周量约 {target:.1f} km",
                "sessions": sessions,
            }
        ],
    }
    meta = {
        "source": "generated_week",
        "basis": basis,
        "baseline_weekly_km": round(baseline, 1),
        "target_weekly_km": round(target, 1),
        "run_days": sum(1 for kind in pattern if kind != "rest"),
    }
    return {"draft": draft, "meta": meta}
