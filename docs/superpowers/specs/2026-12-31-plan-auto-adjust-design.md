# T3.1 按完成情况自动微调课表设计

- 日期：2026-12-31
- 状态：已与用户逐段确认（规则、API 与写回、前端与测试三段均已批准）
- 适用范围：多用户 Web 产品「盒练 BoxGrid」（`product/`）的计划页
- 前置依赖：T2「生成 7 天」、T3「比赛周期」、计划检查 `plan_check`、课次-活动关联 `plan_match` 均已合并到 `main`

## 1. 目标与非目标

### 1.1 目标

在用户手动触发并确认的前提下，根据**过去 7 个完整自然日**的实际跑步完成情况与漏跑记录，对**今天起未来 7 天**的未跑课次生成可解释的逐课调整预览（diff），用户确认后原子写回课表。

### 1.2 非目标（第一版不做）

- 不做后台定时任务、不做打开页面自动静默改课、不做无确认写回。
- 不做剩余整个比赛周期的重排，不缩放 `W_future` 之外的周。
- 不改动过去日期的课（漏跑历史保留原样），不改动任何已完成课，不改动 `race` 课。
- 不顺延普通 `easy` 漏跑，不把补课塞进已有跑步课的日期，不顺补到「今天」。
- 不做训练营/多周整体负荷周期重构，不引入新的第三方依赖，不新增数据库表。

## 2. 已确认的产品决策

| 决策点 | 结论 |
|---|---|
| 微调范围 | 未来 7 天（`[today, today+6]`）执行纠偏 |
| 触发与确认 | 计划页手动点击触发 → 逐课 diff 预览 → 用户确认后写回 |
| 漏跑策略 | 预览面板提供两种模式由用户选择：`conservative` 保守恢复（默认）、`catch_up` 顺延补课 |
| 写回方式 | 可编辑计划原地批量更新变化的未来未跑课次；Garmin 只读计划确认时先复制为可编辑副本、应用微调并设为当前计划 |
| 后端架构 | 新模块 `plan_adjust.py` 纯函数规则引擎 + 无状态 `base_fingerprint` 防竞态 + 单事务原子 apply |

## 3. 术语、时间窗口与常量

- `today`：按用户画像时区的本地今天（复用 `today_service.local_today(profile)`，画像时区默认 `Asia/Shanghai`）。
- 回看窗口：`past_start = today - 7 天`，`past_end = today - 1 天`（闭区间，共 7 天）。**今天不算漏跑**。
- 微调窗口 `W_future`：`start = today`，`end = today + 6 天`（闭区间，共 7 天）。
- 复用课型定义：
  - 跑步课型 `RUNNING_TYPES`：`{"easy", "long", "tempo", "interval", "race", "recovery"}`（与 `plan_match.RUNNING_TYPES` 一致）。
  - 强度课 `HARD_TYPES`：`session_type in {"tempo", "interval", "race"}` 或 `intensity == "hard"`。
- 输出课型必须属于 `plan_parser.SESSION_TYPES`，强度必须属于 `INTENSITIES`（`easy / moderate / hard`）。降级只输出 `easy` 或 `rest`。
- 常量：
  - `COMPLETION_LOW_RATIO = 0.70`
  - `VOLUME_SURGE_RATIO = 1.30`
  - `CONSERVATIVE_LOW_SCALE = 0.70`
  - `CONSERVATIVE_SURGE_SCALE = 0.90`
  - `MIN_RUN_DISTANCE_KM = 2.0`（跑步课缩放后低于此值转 `rest`）
  - `MAX_CATCH_UP = 1`（单次预览最多顺延补 1 节课）
  - `CATCH_UP_VOLUME_CAP_RATIO = 1.05`
- 所有用户可见的 `reasons`、`warnings`、`message` 文案统一使用「建议 / 参考 / 负荷变化」口吻，禁止出现「会受伤 / 防止受伤 / 治疗」等医疗表述。

## 4. 快照与规则引擎（纯函数）

### 4.1 `load_snapshot(conn, user_id, plan_id, today) -> dict`（纯 SELECT，绝不写库或 commit）

**注意**：`load_snapshot` 内部只做 `SELECT` 查询，**不调用** `match_plan_activities`（后者内部有 `with conn:` 提交事务）。调用方在事务外调 `load_snapshot` 之前先显式调 `match_plan_activities(conn, user_id, plan_id)`；在 apply 事务内重读快照时直接调纯 SELECT 的 `load_snapshot`。

`load_snapshot` 读取内容：

