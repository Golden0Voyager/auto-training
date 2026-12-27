from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .garmin_source import GarminSource, SyncAuthError

RUNNING_TYPES = {"easy", "long", "tempo", "interval", "race"}
HARD_TYPES = {"tempo", "interval", "race"}
NON_RUNNING_TYPES = {"strength", "cross"}
SCHEDULED_SOURCE = "garmin_scheduled"
ACTIVE_SOURCE = "garmin_active"
SCHEDULED_PLAN_EXTERNAL_ID = "scheduled"
SCHEDULED_PLAN_NAME = "Garmin 课表"
DEFAULT_ACTIVE_PLAN_NAME = "Garmin 训练计划"
SOURCE_PRIORITY = {
    "garmin_active": 0,
    "garmin_scheduled": 1,
    "upload": 2,
    "manual": 3,
    "generated_today": 4,
    "generated_week": 5,
    "generated_race": 6,
}
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
DISTANCE_KEYS = ("estimatedDistanceInMeters", "distanceInMeters")
DURATION_KEYS = ("estimatedDurationInSecs", "durationInSecs", "durationSeconds")
SPEED_KEYS = ("avgTrainingSpeed", "averageSpeed")


@dataclass
class PlanSyncResult:
    plan_id: str | None = None
    sessions: int = 0
    running_sessions: int = 0
    strength_sessions: int = 0
    active_plan_found: bool = False
    errors: list[str] = field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _positive(value: Any) -> float | None:
    number = _number(value)
    return number if number is not None and number > 0 else None


def _date_str(value: Any) -> str | None:
    if not value:
        return None
    match = DATE_RE.match(str(value).strip())
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(1)).isoformat()
    except ValueError:
        return None


def _pick(sources: list[dict], *keys: str) -> Any:
    for key in keys:
        for source in sources:
            if not isinstance(source, dict):
                continue
            value = source.get(key)
            if value is None or value == "" or isinstance(value, (dict, list)):
                continue
            return value
    return None


def _sport_key(sources: list[dict]) -> str | None:
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in ("sportType", "activityType", "sportTypeDTO"):
            nested = _as_dict(source.get(key))
            value = nested.get("sportTypeKey") or nested.get("typeKey")
            if value:
                return str(value)
        value = source.get("sportTypeKey")
        if value:
            return str(value)
    return None


def _session_type(sport_key: str, name: str | None) -> str:
    key = sport_key.lower()
    if "strength" in key:
        return "strength"
    if key == "run" or "running" in key:
        title = name or ""
        if "间歇" in title:
            return "interval"
        if "节奏" in title:
            return "tempo"
        if "长" in title:
            return "long"
        return "easy"
    return "cross"


def _intensity(session_type: str) -> str:
    if session_type == "long":
        return "moderate"
    if session_type in HARD_TYPES:
        return "hard"
    if session_type in NON_RUNNING_TYPES:
        return "moderate"
    return "easy"


def _format_pace(seconds: float | None) -> str | None:
    if seconds is None or seconds <= 0:
        return None
    total = int(round(seconds))
    return f"{total // 60}:{total % 60:02d}"


def _build_session(
    date_value: Any, sources: list[dict], external_id: Any = None
) -> dict:
    date_text = _date_str(date_value)
    if not date_text:
        raise ValueError("workout is missing a valid date")

    sport_key = _sport_key(sources)
    if not sport_key:
        raise ValueError("workout is missing sportType")

    name = _pick(sources, "workoutName", "name", "title")
    name_text = str(name) if name else None
    session_type = _session_type(sport_key, name_text)

    distance_m = _positive(_pick(sources, *DISTANCE_KEYS))
    duration_s = _positive(_pick(sources, *DURATION_KEYS))
    speed = _positive(_pick(sources, *SPEED_KEYS))
    pace_s = 1000 / speed if speed else None
    if pace_s is None and distance_m and duration_s:
        pace_s = duration_s / (distance_m / 1000)

    notes = _pick(sources, "description", "notes")
    if external_id is None:
        external_id = _pick(
            sources,
            "workoutScheduleId",
            "scheduledWorkoutId",
            "taskId",
            "workoutId",
            "id",
        )
    if external_id is None:
        external_id = f"{date_text}:{name_text or session_type}"

    return {
        "external_id": str(external_id),
        "date": date_text,
        "day_of_week": date.fromisoformat(date_text).isoweekday(),
        "name": name_text,
        "session_type": session_type,
        "distance_km": round(distance_m / 1000, 2) if distance_m else None,
        "duration_min": round(duration_s / 60, 1) if duration_s else None,
        "target_pace": _format_pace(pace_s),
        "intensity": _intensity(session_type),
        "notes": str(notes) if notes else None,
    }


