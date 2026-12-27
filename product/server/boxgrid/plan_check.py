from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VOLUME_WINDOW_DAYS = 28
VOLUME_ADJUST_RATIO = 0.15
VOLUME_STRONG_RATIO = 0.25
LONG_JUMP_RATIO = 0.10
LONG_HISTORY_DAYS = 56
LONG_DURATION_S = 90 * 60
MIN_LONG_DISTANCE_M = 15000.0
DEFAULT_LONG_DISTANCE_M = 18000.0
PACE_HARD_MIN_DURATION_S = 20 * 60
MIN_HISTORY_RUNS = 3
MIN_VOLUME_WEEKS = 2
LOAD_WINDOW_DAYS = 28
LOAD_RATIO_THRESHOLD = 1.3
MIN_LOAD_WEEKS = 2
MIN_LOAD_SAMPLES = 2
ABSOLUTE_HARD_LOAD = 100.0
TAPER_DAYS = 14
EPSILON = 1e-9

RUN_SESSION_TYPES = {
    "easy",
    "long",
    "tempo",
    "interval",
    "race",
    "recovery",
}
HARD_RUN_TYPES = {"hard", "tempo", "interval", "race"}
HARD_SESSION_TYPES = {"interval", "tempo", "race"}
EASY_REST_TYPES = {"easy", "rest", "recovery"}
NON_RUN_SESSION_TYPES = {"strength", "cross", "rest"}
PSEUDO_MONDAY = date(2000, 1, 3)

INSUFFICIENT_WEEK_REASON = "数据不足，按计划执行"
INSUFFICIENT_TODAY_REASON = "数据不足，按计划执行，跑后记录感受"


@dataclass
class CheckResult:
    status: str
    reasons: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reasons": list(self.reasons),
            "evidence": list(self.evidence),
            "metrics": dict(self.metrics),
        }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _integer(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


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


def _dict_list(value: Any) -> list[dict]:
    if isinstance(value, dict):
        return [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, dict)]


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


def _parse_started_at(value: Any, tz: tzinfo) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(tz).replace(tzinfo=None)
    return parsed


def _activity_distance_m(activity: dict) -> float | None:
    distance = _number(activity.get("distance_m"))
    if distance is None:
        distance_km = _number(activity.get("distance_km"))
        if distance_km is not None:
            distance = distance_km * 1000.0
    if distance is None or distance <= 0:
        return None
    return distance


def _activity_load(activity: dict) -> float | None:
    load = _number(activity.get("training_load"))
    if load is None or load < 0:
        return None
    return load


def _session_type(session: dict) -> str:
    for key in ("session_type", "type"):
        value = session.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    nested = session.get("session")
    if isinstance(nested, dict):
        return _session_type(nested)
    return ""


def _session_distance_km(session: dict) -> float | None:
    distance = _number(session.get("distance_km"))
    if distance is None:
        distance_m = _number(session.get("distance_m"))
        if distance_m is not None:
            distance = distance_m / 1000.0
    if distance is None or distance <= 0:
        return None
    return distance


def _is_run_session(session: dict) -> bool:
    session_type = _session_type(session)
    if session_type in NON_RUN_SESSION_TYPES:
        return False
    if session_type in RUN_SESSION_TYPES:
        return True
    return _session_distance_km(session) is not None


def _is_hard_session(session: dict) -> bool:
    if _session_type(session) in HARD_SESSION_TYPES:
        return True
    return _text(session.get("intensity")) == "hard"


def _is_easy_or_rest(session: dict) -> bool:
    return _session_type(session) in EASY_REST_TYPES


def _session_date_key(session: dict) -> date | None:
    parsed = _as_date(session.get("date"))
    if parsed is not None:
        return parsed
    day = _integer(session.get("day_of_week"))
    if day is None or not 1 <= day <= 7:
        return None
    week = _integer(session.get("week_index"))
    if week is None or week < 1:
        week = 1
    return PSEUDO_MONDAY + timedelta(days=(week - 1) * 7 + day - 1)


def _session_label(session: dict) -> str:
    parsed = _as_date(session.get("date"))
    if parsed is not None:
        return parsed.isoformat()
    day = _integer(session.get("day_of_week"))
    week = _integer(session.get("week_index"))
    if week is None or week < 1:
        week = 1
    if day is not None and 1 <= day <= 7:
        return f"第 {week} 周第 {day} 天"
    return "未标注日期"


