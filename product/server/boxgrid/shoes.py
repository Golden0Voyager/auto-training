from __future__ import annotations

import math
import sqlite3
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .shoe_catalog import match_model, models_by_id

NON_RUNNING_KEYWORDS = ("羽毛球", "登山", "徒步", "训练鞋", "篮球", "足球", "网球", "靴")
UPDATABLE_FIELDS = {
    "nickname",
    "model_id",
    "purchase_date",
    "initial_km",
    "life_km",
    "status",
    "rating",
    "notes",
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def import_gear(conn: sqlite3.Connection, user_id: str) -> int:
    rows = conn.execute(
        "SELECT * FROM gear_items "
        "WHERE user_id = ? AND source = 'garmin' AND LOWER(COALESCE(type, '')) LIKE '%shoe%'",
        (user_id,),
    ).fetchall()

    count = 0
    now = _now()
    with conn:
        for row in rows:
            external_id = row["external_id"]
            name = row["name"] or ""
            if any(keyword in name for keyword in NON_RUNNING_KEYWORDS):
                continue
            shoe_id = f"shoe_{external_id}"
            life_km = row["max_distance_km"]
            status = "retired" if row["retired"] else "active"
            existing = conn.execute(
                "SELECT id FROM user_shoes WHERE id = ?", (shoe_id,)
            ).fetchone()

            if existing:
                conn.execute(
                    "UPDATE user_shoes SET "
                    "gear_id = ?, provider_km = COALESCE(?, provider_km), "
                    "nickname = CASE WHEN nickname_manual THEN nickname ELSE ? END, "
                    "life_km = CASE WHEN life_km_manual THEN life_km ELSE ? END, "
                    "status = CASE WHEN status_manual THEN status ELSE ? END, "
                    "updated_at = ? WHERE id = ?",
                    (
                        row["id"],
                        row["distance_km"],
                        row["name"],
                        life_km,
                        status,
                        now,
                        shoe_id,
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO user_shoes ("
                    "id, user_id, gear_id, nickname, initial_km, provider_km, computed_km, "
                    "life_km, status, rating, created_at, updated_at"
                    ") VALUES (?, ?, ?, ?, 0, ?, 0, ?, ?, 3, ?, ?)",
                    (
                        shoe_id,
                        user_id,
                        row["id"],
                        row["name"],
                        row["distance_km"],
                        life_km,
                        status,
                        now,
                        now,
                    ),
                )
            count += 1

        for keyword in NON_RUNNING_KEYWORDS:
            conn.execute(
                "UPDATE user_shoes SET status = 'retired', updated_at = ? "
                "WHERE user_id = ? AND status != 'retired' AND nickname LIKE ?",
                (now, user_id, f"%{keyword}%"),
            )
    backfill_model_links(conn, user_id)
    return count


def backfill_model_links(
    conn: sqlite3.Connection, user_id: str | None = None
) -> int:
    sql = "SELECT id, nickname FROM user_shoes WHERE model_id IS NULL AND model_id_manual = 0"
    params: list[str] = []
    if user_id is not None:
        sql += " AND user_id = ?"
        params.append(user_id)
    linked = 0
    with conn:
        for row in conn.execute(sql, params).fetchall():
            nickname = row["nickname"] or ""
            if not nickname.strip():
                continue
            result = match_model(conn, brand="", name=nickname)
            if (
                result["status"] == "matched"
                and result["confidence"] in {"exact", "alias"}
                and result["model"].get("confidence") in {"high", "medium"}
            ):
                cursor = conn.execute(
                    "UPDATE user_shoes SET model_id = ?, updated_at = ? "
                    "WHERE id = ? AND model_id IS NULL AND model_id_manual = 0",
                    (result["model"]["id"], _now(), row["id"]),
                )
                if cursor.rowcount:
                    linked += 1
    return linked


def recompute_mileage(conn: sqlite3.Connection, user_id: str) -> None:
    shoes = conn.execute(
        "SELECT id, initial_km FROM user_shoes WHERE user_id = ?", (user_id,)
    ).fetchall()

    with conn:
        for shoe in shoes:
            row = conn.execute(
                "SELECT COALESCE(SUM(a.distance_m), 0) AS distance_m "
                "FROM activities a JOIN shoe_assignments s ON s.activity_id = a.id "
                "WHERE s.user_shoe_id = ? AND a.user_id = ?",
                (shoe["id"], user_id),
            ).fetchone()
            computed_km = (shoe["initial_km"] or 0) + (row["distance_m"] or 0) / 1000
            conn.execute(
                "UPDATE user_shoes SET computed_km = ? WHERE id = ?",
                (computed_km, shoe["id"]),
            )


def _to_dict(row: sqlite3.Row) -> dict[str, Any]:
    shoe = dict(row)
    provider_km = shoe.get("provider_km")
    computed_km = round(shoe.get("computed_km") or 0.0, 1)
    life_km = shoe.get("life_km")
    display_km = provider_km if provider_km is not None else computed_km
    delta = (computed_km - provider_km) if provider_km is not None else None
    shoe["display_km"] = round(display_km, 1)
    shoe["remaining_km"] = (
        round(max(0.0, life_km - display_km), 1) if life_km is not None else None
    )
    shoe["mileage_delta_km"] = round(delta, 1) if delta is not None else None
    shoe["mileage_conflict"] = False
    return shoe


def _rejected_match(
    conn: sqlite3.Connection, shoe: dict[str, Any]
) -> dict[str, Any] | None:
    if shoe.get("model_id") or shoe.get("model_id_manual"):
        return None
    nickname = (shoe.get("nickname") or "").strip()
    if not nickname:
        return None
    result = match_model(conn, brand="", name=nickname)
    if result["status"] != "matched" or result["confidence"] not in {"exact", "alias"}:
        return None
    model = result.get("model")
    if not model or model.get("confidence") in {"high", "medium"}:
        return None
    reasons = [str(reason) for reason in (model.get("exclusion_reasons") or []) if reason]
    return {
        "model_id": model["id"],
        "match_confidence": result["confidence"],
        "model_confidence": model.get("confidence"),
        "recommendable": False,
        "exclusion_reasons": reasons or ["型号置信度低"],
    }


def _with_models(
    conn: sqlite3.Connection, shoes: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    models = models_by_id(conn, [shoe["model_id"] for shoe in shoes])
    for shoe in shoes:
        shoe["model"] = models.get(shoe["model_id"]) if shoe["model_id"] else None
        shoe["rejected_match"] = _rejected_match(conn, shoe)
    return shoes


def list_shoes(conn: sqlite3.Connection, user_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM user_shoes WHERE user_id = ? ORDER BY status = 'retired', nickname",
        (user_id,),
    ).fetchall()
    return _with_models(conn, [_to_dict(row) for row in rows])


def create_shoe(
    conn: sqlite3.Connection,
    user_id: str,
    model_id: str,
    *,
    nickname: str | None = None,
    size: str | None = None,
    initial_km: float = 0,
    purchase_date: str | None = None,
) -> dict[str, Any]:
    model = models_by_id(conn, [model_id]).get(model_id)
    if model is None or model.get("retired"):
        raise KeyError(model_id)
    spec = model["spec"]
    shoe_id = f"shoe_manual_{uuid4().hex}"
    now = _now()
    life_km = spec.get("effectiveLifeKm") or spec.get("lifeKm")
    with conn:
        conn.execute(
            "INSERT INTO user_shoes ("
            "id, user_id, nickname, model_id, model_id_manual, size, purchase_date, "
            "initial_km, provider_km, computed_km, life_km, status, rating, "
            "created_at, updated_at"
            ") VALUES (?, ?, ?, ?, 1, ?, ?, ?, NULL, ?, ?, 'active', 3, ?, ?)",
            (
                shoe_id,
                user_id,
                nickname or spec.get("name") or model_id,
                model_id,
                size,
                purchase_date,
                initial_km,
                initial_km,
                life_km,
                now,
                now,
            ),
        )
    row = conn.execute("SELECT * FROM user_shoes WHERE id = ?", (shoe_id,)).fetchone()
    shoe = _to_dict(row)
    shoe["model"] = model
    return shoe


def update_shoe(
    conn: sqlite3.Connection, user_id: str, shoe_id: str, fields: dict[str, Any]
) -> dict[str, Any]:
    updates = {key: value for key, value in fields.items() if key in UPDATABLE_FIELDS}
    if "life_km" in updates:
        value = updates["life_km"]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
        ):
            raise ValueError("寿命必须为大于 0 的有限数值")
    if "model_id" in updates:
        model = models_by_id(conn, [str(updates["model_id"])]).get(
            str(updates["model_id"])
        )
        if model is None or model.get("retired"):
            raise KeyError(updates["model_id"])
    if updates:
        assignments = ", ".join(f"{key} = ?" for key in updates)
        manual_flags = []
        if "nickname" in updates:
            manual_flags.append("nickname_manual = 1")
        if "life_km" in updates:
            manual_flags.append("life_km_manual = 1")
        if "status" in updates:
            manual_flags.append("status_manual = 1")
        if "model_id" in updates:
            manual_flags.append("model_id_manual = 1")
        if manual_flags:
            assignments += ", " + ", ".join(manual_flags)
        conn.execute(
            f"UPDATE user_shoes SET {assignments}, updated_at = ? WHERE id = ? AND user_id = ?",
            (*updates.values(), _now(), shoe_id, user_id),
        )
        conn.commit()

    row = conn.execute(
        "SELECT * FROM user_shoes WHERE id = ? AND user_id = ?", (shoe_id, user_id)
    ).fetchone()
    if row is None:
        raise KeyError(shoe_id)
    shoe = _to_dict(row)
    models = models_by_id(conn, [shoe["model_id"]]) if shoe["model_id"] else {}
    shoe["model"] = models.get(shoe["model_id"])
    shoe["rejected_match"] = _rejected_match(conn, shoe)
    return shoe
