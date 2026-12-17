from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from .shoes import recompute_mileage


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def assign_from_garmin_gear(conn: sqlite3.Connection, user_id: str) -> int:
    rows = conn.execute(
        "SELECT ag.activity_id, ag.gear_external_id "
        "FROM activity_gear ag "
        "JOIN activities a ON a.id = ag.activity_id "
        "LEFT JOIN shoe_assignments s ON s.activity_id = ag.activity_id "
        "WHERE a.user_id = ? AND s.activity_id IS NULL "
        "ORDER BY ag.activity_id, ag.is_primary DESC",
        (user_id,),
    ).fetchall()

    assigned = 0
    seen_activities: set[int] = set()
    now = _now()
    with conn:
        for row in rows:
            activity_id = row["activity_id"]
            if activity_id in seen_activities:
                continue
            shoe = conn.execute(
                "SELECT id FROM user_shoes WHERE user_id = ? AND gear_id = ?",
                (user_id, f"garmin:{row['gear_external_id']}"),
            ).fetchone()
            if shoe is None:
                continue
            conn.execute(
                "INSERT INTO shoe_assignments "
                "(activity_id, user_shoe_id, method, confidence, created_at, updated_at) "
                "VALUES (?, ?, 'garmin_gear', 1.0, ?, ?)",
                (activity_id, shoe["id"], now, now),
            )
            seen_activities.add(activity_id)
            assigned += 1
    return assigned


def assign_manual(
    conn: sqlite3.Connection, user_id: str, activity_id: int, shoe_id: str
) -> dict[str, Any]:
    activity = conn.execute(
        "SELECT id FROM activities WHERE id = ? AND user_id = ?",
        (activity_id, user_id),
    ).fetchone()
    shoe = conn.execute(
        "SELECT id FROM user_shoes WHERE id = ? AND user_id = ?",
        (shoe_id, user_id),
    ).fetchone()
    if activity is None or shoe is None:
        raise KeyError("activity or shoe not found")

    now = _now()
    with conn:
        conn.execute(
            "INSERT INTO shoe_assignments "
            "(activity_id, user_shoe_id, method, confidence, created_at, updated_at) "
            "VALUES (?, ?, 'manual', 1.0, ?, ?) "
            "ON CONFLICT(activity_id) DO UPDATE SET "
            "user_shoe_id = excluded.user_shoe_id, method = 'manual', updated_at = excluded.updated_at",
            (activity_id, shoe_id, now, now),
        )
    recompute_mileage(conn, user_id)
    return {"activity_id": activity_id, "user_shoe_id": shoe_id, "method": "manual"}


def list_unassigned(
    conn: sqlite3.Connection, user_id: str, limit: int = 20
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT a.id, a.started_at, a.name, a.distance_m, a.avg_pace_s_per_km "
        "FROM activities a "
        "LEFT JOIN shoe_assignments s ON s.activity_id = a.id "
        "WHERE a.user_id = ? AND s.activity_id IS NULL "
        "ORDER BY a.started_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]