def _normalize_activity(raw: dict, tz: tzinfo) -> dict | None:
    sport = _text(raw.get("sport"))
    if sport and sport != "run":
        return None
    started = _parse_started_at(raw.get("started_at"), tz)
    if started is None:
        return None
    return {
        "raw": raw,
        "date": started.date(),
        "distance_m": _activity_distance_m(raw),
        "load": _activity_load(raw),
        "duration_s": _number(raw.get("duration_s")),
        "pace": _number(raw.get("avg_pace_s_per_km")),
    }


def _normalize_activities(activities: list[dict], tz: tzinfo) -> list[dict]:
    records = []
    for raw in activities:
        record = _normalize_activity(raw, tz)
        if record is not None:
            records.append(record)
    return records


def _classification_keys(activity: dict) -> list[Any]:
    keys: list[Any] = []
    for name in ("id", "activity_id", "external_id"):
        value = activity.get(name)
        if value is None:
            continue
        keys.append(value)
        keys.append(str(value))
        numeric = _integer(value)
        if numeric is not None:
            keys.append(numeric)
    return keys


def _classification_entry(activity: dict, classifications: dict) -> Any:
    for key in _classification_keys(activity):
        try:
            if key in classifications:
                return classifications[key]
        except TypeError:
            continue
    return activity.get("classification")


def _classification_type(value: Any) -> tuple[str, str]:
    run_type = ""
    intensity = ""
    if isinstance(value, str):
        run_type = _text(value)
    elif isinstance(value, dict):
        raw_type = (
            value.get("run_type")
            or value.get("type")
            or value.get("session_type")
        )
        if not raw_type and isinstance(value.get("classification"), str):
            raw_type = value.get("classification")
        run_type = _text(raw_type)
        intensity = _text(value.get("intensity"))
    elif value is not None:
        run_type = _text(
            getattr(value, "run_type", None) or getattr(value, "type", None)
        )
        intensity = _text(getattr(value, "intensity", None))
    return run_type, intensity


def _threshold_pace(profile: dict) -> float | None:
    paces = profile.get("paces")
    if not isinstance(paces, dict):
        return None
    threshold = paces.get("T")
    if isinstance(threshold, dict):
        threshold = threshold.get("fast")
    return _number(threshold)


def _long_distance_threshold(history: list[dict]) -> float:
    distances = [
        record["distance_m"]
        for record in history
        if record["distance_m"] is not None
    ]
    if len(distances) < MIN_HISTORY_RUNS:
        return DEFAULT_LONG_DISTANCE_M
    return max(MIN_LONG_DISTANCE_M, 1.5 * median(distances))


def _heuristic_run_type(
    record: dict, history: list[dict], profile: dict
) -> str:
    distance = record["distance_m"]
    duration = record["duration_s"]
    if (duration is not None and duration >= LONG_DURATION_S) or (
        distance is not None
        and distance >= _long_distance_threshold(history)
    ):
        return "long"

    load = record["load"]
    load_history = [
        other["load"]
        for other in history
        if other["load"] is not None
        and abs((other["date"] - record["date"]).days) <= LOAD_WINDOW_DAYS
    ]
    if load is not None and load_history:
        baseline = median(load_history)
        if baseline > 0 and load >= baseline * 1.5:
            return "hard"
    elif load is not None and load >= ABSOLUTE_HARD_LOAD:
        return "hard"

    pace = record["pace"]
    threshold = _threshold_pace(profile)
    if (
        pace is not None
        and threshold is not None
        and duration is not None
        and duration >= PACE_HARD_MIN_DURATION_S
        and pace <= threshold
    ):
        return "hard"

    if distance is None and load is None and (
        duration is None or pace is None or threshold is None
    ):
        return "unclassified"
    return "easy"


def _effective_run_type(
    record: dict,
    history: list[dict],
    classifications: dict,
    profile: dict,
) -> str:
    run_type, intensity = _classification_type(
        _classification_entry(record["raw"], classifications)
    )
    if run_type == "unclassified":
        return _heuristic_run_type(record, history, profile)
    if run_type == "long":
        return "long"
    if run_type in HARD_RUN_TYPES or intensity == "hard":
        return "hard"
    if run_type:
        return run_type
    return _heuristic_run_type(record, history, profile)


def _annotate_run_types(
    records: list[dict], classifications: dict, profile: dict
) -> list[dict]:
    annotated = []
    for record in records:
        history = [
            other
            for other in records
            if other is not record
            and abs((other["date"] - record["date"]).days) <= LONG_HISTORY_DAYS
        ]
        item = dict(record)
        item["run_type"] = _effective_run_type(
            record, history, classifications, profile
        )
        annotated.append(item)
    return annotated