1. 该计划（必须属于 `user_id`）的全部 `plan_sessions`（使用完整 `SESSION_FIELDS` 结构，含 `completed_activity_id`）与 `training_plans` 行。
2. 该用户在回看窗口 `[past_start, past_end]` 内（按用户时区本地日期归属）所有 `sport='run'` 的活动：`id`、`started_at`、`distance_m`、`local_date`（含未关联到本计划的跑步）。
3. 这些活动在 `activity_classifications` 中的生效分类行（`run_type`、`intensity`、`source`）。该表本身已保证 manual 分类不会被 planned_match 覆盖，读取当前行即可。
4. 画像 `paces` 字段（降级 easy 时生成 `target_pace` 依赖它）。
5. `baseline_weekly_km`：最近 28 天（`[today - 27, today]` 本地日期内）`sport='run'` 活动 `distance_m` 总和 / 4.0（保留 1 位小数）；若该总和为 0 则回退画像 `level.weekly_km`（正数时）；两者都无则为 `None`。（SQL 口径与 `plan_generate._baseline_weekly_km` 一致，但在本模块写显式查询，不 import 私有函数。）

`snapshot` 结构（全部为可 JSON 序列化的基础类型）：

```json
{
  "plan": {"id": "...", "name": "...", "source": "...", "status": "active", "read_only": false, "race_date": null, "updated_at": "..."},
  "sessions": [ /* 全部 plan_sessions 字典 */ ],
  "past_activities": [ {"id": 1, "started_at": "...", "distance_m": 10500.0, "local_date": "2026-12-28"} ],
  "classifications": {"1": {"run_type": "easy", "intensity": "easy", "source": "planned_match"}},
  "paces": {"E": {"fast": 330, "slow": 360}},
  "baseline_weekly_km": 32.5,
  "today": "2026-12-31",
  "current_plan_id": "p1"
}
```

### 4.2 `compute_fingerprint(snapshot) -> str`

对 `snapshot` 的规范化 JSON 字符串（`json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`）计算 SHA-256 十六进制摘要。`sessions` 列表在计算哈希前先按 `id` 排序，`past_activities` 按 `id` 排序，保证与查询返回顺序无关。

因为指纹输入与 `build_adjustment` 的规则输入是同一份 `snapshot`，任何会影响规则输出的输入变化（计划字段、任一课次字段、完成关联、回看窗口内活动增删、活动分类、配速区间）都会改变指纹。

### 4.3 `build_adjustment(snapshot, strategy, today) -> dict`

`strategy` 仅允许 `"conservative"` 或 `"catch_up"`，否则抛 `ValueError`。纯内存计算，不读写数据库。

#### 基础统计

- `past_planned_km`：本计划 `date` 落在回看窗口内且 `session_type` 属于 `RUNNING_TYPES` 的课次 `distance_km` 之和（`None` 按 0 计）。
- `past_actual_km`：回看窗口内 `past_activities` 的 `distance_m / 1000.0` 之和（包含未匹配到课的活动，避免误伤）。
- `completion_ratio`：`past_planned_km > 0` 时为 `past_actual_km / past_planned_km`，否则为 `None`。
- `orig_future_km`：`W_future` 内非 `race` 跑步课（`session_type` 在 `RUNNING_TYPES` 且不等于 `race`）的 `distance_km` 之和。
- `new_future_km`：调整完成后，`W_future` 内非 `race` 跑步课的 `distance_km` 之和（顺补课的距离计入）。

#### 绝不改动的课

满足以下任一条件的课在内存工作副本中**永远保持原值**，也不得作为顺补借用的格子：

- `date` 为空，或 `date < today`（过去与无日期课）；
- `completed_activity_id is not None`（已关联跑步记录，含今天已跑完的课）；
- `session_type == "race"`；
- `date > today + 6`（窗口外，但 `today+7` 的原课会参与顺补空档的后一天判断）。

#### 执行流水线（固定 4 步顺序，保证确定性）

工作副本 = 深拷贝快照中的 `sessions` 列表。只允许通过 `apply_session_patch` 修改 `session_type`、`distance_km`、`duration_min`、`target_pace`、`intensity`、`notes` 这 6 个字段（以及 `updated_at` 在写库时刷新）；`date`、`day_of_week`、`week_index`、`id`、`completed_activity_id` 永不修改。若某课的 `session_type` 或 `distance_km` 变化且原 `duration_min` 非空，将该课 `duration_min` 置为 `None`。

**第 1 步：跑量缩放（仅 `conservative` 模式做比例缩放；`catch_up` 模式此步 `scale = 1.0` 不改原课距离）**

`conservative` 的 `scale`：

- `completion_ratio is None` → `1.0`，并在 `warnings` 加「回看 7 天无计划跑量，仅按强度间隔检查未来课表」。
- `ratio < 0.70` → `0.70`，并在 `warnings` 加「过去 7 天计划完成率约 X%，未来 7 天非比赛跑步课建议按七折保守安排」。
- `0.70 <= ratio <= 1.30` → `1.0`（距离不变）。
- `ratio > 1.30` → `0.90`，并在 `warnings` 加「过去 7 天实际跑量明显高于计划，未来 7 天建议回收约 10% 跑量」。

