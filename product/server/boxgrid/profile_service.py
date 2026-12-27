from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from typing import Any


DEFAULT_PROFILE: dict[str, Any] = {
    "name": "跑者",
    "paces": {
        "E": {"fast": 300, "slow": 330},
        "M": {"fast": 260, "slow": 275},
        "T": {"fast": 250, "slow": 260},
        "I": {"fast": 225, "slow": 238},
    },
    "paces_calibrated": False,
    "cadence": 180,
    "overpronation": False,
    "timezone": "Asia/Shanghai",
}

GOAL_TYPES = {"race", "general", "recovery"}


def _with_defaults(profile: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(DEFAULT_PROFILE)
    merged.update(profile)
    return merged


def load_profile(conn, user_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT profile_json FROM user_profiles WHERE user_id = ?", (user_id,)
    ).fetchone()
    if not row:
        return copy.deepcopy(DEFAULT_PROFILE)
    return _with_defaults(json.loads(row["profile_json"]))


def save_profile(conn, user_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    existing = load_profile(conn, user_id)
    merged = {**existing, **patch}
    for key in ("onboarding_completed_at", "analysis_overrides"):
        if key in existing and key not in patch:
            merged[key] = existing[key]
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO user_profiles (user_id, profile_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET profile_json = excluded.profile_json, "
        "updated_at = excluded.updated_at",
        (user_id, json.dumps(merged, ensure_ascii=False), now),
    )
    conn.commit()
    return merged


def needs_onboarding(profile: dict[str, Any]) -> bool:
    return not profile.get("onboarding_completed_at")


def calibrate_paces(
    pb_distance_km: float | None, pb_time_s: float | None
) -> dict[str, Any]:
    try:
        distance = float(pb_distance_km)  # type: ignore[arg-type]
        time_s = float(pb_time_s)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return copy.deepcopy(DEFAULT_PROFILE["paces"])
    if distance <= 0 or time_s <= 0:
        return copy.deepcopy(DEFAULT_PROFILE["paces"])

    t10 = time_s * (10.0 / distance) ** 1.06
    t = t10 / 10
    return {
        "E": {"fast": round(t + 65), "slow": round(t + 80)},
        "M": {"fast": round(t + 25), "slow": round(t + 35)},
        "T": {"fast": round(t - 5), "slow": round(t + 5)},
        "I": {"fast": round(t - 25), "slow": round(t - 15)},
    }


def validate_onboarding(profile: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(profile, dict):
        raise ValueError("profile 必须是对象")

    goal = profile.get("goal")
    if not isinstance(goal, dict):
        raise ValueError("缺少 goal")
    goal_type = goal.get("type")
    if goal_type not in GOAL_TYPES:
        raise ValueError("goal.type 必须是 race、general 或 recovery")
    if goal_type == "race" and not goal.get("race_distance"):
        raise ValueError("race 目标需要 race_distance")

    if not isinstance(profile.get("improve"), list):
        raise ValueError("improve 必须是列表")

    level = profile.get("level")
    if not isinstance(level, dict):
        raise ValueError("缺少 level")
    weekly_km = level.get("weekly_km")
    if (
        isinstance(weekly_km, bool)
        or not isinstance(weekly_km, (int, float))
        or weekly_km < 0
    ):
        raise ValueError("level.weekly_km 必须 >= 0")
    days_per_week = level.get("days_per_week")
    if (
        isinstance(days_per_week, bool)
        or not isinstance(days_per_week, int)
        or not 1 <= days_per_week <= 7
    ):
        raise ValueError("level.days_per_week 必须为 1-7")

    return copy.deepcopy(profile)
