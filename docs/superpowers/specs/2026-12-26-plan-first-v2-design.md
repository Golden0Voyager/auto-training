# 盒练 v2：训练计划优先设计

- 日期：2026-12-26
- 状态：待确认
- 取代：`2026-12-17-shoe-matrix-v1-design.md` 的产品主线（鞋矩阵保留为执行层）
- 目标读者：实现者、产品作者、alpha 用户

---

## 1. 意图与为什么

v1 把「鞋盒矩阵」当首页，适合已经知道自己练什么、鞋柜已建好的跑者。但新用户打开后看到的是空矩阵，不知道为什么练、今天该练什么，也不知道矩阵和自己目标的关系。

v2 改成**计划优先**：

> 先问清楚用户想练什么、想提高什么、现在什么水平；再拉手表数据和近期训练，生成画像；然后确认或导入一份训练计划；最后按计划里的每次训练推荐跑鞋。

鞋盒矩阵从主角变成执行层：它仍然决定「今天穿哪双」，但必须先有「今天练什么」。

### 成功的样子

- 新用户 3 分钟内完成 3 个问题，知道系统理解了他的目标。
- 同步 Garmin 后能说清：最近 4 周跑了多少、最长多远、强度分布、强项/弱项。
- 有 Garmin 计划就同步；没有就上传整份计划（图片/PDF），确认后看到本周课表。
- 今天页给出：这课是否按计划、为什么、今天穿哪双、备选是谁。
- 没有计划的新用户也能得到一条「今天建议」，不被空状态卡住。

### 非目标（v2 T1 不做）

- 不做 AI 对话教练，不做聊天式交互。
- 不做医疗诊断、伤病预测、防伤承诺。
- 不做 COROS/Apple Health 同步（T1 只做 Garmin；其他品牌后续）。
- 不做完整比赛周期计划的自动生成（T3）；T1 只做「已有计划检查 + 今日建议」。
- 不做支付、社交、训练营。
- 不做自动信任模型解析结果；用户必须确认。

### 反目标（技术上成功、产品上失败）

- 用户上传计划后看到一堆错行，还要自己重填。
- 系统把「负荷偏高」说成「你会受伤」。
- 用户不知道鞋推荐和今天课表的关系。
- 为了 AI 而 AI：解析错、解释长、不可校正。

---

## 2. 信息架构（已选 A）

底部四个入口：

```
今天 | 计划 | 鞋柜 | 我的
```

- **今天**：今天的计划课、检查结论、穿鞋建议、最近一次训练。没有计划时显示「生成今天」或「上传计划」。
- **计划**：当前计划、本周/下周课表、同步/上传/切换计划；T2/T3 后在这里选「生成 7 天 / 比赛周期」。
- **鞋柜**：现有鞋盒矩阵 + 鞋柜；保留角色矩阵，但入口从首页降级。
- **我的**：3 个 onboarding 答案、画像、连接、数据导出/删除。

新用户首次登录进入 onboarding，完成后落到「今天」。

### 为什么不是 B/C

- B（计划/鞋柜双 Tab）：开发快，但用户要在两个地方来回切，鞋推荐缺少「今天这课」的上下文。
- C（对话式）：灵活但不可控，和「不做 AI 对话教练」冲突，范围最大。
- A 把「计划 → 今天 → 鞋」串成一条线，符合用户描述，也保留矩阵作为专业工具。

---

## 3. 用户流程

### 3.1 新用户 onboarding（3 个问题）

**第 1 问：你想练什么？**

- 比赛：5K / 10K / 半马 / 全马 / 其他距离
  - 比赛日期（可选）
  - 目标成绩（可选）
- 规律训练 / 健康跑
- 减量 / 恢复
- 其他（自由文本）

**第 2 问：你想提高什么？**（多选 + 自由文本）

- 耐力底子
- 速度/配速
- 比赛成绩
- 训练稳定性
- 跑姿/步频（仅记录，不做医疗判断）
- 其他

**第 3 问：你现在的水平？**

- 最近 3 个月平均周跑量（km）
- 最近 3 个月最长一次距离（km）
- 最近比赛/ PB（距离 + 成绩，可选）
- 每周可训练天数
- 是否做过力量训练（可选）

