# 盒练 T1 计划优先 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 BoxGrid 从鞋矩阵首页改成计划优先 T1：3 问 onboarding、Garmin 计划/课表同步、图片/PDF 整份计划上传确认、周检查、今日穿鞋；T2/T3 后续。

**Architecture:** FastAPI + SQLite + vanilla JS。新增 profile/plan/classification/check/today 模块；计划解析走 OpenAI-compatible 视觉适配层；跑鞋推荐仍由浏览器里的 `assets/engine.js` + `matrix.js` 计算，后端只返回 `shoe_role`。现有活动、鞋柜、矩阵、导出/删除保留。

**Tech Stack:** Python 3.12、FastAPI、SQLite、httpx、pypdf、pypdfium2、pytest、vanilla JS、node:test。

**Spec:** `docs/superpowers/specs/2026-12-26-plan-first-v2-design.md`

## Global Constraints

- T1 只接 Garmin；不接 COROS/Apple Health。
- 不做 AI 对话教练；不做医疗诊断/伤病预测/防伤承诺。
- 信息架构：今天 / 计划 / 鞋柜 / 我的；鞋矩阵不再是首页。
- 上传计划必须解析成「可编辑表格 → 用户确认」后才生效。
- 视觉解析 provider 用 OpenAI-compatible 适配层；配置从 `VISION_BASE_URL`、`VISION_API_KEY`、`VISION_MODEL` 读取。
- 计划检查用确定性规则；数据不足时显示「数据不足」，不编结论。
- 所有日期按用户 `timezone`（默认 `Asia/Shanghai`）解释。
- 现有 `activities`、`gear_items`、`user_shoes`、`shoe_assignments`、`connections` 不破坏；旧用户首次进入走 onboarding。
- 不长期保存上传原图/原 PDF；解析后只存结构化计划。
- 每个任务先写失败测试，再实现，最后 commit。
- 文案用「建议/参考/负荷变化」，不用「会受伤/防止受伤」。

## Review Focus

1. **新用户没有手表、没有计划**：onboarding 可跳过手表；今日页必须给「上传计划」或「生成今天」，不能空崩溃。测试：`test_today_generates_for_new_user`。
2. **Garmin 只有力量课/没有跑步计划**：同步成功但 `running_sessions=0`，UI 要引导上传计划，不能给假的跑步检查。测试：`test_plan_sync_strength_only_prompts_upload`。
3. **上传计划解析残缺/垃圾**：不能自动生效；必须进确认表格或手动填表。测试：`test_upload_invalid_draft_requires_manual`。
4. **跨日/时区**：用户在 Asia/Shanghai 的「今天」必须取本地日期，不能按服务器 UTC 取错课。测试：`test_today_uses_profile_timezone`。
5. **实际分类缺失/数据不足**：`unclassified` 时回退计划课；计划检查显示「数据不足」，不硬判。测试：`test_classifier_unclassified`、`test_check_insufficient_data`。

---

## File Structure

```
product/server/boxgrid/
  schema.sql                 # + plans/classifications/today_choices
  db.py                      # 幂等迁移
  profile_service.py         # 档案合并、onboarding 校验、配速校准
  activity_classifier.py     # 实际跑步 long/hard/easy
  profile_analysis.py        # 强项/弱项 + 证据 + 置信度
  plans.py                   # 计划 CRUD/激活/复制/单课编辑
  plan_sync.py               # Garmin active plans + scheduled workouts
  plan_parser.py             # 解析 prompt/JSON schema/校验
  vision.py                  # OpenAI-compatible 视觉适配层
  documents.py               # PDF 文本抽取/渲染
  plan_check.py              # 周检查/今日检查
  today.py                   # 今日 payload/生成今天/选择记录
  api.py                     # 新路由
  config.py                  # VISION_* 配置
  main.py                    # /today /plan /shoes /profile /onboarding 路由
product/web/
  onboarding.html/js
  today.html/js
  plan.html/js
  plan-view.js
  shoes.html
  shoes.js                   # 现有矩阵页逻辑
  profile.html/js
  nav.js
  api.js                     # 新 API 方法
  matrix.js                  # + recommendForPlan
  view.js                    # + 检查/今日渲染
  styles.css
product/server/tests/
  test_schema_v2.py
  test_profile_v2.py
  test_activity_classifier.py
  test_profile_analysis.py
  test_plan_sync.py
  test_plan_parser.py
  test_plan_upload.py
  test_plans_api.py
  test_plan_check.py
  test_today.py
  fixtures/garmin_scheduled_workouts.json
product/web/test/
  onboarding.test.js
  today-view.test.js
  plan-view.test.js
  profile-view.test.js
```

---

### Task 1: v2 Schema 与迁移

**Files:**
- Modify: `product/server/boxgrid/schema.sql`
- Modify: `product/server/boxgrid/db.py`
- Test: `product/server/tests/test_schema_v2.py`

**Interfaces:**
- `db.init_db(conn)` 保持幂等；新表 `training_plans`、`plan_sessions`、`plan_uploads`、`activity_classifications`、`today_choices`。
- 字段按 spec §6.2；`training_plans.read_only`、`plan_sessions.external_id`、`completed_activity_id`。