当 `scale != 1.0` 时，对 `W_future` 内非 `race` 跑步课中 `distance_km` 非空的课计算 `new_km = round(km * scale, 1)`：

- 若 `new_km < 2.0`：改为 `rest`（`distance_km=None, duration_min=None, target_pace=None, intensity="easy"`），`reasons` 记录「调整后距离不足 2 km，建议转为休息」。
- 否则：更新 `distance_km = new_km`，若课型未变，`target_pace` 保持不变；若距离变化但课型未变，`intensity` 保持不变。`notes` 按第 5 节规则处理（课型未变时保持原 notes 不变）。
- `rest`、`strength`、`cross` 课距离不缩放。

**第 2 步：强度间隔护栏第一遍（共用规则，详见下文）**

**第 3 步：顺补课插入（仅 `catch_up` 模式执行）**

1. 筛选候选漏课（来自回看窗口内的本计划原课）：`session_type` 在 `{"tempo", "interval", "long"}` 中、`completed_activity_id is None`、`date` 在 `[past_start, past_end]` 内，且该课日期当天在 `past_activities` 中**没有任何跑步活动**（当天跑了但未匹配上的跑步不视为完全漏课，不触发顺补）。按 `(date, week_index, id)` 升序排序。
2. 最多成功放入 `MAX_CATCH_UP = 1` 节即停止；若候选漏课数 > 成功放入数（含找到 0 个合法空档的情况），在 `warnings` 写明「最多只安排 1 节顺补，其余漏课建议放弃以免负荷叠加」或未找到合规空档的具体原因。
3. 为单节漏课寻找目标格子，按日期升序（离今天最近优先）遍历 `d` 属于 `[today + 1, today + 6]`（**不含今天**）：
   - 存在唯一一节落在 `d` 的格子课 `slot`（同一天无其他并行课次），且 `slot` 在当前工作副本中的 `session_type == "rest"` 且 `completed_activity_id is None`；
   - `slot` 的邻日 `d - 1` 和 `d + 1` 在**当前工作副本**中都不为强度课且 `session_type != "long"`（`d + 1` 超出 `W_future` 即 `today + 7` 时，取该计划 `date == today + 7` 的原计划课判断；若没有该日课程则视为安全）；
   - 计算周量预算：`baseline_weekly_km = snapshot["baseline_weekly_km"]`（从快照读取，不在规则函数里查库）。当前 `orig_future_km` 用当前工作副本的 `W_future` 非 race 跑步跑量（不含 race）计算，`cap_km = max(orig_future_km, baseline_weekly_km or 0.0) * 1.05`。
   - 将 `slot` 暂设为本漏课的 `session_type`、`intensity`（按 `plan_generate` 的 `INTENSITY_BY_TYPE` 映射：`long → moderate`，`tempo/interval → hard`）、`target_pace`（按 `plan_generate.PACE_KEY_BY_TYPE`：easy/long 用 `E`，tempo 用 `T`，interval 用 `I`，从 `paces` 生成区间；无对应配速区间则为 `None`）、`distance_km = 漏课原 distance_km`（若原漏课距离为空则跳过该候选，不补无距离强度课）。
   - 加入顺补课后的总未来跑量 `total_km` 若超过 `cap_km`（容差 0.05 km）：只压缩 `W_future` 内其他 `easy` 课（不含本顺补课）的 `distance_km`，按各 easy 课当前距离占比等比下调，且每节 easy 下限为 `2.0 km`（低于 2.0 km 会导致该 easy 消失，因此下限取 `max(2.0, round(..., 1))`）。四舍五入到 0.1 km 后若因合计尾差超出 `cap_km`，先从仍高于 `2.0 km` 的 easy 课中按 `0.1 km` 步长（优先减当前最大者）回收尾差；回收后仍高于 `cap_km + 0.05` 才放弃该格子候选，恢复工作副本，继续尝试下一个 `d`；所有格子都不行则放弃该漏课并写 `warnings`。
   - 格子确认后：`slot` 的 `notes` 按备注规则处理（原 notes 为空或属于默认文案集 → `"{新课型默认文案}（补 {MM-DD}）"`，否则保留用户自定义备注）；在 `changes` 对应项的 `reasons` 写明「顺延补 {原漏课日期} 漏跑的{课型标签}，借用原休息日」。标记 `meta.catch_up_applied = True` 并结束本步（只补 1 节）。

**第 4 步：强度间隔护栏第二遍（共用规则）**

