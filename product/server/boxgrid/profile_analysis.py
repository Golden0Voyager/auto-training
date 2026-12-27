from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .activity_classifier import classify_user_activities
from .profile_service import load_profile, save_profile


ENDURANCE_WINDOW_DAYS = 28
CONSISTENCY_WINDOW_DAYS = 56
HARD_WINDOW_DAYS = 28
ENDURANCE_MIN_WEEKLY_KM = 40.0
ENDURANCE_MIN_LONG_KM = 18.0
HARD_RUNS_PER_WEEK = 1.0
HIGH_LOAD_RATIO = 1.3
LOW_LOAD_RATIO = 0.7
RACE_GAP_THRESHOLD = 0.30
ANALYSIS_KEYS = (
    "endurance",
    "speed",
    "consistency",
    "load",
    "race_readiness",
)

LABELS = {
    "endurance": "耐力底子",
    "speed": "速度",
    "consistency": "稳定性",
    "race_readiness": "比赛准备度",
}

RACE_DISTANCE_KM = {
    "5k": 5.0,
    "10k": 10.0,
    "half": 21.0975,
    "hm": 21.0975,
    "半马": 21.0975,
    "半程马拉松": 21.0975,
    "full": 42.195,
    "fm": 42.195,
    "全马": 42.195,
    "马拉松": 42.195,
    "marathon": 42.195,
}


def _profile_timezone(profile: dict) -> tzinfo:
    name = profile.get("timezone")
    fallback = "Asia/Shanghai"
    if not isinstance(name, str) or not name:
        name = fallback
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        pass
    try:
        return ZoneInfo(fallback)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone(timedelta(hours=8))


def _local_now(profile: dict) -> tuple[datetime, tzinfo]:
    tz = _profile_timezone(profile)
    return datetime.now(tz).replace(tzinfo=None), tz


def _parse_started_at(value: Any, tz: tzinfo) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(tz).replace(tzinfo=None)
    return parsed


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fetch_runs(
    conn, user_id: str, now: datetime, tz: tzinfo
) -> list[dict]:
    cutoff = (now - timedelta(days=CONSISTENCY_WINDOW_DAYS)).date().isoformat()
    rows = conn.execute(
        "SELECT id, started_at, distance_m FROM activities "
        "WHERE user_id = ? AND sport = 'run' AND started_at >= ?",
        (user_id, cutoff),
    ).fetchall()
    runs = []
    for row in rows:
        started = _parse_started_at(row["started_at"], tz)
        distance = _number(row["distance_m"])
        if started is None or distance is None or distance <= 0:
            continue
        days_ago = (now - started).total_seconds() / 86400
        if not 0 <= days_ago < CONSISTENCY_WINDOW_DAYS:
            continue
        runs.append(
            {
                "id": row["id"],
                "days_ago": days_ago,
                "distance_km": distance / 1000.0,
            }
        )
    return runs


def _hard_run_count(
    conn, user_id: str, now: datetime, tz: tzinfo
) -> int:
    cutoff = (now - timedelta(days=HARD_WINDOW_DAYS)).date().isoformat()
    rows = conn.execute(
        "SELECT a.started_at, c.run_type, c.intensity FROM activities a "
        "JOIN activity_classifications c ON c.activity_id = a.id "
        "WHERE a.user_id = ? AND a.sport = 'run' AND a.started_at >= ?",
        (user_id, cutoff),
    ).fetchall()
    count = 0
    for row in rows:
        started = _parse_started_at(row["started_at"], tz)
        if started is None:
            continue
        days_ago = (now - started).total_seconds() / 86400
        if not 0 <= days_ago < HARD_WINDOW_DAYS:
            continue
        if row["run_type"] == "unclassified":
            continue
        if row["intensity"] == "hard":
            count += 1
    return count


