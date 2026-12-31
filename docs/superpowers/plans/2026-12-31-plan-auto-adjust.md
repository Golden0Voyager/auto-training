# T3.1 按完成情况微调课表 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在计划页提供手动触发、逐课 diff 预览、用户确认后原子写回的未来 7 天执行纠偏（支持保守恢复 / 顺延补课两种模式，Garmin 只读计划走复制副本）。

**Architecture:** 新增纯规则模块 `boxgrid/plan_adjust.py`：`load_snapshot`（纯 SELECT）→ `compute_fingerprint`（SHA-256）→ 纯内存 `build_adjustment`；preview/apply 两个 FastAPI 端点用 `base_fingerprint` 防竞态（409），apply 在 `BEGIN IMMEDIATE` 单事务内完成「（只读时）复制副本 → 重算并 UPDATE 变化课次 → 必要时切 `current_plan_id`」。前端在计划页加独立微调面板与预览渲染，确认按钮只提交同一份预览的 `strategy` + `base_fingerprint`。

**Tech Stack:** Python 3.12+（类型标注）、FastAPI、SQLite（标准库 `sqlite3`）、Pydantic `BaseModel/ConfigDict/Field`、Vanilla JS（UMD `plan-view.js` + IIFE `plan.js`）、pytest、Node `node:test`。

**Spec:** `docs/superpowers/specs/2026-12-31-plan-auto-adjust-design.md`

## Global Constraints

- 所有命令默认在 worktree 根目录 `/Users/hainingyu/Code/auto_training/.worktrees/feat-plan-adjust` 下执行；**禁止直接在 `/Users/hainingyu/Code/auto_training` 主 checkout 的 `main` 上改代码**。
- 并行隔离：另一个会话正在 `.worktrees/feat-shoe-catalog` 开发跑鞋型号库。**本计划禁止修改**：`schema.sql`、`db.py`、`shoes.py`（后端）、`shoe_catalog.py`、`cli.py`、`shoes.html`、`shoes.js`、`view.js`、`styles.css`、`shoe-adapter.js`。
- 不使用新依赖；Python 包管理只用 `uv`（后端测试运行命令为 `cd product/server && uv run pytest ...`）。
- 所有 Python 新函数/公共接口带类型标注；代码通过 `ruff check`。
- 文案纪律：所有用户可见 `reasons`/`warnings`/`message`/页面文案只用「建议 / 参考 / 负荷变化」，禁止「会受伤 / 防止受伤 / 治疗」。
- 规则函数 `build_adjustment` 纯内存计算，绝不查库或写库；`load_snapshot` 纯 SELECT，绝不写库或 commit；apply 的 `BEGIN IMMEDIATE` 事务内绝不调用任何内部自带 `conn.commit()` 或 `with conn:` 的函数。
- 绝不修改：日期早于 `today` 的课、无日期课、`completed_activity_id` 非空的课、`race` 课、`W_future`（`[today, today+6]`）外的课（`today+7` 原课只用于读邻日护栏判断）。永不修改 `date` / `day_of_week` / `week_index` / `id`。
- 前端不用 `document.querySelector` / `querySelectorAll` 查动态元素（现有 `plan-controller.test.js` 的 fake DOM 不支持），统一用 `document.getElementById` 获取 `plan.html` 中的静态带 ID 元素。
- 提交信息用 Conventional Commits 英文标题（可加中文正文摘要），每次只 `git add` 明确文件，禁止 `git add .`。
- 每个 Task 完成后必须跑该 Task 指定的 pytest / node 测试命令并全部通过，才进入 Commit 步骤。

## File Map

- `product/server/boxgrid/plan_adjust.py`（新建）：快照加载、指纹、纯规则引擎、preview/apply 业务函数与 `FingerprintMismatchError`。
- `product/server/boxgrid/plans.py`（修改）：从 `copy_plan` 抽出无提交内部函数 `_copy_plan_rows(conn, user_id, plan_id) -> str`；新增公开 `get_plan(conn, user_id, plan_id) -> dict` 返回单计划 payload。`copy_plan` 外部行为不变。
- `product/server/boxgrid/profile_service.py`（修改）：`save_profile(..., commit: bool = True)` 增加可选 `commit` 参数，默认行为不变。
- `product/server/boxgrid/api.py`（修改）：新增 `PlanAdjustPreviewBody`、`PlanAdjustApplyBody` 模型与 `POST /plans/{plan_id}/adjust/preview`、`POST /plans/{plan_id}/adjust/apply` 两个端点（放在现有 `/plans/generate/race` 与 `/plans/{plan_id}/activate` 之间）。
- `product/server/tests/test_plan_adjust.py`（新建）：快照、指纹、`conservative`/`catch_up` 规则与护栏纯函数测试。
- `product/server/tests/test_plan_adjust_db.py`（新建）：`preview_plan_adjustment` / `apply_plan_adjustment` 的 DB 集成测试（原地更新、Garmin 复制副本、409 竞态、事务回滚无残留）。
- `product/server/tests/test_plan_adjust_api.py`（新建）：HTTP 鉴权、跨用户 404、422/409 状态码与端到端写回测试。
- `product/web/api.js`（修改）：`request` 抛出的 Error 附加 `err.status`；新增 `previewPlanAdjust`、`applyPlanAdjust`。
- `product/web/plan-view.js`（修改）：新增并导出纯渲染函数 `renderAdjustPreview(payload)`。
- `product/web/plan.html`（修改）：新增 `#plan-adjust-panel` 静态 DOM（含静态 radio 与按钮 ID），统一升级所有 `?v=` 缓存版本到 `v=20261231a`。
- `product/web/plan.js`（修改）：`state.adjust`、`renderAdjustPanel`、`previewAdjust`、`applyAdjust`、`setAdjustStrategy` 与事件绑定；生成按钮互斥条件接入微调 busy。
- 前端测试（修改）：`product/web/test/api.test.js`、`product/web/test/plan-view.test.js`、`product/web/test/plan-controller.test.js`、`product/web/test/plan-html.test.js`。

---

### Task 1: 快照加载 `load_snapshot` 与指纹 `compute_fingerprint`

**Files:**
- Create: `product/server/boxgrid/plan_adjust.py`
- Test: `product/server/tests/test_plan_adjust.py`

**Interfaces:**
- Consumes: `boxgrid.plans.SESSION_FIELDS`、`boxgrid.profile_service.load_profile`、`conftest` 的 `conn` fixture（`db.connect` + `db.init_db` 的临时库，无预置 user 行——本测试先插入 `users` 行）。
- Produces:
  - 常量 `STRATEGIES = ("conservative", "catch_up")`
  - `load_snapshot(conn: sqlite3.Connection, user_id: str, plan_id: str, today: date) -> dict[str, Any]`（纯 SELECT；计划不属于用户或不存在抛 `KeyError(plan_id)`；返回键 `plan, sessions, past_activities, classifications, paces, baseline_weekly_km`；`classifications` 的键为 `str(activity_id)`）
  - `compute_fingerprint(snapshot: dict[str, Any]) -> str`（64 位 sha256 hex）
  - 测试辅助 `_session(...)`、`_make_plan(...)`、`_insert_activity(...)`、`_snap(...)`（Task 2/3 复用）。

- [ ] **Step 1: 写失败测试**

创建 `product/server/tests/test_plan_adjust.py`：

```python
from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import Any

import pytest

from boxgrid.plan_adjust import compute_fingerprint, load_snapshot
from boxgrid.plans import SESSION_FIELDS

TODAY = date(2026, 12, 31)
NOW = "2026-12-31T00:00:00+00:00"


def _insert_user(conn, user_id: str = "u1") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
        (user_id, f"{user_id}@example.com", NOW),
    )
    conn.commit()


def _session(
    sid: str,
    day_offset: int,
    stype: str = "easy",
    km: float | None = 8.0,
    **extra: Any,
) -> dict[str, Any]:
    day = TODAY + timedelta(days=day_offset)
    data: dict[str, Any] = {
        "id": sid,
        "plan_id": "p1",
        "user_id": "u1",
        "week_index": 1,
        "day_of_week": day.isoweekday(),
        "date": day.isoformat(),
        "session_type": stype,
        "distance_km": km,
        "duration_min": None,
        "target_pace": "5:40-6:00",
        "intensity": "hard" if stype in ("tempo", "interval", "race") else "easy",
        "notes": None,
        "source": "generated_race",
        "external_id": None,
        "confirmed": True,
        "completed_activity_id": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    data.update(extra)
    return data


def _make_plan(
    conn,
    plan_id: str = "p1",
    user_id: str = "u1",
    sessions: list[dict[str, Any]] | None = None,
    **plan_extra: Any,
) -> None:
    _insert_user(conn, user_id)
    plan = {
        "id": plan_id,
        "user_id": user_id,
        "source": "generated_race",
        "name": "全马周期",
        "goal_type": None,
        "race_date": "2027-03-01",
        "target_time": None,
        "start_date": "2026-12-01",
        "end_date": "2027-03-01",
        "current_week": 1,
        "status": "active",
        "external_id": None,
        "read_only": 0,
        "raw_json": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    plan.update(plan_extra)
    conn.execute(
        "INSERT INTO training_plans (id, user_id, source, name, goal_type, race_date,"
        " target_time, start_date, end_date, current_week, status, external_id,"
        " read_only, raw_json, created_at, updated_at) VALUES"
        " (:id, :user_id, :source, :name, :goal_type, :race_date, :target_time,"
        " :start_date, :end_date, :current_week, :status, :external_id,"
        " :read_only, :raw_json, :created_at, :updated_at)",
        plan,
    )
    for s in sessions or []:
        row = {k: s.get(k) for k in SESSION_FIELDS}
        row["plan_id"] = plan_id
        row["user_id"] = user_id
        row["confirmed"] = 1 if row["confirmed"] else 0
        conn.execute(
            "INSERT INTO plan_sessions (id, plan_id, user_id, week_index, day_of_week,"
            " date, session_type, distance_km, duration_min, target_pace, intensity,"
            " notes, source, external_id, confirmed, completed_activity_id,"
            " created_at, updated_at) VALUES (:id, :plan_id, :user_id, :week_index,"
            " :day_of_week, :date, :session_type, :distance_km, :duration_min,"
            " :target_pace, :intensity, :notes, :source, :external_id, :confirmed,"
            " :completed_activity_id, :created_at, :updated_at)",
            row,
        )
    conn.commit()


def _insert_activity(
    conn,
    act_id: int,
    started_at: str,
    km: float,
    user_id: str = "u1",
    sport: str = "run",
) -> None:
    conn.execute(
        "INSERT INTO activities (id, user_id, source, external_id, started_at, sport,"
        " distance_m, created_at, updated_at) VALUES (?, ?, 'test', ?, ?, ?, ?, ?, ?)",
        (act_id, user_id, f"ext-{act_id}", started_at, sport, km * 1000.0, NOW, NOW),
    )
    conn.commit()


def test_load_snapshot_fields_and_baseline_from_28d(conn) -> None:
    _make_plan(conn, sessions=[_session("s1", -2, "tempo", 10.0)])
    _insert_activity(conn, 1, "2026-12-28T22:00:00+08:00", 12.0)
    _insert_activity(conn, 2, "2026-12-01T08:00:00+08:00", 40.0)
    _insert_activity(conn, 3, "2026-12-29T08:00:00+08:00", 999.0, sport="ride")

    snap = load_snapshot(conn, "u1", "p1", TODAY)

    assert snap["plan"]["id"] == "p1"
    assert snap["plan"]["read_only"] is False
    assert len(snap["sessions"]) == 1
    assert snap["sessions"][0]["confirmed"] is True
    assert [a["id"] for a in snap["past_activities"]] == [1]
    assert snap["past_activities"][0]["local_date"] == "2026-12-28"
    # 28 天窗口 [12-04, 12-31] 内只有 12km（12-01 的 40km 不在窗口内，骑行 999km 不算）
    assert snap["baseline_weekly_km"] == 3.0


def test_load_snapshot_baseline_falls_back_to_profile_and_pure_select(conn) -> None:
    from boxgrid.profile_service import save_profile

    _make_plan(conn, sessions=[_session("s1", -1, "easy", 8.0)])
    save_profile(conn, "u1", {"level": {"weekly_km": 36}})
    before_sessions = [
        tuple(dict(r).values())
        for r in conn.execute("SELECT * FROM plan_sessions").fetchall()
    ]
    snap = load_snapshot(conn, "u1", "p1", TODAY)
    after_sessions = [
        tuple(dict(r).values())
        for r in conn.execute("SELECT * FROM plan_sessions").fetchall()
    ]
    assert snap["baseline_weekly_km"] == 36.0
    assert before_sessions == after_sessions


def test_load_snapshot_unknown_plan_raises_keyerror(conn) -> None:
    with pytest.raises(KeyError):
        load_snapshot(conn, "u1", "missing", TODAY)


def test_compute_fingerprint_order_independent_and_sensitive(conn) -> None:
    _make_plan(conn, sessions=[_session("b", 2), _session("a", 1)])
    s1 = load_snapshot(conn, "u1", "p1", TODAY)
    s2 = copy.deepcopy(s1)
    s2["sessions"].reverse()

    assert compute_fingerprint(s1) == compute_fingerprint(s2)
    assert len(compute_fingerprint(s1)) == 64

    variants = []
    v1 = copy.deepcopy(s1)
    v1["sessions"][0]["distance_km"] = 12.0
    variants.append(v1)
    v2 = copy.deepcopy(s1)
    v2["past_activities"] = [{
        "id": 99, "started_at": NOW, "distance_m": 5000.0, "local_date": "2026-12-30"
    }]
    variants.append(v2)
    v3 = copy.deepcopy(s1)
    v3["paces"] = {"E": {"fast": 300, "slow": 330}}
    variants.append(v3)

    base = compute_fingerprint(s1)
    for variant in variants:
        assert compute_fingerprint(variant) != base
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd product/server && uv run pytest tests/test_plan_adjust.py -v
```