> 三问只收「计划需要的最小信息」。步频、过度内旋等鞋相关字段仍可在「我的」里补，不阻塞 onboarding。

### 3.2 连接手表

- Garmin：Web 端粘贴 `garmin_tokens.json`；iOS 壳后续用 WebView ticket 换 DI token（M1b）。
- 允许「先跳过」：用 onboarding 里的周跑量/最长距离做基础画像；计划仍可上传。
- T1 只同步：
  - 活动（已有）
  - 装备（已有）
  - 进行中的 training plan（`get_active_training_plans`）
  - 未来 scheduled workouts（`get_scheduled_workouts_by_period`）
  - 健康指标 best effort（VO2max、静息心率、HRV、训练状态；拿不到不阻塞）

### 3.3 画像

画像不是一段 AI 彩虹屁，而是**有证据的强项/弱项**：

- 耐力底子：最长距离、周跑量、长距离频率
- 速度：最近比赛/PB、hard 次数；interval/tempo 只在实际课型可确认时统计
- 稳定性：最近 8 周有跑步的周数、每周训练天数
- 实际强度分布：实际跑步的 long / hard / easy 分类（见 4.2）
- 负荷承受：7 天/28 天跑量、训练负荷趋势
- 比赛准备度：目标日期、剩余周数、最长距离差距

每个结论带：

- 证据（例如「最近 4 周平均 42 km，最长 24 km」）
- 置信度（低/中/高；数据不足时明说）
- 用户可编辑/否定

### 3.4 计划来源（优先级）

1. **Garmin active training plan**：有则同步 tasks，转成周-课。
2. **Garmin scheduled workouts**：没有 active plan 但有未来跑步课，则用日历课表；力量课也进来算负荷，但不推荐跑鞋。
3. **上传整份计划**：手表没有跑步计划时，问「你有没有进行中的课表？」→ 上传图片/PDF。
4. **生成今天**：没有计划、也不想上传时，T1 给一条今日建议兜底；完整 7 天/比赛周期在 T2/T3。

如果同时存在 Garmin 计划和上传计划，默认用 Garmin，用户可在「计划」里切换。

### 3.5 上传整份计划

- 支持：PNG/JPG/WebP/PDF，单文件 ≤ 10 MB，PDF ≤ 5 页。
- 解析：
  - PDF 有文本层 → 抽文本；文本不足 → 渲染成图片。
  - 图片/渲染页 → 视觉模型（OpenAI-compatible 适配层）。
  - 严格 JSON schema；解析结果进入「确认表格」，不直接生效。
- 确认表格：
  - 按周展示：周次、日期/星期、课型、距离、时长、目标配速/强度、备注。
  - 可编辑、删除、添加行；可设置「计划开始日期」和「当前第几周」。
  - 不确定字段留空，不猜。
- 解析失败：显示原因 + 手动填表入口；用户不会卡死。
- 隐私：上传文件只用于解析，解析后不长期保存原图；结构化计划保存在用户账号下；解析前明确告知会发送给模型 provider。

### 3.6 今日页

```
今天 12/26 周六
┌─────────────────────────────┐
│ 计划：轻松跑 10 km / 5:45-6:15 │
│ 结论：按计划                  │
│ 理由：昨天休息；本周量 +8%     │
├─────────────────────────────┤
│ 今天穿：赤兔 7               │
│ 备选：强风 2 PRO             │
│ 原因：轻松跑、里程短、磨损低   │
├─────────────────────────────┤
│ [按计划] [改轻松跑] [今天休息] │
└─────────────────────────────┘
```

- 有跑步课 → 推荐跑鞋；力量/休息/交叉 → 不推荐跑鞋，显示「今天不用跑鞋」。
- 用户可切换「改轻松跑/休息」，鞋推荐随角色变化；不改原计划。
- 没有计划 → 显示「上传计划」或「生成今天」。

### 3.7 计划页