def _race_date(profile: dict, sessions: list[dict]) -> date | None:
    candidates: list[Any] = []
    goal = profile.get("goal")
    if isinstance(goal, dict):
        candidates.append(goal.get("race_date"))
    candidates.append(profile.get("race_date"))
    for session in sessions:
        if _session_type(session) == "race":
            candidates.append(session.get("date"))
    for value in candidates:
        parsed = _as_date(value)
        if parsed is not None:
            return parsed
    return None


def _in_window(activity_date: date, today: date, days: int) -> bool:
    return 0 <= (today - activity_date).days < days


def _round(value: float | None, digits: int = 1) -> float | None:
    if value is None:
        return None
    return round(value, digits)


def check_week(
    sessions: list[dict],
    activities: list[dict],
    classifications: dict[str, dict],
    profile: dict,
    today: date,
) -> CheckResult:
    session_list = _dict_list(sessions)
    activity_list = _dict_list(activities)
    today_date = _as_date(today)
    metrics: dict[str, Any] = {}
    evidence: list[str] = []

    if not isinstance(profile, dict) or not profile or today_date is None:
        metrics["insufficient_data"] = True
        return CheckResult(
            "insufficient_data",
            [INSUFFICIENT_WEEK_REASON],
            evidence,
            metrics,
        )

    run_sessions = [
        session for session in session_list if _is_run_session(session)
    ]
    planned_km = 0.0
    missing_distance = False
    planned_long: float | None = None
    for session in run_sessions:
        distance = _session_distance_km(session)
        if distance is None:
            missing_distance = True
            continue
        planned_km += distance
        if planned_long is None or distance > planned_long:
            planned_long = distance

    metrics["planned_week_km"] = _round(planned_km)
    metrics["planned_long_km"] = _round(planned_long)
    metrics["missing_plan_distance"] = missing_distance

    if planned_km <= 0:
        metrics["insufficient_data"] = True
        return CheckResult(
            "insufficient_data",
            [INSUFFICIENT_WEEK_REASON],
            evidence,
            metrics,
        )

    tz = _profile_timezone(profile)
    records = _normalize_activities(activity_list, tz)
    recent = [
        record
        for record in records
        if _in_window(record["date"], today_date, VOLUME_WINDOW_DAYS)
    ]
    recent_distance = [
        record for record in recent if record["distance_m"] is not None
    ]
    total_km = (
        sum(record["distance_m"] for record in recent_distance) / 1000.0
    )
    weeks_with_runs = {
        (today_date - record["date"]).days // 7
        for record in recent_distance
    }
    actual_longest = (
        max(record["distance_m"] for record in recent_distance) / 1000.0
        if recent_distance
        else None
    )

    metrics["recent_4w_km"] = _round(total_km)
    metrics["weeks_with_runs"] = len(weeks_with_runs)
    metrics["actual_long_28d_km"] = _round(actual_longest)

    if recent_distance:
        evidence.append(
            f"最近 4 周共 {total_km:.1f} km，"
            f"{len(weeks_with_runs)} 个训练周"
        )
    else:
        evidence.append("最近 28 天没有带距离的跑步记录")
    if actual_longest is not None and actual_longest > 0:
        evidence.append(f"最近 28 天最长 {actual_longest:.1f} km")

    reasons: list[str] = []
    insufficient = missing_distance
    average_km: float | None = None

    if (
        total_km > 0
        and len(weeks_with_runs) >= MIN_VOLUME_WEEKS
    ):
        average_km = total_km / (VOLUME_WINDOW_DAYS / 7)
        change = planned_km / average_km - 1.0
        metrics["recent_4w_avg_km"] = _round(average_km)
        metrics["volume_change_pct"] = _round(change * 100.0)
        evidence.append(f"周量变化 {change * 100:+.0f}%")
        if planned_km + EPSILON >= average_km * (1.0 + VOLUME_STRONG_RATIO):
            reasons.append(
                f"计划周量 {planned_km:.1f} km，较最近 4 周平均 "
                f"{average_km:.1f} km 增幅超过 25%，建议降量或增加休息"
            )
        elif planned_km + EPSILON >= average_km * (1.0 + VOLUME_ADJUST_RATIO):
            reasons.append(
                f"计划周量 {planned_km:.1f} km，较最近 4 周平均 "
                f"{average_km:.1f} km 增幅偏大，建议参考近期负荷调整"
            )
    else:
        metrics["recent_4w_avg_km"] = None
        metrics["volume_change_pct"] = None
        evidence.append("最近 4 周不足 2 个训练周")
        insufficient = True

    if planned_long is not None and actual_longest is not None:
        long_change = planned_long / actual_longest - 1.0
        metrics["long_change_pct"] = _round(long_change * 100.0)
        evidence.append(f"长距离变化 {long_change * 100:+.0f}%")
        if (
            planned_long - actual_longest * (1.0 + LONG_JUMP_RATIO)
            > EPSILON
        ):
            reasons.append(
                f"长距离增幅偏大：计划最长 {planned_long:.1f} km，"
                f"最近 28 天最长 {actual_longest:.1f} km，"
                "建议控制本周长距离"
            )
    else:
        metrics["long_change_pct"] = None

    hard_sessions = [
        session for session in run_sessions if _is_hard_session(session)
    ]
    metrics["hard_session_count"] = len(hard_sessions)
    hard_days = sorted(
        (
            (key, session)
            for session in hard_sessions
            if (key := _session_date_key(session)) is not None
        ),
        key=lambda item: item[0],
    )
    consecutive_pair = None
    for first, second in zip(hard_days, hard_days[1:], strict=False):
        if (second[0] - first[0]).days == 1:
            consecutive_pair = (first[1], second[1])
            break
    if consecutive_pair is not None:
        reasons.append("连续高强度 2 天，建议中间安排轻松日")
        evidence.append(
            "连续高强度："
            f"{_session_label(consecutive_pair[0])}、"
            f"{_session_label(consecutive_pair[1])}"
        )

    if run_sessions and not any(
        _is_easy_or_rest(session) for session in session_list
    ):
        reasons.append("本周没有轻松日，建议至少安排 1 天 easy/rest")

    strength_sessions = [
        session
        for session in session_list
        if _session_type(session) == "strength"
    ]
    metrics["strength_sessions"] = len(strength_sessions)
    strength_near_hard = False
    if len(strength_sessions) >= 2:
        hard_keys = [key for key, _ in hard_days]
        for strength in strength_sessions:
            strength_key = _session_date_key(strength)
            if strength_key is None:
                continue
            if any(
                abs((strength_key - hard_key).days) <= 1
                for hard_key in hard_keys
            ):
                strength_near_hard = True
                break
    metrics["strength_near_hard"] = strength_near_hard
    if strength_near_hard:
        reasons.append(
            "本周有 2 次以上力量与高强度日相邻，建议错开"
        )

    race_date = _race_date(profile, session_list)
    days_to_race = (
        (race_date - today_date).days if race_date is not None else None
    )
    metrics["days_to_race"] = days_to_race
    metrics["race_taper"] = None
    if (
        days_to_race is not None
        and 0 <= days_to_race <= TAPER_DAYS
    ):
        if average_km is not None:
            tapered = planned_km < average_km
            metrics["race_taper"] = tapered
            if not tapered:
                reasons.append(
                    f"距比赛 {days_to_race} 天，计划周量未下降，"
                    "赛前减量不足，建议参考前几周负荷下调"
                )
            else:
                evidence.append(
                    f"距比赛 {days_to_race} 天，计划周量已下降"
                )
        else:
            evidence.append(
                f"距比赛 {days_to_race} 天，但最近负荷数据不足"
            )

    metrics["insufficient_data"] = insufficient
    if reasons:
        status = "adjust"
    elif insufficient:
        status = "insufficient_data"
        reasons.append(INSUFFICIENT_WEEK_REASON)
    else:
        status = "on_track"
        reasons.append("按计划执行")
    return CheckResult(status, reasons, evidence, metrics)