Expected: 收集失败，`ModuleNotFoundError: No module named 'boxgrid.plan_adjust'`。

- [ ] **Step 3: 实现 `plan_adjust.py` 第一部分**

创建 `product/server/boxgrid/plan_adjust.py`：

```python
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .plans import SESSION_FIELDS
from .profile_service import load_profile

STRATEGIES = ("conservative", "catch_up")
QUALITY_CATCH_UP_TYPES = {"tempo", "interval", "long"}
HARD_RUN_TYPES = {"tempo", "interval", "race"}
EDITABLE_KEYS = (
    "session_type", "distance_km", "duration_min", "target_pace", "intensity", "notes",
)
COMPLETION_LOW_RATIO = 0.70
VOLUME_SURGE_RATIO = 1.30
CONSERVATIVE_LOW_SCALE = 0.70
CONSERVATIVE_SURGE_SCALE = 0.90
MIN_RUN_DISTANCE_KM = 2.0
MAX_CATCH_UP = 1
CATCH_UP_VOLUME_CAP_RATIO = 1.05
DEFAULT_SESSION_NOTES = {
    "easy": "轻松跑", "long": "长距离", "tempo": "乳酸阈值",
    "interval": "间歇", "rest": "休息", "strength": "力量训练",
}
DEFAULT_NOTES_VALUES = frozenset(DEFAULT_SESSION_NOTES.values()) | {
    "节奏跑", "马拉松配速节奏", "比赛日",
}
PACE_KEY_BY_TYPE = {"easy": "E", "long": "E", "tempo": "T", "interval": "I"}
INTENSITY_BY_TYPE = {
    "easy": "easy", "long": "moderate", "tempo": "hard", "interval": "hard", "rest": "easy",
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


def load_snapshot(
    conn: sqlite3.Connection, user_id: str, plan_id: str, today: date
) -> dict[str, Any]:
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
        dist_m = (
            float(raw_m)
            if isinstance(raw_m, (int, float)) and not isinstance(raw_m, bool)
            else 0.0
        )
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
    }


def compute_fingerprint(snapshot: dict[str, Any]) -> str:
    canonical = {
        "plan": snapshot["plan"],
        "sessions": sorted(snapshot["sessions"], key=lambda s: str(s["id"])),
        "past_activities": sorted(
            snapshot["past_activities"], key=lambda a: int(a["id"])
        ),
        "classifications": snapshot["classifications"],
        "paces": snapshot["paces"],
        "baseline_weekly_km": snapshot["baseline_weekly_km"],
    }
    raw = json.dumps(
        canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
```

注：Task 2 会用到 `import copy` 和 `RUNNING_TYPES`（届时再加导入），Task 4 会用到 `match_plan_activities`、`save_profile`、`today_service`（Task 4 再加导入），避免 Task 1 阶段 ruff 报未使用导入 `F401`。

- [ ] **Step 4: 运行测试与 ruff 确认通过**

```bash
cd product/server && uv run pytest tests/test_plan_adjust.py -v && uv run ruff check boxgrid/plan_adjust.py tests/test_plan_adjust.py
```

Expected: 5 个测试 PASS，ruff 无报错（`ruff` 若提示未使用的常量不报错，Python 常量不触发 F401/F841）。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plan_adjust.py product/server/tests/test_plan_adjust.py
git commit -m "feat(plan): add adjustment snapshot loader and fingerprint"
```

---

### Task 2: `conservative` 跑量缩放、强度护栏与 `build_adjustment` 输出

**Files:**
- Modify: `product/server/boxgrid/plan_adjust.py`
- Test: `product/server/tests/test_plan_adjust.py`

**Interfaces:**
- Consumes: Task 1 的 `load_snapshot`、`EDITABLE_KEYS`、`RUNNING_TYPES`、测试辅助 `_session`。
- Produces: `build_adjustment(snapshot: dict[str, Any], strategy: str, today: date) -> dict[str, Any]`。返回 `{"changes": [...], "meta": {...}}`；`changes` 每项含 `session_id, date, before, after, reasons`，`before/after` 均含全部 6 个 `EDITABLE_KEYS` 字段。Task 3 会把 `_apply_catch_up` 插入第 3 步（当前第 3 步先留 `catch_info = None` 占位变量，Task 3 替换该变量赋值，不写 TODO 注释）。

- [ ] **Step 1: 追加失败测试**

在 `tests/test_plan_adjust.py` 顶部导入改为：

```python
from boxgrid.plan_adjust import build_adjustment, compute_fingerprint, load_snapshot
```

文件末尾追加：

```python
def _snap(sessions: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "plan": {"id": "p1", "name": "测试", "source": "manual", "status": "active",
                 "read_only": False, "race_date": "2027-03-01", "updated_at": NOW},
        "sessions": sessions,
        "past_activities": [],
        "classifications": {},
        "paces": {"E": {"fast": 330, "slow": 360}, "T": {"fast": 285, "slow": 290}, "I": {"fast": 270, "slow": 275}},
        "baseline_weekly_km": 30.0,
    }
    base.update(extra)
    return base


def test_conservative_low_completion_scales_to_070_and_respects_protected() -> None:
    sessions = [
        _session("past1", -3, "easy", 10.0),
        _session("past2", -2, "tempo", 10.0),
        _session("today_done", 0, "interval", 10.0, completed_activity_id=88),
        _session("race_day", 5, "race", 42.2),
        _session("future_e", 1, "easy", 10.0, duration_min=60),
        _session("tiny", 2, "easy", 2.5, notes="自定义备注"),
        _session("future_t", 3, "tempo", 10.0, target_pace="4:45-4:50", intensity="hard"),
        _session("after_win", 7, "easy", 10.0),
    ]
    snap = _snap(sessions, past_activities=[
        {"id": 1, "started_at": NOW, "distance_m": 10000.0, "local_date": "2026-12-28"},
        {"id": 2, "started_at": NOW, "distance_m": 2000.0, "local_date": "2026-12-29"},
    ])
    res = build_adjustment(snap, "conservative", TODAY)
    by_id = {c["session_id"]: c for c in res["changes"]}

    assert "past1" not in by_id and "past2" not in by_id
    assert "today_done" not in by_id and "race_day" not in by_id and "after_win" not in by_id
    assert by_id["future_e"]["after"]["distance_km"] == 7.0
    assert by_id["future_e"]["after"]["duration_min"] is None
    assert by_id["future_e"]["before"]["distance_km"] == 10.0
    # 2.5 * 0.7 = 1.75 < 2.0 → rest；自定义 notes 保留
    assert by_id["tiny"]["after"]["session_type"] == "rest"
    assert by_id["tiny"]["after"]["distance_km"] is None
    assert by_id["tiny"]["after"]["target_pace"] is None
    assert by_id["tiny"]["after"]["notes"] == "自定义备注"
    # past1(10)+past2(10)=20 计划跑量，actual=12 → ratio=0.6 < 0.7 → 系数 0.70
    assert res["meta"]["completion_ratio"] == 0.6
    assert by_id["future_e"]["after"]["distance_km"] == 7.0
    assert by_id["future_t"]["after"]["session_type"] == "tempo"
    assert by_id["future_t"]["after"]["distance_km"] == 7.0


def test_conservative_scales_at_low_ratio_and_surge_ratio() -> None:
    # planned past = 20km (2 sessions of 10km)
    past = [_session("p1", -4, "easy", 10), _session("p2", -3, "easy", 10)]
    # ratio = 8/20 = 0.40 < 0.70 → scale 0.70
    res_low = build_adjustment(_snap(
        past + [_session("f1", 1, "easy", 10.0)],
        past_activities=[{"id": 1, "started_at": NOW, "distance_m": 8000.0, "local_date": "2026-12-27"}],
    ), "conservative", TODAY)
    assert res_low["changes"][0]["after"]["distance_km"] == 7.0
    assert res_low["meta"]["completion_ratio"] == 0.4
    assert any("七折" in w for w in res_low["meta"]["warnings"])

    # ratio = 30/20 = 1.5 > 1.3 → scale 0.90
    res_high = build_adjustment(_snap(
        past + [_session("f1", 1, "easy", 10.0)],
        past_activities=[{"id": 1, "started_at": NOW, "distance_m": 30000.0, "local_date": "2026-12-27"}],
    ), "conservative", TODAY)
    assert res_high["changes"][0]["after"]["distance_km"] == 9.0


def test_guardrails_yesterday_load_and_consecutive_hard() -> None:
    sessions = [
        _session("y_run", -1, "long", 20.0, completed_activity_id=50),
        _session("t_hard", 0, "tempo", 10.0),
        _session("t_easy", 1, "easy", 8.0),
        _session("hard_a", 2, "interval", 10.0),
        _session("hard_b", 3, "tempo", 8.0),
        _session("hard_c", 4, "interval", 8.0),
        _session("long_after", 5, "long", 20.0),
        _session("hard_after_long", 6, "tempo", 8.0),
    ]
    # 昨天实际活动 id=50（20km）关联到昨天的 long 课：past_planned=20km、actual=20km → ratio=1.0 不触发缩量
    acts = [{"id": 50, "started_at": "2026-12-30T07:00:00+08:00", "distance_m": 20000.0, "local_date": "2026-12-30"}]
    # 分类为 manual easy 时不算昨天负荷 → t_hard 完全不变
    snap_no_load = _snap(sessions, past_activities=acts, classifications={
        "50": {"run_type": "easy", "intensity": "easy", "source": "manual"}
    })
    res_no = build_adjustment(snap_no_load, "conservative", TODAY)
    assert "t_hard" not in {c["session_id"] for c in res_no["changes"]}

    # manual run_type=long 触发昨天负荷 → 今天降级；连续 hard_a/hard_b → hard_b 降 easy，hard_c 保留；tempo 后 long 不误降
    snap = _snap(sessions, past_activities=acts, classifications={
        "50": {"run_type": "long", "intensity": "moderate", "source": "manual"}
    })
    res = build_adjustment(snap, "conservative", TODAY)
    by_id = {c["session_id"]: c for c in res["changes"]}
    assert by_id["t_hard"]["after"]["session_type"] == "easy"
    assert by_id["t_hard"]["after"]["intensity"] == "easy"
    assert by_id["t_hard"]["after"]["target_pace"] == "5:30-6:00"
    assert by_id["t_hard"]["after"]["notes"] == "轻松跑"
    assert "hard_b" in by_id and by_id["hard_b"]["after"]["session_type"] == "easy"
    assert "hard_c" not in by_id  # hard_b 已降 easy，不连锁误伤第 3 天
    assert "long_after" not in by_id
    assert "hard_after_long" not in by_id  # long 后一天接 tempo 允许


def test_build_adjustment_invalid_strategy_raises() -> None:
    with pytest.raises(ValueError):
        build_adjustment(_snap([_session("s1", 1)]), "weird", TODAY)