- 当前计划：名称、目标、开始/比赛日期、当前周。
- 本周课表：7 天列表，已完成/未完成/今天。
- 检查摘要：周量、强度、长距离、休息、力量。
- 操作：同步 Garmin、上传计划、切换计划、生成今天（T1）、生成 7 天/比赛周期（T2/T3）。

---

## 4. 计划检查规则（确定性）

> 文案统一用「建议/参考/负荷变化」，不用「会受伤/防止受伤」。

### 4.1 周检查

- **周跑量**：计划周量 vs 最近 4 周平均。
  - +15% 以上：提示「增幅偏大」
  - +25% 以上：强提示「建议降量或增加休息」
  - 数据不足 2 周：显示「数据不足，按计划执行」
- **长距离**：计划最长 vs 最近 28 天长距离。
  - 跳跃 > 10–15%：提示「长距离增幅偏大」
- **强度**：连续 2 天 hard（interval/tempo/race）→ 提示「连续高强度」
- **休息**：7 天无 rest/easy → 提示「本周没有轻松日」
- **力量**：力量课 ≥ 2 次且紧贴 hard 跑 → 提示「力量与高强度日相邻」
- **减量**：比赛前 14 天，计划周量应下降；未下降 → 提示「赛前减量不足」

### 4.2 实际跑步分类

T1 对实际跑步做最小分类，避免画像和今日规则只依赖计划：

- 先看是否匹配计划课：匹配则用计划课型/强度，置信度高。
- long：时长 ≥90 分钟，或距离 ≥ max(15 km, 最近 8 周单次距离中位数 ×1.5)。
- hard：Garmin `training_load` ≥ 最近 28 天中位数 ×1.5，或按校准后的阈值配速持续 ≥20 分钟。
- easy：低于 hard 阈值且不是 long。
- interval / tempo：只有计划课匹配或用户手动纠正时才标记；否则归入 hard，不猜。
- 缺 training load / 配速区间 → `unclassified`，不参与 hard 规则。
- 用户可在「今天 → 最近训练」里改课型；修正写 `activity_classifications`，source=manual。
- 今日/周检查优先用实际分类；实际 `unclassified` 时回退到计划课。

> 阈值是作者可调的初始值，不写成医学建议。

### 4.3 今日检查

- 昨天 hard/long + 今天 hard → 建议改轻松
- 最近 7 天负荷显著高于 28 天平均 → 建议降强度
- 计划 hard 但最近连续 hard → 建议调整
- 计划轻松但用户选了「改轻松跑」→ 正常
- 数据不足 → 「按计划执行，跑后记录感受」

### 4.4 结果等级

- `on_track`：按计划
- `adjust`：建议调整（给出 1–2 条具体建议）
- `rest`：建议休息/改轻松
- `insufficient_data`：数据不足

用户始终可以忽略建议；记录选择，用于后续调优。

---

## 5. 跑鞋推荐映射

| 计划课型 | 鞋角色 |
|---|---|
| race | RACE |
| interval / tempo | SPEED |
| long | LONG |
| easy | DAILY |
| recovery | RECOVERY |
| strength / rest / cross | 不推荐 |

- 复用现有 `assets/engine.js` + `product/web/matrix.js` 的角色/评分/磨损/偏好。
- 传入：课型、距离、目标配速（区间取中值或慢端）、用户档案、鞋柜。
- 输出：主选、备选、评分、磨损、剩余 km、理由、缺口。
- 无合适鞋：显示「鞋柜缺口」+ 下一双建议；不硬推。
- 用户可手动换鞋；记录选择。

---

## 6. 数据模型

### 6.1 扩展现有表

- `user_profiles.profile_json` 扩展：
  - `goal`: `{type, race_distance, race_date, target_time}`
  - `improve`: `string[]`
  - `level`: `{weekly_km, longest_km, recent_race, days_per_week, strength}`
  - `timezone`: 默认 `Asia/Shanghai`
  - `paces`: E/M/T/I 配速；`paces_calibrated`: bool
  - `analysis_overrides`: 用户否定/修正的画像结论
  - `onboarding_completed_at`
- 保持现有 `activities`、`gear_items`、`user_shoes`、`shoe_assignments`、`connections`。

### 6.2 新表