- [ ] **Step 1: 写失败测试**

```python
def test_v2_tables_exist(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"training_plans", "plan_sessions", "plan_uploads",
            "activity_classifications", "today_choices"} <= names

def test_init_db_v2_idempotent(conn):
    from boxgrid import db
    db.init_db(conn)
    db.init_db(conn)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_schema_v2.py -q`
Expected: FAIL，表不存在。

- [ ] **Step 3: 加 schema**

把 spec §6.2 的 SQL 原样加入 `schema.sql`；外键：`plan_sessions.plan_id ON DELETE CASCADE`、`activity_classifications.activity_id ON DELETE CASCADE`、`today_choices.plan_session_id ON DELETE SET NULL`。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_schema_v2.py -q`
Expected: PASS（2 passed）。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/schema.sql product/server/boxgrid/db.py product/server/tests/test_schema_v2.py
git commit -m "feat(boxgrid): add plan-first v2 schema"
```

---

### Task 2: 档案、onboarding 与配速校准

**Files:**
- Create: `product/server/boxgrid/profile_service.py`
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_profile_v2.py`

**Interfaces:**
- `profile_service.DEFAULT_PROFILE: dict`
- `profile_service.load_profile(conn, user_id) -> dict`
- `profile_service.save_profile(conn, user_id, patch: dict) -> dict`
- `profile_service.validate_onboarding(profile: dict) -> dict`
- `profile_service.calibrate_paces(pb_distance_km: float | None, pb_time_s: float | None) -> dict`
- API `POST /api/onboarding`、`GET /api/profile`（返回 `profile` + `needs_onboarding`）、`PUT /api/profile`（设置用，合并）。
- `bootstrap` 增加 `needs_onboarding`。

- [ ] **Step 1: 写失败测试**

```python
def test_onboarding_saves_and_calibrates(client):
    body = {"profile": {
        "goal": {"type": "race", "race_distance": "10k"},
        "improve": ["endurance"],
        "level": {"weekly_km": 40, "longest_km": 18, "pb_distance_km": 10,
                  "pb_time_s": 2700, "days_per_week": 4},
        "timezone": "Asia/Shanghai",
    }}
    r = client.post("/api/onboarding", json=body)
    assert r.status_code == 200
    p = client.get("/api/profile").json()
    assert p["needs_onboarding"] is False
    assert p["profile"]["paces"]["T"] == {"fast": 265, "slow": 275}
    assert p["profile"]["paces_calibrated"] is True

def test_onboarding_requires_goal(client):
    r = client.post("/api/onboarding", json={"profile": {"improve": [], "level": {}}})
    assert r.status_code == 422
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_profile_v2.py -q`
Expected: FAIL，接口不存在。

- [ ] **Step 3: 实现**

配速校准：10K 等效 `t10 = pb_time_s * (10 / pb_distance_km) ** 1.06`，`t = t10 / 10`；`E=(t+65,t+80)`、`M=(t+25,t+35)`、`T=(t-5,t+5)`、`I=(t-25,t-15)`，全部取整。没有 PB 保留默认并 `paces_calibrated=False`。
`validate_onboarding` 要求 `goal.type ∈ {race, general, recovery}`；`improve` 是 list；`level.weekly_km >= 0`；`days_per_week` 1–7；race 需要 `race_distance`。
`save_profile` 顶层 merge，保留 `onboarding_completed_at`、`analysis_overrides` 等已有字段。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_profile_v2.py tests/test_api.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/profile_service.py product/server/boxgrid/api.py product/server/tests/test_profile_v2.py
git commit -m "feat(boxgrid): add onboarding profile and pace calibration"
```

---

### Task 3: 实际跑步 long/hard/easy 分类

**Files:**
- Create: `product/server/boxgrid/activity_classifier.py`
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_activity_classifier.py`

**Interfaces:**
- `@dataclass(frozen=True) Classification(run_type, intensity, confidence, source)`
- `classify_activity(activity: dict, history: list[dict], paces: dict | None = None) -> Classification`
- `classify_user_activities(conn, user_id: str) -> int`
- `set_manual_classification(conn, user_id, activity_id, run_type) -> dict`
- `GET /api/activities` 的每项增加 `classification`；`PATCH /api/activities/{id}/classification` body `{run_type}`。

- [ ] **Step 1: 写失败测试**

```python
def _act(**kw):
    base = {"distance_m": 10000, "duration_s": 3600, "training_load": 40,
            "avg_pace_s_per_km": 360, "started_at": "2027-03-07T07:00:00"}
    base.update(kw)
    return base

def test_long_by_duration():
    c = classify_activity(_act(distance_m=24000, duration_s=9000), [])
    assert c.run_type == "long"

def test_hard_by_training_load():
    c = classify_activity(_act(training_load=150), [_act(training_load=80)] * 6)
    assert c.run_type == "hard" and c.intensity == "hard"