在顺补课插入后的工作副本上再跑一遍强度间隔护栏。若顺补课本身因此会被降级（理论上邻日检查已排除，仅作为兜底），则**撤销该次顺补课、恢复被借用的 `rest` 格子**，写 `warnings` 说明顺补课因强度间隔约束未保留，`meta.catch_up_applied = False`；其他非顺补课的护栏修改保留。

### 4.4 强度间隔护栏（第 2、4 步共用的纯子函数）

对 `W_future` 按日期升序（`today` → `today+6`）从左到右单遍扫描，直接在工作副本上修改：

1. **昨天疲劳 → 今天降级**：取昨天 `today - 1` 的跑步活动（可能多条，任一命中即算）。每条活动的有效课型优先取 `classifications` 的 `run_type`（若 `run_type` 为 `unclassified` 或缺失则回退到当天已关联 `plan_sessions` 的 `session_type`）。若有效 `run_type` 属于 `{"tempo", "interval", "race", "hard", "long"}` 或分类 `intensity == "hard"`，则昨天视为 hard/long。若今天的工作副本课为强度课 → 将今天该课降级为 `easy`，`reasons` 写「昨天已有强度/长距离负荷，建议今天改为轻松跑」。若今天有同一天多节课，逐节按规则判断。
2. **未来连续高强度 → 后一天降级**：扫描 `d` 从 `today + 1` 到 `today + 6`（左到右单遍扫描）：若 `d` 当天某节课在工作副本中为强度课，且前一天 `d - 1` 的工作副本课（经第 1 小步及本次扫描前序修改后的最新状态）中存在强度课 → 将该课降级为 `easy`，`reasons` 写「连续两天高强度，建议改为轻松跑」。因为前一天的课若已被降为 easy 就不再是强度课，所以不会连锁误伤第 3 天。
   - `long` 课本身不算强度课（除非 `intensity == "hard"`），因此 `tempo` / `interval` 后接 `long` 不触发降级。

**`race` 比赛课保护**：两条降级规则在检查待降级课都显式排除 `session_type == "race"`（比赛课绝不降级）；但 `race` 在判断「前一天是否为 hard」时仍作为高强度负荷输入。

「降级为 `easy`」统一定义：`session_type = "easy"`，`intensity = "easy"`，`target_pace` = `paces.E` 区间（`fast`/`slow` 秒数取整转 `m:ss` 格式，缺任一则 `None`），`distance_km` 保持当前值，`notes` 按第 5 节规则处理。降级理由写入该课 `reasons`（若同一节课因跑量缩放和护栏都被改，合并 `reasons`，保留一条按首次出现顺序排列的变更项）。

#### 默认文案集合与 `notes` 更新规则

系统默认课型文案集 `DEFAULT_NOTES`：`{"轻松跑", "长距离", "乳酸阈值", "间歇", "休息", "力量训练", "比赛日", "马拉松配速节奏"}`。

- 课型**未改变**的普通距离缩放：不改 `notes`。
- 课型改变（降级 easy、转 rest、顺补改课）：若原 `notes` 为 `None`、空字符串或属于 `DEFAULT_NOTES`，更新为新课型默认文案（`easy → 轻松跑`、`rest → 休息`，顺补按 4.3 第 3 步格式）；否则原样保留自定义 `notes`。

### 4.5 `changes` 与 `meta` 输出格式

`build_adjustment` 返回 `{"changes": [...], "meta": {...}}`。只把 `after` 与 `before` 不同的工作副本课放入 `changes`，按 `(date, session_id)` 升序排列：

`before` / `after` 均固定包含全部 6 个可变字段：`session_type`、`distance_km`、`duration_min`、`target_pace`、`intensity`、`notes`：

```json
{
  "session_id": "未来被修改的那节课ID（顺补模式下为被借用的未来rest课ID）",
  "date": "YYYY-MM-DD",
  "before": {"session_type": "tempo", "distance_km": 10.0, "duration_min": null, "target_pace": "4:50-5:00", "intensity": "hard", "notes": "乳酸阈值"},
  "after":  {"session_type": "easy", "distance_km": 8.0, "duration_min": null, "target_pace": "5:30-6:00", "intensity": "easy", "notes": "轻松跑"},
  "reasons": ["..."]
}
```

`meta` 字段（所有键始终存在）：

- `past_planned_km`、`past_actual_km`：浮点数，保留 1 位小数
- `completion_ratio`：保留 2 位小数的浮点数或 `null`
- `orig_future_km`、`new_future_km`：浮点数，保留 1 位小数
- `missed_quality_count`：整数，回看窗口内符合顺补候选条件（不看是否有空档）的漏课总数
- `catch_up_applied`：bool
- `warnings`：`string[]`
- `message`：`str | None`——`changes` 为空时为 `"未来 7 天课表已符合近期完成情况，无需调整"`，`changes` 非空时为 `None`。

## 5. API 契约（挂载在现有 `api.py` 的 `/api` router）