```sql
CREATE TABLE training_plans (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  source TEXT NOT NULL,              -- garmin_active | garmin_scheduled | upload | manual | generated_today | generated_week | generated_race
  name TEXT NOT NULL,
  goal_type TEXT,
  race_date TEXT,
  target_time TEXT,
  start_date TEXT,
  end_date TEXT,
  current_week INTEGER,
  status TEXT NOT NULL DEFAULT 'active', -- draft | active | completed | archived
  external_id TEXT,                  -- Garmin plan id / upload id
  read_only INTEGER NOT NULL DEFAULT 0,
  raw_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE plan_sessions (
  id TEXT PRIMARY KEY,
  plan_id TEXT NOT NULL REFERENCES training_plans(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id),
  week_index INTEGER NOT NULL,
  day_of_week INTEGER,               -- 1=Mon ... 7=Sun
  date TEXT,
  session_type TEXT NOT NULL,        -- easy | long | tempo | interval | race | strength | rest | cross
  distance_km REAL,
  duration_min REAL,
  target_pace TEXT,                  -- "5:40-6:00" or null
  intensity TEXT,                    -- easy | moderate | hard
  notes TEXT,
  source TEXT NOT NULL,
  external_id TEXT,                  -- Garmin workout/schedule id
  confirmed INTEGER NOT NULL DEFAULT 0,
  completed_activity_id INTEGER REFERENCES activities(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE plan_uploads (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  filename TEXT NOT NULL,
  mime TEXT NOT NULL,
  status TEXT NOT NULL,              -- parsing | parsed | failed | confirmed
  parsed_json TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE activity_classifications (
  activity_id INTEGER PRIMARY KEY REFERENCES activities(id) ON DELETE CASCADE,
  run_type TEXT NOT NULL,            -- easy | long | tempo | interval | race | strength | cross | other | unclassified
  intensity TEXT NOT NULL,           -- easy | moderate | hard
  confidence TEXT NOT NULL,          -- low | medium | high
  source TEXT NOT NULL,              -- planned_match | heuristic | manual
  updated_at TEXT NOT NULL
);

CREATE TABLE today_choices (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  date TEXT NOT NULL,
  plan_session_id TEXT REFERENCES plan_sessions(id) ON DELETE SET NULL,
  choice TEXT NOT NULL,              -- planned | easy | rest
  shoe_id TEXT REFERENCES user_shoes(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);
```

- 不长期保存原图/原 PDF；`plan_uploads` 只存解析结果和错误。
- `fitness_snapshots` 暂不建表：T1 从 `activities` 按需计算 7/28 天指标；健康指标在同步时缓存到 `profile_json` 或内存。若后续 T2 需要趋势，再加表。

### 6.3 计划课 ↔ 实际活动匹配

- 同本地日期（用户 `timezone`）+ 跑步 + 距离误差 ≤ max(20%, 2 km)。
- 一天多跑：选距离最接近的一课；一课只链一个活动。
- 计划匹配成功 → 写 `activity_classifications`（source=planned_match，high confidence）。
- 导入时前几周只匹配已有活动，不自动把没有活动的课标完成。
- 力量/交叉课按同日 + 活动类型匹配；没有匹配就显示未完成。

### 6.4 Garmin 同步与编辑策略

- Garmin 来源计划（active / scheduled）是**只读快照**；同步按外部 id upsert，重同步替换 Garmin 来源课。
- 同步时保留已匹配的 `completed_activity_id`（按日期/课型/距离规则重连）。
- 用户要编辑 Garmin 计划：`POST /api/plans/{id}/copy` 复制成 `manual` 计划，再编辑；原计划保留。
- Garmin 计划结束/消失：标记 `completed/archived`，不删除历史。
- 距离/配速缺失：先拉 workout 详情；仍缺则留空，检查显示「数据不足」，不猜。

### 6.5 配速校准与负荷口径

- 配速：优先最近比赛 PB（Riegel 折算）或 Garmin race prediction；写入 `user_profiles.paces`，标记 `paces_calibrated`。没有则用默认值并显示「未校准」。
- 训练负荷：优先 Garmin `training_load`；没有则用周 km/时长，并在证据里标明口径；空值 → `insufficient_data`。
- 力量/交叉课计入周负荷/休息规则，不计入跑鞋推荐。

