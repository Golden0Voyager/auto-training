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


def _long_distance_threshold(history: list[dict]) -> float:
    distances = []
    for item in history:
        distance = _number(item.get("distance_m"))
        if distance is not None and distance > 0:
            distances.append(distance)
    if len(distances) < MIN_HISTORY_RUNS:
        return DEFAULT_LONG_DISTANCE_M
    return max(MIN_LONG_DISTANCE_M, THRESHOLD_MULTIPLIER * median(distances))


def _load_threshold(history: list[dict]) -> float | None:
    loads = []
    for item in history:
        load = _number(item.get("training_load"))
        if load is not None:
            loads.append(load)
    if len(loads) < MIN_HISTORY_RUNS:
        return None
    baseline = median(loads)
    if baseline <= 0:
        return None
    return THRESHOLD_MULTIPLIER * baseline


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

    if duration >= LONG_DURATION_S or distance >= _long_distance_threshold(history):
        return Classification(
            "long", "moderate", _confidence(has_load, has_pace), "heuristic"
        )

    load_threshold = _load_threshold(history)
    hard_by_load = (
        load is not None and load_threshold is not None and load >= load_threshold
    )
    hard_by_pace = (
        has_pace
        and duration >= PACE_HARD_MIN_DURATION_S
        and pace <= pace_threshold
    )
    if hard_by_load or hard_by_pace:
        return Classification(
            "hard", "hard", _confidence(has_load, has_pace), "heuristic"
        )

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


def classify_user_activities(conn: sqlite3.Connection, user_id: str) -> int:
    since = (datetime.now(timezone.utc) - timedelta(days=CLASSIFY_WINDOW_DAYS)).date()
    rows = conn.execute(
        "SELECT * FROM activities WHERE user_id = ? AND sport = 'run' "
        "AND started_at >= ? ORDER BY started_at DESC",
        (user_id, since.isoformat()),
    ).fetchall()
    activities = [dict(row) for row in rows]
    if not activities:
        return 0

    paces = load_profile(conn, user_id).get("paces")
    with conn:
        for activity in activities:
            existing = conn.execute(
                "SELECT source FROM activity_classifications WHERE activity_id = ?",
                (activity["id"],),
            ).fetchone()
            if existing and existing["source"] in PRESERVED_SOURCES:
                continue
            history = [other for other in activities if other["id"] != activity["id"]]
            _upsert_classification(
                conn, activity["id"], classify_activity(activity, history, paces)
            )
    return len(activities)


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
        "SELECT id FROM activities WHERE id = ? AND user_id = ?",
        (activity_id, user_id),
    ).fetchone()
    if not owned:
        raise KeyError(activity_id)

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