def test_easy_and_unclassified():
    assert classify_activity(_act(training_load=40), [_act(training_load=40)] * 6).run_type == "easy"
    assert classify_activity(_act(training_load=None, avg_pace_s_per_km=None), []).run_type == "unclassified"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_activity_classifier.py -q`
Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现**

规则按 spec §4.2：long 优先；hard 用 `training_load >= 1.5 × 28 天中位数` 或 `avg_pace <= paces["T"]["fast"]` 且持续 ≥20 分钟；否则 easy；数据不足 `unclassified`。`classify_user_activities` 对最近 90 天跑步 upsert；手动修正 source=manual。API 返回 classification；`PATCH` 校验 `run_type ∈ {easy,long,tempo,interval,race,other}`。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_activity_classifier.py tests/test_api.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/activity_classifier.py product/server/boxgrid/api.py product/server/tests/test_activity_classifier.py
git commit -m "feat(boxgrid): classify actual runs and allow correction"
```

---

### Task 4: 用户画像分析

**Files:**
- Create: `product/server/boxgrid/profile_analysis.py`
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_profile_analysis.py`

**Interfaces:**
- `analyze_profile(conn, user_id) -> dict` 返回：
  `{"strengths": [{"key","label","evidence","confidence"}], "weaknesses": [...], "metrics": {...}, "overrides": {...}}`
- `GET /api/profile/analysis`
- `PATCH /api/profile/analysis` body `{"key": "endurance", "accepted": false}`，写 `profile_json.analysis_overrides`。

- [ ] **Step 1: 写失败测试**

```python
def test_analysis_reports_endurance_and_consistency(conn, seeded_profile, seeded_runs):
    result = analyze_profile(conn, "u_local")
    keys = {x["key"] for x in result["strengths"]}
    assert "endurance" in keys
    assert "consistency" in keys
    assert all(item["evidence"] for item in result["strengths"])
```

（fixture 生成 8 周、每周 4 跑、最长 24 km；具体 fixture 写在测试文件。）

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_profile_analysis.py -q`
Expected: FAIL。

- [ ] **Step 3: 实现**

规则：
- endurance：最近 4 周平均周量 ≥ 40 km 且最长 ≥ 18 km → strength；否则 weakness（数据不足 2 周则 `confidence=low`）。
- speed：有 PB 或 hard 次数 ≥ 每周 1 次 → strength；否则 weakness。
- consistency：最近 8 周有跑步周数 ≥ 6 → strength；否则 weakness。
- load：7 天/28 天均值 > 1.3 → weakness「负荷偏高」；< 0.7 → 「负荷偏低」。
- race readiness：有 race goal 时比较最长距离与目标距离；差距 >30% → weakness。
所有结论带 evidence；`unclassified` 不计入 hard。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_profile_analysis.py tests/test_profile_v2.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/profile_analysis.py product/server/boxgrid/api.py product/server/tests/test_profile_analysis.py
git commit -m "feat(boxgrid): analyze user strengths and weaknesses"
```

---

### Task 5: Garmin 计划/课表同步

**Files:**
- Create: `product/server/boxgrid/plan_sync.py`
- Modify: `product/server/boxgrid/garmin_source.py`
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_plan_sync.py`
- Fixture: `product/server/tests/fixtures/garmin_scheduled_workouts.json`

**Interfaces:**
- `@dataclass PlanSyncResult(plan_id, sessions, running_sessions, strength_sessions, active_plan_found, errors)`
- `sync_garmin_plans(conn, user_id, source) -> PlanSyncResult`
- `GarminSource.fetch_active_plans(cdate: str) -> dict`
- `GarminSource.fetch_scheduled_workouts(start: str, end: str) -> list[dict]`
- `GarminSource.fetch_scheduled_workout_detail(scheduled_id: str) -> dict | None`
- `normalize_scheduled_workout(item: dict, detail: dict | None = None) -> dict`
- API `POST /api/plans/sync-garmin`、`GET /api/plans/active`。

- [ ] **Step 1: 写失败测试**

```python
def test_sync_strength_only_does_not_create_running_sessions(conn, fake_plan_source):
    result = sync_garmin_plans(conn, "u_local", fake_plan_source)
    assert result.sessions == 2
    assert result.running_sessions == 0
    assert result.strength_sessions == 2
    assert result.active_plan_found is False

def test_sync_running_missing_distance_degrades(conn, fake_plan_source):
    result = sync_garmin_plans(conn, "u_local", fake_plan_source)
    rows = conn.execute("SELECT distance_km FROM plan_sessions").fetchall()
    assert any(row["distance_km"] is None for row in rows)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_plan_sync.py -q`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `fetch_*` 直接调用 Garmin client 的 `get_active_training_plans`、`get_scheduled_workouts_by_period`、`get_scheduled_workout_by_id`；异常转 `SyncAuthError`。