请求体模型用 Pydantic（`extra="forbid"` 或按 `api.py` 现有 Body 模型惯例），`strategy` 限定 `Literal["conservative", "catch_up"]`（`preview` 缺省为 `"conservative"`）。

### 5.1 `POST /api/plans/{plan_id}/adjust/preview`

- 依赖：`Depends(current_user)`、`Depends(get_conn)`。
- 错误：
  - 未登录：401；
  - 计划不存在或不属于当前用户：404，`detail="计划不存在"`；
  - 计划 `status != "active"`：422，`detail="只能微调当前进行中的计划"`；
  - 非法 `strategy` 或请求体格式错误：422。
- 无数据判定（满足全部条件才报 422）：回看窗口内本计划没有跑步课、过去 7 天用户无任何跑步活动，且 `W_future` 内本计划没有任何跑步课 → 422 `detail="最近一周没有可用于微调的课表或跑步记录"`。否则正常返回 200（哪怕 `changes` 为空）。
- 响应 200：

```json
{
  "plan_id": "原请求plan_id",
  "strategy": "conservative",
  "window": {"past_start": "...", "past_end": "...", "start": "...", "end": "..."},
  "requires_copy": false,
  "base_fingerprint": "<64位sha256>",
  "changes": [ /* 见4.5 */ ],
  "meta": { /* 见4.5 */ }
}
```

`requires_copy` 等于 `bool(plan.read_only)`。

### 5.2 `POST /api/plans/{plan_id}/adjust/apply`

- 入参：`{"strategy": "conservative" | "catch_up", "base_fingerprint": "<64 hex>"}`，必填，缺一或非法返回 422。
- 鉴权与归属/状态校验同 preview（401 / 404 / 422）。
- 事务流程（固定按以下步骤实现，保证单事务原子性）：
  - 在事务内**绝不调用**任何内部会 `conn.commit()` 或带 `with conn:` 的函数（例如 `match_plan_activities`、默认参数的 `save_profile`、`update_session`）。
  - 顺序：
    1. **事务外预检**：校验登录与归属（不存在 404）、`status == "active"`（否则 422）；调用 `match_plan_activities(conn, user_id, plan_id)` 同步完成关联落库；调用纯 SELECT 的 `load_snapshot` 并比对 `compute_fingerprint(snapshot) == body.base_fingerprint`，不等则直接抛出 `FingerprintMismatchError`（由 `api.py` 捕获映射为 HTTP **409**，`detail="计划课表或完成情况已变化，请重新生成微调预览"`，预检提前拦截过期请求，减少事务冲突）。
    2. **开启原子事务**：若 `conn.in_transaction` 为真先 `conn.rollback()` 清理残留；执行 `conn.execute("BEGIN IMMEDIATE")` 获取 SQLite 写锁（其他并发写会在此排队，直到本事务提交或回滚）。
    3. 事务内用纯 SELECT 重新读取源计划行与快照，再次校验归属与 `status == 'active'` 并复核 `compute_fingerprint(snapshot) == body.base_fingerprint`（事务内复核）。若不一致：抛出 `plan_adjust.FingerprintMismatchError`（触发事务回滚，由 `api.py` 捕获映射为 HTTP **409**，`detail` 同预检）。
    4. 若源 `plan.read_only` 为真：调用 `plans` 中抽出的无提交内部函数 `_copy_plan_rows(conn, user_id, plan_id) -> str` 创建副本（沿用现有 `COPY_SUFFIX = "（副本）"`、`source="manual"`、`read_only=0`、`status='active'`；副本课次的 `completed_activity_id` 仅普通副本按原逻辑置 `NULL`（微调副本保留完成关联），因未来课本来就不带完成关联，微调规则也只改未来 `completed_activity_id IS NULL` 的课，过去历史不动，不受影响）。目标 `plan_id` 改为新 `copy_id`。
    5. 在事务内用纯 SELECT 读取目标计划的最新 `sessions`，构造目标快照并重新运行 `build_adjustment(target_snapshot, strategy, today)`（这样副本新生成的 `session_id` 自然正确，不依赖预览里的旧 ID）。
    6. 对返回的每个 change 执行 `UPDATE plan_sessions SET session_type=?, distance_km=?, duration_min=?, target_pace=?, intensity=?, notes=?, updated_at=? WHERE id=? AND plan_id=? AND user_id=? AND completed_activity_id IS NULL`（最后这个 `completed_activity_id IS NULL` 是兜底防误写已跑课；若某条影响行数为 0 则抛 `FingerprintMismatchError` 触发整体回滚并由 `api.py` 映射返回 409）。
    7. 仅当第 4 步发生了复制时：调用 `save_profile(conn, user_id, {"current_plan_id": target_id}, commit=False)` 把新副本设为当前计划（`save_profile` 按第 6 节加 `commit: bool = True` 可选参数，默认行为完全不变）。若目标是原本就可编辑的计划，即使它不是当前 `current_plan_id`（例如正在预览未激活副本），前端原地更新时也只更新 `state.plan`、保留 `state.currentPlanId`，不偷偷切换当前计划；后端 apply 在请求期间同时占用 `state.busy`，阻断并发的计划激活/复制操作。
    8. 更新目标 `training_plans.updated_at = now`（仅当有课次变更或发生复制时更新，若 `applied_count == 0` 且未复制则原样提交空操作）。
    9. `conn.commit()`。以上第 2～8 步统一包在 `try/except` 中，任何异常（含第 3、6 步主动抛出的 `FingerprintMismatchError`）都先执行 `conn.rollback()` 再原样 `raise`（`api.py` 将 `FingerprintMismatchError` 映射为 HTTP 409，其余非 `HTTPException` 异常返回 500），确保不留下半成品副本或半套 UPDATE。