def check_today(
    session: dict,
    activities: list[dict],
    classifications: dict[str, dict],
    profile: dict,
    today: date,
) -> CheckResult:
    activity_list = _dict_list(activities)
    class_map = classifications if isinstance(classifications, dict) else {}
    today_date = _as_date(today)
    metrics: dict[str, Any] = {}
    evidence: list[str] = []

    if not isinstance(profile, dict) or not profile or today_date is None:
        metrics["insufficient_data"] = True
        return CheckResult(
            "insufficient_data",
            [INSUFFICIENT_TODAY_REASON],
            evidence,
            metrics,
        )

    if not isinstance(session, dict):
        session = {}
    session_type = _session_type(session)
    metrics["session_type"] = session_type
    if not session_type:
        metrics["insufficient_data"] = True
        return CheckResult(
            "insufficient_data",
            [INSUFFICIENT_TODAY_REASON],
            evidence,
            metrics,
        )

    if session_type == "rest":
        metrics["insufficient_data"] = False
        return CheckResult(
            "on_track",
            ["今天按计划休息"],
            ["今天安排 rest"],
            metrics,
        )

    tz = _profile_timezone(profile)
    records = _normalize_activities(activity_list, tz)
    annotated = _annotate_run_types(records, class_map, profile)
    usable = [
        record
        for record in annotated
        if record["distance_m"] is not None
        or record["load"] is not None
        or record["run_type"] != "unclassified"
    ]
    if not usable:
        metrics["insufficient_data"] = True
        return CheckResult(
            "insufficient_data",
            [INSUFFICIENT_TODAY_REASON],
            evidence,
            metrics,
        )

    window = [
        record
        for record in usable
        if _in_window(record["date"], today_date, VOLUME_WINDOW_DAYS)
    ]
    if not window:
        metrics["insufficient_data"] = True
        return CheckResult(
            "insufficient_data",
            [INSUFFICIENT_TODAY_REASON],
            evidence,
            metrics,
        )

    metrics["activities_28d"] = len(window)

    today_hard = _is_hard_session(session)
    metrics["today_hard"] = today_hard
    yesterday = today_date - timedelta(days=1)
    day_before = today_date - timedelta(days=2)
    yesterday_runs = [
        record for record in usable if record["date"] == yesterday
    ]
    yesterday_types = [record["run_type"] for record in yesterday_runs]
    yesterday_high = [
        record
        for record in yesterday_runs
        if record["run_type"] in {"hard", "long"}
    ]
    day_before_hard = any(
        record["date"] == day_before and record["run_type"] == "hard"
        for record in usable
    )
    metrics["yesterday_run_types"] = yesterday_types
    metrics["after_hard_or_long"] = bool(yesterday_high)

    if yesterday_types:
        evidence.append(
            "昨天训练分类：" + "、".join(yesterday_types)
        )
    else:
        evidence.append("昨天没有可用训练记录")

    reasons: list[str] = []
    if today_hard and yesterday_high:
        if day_before_hard:
            reasons.append("最近连续高强度，今天建议改轻松")
        else:
            if any(record["run_type"] == "long" for record in yesterday_high):
                reasons.append("昨天已有长距离，今天建议改轻松")
            else:
                reasons.append("昨天已有高强度，今天建议改轻松")
    elif today_hard:
        evidence.append("昨天没有高强度或长距离")

    load_7d = 0.0
    load_28d = 0.0
    load_7d_count = 0
    load_28d_count = 0
    load_weeks: set[int] = set()
    for record in usable:
        load = record["load"]
        if load is None:
            continue
        age = (today_date - record["date"]).days
        if 0 <= age < LOAD_WINDOW_DAYS:
            load_28d += load
            load_28d_count += 1
            load_weeks.add(age // 7)
            if age < 7:
                load_7d += load
                load_7d_count += 1

    load_ratio: float | None = None
    load_28d_weekly: float | None = None
    if (
        load_28d > 0
        and load_28d_count >= MIN_LOAD_SAMPLES
        and load_7d_count >= 1
        and len(load_weeks) >= MIN_LOAD_WEEKS
    ):
        load_28d_weekly = load_28d / (LOAD_WINDOW_DAYS / 7)
        load_ratio = load_7d / load_28d_weekly
        if load_ratio > LOAD_RATIO_THRESHOLD:
            reasons.append(
                "最近 7 天负荷偏高，"
                f"负荷变化为 28 天周均的 {load_ratio:.2f} 倍，"
                "建议降低强度"
            )
        evidence.append(
            f"最近 7 天负荷 {load_7d:.0f}，"
            f"28 天周均 {load_28d_weekly:.0f}，"
            f"负荷变化 {load_ratio:.2f}×"
        )
    else:
        evidence.append("最近负荷数据不足，跳过 7 天/28 天对比")

    metrics["load_7d"] = _round(load_7d if load_7d_count else None)
    metrics["load_28d"] = _round(load_28d if load_28d_count else None)
    metrics["load_28d_weekly"] = _round(load_28d_weekly)
    metrics["load_ratio"] = _round(load_ratio, 2)
    metrics["insufficient_data"] = False

    if reasons:
        status = "adjust"
    else:
        status = "on_track"
        reasons.append("按计划执行")
    return CheckResult(status, reasons, evidence, metrics)
