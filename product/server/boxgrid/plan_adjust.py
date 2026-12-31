from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import today as today_service
from .plan_match import RUNNING_TYPES, match_plan_activities
from .plans import SESSION_FIELDS, _copy_plan_rows, get_plan
from .profile_service import load_profile, save_profile

STRATEGIES = ("conservative", "catch_up")
QUALITY_CATCH_UP_TYPES = {"tempo", "interval", "long"}
HARD_RUN_TYPES = {"tempo", "interval", "race"}
EDITABLE_KEYS = (
    "session_type",
    "distance_km",
    "duration_min",
    "target_pace",
    "intensity",
    "notes",
)
COMPLETION_LOW_RATIO = 0.70
VOLUME_SURGE_RATIO = 1.30
CONSERVATIVE_LOW_SCALE = 0.70
CONSERVATIVE_SURGE_SCALE = 0.90
MIN_RUN_DISTANCE_KM = 2.0
MAX_CATCH_UP = 1
CATCH_UP_VOLUME_CAP_RATIO = 1.05
DEFAULT_SESSION_NOTES = {
    "easy": "轻松跑",
    "long": "长距离",
    "tempo": "乳酸阈值",
    "interval": "间歇",
    "rest": "休息",
    "strength": "力量训练",
}
DEFAULT_NOTES_VALUES = frozenset(DEFAULT_SESSION_NOTES.values()) | {
    "节奏跑",
    "马拉松配速节奏",
    "比赛日",
}
PACE_KEY_BY_TYPE = {"easy": "E", "long": "E", "tempo": "T", "interval": "I"}
INTENSITY_BY_TYPE = {
    "easy": "easy",
    "long": "moderate",
    "tempo": "hard",
    "interval": "hard",
    "rest": "easy",
}


class FingerprintMismatchError(Exception):
    """Raised when plan or completion state changed since preview."""


def _as_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _zone(profile: dict) -> tzinfo:
    name = profile.get("timezone") if isinstance(profile, dict) else None
    if not isinstance(name, str) or not name:
        name = "Asia/Shanghai"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Shanghai")


def _local_date(value: Any, tz: tzinfo) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone(tz).date()
    return parsed.date()


def _fmt_pace(seconds: Any) -> str | None:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    total = int(round(seconds))
    if total <= 0:
        return None
    return f"{total // 60}:{total % 60:02d}"


def _pace_band(paces: Any, key: str) -> str | None:
    band = paces.get(key) if isinstance(paces, dict) else None
    if not isinstance(band, dict):
        return None
    fast = _fmt_pace(band.get("fast"))
    slow = _fmt_pace(band.get("slow"))
    if fast is None or slow is None:
        return None
    return f"{fast}-{slow}"