### 6.6 当前计划选择

- `training_plans.status='active'` 可以有多个来源；按优先级选：
  1. `garmin_active`
  2. `garmin_scheduled`
  3. `upload`
  4. `manual`
  5. generated
- 用户可在「计划」页切换当前计划；切换只改 `status`/`current_plan_id`（可在 `user_profiles` 存 `current_plan_id`）。

---

## 7. API 设计

### 7.1 Onboarding / 画像

- `PUT /api/profile`（现有，扩展字段）：3 问答案、timezone。
- `GET /api/profile`：返回档案 + 画像摘要。
- `GET /api/profile/analysis`：计算强项/弱项、证据、置信度。

### 7.2 计划同步 / 上传 / 确认

- `POST /api/plans/sync-garmin`
  - 拉 active plans + scheduled workouts（未来 28 天）
  - 归一化为 `training_plans`/`plan_sessions`
  - 返回 `{plan_id, sessions, running_sessions, strength_sessions, active_plan_found}`
- `POST /api/plans/upload`（multipart）
  - 文件 → 解析 → `plan_uploads` draft
  - 返回 `{upload_id, status, draft}`
  - 失败返回错误 + `manual_entry_required: true`
- `POST /api/plans`：确认 draft / 手动表 → 创建 `training_plans` + `plan_sessions`
- `GET /api/plans/active`：当前计划 + 周视图
- `PATCH /api/plans/{id}`：切换当前/归档/编辑计划元信息
- `POST /api/plans/{id}/copy`：把 Garmin 只读计划复制成可编辑 manual 计划
- `PATCH /api/plans/{id}/sessions/{session_id}`：编辑单课（仅可编辑计划）
- `PATCH /api/activities/{id}/classification`：用户修正实际课型/强度

### 7.3 今天 / 检查 / 推荐

- `GET /api/today?date=YYYY-MM-DD`
  - 当前计划今天的课
  - 检查结果（on_track/adjust/rest/insufficient_data + reasons）
  - 鞋推荐（主选/备选/理由/缺口）
  - 若今天无课：返回休息/最近训练
- `POST /api/today/generate`（T1 兜底）
  - 根据画像 + 最近训练给一条今日建议
  - 不写入完整计划；可存为 `generated_today`
- `POST /api/today/choice`：记录「按计划/改轻松/休息」+ 手动换鞋；写入 `today_choices`
- `GET /api/today` 的最近训练块允许修正课型，写 `activity_classifications`（source=manual）

### 7.4 后续 T2/T3

- `POST /api/plans/generate/week`：滚动 7 天
- `POST /api/plans/generate/race`：比赛周期
- 共用 `training_plans`/`plan_sessions`；生成计划需用户确认后 `status='active'`。

---

## 8. 视觉解析适配层

### 8.1 接口

```python
class VisionPlanParser(Protocol):
    async def parse(
        self,
        images: list[bytes],
        text: str | None,
        mime: str,
    ) -> dict: ...
```

- 默认实现：OpenAI-compatible `POST {VISION_BASE_URL}/chat/completions`
  - `model=VISION_MODEL`
  - `messages`: system prompt + user content（text + image_url data URLs）
  - `temperature=0`
  - 返回 JSON；失败重试 1 次。
- 环境变量：
  - `VISION_BASE_URL`（例如 `https://api.openai.com/v1` / `https://openrouter.ai/api/v1` / Gemini compatible）
  - `VISION_API_KEY`
  - `VISION_MODEL`
  - `VISION_TIMEOUT_SECONDS=60`
- 不绑定 provider；代码只依赖 OpenAI-compatible 形状。若某 provider 不支持多图，按页拆请求，最后合并。

### 8.2 文件处理

- PDF：
  - `pypdf` 抽文本；文本 ≥ 200 字符 → 走文本解析。
  - 文本不足 → `pypdfium2` 渲染前 5 页为 PNG（150–200 dpi）。
