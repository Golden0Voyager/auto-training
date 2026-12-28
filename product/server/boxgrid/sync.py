from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from .activities import normalize_garmin_activity, upsert_activities
from .garmin_source import GarminSource, SyncAuthError, normalize_gear_id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _merge_activity_gear(record, gear_rows: list[dict]) -> None:
    seen = {external_id for external_id, _ in record.gear_external_ids}
    for item in gear_rows:
        if not isinstance(item, dict):
            continue
        external_id = item.get("uuid") or item.get("gearId")
        if not external_id:
            continue
        external_id = normalize_gear_id(external_id)
        if not external_id or external_id in seen:
            continue
        record.gear_external_ids.append((external_id, bool(item.get("primary", False))))
        seen.add(external_id)


def sync_garmin(
    conn: sqlite3.Connection,
    user_id: str,
    source: GarminSource,
    since: str,
    until: str,
) -> dict:
    errors: list[str] = []
    summaries = source.fetch_activities(since, until) or []
    records = []

    for summary in summaries:
        activity_id = summary.get("activityId")
        detail = None
        gear_rows: list[dict] = []
        detail_ok = False
        gear_ok = False

        if activity_id is not None:
            try:
                detail = source.fetch_activity_detail(str(activity_id))
                detail_ok = True
            except Exception as exc:
                errors.append(f"{activity_id}: detail {exc}")
            try:
                gear_rows = source.fetch_activity_gear(str(activity_id)) or []
                gear_ok = True
            except Exception as exc:
                errors.append(f"{activity_id}: gear {exc}")

        try:
            record = normalize_garmin_activity(summary, detail)
        except ValueError as exc:
            errors.append(f"{activity_id}: malformed activity ({exc})")
            continue

        record.splits_fetched = detail_ok and detail is not None and detail.get("splits") is not None
        _merge_activity_gear(record, gear_rows)
        record.gear_fetched = gear_ok or record.gear_fetched
        records.append(record)

    upsert_activities(conn, user_id, records)

    gear_items = source.fetch_gear() or []
    now = _now()
    with conn:
        for item in gear_items:
            external_id = normalize_gear_id(item.get("uuid"))
            if not external_id:
                continue
            conn.execute(
                """
                INSERT INTO gear_items (
                  id, user_id, source, external_id, name, type, distance_km,
                  max_distance_km, retired, is_default, raw_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  name = excluded.name,
                  type = excluded.type,
                  distance_km = COALESCE(excluded.distance_km, gear_items.distance_km),
                  max_distance_km = excluded.max_distance_km,
                  retired = excluded.retired,
                  is_default = excluded.is_default,
                  raw_json = excluded.raw_json,
                  updated_at = excluded.updated_at
                """,
                (
                    f"garmin:{external_id}",
                    user_id,
                    "garmin",
                    str(external_id),
                    item.get("name") or "未知",
                    item.get("type"),
                    item.get("distance_km"),
                    item.get("max_distance_km"),
                    1 if item.get("retired") else 0,
                    1 if item.get("default") else 0,
                    json.dumps(item.get("raw", item), ensure_ascii=False),
                    now,
                ),
            )
        conn.execute(
            "UPDATE connections SET last_sync_at = ? WHERE user_id = ? AND provider = 'garmin'",
            (now, user_id),
        )

    return {"activities": len(records), "gear": len(gear_items), "errors": errors}