- 响应 200：

```json
{
  "applied_count": 2,
  "strategy": "conservative",
  "plan_id": "目标计划ID（原地更新时为原ID，复制副本时为新副本ID）",
  "plan": { /* 与 GET /plans/active 的 plan 结构一致的完整 payload */ },
  "changes": [ /* 本次事务内实际应用的变更 */ ]
}
```

- 写库异常：事务整体 rollback，异常向上抛，不留下半成品副本或半套 UPDATE。

## 6. 为支撑原子写回的最小重构

- `product/server/boxgrid/plans.py`：
  - 抽出 `_copy_plan_rows(conn, user_id, plan_id, *, preserve_completed: bool = False) -> str`：执行原 `copy_plan` 里的 `INSERT INTO training_plans` 与循环 `INSERT INTO plan_sessions`（不包 `with conn:`、不 commit、不调用 `match_plan_activities`），返回 `copy_id`。
  - 公开 `copy_plan(conn, user_id, plan_id)` 改为 `with conn: copy_id = _copy_plan_rows(...)` 然后返回原有 `_plan_payload`，外部行为与返回值保持不变。
- `product/server/boxgrid/profile_service.py`：`save_profile(conn, user_id, patch, commit: bool = True)`，仅当 `commit` 为 True 时执行 `conn.commit()`，其余逻辑不变。
- 这两个文件均不在并行「跑鞋 CSV 型号库」分支的修改文件列表内。

## 7. 前端设计

### 7.1 涉及文件

- `product/web/plan.html`：新增微调面板 DOM；所有本地 CSS/JS 引用的 `?v=` 缓存版本统一升级为同一个新版本（如 `v=20261231a`），保持 `plan-html.test.js` 的版本一致性检查通过。
- `product/web/plan-view.js`：新增纯渲染函数 `renderAdjustPreview(payload)` 并在 UMD 导出对象中暴露；全部动态文本经现有 `esc()` 转义。
- `product/web/plan.js`：状态、事件绑定、请求编排与视图刷新。
- `product/web/api.js`：新增 `previewPlanAdjust(planId, strategy)`、`applyPlanAdjust(planId, body)` 两个方法；若底层 `request` 抛出的 `Error` 尚未带 HTTP 状态码，为其附加 `err.status = response.status`（向后兼容，不改变错误文案）。
- 不改 `styles.css`：全部复用现有 `panel`、`panel__head`、`panel__body`、`plan-tools__row`、`btn`、`btn--ghost`、`btn--small`、`tag`、`status`、`plan` 表格与 `plan__note` 等已有类。

### 7.2 面板与交互

在 `#plan-check` 之后、「我的计划」section 之前插入：

```html
<section class="panel" id="plan-adjust-panel" hidden>
  <div class="panel__head">
    <h2>按完成情况微调</h2>
    <p>参考过去 7 天完成与漏跑情况，预览未来 7 天调整；确认后才会写入计划。</p>
  </div>
  <div class="panel__body">
    <div class="plan-tools__row" role="radiogroup" aria-label="微调模式">
      <label class="check"><input type="radio" name="adjust-strategy" value="conservative" checked> 保守恢复（不硬补课，防追量）</label>
      <label class="check"><input type="radio" name="adjust-strategy" value="catch_up"> 顺延补课（有空档时最多补 1 节强度/长距离）</label>
    </div>
    <div class="plan-tools__row">
      <button id="adjust-preview-btn" class="btn btn--ghost" type="button">生成微调预览</button>
    </div>
    <div id="plan-adjust-preview"></div>
  </div>
</section>
```

（具体 label 类名以 `styles.css` 现有单选/复选样式为准，保持不新增 CSS。）