def _week_index(days_ago: float) -> int:
    return int(days_ago // 7)


def _weeks_with_runs(runs: list[dict], window_days: int) -> int:
    return len(
        {_week_index(run["days_ago"]) for run in runs if run["days_ago"] < window_days}
    )


def _available_weeks(runs: list[dict]) -> int:
    buckets = {_week_index(run["days_ago"]) for run in runs}
    return max(buckets) + 1 if buckets else 0


def _format_duration(seconds: float) -> str:
    total = int(round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _personal_best(profile: dict) -> tuple[float, float] | None:
    level = profile.get("level")
    if not isinstance(level, dict):
        return None
    distance = _number(level.get("pb_distance_km"))
    time_s = _number(level.get("pb_time_s"))
    if distance is None or time_s is None or distance <= 0 or time_s <= 0:
        return None
    return distance, time_s


def _self_reported_level(profile: dict) -> dict | None:
    level = profile.get("level")
    if not isinstance(level, dict):
        return None
    weekly = _number(level.get("weekly_km"))
    longest = _number(level.get("longest_km"))
    days = _number(level.get("days_per_week"))
    weekly = weekly if weekly is not None and weekly > 0 else None
    longest = longest if longest is not None and longest > 0 else None
    days = days if days is not None and days > 0 else None
    if weekly is None and longest is None:
        return None
    return {
        "weekly_km": weekly,
        "longest_km": longest,
        "days_per_week": days,
    }


def _race_target_km(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if not text:
        return None
    if text in RACE_DISTANCE_KM:
        return RACE_DISTANCE_KM[text]
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*k(?:m)?", text)
    if match:
        return float(match.group(1))
    match = re.fullmatch(r"(\d+(?:\.\d+)?)", text)
    if match:
        return float(match.group(1))
    return None


def _endurance_finding(
    runs: list[dict], metrics: dict, self_reported: dict | None = None
) -> tuple[str, dict]:
    recent = [run for run in runs if run["days_ago"] < ENDURANCE_WINDOW_DAYS]
    total_km = sum(run["distance_km"] for run in recent)
    longest_km = max((run["distance_km"] for run in recent), default=0.0)
    weeks = _weeks_with_runs(runs, ENDURANCE_WINDOW_DAYS)
    weekly_km = total_km / (ENDURANCE_WINDOW_DAYS / 7)

    metrics["endurance_weekly_km"] = round(weekly_km, 1)
    metrics["endurance_longest_km"] = round(longest_km, 1)
    metrics["endurance_weeks_with_runs"] = weeks

    if weeks >= 4:
        confidence = "high"
    elif weeks >= 2:
        confidence = "medium"
    else:
        confidence = "low"

    use_self_reported = self_reported is not None and weeks < 2
    reported_weekly = weekly_km
    reported_longest = longest_km
    if use_self_reported:
        confidence = "low"
        if self_reported["weekly_km"] is not None:
            reported_weekly = self_reported["weekly_km"]
        if self_reported["longest_km"] is not None:
            reported_longest = self_reported["longest_km"]
        metrics["self_reported_baseline"] = True
        metrics["self_reported_weekly_km"] = round(reported_weekly, 1)
        metrics["self_reported_longest_km"] = round(reported_longest, 1)
        evidence = []
        if self_reported["weekly_km"] is not None:
            evidence.append(
                f"自报最近 3 个月平均周跑量 {reported_weekly:.1f} km"
                "（手表数据不足）"
            )
        else:
            evidence.append(
                f"最近 4 周平均周跑量 {weekly_km:.1f} km"
                f"（4 周共 {total_km:.1f} km）"
            )
        if self_reported["longest_km"] is not None:
            evidence.append(
                f"自报最近 3 个月最长单次 {reported_longest:.1f} km"
            )
        elif longest_km > 0:
            evidence.append(f"4 周内最长单次 {longest_km:.1f} km")
        evidence.append(f"手表最近 4 周只有 {weeks} 周跑步记录")
    else:
        evidence = [
            f"最近 4 周平均周跑量 {weekly_km:.1f} km（4 周共 {total_km:.1f} km）"
        ]
        if longest_km > 0:
            evidence.append(f"4 周内最长单次 {longest_km:.1f} km")
        else:
            evidence.append("最近 4 周没有跑步记录")

    is_strength = (
        reported_weekly >= ENDURANCE_MIN_WEEKLY_KM
        and reported_longest >= ENDURANCE_MIN_LONG_KM
    )
    item = {
        "key": "endurance",
        "label": LABELS["endurance"],
        "evidence": evidence,
        "confidence": confidence,
    }
    return ("strength" if is_strength else "weakness"), item


def _speed_finding(
    profile: dict, hard_runs: int, active_weeks: int, metrics: dict
) -> tuple[str, dict]:
    pb = _personal_best(profile)
    hard_per_week = hard_runs / (HARD_WINDOW_DAYS / 7)

    metrics["hard_runs_28d"] = hard_runs
    metrics["hard_runs_per_week"] = round(hard_per_week, 2)

    evidence = []
    if pb is not None:
        distance, time_s = pb
        evidence.append(f"{distance:g} km PB {_format_duration(time_s)}")
    else:
        evidence.append("未设置 PB")
    evidence.append(
        f"最近 4 周 hard 跑 {hard_runs} 次"
        f"（{active_weeks} 个训练周，约每周 {hard_per_week:.1f} 次）"
    )

    is_strength = pb is not None or hard_per_week >= HARD_RUNS_PER_WEEK
    if pb is not None:
        confidence = "high"
    elif active_weeks < 2:
        confidence = "low"
    elif is_strength:
        confidence = "high" if hard_runs >= 8 else "medium"
    else:
        confidence = "medium"

    item = {
        "key": "speed",
        "label": LABELS["speed"],
        "evidence": evidence,
        "confidence": confidence,
    }
    return ("strength" if is_strength else "weakness"), item


def _consistency_finding(
    runs: list[dict], metrics: dict, self_reported: dict | None = None
) -> tuple[str, dict]:
    weeks = _weeks_with_runs(runs, CONSISTENCY_WINDOW_DAYS)
    available = _available_weeks(runs)
    run_count = sum(
        1 for run in runs if run["days_ago"] < CONSISTENCY_WINDOW_DAYS
    )

    metrics["consistency_weeks_with_runs"] = weeks
    metrics["consistency_available_weeks"] = available
    metrics["runs_8w"] = run_count

    evidence = [f"最近 8 周有 {weeks} 周跑步（共 {run_count} 次）"]
    if 0 < available < 8:
        evidence.append(f"目前只有 {available} 周跑步数据")
    use_self_reported = (
        self_reported is not None
        and self_reported["days_per_week"] is not None
        and available < 2
    )
    if use_self_reported:
        days = self_reported["days_per_week"]
        evidence.append(
            f"自报每周可训练 {days:g} 天（手表数据不足，仅供参考）"
        )
        metrics["self_reported_days_per_week"] = days

    if available >= 8:
        confidence = "high"
    elif available >= 4:
        confidence = "medium"
    else:
        confidence = "low"

    is_strength = weeks >= 6
    item = {
        "key": "consistency",
        "label": LABELS["consistency"],
        "evidence": evidence,
        "confidence": confidence,
    }
    return ("strength" if is_strength else "weakness"), item


def _load_finding(
    runs: list[dict], metrics: dict, self_reported: dict | None = None
) -> tuple[str, dict] | None:
    km_7d = sum(run["distance_km"] for run in runs if run["days_ago"] < 7)
    km_28d = sum(run["distance_km"] for run in runs if run["days_ago"] < 28)
    weekly_28d = km_28d / (ENDURANCE_WINDOW_DAYS / 7)
    ratio = km_7d / weekly_28d if weekly_28d > 0 else None
    active_weeks = _weeks_with_runs(runs, ENDURANCE_WINDOW_DAYS)

    metrics["load_7d_km"] = round(km_7d, 1)
    metrics["load_28d_weekly_km"] = round(weekly_28d, 1)

    if ratio is None:
        baseline = (
            self_reported["weekly_km"]
            if self_reported is not None
            else None
        )
        if baseline is None:
            metrics["load_ratio"] = None
            return None
        ratio = km_7d / baseline
        metrics["load_ratio"] = round(ratio, 2)
        metrics["load_baseline_weekly_km"] = round(baseline, 1)
        label = "负荷偏高" if ratio > HIGH_LOAD_RATIO else "负荷偏低"
        if LOW_LOAD_RATIO <= ratio <= HIGH_LOAD_RATIO:
            return None
        evidence = [
            f"自报平均周跑量 {baseline:.1f} km（手表数据不足，仅供参考）",
            f"最近 7 天记录 {km_7d:.1f} km，负荷比 {ratio:.2f}",
        ]
        item = {
            "key": "load",
            "label": label,
            "evidence": evidence,
            "confidence": "low",
        }
        return "weakness", item

    metrics["load_ratio"] = round(ratio, 2)
    if ratio > HIGH_LOAD_RATIO:
        label = "负荷偏高"
    elif ratio < LOW_LOAD_RATIO:
        label = "负荷偏低"
    else:
        return None

    if active_weeks >= 4:
        confidence = "high"
    elif active_weeks >= 2:
        confidence = "medium"
    else:
        confidence = "low"

    evidence = [
        f"最近 7 天 {km_7d:.1f} km，28 天周均 {weekly_28d:.1f} km，"
        f"负荷比 {ratio:.2f}"
    ]
    item = {
        "key": "load",
        "label": label,
        "evidence": evidence,
        "confidence": confidence,
    }
    return "weakness", item


def _race_readiness_finding(
    profile: dict,
    runs: list[dict],
    metrics: dict,
    self_reported: dict | None = None,
) -> tuple[str, dict] | None:
    goal = profile.get("goal")
    if not isinstance(goal, dict) or goal.get("type") != "race":
        return None
    target_km = _race_target_km(goal.get("race_distance"))
    if target_km is None:
        return None

    recent = [run for run in runs if run["days_ago"] < CONSISTENCY_WINDOW_DAYS]
    longest_km = max((run["distance_km"] for run in recent), default=0.0)
    available = _available_weeks(runs)
    use_self_reported = (
        self_reported is not None
        and self_reported["longest_km"] is not None
        and available < 2
    )
    if use_self_reported:
        longest_km = self_reported["longest_km"]
    gap_ratio = max(0.0, (target_km - longest_km) / target_km)

    metrics["race_target_km"] = round(target_km, 3)
    metrics["race_longest_km"] = round(longest_km, 1)
    metrics["race_gap_ratio"] = round(gap_ratio, 2)

    if gap_ratio <= RACE_GAP_THRESHOLD:
        return None

    if available >= 4:
        confidence = "high"
    elif available >= 2:
        confidence = "medium"
    else:
        confidence = "low"

    longest_label = "自报最近 3 个月最长" if use_self_reported else "最近 8 周最长"
    evidence = [
        f"目标 {target_km:g} km，{longest_label} {longest_km:.1f} km，"
        f"差距 {gap_ratio * 100:.0f}%"
    ]
    if use_self_reported:
        evidence.append("手表数据不足，按自报水平估算")
    item = {
        "key": "race_readiness",
        "label": LABELS["race_readiness"],
        "evidence": evidence,
        "confidence": confidence,
    }
    return "weakness", item


def _analysis_overrides(profile: dict) -> dict:
    raw = profile.get("analysis_overrides")
    return dict(raw) if isinstance(raw, dict) else {}


def _is_overridden(overrides: dict, key: str) -> bool:
    value = overrides.get(key)
    if value is False:
        return True
    if isinstance(value, dict) and value.get("accepted") is False:
        return True
    return False


def analyze_profile(conn, user_id: str) -> dict:
    classify_user_activities(conn, user_id)
    profile = load_profile(conn, user_id)
    now, tz = _local_now(profile)
    runs = _fetch_runs(conn, user_id, now, tz)
    hard_runs = _hard_run_count(conn, user_id, now, tz)

    metrics: dict[str, Any] = {"window_days": CONSISTENCY_WINDOW_DAYS}
    active_weeks_28d = _weeks_with_runs(runs, ENDURANCE_WINDOW_DAYS)
    self_reported = _self_reported_level(profile)

    findings: list[tuple[str, dict]] = [
        _endurance_finding(runs, metrics, self_reported),
        _speed_finding(profile, hard_runs, active_weeks_28d, metrics),
        _consistency_finding(runs, metrics, self_reported),
    ]
    load = _load_finding(runs, metrics, self_reported)
    if load is not None:
        findings.append(load)
    race = _race_readiness_finding(profile, runs, metrics, self_reported)
    if race is not None:
        findings.append(race)

    overrides = _analysis_overrides(profile)
    strengths = [
        item
        for kind, item in findings
        if kind == "strength" and not _is_overridden(overrides, item["key"])
    ]
    weaknesses = [
        item
        for kind, item in findings
        if kind == "weakness" and not _is_overridden(overrides, item["key"])
    ]
    return {
        "strengths": strengths,
        "weaknesses": weaknesses,
        "metrics": metrics,
        "overrides": overrides,
    }


def set_analysis_override(
    conn, user_id: str, key: str, accepted: bool
) -> dict:
    if key not in ANALYSIS_KEYS:
        raise ValueError(f"unknown analysis key: {key}")
    profile = load_profile(conn, user_id)
    overrides = _analysis_overrides(profile)
    if accepted:
        overrides.pop(key, None)
    else:
        overrides[key] = {"accepted": False}
    save_profile(conn, user_id, {"analysis_overrides": overrides})
    return analyze_profile(conn, user_id)