def load_snapshot(conn: sqlite3.Connection, user_id: str, plan_id: str, today: date) -> dict[str, Any]:
    """Read snapshot via pure SELECT queries. Never writes or commits."""
    plan_row = conn.execute(
        "SELECT * FROM training_plans WHERE id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchone()
    if plan_row is None:
        raise KeyError(plan_id)

    profile = load_profile(conn, user_id)
    tz = _zone(profile)
    past_start = today - timedelta(days=7)
    past_end = today - timedelta(days=1)
    baseline_start = today - timedelta(days=27)

    session_rows = conn.execute(
        "SELECT * FROM plan_sessions WHERE plan_id = ? AND user_id = ? "
        "ORDER BY date IS NULL, date, week_index, day_of_week, external_id, id",
        (plan_id, user_id),
    ).fetchall()
    sessions: list[dict[str, Any]] = []
    for row in session_rows:
        item = {field: row[field] for field in SESSION_FIELDS}
        item["confirmed"] = bool(item["confirmed"])
        sessions.append(item)

    act_rows = conn.execute(
        "SELECT id, started_at, distance_m FROM activities "
        "WHERE user_id = ? AND sport = 'run' "
        "ORDER BY started_at DESC, id DESC LIMIT 2000",
        (user_id,),
    ).fetchall()
    past_activities: list[dict[str, Any]] = []
    baseline_m = 0.0
    for row in act_rows:
        local_day = _local_date(row["started_at"], tz)
        if local_day is None:
            continue
        raw_m = row["distance_m"]
        dist_m = float(raw_m) if isinstance(raw_m, (int, float)) and not isinstance(raw_m, bool) else 0.0
        if baseline_start <= local_day <= today:
            baseline_m += dist_m
        if past_start <= local_day <= past_end:
            past_activities.append(
                {
                    "id": row["id"],
                    "started_at": row["started_at"] or "",
                    "distance_m": row["distance_m"],
                    "local_date": local_day.isoformat(),
                }
            )
    past_activities.sort(key=lambda item: item["id"])

    baseline_weekly_km: float | None = None
    if baseline_m > 0:
        baseline_weekly_km = round(baseline_m / 1000.0 / 4.0, 1)
    else:
        level = profile.get("level") if isinstance(profile, dict) else None
        weekly = level.get("weekly_km") if isinstance(level, dict) else None
        if isinstance(weekly, (int, float)) and not isinstance(weekly, bool) and weekly > 0:
            baseline_weekly_km = round(float(weekly), 1)

    classifications: dict[str, dict[str, Any]] = {}
    act_ids = [a["id"] for a in past_activities]
    if act_ids:
        placeholders = ",".join("?" for _ in act_ids)
        cls_rows = conn.execute(
            f"SELECT activity_id, run_type, intensity, source "
            f"FROM activity_classifications WHERE activity_id IN ({placeholders})",
            act_ids,
        ).fetchall()
        for row in cls_rows:
            classifications[str(row["activity_id"])] = {
                "run_type": row["run_type"],
                "intensity": row["intensity"],
                "source": row["source"],
            }

    paces = profile.get("paces") if isinstance(profile, dict) else None
    return {
        "plan": {
            "id": plan_row["id"],
            "name": plan_row["name"],
            "source": plan_row["source"],
            "status": plan_row["status"],
            "read_only": bool(plan_row["read_only"]),
            "race_date": plan_row["race_date"],
            "updated_at": plan_row["updated_at"],
        },
        "sessions": sessions,
        "past_activities": past_activities,
        "classifications": classifications,
        "paces": dict(paces) if isinstance(paces, dict) else {},
        "baseline_weekly_km": baseline_weekly_km,
        "today": today.isoformat(),
        "current_plan_id": (
            profile.get("current_plan_id") if isinstance(profile.get("current_plan_id"), str) else None
        ),
    }


def compute_fingerprint(snapshot: dict[str, Any]) -> str:
    canonical = {
        "plan": snapshot["plan"],
        "sessions": sorted(snapshot["sessions"], key=lambda s: str(s["id"])),
        "past_activities": sorted(snapshot["past_activities"], key=lambda a: int(a["id"])),
        "classifications": snapshot["classifications"],
        "paces": snapshot["paces"],
        "baseline_weekly_km": snapshot["baseline_weekly_km"],
        "today": snapshot.get("today"),
        "current_plan_id": snapshot.get("current_plan_id"),
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _stype(item: dict) -> str:
    value = item.get("session_type") or item.get("type")
    return value.strip().lower() if isinstance(value, str) else ""


def _is_hard(item: dict) -> bool:
    return _stype(item) in HARD_RUN_TYPES or item.get("intensity") == "hard"


def _view(item: dict) -> dict[str, Any]:
    return {key: item.get(key) for key in EDITABLE_KEYS}


def _future_km(items: list[dict], start: date, end: date) -> float:
    total = 0.0
    for s in items:
        d = _as_date(s.get("date"))
        if d is None or not (start <= d <= end):
            continue
        t = _stype(s)
        if t not in RUNNING_TYPES or t == "race":
            continue
        km = s.get("distance_km")
        if isinstance(km, (int, float)) and not isinstance(km, bool):
            total += float(km)
    return total


def _notes_for_type_change(item: dict, new_type: str) -> Any:
    cur = item.get("notes")
    if cur is None or (isinstance(cur, str) and (not cur.strip() or cur.strip() in DEFAULT_NOTES_VALUES)):
        return DEFAULT_SESSION_NOTES.get(new_type, cur)
    return cur


def _record(item: dict, patch: dict[str, Any], reasons_by_id: dict[str, list[str]], reason: str) -> None:
    item.update(patch)
    bucket = reasons_by_id.setdefault(str(item["id"]), [])
    if reason not in bucket:
        bucket.append(reason)


def _downgrade_easy(item: dict, paces: Any, reasons_by_id: dict[str, list[str]], reason: str) -> None:
    new_notes = _notes_for_type_change(item, "easy")
    _record(
        item,
        {
            "session_type": "easy",
            "intensity": "easy",
            "target_pace": _pace_band(paces, "E"),
            "notes": new_notes,
        },
        reasons_by_id,
        reason,
    )


def _apply_conservative_scale(
    work: list[dict],
    strategy: str,
    start: date,
    end: date,
    ratio: float | None,
    warnings: list[str],
    reasons_by_id: dict[str, list[str]],
) -> None:
    if strategy != "conservative":
        return
    if ratio is None:
        scale = 1.0
        warnings.append("回看 7 天无计划跑量，仅按强度间隔检查未来课表")
    elif ratio < COMPLETION_LOW_RATIO:
        scale = CONSERVATIVE_LOW_SCALE
        warnings.append(f"过去 7 天计划完成率约 {ratio * 100:.0f}%，未来 7 天非比赛跑步课建议按七折保守安排")
    elif ratio > VOLUME_SURGE_RATIO:
        scale = CONSERVATIVE_SURGE_SCALE
        warnings.append("过去 7 天实际跑量明显高于计划，未来 7 天建议回收约 10% 跑量")
    else:
        scale = 1.0

    if scale == 1.0:
        return
    for item in work:
        d = _as_date(item.get("date"))
        if d is None or not (start <= d <= end):
            continue
        if item.get("completed_activity_id") is not None:
            continue
        t = _stype(item)
        if t not in RUNNING_TYPES or t == "race":
            continue
        km = item.get("distance_km")
        if not isinstance(km, (int, float)) or isinstance(km, bool):
            continue
        new_km = round(km * scale, 1)
        if new_km == round(float(km), 1):
            continue
        if new_km < MIN_RUN_DISTANCE_KM:
            new_notes = _notes_for_type_change(item, "rest")
            _record(
                item,
                {
                    "session_type": "rest",
                    "distance_km": None,
                    "duration_min": None,
                    "target_pace": None,
                    "intensity": "easy",
                    "notes": new_notes,
                },
                reasons_by_id,
                "按比例调整后距离不足 2 km，建议转为休息",
            )
        else:
            patch: dict[str, Any] = {"distance_km": new_km}
            if item.get("duration_min") is not None:
                patch["duration_min"] = None
            _record(item, patch, reasons_by_id, f"参考近期完成情况将距离调整为 {new_km:.1f} km")


def _run_guardrails(
    work: list[dict],
    snapshot: dict,
    today: date,
    start: date,
    end: date,
    paces: Any,
    reasons_by_id: dict[str, list[str]],
) -> None:
    linked_type = {
        s["completed_activity_id"]: _stype(s)
        for s in snapshot["sessions"]
        if s.get("completed_activity_id") is not None
    }
    classes = snapshot.get("classifications", {}) or {}
    y = today - timedelta(days=1)
    y_iso = y.isoformat()
    yesterday_loaded = False
    for act in snapshot.get("past_activities", []):
        if act.get("local_date") != y_iso:
            continue
        cls = classes.get(str(act["id"])) or classes.get(act["id"]) or {}
        run_type = cls.get("run_type")
        if not run_type or run_type == "unclassified":
            run_type = linked_type.get(act["id"], "")
        if run_type in {"tempo", "interval", "race", "hard", "long"} or cls.get("intensity") == "hard":
            yesterday_loaded = True
            break

    def day_items(day: date) -> list[dict]:
        return [s for s in work if _as_date(s.get("date")) == day]

    if yesterday_loaded:
        for item in day_items(today):
            if item.get("completed_activity_id") is None and _stype(item) != "race" and _is_hard(item):
                _downgrade_easy(item, paces, reasons_by_id, "昨天已有强度或长距离负荷，建议今天改为轻松跑")

    for offset in range(1, 7):
        d = today + timedelta(days=offset)
        prev = d - timedelta(days=1)
        if not (start <= d <= end):
            continue
        prev_has_hard = any(_is_hard(s) for s in day_items(prev))
        if not prev_has_hard:
            continue
        for item in day_items(d):
            if item.get("completed_activity_id") is None and _stype(item) != "race" and _is_hard(item):
                _downgrade_easy(item, paces, reasons_by_id, "连续两天高强度，建议改为轻松跑")


def _blocks_neighbor(sessions: list[dict], day: date) -> bool:
    for s in sessions:
        if _as_date(s.get("date")) != day:
            continue
        if _is_hard(s) or _stype(s) == "long":
            return True
    return False


def _apply_catch_up(
    work: list[dict],
    snapshot: dict,
    missed: list[dict],
    today: date,
    start: date,
    end: date,
    paces: Any,
    warnings: list[str],
    reasons_by_id: dict[str, list[str]],
) -> dict[str, str] | None:
    placed: dict[str, str] | None = None
    baseline = snapshot.get("baseline_weekly_km") or 0.0
    orig_future_km = _future_km(snapshot["sessions"], start, end)

    for m in missed:
        if placed is not None:
            break
        m_km = m.get("distance_km")
        if not isinstance(m_km, (int, float)) or isinstance(m_km, bool) or m_km <= 0:
            continue
        m_date_iso = str(m.get("date"))
        new_type = _stype(m)
        new_km = float(round(m_km, 1))
        new_intensity = INTENSITY_BY_TYPE.get(new_type, "easy")
        new_pace = _pace_band(paces, PACE_KEY_BY_TYPE.get(new_type, "E"))
        new_default_note = f"{DEFAULT_SESSION_NOTES.get(new_type, new_type)}（补 {m_date_iso[5:10]}）"

        for offset in range(1, 7):
            d = today + timedelta(days=offset)
            slots_on_day = [s for s in work if _as_date(s.get("date")) == d]
            if len(slots_on_day) != 1:
                continue
            slot = slots_on_day[0]
            if _stype(slot) != "rest" or slot.get("completed_activity_id") is not None:
                continue
            if _blocks_neighbor(work, d - timedelta(days=1)):
                continue
            if d + timedelta(days=1) <= end:
                next_blocked = _blocks_neighbor(work, d + timedelta(days=1))
            else:
                next_blocked = _blocks_neighbor(snapshot["sessions"], d + timedelta(days=1))
            if next_blocked:
                continue

            work_backup = copy.deepcopy(work)
            reasons_backup = copy.deepcopy(reasons_by_id)
            target_slot = next(s for s in work if s["id"] == slot["id"])
            cur_note = target_slot.get("notes")
            if cur_note is None or (
                isinstance(cur_note, str) and (not cur_note.strip() or cur_note.strip() in DEFAULT_NOTES_VALUES)
            ):
                note_val = new_default_note
            else:
                note_val = cur_note
            target_slot.update(
                {
                    "session_type": new_type,
                    "distance_km": new_km,
                    "duration_min": None,
                    "target_pace": new_pace,
                    "intensity": new_intensity,
                    "notes": note_val,
                }
            )
            reasons_by_id.setdefault(str(target_slot["id"]), []).append(
                f"顺延补 {m_date_iso} 漏跑的{DEFAULT_SESSION_NOTES.get(new_type, new_type)}，借用原休息日（建议参考）"
            )

            cap_km = max(orig_future_km, float(baseline)) * CATCH_UP_VOLUME_CAP_RATIO
            adjustable: list[dict] = []
            for cand in work:
                cd = _as_date(cand.get("date"))
                if (
                    str(cand["id"]) != str(target_slot["id"])
                    and cand.get("completed_activity_id") is None
                    and cd is not None
                    and start <= cd <= end
                    and _stype(cand) == "easy"
                    and isinstance(cand.get("distance_km"), (int, float))
                ):
                    adjustable.append(cand)
            trimmed: set[str] = set()
            for _ in range(50):
                over = _future_km(work, start, end) - cap_km
                if over <= 0.0:
                    break
                active = [s for s in adjustable if float(s.get("distance_km") or 0.0) > MIN_RUN_DISTANCE_KM + 1e-9]
                if not active:
                    break
                active_km = sum(float(s["distance_km"]) for s in active)
                if active_km <= 0:
                    break
                for s in active:
                    km_cur = float(s["distance_km"])
                    share = over * (km_cur / active_km)
                    delta = min(km_cur - MIN_RUN_DISTANCE_KM, share)
                    s["distance_km"] = max(MIN_RUN_DISTANCE_KM, round(km_cur - delta, 4))
                    trimmed.add(str(s["id"]))
            for s in work:
                if str(s["id"]) in trimmed:
                    s["distance_km"] = round(float(s["distance_km"]), 1)
            # 回收四舍五入产生的合计尾差，避免误拒本来可行的顺补课
            for _ in range(50):
                if _future_km(work, start, end) <= cap_km + 1e-9:
                    break
                residue_cands = [
                    s for s in adjustable if float(s.get("distance_km") or 0.0) > MIN_RUN_DISTANCE_KM + 1e-9
                ]
                if not residue_cands:
                    break
                largest = max(residue_cands, key=lambda s: float(s["distance_km"]))
                largest["distance_km"] = max(MIN_RUN_DISTANCE_KM, round(float(largest["distance_km"]) - 0.1, 1))
                trimmed.add(str(largest["id"]))

            for s in work:
                if str(s["id"]) in trimmed:
                    patch: dict[str, Any] = {"distance_km": round(float(s["distance_km"]), 1)}
                    if s.get("duration_min") is not None:
                        patch["duration_min"] = None
                    s.update(patch)
                    reasons_by_id.setdefault(str(s["id"]), []).append("为容纳顺补课负荷，轻松跑距离建议相应下调")

            if _future_km(work, start, end) > cap_km + 0.05:
                work[:] = work_backup
                reasons_by_id.clear()
                reasons_by_id.update(reasons_backup)
                continue

            placed = {"slot_id": str(target_slot["id"]), "session_type": new_type}
            break

    if placed is not None and len(missed) > 1:
        warnings.append("最多只安排 1 节顺补课，其余漏课建议放弃以免负荷叠加")
    if placed is None and missed:
        warnings.append("未找到符合强度间隔和周量上限的空档，本次未安排顺延补课")
    return placed


def build_adjustment(snapshot: dict[str, Any], strategy: str, today: date) -> dict[str, Any]:
    if strategy not in STRATEGIES:
        raise ValueError(f"不支持的微调模式: {strategy}")

    start = today
    end = today + timedelta(days=6)
    past_start = today - timedelta(days=7)
    past_end = today - timedelta(days=1)
    paces = snapshot.get("paces") or {}

    original_sessions = snapshot["sessions"]
    work = copy.deepcopy(original_sessions)
    before_map = {str(s["id"]): s for s in original_sessions}
    reasons_by_id: dict[str, list[str]] = {}
    warnings: list[str] = []

    past_planned_km = 0.0
    past_act_km = 0.0
    past_act_by_day: dict[str, int] = {}
    for s in original_sessions:
        d = _as_date(s.get("date"))
        if d is not None and past_start <= d <= past_end and _stype(s) in RUNNING_TYPES:
            km = s.get("distance_km")
            if isinstance(km, (int, float)) and not isinstance(km, bool):
                past_planned_km += float(km)
    for a in snapshot.get("past_activities", []):
        dist_m = a.get("distance_m")
        if isinstance(dist_m, (int, float)) and not isinstance(dist_m, bool):
            past_act_km += float(dist_m) / 1000.0
        local_d = a.get("local_date")
        if isinstance(local_d, str):
            past_act_by_day[local_d] = past_act_by_day.get(local_d, 0) + 1

    ratio = (past_act_km / past_planned_km) if past_planned_km > 0 else None
    missed: list[dict] = []
    for s in original_sessions:
        md = _as_date(s.get("date"))
        if (
            md is not None
            and past_start <= md <= past_end
            and _stype(s) in QUALITY_CATCH_UP_TYPES
            and s.get("completed_activity_id") is None
            and past_act_by_day.get(md.isoformat(), 0) == 0
        ):
            missed.append(s)
    missed.sort(key=lambda s: (str(s.get("date")), s.get("week_index") or 0, str(s["id"])))

    # 第 1 步：跑量缩放（conservative）
    _apply_conservative_scale(work, strategy, start, end, ratio, warnings, reasons_by_id)
    # 第 2 步：强度护栏第一遍
    _run_guardrails(work, snapshot, today, start, end, paces, reasons_by_id)
    # 第 3 步：顺补课插入（仅 catch_up）
    pre_catchup_work = copy.deepcopy(work)
    pre_catchup_reasons = copy.deepcopy(reasons_by_id)
    catch_up_info: dict[str, str] | None = None
    if strategy == "catch_up":
        catch_up_info = _apply_catch_up(work, snapshot, missed, today, start, end, paces, warnings, reasons_by_id)
    # 第 4 步：强度护栏第二遍 + 顺补兜底校验
    _run_guardrails(work, snapshot, today, start, end, paces, reasons_by_id)
    if catch_up_info is not None:
        final_slot = next((s for s in work if str(s["id"]) == catch_up_info["slot_id"]), None)
        if final_slot is None or _stype(final_slot) != catch_up_info["session_type"]:
            work[:] = pre_catchup_work
            reasons_by_id.clear()
            reasons_by_id.update(pre_catchup_reasons)
            warnings.append("顺补课与强度间隔要求冲突，已保留原休息安排")
            catch_up_info = None

    ordered_work = sorted(work, key=lambda s: (s.get("date") or "", str(s["id"])))
    changes = []
    for item in ordered_work:
        sid = str(item["id"])
        orig = before_map[sid]
        if item.get("duration_min") is not None and (
            item.get("distance_km") != orig.get("distance_km") or _stype(item) != _stype(orig)
        ):
            item["duration_min"] = None
        before = _view(orig)
        after = _view(item)
        if before == after:
            continue
        item_day = _as_date(item.get("date"))
        if item.get("completed_activity_id") is not None or item_day is None or item_day < today:
            # 防御性保护：绝不输出历史或无日期或已完成课变更
            continue
        changes.append(
            {
                "session_id": sid,
                "date": item.get("date"),
                "before": before,
                "after": after,
                "reasons": reasons_by_id.get(sid, []),
            }
        )

    meta: dict[str, Any] = {
        "past_planned_km": round(past_planned_km, 1),
        "past_actual_km": round(past_act_km, 1),
        "completion_ratio": round(ratio, 2) if ratio is not None else None,
        "orig_future_km": round(_future_km(original_sessions, start, end), 1),
        "new_future_km": round(_future_km(work, start, end), 1),
        "missed_quality_count": len(missed),
        "catch_up_applied": catch_up_info is not None,
        "warnings": warnings,
        "message": None if changes else "未来 7 天课表已符合近期完成情况，无需调整",
    }
    return {"changes": changes, "meta": meta}


def _fetch_plan_row(conn: sqlite3.Connection, user_id: str, plan_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM training_plans WHERE id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchone()
    if row is None:
        raise KeyError(plan_id)
    return row


def _require_active_plan(conn: sqlite3.Connection, user_id: str, plan_id: str) -> sqlite3.Row:
    row = _fetch_plan_row(conn, user_id, plan_id)
    if row["status"] != "active":
        raise ValueError("只能微调当前进行中的计划")
    return row


def _validate_no_data(snapshot: dict, today: date) -> None:
    past_start = today - timedelta(days=7)
    past_end = today - timedelta(days=1)
    end = today + timedelta(days=6)
    has_past_plan_run = False
    has_future_plan_run = False
    for s in snapshot["sessions"]:
        d = _as_date(s.get("date"))
        if d is None or _stype(s) not in RUNNING_TYPES:
            continue
        if past_start <= d <= past_end:
            has_past_plan_run = True
        if today <= d <= end:
            has_future_plan_run = True
    if not has_past_plan_run and not snapshot["past_activities"] and not has_future_plan_run:
        raise ValueError("最近一周没有可用于微调的课表或跑步记录")


def _resolve_today(conn: sqlite3.Connection, user_id: str, today: date | None) -> date:
    if today is not None:
        return today
    return today_service.local_today(load_profile(conn, user_id))


def preview_plan_adjustment(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id: str,
    strategy: str,
    today: date | None = None,
) -> dict[str, Any]:
    if strategy not in STRATEGIES:
        raise ValueError(f"不支持的微调模式: {strategy}")
    row = _require_active_plan(conn, user_id, plan_id)
    day = _resolve_today(conn, user_id, today)
    match_plan_activities(conn, user_id, plan_id)
    snapshot = load_snapshot(conn, user_id, plan_id, day)
    _validate_no_data(snapshot, day)
    result = build_adjustment(snapshot, strategy, day)
    return {
        "plan_id": plan_id,
        "strategy": strategy,
        "window": {
            "past_start": (day - timedelta(days=7)).isoformat(),
            "past_end": (day - timedelta(days=1)).isoformat(),
            "start": day.isoformat(),
            "end": (day + timedelta(days=6)).isoformat(),
        },
        "requires_copy": bool(row["read_only"]),
        "base_fingerprint": compute_fingerprint(snapshot),
        "changes": result["changes"],
        "meta": result["meta"],
    }


def apply_plan_adjustment(
    conn: sqlite3.Connection,
    user_id: str,
    plan_id: str,
    strategy: str,
    base_fingerprint: str,
    today: date | None = None,
) -> dict[str, Any]:
    mismatch_msg = "计划课表或完成情况已变化，请重新生成微调预览"
    if strategy not in STRATEGIES:
        raise ValueError(f"不支持的微调模式: {strategy}")
    _require_active_plan(conn, user_id, plan_id)
    day = _resolve_today(conn, user_id, today)

    # 事务外同步匹配并预检指纹（match_plan_activities 内部会提交事务）
    match_plan_activities(conn, user_id, plan_id)
    pre_snapshot = load_snapshot(conn, user_id, plan_id, day)
    if compute_fingerprint(pre_snapshot) != base_fingerprint:
        raise FingerprintMismatchError(mismatch_msg)

    if conn.in_transaction:
        conn.rollback()
    conn.execute("BEGIN IMMEDIATE")
    try:
        _require_active_plan(conn, user_id, plan_id)
        in_snapshot = load_snapshot(conn, user_id, plan_id, day)
        if compute_fingerprint(in_snapshot) != base_fingerprint:
            raise FingerprintMismatchError(mismatch_msg)
        _validate_no_data(in_snapshot, day)

        read_only = bool(in_snapshot["plan"]["read_only"])
        target_id = _copy_plan_rows(conn, user_id, plan_id, preserve_completed=True) if read_only else plan_id
        target_snapshot = load_snapshot(conn, user_id, target_id, day) if read_only else in_snapshot
        result = build_adjustment(target_snapshot, strategy, day)

        now_iso = datetime.now(UTC).isoformat()
        applied: list[dict[str, Any]] = []
        for change in result["changes"]:
            after = change["after"]
            cur = conn.execute(
                "UPDATE plan_sessions SET session_type = ?, distance_km = ?,"
                " duration_min = ?, target_pace = ?, intensity = ?, notes = ?,"
                " updated_at = ? WHERE id = ? AND plan_id = ? AND user_id = ?"
                " AND completed_activity_id IS NULL",
                (
                    after["session_type"],
                    after["distance_km"],
                    after["duration_min"],
                    after["target_pace"],
                    after["intensity"],
                    after["notes"],
                    now_iso,
                    change["session_id"],
                    target_id,
                    user_id,
                ),
            )
            if cur.rowcount != 1:
                raise FingerprintMismatchError(mismatch_msg)
            applied.append(change)

        if read_only:
            save_profile(conn, user_id, {"current_plan_id": target_id}, commit=False)
        if applied or read_only:
            conn.execute(
                "UPDATE training_plans SET updated_at = ? WHERE id = ? AND user_id = ?",
                (now_iso, target_id, user_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "applied_count": len(applied),
        "strategy": strategy,
        "plan_id": target_id,
        "plan": get_plan(conn, user_id, target_id),
        "changes": applied,
    }
