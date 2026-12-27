from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from .profile_service import load_profile


LONG_DURATION_S = 90 * 60
MIN_LONG_DISTANCE_M = 15000.0
DEFAULT_LONG_DISTANCE_M = 18000.0
PACE_HARD_MIN_DURATION_S = 20 * 60
THRESHOLD_MULTIPLIER = 1.5
MIN_HISTORY_RUNS = 3
CLASSIFY_WINDOW_DAYS = 90
LONG_WINDOW_DAYS = 56
LOAD_WINDOW_DAYS = 28
HISTORY_WINDOW_DAYS = CLASSIFY_WINDOW_DAYS + LONG_WINDOW_DAYS
PRESERVED_SOURCES = {"manual", "planned_match"}
MANUAL_RUN_TYPES = {"easy", "long", "tempo", "interval", "race", "other"}
MANUAL_HARD_TYPES = {"tempo", "interval", "race"}


@dataclass(frozen=True)
class Classification:
    run_type: str
    intensity: str
    confidence: str
    source: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_started_at(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _history_within(
    history: list[dict], started_at: datetime | None, days: int
) -> list[dict]:
    if started_at is None:
        return list(history)
    window = timedelta(days=days)
    selected = []
    for item in history:
        item_started_at = _parse_started_at(item.get("started_at"))
        if item_started_at is None or abs(item_started_at - started_at) <= window:
            selected.append(item)
    return selected


def _long_distance_threshold(history: list[dict]) -> float:
    distances = []
    for item in history:
        distance = _number(item.get("distance_m"))
        if distance is not None and distance > 0:
            distances.append(distance)
    if len(distances) < MIN_HISTORY_RUNS:
        return DEFAULT_LONG_DISTANCE_M
    return max(MIN_LONG_DISTANCE_M, THRESHOLD_MULTIPLIER * median(distances))


def _load_threshold(history: list[dict]) -> tuple[float | None, int]:
    loads = []
    for item in history:
        load = _number(item.get("training_load"))
        if load is not None:
            loads.append(load)
    if not loads:
        return None, 0
    baseline = median(loads)
    if baseline <= 0:
        return None, len(loads)
    return THRESHOLD_MULTIPLIER * baseline, len(loads)


def _threshold_pace(paces: dict | None) -> float | None:
    if not isinstance(paces, dict):
        return None
    threshold = paces.get("T")
    if isinstance(threshold, dict):
        threshold = threshold.get("fast")
    return _number(threshold)


def _confidence(has_load: bool, has_pace: bool) -> str:
    return "medium" if has_load and has_pace else "low"


def classify_activity(
    activity: dict, history: list[dict], paces: dict | None = None
) -> Classification:
    distance = _number(activity.get("distance_m")) or 0.0
    duration = _number(activity.get("duration_s")) or 0.0
    load = _number(activity.get("training_load"))
    pace = _number(activity.get("avg_pace_s_per_km"))
    pace_threshold = _threshold_pace(paces)
    has_load = load is not None
    has_pace = pace is not None and pace_threshold is not None
    started_at = _parse_started_at(activity.get("started_at"))

    long_history = _history_within(history, started_at, LONG_WINDOW_DAYS)
    if duration >= LONG_DURATION_S or distance >= _long_distance_threshold(long_history):
        return Classification(
            "long", "moderate", _confidence(has_load, has_pace), "heuristic"
        )

    load_threshold, load_count = _load_threshold(
        _history_within(history, started_at, LOAD_WINDOW_DAYS)
    )
    hard_by_load = (
        load is not None and load_threshold is not None and load >= load_threshold
    )
    hard_by_pace = (
        has_pace
        and duration >= PACE_HARD_MIN_DURATION_S
        and pace <= pace_threshold
    )
    if hard_by_load or hard_by_pace:
        confidence = _confidence(has_load, has_pace)
        if hard_by_load and load_count < MIN_HISTORY_RUNS:
            confidence = "low"
        return Classification("hard", "hard", confidence, "heuristic")

    if not has_load and not has_pace:
        return Classification("unclassified", "easy", "low", "heuristic")
    return Classification("easy", "easy", _confidence(has_load, has_pace), "heuristic")


def _classification_dict(row: sqlite3.Row) -> dict:
    return {
        "activity_id": row["activity_id"],
        "run_type": row["run_type"],
        "intensity": row["intensity"],
        "confidence": row["confidence"],
        "source": row["source"],
        "updated_at": row["updated_at"],
    }


def _upsert_classification(
    conn: sqlite3.Connection, activity_id: int, classification: Classification
) -> None:
    conn.execute(
        """
        INSERT INTO activity_classifications
          (activity_id, run_type, intensity, confidence, source, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(activity_id) DO UPDATE SET
          run_type = excluded.run_type,
          intensity = excluded.intensity,
          confidence = excluded.confidence,
          source = excluded.source,
          updated_at = excluded.updated_at
        """,
        (
            activity_id,
            classification.run_type,
            classification.intensity,
            classification.confidence,
            classification.source,
            _now(),
        ),
    )


def _fetch_recent_runs(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    since = (
        datetime.now(timezone.utc) - timedelta(days=HISTORY_WINDOW_DAYS)
    ).date()
    rows = conn.execute(
        "SELECT * FROM activities WHERE user_id = ? AND sport = 'run' "
        "AND started_at >= ? ORDER BY started_at DESC",
        (user_id, since.isoformat()),
    ).fetchall()
    return [dict(row) for row in rows]


def _target_cutoff() -> str:
    return (
        datetime.now(timezone.utc) - timedelta(days=CLASSIFY_WINDOW_DAYS)
    ).date().isoformat()


def _calibrated_paces(conn: sqlite3.Connection, user_id: str) -> dict | None:
    profile = load_profile(conn, user_id)
    if not profile.get("paces_calibrated"):
        return None
    return profile.get("paces")


def _targets(activities: list[dict]) -> list[dict]:
    cutoff = _target_cutoff()
    return [activity for activity in activities if activity["started_at"] >= cutoff]


def _history_for(activities: list[dict], activity: dict) -> list[dict]:
    return [other for other in activities if other["id"] != activity["id"]]


def _sources_for(conn: sqlite3.Connection, activity_ids: list[int]) -> dict[int, str]:
    if not activity_ids:
        return {}
    placeholders = ",".join("?" for _ in activity_ids)
    rows = conn.execute(
        "SELECT activity_id, source FROM activity_classifications "
        f"WHERE activity_id IN ({placeholders})",
        list(activity_ids),
    ).fetchall()
    return {row["activity_id"]: row["source"] for row in rows}


def classify_user_activities(conn: sqlite3.Connection, user_id: str) -> int:
    activities = _fetch_recent_runs(conn, user_id)
    targets = _targets(activities)
    if not targets:
        return 0

    sources = _sources_for(conn, [activity["id"] for activity in targets])
    paces = _calibrated_paces(conn, user_id)
    with conn:
        for activity in targets:
            if sources.get(activity["id"]) in PRESERVED_SOURCES:
                continue
            _upsert_classification(
                conn,
                activity["id"],
                classify_activity(
                    activity, _history_for(activities, activity), paces
                ),
            )
    return len(targets)


def backfill_missing_classifications(conn: sqlite3.Connection, user_id: str) -> int:
    activities = _fetch_recent_runs(conn, user_id)
    targets = _targets(activities)
    if not targets:
        return 0

    sources = _sources_for(conn, [activity["id"] for activity in targets])
    missing = [activity for activity in targets if activity["id"] not in sources]
    if not missing:
        return 0

    paces = _calibrated_paces(conn, user_id)
    with conn:
        for activity in missing:
            _upsert_classification(
                conn,
                activity["id"],
                classify_activity(
                    activity, _history_for(activities, activity), paces
                ),
            )
    return len(missing)


def _manual_intensity(run_type: str) -> str:
    if run_type == "long":
        return "moderate"
    if run_type in MANUAL_HARD_TYPES:
        return "hard"
    return "easy"


def set_manual_classification(
    conn: sqlite3.Connection, user_id: str, activity_id: int, run_type: str
) -> dict:
    if run_type not in MANUAL_RUN_TYPES:
        raise ValueError(f"unsupported run_type: {run_type}")
    owned = conn.execute(
        "SELECT sport FROM activities WHERE id = ? AND user_id = ?",
        (activity_id, user_id),
    ).fetchone()
    if not owned:
        raise KeyError(activity_id)
    if owned["sport"] != "run":
        raise ValueError("manual classification only supports runs")

    classification = Classification(
        run_type, _manual_intensity(run_type), "high", "manual"
    )
    with conn:
        _upsert_classification(conn, activity_id, classification)
    row = conn.execute(
        "SELECT * FROM activity_classifications WHERE activity_id = ?",
        (activity_id,),
    ).fetchone()
    return _classification_dict(row)


def load_classifications(
    conn: sqlite3.Connection, activity_ids: list[int]
) -> dict[int, dict]:
    if not activity_ids:
        return {}
    placeholders = ",".join("?" for _ in activity_ids)
    rows = conn.execute(
        f"SELECT * FROM activity_classifications WHERE activity_id IN ({placeholders})",
        list(activity_ids),
    ).fetchall()
    return {row["activity_id"]: _classification_dict(row) for row in rows}