- `normalize_scheduled_workout`：`calendarDate`、`workout.sportType.sportTypeKey`、`workout.estimatedDistanceInMeters`、`estimatedDurationInSecs`、`avgTrainingSpeed`、`description`；类型映射：strength_training→strength；running + 名称含「间歇」→interval、含「节奏」→tempo、含「长」→long，否则 easy。
- 缺距离：先拉详情；仍缺 `distance_km=None`。
- 同步写成 `training_plans.read_only=1`，`source='garmin_active'|'garmin_scheduled'`；按 `external_id` upsert；重同步替换 Garmin 来源课；保留 `completed_activity_id`（按日期/课型/距离规则重连）。
- 没有任何 active plan 时用 scheduled workouts；`running_sessions=0` 也要返回结果，让 UI 引导上传。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_plan_sync.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plan_sync.py product/server/boxgrid/garmin_source.py product/server/boxgrid/api.py product/server/tests/test_plan_sync.py product/server/tests/fixtures/garmin_scheduled_workouts.json
git commit -m "feat(boxgrid): sync garmin plans and scheduled workouts"
```

---

### Task 6: 视觉解析与上传草稿

**Files:**
- Create: `product/server/boxgrid/vision.py`
- Create: `product/server/boxgrid/plan_parser.py`
- Create: `product/server/boxgrid/documents.py`
- Modify: `product/server/boxgrid/config.py`
- Modify: `product/server/boxgrid/api.py`
- Modify: `product/server/pyproject.toml`
- Test: `product/server/tests/test_plan_parser.py`
- Test: `product/server/tests/test_plan_upload.py`

**Interfaces:**
- `VisionClient` protocol：`parse(images: list[bytes], text: str | None) -> dict`
- `OpenAICompatibleVision(base_url, api_key, model, timeout)`
- `build_vision_client(settings) -> VisionClient | None`
- `parse_plan_document(client, filename, mime, data) -> dict`
- `validate_plan_draft(draft: dict) -> dict`
- API `POST /api/plans/upload` multipart，返回 `{upload_id, status, draft, error, manual_entry_required}`。

- [ ] **Step 1: 写失败测试**

```python
def test_upload_parses_draft(client, monkeypatch):
    class FakeVision:
        def parse(self, images, text):
            return {"plan_name": "10K", "start_date": None, "race_date": None,
                    "weeks": [{"week_index": 1, "focus": None, "sessions": [
                        {"day_of_week": 1, "date": None, "type": "easy",
                         "distance_km": 8, "duration_min": None,
                         "target_pace": None, "intensity": "easy", "notes": None}]}]}
    client.app.state.vision_client = FakeVision()
    r = client.post("/api/plans/upload",
                    files={"file": ("plan.png", b"fake", "image/png")})
    assert r.status_code == 200
    assert r.json()["draft"]["weeks"][0]["sessions"][0]["distance_km"] == 8

def test_upload_without_vision_requires_manual(client):
    client.app.state.vision_client = None
    r = client.post("/api/plans/upload",
                    files={"file": ("plan.png", b"fake", "image/png")})
    assert r.status_code == 503
    assert r.json()["manual_entry_required"] is True
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_plan_parser.py tests/test_plan_upload.py -q`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `config.Settings` 增加 `vision_base_url/vision_api_key/vision_model/vision_timeout_seconds`；`build_vision_client` 缺任何一项返回 None。
- `OpenAICompatibleVision.parse`：`POST {base_url}/chat/completions`，system prompt 要求只返回 spec §8.3 JSON；`temperature=0`；图片转 `data:{mime};base64,...`；文本作为 user content；超时/异常抛 `ValueError`。
- `documents.extract_document(data: bytes, mime: str) -> tuple[list[bytes], str | None]`：PDF 用 `pypdf` 抽文本；文本 <200 字符用 `pypdfium2` 渲染前 5 页 PNG；图片原样返回。
- `plan_parser.validate_plan_draft`：weeks 1–30；sessions 0–14；类型枚举；数字/日期/null；不合法抛 ValueError。
- `POST /api/plans/upload`：限制 10MB，读文件，调用解析，写 `plan_uploads`（status parsed/failed，parsed_json），返回 draft；失败 422 + `manual_entry_required: true`；不保存原文件。
- `pyproject` 增加 `httpx`、`pypdf`、`pypdfium2`。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_plan_parser.py tests/test_plan_upload.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/vision.py product/server/boxgrid/plan_parser.py product/server/boxgrid/documents.py product/server/boxgrid/config.py product/server/boxgrid/api.py product/server/pyproject.toml product/server/uv.lock product/server/tests/test_plan_parser.py product/server/tests/test_plan_upload.py
git commit -m "feat(boxgrid): add vision plan parsing and upload drafts"
```

---

### Task 7: 计划确认、激活、复制与单课编辑

**Files:**
- Create: `product/server/boxgrid/plans.py`
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_plans_api.py`

**Interfaces:**
- `create_plan(conn, user_id, draft: dict, source="upload", read_only=False) -> dict`
- `get_active_plan(conn, user_id) -> dict | None`
- `activate_plan(conn, user_id, plan_id) -> dict`
- `copy_plan(conn, user_id, plan_id) -> dict`
- `update_session(conn, user_id, plan_id, session_id, fields: dict) -> dict`
- `list_plan_sessions(conn, user_id, plan_id) -> list[dict]`
- API：`POST /api/plans`、`GET /api/plans/active`、`POST /api/plans/{id}/activate`、`POST /api/plans/{id}/copy`、`PATCH /api/plans/{id}/sessions/{sid}`。

- [ ] **Step 1: 写失败测试**

```python
def test_confirm_draft_creates_active_plan(client, sample_draft):
    r = client.post("/api/plans", json={"draft": sample_draft})
    assert r.status_code == 200
    active = client.get("/api/plans/active").json()["plan"]
    assert active["name"] == sample_draft["plan_name"]
    assert len(active["sessions"]) == 2