```

上述断言已按最终精确值写好：`_session` 默认 `target_pace="5:40-6:00"`，但 `future_t` 在测试里显式传了 `target_pace="4:45-4:50"` 且课型仍为 `tempo`（课型未变时保留原 `target_pace`），上面只断言其 `session_type` 和 `distance_km`。

- [ ] **Step 2: 运行测试确认失败**

```bash
cd product/server && uv run pytest tests/test_plan_adjust.py -k 'conservative or guardrails or invalid_strategy' -v
```

Expected: 新用例 FAIL，报 `ImportError: cannot import name 'build_adjustment'`。

- [ ] **Step 3: 实现 `build_adjustment` 与护栏/缩放内部函数**

在 `product/server/boxgrid/plan_adjust.py` 顶部加回 `import copy` 和 `from .plan_match import RUNNING_TYPES`，并在末尾（`compute_fingerprint` 之后）追加：

```python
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


def _downgrade_easy(
    item: dict, paces: Any, reasons_by_id: dict[str, list[str]], reason: str
) -> None:
    new_notes = _notes_for_type_change(item, "easy")
    _record(item, {
        "session_type": "easy",
        "intensity": "easy",
        "target_pace": _pace_band(paces, "E"),
        "notes": new_notes,
    }, reasons_by_id, reason)