def _unique_sources(*values: Any) -> list[dict]:
    sources: list[dict] = []
    for value in values:
        if not isinstance(value, dict):
            continue
        if all(value is not source for source in sources):
            sources.append(value)
    return sources


def normalize_scheduled_workout(item: dict, detail: dict | None = None) -> dict:
    item = _as_dict(item)
    workout = _as_dict(item.get("workout")) or item
    sources = [workout, item]
    if detail:
        detail_data = _as_dict(detail)
        detail_workout = _as_dict(detail_data.get("workout")) or detail_data
        sources.extend(_unique_sources(detail_workout, detail_data))

    date_value = _pick(
        sources, "calendarDate", "date", "scheduledDate", "startDate"
    )
    external_id = _pick(
        sources, "workoutScheduleId", "scheduledWorkoutId", "id"
    )
    return _build_session(date_value, sources, external_id)


def _plan_list(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    data = _as_dict(payload)
    for key in ("trainingPlanList", "planList"):
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _task_list(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    data = _as_dict(payload)
    for key in ("taskList", "trainingPlanTaskList"):
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _normalize_task(task: dict) -> dict:
    workout = _as_dict(task.get("workout")) or _as_dict(task.get("workoutDTO"))
    sources = _unique_sources(workout, task)
    date_value = _pick(
        sources, "taskDate", "calendarDate", "date", "scheduledDate", "startDate"
    )
    external_id = _pick(
        [task], "taskId", "scheduledWorkoutId", "workoutScheduleId", "workoutId", "id"
    )
    if external_id is None and workout:
        external_id = _pick([workout], "workoutId", "id")
    return _build_session(date_value, sources, external_id)


def _dedupe_external_ids(sessions: list[dict]) -> list[dict]:
    seen: dict[str, int] = {}
    for session in sessions:
        external_id = session["external_id"]
        count = seen.get(external_id, 0) + 1
        seen[external_id] = count
        if count > 1:
            session["external_id"] = f"{external_id}#{count}"
    return sessions


def _parse_active_plan_payload(
    source: GarminSource, plan: dict
) -> tuple[dict, list[dict], int]:
    external_id = _pick([plan], "trainingPlanId", "planId", "id")
    if external_id is None:
        raise ValueError("active plan is missing an id")

    tasks: list[dict] = []
    fetch_error: Exception | None = None
    fetcher = getattr(source, "fetch_training_plan_tasks", None)
    if callable(fetcher):
        try:
            tasks = _task_list(fetcher(str(external_id)))
        except SyncAuthError:
            raise
        except Exception as exc:
            fetch_error = exc
    if not tasks:
        tasks = _task_list(
            plan.get("trainingPlanTaskList") or plan.get("taskList")
        )
    if not tasks:
        if fetch_error is not None:
            raise ValueError(f"tasks unavailable ({fetch_error})")
        raise ValueError(f"active plan {external_id} has no tasks")

    sessions: list[dict] = []
    skipped = 0
    for task in tasks:
        try:
            sessions.append(_normalize_task(task))
        except ValueError:
            skipped += 1
    if not sessions:
        raise ValueError(f"active plan {external_id} tasks could not be parsed")

    payload = {
        "external_id": str(external_id),
        "name": str(
            _pick([plan], "trainingPlanName", "planName", "name")
            or DEFAULT_ACTIVE_PLAN_NAME
        ),
        "start_date": _date_str(
            _pick([plan], "startDate", "planStartDate")
        ),
        "end_date": _date_str(_pick([plan], "endDate", "planEndDate")),
        "current_week": _number(_pick([plan], "currentWeek", "week")),
        "raw": plan,
    }
    return payload, _dedupe_external_ids(sessions), skipped


def _normalize_scheduled_items(
    source: GarminSource, items: list, errors: list[str]
) -> list[dict]:
    sessions: list[dict] = []
    for index, item in enumerate(_as_list(items), start=1):
        if not isinstance(item, dict):
            errors.append(f"scheduled workout {index}: malformed item")
            continue
        try:
            session = normalize_scheduled_workout(item)
        except ValueError as exc:
            errors.append(f"scheduled workout {index}: {exc}")
            continue

        if session["distance_km"] is None and session["session_type"] != "strength":
            scheduled_id = _pick(
                [_as_dict(item.get("workout")), item],
                "workoutScheduleId",
                "scheduledWorkoutId",
                "id",
            )
            if scheduled_id is not None and str(scheduled_id).isdigit():
                detail = None
                try:
                    detail = source.fetch_scheduled_workout_detail(
                        str(scheduled_id)
                    )
                except SyncAuthError:
                    raise
                except Exception as exc:
                    errors.append(
                        f"scheduled workout {scheduled_id}: detail {exc}"
                    )
                if detail:
                    try:
                        session = normalize_scheduled_workout(item, detail)
                    except ValueError as exc:
                        errors.append(
                            f"scheduled workout {scheduled_id}: detail {exc}"
                        )
        sessions.append(session)

    return _dedupe_external_ids(sessions)


def _upsert_plan(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id_hint: str,
    source: str,
    external_id: str,
    name: str,
    start_date: str | None,
    end_date: str | None,
    current_week: int | None,
    raw_json: str | None,
    status: str,
    now: str,
) -> str:
    existing = conn.execute(
        "SELECT id FROM training_plans WHERE user_id = ? AND source = ? AND external_id = ?",
        (user_id, source, external_id),
    ).fetchone()
    if existing:
        plan_id = existing["id"]
        conn.execute(
            """
            UPDATE training_plans SET
              name = ?, start_date = ?, end_date = ?, current_week = ?,
              status = ?, read_only = 1, raw_json = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                name,
                start_date,
                end_date,
                current_week,
                status,
                raw_json,
                now,
                plan_id,
                user_id,
            ),
        )
        return plan_id

    conn.execute(
        """
        INSERT INTO training_plans (
          id, user_id, source, name, start_date, end_date, current_week,
          status, external_id, read_only, raw_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
        """,
        (
            plan_id_hint,
            user_id,
            source,
            name,
            start_date,
            end_date,
            current_week,
            status,
            external_id,
            raw_json,
            now,
            now,
        ),
    )
    return plan_id_hint


def _distance_matches(old_km: float | None, new_km: float | None) -> bool:
    if old_km is None or new_km is None:
        return True
    return abs(old_km - new_km) <= max(0.2 * new_km, 2.0)


def _same_planned_session(row: sqlite3.Row, session: dict) -> bool:
    if row["date"] != session["date"]:
        return False
    if row["session_type"] != session["session_type"]:
        return False
    return _distance_matches(_number(row["distance_km"]), session["distance_km"])


def _relink_completed(
    rows: list[sqlite3.Row], session: dict, used: set[int]
) -> int | None:
    candidates: list[tuple[float, sqlite3.Row]] = []
    for row in rows:
        activity_id = row["completed_activity_id"]
        if activity_id is None or activity_id in used:
            continue
        if not _same_planned_session(row, session):
            continue
        old_km = _number(row["distance_km"])
        new_km = session["distance_km"]
        difference = (
            abs(old_km - new_km)
            if old_km is not None and new_km is not None
            else 0.0
        )
        candidates.append((difference, row))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], str(item[1]["external_id"] or "")))
    return candidates[0][1]["completed_activity_id"]


def _replace_plan_sessions(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id: str,
    source: str,
    sessions: list[dict],
    now: str,
) -> None:
    existing = conn.execute(
        "SELECT * FROM plan_sessions WHERE plan_id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchall()
    by_external_id: dict[str, sqlite3.Row] = {}
    for row in existing:
        if row["external_id"]:
            by_external_id.setdefault(row["external_id"], row)

    new_external_ids = {session["external_id"] for session in sessions}
    stale = [
        row
        for row in existing
        if row["external_id"] not in new_external_ids
    ]
    if stale:
        conn.executemany(
            "DELETE FROM plan_sessions WHERE id = ? AND user_id = ?",
            [(row["id"], user_id) for row in stale],
        )

    used: set[int] = set()
    for session in sessions:
        completed = None
        previous = by_external_id.get(session["external_id"])
        if (
            previous is not None
            and previous["completed_activity_id"] is not None
            and _same_planned_session(previous, session)
        ):
            completed = previous["completed_activity_id"]
        if completed is not None and completed in used:
            completed = None
        if completed is None:
            completed = _relink_completed(stale, session, used)
        if completed is not None:
            used.add(completed)

        conn.execute(
            """
            INSERT INTO plan_sessions (
              id, plan_id, user_id, week_index, day_of_week, date,
              session_type, distance_km, duration_min, target_pace, intensity,
              notes, source, external_id, confirmed, completed_activity_id,
              created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              week_index = excluded.week_index,
              day_of_week = excluded.day_of_week,
              date = excluded.date,
              session_type = excluded.session_type,
              distance_km = excluded.distance_km,
              duration_min = excluded.duration_min,
              target_pace = excluded.target_pace,
              intensity = excluded.intensity,
              notes = excluded.notes,
              source = excluded.source,
              external_id = excluded.external_id,
              completed_activity_id = excluded.completed_activity_id,
              updated_at = excluded.updated_at
            """,
            (
                f"{plan_id}:{session['external_id']}",
                plan_id,
                user_id,
                session["week_index"],
                session["day_of_week"],
                session["date"],
                session["session_type"],
                session["distance_km"],
                session["duration_min"],
                session["target_pace"],
                session["intensity"],
                session["notes"],
                source,
                session["external_id"],
                completed,
                now,
                now,
            ),
        )


def _apply_weeks(sessions: list[dict], start_date: str | None) -> None:
    if not sessions:
        return
    start = _date_str(start_date) or min(
        session["date"] for session in sessions
    )
    start_day = date.fromisoformat(start)
    for session in sessions:
        delta = (date.fromisoformat(session["date"]) - start_day).days
        session["week_index"] = max(1, delta // 7 + 1)


def _current_week(start_date: str | None, explicit: float | None) -> int:
    if explicit is not None and explicit > 0:
        return max(1, int(explicit))
    start = _date_str(start_date)
    if start:
        delta = (date.today() - date.fromisoformat(start)).days
        return max(1, delta // 7 + 1)
    return 1


def _counts(sessions: list[dict]) -> tuple[int, int]:
    running = sum(
        1 for session in sessions if session["session_type"] in RUNNING_TYPES
    )
    strength = sum(
        1 for session in sessions if session["session_type"] == "strength"
    )
    return running, strength


def _complete_stale_plans(
    conn: sqlite3.Connection,
    user_id: str,
    source: str,
    keep_id: str | None = None,
) -> None:
    params: list[Any] = [_now(), user_id, source]
    sql = (
        "UPDATE training_plans SET status = 'completed', updated_at = ? "
        "WHERE user_id = ? AND source = ? AND status = 'active'"
    )
    if keep_id:
        sql += " AND id != ?"
        params.append(keep_id)
    conn.execute(sql, params)


def _write_active_plan(
    conn: sqlite3.Connection,
    user_id: str,
    payload: dict,
    sessions: list[dict],
    errors: list[str],
) -> PlanSyncResult:
    start_date = payload["start_date"] or min(
        session["date"] for session in sessions
    )
    end_date = payload["end_date"] or max(
        session["date"] for session in sessions
    )
    current_week = _current_week(payload["start_date"], payload["current_week"])
    _apply_weeks(sessions, start_date)
    now = _now()
    raw_json = json.dumps(payload["raw"], ensure_ascii=False, default=str)
    plan_id_hint = f"garmin_active:{user_id}:{payload['external_id']}"

    with conn:
        plan_id = _upsert_plan(
            conn,
            user_id,
            plan_id_hint,
            ACTIVE_SOURCE,
            payload["external_id"],
            payload["name"],
            start_date,
            end_date,
            current_week,
            raw_json,
            "active",
            now,
        )
        _replace_plan_sessions(
            conn, user_id, plan_id, ACTIVE_SOURCE, sessions, now
        )
        _complete_stale_plans(conn, user_id, ACTIVE_SOURCE, keep_id=plan_id)
        _complete_stale_plans(conn, user_id, SCHEDULED_SOURCE)

    running, strength = _counts(sessions)
    return PlanSyncResult(
        plan_id=plan_id,
        sessions=len(sessions),
        running_sessions=running,
        strength_sessions=strength,
        active_plan_found=True,
        errors=errors,
    )


def _write_scheduled_plan(
    conn: sqlite3.Connection,
    user_id: str,
    sessions: list[dict],
    raw_items: list,
    errors: list[str],
) -> PlanSyncResult:
    start_date = min(session["date"] for session in sessions)
    end_date = max(session["date"] for session in sessions)
    _apply_weeks(sessions, start_date)
    now = _now()
    raw_json = json.dumps(raw_items, ensure_ascii=False, default=str)
    plan_id_hint = f"garmin_scheduled:{user_id}"

    with conn:
        active_plan = conn.execute(
            "SELECT 1 FROM training_plans "
            "WHERE user_id = ? AND source = ? AND status = 'active' LIMIT 1",
            (user_id, ACTIVE_SOURCE),
        ).fetchone()
        status = "archived" if active_plan else "active"
        plan_id = _upsert_plan(
            conn,
            user_id,
            plan_id_hint,
            SCHEDULED_SOURCE,
            SCHEDULED_PLAN_EXTERNAL_ID,
            SCHEDULED_PLAN_NAME,
            start_date,
            end_date,
            1,
            raw_json,
            status,
            now,
        )
        _replace_plan_sessions(
            conn, user_id, plan_id, SCHEDULED_SOURCE, sessions, now
        )
        _complete_stale_plans(conn, user_id, SCHEDULED_SOURCE, keep_id=plan_id)

    running, strength = _counts(sessions)
    return PlanSyncResult(
        plan_id=plan_id,
        sessions=len(sessions),
        running_sessions=running,
        strength_sessions=strength,
        active_plan_found=False,
        errors=errors,
    )


def sync_garmin_plans(
    conn: sqlite3.Connection, user_id: str, source: GarminSource
) -> PlanSyncResult:
    errors: list[str] = []
    today = date.today()
    today_str = today.isoformat()

    plans: list[dict] = []
    active_fetch_ok = False
    try:
        plans = _plan_list(source.fetch_active_plans(today_str))
        active_fetch_ok = True
    except SyncAuthError:
        raise
    except Exception as exc:
        errors.append(f"active plan: {exc}")

    active_parse_failed = False
    if plans:
        try:
            payload, sessions, skipped = _parse_active_plan_payload(
                source, plans[0]
            )
        except SyncAuthError:
            raise
        except Exception as exc:
            active_parse_failed = True
            errors.append(f"active plan: {exc}")
        else:
            if skipped:
                errors.append(
                    f"active plan: skipped {skipped} incomplete task(s)"
                )
            return _write_active_plan(conn, user_id, payload, sessions, errors)
    elif active_fetch_ok:
        with conn:
            _complete_stale_plans(conn, user_id, ACTIVE_SOURCE)

    scheduled_start = today
    scheduled_end = today + timedelta(days=28)
    items: list = []
    scheduled_fetch_ok = False
    try:
        items = _as_list(
            source.fetch_scheduled_workouts(
                scheduled_start.isoformat(), scheduled_end.isoformat()
            )
        )
        scheduled_fetch_ok = True
    except SyncAuthError:
        raise
    except Exception as exc:
        errors.append(f"scheduled workouts: {exc}")

    if active_parse_failed:
        with conn:
            _complete_stale_plans(conn, user_id, ACTIVE_SOURCE)

    sessions = _normalize_scheduled_items(source, items, errors)
    if not sessions:
        if scheduled_fetch_ok:
            with conn:
                _complete_stale_plans(conn, user_id, SCHEDULED_SOURCE)
        return PlanSyncResult(active_plan_found=False, errors=errors)

    return _write_scheduled_plan(conn, user_id, sessions, items, errors)


def get_active_plan(conn: sqlite3.Connection, user_id: str) -> dict | None:
    rows = conn.execute(
        "SELECT * FROM training_plans WHERE user_id = ? AND status = 'active'",
        (user_id,),
    ).fetchall()
    if not rows:
        return None

    ordered = sorted(
        rows,
        key=lambda row: (
            SOURCE_PRIORITY.get(row["source"], 99),
            row["created_at"] or "",
            row["id"],
        ),
    )
    plan = ordered[0]
    sessions = conn.execute(
        """
        SELECT * FROM plan_sessions
        WHERE plan_id = ? AND user_id = ?
        ORDER BY date IS NULL, date, week_index, day_of_week, external_id
        """,
        (plan["id"], user_id),
    ).fetchall()

    data = dict(plan)
    data["read_only"] = bool(data["read_only"])
    data["sessions"] = [
        {**dict(row), "confirmed": bool(row["confirmed"])} for row in sessions
    ]
    return data
