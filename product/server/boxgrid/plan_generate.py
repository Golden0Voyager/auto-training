from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from .profile_service import (
    HANSONS_MIN_DAYS,
    HANSONS_MIN_WEEKLY_KM,
    TRAINING_METHOD_LABELS,
    TRAINING_METHODS,
    load_profile,
)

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

HANSONS_PATTERNS = {
    5: ["interval", "easy", "tempo", "easy", "rest", "long", "rest"],
    6: ["interval", "easy", "tempo", "easy", "easy", "long", "rest"],
}
HANSONS_LONG_SHARE = 0.30
HANSONS_TEMPO_SHARE = 0.15
HANSONS_INTERVAL_SHARE = 0.10
HANSONS_LONG_CAP_KM = {"full": 26.0, "half": 16.0, "other": 14.0}
EASY_MIN_SESSION_KM = 2.0

SESSION_NOTES = {
    "easy": "轻松跑",
    "long": "长距离",
    "tempo": "乳酸阈值",
    "interval": "间歇",
    "rest": "休息",
    "strength": "力量训练",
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


def _training_method(profile: dict) -> str:
    method = profile.get("training_method") if isinstance(profile, dict) else None
    return method if method in TRAINING_METHODS else "balanced"


def _method_meta(method: str) -> dict[str, str]:
    return {
        "training_method": method,
        "training_method_label": TRAINING_METHOD_LABELS[method],
    }


def _hansons_pattern(run_days: int) -> list[str]:
    bounded = min(max(run_days, HANSONS_MIN_DAYS), 6)
    return list(HANSONS_PATTERNS[bounded])


def _hansons_week_long_cap(profile: dict) -> float:
    if _goal_type(profile) == "race":
        _, race_kind = _race_distance_km(profile)
        return HANSONS_LONG_CAP_KM[race_kind]
    return HANSONS_LONG_CAP_KM["other"]


def _ensure_hansons_eligible(
    profile: dict, baseline_weekly_km: float, basis: str
) -> None:
    if _goal_type(profile) == "recovery":
        raise ValueError("减量/恢复目标请使用通用均衡方法，汉森训练法需要正常训练周期")
    if _run_days(profile) < HANSONS_MIN_DAYS:
        raise ValueError(
            "汉森训练法需要每周至少 5 天训练；请调整档案，或改用通用均衡方法"
        )
    if baseline_weekly_km < HANSONS_MIN_WEEKLY_KM:
        if basis == "recent_28d":
            raise ValueError(
                f"最近 28 天实测周跑量 {baseline_weekly_km:.1f} km，"
                "低于汉森训练法要求的 30 km；请先改用通用均衡方法，或增加跑量后再切换"
            )
        raise ValueError(
            "汉森训练法需要当前周跑量至少 30 km；请调整档案，或改用通用均衡方法"
        )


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


def _distances(
    pattern: list[str],
    target_km: float,
    long_km: float | None = None,
    *,
    long_share: float = LONG_SHARE,
    tempo_share: float = TEMPO_SHARE,
    interval_share: float = INTERVAL_SHARE,
    long_cap: float | None = None,
) -> dict[str, float]:
    counts = {kind: pattern.count(kind) for kind in ("easy", "long", "tempo", "interval")}
    if counts["long"]:
        long_value = long_km if long_km is not None else target_km * long_share
        if long_cap is not None:
            long_value = min(long_value, long_cap)
        long_value = max(0.0, long_value)
    else:
        long_value = 0.0
    tempo_value = max(0.0, target_km * tempo_share) if counts["tempo"] else 0.0
    interval_value = max(0.0, target_km * interval_share) if counts["interval"] else 0.0

    easy_count = counts["easy"]
    min_each_easy = 0.0
    if easy_count and target_km > 0:
        slots = (
            easy_count
            + int(counts["long"] > 0)
            + int(counts["tempo"] > 0)
            + int(counts["interval"] > 0)
        )
        min_each_easy = min(EASY_MIN_SESSION_KM, target_km / slots)
    min_easy_total = min_each_easy * easy_count

    reserved_sum = long_value + tempo_value + interval_value
    max_reserved = max(0.0, target_km - min_easy_total)
    if reserved_sum > max_reserved and reserved_sum > 0:
        scale = max_reserved / reserved_sum
        long_value *= scale
        tempo_value *= scale
        interval_value *= scale

    easy_total = target_km - (long_value + tempo_value + interval_value)
    each_easy = easy_total / easy_count if easy_count else 0.0
    if each_easy > EASY_MAX_KM and easy_count:
        overflow = (each_easy - EASY_MAX_KM) * easy_count
        if counts["long"]:
            extra_cap = target_km * LONG_MAX_SHARE
            if long_cap is not None:
                extra_cap = min(extra_cap, long_cap)
            extra_cap = max(long_value, extra_cap)
            long_value = min(long_value + overflow, extra_cap)
        remaining_easy = max(0.0, target_km - (long_value + tempo_value + interval_value))
        each_easy = min(EASY_MAX_KM, remaining_easy / easy_count)

    return {
        "long": max(0.0, long_value),
        "tempo": max(0.0, tempo_value),
        "interval": max(0.0, interval_value),
        "easy": max(0.0, each_easy),
    }


def _distances_for_method(
    pattern: list[str],
    target_km: float,
    long_km: float | None,
    method: str,
    long_cap: float | None = None,
) -> dict[str, float]:
    if method == "hansons":
        return _distances(
            pattern,
            target_km,
            long_km,
            long_share=HANSONS_LONG_SHARE,
            tempo_share=HANSONS_TEMPO_SHARE,
            interval_share=HANSONS_INTERVAL_SHARE,
            long_cap=long_cap,
        )
    return _distances(pattern, target_km, long_km)


def generate_week_draft(
    conn: sqlite3.Connection, user_id: str, today: date
) -> dict[str, Any]:
    profile = load_profile(conn, user_id)
    method = _training_method(profile)
    baseline, basis = _baseline_weekly_km(conn, user_id, today, profile)
    if method == "hansons":
        _ensure_hansons_eligible(profile, baseline, basis)
    increase = VOLUME_INCREASE if basis == "recent_28d" else 0.0
    target = baseline * (1 + increase)

    pattern = (
        _hansons_pattern(_run_days(profile))
        if method == "hansons"
        else list(PATTERNS[_run_days(profile)])
    )
    if target < HARD_MIN_WEEKLY_KM or (
        method == "balanced" and _goal_type(profile) == "recovery"
    ):
        pattern = [
            "easy" if kind in ("tempo", "interval") else kind for kind in pattern
        ]
    distances = _distances_for_method(
        pattern,
        target,
        None,
        method,
        long_cap=_hansons_week_long_cap(profile) if method == "hansons" else None,
    )
    paces = profile.get("paces") if isinstance(profile, dict) else {}

    sessions = []
    for offset, kind in enumerate(pattern):
        day = today + timedelta(days=offset)
        distance = round(distances[kind], 1) if kind != "rest" else None
        pace_key = PACE_KEY_BY_TYPE.get(kind)
        if method == "hansons" and kind == "tempo":
            pace_key = "M"
        sessions.append(
            {
                "day_of_week": day.isoweekday(),
                "date": day.isoformat(),
                "type": kind,
                "distance_km": distance,
                "duration_min": None,
                "target_pace": _pace_band(paces, pace_key) if pace_key else None,
                "intensity": INTENSITY_BY_TYPE[kind],
                "notes": (
                    "马拉松配速节奏"
                    if kind == "tempo" and pace_key == "M"
                    else SESSION_NOTES[kind]
                ),
            }
        )

    sessions_km = round(sum(s["distance_km"] or 0 for s in sessions), 1)
    target_planned = round(target, 1)
    warnings: list[str] = []
    if sessions_km < target_planned - 0.5:
        target_display = sessions_km
        warnings.append(
            f"受长距离/单课距离上限限制，本周量按约 {sessions_km:.1f} km 安排"
            f"（原目标 {target_planned:.1f} km）"
        )
    else:
        target_display = target_planned

    plan_name = "滚动 7 天计划"
    focus = f"周量约 {target_display:.1f} km"
    if method == "hansons":
        plan_name = "滚动 7 天计划 · 汉森"
        focus = f"汉森训练法 · 周量约 {target_display:.1f} km"
    draft = {
        "plan_name": plan_name,
        "start_date": today.isoformat(),
        "race_date": _race_date(profile),
        "weeks": [
            {
                "week_index": 1,
                "focus": focus,
                "sessions": sessions,
            }
        ],
    }
    meta = {
        "source": "generated_week",
        "basis": basis,
        "baseline_weekly_km": round(baseline, 1),
        "target_weekly_km": target_display,
        "run_days": sum(1 for kind in pattern if kind != "rest"),
        "warnings": warnings,
        **_method_meta(method),
    }
    return {"draft": draft, "meta": meta}


RACE_DISTANCES_KM = {
    "5k": 5.0, "10k": 10.0, "15k": 15.0, "20k": 20.0,
    "half": 21.0975, "hm": 21.0975,
    "full": 42.195, "marathon": 42.195, "42k": 42.195,
}
LONG_CAP_KM = {"full": 32.0, "half": 18.0, "other": 14.0}
RACE_LABELS = {"full": "全马", "half": "半马", "other": "比赛"}
PHASE_LABELS = {"base": "基础期", "build": "强化期", "peak": "峰值期", "taper": "减量期"}
WEEKLY_INCREASE = 0.08
DOWN_WEEK_RATIO = 0.8
MAX_VOLUME_RATIO = 1.5
TAPER_RATIOS = (0.75, 0.45)
MIN_RACE_WEEKS = 4
MAX_RACE_WEEKS = 16


def _monday(day: date) -> date:
    return day - timedelta(days=day.isoweekday() - 1)


def _race_distance_km(profile: dict) -> tuple[float, str]:
    goal = profile.get("goal") if isinstance(profile, dict) else {}
    raw = str((goal or {}).get("race_distance") or "").strip().lower()
    if raw in RACE_DISTANCES_KM:
        distance = RACE_DISTANCES_KM[raw]
    else:
        try:
            distance = float(raw)
        except ValueError:
            distance = 0.0
    if distance >= 30:
        return distance, "full"
    if 15 <= distance < 30:
        return distance, "half"
    return distance, "other"


def _parse_target_time(value: Any) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    parts = value.strip().split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        return None
    if any(number < 0 for number in numbers) or any(
        number >= 60 for number in numbers[1:]
    ):
        return None
    total = (
        numbers[0] * 60 + numbers[1]
        if len(numbers) == 2
        else numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
    )
    return total if total > 0 else None


def _race_pace_seconds(profile: dict) -> float | None:
    goal = profile.get("goal") if isinstance(profile, dict) else {}
    total = _parse_target_time((goal or {}).get("target_time"))
    distance, _ = _race_distance_km(profile)
    if total is None or distance <= 0:
        return None
    return total / distance


def _phases(weeks: int) -> list[str]:
    training = weeks - 2
    base = max(1, round(training * 0.4))
    peak = max(0, round(training * 0.25))
    build = training - base - peak
    if build < 0:
        base = training - peak
        build = 0
    return (
        ["base"] * base + ["build"] * build + ["peak"] * peak + ["taper"] * 2
    )


def _volume_curve(phases: list[str], baseline: float) -> list[float]:
    volumes: list[float] = []
    current = baseline
    for index, phase in enumerate(phases):
        week = index + 1
        if index > 0:
            if phase == "taper":
                taper_week = index - (len(phases) - 2)
                current = volumes[-1] * TAPER_RATIOS[taper_week]
            elif week % 4 == 0 and phase in ("base", "build"):
                current = volumes[-1] * DOWN_WEEK_RATIO
            else:
                current = min(
                    volumes[-1] * (1 + WEEKLY_INCREASE),
                    baseline * MAX_VOLUME_RATIO,
                )
        volumes.append(current)
    return volumes


def _long_curve(
    phases: list[str], start_km: float, cap_km: float, include_race_week: bool = True
) -> list[float | None]:
    longs: list[float | None] = []
    current = min(start_km, cap_km)
    for index, phase in enumerate(phases):
        week = index + 1
        if index == len(phases) - 1 and include_race_week:
            longs.append(None)
            continue
        if index > 0:
            if phase == "taper":
                current = current * 0.6
            elif week % 4 == 0 and phase in ("base", "build"):
                current = current * 0.7
            else:
                current = min(current + 1.0, cap_km)
        longs.append(current)
    return longs


def generate_race_draft(
    conn: sqlite3.Connection, user_id: str, today: date
) -> dict[str, Any]:
    profile = load_profile(conn, user_id)
    method = _training_method(profile)
    goal = profile.get("goal") if isinstance(profile, dict) else {}
    if not isinstance(goal, dict) or goal.get("type") != "race":
        raise ValueError("先在档案里设置比赛目标（距离与日期）")
    race_date_raw = goal.get("race_date")
    try:
        race_day = date.fromisoformat(str(race_date_raw)[:10])
    except ValueError:
        raise ValueError("比赛目标缺少有效的比赛日期") from None
    if race_day < today:
        raise ValueError("比赛日期已过，请更新比赛目标")

    weeks = (_monday(race_day) - _monday(today)).days // 7 + 1
    warnings: list[str] = []
    if weeks < MIN_RACE_WEEKS:
        raise ValueError("距比赛不足 4 周，建议先用滚动 7 天计划")
    truncated = weeks > MAX_RACE_WEEKS
    if truncated:
        warnings.append("距离比赛超过 16 周，先生成前 16 周，之后重新生成")
        weeks = MAX_RACE_WEEKS

    baseline, basis = _baseline_weekly_km(conn, user_id, today, profile)
    if method == "hansons":
        _ensure_hansons_eligible(profile, baseline, basis)
    if basis == "self_reported":
        warnings.append("无近期实测跑量，按自报周量生成")

    distance_km, race_kind = _race_distance_km(profile)
    race_pace = _race_pace_seconds(profile)
    paces = profile.get("paces") if isinstance(profile, dict) else {}
    if race_pace is not None:
        m_band = paces.get("M") if isinstance(paces, dict) else None
        m_fast = m_band.get("fast") if isinstance(m_band, dict) else None
        if isinstance(m_fast, (int, float)) and race_pace < m_fast - 10:
            warnings.append("目标配速明显快于当前马拉松配速区间，目标激进")

    phases = _phases(weeks + 2)[:weeks] if truncated else _phases(weeks)
    volumes = _volume_curve(phases, baseline)
    level = profile.get("level") if isinstance(profile, dict) else {}
    longest = level.get("longest_km") if isinstance(level, dict) else None
    start_long = (
        float(longest)
        if isinstance(longest, (int, float)) and not isinstance(longest, bool) and longest > 0
        else baseline * LONG_SHARE
    )
    long_cap = (
        HANSONS_LONG_CAP_KM[race_kind]
        if method == "hansons"
        else LONG_CAP_KM[race_kind]
    )
    longs = _long_curve(
        phases, start_long, long_cap, include_race_week=not truncated
    )
    run_days = (
        min(max(_run_days(profile), HANSONS_MIN_DAYS), 6)
        if method == "hansons"
        else max(3, _run_days(profile))
    )
    strength_habit = bool(level.get("strength")) if isinstance(level, dict) else False

    draft_weeks = []
    week_volumes: list[float] = []
    volume_limited = False
    for index, phase in enumerate(phases):
        week_monday = _monday(today) + timedelta(weeks=index)
        is_race_week = not truncated and index == weeks - 1
        if method == "hansons":
            pattern = _hansons_pattern(run_days)
            if is_race_week:
                pattern = [
                    "easy" if k in ("tempo", "interval", "long") else k
                    for k in pattern
                ]
        else:
            pattern = list(PATTERNS[run_days])
            if phase == "base" or is_race_week:
                pattern = ["easy" if k == "interval" else k for k in pattern]
            if phase in ("peak", "taper") and not is_race_week:
                pattern = ["tempo" if k == "interval" else k for k in pattern]
            if is_race_week:
                pattern = [
                    "easy" if k in ("tempo", "interval", "long") else k
                    for k in pattern
                ]
        if strength_habit and pattern.count("rest") >= 2 and not is_race_week:
            pattern[pattern.index("rest")] = "strength"
        if is_race_week:
            race_index = race_day.isoweekday() - 1
            if pattern[race_index] == "rest":
                easy_indexes = [i for i, kind in enumerate(pattern) if kind == "easy"]
                if easy_indexes:
                    before_race = [i for i in easy_indexes if i < race_index]
                    pattern[before_race[-1] if before_race else easy_indexes[0]] = "rest"
            pattern[race_index] = "race"

        distances = _distances_for_method(
            pattern,
            volumes[index],
            longs[index],
            method,
            long_cap=long_cap,
        )
        sessions = []
        for offset, kind in enumerate(pattern):
            day = week_monday + timedelta(days=offset)
            if kind == "race":
                distance = distance_km or None
                pace = (
                    f"{_format_pace(race_pace - 5)}-{_format_pace(race_pace + 5)}"
                    if race_pace
                    else _pace_band(paces, "M")
                )
                intensity = "hard"
                note = "比赛日"
            else:
                distance = round(distances[kind], 1) if kind in distances else None
                pace_key = PACE_KEY_BY_TYPE.get(kind)
                if kind == "tempo" and (
                    method == "hansons" or phase in ("peak", "taper")
                ):
                    pace_key = "M"
                pace = _pace_band(paces, pace_key) if pace_key else None
                intensity = INTENSITY_BY_TYPE.get(kind, "easy")
                note = (
                    "马拉松配速节奏"
                    if kind == "tempo" and pace_key == "M"
                    else SESSION_NOTES.get(kind, kind)
                )
            sessions.append(
                {
                    "day_of_week": day.isoweekday(),
                    "date": day.isoformat(),
                    "type": kind,
                    "distance_km": distance,
                    "duration_min": None,
                    "target_pace": pace,
                    "intensity": intensity,
                    "notes": note,
                }
            )
        focus = "比赛周" if is_race_week else PHASE_LABELS[phase]
        week_km = round(
            sum(s["distance_km"] or 0 for s in sessions if s["type"] != "race"), 1
        )
        if week_km < round(volumes[index], 1) - 0.5:
            volume_limited = True
        draft_weeks.append(
            {
                "week_index": index + 1,
                "focus": f"{focus} · 周量约 {week_km:.1f} km",
                "sessions": sessions,
            }
        )
        week_volumes.append(week_km)

    if volume_limited:
        warnings.append(
            "受长距离/单课距离上限限制，部分周量低于目标；"
            f"峰值周量约 {max(week_volumes):.1f} km"
            f"（原计划 {round(max(volumes), 1):.1f} km）"
        )

    method_suffix = "（汉森）" if method == "hansons" else ""
    draft = {
        "plan_name": (
            f"{RACE_LABELS[race_kind]}比赛周期{method_suffix} · {race_day.isoformat()}"
        ),
        "start_date": _monday(today).isoformat(),
        "race_date": race_day.isoformat(),
        "weeks": draft_weeks,
    }
    meta = {
        "source": "generated_race",
        "basis": basis,
        "baseline_weekly_km": round(baseline, 1),
        "peak_weekly_km": round(max(week_volumes), 1),
        "weeks": weeks,
        "warnings": warnings,
        **_method_meta(method),
    }
    return {"draft": draft, "meta": meta}