def test_copy_read_only_plan_is_editable(client, synced_garmin_plan):
    copied = client.post(f"/api/plans/{synced_garmin_plan}/copy").json()["plan"]
    assert copied["read_only"] is False
    r = client.patch(f"/api/plans/{copied['id']}/sessions/{copied['sessions'][0]['id']}",
                     json={"distance_km": 12})
    assert r.status_code == 200
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_plans_api.py -q`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `create_plan` 写 `training_plans`（status active，current_week 由 draft 或日期推导）和 `plan_sessions`；设置 `profile_json.current_plan_id`；确认上传 `plan_uploads.status='confirmed'`。
- `get_active_plan` 优先 `profile_json.current_plan_id`，否则优先级 `garmin_active > garmin_scheduled > upload > manual`；返回 plan + sessions。
- `copy_plan` 复制为新 `manual`，`read_only=0`，名称加「副本」；原计划不动。
- `update_session` 对 `read_only=1` 返回 `PermissionError` → API 409；否则更新字段并 `updated_at`。
- `activate_plan` 设置 `profile_json.current_plan_id`。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_plans_api.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plans.py product/server/boxgrid/api.py product/server/tests/test_plans_api.py
git commit -m "feat(boxgrid): confirm activate copy and edit plans"
```

---

### Task 8: 周检查与今日检查

**Files:**
- Create: `product/server/boxgrid/plan_check.py`
- Test: `product/server/tests/test_plan_check.py`

**Interfaces:**
- `@dataclass CheckResult(status, reasons, evidence, metrics)`
- `check_week(sessions: list[dict], activities: list[dict], classifications: dict[str, dict], profile: dict, today: date) -> CheckResult`
- `check_today(session: dict, activities: list[dict], classifications: dict[str, dict], profile: dict, today: date) -> CheckResult`
- 状态：`on_track|adjust|rest|insufficient_data`。

- [ ] **Step 1: 写失败测试**

```python
def _session(day, type_, km):
    return {"week_index": 1, "day_of_week": day, "session_type": type_,
            "distance_km": km, "intensity": "easy"}

def _activity(day, km, load):
    return {"started_at": f"2026-12-{day:02d}T07:00:00", "distance_m": km * 1000,
            "training_load": load, "avg_pace_s_per_km": 360}

def test_week_volume_jump_is_adjust():
    sessions = [_session(1, "easy", 60)]
    recent = [_activity(1, 40, 40), _activity(8, 42, 40), _activity(15, 38, 40)]
    result = check_week(sessions, recent, {}, {"timezone": "Asia/Shanghai"},
                        date(2026, 12, 26))
    assert result.status == "adjust"
    assert any("周量" in r for r in result.reasons)

def test_insufficient_data():
    result = check_week([_session(1, "easy", 60)], [], {}, {}, date(2026, 12, 26))
    assert result.status == "insufficient_data"

def test_today_after_hard_is_adjust():
    result = check_today({"session_type": "interval"}, [_activity(25, 20, 120)],
                         {}, {"timezone": "Asia/Shanghai"}, date(2026, 12, 26))
    assert result.status == "adjust"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_plan_check.py -q`
Expected: FAIL。

- [ ] **Step 3: 实现**

- 周检查：计划周量 vs 最近 4 周平均，+15% adjust、+25% adjust（更强理由）；长距离 vs 28 天最长 >10–15%；连续 2 天 hard；7 天无 rest/easy；力量紧贴 hard；比赛前 14 天未减量。
- 今日检查：昨天 hard/long + 今天 hard → adjust；7 天负荷 >1.3×28 天 → adjust；数据不足 → insufficient_data。
- 不出现医疗词；理由用「建议/参考/负荷变化」。
- 所有距离/分类缺失时降级，不抛异常。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_plan_check.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/plan_check.py product/server/tests/test_plan_check.py
git commit -m "feat(boxgrid): add deterministic plan checks"
```

---

### Task 9: 今日接口、生成今天与选择记录

**Files:**
- Create: `product/server/boxgrid/today.py`
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_today.py`

**Interfaces:**
- `SHOE_ROLE_BY_SESSION = {"race":"RACE","interval":"SPEED","tempo":"SPEED","long":"LONG","easy":"DAILY","recovery":"RECOVERY"}`
- `local_today(profile: dict, now_utc: datetime | None = None) -> date`
- `get_today(conn, user_id, today: date) -> dict`
- `generate_today(conn, user_id, today: date) -> dict`
- `record_choice(conn, user_id, today: date, plan_session_id: str|None, choice: str, shoe_id: str|None) -> dict`
- API `GET /api/today?date=`、`POST /api/today/generate`、`POST /api/today/choice`。

- [ ] **Step 1: 写失败测试**