def _apply_conservative_scale(
    work: list[dict], strategy: str, start: date, end: date,
    ratio: float | None, warnings: list[str], reasons_by_id: dict[str, list[str]],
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
            _record(item, {
                "session_type": "rest", "distance_km": None, "duration_min": None,
                "target_pace": None, "intensity": "easy", "notes": new_notes,
            }, reasons_by_id, "按比例调整后距离不足 2 km，建议转为休息")
        else:
            patch: dict[str, Any] = {"distance_km": new_km}
            if item.get("duration_min") is not None:
                patch["duration_min"] = None
            _record(item, patch, reasons_by_id, f"参考近期完成情况将距离调整为 {new_km:.1f} km")


def _run_guardrails(
    work: list[dict], snapshot: dict, today: date, start: date, end: date,
    paces: Any, reasons_by_id: dict[str, list[str]],
) -> None:
    linked_type = {
        s["completed_activity_id"]: _stype(s)
        for s in snapshot["sessions"] if s.get("completed_activity_id") is not None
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
            if item.get("completed_activity_id") is None and _is_hard(item):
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
            if item.get("completed_activity_id") is None and _is_hard(item):
                _downgrade_easy(item, paces, reasons_by_id, "连续两天高强度，建议改为轻松跑")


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
    missed = [
        s for s in original_sessions
        if (_as_date(s.get("date")) is not None
            and past_start <= _as_date(s.get("date")) <= past_end
            and _stype(s) in QUALITY_CATCH_UP_TYPES
            and s.get("completed_activity_id") is None
            and past_act_by_day.get(_as_date(s.get("date")).isoformat(), 0) == 0)
    ]
    missed.sort(key=lambda s: (_as_date(s.get("date")).isoformat(), s.get("week_index") or 0, str(s["id"])))

    # 第 1 步：跑量缩放（conservative）
    _apply_conservative_scale(work, strategy, start, end, ratio, warnings, reasons_by_id)
    # 第 2 步：强度护栏第一遍
    _run_guardrails(work, snapshot, today, start, end, paces, reasons_by_id)
    # 第 3 步：顺补课插入（catch_up 模式在 Task 3 接入 _apply_catch_up，Task 2 仅执行第 4 步护栏第二遍）
    _run_guardrails(work, snapshot, today, start, end, paces, reasons_by_id)

    ordered_work = sorted(work, key=lambda s: (s.get("date") or "", str(s["id"])))
    changes = []
    for item in ordered_work:
        sid = str(item["id"])
        orig = before_map[sid]
        if item.get("duration_min") is not None and (
            item.get("distance_km") != orig.get("distance_km")
            or _stype(item) != _stype(orig)
        ):
            item["duration_min"] = None
        before = _view(orig)
        after = _view(item)
        if before == after:
            continue
        if item.get("completed_activity_id") is not None or _as_date(item.get("date")) is None or _as_date(item.get("date")) < today:
            # 防御性保护：绝不输出历史或无日期或已完成课变更
            continue
        changes.append({
            "session_id": sid,
            "date": item.get("date"),
            "before": before,
            "after": after,
            "reasons": reasons_by_id.get(sid, []),
        })

    meta: dict[str, Any] = {
        "past_planned_km": round(past_planned_km, 1),
        "past_actual_km": round(past_act_km, 1),
        "completion_ratio": round(ratio, 2) if ratio is not None else None,
        "orig_future_km": round(_future_km(original_sessions, start, end), 1),
        "new_future_km": round(_future_km(work, start, end), 1),
        "missed_quality_count": len(missed),
        "catch_up_applied": False,
        "warnings": warnings,
        "message": None if changes else "未来 7 天课表已符合近期完成情况，无需调整",
    }
    return {"changes": changes, "meta": meta}
```

注意：Task 2 阶段的 `build_adjustment` 连续调用两遍 `_run_guardrails` 是安全的（护栏本身幂等），Task 3 会把顺补课插入插在两遍护栏之间。

- [ ] **Step 4: 运行测试确认通过**

```bash
cd product/server && uv run pytest tests/test_plan_adjust.py -v && uv run ruff check boxgrid/plan_adjust.py tests/test_plan_adjust.py
```

Expected: 全部测试 PASS，ruff 无报错。再跑一次旧回归确认无影响：`uv run pytest tests/test_plan_check.py tests/test_plans_api.py -q`。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plan_adjust.py product/server/tests/test_plan_adjust.py
git commit -m "feat(plan): implement conservative scaling and intensity guardrails"
```

---

### Task 3: `catch_up` 顺延补课与周量预算护栏

**Files:**
- Modify: `product/server/boxgrid/plan_adjust.py`
- Test: `product/server/tests/test_plan_adjust.py`

**Interfaces:**
- Consumes: `build_adjustment` 中预留的第 3 步位置（`pre_catchup_work` / `pre_catchup_reasons` / `missed`）与 `_run_guardrails`。
- Produces: `build_adjustment(..., "catch_up", today)` 支持顺补插入；`meta.catch_up_applied: bool`。`_apply_catch_up(work, snapshot, missed, today, start, end, paces, warnings, reasons_by_id) -> dict[str, str] | None`（成功返回 `{"slot_id": ..., "session_type": ...}`，未成功返回 `None`）。

- [ ] **Step 1: 追加失败测试**

在 `tests/test_plan_adjust.py` 末尾追加：

```python
def test_catch_up_places_at_most_one_on_clean_rest_slot() -> None:
    sessions = [
        # 12-25(-6) 漏 interval 12km（最早优先）；12-28(-3) 漏 long 20km（次优先）
        _session("miss_i", -6, "interval", 12.0, week_index=1),
        _session("miss_l", -3, "long", 20.0, week_index=1),
        # 12-29(-2) 漏 tempo 但当天跑了 5km 未匹配轻松跑 → 不算候选
        _session("miss_t_partial", -2, "tempo", 10.0, week_index=1),
        # 未来：today+1 是 hard；today+2 是 rest 但前一天(+1)是 hard → 不能借；today+4 是 rest 且前后非 hard/long → 合法
        _session("hard_day1", 1, "tempo", 10.0),
        _session("rest_early", 2, "rest", None),
        _session("rest_good", 4, "rest", None, notes="休息"),
        _session("easy_day5", 5, "easy", 8.0),
        _session("easy_leak", -5, "easy", 6.0),
    ]
    past_acts = [
        {"id": 1, "started_at": NOW, "distance_m": 5000.0, "local_date": "2026-12-29"},
    ]
    res = build_adjustment(_snap(sessions, past_activities=past_acts), "catch_up", TODAY)
    assert res["meta"]["catch_up_applied"] is True
    by_id = {c["session_id"]: c for c in res["changes"]}
    assert "rest_good" in by_id  # 借用的未来 rest 格 ID
    assert "miss_i" not in by_id  # 过去的漏课本身不动
    assert "rest_early" not in by_id
    slot_after = by_id["rest_good"]["after"]
    assert slot_after["session_type"] == "interval"  # 最早漏课 interval 优先于 long
    assert slot_after["distance_km"] == 12.0
    assert slot_after["intensity"] == "hard"
    assert slot_after["target_pace"] == "4:30-4:35"
    assert slot_after["notes"] == "间歇（补 12-25）"
    assert any("其余漏课" in w for w in res["meta"]["warnings"])
    # before/after 各字段含全部 6 个可变键
    assert set(by_id["rest_good"]["before"]) == {
        "session_type", "distance_km", "duration_min", "target_pace", "intensity", "notes",
    }


def test_catch_up_ignores_missed_when_matched_or_activity_same_day() -> None:
    sessions = [
        _session("miss_a", -4, "interval", 10.0, completed_activity_id=7),  # 已完成
        _session("miss_b", -3, "easy", 6.0),  # easy 不补
        _session("miss_c", -2, "tempo", 10.0),  # 当天有未匹配活动
    ]
    past_acts = [{"id": 9, "started_at": NOW, "distance_m": 6000.0, "local_date": "2026-12-29"}]
    res = build_adjustment(_snap(sessions, past_activities=past_acts), "catch_up", TODAY)
    assert res["meta"]["missed_quality_count"] == 0
    assert res["meta"]["catch_up_applied"] is False
    assert res["changes"] == []


def test_catch_up_slot_boundaries_check_today_plus_7_and_no_today() -> None:
    # 只考虑 today+1..today+6，且 today+6 的后一天 today+7 是 long 时不能借 today+6
    sessions = [
        _session("miss_i", -4, "interval", 8.0),
        _session("today_rest", 0, "rest", None),
        _session("rest_end", 6, "rest", None),
        _session("d7_long", 7, "long", 20.0),
    ]
    res = build_adjustment(_snap(sessions), "catch_up", TODAY)
    assert res["meta"]["catch_up_applied"] is False
    assert res["changes"] == []
    assert res["meta"]["warnings"]


def test_catch_up_volume_cap_compresses_easy_then_aborts_if_still_over() -> None:
    # cap = max(orig_future_km=10, baseline=30)*1.05 = 31.5；漏课 20km long 加到 orig 10km 上总 30km <= 31.5 能补
    sessions_ok = [
        _session("miss_l", -4, "long", 20.0),
        _session("rest_slot", 3, "rest", None),
        _session("e1", 4, "easy", 6.0),
        _session("e2", 5, "easy", 4.0),
    ]
    snap_ok = _snap(sessions_ok, baseline_weekly_km=30.0)
    res_ok = build_adjustment(snap_ok, "catch_up", TODAY)
    assert res_ok["meta"]["catch_up_applied"] is True
    assert res_ok["meta"]["new_future_km"] <= 31.55

    # 超顶压 easy 场景：baseline=10，漏课 15km，orig=14km(1 rest + 14km easy) → cap=max(14,10)*1.05=14.7；加课总 29 > 14.7
    # easy 14km 即使压到 2km 也只能让总量降到 15+2=17 > 14.7 → 放弃顺补
    sessions_over = [
        _session("miss_l", -4, "long", 15.0),
        _session("rest_slot", 3, "rest", None),
        _session("e_big", 5, "easy", 14.0),
    ]
    res_over = build_adjustment(_snap(sessions_over, baseline_weekly_km=10.0), "catch_up", TODAY)
    assert res_over["meta"]["catch_up_applied"] is False
    assert all(c["session_id"] != "rest_slot" for c in res_over["changes"])
    assert any("空档" in w or "上限" in w for w in res_over["meta"]["warnings"])
```
测试 `_snap` 默认 `paces` 已含 `E/T/I` 区间，interval 对应 `I`（270–275 秒 → `"4:30-4:35"`）。

- [ ] **Step 2: 运行测试确认失败**

```bash
cd product/server && uv run pytest tests/test_plan_adjust.py -k catch_up -v
```

Expected: 至少 `test_catch_up_places_at_most_one_on_clean_rest_slot` 失败（`catch_up_applied` 当前为 False）。

- [ ] **Step 3: 实现 `_apply_catch_up` 并接入 `build_adjustment` 第 3/4 步**

在 `plan_adjust.py` 中 `_run_guardrails` 之后、`build_adjustment` 之前新增：

```python
def _blocks_neighbor(sessions: list[dict], day: date) -> bool:
    for s in sessions:
        if _as_date(s.get("date")) != day:
            continue
        if _is_hard(s) or _stype(s) == "long":
            return True
    return False


def _apply_catch_up(
    work: list[dict], snapshot: dict, missed: list[dict], today: date,
    start: date, end: date, paces: Any, warnings: list[str],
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
            if cur_note is None or (isinstance(cur_note, str) and (not cur_note.strip() or cur_note.strip() in DEFAULT_NOTES_VALUES)):
                note_val = new_default_note
            else:
                note_val = cur_note
            target_slot.update({
                "session_type": new_type, "distance_km": new_km, "duration_min": None,
                "target_pace": new_pace, "intensity": new_intensity, "notes": note_val,
            })
            reasons_by_id.setdefault(str(target_slot["id"]), []).append(
                f"顺延补 {m_date_iso} 漏跑的{DEFAULT_SESSION_NOTES.get(new_type, new_type)}，借用原休息日（建议参考）"
            )

            cap_km = max(orig_future_km, float(baseline)) * CATCH_UP_VOLUME_CAP_RATIO
            adjustable = [
                s for s in work
                if str(s["id"]) != str(target_slot["id"])
                and s.get("completed_activity_id") is None
                and _as_date(s.get("date")) is not None
                and start <= _as_date(s.get("date")) <= end
                and _stype(s) == "easy"
                and isinstance(s.get("distance_km"), (int, float))
            ]
            trimmed: set[str] = set()
            for _ in range(50):
                over = _future_km(work, start, end) - cap_km
                if over <= 0.0:
                    break
                active = [s for s in adjustable if float(s.get("distance_km") or 0.0) > MIN_RUN_DISTANCE_KM + 1e-9]
                if not active:
                    break
                each = over / len(active)
                for s in active:
                    s["distance_km"] = max(MIN_RUN_DISTANCE_KM, float(s["distance_km"]) - each)
                    trimmed.add(str(s["id"]))

            for s in work:
                if str(s["id"]) in trimmed:
                    rounded_km = round(float(s["distance_km"]), 1)
                    patch: dict[str, Any] = {"distance_km": rounded_km}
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
```

然后把 `build_adjustment` 里 `build_adjustment` 流水线中「`# 第 3 步：顺补课插入（catch_up 模式在 Task 3 接入 _apply_catch_up，Task 2 仅执行第 4 步护栏第二遍）` 加上紧随其后的单次 `_run_guardrails(...)` 调用」这两行替换为：

```python
    # 第 3 步：顺补课插入（仅 catch_up）
    pre_catchup_work = copy.deepcopy(work)
    pre_catchup_reasons = copy.deepcopy(reasons_by_id)
    catch_up_info: dict[str, str] | None = None
    if strategy == "catch_up":
        catch_up_info = _apply_catch_up(
            work, snapshot, missed, today, start, end, paces, warnings, reasons_by_id
        )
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
```

并把 `meta` 里的 `"catch_up_applied": False` 改为 `"catch_up_applied": catch_up_info is not None`。

- [ ] **Step 4: 运行测试确认通过**

```bash
cd product/server && uv run pytest tests/test_plan_adjust.py -v && uv run ruff check boxgrid/plan_adjust.py tests/test_plan_adjust.py
```

Expected: 全部 PASS（包括 Task 1、2 的用例），ruff 干净。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plan_adjust.py product/server/tests/test_plan_adjust.py
git commit -m "feat(plan): implement catch-up placement with weekly volume cap"
```

---

### Task 4: 事务写回支持重构与 `preview_plan_adjustment` / `apply_plan_adjustment`

**Files:**
- Modify: `product/server/boxgrid/plans.py`（`copy_plan` 重构 + `get_plan`）
- Modify: `product/server/boxgrid/profile_service.py`（`save_profile` 加 `commit` 参数）
- Modify: `product/server/boxgrid/plan_adjust.py`（追加 preview/apply DB 函数）
- Test: `product/server/tests/test_plan_adjust_db.py`

**Interfaces:**
- Consumes: Task 1–3 的 `load_snapshot`、`compute_fingerprint`、`build_adjustment`、`FingerprintMismatchError`、`STRATEGIES`。
- Produces:
  - `plans._copy_plan_rows(conn: sqlite3.Connection, user_id: str, plan_id: str) -> str`（无 commit、无 `with conn:`、不调用 `match_plan_activities`、不设置 `current_plan_id`；返回新副本 `plan_id`）
  - `plans.get_plan(conn: sqlite3.Connection, user_id: str, plan_id: str) -> dict`（返回与 `_plan_payload` 相同结构，计划不存在抛 `KeyError`）
  - `profile_service.save_profile(conn, user_id: str, patch: dict[str, Any], commit: bool = True) -> dict[str, Any]`
  - `plan_adjust.preview_plan_adjustment(conn, user_id, plan_id, strategy, today: date | None = None) -> dict[str, Any]`
  - `plan_adjust.apply_plan_adjustment(conn, user_id, plan_id, strategy, base_fingerprint: str, today: date | None = None) -> dict[str, Any]`（抛 `KeyError` 计划不存在/非本人；`ValueError` strategy 非法或非 active 计划；`FingerprintMismatchError` 指纹不符或 UPDATE 行数不为 1）

- [ ] **Step 1: 写失败测试**

创建 `product/server/tests/test_plan_adjust_db.py`：

```python
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from boxgrid import plans
from boxgrid.plan_adjust import (
    FingerprintMismatchError,
    apply_plan_adjustment,
    preview_plan_adjustment,
)
from boxgrid.plans import SESSION_FIELDS
from boxgrid.profile_service import load_profile, save_profile

TODAY = date(2026, 12, 31)
NOW = "2026-12-31T00:00:00+00:00"


def _setup_user(conn, user_id: str = "u1") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
        (user_id, f"{user_id}@example.com", NOW),
    )
    conn.commit()


def _mk_session(
    sid: str, offset: int, stype: str = "easy", km: float | None = 10.0
) -> dict[str, Any]:
    day = TODAY + timedelta(days=offset)
    return {
        "id": sid, "week_index": 1, "day_of_week": day.isoweekday(),
        "date": day.isoformat(), "session_type": stype, "distance_km": km,
        "duration_min": None, "target_pace": "5:40-6:00", "intensity": "easy",
        "notes": None, "source": "generated_race", "external_id": None,
        "confirmed": True, "completed_activity_id": None,
        "created_at": NOW, "updated_at": NOW,
    }


def _mk_plan(
    conn, plan_id: str, sessions: list[dict], read_only: int = 0,
    source: str = "generated_race", status: str = "active", user_id: str = "u1",
) -> None:
    _setup_user(conn, user_id)
    conn.execute(
        "INSERT INTO training_plans (id, user_id, source, name, start_date, end_date,"
        " current_week, status, read_only, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (plan_id, user_id, source, f"计划{plan_id}", "2026-12-01", "2027-03-01", 1, status, read_only, NOW, NOW),
    )
    for s in sessions:
        row = {k: s.get(k) for k in SESSION_FIELDS}
        row["plan_id"] = plan_id
        row["user_id"] = user_id
        row["confirmed"] = 1 if row["confirmed"] else 0
        conn.execute(
            "INSERT INTO plan_sessions (id, plan_id, user_id, week_index, day_of_week,"
            " date, session_type, distance_km, duration_min, target_pace, intensity,"
            " notes, source, external_id, confirmed, completed_activity_id,"
            " created_at, updated_at) VALUES (:id, :plan_id, :user_id, :week_index,"
            " :day_of_week, :date, :session_type, :distance_km, :duration_min,"
            " :target_pace, :intensity, :notes, :source, :external_id, :confirmed,"
            " :completed_activity_id, :created_at, :updated_at)",
            row,
        )
    conn.commit()


def _add_run(conn, act_id: int, offset: int, km: float) -> None:
    day = (TODAY + timedelta(days=offset)).isoformat()
    conn.execute(
        "INSERT INTO activities (id, user_id, source, external_id, started_at, sport,"
        " distance_m, created_at, updated_at) VALUES (?, 'u1', 'test', ?, ?, 'run', ?, ?, ?)",
        (act_id, f"ext-{act_id}", f"{day}T07:00:00+08:00", km * 1000.0, NOW, NOW),
    )
    conn.commit()


def _session_km(conn, sid: str) -> float | None:
    row = conn.execute("SELECT distance_km FROM plan_sessions WHERE id = ?", (sid,)).fetchone()
    return row["distance_km"] if row else None


def _plan_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM training_plans").fetchone()["n"]


def test_save_profile_commit_false_can_rollback(conn) -> None:
    _setup_user(conn)
    save_profile(conn, "u1", {"current_plan_id": "temp"}, commit=False)
    assert conn.in_transaction is True
    conn.rollback()
    assert load_profile(conn, "u1").get("current_plan_id") != "temp"
    # 默认 commit=True 保持提交行为
    save_profile(conn, "u1", {"current_plan_id": "saved"})
    assert conn.in_transaction is False


def test_copy_plan_public_behavior_unchanged(conn) -> None:
    _mk_plan(conn, "p1", [_mk_session("s1", 2, "easy", 8.0)])
    copied = plans.copy_plan(conn, "u1", "p1")
    assert copied["id"] != "p1"
    assert copied["source"] == "manual"
    assert copied["read_only"] is False
    assert len(copied["sessions"]) == 1
    assert copied["sessions"][0]["distance_km"] == 8.0


def test_apply_editable_updates_in_place_and_keeps_current_pointer(conn) -> None:
    sessions = [
        _mk_session("past1", -4, "easy", 10.0),
        _mk_session("past2", -3, "easy", 10.0),
        _mk_session("fut1", 1, "easy", 10.0),
        _mk_session("fut2", 2, "easy", 10.0),
    ]
    _mk_plan(conn, "p_other", [_mk_session("o1", 1, "easy", 5.0)])
    _mk_plan(conn, "p1", sessions)
    save_profile(conn, "u1", {"current_plan_id": "p_other"})
    _add_run(conn, 1, -4, 6.0)  # past actual = 6km / planned 20km = 0.3 → 七折

    preview = preview_plan_adjustment(conn, "u1", "p1", "conservative", today=TODAY)
    assert preview["requires_copy"] is False
    assert len(preview["changes"]) == 2
    assert _session_km(conn, "fut1") == 10.0  # preview 不改库

    res = apply_plan_adjustment(
        conn, "u1", "p1", "conservative", preview["base_fingerprint"], today=TODAY
    )
    assert res["plan_id"] == "p1"
    assert res["applied_count"] == 2
    assert _session_km(conn, "fut1") == 7.0
    assert _session_km(conn, "past1") == 10.0
    assert load_profile(conn, "u1")["current_plan_id"] == "p_other"  # 不偷切当前计划


def test_apply_read_only_garmin_copies_and_switches(conn) -> None:
    sessions = [
        _mk_session("gp1", -3, "easy", 10.0),
        _mk_session("gfut1", 1, "easy", 10.0),
        _mk_session("gfut2", 2, "easy", 10.0),
    ]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    save_profile(conn, "u1", {"current_plan_id": "g1"})
    _add_run(conn, 1, -3, 5.0)  # ratio 5/10 = 0.5 → 0.7

    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)
    assert preview["requires_copy"] is True
    assert _plan_count(conn) == 1

    res = apply_plan_adjustment(
        conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY
    )
    new_id = res["plan_id"]
    assert new_id != "g1"
    assert res["applied_count"] == 2
    new_plan = plans.get_plan(conn, "u1", new_id)
    assert new_plan["read_only"] is False
    assert new_plan["source"] == "manual"
    assert load_profile(conn, "u1")["current_plan_id"] == new_id
    # 原 Garmin 计划完全未变
    assert _session_km(conn, "gfut1") == 10.0
    new_kms = sorted(
        s["distance_km"] for s in new_plan["sessions"] if s["date"] >= TODAY.isoformat()
    )
    assert new_kms == [7.0, 7.0]


def test_apply_fingerprint_mismatch_and_no_partial_copy(conn) -> None:
    sessions = [_mk_session("gfut1", 1, "easy", 10.0)]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)

    # preview 后补录一条回看期活动 → 指纹过期
    _add_run(conn, 99, -2, 8.0)
    with pytest.raises(FingerprintMismatchError):
        apply_plan_adjustment(
            conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY
        )
    assert _plan_count(conn) == 1  # 没留下副本
    assert _session_km(conn, "gfut1") == 10.0