- 仅当 `state.plans` 中存在当前激活计划（即计划页加载出当前计划对象）时取消 `hidden`；无计划时保持 `hidden`。
- `state.adjust = { strategy: "conservative", preview: null, loading: false, applying: false, dirtyStrategy: false }`。

### 7.3 预览与确认状态机

- 点击「生成微调预览」：
  - 若 `state.adjust.loading || state.adjust.applying` 直接忽略（防连点重复请求）。
  - 请求期间 `loading=true`，禁用 `#adjust-preview-btn`、两个模式 radio、确认按钮（如已渲染）及页面已有的 `#generate-week`、`#generate-race`、`#sync-garmin`（避免并发改课表），按钮文案显示「正在生成预览…」。
  - 调 `POST /api/plans/{当前计划id}/adjust/preview`（body `{strategy}`）。成功后把响应存入 `state.adjust.preview` 并设 `dirtyStrategy=false`，渲染预览，显示 `#plan-adjust-panel`。
  - 失败：保留旧预览与当前课表不变，在面板内状态区显示后端返回的中文 `detail`（无 `detail` 时用「微调预览生成失败，请稍后重试」），并提供重新点击「生成微调预览」重试。
- 切换模式 radio：
  - 更新 `state.adjust.strategy`，立即重新触发一次预览请求（无需先点按钮）。
  - 新预览未返回前（或请求失败时）将 `dirtyStrategy` 置为 true，**确认按钮强制禁用**，并提示「模式已切换，正在重新生成预览…」。这样确认按钮提交的 `strategy` 与 `base_fingerprint` **永远来自同一次 preview 响应**。
- 预览渲染（`renderAdjustPreview`）：
  - 摘要行：过去 7 天完成率（百分比或「—」）、计划/实际跑量、未来 7 天调整前后跑量；`meta.warnings` 逐条渲染。
  - 若 `requires_copy === true`，显示说明：「当前为 Garmin 只读计划：确认后将自动复制可编辑副本、应用微调并设为当前计划，原 Garmin 计划保持不变。」
  - 若有变更：渲染逐课 diff 表（列：日期、原计划、微调后、原因），原计划与微调后展示课型中文标签 + `km` + `target_pace`；课型标签用现有课型中文映射（无映射时回退原字符串）。
  - 底部：「确认应用微调（N 处变更）」按钮（`data-apply-adjust`）和「收起」按钮（`data-close-adjust`）。`changes.length === 0` 时确认按钮 `disabled` 并显示「无需调整」提示。
- 点击「确认应用微调」：
  - 前置校验：`state.adjust.preview` 存在、`dirtyStrategy === false`、`!loading && !applying`。
  - 期间 `applying=true`，禁用确认、预览按钮与模式 radio。
  - 调 `POST /api/plans/{preview.plan_id}/adjust/apply`，body `{strategy: preview.strategy, base_fingerprint: preview.base_fingerprint}`。
  - 成功：清空 `preview`（或收起预览区），状态显示「已应用 N 处微调」；若 `response.plan_id !== preview.plan_id`（发生了复制），重新加载计划列表并把当前查看计划切到新 `plan_id`，`selectedWeek = null` 后重渲；若 `plan_id` 未变，原地刷新当前计划数据、周视图与检查结论（保留 `selectedWeek` 若该周仍存在）。
  - 收到 409（`err.status === 409`）：不自动重发 apply，也不直接清空面板报错；保留当前 `state.adjust.strategy`，显示「计划课表或完成情况已更新，正在刷新预览…」，自动重新调一次 preview 并渲染新预览供用户再次确认。
  - 其他错误（401 由 `api.js` 现有跳转处理；422/500/网络错误）：保留当前预览与课表，`applying=false` 后恢复按钮可用（若 `dirtyStrategy` 则确认按钮仍禁用），显示可重试错误信息。

## 8. 测试计划

### 8.1 后端单元测试 `product/server/tests/test_plan_adjust.py`

- 窗口边界：`today - 1` 的未关联强度课算漏跑，`today` 的未关联课不算漏跑且属于 `W_future`。
- 绝不改动课：过去课、无日期课、`completed_activity_id` 非空的课（含今天已跑）、`race` 课、`today+7` 课均不出现在 `changes` 中。
- `conservative`：完成率 `<0.70`（含 0.50）→ 系数 0.70；`0.70~1.30` 不变；`>1.30` → 0.90；`ratio=None` 不缩放且写 warning；缩放后 `<2.0km` 转 `rest`；未匹配活动计入 `past_actual_km`。
- 强度护栏：昨天实际 hard/long（分类 manual 或回退关联计划课）→ 今天 hard 降 easy；连续两天 hard → 后一天降 easy 且不会连锁把第 3 天也误降（若后一天已降 easy 则第 3 天保留）；`tempo` 后 `long` 不降级；降级后 `target_pace` 使用 `paces.E`（`m:ss` 格式）、`intensity='easy'`、默认 notes 换成「轻松跑」、自定义 notes 保留；`date` / `day_of_week` / `week_index` 不变。
- `catch_up`：只补 `tempo/interval/long` 且当天 `past_activities` 无任何跑步；当天有未匹配轻松跑不触发；`easy` 漏跑不补；最多补 1 节且按最早漏课日期优先；只借唯一 `rest` 格、前后日（含查 `today+7`）非 hard 非 long；不含今天作为补课日；周量超 `cap_km` 时先等比压 easy 到下限 2km，压不下则放弃并写 warning；`notes` 为「课型（补 MM-DD）」；`changes[].session_id` 是被改的未来 `rest` 格 ID。
- 指纹：相同快照不同列表顺序哈希一致；改任一未来课、补关联活动、新增/修改回看期活动、改 classification、改 `paces` 都会改变哈希。