```python
def test_today_returns_session_check_and_shoe_role(client, active_plan_today_easy):
    body = client.get("/api/today").json()
    assert body["session"]["type"] == "easy"
    assert body["shoe_role"] == "DAILY"
    assert body["check"]["status"] in {"on_track", "adjust", "insufficient_data"}

def test_today_generates_for_new_user(client):
    body = client.post("/api/today/generate").json()
    assert body["mode"] == "generated_today"
    assert body["session"]["type"] in {"easy", "rest"}

def test_today_uses_profile_timezone():
    from datetime import datetime, timezone
    from boxgrid.today import local_today
    now = datetime(2026, 12, 26, 16, 30, tzinfo=timezone.utc)
    assert local_today({"timezone": "Asia/Shanghai"}, now) == date(2026, 12, 27)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd product/server && uv run pytest tests/test_today.py -q`
Expected: FAIL。

- [ ] **Step 3: 实现**

- 用 `zoneinfo.ZoneInfo(profile.get("timezone", "Asia/Shanghai"))` 取今天；`GET` 的 `date` 参数优先。
- `get_today`：当前计划 + 今天的 plan_session；无课返回 rest；有课调用 `check_today`；`shoe_role` 映射；`recent_activities` 最近 5 条含 classification。
- 无计划：`generate_today` 简单规则：最近 7 天无跑步 → 20–30 分钟 easy；7 天负荷 >1.5×28 天 → rest；否则 30–50 分钟 easy。返回 `mode=generated_today`，不写完整计划。
- `record_choice` 写 `today_choices`；choice ∈ `planned|easy|rest`。

- [ ] **Step 4: 跑测试确认通过**

Run: `cd product/server && uv run pytest tests/test_today.py -q`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/server/boxgrid/today.py product/server/boxgrid/api.py product/server/tests/test_today.py
git commit -m "feat(boxgrid): add today payload fallback and choices"
```

---

### Task 10: Web onboarding 与页面路由

**Files:**
- Create: `product/web/onboarding.html`
- Create: `product/web/onboarding.js`
- Create: `product/web/nav.js`
- Modify: `product/server/boxgrid/main.py`
- Modify: `product/web/api.js`
- Modify: `product/web/styles.css`
- Test: `product/web/test/onboarding.test.js`

**Interfaces:**
- `onboarding.js` 导出 `validateStep(step, data) -> string[]`、`buildProfile(data) -> object`（UMD，node 可测）。
- `nav.js` 渲染底部四个链接：今天 `/today`、计划 `/plan`、鞋柜 `/shoes`、我的 `/profile`。
- `main.py` 路由 `/onboarding`、`/today`、`/plan`、`/shoes`、`/profile`（FileResponse）；`/` 暂保留现有矩阵页。
- `api.js` 增加 `getProfile`、`postOnboarding`、`getProfileAnalysis`、`getToday`、`syncGarminPlans`、`getActivePlan`、`uploadPlan`、`confirmPlan`、`copyPlan`、`updatePlanSession`、`postTodayChoice`、`classifyActivity`。

- [ ] **Step 1: 写失败测试**

```js
const test = require('node:test');
const assert = require('node:assert');
const O = require('../onboarding.js');

test('onboarding requires goal, improve and level', () => {
  assert.ok(O.validateStep(1, {}).length > 0);
  assert.deepEqual(O.validateStep(1, {goalType: 'general'}), []);
});