def test_apply_rolls_back_everything_on_late_failure(conn, monkeypatch) -> None:
    sessions = [
        _mk_session("gp1", -3, "easy", 10.0),
        _mk_session("gfut1", 1, "easy", 10.0),
    ]
    _mk_plan(conn, "g1", sessions, read_only=1, source="garmin_scheduled")
    preview = preview_plan_adjustment(conn, "u1", "g1", "conservative", today=TODAY)

    def boom(*args, **kwargs):
        raise RuntimeError("injected failure before profile save")

    monkeypatch.setattr("boxgrid.plan_adjust.save_profile", boom)
    with pytest.raises(RuntimeError, match="injected failure"):
        apply_plan_adjustment(
            conn, "u1", "g1", "conservative", preview["base_fingerprint"], today=TODAY
        )
    # 回滚后：无新计划、原课次未改、无残留未提交事务
    assert _plan_count(conn) == 1
    assert _session_km(conn, "gfut1") == 10.0
    assert conn.in_transaction is False
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd product/server && uv run pytest tests/test_plan_adjust_db.py -v
```

Expected: 多个 FAIL（`ImportError: cannot import name 'preview_plan_adjustment'` 或 `AttributeError` / `TypeError` on `commit` kwarg）。

- [ ] **Step 3: 实施最小重构**

1. 修改 `product/server/boxgrid/profile_service.py` 的 `save_profile`（第 56–70 行附近）：签名改为 `def save_profile(conn, user_id: str, patch: dict[str, Any], commit: bool = True) -> dict[str, Any]:`，函数末尾改为：

```python
    if commit:
        conn.commit()
    return merged
```

2. 修改 `product/server/boxgrid/plans.py`：把原 `def copy_plan(`（约第 432–499 行）整体替换为下面两个函数；并在它们前面新增 `get_plan`：

```python
def get_plan(conn: sqlite3.Connection, user_id: str, plan_id: str) -> dict:
    row = _plan_row(conn, user_id, plan_id)
    return _plan_payload(conn, user_id, row)


def _copy_plan_rows(conn: sqlite3.Connection, user_id: str, plan_id: str) -> str:
    original = _plan_row(conn, user_id, plan_id)
    copy_id = f"manual:{user_id}:{uuid4().hex}"
    now = _now()
    conn.execute(
        """
        INSERT INTO training_plans (
          id, user_id, source, name, goal_type, race_date, target_time,
          start_date, end_date, current_week, status, external_id,
          read_only, raw_json, created_at, updated_at
        ) VALUES (?, ?, 'manual', ?, ?, ?, ?, ?, ?, ?, 'active', NULL, 0, NULL, ?, ?)
        """,
        (
            copy_id,
            user_id,
            f"{original['name']}{COPY_SUFFIX}",
            original["goal_type"],
            original["race_date"],
            original["target_time"],
            original["start_date"],
            original["end_date"],
            original["current_week"],
            now,
            now,
        ),
    )
    rows = conn.execute(
        """
        SELECT * FROM plan_sessions
        WHERE plan_id = ? AND user_id = ?
        ORDER BY date IS NULL, date, week_index, day_of_week, external_id
        """,
        (plan_id, user_id),
    ).fetchall()
    for position, row in enumerate(rows, start=1):
        conn.execute(
            """
            INSERT INTO plan_sessions (
              id, plan_id, user_id, week_index, day_of_week, date,
              session_type, distance_km, duration_min, target_pace,
              intensity, notes, source, external_id, confirmed,
              completed_activity_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?, ?, NULL, ?, ?)
            """,
            (
                f"{copy_id}:s{position:03d}",
                copy_id,
                user_id,
                row["week_index"],
                row["day_of_week"],
                row["date"],
                row["session_type"],
                row["distance_km"],
                row["duration_min"],
                row["target_pace"],
                row["intensity"],
                row["notes"],
                row["external_id"],
                row["confirmed"],
                now,
                now,
            ),
        )
    return copy_id


def copy_plan(
    conn: sqlite3.Connection, user_id: str, plan_id: str
) -> dict:
    with conn:
        copy_id = _copy_plan_rows(conn, user_id, plan_id)
    copied = _plan_row(conn, user_id, copy_id)
    return _plan_payload(conn, user_id, copied)
```

3. 修改 `product/server/boxgrid/plan_adjust.py` 顶部导入：
   - `from datetime import UTC, date, datetime, timedelta, tzinfo`（加入 `UTC`）
   - `from . import today as today_service`（放在相对导入组最前面，紧挨绝对导入组之后）
   - 把 `from .plan_match import RUNNING_TYPES` 改为 `from .plan_match import RUNNING_TYPES, match_plan_activities`
   - 把 `from .plans import SESSION_FIELDS` 改为 `from .plans import SESSION_FIELDS, _copy_plan_rows, get_plan`
   - 把 `from .profile_service import load_profile` 改为 `from .profile_service import load_profile, save_profile`

   文件末尾追加：

```python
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
    conn: sqlite3.Connection, user_id: str, plan_id: str, strategy: str,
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
    conn: sqlite3.Connection, user_id: str, plan_id: str, strategy: str,
    base_fingerprint: str, today: date | None = None,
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
        target_id = _copy_plan_rows(conn, user_id, plan_id) if read_only else plan_id
        target_snapshot = (
            load_snapshot(conn, user_id, target_id, day) if read_only else in_snapshot
        )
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
                    after["session_type"], after["distance_km"], after["duration_min"],
                    after["target_pace"], after["intensity"], after["notes"], now_iso,
                    change["session_id"], target_id, user_id,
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
```

- [ ] **Step 4: 运行测试与既有回归**

```bash
cd product/server && uv run pytest tests/test_plan_adjust_db.py tests/test_plan_adjust.py tests/test_plans_api.py tests/test_profile_service.py -v && uv run ruff check boxgrid/plan_adjust.py boxgrid/plans.py boxgrid/profile_service.py tests/test_plan_adjust_db.py
```

若 `tests/test_profile_service.py` 不存在，先 `ls tests/` 去掉该文件名再跑，并加跑 `tests/` 下与 profile 相关的现有测试文件。Expected: 全部 PASS，ruff 干净。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plans.py product/server/boxgrid/profile_service.py product/server/boxgrid/plan_adjust.py product/server/tests/test_plan_adjust_db.py
git commit -m "feat(plan): add atomic apply with fingerprint check and garmin copy"
```

---

### Task 5: HTTP 接口接线与接口测试

**Files:**
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_plan_adjust_api.py`

**Interfaces:**
- Consumes: Task 4 的 `plan_adjust.preview_plan_adjustment`、`plan_adjust.apply_plan_adjustment`、`plan_adjust.FingerprintMismatchError`；`conftest.py` 的 `client` fixture（已登录用户 `u_local`、cookie 名为 `auth.SESSION_COOKIE`）。
- Produces:
  - `POST /api/plans/{plan_id}/adjust/preview`：请求体可选 JSON `{"strategy": "conservative" | "catch_up"}`（缺省 `conservative`）。
  - `POST /api/plans/{plan_id}/adjust/apply`：请求体必填 `{"strategy": ..., "base_fingerprint": "<64位>"}`。
  - 错误码映射：`KeyError → 404 {"detail": "计划不存在"}`；`FingerprintMismatchError → 409`；`ValueError` 与 Pydantic 校验失败 → `422`。

- [ ] **Step 1: 写失败测试**

创建 `product/server/tests/test_plan_adjust_api.py`（**日期必须用与用户时区一致的本地今天**，避免 CI 时区差异导致 flake，参考 PR #9 的修法）：

```python
from __future__ import annotations

from datetime import date, timedelta

from boxgrid import db
from boxgrid.profile_service import load_profile
from boxgrid.today import local_today

NOW = "2026-12-20T00:00:00+00:00"


def _user_today(client) -> date:
    conn = db.connect(client.app.state.settings.db_path)
    try:
        profile = load_profile(conn, "u_local")
        return local_today(profile)
    finally:
        conn.close()


def _seed_plan(client, plan_id: str, read_only: bool = False, user_id: str = "u_local", status: str = "active", with_sessions: bool = True) -> None:
    today = _user_today(client)
    conn = db.connect(client.app.state.settings.db_path)
    try:
        if user_id != "u_local":
            conn.execute(
                "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
                (user_id, f"{user_id}@example.com", NOW),
            )
        conn.execute(
            "INSERT INTO training_plans (id, user_id, source, name, start_date, end_date,"
            " current_week, status, read_only, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (plan_id, user_id, "garmin_scheduled" if read_only else "generated_race",
             "接口测试计划", (today - timedelta(days=10)).isoformat(),
             (today + timedelta(days=60)).isoformat(), 1, status, 1 if read_only else 0, NOW, NOW),
        )
        if with_sessions:
            items = [
                (-4, "easy", 10.0, "easy"), (-3, "easy", 10.0, "easy"),
                (1, "easy", 10.0, "easy"), (2, "easy", 10.0, "easy"),
            ]
            for idx, (off, stype, km, inten) in enumerate(items, start=1):
                d = today + timedelta(days=off)
                conn.execute(
                    "INSERT INTO plan_sessions (id, plan_id, user_id, week_index, day_of_week,"
                    " date, session_type, distance_km, intensity, source, confirmed,"
                    " completed_activity_id, created_at, updated_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f"{plan_id}:s{idx}", plan_id, user_id, 1, d.isoweekday(),
                     d.isoformat(), stype, km, inten, "manual", 1, None, NOW, NOW),
                )
        conn.commit()
    finally:
        conn.close()


def _add_activity(client, external_id: str, days_ago: int, km: float) -> None:
    today = _user_today(client)
    local_day = today - timedelta(days=days_ago)
    started = f"{local_day.isoformat()}T08:00:00+08:00"
    conn = db.connect(client.app.state.settings.db_path)
    try:
        conn.execute(
            "INSERT INTO activities (user_id, source, external_id, started_at, sport,"
            " distance_m, created_at, updated_at) VALUES ('u_local', 'test', ?, ?, 'run', ?, ?, ?)",
            (external_id, started, km * 1000.0, NOW, NOW),
        )
        conn.commit()
    finally:
        conn.close()


def _get_km(client, session_id: str) -> float:
    conn = db.connect(client.app.state.settings.db_path)
    try:
        row = conn.execute("SELECT distance_km FROM plan_sessions WHERE id = ?", (session_id,)).fetchone()
        return row["distance_km"]
    finally:
        conn.close()


def test_adjust_requires_login(client) -> None:
    _seed_plan(client, "p1")
    client.cookies.clear()
    r = client.post("/api/plans/p1/adjust/preview", json={"strategy": "conservative"})
    assert r.status_code == 401
    r2 = client.post("/api/plans/p1/adjust/apply", json={"strategy": "conservative", "base_fingerprint": "0" * 64})
    assert r2.status_code == 401


def test_adjust_cross_user_plan_404(client) -> None:
    _seed_plan(client, "other_p", user_id="u_other")
    assert client.post("/api/plans/other_p/adjust/preview", json={}).status_code == 404
    assert client.post("/api/plans/other_p/adjust/apply", json={"strategy": "conservative", "base_fingerprint": "0" * 64}).status_code == 404
    assert client.post("/api/plans/missing_plan/adjust/preview", json={}).status_code == 404


def test_adjust_validation_errors(client) -> None:
    _seed_plan(client, "draft_p", status="draft")
    r = client.post("/api/plans/draft_p/adjust/preview", json={})
    assert r.status_code == 422

    _seed_plan(client, "empty_p", with_sessions=False)
    r2 = client.post("/api/plans/empty_p/adjust/preview", json={})
    assert r2.status_code == 422

    _seed_plan(client, "p_bad")
    assert client.post("/api/plans/p_bad/adjust/preview", json={"strategy": "hack"}).status_code == 422
    assert client.post("/api/plans/p_bad/adjust/apply", json={"strategy": "conservative"}).status_code == 422
    assert client.post("/api/plans/p_bad/adjust/apply", json={"strategy": "hack", "base_fingerprint": "0" * 64}).status_code == 422