### 8.2 后端接口测试 `product/server/tests/test_plan_adjust_api.py`

使用临时 SQLite 库与 FastAPI TestClient（参考现有 `test_plans_api.py` 的用户/会话 fixture 模式）：

- 未登录 401；跨用户访问他人 `plan_id` preview 与 apply 均 404；非 active 计划 422；非法 `strategy` 或 apply 缺 `base_fingerprint` 422；完全无数据计划 preview 422。
- 可编辑 active 计划：preview 不修改数据库任何行；apply 返回 200 并原地更新变更课，`plan_id` 不变、`read_only` 不变；若该计划不是 `current_plan_id` 则保持不变。
- Garmin 只读计划（`read_only=1`）：preview `requires_copy=true` 且数据库无新增计划；apply 后生成 `source='manual'`、`read_only=0` 的副本，原 Garmin 计划及其课次完全不变，副本课次已按新值更新，`current_plan_id` 指向副本。
- 竞态与幂等：preview 后新增一条回看期跑步活动或手动改一节未来课 → apply 返回 409，且课表保持修改后的状态、未应用任何微调项；apply 成功后拿旧 `base_fingerprint` 再 apply → 409。
- 原子性：monkeypatch 使第 2 条 UPDATE 或复制后的 UPDATE 抛异常 → 验证无新副本残留、已执行的 UPDATE 也已回滚。

### 8.3 前端测试

- `product/web/test/plan-view.test.js`：新增 `renderAdjustPreview` 用例——`changes`/`reasons`/`warnings`/`notes` 中的 HTML 特殊字符被转义（无 `<script>` 注入）；`changes=[]` 时确认按钮 disabled 且出现「无需调整」；`requires_copy=true` 时展示复制副本说明；摘要数字格式化正确。
- `product/web/test/plan-controller.test.js`：沿用现有 VM + `window.__planTest` 测试注入方式（扩展导出 `previewAdjust`、`applyAdjust`、`state.adjust` 等）：点击预览发送正确请求体并渲染；切换模式触发新 preview 且请求期间确认按钮禁用；apply 成功后原地刷新（plan_id 不变）与副本切换刷新（plan_id 变化）两条路径；apply 返回 409 时自动重拉 preview 且**不**自动重发 apply；连续点击只发出 1 个请求；preview/apply 失败保留原课表和重试能力。
- `product/web/test/plan-html.test.js`：确认 `plan.html` 结构合法且所有静态资源 `?v=` 版本一致。

## 9. 隐私、多租户与交付约束

- 不新增表、不改 `schema.sql`、不改 `db.py`。只写既有 `training_plans`、`plan_sessions`、`user_profiles`——这三张表已被现有账号导出与注销删除流程覆盖。
- 所有 SQL 的 `SELECT` / `UPDATE` / `INSERT` 均限定当前 `user_id`；apply 的 UPDATE 同时带 `id AND plan_id AND user_id AND completed_activity_id IS NULL` 条件并检查影响行数。
- 并行隔离：本功能在独立 worktree `.worktrees/feat-plan-adjust`（分支 `feat/plan-adjust`，从 `origin/main` 切出）开发。避免修改跑鞋型号库会话正在改的文件（`schema.sql`、`db.py`、`shoes.py`、后端 `shoes` 相关逻辑、`shoe_catalog.py`、`shoes.html`、`shoes.js`、`view.js`、`styles.css`、`shoe-adapter.js`）。在 `api.py` 与 `web/api.js` 中只在 plans 相关函数附近追加，尽量减少合并冲突。
- 交付门禁：本地跑通 `bash scripts/quality.sh`（ruff、mypy 既有约定、Bandit 按现有配置、后端 pytest、前端 `node --test`）；向 GitHub `main` 提 PR；GitHub 分支保护要求 `backend` 与 `web` 两个 CI job 通过。CodeRabbit 评审意见逐条核实修复后再合并。
