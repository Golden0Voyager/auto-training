from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class ActivityRecord:
    external_id: str
    started_at: str
    sport: str
    name: str | None
    distance_m: float
    duration_s: float
    avg_pace_s_per_km: float | None
    avg_hr: int | None
    max_hr: int | None
    elevation_gain_m: float | None
    calories: int | None
    training_load: float | None
    aerobic_te: float | None
    anaerobic_te: float | None
    cadence: int | None
    raw_hash: str
    splits: list[dict[str, Any]] = field(default_factory=list)
    gear_external_ids: list[tuple[str, bool]] = field(default_factory=list)
    splits_fetched: bool = False
    gear_fetched: bool = False
    source: str = "garmin"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _number(value: Any, cast=float) -> float | None:
    if value is None or value == "":
        return None
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def _int_or_none(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _normalize_time(value: Any) -> str:
    if not value:
        return ""
    text = str(value).strip().replace(" ", "T")
    match = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", text)
    return match.group(1) if match else text


def _sport_from(activity_type: dict) -> str:
    key = str(activity_type.get("typeKey") or "").lower()
    if any(word in key for word in ("running", "treadmill", "trail")):
        return "run"
    return "other"


def _pace_from_speed(speed: Any) -> float | None:
    value = _number(speed)
    if value is None or value <= 0:
        return None
    return round(1000 / value, 1)


def _hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_splits(detail: dict | None) -> list[dict[str, Any]]:
    if not detail:
        return []
    raw = detail.get("splits")
    if isinstance(raw, dict):
        raw = raw.get("lapDTOs") or raw.get("splits") or []
    splits = []
    for index, lap in enumerate(_as_list(raw), start=1):
        if not isinstance(lap, dict):
            continue
        speed = lap.get("averageSpeed")
        pace = _pace_from_speed(speed)
        if pace is None:
            distance = _number(lap.get("distance"))
            duration = _number(lap.get("duration"))
            if distance and duration and distance > 0:
                pace = round(duration / (distance / 1000), 1)
        splits.append({
            "index": index,
            "distance_m": _number(lap.get("distance")),
            "pace_s_per_km": pace,
            "avg_hr": _int_or_none(lap.get("averageHR")),
        })
    return splits


def _parse_gear(detail: dict | None) -> list[tuple[str, bool]]:
    if not detail:
        return []
    items = _as_list(detail.get("gear"))
    gear: list[tuple[str, bool]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        external_id = item.get("uuid") or item.get("gearId")
        if not external_id:
            continue
        gear.append((str(external_id), bool(item.get("primary", False))))
    return gear


def normalize_garmin_activity(summary: dict, detail: dict | None = None) -> ActivityRecord:
    summary = _as_dict(summary.get("summaryDTO")) or _as_dict(summary.get("summary")) or _as_dict(summary)
    activity_type = _as_dict(summary.get("activityType")) or _as_dict(summary.get("activityTypeDTO"))

    distance = _number(summary.get("distance")) or 0.0
    duration = _number(summary.get("duration")) or 0.0
    pace = _pace_from_speed(summary.get("averageSpeed"))
    if pace is None and distance > 0 and duration > 0:
        pace = round(duration / (distance / 1000), 1)

    external_id = summary.get("activityId") or summary.get("activity_id")
    if external_id is None:
        raise ValueError("Garmin activity is missing activityId")

    started_at = _normalize_time(summary.get("startTimeLocal") or summary.get("startTime"))
    if not started_at:
        raise ValueError(f"Garmin activity {external_id} is missing startTimeLocal")

    return ActivityRecord(
        external_id=str(external_id),
        started_at=started_at,
        sport=_sport_from(activity_type),
        name=summary.get("activityName"),
        distance_m=distance,
        duration_s=duration,
        avg_pace_s_per_km=pace,
        avg_hr=_int_or_none(summary.get("averageHR")),
        max_hr=_int_or_none(summary.get("maxHR")),
        elevation_gain_m=_number(summary.get("elevationGain")),
        calories=_int_or_none(summary.get("calories")),
        training_load=_number(summary.get("activityTrainingLoad")),
        aerobic_te=_number(summary.get("trainingEffect")),
        anaerobic_te=_number(summary.get("anaerobicTrainingEffect")),
        cadence=_int_or_none(summary.get("averageRunningCadenceInStepsPerMinute")),
        raw_hash=_hash(summary),
        splits=_parse_splits(detail),
        gear_external_ids=_parse_gear(detail),
        splits_fetched=detail is not None and detail.get("splits") is not None,
        gear_fetched=detail is not None and detail.get("gear") is not None,
    )


def upsert_activities(
    conn: sqlite3.Connection, user_id: str, records: list[ActivityRecord]
) -> dict[str, int]:
    inserted = 0
    updated = 0
    now = _now()
    with conn:
        for record in records:
            existing = conn.execute(
                "SELECT id FROM activities WHERE user_id = ? AND source = ? AND external_id = ?",
                (user_id, record.source, record.external_id),
            ).fetchone()

            values = (
                record.started_at,
                record.sport,
                record.name,
                record.distance_m,
                record.duration_s,
                record.avg_pace_s_per_km,
                record.avg_hr,
                record.max_hr,
                record.elevation_gain_m,
                record.calories,
                record.training_load,
                record.aerobic_te,
                record.anaerobic_te,
                record.cadence,
                record.raw_hash,
                now,
            )

            if existing:
                activity_id = existing["id"]
                updated += 1
                conn.execute(
                    """
                    UPDATE activities SET
                      started_at = ?, sport = ?, name = ?, distance_m = ?, duration_s = ?,
                      avg_pace_s_per_km = ?, avg_hr = ?, max_hr = ?, elevation_gain_m = ?,
                      calories = ?, training_load = ?, aerobic_te = ?, anaerobic_te = ?,
                      cadence = ?, raw_hash = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    values + (activity_id,),
                )
            else:
                inserted += 1
                cursor = conn.execute(
                    """
                    INSERT INTO activities (
                      user_id, source, external_id, started_at, sport, name, distance_m,
                      duration_s, avg_pace_s_per_km, avg_hr, max_hr, elevation_gain_m,
                      calories, training_load, aerobic_te, anaerobic_te, cadence, raw_hash,
                      created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, record.source, record.external_id) + values[:-1] + (now, now),
                )
                activity_id = cursor.lastrowid

            if record.splits_fetched:
                conn.execute("DELETE FROM activity_splits WHERE activity_id = ?", (activity_id,))
                for split in record.splits:
                    conn.execute(
                        "INSERT INTO activity_splits (activity_id, idx, distance_m, pace_s_per_km, avg_hr) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (activity_id, split["index"], split["distance_m"], split["pace_s_per_km"], split["avg_hr"]),
                    )

            if record.gear_fetched:
                conn.execute("DELETE FROM activity_gear WHERE activity_id = ?", (activity_id,))
                for gear_external_id, is_primary in record.gear_external_ids:
                    conn.execute(
                        "INSERT OR IGNORE INTO activity_gear (activity_id, gear_external_id, is_primary) "
                        "VALUES (?, ?, ?)",
                        (activity_id, gear_external_id, 1 if is_primary else 0),
                    )

    return {"inserted": inserted, "updated": updated}


def list_activities(
    conn: sqlite3.Connection, user_id: str, limit: int = 50, since: str | None = None
) -> list[dict]:
    params: list[Any] = [user_id]
    where = "WHERE user_id = ?"
    if since:
        where += " AND started_at >= ?"
        params.append(since)
    params.append(limit)
    rows = conn.execute(
        f"SELECT * FROM activities {where} ORDER BY started_at DESC LIMIT ?", params
    ).fetchall()
    return [dict(row) for row in rows]