- 图片：直接转 data URL。
- 限制：≤10 MB，≤5 页；超出提示拆分上传。
- 不在日志打印图片内容/base64；不长期保存原文件。

### 8.3 JSON schema

```json
{
  "plan_name": "string|null",
  "start_date": "YYYY-MM-DD|null",
  "race_date": "YYYY-MM-DD|null",
  "weeks": [
    {
      "week_index": 1,
      "focus": "string|null",
      "sessions": [
        {
          "day_of_week": 1,
          "date": "YYYY-MM-DD|null",
          "type": "easy|long|tempo|interval|race|strength|rest|cross",
          "distance_km": 10.0,
          "duration_min": null,
          "target_pace": "5:40-6:00|null",
          "intensity": "easy|moderate|hard|null",
          "notes": "string|null"
        }
      ]
    }
  ]
}
```

- 校验：weeks 1–30；sessions 每週 0–14；日期可空；不要猜不存在的信息。
- 解析后进入确认表格；用户确认前不入库为 active plan。

### 8.4 隐私

- 上传前勾选「计划文件会发送给模型 provider 解析」。
- 解析后丢弃原文件；只保留结构化结果。
- `VISION_API_KEY` 只在服务端；不写日志/不返前端。
- 用户可在「我的」删除计划/上传记录。

---

## 9. 前端结构

- 新页面/视图：
  - `onboarding`：3 步 + 连接手表 + 完成。
  - `today`：今日课 + 检查 + 鞋。
  - `plan`：当前计划、周视图、上传/同步、模式选择。
  - `shoes`：现有矩阵/鞋柜（复用）。
  - `profile`：3 问答案、画像、连接、导出/删除。
- 导航：底部 tab；新用户 onboarding 完成后进入 today。
- 保持 vanilla JS，不引入框架；复用 `matrix.js`/`view.js`/`engine.js`。
- 移动优先；计划确认表格用可横向滚动的周表 + 单课编辑抽屉。
- 空状态：
  - 无计划：上传计划 / 生成今天。
  - 无鞋：矩阵缺口 + 添加鞋。
  - 无数据：显示「数据不足」而不是假结论。

### 9.1 页面草图

**Today**

```
[今天]  12/26 周六
计划：轻松跑 10 km
检查：按计划（本周 +8%）
穿鞋：赤兔 7（备选 强风2PRO）
[按计划] [改轻松跑] [休息]
```

**Plan**

```
当前：南宁马拉松 12 周 · 第 6 周
[本周] [下周] [上传/同步]
一 轻松 8  二 间歇 10x400  三 休
四 轻松 10 五 力量       六 长距离 24
日 休
检查：周量 +18%，长距离 +12%
```

**Upload confirm**

```
第 1 周
一 轻松 8 km 5:45-6:15 [编辑]
二 间歇 10x400 4:00 [编辑]
...
[确认计划] [手动添加]
```

---

## 10. 计划生成（T2/T3，先设计不实现）

### T2 滚动 7 天

- 输入：当前画像、最近 4 周训练、可用天数、目标、当前计划。
- 输出：未来 7 天课表（type/distance/pace），用户确认后 active。
- 规则模板：easy/hard/long/rest 组合；周量相对最近 4 周不超过 +10–15%；至少 1 个 rest/easy。
- 每周重算；保留已完成历史。

### T3 比赛周期

- 输入：比赛日期、距离、目标成绩、当前周量/最长距离、可用天数。
- 输出：8–16 周计划，阶段：base/build/peak/taper；每周 3–6 跑 + 力量/休息。
- 规则：周量渐进、每 3–4 周减量、赛前 2 周 taper；长距离渐进；强度课不超过每周 2 次。
- 用户确认后 active；后续按完成情况微调（T3.1）。
- 不做医疗承诺；极端目标/数据不足时明确提示「目标激进/数据不足」。

---

## 11. 安全、隐私、文案

- 所有检查结论用「建议/参考/负荷变化」；不出现「会受伤/防止受伤/治疗」。
- 画像不足时显示「数据不足」，不编造。
- 计划解析结果必须用户确认；模型不直接生成训练建议。
- 上传文件发送给第三方模型 provider，需用户同意；提供删除。
- Garmin token 加密；Garmin 同步非官方，文案不宣称官方合作。
- 现有导出/删除账号必须覆盖计划、上传记录、画像。