test('buildProfile maps answers', () => {
  const p = O.buildProfile({goalType: 'race', raceDistance: '10k',
    improve: ['endurance'], weeklyKm: 40, longestKm: 18, daysPerWeek: 4});
  assert.equal(p.goal.type, 'race');
  assert.equal(p.level.weekly_km, 40);
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `node --test product/web/test/onboarding.test.js`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `onboarding.html`：3 步 + 连接手表（粘贴 token 或跳过）+ 完成；`onboarding.js` 保存 `POST /api/onboarding`，完成后跳 `/`（Task 11 后改 `/today`）。
- 页面加载 `api.js`；未登录跳 `/login`。
- `main.py` 页面路由；`/` 暂保持矩阵。
- `nav.js` 只在后续页面使用；先建文件。
- `styles.css` 加 onboarding 步骤/表单/底部导航样式。

- [ ] **Step 4: 跑测试确认通过**

Run: `node --test product/web/test/onboarding.test.js`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/web/onboarding.html product/web/onboarding.js product/web/nav.js product/web/api.js product/web/styles.css product/server/boxgrid/main.py product/web/test/onboarding.test.js
git commit -m "feat(boxgrid): add onboarding wizard and page routes"
```

---

### Task 11: Today 页面与计划课跑鞋推荐

**Files:**
- Create: `product/web/today.html`
- Create: `product/web/today.js`
- Modify: `product/web/matrix.js`
- Modify: `product/web/view.js`
- Modify: `product/web/styles.css`
- Test: `product/web/test/today-view.test.js`
- Test: `product/web/test/matrix.test.js`

**Interfaces:**
- `Matrix.sessionForPlan(planSession, profile) -> {type,distance,pace}`
- `Matrix.recommendForPlan(planSession, shoes, profile) -> {picks, excluded}`
- `View.renderToday(payload, picks) -> string`
- Today 页面：`GET /api/today` + `GET /api/bootstrap`；显示课/检查/鞋/最近训练；选择按钮 `POST /api/today/choice`；最近训练可改课型 `PATCH /api/activities/{id}/classification`。

- [ ] **Step 1: 写失败测试**

```js
test('plan session maps to shoe role type', () => {
  const s = M.sessionForPlan({type: 'long', distance_km: 24, target_pace: null}, profile);
  assert.equal(s.type, 'LONG');
  assert.equal(s.distance, 24);
});

test('today render includes check and shoe', () => {
  const html = V.renderToday({session: {type:'easy',distance_km:10},
    check:{status:'on_track',reasons:['本周量 +8%']}, shoe_role:'DAILY'},
    {picks:[{shoe:{nickname:'赤兔 7'},score:89,wear:{remainingKm:336,pct:48},reasons:['配速甜区']}]});
  assert.ok(html.includes('按计划'));
  assert.ok(html.includes('赤兔 7'));
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `node --test product/web/test/matrix.test.js product/web/test/today-view.test.js`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `matrix.js`：计划课型映射 `race→RACE`、`interval/tempo→SPEED`、`long→LONG`、`easy→DAILY`、`recovery→RECOVERY`；`target_pace` 解析 `"5:40-6:00"` 取 fast/slow；无配速用角色默认。
- `view.js`：`renderToday` 渲染计划课、检查状态/理由、主选/备选、按钮、最近训练（含课型下拉）。
- `today.html` 加载 engine/seed/matrix/shoe-adapter/api/view/nav/today.js；`today.js` 登录门、onboarding 检查（`needs_onboarding` 跳 `/onboarding`）、加载、渲染、绑定选择/修正。
- 无计划：显示上传/生成今天按钮（调用 `/api/today/generate`）。
- 下方 `nav.js`。

- [ ] **Step 4: 跑测试确认通过**

Run: `node --test product/web/test/matrix.test.js product/web/test/today-view.test.js`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/web/today.html product/web/today.js product/web/matrix.js product/web/view.js product/web/styles.css product/web/test/matrix.test.js product/web/test/today-view.test.js
git commit -m "feat(boxgrid): add today page and plan-session shoe recommendation"
```

---

### Task 12: Plan 页面、同步与上传确认

**Files:**
- Create: `product/web/plan.html`
- Create: `product/web/plan.js`
- Create: `product/web/plan-view.js`
- Modify: `product/web/styles.css`
- Test: `product/web/test/plan-view.test.js`

**Interfaces:**
- `PlanView.renderWeek(plan) -> string`
- `PlanView.renderDraft(draft) -> string`
- `PlanView.readDraftFromTable(root) -> object | null`
- Plan 页面：同步 Garmin、上传图片/PDF、解析草稿可编辑表格、确认、复制只读计划、激活计划；T2/T3 按钮 disabled「后续」。
- 上传前显示隐私确认；解析失败显示手动填表。

- [ ] **Step 1: 写失败测试**

```js
test('renderDraft shows editable session fields', () => {
  const html = P.renderDraft({weeks:[{week_index:1,sessions:[
    {day_of_week:1,type:'easy',distance_km:8,target_pace:'5:45-6:15',notes:null}]}]});
  assert.ok(html.includes('第 1 周'));
  assert.ok(html.includes('8'));
  assert.ok(html.includes('data-session'));
});

test('readDraftFromTable rejects empty plan', () => {
  assert.equal(P.readDraftFromTable(fakeRootWithNoRows()), null);
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `node --test product/web/test/plan-view.test.js`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `plan.html` 加载 api/plan-view/nav/plan.js。
- `plan-view.js` 渲染当前计划周表、检查摘要、草稿表格（可编辑 input/select）；`readDraftFromTable` 读取并做基本校验。
- `plan.js`：加载 `/api/plans/active`；同步按钮；文件上传 `FormData`；解析后渲染草稿；确认 `POST /api/plans`；复制/激活；T2/T3 disabled。
- 上传 consent checkbox；无 vision 配置时显示「手动填表」。
- 解析失败/手动填表：允许添加行、编辑后确认。

- [ ] **Step 4: 跑测试确认通过**

Run: `node --test product/web/test/plan-view.test.js`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/web/plan.html product/web/plan.js product/web/plan-view.js product/web/styles.css product/web/test/plan-view.test.js
git commit -m "feat(boxgrid): add plan page sync and upload confirmation"
```

---

### Task 13: 鞋柜页、个人页与导航收口

**Files:**
- Create: `product/web/shoes.html`
- Create: `product/web/shoes.js`（可由现有 `app.js` 改造：矩阵/鞋柜/待归属）
- Create: `product/web/profile.html`
- Create: `product/web/profile.js`
- Modify: `product/server/boxgrid/main.py`
- Modify: `product/web/styles.css`
- Test: `product/web/test/profile-view.test.js`

**Interfaces:**
- `/shoes` 复用现有矩阵、鞋柜、待归属；顶部保留同步/设置。
- `/profile` 显示 onboarding 答案、画像分析、连接、导出/删除；复用 `settings.js` 的账号动作。
- `/` 重定向 `/today`；`/onboarding` 完成后跳 `/today`；`/shoes`、`/plan`、`/today`、`/profile` 底部导航。
- `profile.js` 导出 `renderProfile(profile, analysis) -> string`（UMD，可测）。

- [ ] **Step 1: 写失败测试**

```js
test('profile render shows goal and analysis evidence', () => {
  const html = P.renderProfile(
    {goal:{type:'race',race_distance:'10k'}, level:{weekly_km:40}},
    {strengths:[{key:'endurance',label:'耐力底子',evidence:['周均 42 km']}],
     weaknesses:[{key:'speed',label:'速度',evidence:['hard 次数少']}]}
  );
  assert.ok(html.includes('10k'));
  assert.ok(html.includes('耐力底子'));
  assert.ok(html.includes('周均 42 km'));
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `node --test product/web/test/profile-view.test.js`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `shoes.html` 复制现有 `index.html` 矩阵/鞋柜/待归属结构，加载 `shoes.js`（现有 app.js 逻辑）并加底部导航；`index.html` 可保留但 `/` 路由重定向。
- `profile.html` 加载 api/settings/nav/profile.js；显示 3 问答案、画像、Garmin 连接、导出/删除；分析来自 `/api/profile/analysis`。
- `main.py` 加 `/shoes`、`/profile`、`/` 重定向；`/onboarding` 完成跳 `/today`。
- 旧矩阵页不再从 `/` 可达；保留 `/shoes`。

- [ ] **Step 4: 跑测试确认通过**

Run: `node --test product/web/test/profile-view.test.js`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add product/web/shoes.html product/web/shoes.js product/web/profile.html product/web/profile.js product/server/boxgrid/main.py product/web/styles.css product/web/test/profile-view.test.js
git commit -m "feat(boxgrid): add shoes and profile pages with navigation"
```

---

### Task 14: 配置、部署与 T1 验收

**Files:**
- Modify: `product/.env.example`
- Modify: `product/README.md`
- Test: full suites + Docker smoke + Hoody deploy

**Interfaces:**
- `.env.example` 增加 `VISION_BASE_URL`、`VISION_API_KEY`、`VISION_MODEL`、`VISION_TIMEOUT_SECONDS`。
- README：T1 流程、视觉 provider 配置、计划上传隐私、Hoody 部署、验收清单。

- [ ] **Step 1: 配置示例与文档**

`.env.example` 增加视觉变量；README 写：
- onboarding 3 问
- Garmin 同步/上传计划
- `VISION_*` 配置
- 上传只解析不长期保存
- `/today` `/plan` `/shoes` `/profile`

- [ ] **Step 2: 全量测试**

```bash
cd product/server && uv run pytest -q
cd ../.. && node --test product/web/test/*.test.js
node test/engine.test.js
```

Expected: 全绿；旧 M1a 测试不回归。

- [ ] **Step 3: Docker 构建与本地冒烟（Dockerfile 不变，依赖由 pyproject 带入）**

```bash
docker build -f product/Dockerfile -t boxgrid-test .
# 运行，检查 /api/health /today /plan /shoes /profile
```

Expected: 页面 200，health 200；无视觉 key 时上传返回 503 + 手动入口。

- [ ] **Step 4: 部署 Hoody**

```bash
rsync ... hoody-ca:/root/boxgrid/
ssh hoody-ca 'cd /root/boxgrid/product && docker compose -p boxgrid-alpha -f docker-compose.yml -f docker-compose.hoody.yml up -d --build --force-recreate app'
```

配置 `VISION_*` 后重建；健康检查、登录、onboarding、Garmin 同步、上传一张真实计划图片、确认、今日页。

- [ ] **Step 5: 验收记录**

在 `product/README.md` 记录：
- [ ] 3 个 alpha 用户 onboarding ≤3 分钟。
- [ ] Garmin 同步/上传计划至少各 1 例。
- [ ] 解析表格可编辑/确认；失败可手动。
- [ ] 今日页检查 + 主选/备选鞋 + 理由。
- [ ] 无计划用户能生成今天。
- [ ] 无医疗承诺；数据不足不编结论。
- [ ] 旧矩阵/鞋柜/导出/删除不回归。

- [ ] **Step 6: Commit**

```bash
git add product/.env.example product/README.md
git commit -m "docs(boxgrid): add t1 configuration and acceptance"
```

---

## Self-Review

- Spec coverage：T1 的 onboarding、Garmin 同步、上传解析确认、计划检查、今日鞋、画像、实际分类、计划只读/复制、时区、隐私、验收均有任务。
- T2/T3 明确不在本计划实现；`training_plans`/`plan_sessions` 已为后续生成预留 source。
- 类型一致：`PlanSyncResult`、`CheckResult`、`Classification`、`TodayPayload` 在任务间同名；API 路径与 spec 一致。
- Review Focus 的 5 条均有对应测试（Task 3/5/6/8/9/11）。
- 计划未包含完整函数体；测试断言是可执行的。