def test_adjust_preview_and_apply_end_to_end(client) -> None:
    _seed_plan(client, "p_ok")
    _add_activity(client, "a1", 4, 10.0)
    _add_activity(client, "a2", 3, 2.0)  # 共 12km / 计划 20km = 0.6 → 0.7

    r_prev = client.post("/api/plans/p_ok/adjust/preview", json={})
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["strategy"] == "conservative"
    assert prev["requires_copy"] is False
    assert len(prev["base_fingerprint"]) == 64
    assert len(prev["changes"]) == 2
    assert _get_km(client, "p_ok:s3") == 10.0  # preview 未写库

    r_apply = client.post("/api/plans/p_ok/adjust/apply", json={
        "strategy": prev["strategy"], "base_fingerprint": prev["base_fingerprint"],
    })
    assert r_apply.status_code == 200, r_apply.text
    applied = r_apply.json()
    assert applied["applied_count"] == 2
    assert applied["plan_id"] == "p_ok"
    assert applied["plan"]["id"] == "p_ok"
    assert _get_km(client, "p_ok:s3") == 7.0
    assert _get_km(client, "p_ok:s4") == 7.0


def test_adjust_stale_fingerprint_returns_409(client) -> None:
    _seed_plan(client, "p_stale")
    _add_activity(client, "a1", 4, 6.0)
    prev = client.post("/api/plans/p_stale/adjust/preview", json={"strategy": "conservative"}).json()

    _add_activity(client, "a_new", 2, 12.0)
    r = client.post("/api/plans/p_stale/adjust/apply", json={
        "strategy": "conservative", "base_fingerprint": prev["base_fingerprint"],
    })
    assert r.status_code == 409
    assert "重新生成微调预览" in r.json()["detail"]
    assert _get_km(client, "p_stale:s3") == 10.0
```


- [ ] **Step 2: 运行测试确认失败**

```bash
cd product/server && uv run pytest tests/test_plan_adjust_api.py -v
```

Expected: 新用例 404/405 FAIL（路由未注册）。

- [ ] **Step 3: 修改 `api.py` 接入端点**

1. 在 `api.py` 顶部相对导入区把 `from . import assignments, auth, documents` 改为 `from . import assignments, auth, documents, plan_adjust`（若该行被 ruff/isort 排序要求，保持字母序：`assignments, auth, documents, plan_adjust`）。
2. 在 `class PlanCreateBody` 定义之后新增两个模型：

```python
class PlanAdjustPreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal["conservative", "catch_up"] = "conservative"


class PlanAdjustApplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal["conservative", "catch_up"]
    base_fingerprint: str = Field(min_length=64, max_length=64)