---

## 12. 迁移与部署

- 现有 alpha 用户（包括作者）首次进入 v2 走 onboarding；已有活动/鞋/连接保留。
- 新增表通过 `schema.sql` + `_ensure_columns` 幂等迁移。
- 新增环境变量：`VISION_BASE_URL`、`VISION_API_KEY`、`VISION_MODEL`、`VISION_TIMEOUT_SECONDS`。
- 新增 Python 依赖：`pypdf`、`pypdfium2`、`httpx`（运行时）。
- Hoody 2C/3G 可跑；解析是外部 API 调用，不占本地 GPU。
- T1 部署后，现有首页 `/` 改为 Today；`/shoes` 保留矩阵；旧矩阵 URL 可重定向。
- 计划上传文件不落盘长期保存；临时文件放 `/tmp` 并清理。

---

## 13. T1 验收

- [ ] 3 个 alpha 用户完成 onboarding（≤3 分钟），画像有证据/置信度。
- [ ] 至少 1 个用户从 Garmin 同步到 scheduled workouts；至少 2 个用户上传真实计划图片/PDF。
- [ ] 解析结果可编辑；用户确认后周表正确；解析失败可手动填。
- [ ] 今日页给出检查结论 + 主选/备选鞋 + 理由；无鞋时给缺口。
- [ ] 实际跑步有 long/hard/easy 分类；用户可纠正；unclassified 时回退计划课。
- [ ] 无计划用户能用「生成今天」得到一条建议。
- [ ] 计划检查不出现医疗承诺；数据不足时不编结论。
- [ ] 现有鞋柜/矩阵/里程/导出/删除不回归。

---

## 14. 待实现者决定

- onboarding 文案/选项的最终措辞。
- 计划检查阈值（+15%/+25%、长距离 10–15%、long/hard 初始阈值）需用作者真实数据调。
- 视觉模型 provider 的默认 base_url/model；超时/重试/限流。
- PDF 渲染依赖选择（`pypdfium2`）。
- 无日期计划的周次映射（用户选开始日期/当前周）。
- Garmin 健康指标哪些端点稳定可用；拿不到时的降级。
- 力量/交叉课在周负荷中的权重。
- T1「生成今天」的模板边界。
- 现有 alpha 用户是否强制 onboarding（默认是）。

## 14.5 Builder review 结论（2026-12-26）

| 问题 | 决定 |
|---|---|
| 实际跑步是否分类 | **是**，最小 long/hard/easy + 用户纠正；interval/tempo 只在计划匹配/手动时标记 |
| Garmin 计划类型/缺距离 | 支持 active plan + scheduled workouts；先拉 workout 详情，仍缺则留空并降级 |
| 计划课 ↔ 活动匹配 | 同本地日期 + 跑步 + 距离误差 ≤ max(20%, 2 km)；一天多跑选最近 |
| 重同步/编辑 | Garmin 计划只读快照，upsert；复制为 manual 才可编辑；保留完成链接 |
| 配速校准 | 用 PB/Garmin race prediction；无则默认并标「未校准」 |
| 训练负荷口径 | 优先 Garmin training_load，否则周 km/时长；空值降级 |
| 今日选择/画像修正持久化 | `today_choices` + `profile_json.analysis_overrides`；导出/删除覆盖 |

---

## 15. 决策记录

- 2026-12-26：产品从鞋矩阵优先转为计划优先（A 信息架构）。
- 2026-12-26：T1 先做「已有计划检查 + 今日鞋」，T2/T3 后续。
- 2026-12-26：已有计划优先从 Garmin 同步；无跑步计划则上传整份计划（图片/PDF）。
- 2026-12-26：视觉解析用 OpenAI-compatible 适配层，provider 可切换；用户必须确认解析结果。
- 2026-12-26：计划检查用确定性规则；AI 只解析文档，不做教练对话/医疗判断。
- 2026-12-26：鞋矩阵保留为执行层，不重写引擎。