```

3. 在 `@router.post("/plans/generate/race")` 对应函数结束之后、`@router.post("/plans/{plan_id}/activate")` 之前插入：

```python
@router.post("/plans/{plan_id}/adjust/preview")
def preview_plan_adjust_endpoint(
    plan_id: str,
    body: PlanAdjustPreviewBody | None = None,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    strategy = body.strategy if body is not None else "conservative"
    try:
        return plan_adjust.preview_plan_adjustment(conn, user["id"], plan_id, strategy)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/adjust/apply")
def apply_plan_adjust_endpoint(
    plan_id: str,
    body: PlanAdjustApplyBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        return plan_adjust.apply_plan_adjustment(
            conn, user["id"], plan_id, body.strategy, body.base_fingerprint
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    except plan_adjust.FingerprintMismatchError as exc:
        raise HTTPException(
            status_code=409,
            detail="计划课表或完成情况已变化，请重新生成微调预览",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
```

- [ ] **Step 4: 运行接口测试与 ruff**

```bash
cd product/server && uv run pytest tests/test_plan_adjust_api.py tests/test_plan_adjust_db.py -v && uv run ruff check boxgrid/api.py boxgrid/plan_adjust.py tests/test_plan_adjust_api.py
```

Expected: 全部 PASS，ruff 干净。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/api.py product/server/tests/test_plan_adjust_api.py
git commit -m "feat(api): add plan adjustment preview and apply endpoints"
```

---

### Task 6: 前端 `api.js` 微调请求方法与 `plan-view.js` 预览渲染

**Files:**
- Modify: `product/web/api.js`（`request` 错误带 `status`；新增 `previewPlanAdjust` / `applyPlanAdjust`）
- Modify: `product/web/plan-view.js`（新增并导出 `renderAdjustPreview(payload)`）
- Test: `product/web/test/api.test.js`、`product/web/test/plan-view.test.js`

**Interfaces:**
- Consumes: Task 5 的两个后端端点契约（preview 返回 `{plan_id, strategy, window, requires_copy, base_fingerprint, changes, meta}`）。
- Produces:
  - `BoxGridAPI.previewPlanAdjust(planId: string, strategy: string) -> Promise<object>`
  - `BoxGridAPI.applyPlanAdjust(planId: string, body: {strategy: string, base_fingerprint: string}) -> Promise<object>`
  - 非 2xx 响应抛出的 `Error` 带数值属性 `.status`（401 仍跳 `/login`，`.status` 也一并附上）。
  - `PlanView.renderAdjustPreview(payload: object) -> string`（纯字符串 HTML，所有动态文本经 `esc` 转义）。

- [ ] **Step 1: 写失败测试**

在 `product/web/test/api.test.js` 末尾追加（不改动原 `loadApi`，单独加一个自定义 fetch 的加载函数）：

```javascript
function loadApiWithFetch(fetchImpl) {
  const context = {
    self: {},
    window: { location: { href: '' } },
    FormData: function () { this.append = function () {}; },
    fetch: fetchImpl,
  };
  vm.runInNewContext(source, context);
  return { api: context.self.BoxGridAPI, context };
}

test('plan adjust APIs post to expected endpoints with strategy and fingerprint', async () => {
  const calls = [];
  const { api } = loadApiWithFetch(async (url, options) => {
    calls.push({ url, options });
    return { ok: true, status: 200, text: async () => '{"ok":true}' };
  });
  await api.previewPlanAdjust('p/1', 'catch_up');
  await api.applyPlanAdjust('p/1', { strategy: 'catch_up', base_fingerprint: 'abc123' });
  assert.equal(calls[0].url, '/api/plans/p%2F1/adjust/preview');
  assert.equal(calls[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].options.body), { strategy: 'catch_up' });
  assert.equal(calls[1].url, '/api/plans/p%2F1/adjust/apply');
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    strategy: 'catch_up', base_fingerprint: 'abc123',
  });
});

test('request errors expose http status code', async () => {
  const { api } = loadApiWithFetch(async () => ({
    ok: false,
    status: 409,
    json: async () => ({ detail: '计划课表或完成情况已变化，请重新生成微调预览' }),
  }));
  let caught = null;
  try {
    await api.applyPlanAdjust('p1', { strategy: 'conservative', base_fingerprint: '0'.repeat(64) });
  } catch (error) {
    caught = error;
  }
  assert.ok(caught, 'expected rejection');
  assert.equal(caught.status, 409);
  assert.ok(caught.message.includes('重新生成微调预览'));
});
```

在 `product/web/test/plan-view.test.js` 末尾追加（顶部已有 `const P = require('../plan-view.js');`，直接用 `P`，不重复 require）：

```javascript
test('renderAdjustPreview escapes user text and renders diff rows', () => {
  const html = P.renderAdjustPreview({
    requires_copy: true,
    changes: [{
      session_id: 's1',
      date: '2026-12-31',
      before: { session_type: 'tempo', distance_km: 10.0, duration_min: null, target_pace: '4:45-4:50', intensity: 'hard', notes: '<script>alert(1)</script>' },
      after: { session_type: 'easy', distance_km: 7.0, duration_min: null, target_pace: '5:30-6:00', intensity: 'easy', notes: '轻松跑' },
      reasons: ['过去 7 天完成率偏低 <script>x</script>'],
    }],
    meta: { past_planned_km: 20.0, past_actual_km: 12.0, completion_ratio: 0.6, orig_future_km: 20.0, new_future_km: 14.0, warnings: ['警告 <b>加粗</b>'], message: null },
  });
  assert.ok(!html.includes('<script>alert(1)</script>'));
  assert.ok(!html.includes('<script>x</script>'));
  assert.ok(!html.includes('<b>加粗</b>'));
  assert.ok(html.includes('节奏跑'));
  assert.ok(html.includes('轻松跑'));
  assert.ok(html.includes('60%'));
  assert.ok(html.includes('data-label="原计划"'));
  assert.ok(html.includes('复制可编辑副本'));
});

test('renderAdjustPreview empty changes renders message without fake rows', () => {
  const html = P.renderAdjustPreview({
    requires_copy: false,
    changes: [],
    meta: { past_planned_km: 0, past_actual_km: 0, completion_ratio: null, orig_future_km: 12.0, new_future_km: 12.0, warnings: [], message: '未来 7 天课表已符合近期完成情况，无需调整' },
  });
  assert.ok(html.includes('无需调整'));
  assert.ok(!html.includes('data-adjust-session='));
});
```

- [ ] **Step 2: 运行测试确认失败**

```bash
node --test product/web/test/api.test.js product/web/test/plan-view.test.js
```

Expected: 新增 5 个用例 FAIL（`api.previewPlanAdjust is not a function` / `P.renderAdjustPreview is not a function` / `caught.status` 为 undefined）。

- [ ] **Step 3: 实现 `api.js` 与 `plan-view.js` 改动**

1. `product/web/api.js`：
   - `request` 非 ok 分支的 `throw new Error(detail || ('请求失败：' + response.status));` 替换为：

```javascript
      const err = new Error(detail || ('请求失败：' + response.status));
      err.status = response.status;
      throw err;
```

   - 在 `generateRacePlan` 方法定义之后新增：

```javascript
    previewPlanAdjust: function (planId, strategy) {
      return request('/api/plans/' + encodeURIComponent(planId) + '/adjust/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ strategy: strategy || 'conservative' }),
      });
    },
    applyPlanAdjust: function (planId, body) {
      return request('/api/plans/' + encodeURIComponent(planId) + '/adjust/apply', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          strategy: body && body.strategy ? body.strategy : 'conservative',
          base_fingerprint: body && body.base_fingerprint ? body.base_fingerprint : '',
        }),
      });
    },
```

2. `product/web/plan-view.js`：在 `renderWeek` 之前（或其他渲染函数之间）新增下面两个内部函数，并在文件末尾 `return { ... }` 导出对象中加一行 `renderAdjustPreview: renderAdjustPreview,`：

```javascript
  function describeAdjustSession(item) {
    const s = item && typeof item === 'object' ? item : {};
    const type = SESSION_TEXT[s.session_type] || text(s.session_type) || '训练';
    const km = numberText(s.distance_km);
    const kmText = km ? ' ' + km + ' km' : '';
    const pace = text(s.target_pace);
    return type + kmText + (pace ? ' @ ' + pace : '');
  }

  function renderAdjustPreview(payload) {
    if (!payload || typeof payload !== 'object') return '';
    const meta = payload.meta && typeof payload.meta === 'object' ? payload.meta : {};
    const changes = Array.isArray(payload.changes) ? payload.changes : [];
    const warnings = Array.isArray(meta.warnings) ? meta.warnings : [];
    const ratioText = typeof meta.completion_ratio === 'number' && Number.isFinite(meta.completion_ratio)
      ? Math.round(meta.completion_ratio * 100) + '%'
      : '—';

    const summary = (
      '<p class="plan__meta">' +
        '过去 7 天完成率 ' + esc(ratioText) +
        ' · 计划跑量 ' + esc(numberText(meta.past_planned_km) || '0') + ' km' +
        ' / 实际 ' + esc(numberText(meta.past_actual_km) || '0') + ' km' +
        ' · 未来 7 天跑量 ' + esc(numberText(meta.orig_future_km) || '0') +
        ' → ' + esc(numberText(meta.new_future_km) || '0') + ' km' +
      '</p>'
    );

    const copyNote = payload.requires_copy
      ? '<p class="plan__note">当前为 Garmin 只读计划：确认后将自动复制可编辑副本、应用微调并设为当前计划，原 Garmin 计划保持不变。</p>'
      : '';

    const warningHtml = warnings.length
      ? '<ul class="plan-check__reasons">' + warnings.map(function (w) {
          return '<li>' + esc(w) + '</li>';
        }).join('') + '</ul>'
      : '';

    let bodyHtml = '';
    if (changes.length) {
      const rows = changes.map(function (c) {
        const item = c && typeof c === 'object' ? c : {};
        const reasons = Array.isArray(item.reasons) ? item.reasons.join('；') : '';
        return (
          '<tr class="plan-session" data-adjust-session="' + esc(item.session_id) + '">' +
            '<td data-label="日期">' + esc(item.date || '—') + '</td>' +
            '<td data-label="原计划">' + esc(describeAdjustSession(item.before)) + '</td>' +
            '<td data-label="微调后">' + esc(describeAdjustSession(item.after)) + '</td>' +
            '<td data-label="调整原因">' + esc(reasons || '建议参考') + '</td>' +
          '</tr>'
        );
      }).join('');
      bodyHtml = (
        '<div class="plan-week-wrap"><table class="plan-week">' +
          '<thead><tr><th>日期</th><th>原计划</th><th>微调后</th><th>调整原因</th></tr></thead>' +
          '<tbody>' + rows + '</tbody></table></div>'
      );
    } else {
      bodyHtml = '<p class="muted">' + esc(meta.message || '未来 7 天课表已符合近期完成情况，无需调整') + '</p>';
    }

    return '<div class="plan-adjust__preview">' + summary + copyNote + warningHtml + bodyHtml + '</div>';
  }
```

- [ ] **Step 4: 运行测试确认通过**

```bash
node --test product/web/test/api.test.js product/web/test/plan-view.test.js
```

Expected: 两个文件全部 PASS。

- [ ] **Step 5: Commit**

```bash
git add product/web/api.js product/web/plan-view.js product/web/test/api.test.js product/web/test/plan-view.test.js
git commit -m "feat(web): add plan adjustment api helpers and preview renderer"
```

---

### Task 7: 前端 `plan.html` 面板与 `plan.js` 状态机及控制器测试

**Files:**
- Modify: `product/web/plan.html`
- Modify: `product/web/plan.js`
- Test: `product/web/test/plan-controller.test.js`、`product/web/test/plan-html.test.js`

**Interfaces:**
- Consumes: Task 6 的 `API.previewPlanAdjust`、`API.applyPlanAdjust`、`View.renderAdjustPreview`；`plan.js` 现有 `state`、`el`、`setStatus`、`renderPlan`、`load`、`loadCheck`、`loadPlans`、`updateGenerationButtons`、`bind`。
- Produces:
  - `plan.js` 内部函数（测试通过 `__planTest` 调用）：`previewAdjust() -> Promise<void>`、`applyAdjust() -> Promise<void>`、`setAdjustStrategy(strategy) -> Promise<void>`、`renderAdjustPanel() -> void`、`closeAdjustPreview() -> void`。
  - `state.adjust` 结构：`{ strategy: 'conservative', preview: null, loading: false, applying: false, dirtyStrategy: false }`。
  - `plan.html` 静态元素 ID：`#plan-adjust-panel`、`#adjust-strategy-conservative`、`#adjust-strategy-catch_up`、`#adjust-preview-btn`、`#adjust-apply-btn`、`#adjust-close-btn`、`#adjust-status`、`#plan-adjust-preview`。

- [ ] **Step 1: 修改测试注入钩子并写失败测试**

1. 在 `product/web/test/plan-controller.test.js` 第 11 行附近的 `source = original.replace(...)` 中，把导出字符串改为包含微调函数（其余部分不动）：

```javascript
  '  window.__planTest = { state, generateWeek, generateRace, confirmDraft, validatePlanFile, previewAdjust, applyAdjust, setAdjustStrategy };\n\n' +
```

2. 在 `product/web/test/plan-controller.test.js` 末尾追加：

```javascript
function adjustPreviewFixture(overrides) {
  return Object.assign({
    plan_id: 'p1',
    strategy: 'conservative',
    requires_copy: false,
    base_fingerprint: 'fp-conservative',
    changes: [{
      session_id: 's1', date: '2027-01-01',
      before: { session_type: 'easy', distance_km: 10, duration_min: null, target_pace: '5:30-6:00', intensity: 'easy', notes: '轻松跑' },
      after: { session_type: 'easy', distance_km: 7, duration_min: null, target_pace: '5:30-6:00', intensity: 'easy', notes: '轻松跑' },
      reasons: ['建议参考近期完成情况'],
    }],
    meta: { past_planned_km: 20, past_actual_km: 12, completion_ratio: 0.6, orig_future_km: 10, new_future_km: 7, warnings: [], message: null },
  }, overrides || {});
}

const adjustViewStub = {
  renderAdjustPreview: (p) => '<div class="stub-adjust">' + p.changes.length + ':' + p.strategy + '</div>',
};

test('previewAdjust requests current strategy and renders changes', async () => {
  const calls = [];
  const { controller, nodes } = loadController({
    previewPlanAdjust: async (planId, strategy) => {
      calls.push({ planId, strategy });
      return adjustPreviewFixture({ strategy });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1', name: '测试计划' };
  await controller.previewAdjust();
  assert.deepEqual(calls, [{ planId: 'p1', strategy: 'conservative' }]);
  assert.equal(controller.state.adjust.dirtyStrategy, false);
  assert.ok(nodes['plan-adjust-preview'].innerHTML.includes('1:conservative'));
  assert.equal(nodes['adjust-apply-btn'].hidden, false);
  assert.equal(nodes['adjust-apply-btn'].disabled, false);
});

test('mode switch marks dirty and keeps confirm disabled until new preview returns', async () => {
  let resolveNext = null;
  const calls = [];
  const { controller, nodes } = loadController({
    previewPlanAdjust: (planId, strategy) => {
      calls.push(strategy);
      return new Promise((resolve) => { resolveNext = () => resolve(adjustPreviewFixture({ strategy, base_fingerprint: 'fp2' })); });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture();
  const pending = controller.setAdjustStrategy('catch_up');
  assert.equal(controller.state.adjust.loading, true);
  assert.equal(controller.state.adjust.dirtyStrategy, true);
  assert.equal(nodes['adjust-apply-btn'].disabled, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0], 'catch_up');

  resolveNext();
  await pending;
  assert.equal(controller.state.adjust.loading, false);
  assert.equal(controller.state.adjust.dirtyStrategy, false);
  assert.equal(controller.state.adjust.preview.strategy, 'catch_up');
  assert.equal(nodes['adjust-apply-btn'].disabled, false);
});

test('previewAdjust ignores concurrent clicks', async () => {
  let calls = 0;
  let resolveReq = null;
  const { controller } = loadController({
    previewPlanAdjust: () => {
      calls += 1;
      return new Promise((resolve) => { resolveReq = resolve; });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  const first = controller.previewAdjust();
  const second = controller.previewAdjust();
  resolveReq(adjustPreviewFixture());
  await Promise.all([first, second]);
  assert.equal(calls, 1);
});

test('applyAdjust in-place refresh keeps plan id and updates plan', async () => {
  const { controller, nodes } = loadController({
    applyPlanAdjust: async (planId, body) => ({
      applied_count: 1, strategy: body.strategy, plan_id: 'p1',
      plan: { id: 'p1', name: '原地已更新', sessions: [] },
      changes: [{ session_id: 's1' }],
    }),
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [] }),
  }, adjustViewStub);
  controller.state.plan = { id: 'p1', name: '旧计划', sessions: [] };
  controller.state.adjust.preview = adjustPreviewFixture();
  await controller.applyAdjust();
  assert.equal(controller.state.adjust.preview, null);
  assert.equal(controller.state.plan.name, '原地已更新');
  assert.ok(nodes['plan-status'].textContent.includes('已应用 1 处微调'));
});

test('applyAdjust copy response reloads active plan and switches to new plan id', async () => {
  const { controller } = loadController({
    applyPlanAdjust: async () => ({
      applied_count: 2, strategy: 'conservative', plan_id: 'copy-new',
      plan: { id: 'copy-new', name: '副本', sessions: [] }, changes: [],
    }),
    getActivePlan: async () => ({ plan: { id: 'copy-new', name: '副本', sessions: [] } }),
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [{ id: 'copy-new', status: 'active' }, { id: 'g1', status: 'active' }] }),
  }, adjustViewStub);
  controller.state.plan = { id: 'g1', name: 'Garmin' };
  controller.state.adjust.preview = adjustPreviewFixture({ plan_id: 'g1' });
  await controller.applyAdjust();
  assert.equal(controller.state.plan.id, 'copy-new');
  assert.equal(controller.state.adjust.preview, null);
});

test('applyAdjust 409 auto refreshes preview without auto re-applying', async () => {
  let applyCalls = 0;
  let previewCalls = 0;
  const { controller } = loadController({
    applyPlanAdjust: async () => {
      applyCalls += 1;
      throw Object.assign(new Error('conflict'), { status: 409 });
    },
    previewPlanAdjust: async () => {
      previewCalls += 1;
      return adjustPreviewFixture({ base_fingerprint: 'fp-after-409' });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture({ base_fingerprint: 'fp-old' });
  await controller.applyAdjust();
  assert.equal(applyCalls, 1);
  assert.equal(previewCalls, 1);
  assert.equal(controller.state.adjust.applying, false);
  assert.equal(controller.state.adjust.preview.base_fingerprint, 'fp-after-409');
  assert.equal(controller.state.adjust.dirtyStrategy, false);
});

test('applyAdjust non-409 failure keeps preview and allows retry', async () => {
  const { controller, nodes } = loadController({
    applyPlanAdjust: async () => { throw new Error('网络波动'); },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture();
  await controller.applyAdjust();
  assert.ok(controller.state.adjust.preview);
  assert.equal(controller.state.adjust.applying, false);
  assert.equal(nodes['adjust-apply-btn'].disabled, false);
  assert.equal(nodes['adjust-status'].textContent, '网络波动');
});

test('applyAdjust refuses to submit dirtyStrategy or empty changes', async () => {
  let applyCalls = 0;
  const { controller } = loadController({
    applyPlanAdjust: async () => { applyCalls += 1; return {}; },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture();
  controller.state.adjust.dirtyStrategy = true;
  await controller.applyAdjust();
  controller.state.adjust.dirtyStrategy = false;
  controller.state.adjust.preview = adjustPreviewFixture({ changes: [] });
  await controller.applyAdjust();
  assert.equal(applyCalls, 0);
});
```

在 `product/web/test/plan-html.test.js` 末尾追加：

```javascript
test('plan HTML contains static plan adjust panel with clean cache versions', () => {
  for (const id of [
    'plan-adjust-panel', 'adjust-strategy-conservative', 'adjust-strategy-catch_up',
    'adjust-preview-btn', 'adjust-apply-btn', 'adjust-close-btn', 'adjust-status',
    'plan-adjust-preview',
  ]) {
    assert.ok(html.includes('id="' + id + '"'), id + ' missing');
  }
  assert.match(html, /id="plan-adjust-panel"[^>]*hidden/);
  const versions = Array.from(html.matchAll(/\?v=([^"']+)/g)).map((m) => m[1]);
  assert.ok(versions.length > 0);
  assert.ok(versions.every((v) => v === versions[0]), 'all asset cache versions must match');
});
```

- [ ] **Step 2: 运行测试确认失败**

```bash
node --test product/web/test/plan-controller.test.js product/web/test/plan-html.test.js
```

Expected: 新增用例 FAIL（`previewAdjust` 未定义导致 `controller.previewAdjust is not a function`；`plan-html.test.js` 断言 `id="plan-adjust-panel"` 找不到）。

- [ ] **Step 3: 修改 `plan.html` 与 `plan.js`**

1. `product/web/plan.html`：
   - 在 `<div id="plan-check"></div>` 之后、`我的计划` 那个 `<section class="panel">` 之前插入：

```html
    <section class="panel" id="plan-adjust-panel" hidden>
      <div class="panel__head">
        <h2>按完成情况微调</h2>
        <p>参考过去 7 天完成与漏跑情况，预览未来 7 天调整；确认后才会写入计划。</p>
      </div>
      <div class="panel__body">
        <div class="plan-tools__row" role="radiogroup" aria-label="微调模式">
          <label class="check"><input id="adjust-strategy-conservative" type="radio" name="adjust-strategy" value="conservative" checked> 保守恢复（不硬补课，防追量）</label>
          <label class="check"><input id="adjust-strategy-catch_up" type="radio" name="adjust-strategy" value="catch_up"> 顺延补课（有空档时最多补 1 节强度/长距离）</label>
        </div>
        <div class="plan-tools__row">
          <button id="adjust-preview-btn" class="btn btn--ghost" type="button">生成微调预览</button>
          <button id="adjust-apply-btn" class="btn btn--small" type="button" hidden disabled>确认应用微调</button>
          <button id="adjust-close-btn" class="btn btn--small btn--ghost" type="button" hidden>收起预览</button>
        </div>
        <p id="adjust-status" class="status" role="status"></p>
        <div id="plan-adjust-preview"></div>
      </div>
    </section>
```

   - 把文件里全部 5 处 `?v=20261230b` 统一替换为 `?v=20261231a`。

2. `product/web/plan.js`：
   - 在 `state` 对象的 `busy: false,` 前加：

```javascript
    adjust: {
      strategy: 'conservative',
      preview: null,
      loading: false,
      applying: false,
      dirtyStrategy: false,
    },
```

   - 在 `renderPlan()` 函数末尾（`listHost` 赋值块之后）调用一次 `renderAdjustPanel();`。
   - 修改 `updateGenerationButtons()` 中的两处 `week.disabled = state.busy;` / `race.disabled = state.busy;` 改为 `state.busy || state.adjust.loading || state.adjust.applying`。
   - 在 `updateGenerationButtons()` 之后插入以下函数（注意 `renderAdjustPanel` 不调用 `renderPlan`，避免循环）：

```javascript
  function setAdjustStatus(message, kind) {
    const node = el('adjust-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
    if (typeof node.setAttribute === 'function') {
      node.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    }
  }

  function renderAdjustPanel() {
    const a = state.adjust;
    const panel = el('plan-adjust-panel');
    if (panel) panel.hidden = !state.plan;

    const busy = a.loading || a.applying || state.busy;
    const previewBtn = el('adjust-preview-btn');
    if (previewBtn) {
      previewBtn.disabled = busy || !state.plan;
      previewBtn.textContent = a.loading ? '正在生成预览…' : '生成微调预览';
    }
    const rc = el('adjust-strategy-conservative');
    if (rc) {
      rc.disabled = busy;
      rc.checked = a.strategy === 'conservative';
    }
    const rk = el('adjust-strategy-catch_up');
    if (rk) {
      rk.disabled = busy;
      rk.checked = a.strategy === 'catch_up';
    }
    const applyBtn = el('adjust-apply-btn');
    if (applyBtn) {
      const count = a.preview && Array.isArray(a.preview.changes) ? a.preview.changes.length : 0;
      applyBtn.hidden = !a.preview;
      applyBtn.disabled = !a.preview || count === 0 || busy || a.dirtyStrategy;
      applyBtn.textContent = a.applying
        ? '正在应用微调…'
        : '确认应用微调（' + count + ' 处变更）';
    }
    const closeBtn = el('adjust-close-btn');
    if (closeBtn) closeBtn.hidden = !a.preview;
    const host = el('plan-adjust-preview');
    if (host) host.innerHTML = a.preview ? View.renderAdjustPreview(a.preview) : '';
    updateGenerationButtons();
  }

  async function previewAdjust() {
    const a = state.adjust;
    if (a.loading || a.applying || state.busy || !state.plan || !state.plan.id) return;
    const planId = state.plan.id;
    a.loading = true;
    setAdjustStatus('正在生成微调预览…');
    renderAdjustPanel();
    try {
      const payload = await API.previewPlanAdjust(planId, a.strategy);
      if (payload && payload.strategy && payload.strategy !== a.strategy) {
        a.dirtyStrategy = true;
      } else {
        a.preview = payload;
        a.dirtyStrategy = false;
        setAdjustStatus('');
      }
    } catch (error) {
      a.dirtyStrategy = true;
      setAdjustStatus(error && error.message ? error.message : '微调预览生成失败，请稍后重试', 'error');
    } finally {
      a.loading = false;
      renderAdjustPanel();
    }
  }

  function setAdjustStrategy(strategy) {
    if (strategy !== 'conservative' && strategy !== 'catch_up') return Promise.resolve();
    if (state.adjust.loading || state.adjust.applying) return Promise.resolve();
    state.adjust.strategy = strategy;
    state.adjust.dirtyStrategy = true;
    return previewAdjust();
  }

  function closeAdjustPreview() {
    if (state.adjust.loading || state.adjust.applying) return;
    state.adjust.preview = null;
    state.adjust.dirtyStrategy = false;
    setAdjustStatus('');
    renderAdjustPanel();
  }

  async function applyAdjust() {
    const a = state.adjust;
    const preview = a.preview;
    if (!preview || a.loading || a.applying || state.busy) return;
    if (a.dirtyStrategy || !Array.isArray(preview.changes) || !preview.changes.length) return;
    a.applying = true;
    setAdjustStatus('正在应用微调…');
    renderAdjustPanel();
    try {
      const result = await API.applyPlanAdjust(preview.plan_id, {
        strategy: preview.strategy,
        base_fingerprint: preview.base_fingerprint,
      });
      const count = result && typeof result.applied_count === 'number' ? result.applied_count : 0;
      const copied = result && result.plan_id && result.plan_id !== preview.plan_id;
      a.preview = null;
      a.dirtyStrategy = false;
      if (copied) {
        await load();
      } else {
        if (result && result.plan) {
          state.plan = result.plan;
          state.currentPlanId = state.plan.id;
        }
        await loadCheck();
        renderPlan();
        await loadPlans();
      }
      setStatus('已应用 ' + count + ' 处微调');
      setAdjustStatus('已应用 ' + count + ' 处微调');
    } catch (error) {
      if (error && error.status === 409) {
        a.preview = null;
        a.dirtyStrategy = true;
        a.applying = false;
        setAdjustStatus('计划课表或完成情况已更新，正在刷新预览…');
        renderAdjustPanel();
        await previewAdjust();
        if (!state.adjust.dirtyStrategy && state.adjust.preview) {
          setAdjustStatus('课表或完成情况已更新，请核对新预览后再次确认。');
        }
      } else {
        setAdjustStatus(error && error.message ? error.message : '微调应用失败，请稍后重试', 'error');
      }
    } finally {
      a.applying = false;
      renderAdjustPanel();
    }
  }
```

   - 在 `bind()` 内（`const manual = el('manual-entry'); ...` 附近任意位置）追加事件绑定：

```javascript
    const adjustPreviewBtn = el('adjust-preview-btn');
    if (adjustPreviewBtn) adjustPreviewBtn.addEventListener('click', function () {
      previewAdjust();
    });
    const adjustApplyBtn = el('adjust-apply-btn');
    if (adjustApplyBtn) adjustApplyBtn.addEventListener('click', function () {
      applyAdjust();
    });
    const adjustCloseBtn = el('adjust-close-btn');
    if (adjustCloseBtn) adjustCloseBtn.addEventListener('click', closeAdjustPreview);
    const adjustConservative = el('adjust-strategy-conservative');
    if (adjustConservative) adjustConservative.addEventListener('change', function () {
      setAdjustStrategy('conservative');
    });
    const adjustCatchUp = el('adjust-strategy-catch_up');
    if (adjustCatchUp) adjustCatchUp.addEventListener('change', function () {
      setAdjustStrategy('catch_up');
    });
```

- [ ] **Step 4: 运行前端测试确认通过**

```bash
node --test product/web/test/plan-controller.test.js product/web/test/plan-html.test.js product/web/test/plan-view.test.js product/web/test/api.test.js
```

Expected: 全部 PASS（包括原有 plan-controller 用例——注意 `renderAdjustPanel` 在 `state.plan` 为 null 时把 `panel.hidden = true`，不影响原用例的 `plan-current` 断言）。

- [ ] **Step 5: Commit**

```bash
git add product/web/plan.html product/web/plan.js product/web/test/plan-controller.test.js product/web/test/plan-html.test.js
git commit -m "feat(web): add plan adjustment panel and confirm workflow"
```

---

### Task 8: 全量质量门禁、文档同步与 PR 准备

**Files:**
- Modify（仅当 README 描述过时）：`product/README.md` 第 283 行附近「T2 滚动 7 天与 T3 比赛周期生成均已实现并接入前端入口；T3.1 按完成情况微调尚未实现。」
- Check: `docs/superpowers/specs/2026-12-31-plan-auto-adjust-design.md`

**Interfaces:**
- Consumes: Tasks 1–7 全部交付物。
- Produces: 通过本地质检和 GitHub CI 的分支 `feat/plan-adjust` 与远端 PR。

- [ ] **Step 1: 更新 `product/README.md` 中的 T3.1 状态说明**

把 `product/README.md` 里「T2 滚动 7 天与 T3 比赛周期生成均已实现并接入前端入口；T3.1 按完成情况微调尚未实现。」更新为：

`T2 滚动 7 天与 T3 比赛周期生成均已实现并接入前端入口；T3.1 按完成情况微调（未来 7 天保守恢复 / 顺延补课预览确认、Garmin 只读计划复制副本应用）已实现。`

注意 `product/README.md` 当前不在跑鞋型号库计划的 File Map 里；若打开时发现该文件已被上游 `origin/main` 改动，先 rebase/merge 最新 `origin/main` 再改对应句子。

- [ ] **Step 2: 同步最新 `origin/main` 并解决潜在冲突**

```bash
git fetch origin
git merge origin/main --no-edit
```

- 若另一个会话的跑鞋型号库 PR 已先合并进 `main`，合并时可能在 `product/server/boxgrid/api.py` 或 `product/web/api.js` 出现 import/相邻插入冲突。解决原则：两边功能都保留，不删除任何跑鞋型号库的导入/方法；解决后必须重跑 `bash scripts/quality.sh`。
- 若 `origin/main` 没有新提交，`git merge` 直接输出 `Already up to date.`。

- [ ] **Step 3: 跑全量质量门禁 `scripts/quality.sh`**

```bash
bash scripts/quality.sh
```

Expected（逐项确认）：
- `ruff check` 无报错；`pytest` 全部通过（含覆盖率报告）；`node --check` 无语法错误。
- `node --test product/web/test/*.test.js` 全绿（含新增用例）。
- `node test/engine.test.js` 与 `node mp/test/store.test.js` 全绿（`quality.sh` 已自动用 `SEED_PUBLIC_ONLY=1` 生成公共种子，不会破坏本机私有种子文件）。
- `mypy` / `bandit` 若出现**本次新增代码**引入的错误，顺手修掉；既有历史软失败按 `quality.sh` 原有策略（脚本内已 `|| echo`/`|| true`）处理，不借机改无关代码。

- [ ] **Step 4: Commit 文档更新（若 Step 1 有改动）并推送分支**

```bash
git status --porcelain
git add product/README.md
git commit -m "docs(readme): mark T3.1 plan auto-adjustment as implemented"
git push -u origin feat/plan-adjust
```

（若 Step 1 无改动或已提交，`git commit` 无变更时可跳过。）

- [ ] **Step 5: 创建 GitHub PR 并检查 CodeRabbit 与 CI**

```bash
gh pr create --repo Golden0Voyager/auto-training --base main --head feat/plan-adjust \
  --title "feat(plan): add T3.1 completion-based plan adjustment with preview" \
  --body "## 概述\n实现 T3.1 按完成情况自动微调课表：\n- 未来 7 天双模式（保守恢复 / 顺延补课），逐课 diff 预览，用户确认后写回\n- 快照 SHA-256 指纹防竞态（409 自动重拉预览）与 BEGIN IMMEDIATE 单事务原子写回\n- Garmin 只读计划确认时复制可编辑副本并设为当前计划，原快照不变\n\n设计文档：docs/superpowers/specs/2026-12-31-plan-auto-adjust-design.md\n实施计划：docs/superpowers/plans/2026-12-31-plan-auto-adjust.md\n\n## 测试\n- 后端 pytest 新增纯规则、事务回滚与 API 用例\n- 前端 node:test 新增渲染、XSS 转义、409 恢复与并发互斥用例\n- scripts/quality.sh 全量通过"
gh pr checks --repo Golden0Voyager/auto-training --watch
```

- 分支保护要求 `backend`、`web` 两个检查 SUCCESS。CodeRabbit 若未在 0 star 公开库上自动触发，在 PR 评论区发送 `@coderabbitai review`（用 `gh pr comment <PR号> --body "@coderabbitai review"`）。
- CodeRabbit 提出的合理问题在当前分支修代码 → 补测试 → 推送新 commit；CodeRabbit 的误判用回复说明理由，不盲目照抄。
- 分支保护要求 PR 合并且 0 审批即可自合并。合并前先确认用户是否要直接合并 PR（用户在本会话此前习惯自己拍板合并节奏），得到确认后再 `gh pr merge --merge`。
- 合并后清理 worktree 前先确认本地没有遗留未提交变更（用 `git worktree remove`；不要强行删除别人的文件）。
