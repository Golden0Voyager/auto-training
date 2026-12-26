# 盒练（BoxGrid）· v1 设计文档

- 日期：2026-12-17
- 状态：待评审
- 产品名：**盒练**（英文：**BoxGrid**）
- 来源项目：`auto_training`（单人本地版已验证引擎）
- 目标形态：多用户 Web UI + 薄原生壳（Capacitor，iOS 先行、Android 跟上）+ 后端同步服务
- 首期数据源：Garmin（佳明）、Apple（苹果健康）、COROS（高驰）
- 关键前提：大多数用户只有手机，接入流程必须全程在手机上完成

---

## 0. 一句话

**盒练**是给严肃跑者的「跑鞋经理」：接入手表训练数据，算出能力、负荷与课型，维护鞋柜和鞋款矩阵，明确回答三个问题——**这次穿哪双、这双还能撑多久、下一双该补什么**。

### 0.1 命名结构

| 层级 | 名称 | 用途 |
|---|---|---|
| 中文品牌 | **盒练** | 主品牌、App 名称、备案 |
| 英文品牌 | **BoxGrid** | 域名、代码命名、海外 |
| 核心功能 | **鞋盒矩阵** | 矩阵屏与功能名 |
| 口号（中） | **穿对鞋，练对课** | 品牌传播 |
| 口号（英） | **Right Shoe. Right Session.** | 品牌传播 |
| 商店名（中） | 盒练 - 跑鞋矩阵与训练决策 | 中国区 App Store |
| 副标题（中） | 穿对鞋，练对课 | 中国区 App Store |
| 商店名（英） | BoxGrid: Running Shoe Matrix | 海外 App Store |
| 副标题（英） | Right Shoe. Right Session. | 海外 App Store |

命名备注：App Store 中国/美国未发现同名 BoxGrid 应用；`boxgrid.com` 已注册，`boxgrid.cn`、`boxgrid.app` 与中文商标仍需正式核查（软件类 9、体育培训 41、SaaS 42）。App Store 中国未发现同名「盒练」应用，但已有「鞋盒收纳轮换记录」类产品，品牌传播时要强调「训练/教练」，避免被当成收纳工具。`AutoTrain` 因 Hugging Face 的 AutoML 产品同名、`BoxTrain` 因 `boxtrain.com` 已被注册，均不采用。

对外文案（App Store / 官网 / 社媒 / 上架检查清单）见 `docs/brand-copy-v1.md`。

---

## 1. 背景与为什么

### 1.1 现在有什么

`auto_training` 已经在一个真实跑者身上跑通：

- VDOT 校准（PB + 实测锚点交叉验证，分歧显式警告）
- 配速区间（实测覆盖优先于模型）
- 周期化课表（周量增幅、峰值、长距离、E 课上限等硬约束）
- 选鞋匹配（硬过滤 + 100 分打分 + A/B/C 方案 + 排除原因）
- 磨损推演与训练门禁
- 34 项引擎单测 + 18 项小程序数据层冒烟

这是一个**个人工具**：数据靠手动录入，Garmin 靠对话里的 MCP 拉取，鞋库只有一个人的鞋。

### 1.2 为什么现在做产品

- 用户明确要「别人也能用上」，先服务严肃跑者，后期引导小白。
- 严肃跑者的共性痛点不是「缺数据」，而是**数据不落到装备决策**：Garmin/Coros 有训练负荷，但没有鞋矩阵；RQ 有跑力，但没有鞋；Sigma 有多品牌导入和 AI 教练，但没有鞋柜/采购。
- 现有引擎已经验证了「选鞋」和「磨损」的算法价值，产品化主要是数据层、鞋款库和体验，不是从零发明算法。

### 1.3 护城河

1. **鞋款数据库**：结构化的鞋款参数、适配课型、寿命估计、价格带。需要持续运营，抄不走。
2. **用户的鞋柜与归属历史**：穿哪双跑了哪次、磨损节奏、主观评分。迁移成本高。
3. **匹配/磨损算法**：现有引擎 + 真实数据反馈迭代。
4. 数据接入不是护城河，是获客功能。三条链路能进来即可，不追求全品牌。

### 1.4 竞品与空白

| 产品 | 有什么 | 缺什么 |
|---|---|---|
| Sigma | 多品牌导入、AI 教练、记录与分享 | 没有鞋柜/鞋矩阵/采购决策 |
| RQ | 跑力、PB、训练状态、强度分布 | 没有装备层，没有鞋归属 |
| Garmin/Coros 自带 | 训练负荷、恢复、赛事预测 | 鞋只有里程，没有角色与采购 |
| Runalyze / Strava | 深度分析、社交 | 没有鞋矩阵，中文体验弱 |
| RunGap / HealthFit | 跨平台同步 | 只做搬运，不做决策 |

空白很清楚：**把「鞋」做成训练决策的一等公民**。

---

## 2. 目标 / 非目标 / 反目标

### 2.1 目标（v1）

- 严肃跑者从注册到看见自己的矩阵，**10 分钟内完成**（不含首次历史同步等待）。
- **全程在手机上完成**：安装 App、登录、授权、加鞋、看矩阵，不需要电脑。
- 支持 Garmin、COROS、Apple 三条数据链路；Garmin/COROS 自动同步，Apple 由原生 HealthKit 读取。
- 每双鞋的里程、剩余寿命、角色、适配课型**可解释**。
- 每次训练给出「穿哪双 + 为什么 + 备选」。
- 矩阵能指出：覆盖、缺口、冗余、下一双该补哪个角色。
- 数据可导出、可删除；第三方凭据加密存储。
- 中文、移动优先、无广告。

### 2.2 非目标（v1 明确不做）

- 不做跑步记录/GPS/社交/路线分享。
- 不做华为、小米、vivo、颂拓、Strava、Health Connect（v2 再评估）。
- 不做完整原生 UI 重写（SwiftUI/Compose）；v1 是 Web UI + 薄原生壳。
- 不做小程序（v2 再评估小白入口）。
- Android 不在首发，iOS 验证后跟上。
- 不做完整周期化课表生成（v1 只做训练分析与下次课建议；课表 v1.1）。
- 不做 AI 对话教练（v1.1 之后）。
- 不做力量训练、穿搭、营养模块。
- 不做支付、电商闭环、联盟链接。
- 不做教练端、团队版、多用户共享鞋柜。

### 2.3 反目标（即使能跑通也算失败）

- 做成「又一个数据看板」：分析很多，但没有落到穿鞋/买鞋/退役。
- 用平均分和稀泥：目标可行性、数据冲突必须显式提示。
- 承诺「全品牌自动同步」但实际只有文件导入。
- 未经授权把用户健康数据用于训练、广告或对外提供。
- 让用户为了用产品先装 Python/配环境，或先开电脑做首次接入。

---

## 3. 用户与核心场景

### 3.1 用户

**Persona A：严肃跑者（首期）**

- 全马 3:00–4:00，或半马 1:30–1:50；每周 4–6 练，50–100 km。
- 有 Garmin/Coros 手表，2–6 双鞋，正在备赛。
- 关心：目标是否现实、这周练得对不对、鞋够不够、下一双买什么。
- 愿意为「少走弯路」付费，但 v1 先免费。

**Persona B：进阶小白（后期）**

- 刚开始跑步或刚完成首个 10K/半马，1–2 双鞋。
- 需要的是「三双鞋就够」的解释、简单计划和避坑，而不是 20 个指标。
- 同一个引擎，简化模式：锁定 3 个角色、隐藏参数、用解释代替术语。

### 3.2 周闭环

1. 新训练自动/半自动进来。
2. 确认鞋归属（Garmin gear 自动；其他按默认 + 一次确认）。
3. 看本周负荷、能力变化、下次课建议。
4. 看矩阵：角色覆盖、磨损、采购时机。
5. 周末复盘：穿鞋分布是否合理，下周怎么穿。

### 3.3 矩阵屏文字草图

```
跑鞋矩阵                              2026-12-17
─────────────────────────────────────────────────
角色      主选                 备选            状态
比赛      飞影 Plaid 2.0       飞影 PB 4.0     ✔ 覆盖
速度      飞影 PB 4.0          强风 3 TR       ✔ 覆盖
长距离    飞影 PB 4.0          —               ⚠ 缺备选
日常      赤兔 7               柏油路霸 2      ✔ 覆盖
恢复      —                    —               ✖ 缺口
─────────────────────────────────────────────────
本周建议：E 10 km 穿赤兔 7（剩余 312 km）
采购提醒：长距离备选建议 4 周内补一双，预算 400–600
```

### 3.4 接入向导文字草图

```
1 登录 → 2 选目标 → 3 连数据 → 4 等同步 → 5 加鞋 → 6 确认归属 → 7 看矩阵
         （可跳过）   （三选一）   （进度）    （搜鞋库）  （只问未归属）
```

---

## 4. v1 功能范围

| 模块 | v1 内容 | 说明 |
|---|---|---|
| App 壳 | Capacitor + Web UI；iOS 首发（TestFlight），Android 跟上 | 原生插件：Garmin 登录 WebView、HealthKit、OAuth 回调 |
| 账号 | 邮箱魔法链接登录 | 不做密码；后期加微信/手机号 |
| 接入 | Garmin 应用内登录、COROS OAuth、Apple HealthKit、FIT/TCX/GPX 上传 | 见第 5 节 |
| 档案 | 身高体重、静息/最大心率、LTHR、步频、是否过度内旋、PB、目标赛事 | 可跳过，缺失时用默认值并提示；步频与内旋是选鞋硬过滤的输入 |
| 分析 | VDOT 校准、配速区间、目标可行性、训练负荷、恢复 | 复用现有引擎；恢复门禁只在数据口径可信时启用 |
| 课型识别 | 从活动自动分 E/M/T/I/R/长距离/比赛 | 规则 + 配速/心率/距离；可手动纠正 |
| 鞋柜 | 从鞋款库添加、自定义鞋、购买日期、初始里程、退役 | 鞋款库见第 7 节 |
| 归属 | Garmin gear 自动；其他按课型默认 + 批量确认 | 支持「这双鞋默认用于 E 课」 |
| 矩阵 | 5 个角色 × 主选/备选/缺口/冗余（越野 v1.1） | 见第 8 节 |
| 选鞋 | 单次课 A/B/C 方案 + 理由 + 排除原因 | 复用 `matchShoes` |
| 磨损 | 按近 4 周实际训练 + 未来 7 天展望推演剩余寿命与耗尽日期 | 复用 `shoeWear`/`projectWear`，不做完整周期化课表 |
| 采购 | 下一双补哪个角色、预算带、建议时间窗 | 规则引擎，v1 不接电商 |
| 数据 | JSON 导出、账号删除、断开数据源 | 合规必需 |
| 通知 | 同步完成、令牌过期、鞋到期提醒（App 推送 + 邮件兜底） | APNs v1.1 可先只做邮件/站内 |

---

## 5. 数据接入

### 5.1 统一数据包（Sync Packet）

所有来源先归一化成同一份结构，引擎和界面只认这一份。核心字段：

```json
{
  "version": 1,
  "source": "garmin | coros | apple | file",
  "user_id": "u_123",
  "synced_at": "2026-12-17T08:00:00Z",
  "profile": {
    "max_hr": 188, "resting_hr": 52, "lthr": 158,
    "weight_kg": 70.0, "vo2max": 48,
    "cadence": 176, "overpronation": false
  },
  "activities": [
    {
      "external_id": "garmin:123456789",
      "started_at": "2026-12-16T06:30:00+08:00",
      "sport": "run",
      "name": "E 10 km",
      "distance_m": 10000,
      "duration_s": 3120,
      "avg_pace_s_per_km": 312,
      "avg_hr": 142,
      "max_hr": 155,
      "elevation_gain_m": 30,
      "calories": 620,
      "training_load": 78,
      "aerobic_te": 3.1,
      "anaerobic_te": 0.0,
      "splits": [{ "index": 1, "distance_m": 1000, "pace_s_per_km": 310, "avg_hr": 140 }],
      "device": "Garmin Forerunner 965",
      "raw_hash": "sha256:..."
    }
  ],
  "gear": [
    {
      "source_gear_id": "garmin:shoe-uuid",
      "name": "飞影 PB 4.0",
      "type": "shoes",
      "distance_km": 120.0,
      "max_distance_km": 643,
      "retired": false,
      "default": false
    }
  ],
  "health_daily": [
    {
      "date": "2026-12-07",
      "hrv_ms": 56,
      "hrv_baseline_low": 50,
      "hrv_baseline_high": 64,
      "resting_hr": 52,
      "sleep_score": 80,
      "readiness_score": 72,
      "training_status": "Productive",
      "acute_load": 460,
      "acwr": 0.95
    }
  ]
}
```

规则：

- 幂等：`(source, external_id)` 唯一，重复同步只更新不新增。
- 去重：同一 `started_at`（±2 分钟）+ 距离（±2%）视为同一活动；优先保留字段更全的来源。
- 原始数据：保存压缩后的原始 JSON/FIT 90 天，便于排查；之后只留归一化数据。
- 缺失字段：允许 `null`，引擎按缺失降级，不猜。

### 5.2 Garmin

**官方路径**：Garmin Health API，需要企业合作与合同，v1 不依赖；可在 v2 为海外用户申请。

**v1 路径：应用内登录（非官方）**

- 复用 `garmin-mcp-lite` 已验证的 `garminconnect` 数据接口与佳明中国支持（`GARMIN_IS_CN=true`）。
- App 内打开一个**独立的登录 WebView**（iOS `WKWebView` / Android `WebView`），加载 `connect.garmin.cn` 或 `connect.garmin.com`。用户在真实浏览器上下文里正常登录，MFA/Cloudflare 都在这里完成。
- 登录成功后，原生层读取该 WebView 的 cookie store（`WKHTTPCookieStore` / `CookieManager`），通过 TLS 一次性上传后端；App 本地不持久化会话。
- 后端用 `garminconnect` 加载会话，定时拉取活动、gear、健康数据；令牌约一年有效；过期时 App 推送 + 邮件提醒重新登录。
- 只读：不写佳明账号，不修改活动，不碰训练日历。
- 兜底：FIT/TCX 文件上传；桌面登录助手保留给开发者和高级用户，不作为主路径。

**风险**：Garmin 可能在 WebView 中拦截或改版，非官方接口也有 ToS 风险。这是 v1 最大的不确定性，必须有 FIT 兜底和官方 API 的后续计划。

### 5.3 COROS

官方提供 **COROS MCP**：

- 端点：`https://mcp.coros.com/mcp`
- OAuth 2.0，无需申请/审核；每个用户授权自己的数据（single-user）。
- 能力：读取训练数据、写入训练计划/课程；**没有 webhook**（只能轮询）、**没有 GPX**、**没有双向活动同步**（双向需 Partner API）。
- Partner API（多用户、webhook、双向同步、GPX）需要申请，官方倾向有用户规模的平台；v1 不用。

**v1 路径**：后端作为 MCP 客户端，用户在网页点「连接 COROS」→ 跳转 COROS 登录授权 → 回调保存 token → 每日轮询同步。这是三条链路里最正规的一条。

**注意**：COROS 不一定提供鞋/装备数据，鞋归属需要用户确认或按课型默认。

### 5.4 Apple

Apple 健康只能由 iOS 原生代码（HealthKit）读取，网页不能直接读。v1 的薄壳直接集成 HealthKit：

- 用户授权读取「体能训练」；按需读取心率、静息心率、HRV、睡眠。
- App 在启动、手动刷新或（可选）后台交付时读取增量样本，归一化后上传后端；不再依赖快捷指令。
- 后台交付（`HKBackgroundDelivery`）v1 可选：先做前台增量 + 手动刷新，避免审核与电量问题；留存证明需要后再开。
- 网页版和 Android 不能读 HealthKit：保留 `export.xml` / Health Auto Export 作为兜底。
- HealthKit 数据不得用于广告；App Store 隐私标签、用途说明、隐私政策必须一致。

v1.1 视需要增加「后台自动同步 + 本地缓存」；如果 App Review 对健康数据说明要求更严，按审核意见收敛权限范围。

### 5.5 三条链路的能力对照

| 能力 | Garmin | COROS | Apple |
|---|---|---|---|
| 活动 | 有 | 有 | 有（HealthKit 训练样本） |
| 分段/心率区间 | 有 | 有 | 部分（取决于写入方） |
| 训练负荷/恢复 | 有（Garmin 口径） | 有（COROS 口径） | 无原生负荷；可用 HR/HRV，但 v1 不判定门禁 |
| 恢复门禁（go/caution/stop） | 有，且经过现有引擎验证 | 展示原生指标，v1 不判定 | 不判定，显示「数据不足」 |
| 鞋/装备 | **有（gear + 活动级 gear）** | 不一定 | 无 |
| 自动同步 | 有（应用内登录） | 有（OAuth + 轮询） | 有（原生 HealthKit，需装 App） |
| 官方支持 | 否（v1） | **是（MCP）** | 是（HealthKit，App 内） |

**恢复门禁的口径**：v1 只对 Garmin 给出 `go/caution/stop`。COROS 的 HRV/训练状态与 Garmin 不同源、不同量纲，先展示原生指标并标注来源；Apple 没有恢复数据，直接显示「数据不足」。跨来源的统一门禁放到 v2，等有足够样本校准后再做，避免给错建议。

### 5.6 首次同步与增量

- 首次回填 12 个月；超过 24 个月按需再拉。
- 增量：Garmin/COROS 每日一次 + 用户手动刷新；Apple 由 App 启动/手动刷新触发（可选后台交付）。
- 限流：每个连接串行同步，失败指数退避；同步状态对用户可见。
- 同步完成后触发一次「未归属活动」提示，而不是每次问。

---

## 6. 领域模型

### 6.1 表

| 表 | 关键字段 | 说明 |
|---|---|---|
| `users` | id, email, created_at, status | 账号 |
| `connections` | id, user_id, provider, encrypted_token, status, last_sync_at, expires_at | 三方连接 |
| `activities` | id, user_id, source, external_id, started_at, sport, distance_m, duration_s, avg_hr, max_hr, training_load, workout_type, raw_hash | 归一化活动 |
| `activity_splits` | activity_id, index, distance_m, pace_s_per_km, avg_hr | 分段 |
| `health_daily` | user_id, date, hrv_ms, resting_hr, sleep_score, readiness_score, acute_load, acwr | 每日健康 |
| `shoe_models` | id, brand, model, version, category, surface, weight_g, drop_mm, stack_f_mm, stack_r_mm, plate, foam, price_cny, life_km, pace_sweet, pace_usable, max_distance_km, min_cadence, traits, not_for, source_urls, confidence | 鞋款库（共享） |
| `user_shoes` | id, user_id, model_id, nickname, purchase_date, initial_km, provider_mileage_km, computed_km, life_km_override, status, rating, notes | 用户鞋柜 |
| `shoe_assignments` | activity_id, user_shoe_id, method, confidence, created_at | 活动→鞋 |
| `recommendations` | id, user_id, kind, payload, created_at | 选鞋/采购建议快照 |
| `audit_log` | user_id, action, target, at, ip | 敏感操作 |

### 6.2 不变量

- 一个活动最多一个有效归属；改归属保留历史。
- `user_shoes` 属于一个用户；`shoe_models` 共享，只有管理员可改。
- 退役鞋不参与推荐，但保留历史与里程。
- 删除账号：30 天内硬删除所有用户数据与令牌；导出功能先行。
- 里程口径：
  - Garmin gear 有真实累计里程时，以 provider 里程为锚；
  - 其他来源按「初始里程 + 已归属活动距离」计算；
  - 两者差异 > 5% 时在鞋详情里显示「provider vs 计算」并让用户选择锚点。
- 活动去重后，同一段跑步不能重复计入磨损。

### 6.3 课型识别

规则优先，可手动纠正：

- 比赛：有赛事标记，或距离 ≥ 半马且配速接近目标。
- 长距离：单次 ≥ 周均长距离阈值（默认 18 km 或周量 30%）。
- T/I/R：按配速区间与分段结构（持续 vs 间歇）。
- E/恢复：其余，按心率与配速落在 E 区间的比例。
- 越野：表面/爬升/名称关键词。
- 识别置信度低时，默认 E 并提示确认。

---

## 7. 鞋款数据库

### 7.1 为什么是重资产

匹配引擎需要的不只是品牌型号，而是：配速甜区、可用区间、单次上限、寿命、六维特性、禁忌。缺一项，推荐就会错。这个库需要持续维护，是产品的长期壁垒。

### 7.2 首期覆盖

- 目标：**60–100 个型号**，覆盖中国马拉松赛道常见品牌与价格带。
- 品牌优先级：Nike、Adidas、ASICS、Hoka、Saucony、Brooks、On、李宁、安踏、特步、乔丹、361°、匹克、必迈、多威。
- 型号选择：每个品牌取「竞速/速度/日常/缓震/稳定/越野」各 1–3 个当前在售款。
- 每个型号字段：品牌、型号、年份/版本、类别、表面、重量、落差、前后掌堆叠、板（无/碳/尼龙/玻璃纤维）、中底材料、官方价、参考寿命 km、配速甜区/可用区、单次上限、最低步频、六维特性、禁忌、来源链接、置信度。
- 图片：v1 用中性占位图或已授权图片，不抓取电商图。

### 7.3 数据来源与治理

- **首期维护人：产品作者本人（领域专家）**。提供 CSV/JSON 模板与导入校验工具；AI 只做字段补全、来源核对和置信度标注，最终由作者拍板。
- 来源：品牌官网规格页、可信测评、现有 `demo-shoe-catalog.md`、用户实测反馈。
- 每条记录保留 `source_urls` 与 `confidence`（high/medium/low）。
- 管理员后台编辑；版本化；用户可「申请添加型号」，进入待审队列。
- 自定义鞋：搜不到型号时，用户填六维特性 + 配速区间 + 单次上限 + 寿命，立即可用；后续可映射到正式型号。

### 7.4 运营节奏

- M1 前由作者交付 60 款；M2 前 100 款。
- 之后每周新增/修订 3–5 个型号；大赛季前补齐新品。
- 用真实用户的「推荐接受率/否决原因」反过来修正参数。

---

## 8. 矩阵与推荐

### 8.1 角色

| 角色 | 对应课型 | 关键约束 |
|---|---|---|
| 比赛 | 全马/半马 | 推进、轻量、寿命策略（不穿全新） |
| 速度 | T/I/R | 响应、推进、抓地 |
| 长距离 | Long | 缓震、稳定、耐久、单次上限 |
| 日常 | E | 缓震、舒适、寿命 |
| 恢复 | Recovery | 缓震、稳定、宽松 |

> 越野 v1.1：现有引擎没有 trail 课型元数据，同步包也只保留 `sport: run`，v1 不把越野作为矩阵角色；有越野需求的用户先走「自定义鞋 + 手动归属」。

### 8.2 矩阵计算

v1 的「未来 7 天展望」不是训练计划：从最近 4 周的课型分布复制一份同构的下一周（保留长距离日、质量课日、休息日），标注「参考」。它只服务于下次课选鞋和短期磨损推演；完整周期化课表放 v1.1。

对每个角色构造一个「代表课次」（配速带、距离、课型需求向量），对用户所有在役鞋跑现有 `matchShoes`：

- 硬过滤：退役、表面不匹配、`notFor`、分类禁忌、剩余寿命不足、单次上限。
- 打分：配速甜区 34、寿命策略 26、课型适配 25、状态评分 15（沿用现有权重）。
- 输出：每个角色主选/备选；覆盖率；缺口；冗余（同一双鞋占太多角色）。
- 解释：每条推荐给 2 条主要原因 + 被排除鞋的原因。

### 8.3 磨损与采购

- 每双鞋：`life_km`（型号默认或用户覆盖）、已用里程、剩余里程、周均消耗、预计耗尽日期。
- 周均消耗用**近 4 周实际里程**，不用计划里程；7 天展望只用于短期提醒。
- 采购建议：当某角色主选剩余寿命 < 8 周消耗，或该角色无备选时触发。
- 建议包含：角色、预算带、时间窗、可替换的现有鞋；v1 不接购买链接。

### 8.4 小白模式（v1.1）

- 只显示比赛/日常/长距离三个角色。
- 隐藏六维参数，用「软/弹/稳/轻」解释。
- 默认推荐「三双鞋」组合；先解释再解锁细节。

---

## 9. 系统架构

### 9.1 形态取舍

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| 纯静态 Web/PWA（无后端） | 最快、隐私好、无服务器 | 无法做 OAuth/令牌托管/多设备同步 | 只适合个人版 |
| 纯 Web + 后端 | 手机浏览器可用、无安装 | Garmin 登录读不到 cookie，HealthKit 读不到 | 保留为桌面端/兜底 |
| 微信小程序 | 国内触达好 | 读不到 HealthKit/华为健康；包体/审核/备案限制 | v2 小白入口 |
| **Web UI + 薄原生壳（Capacitor）** | 手机全程完成；复用现有 UI；HealthKit 与登录 WebView 都可达 | 需签名/审核；iOS/Android 原生插件维护 | **v1 选它，iOS 先行** |
| 完整原生 UI（SwiftUI/Compose） | 体验最好 | 重写成本高、迭代慢 | v1 不做 |

### 9.2 技术栈

- 前端：沿用现有 vanilla JS + CSS，打包进 App；同一份 UI 也由后端托管，作为桌面端/调试入口。
- App 壳：Capacitor（iOS 先行，Android 跟上）+ 自定义原生插件：
  - `GarminLogin`：独立 WebView 登录，读取 cookie store。
  - `HealthKit`：读取训练/心率/HRV/睡眠，增量上传。
  - OAuth 回调（COROS）与通用外链。
- 后端：Python 3.12 + FastAPI；SQLite（WAL）用于内测，公开后迁 Postgres；APScheduler/cron 做同步任务。
- 三方客户端：`garminconnect`（Garmin）、MCP Python SDK（COROS）、`fitdecode`（FIT）、标准 XML 解析（TCX/GPX）。
- 认证：邮箱魔法链接；每用户 Apple webhook token（兜底通道）。
- 部署：国内云（阿里云/腾讯云）Docker + HTTPS + 每日备份；域名 ICP 备案。
- 分发：iOS TestFlight 内测 → App Store；Android APK → 应用商店。中国区上架需要 App 备案/软著等材料，提前准备。
- 计算位置：`engine.js` 是唯一权威算法实现。v1 由 **Node 计算侧车**（约 100 行 HTTP 包装）在服务端运行，供矩阵、推荐、磨损、通知使用；App/浏览器加载同一份 `engine.js` 做即时预览，服务端结果为权威。Python 后端负责认证、同步、存储与任务调度。

### 9.3 备选方案与否决理由

- **纯 Web 作为主路径**：手机浏览器可直接用，但 Garmin 登录拿不到 HttpOnly cookie，HealthKit 也读不到；否决为主路径，保留为桌面端/兜底。
- **完整原生 UI（SwiftUI/Compose）**：体验最好，但等于重写 UI 和引擎绑定；v1 不做。
- **Node 作为主后端**：能直接复用 `engine.js`，但 Garmin 登录/客户端在 Python；主后端仍选 Python，计算用 Node 侧车。
- **Python 重写引擎**：单运行时，但两份算法会漂移，单测要维护两套；否决。
- **本地桥（MCP host + localhost）**：适合个人版，不适合多用户产品；否决为 v1 主路径，保留为开发者工具。
- **服务端 Playwright 代理登录 Garmin**：体验最好但脆弱、昂贵、安全责任大；否决。
- **只做文件导入**：最稳但违背「自动同步」的产品承诺；仅作兜底。

### 9.4 关键接口

```
POST /auth/magic-link
GET  /auth/callback
GET  /connections
POST /connections/garmin/session     # App 内登录后上传会话（兜底：/token）
POST /connections/garmin/token       # 桌面助手/高级用户
GET  /connections/coros/start       # OAuth 跳转
GET  /connections/coros/callback
POST /ingest/apple                  # HealthKit 增量 / 兜底导出
POST /ingest/file                   # FIT/TCX/GPX
POST /sync/:connection_id
GET  /activities?from=&to=
POST /activities/:id/assign
GET  /shoes
POST /shoes
GET  /matrix
POST /recommend/session
GET  /export
DELETE /account
```

---

## 10. 账号、隐私与安全

- 邮箱魔法链接，不做密码；后续可加微信/手机号。
- 三方令牌加密存储（Fernet/AES-GCM，主密钥走环境变量/KMS），日志与错误上报不出现令牌。
- Garmin 登录 WebView 与主 App 隔离；cookie 只通过 TLS 上传一次，App 本地不持久化；上传后立即清空 WebView 会话。
- HealthKit 只申请必要权限；数据不用于广告；App Store 隐私标签与隐私政策一致。
- 每个连接显示：状态、最后同步时间、过期时间、断开按钮。
- 数据最小化：只存训练、健康、鞋柜所需字段；原始包 90 天后删除。
- 用户权利：导出 JSON、删除账号（30 天内硬删）、断开数据源。
- 合规：ICP 备案、App 备案、隐私政策、用户协议、PIPL 告知同意；数据存境内；不做医疗诊断声明。
- 安全：CSRF、限流、webhook token 轮换、审计日志、依赖漏洞扫描。
- Garmin 令牌属于高敏感凭据：只读使用，不共享，不写回账号；用户可随时在佳明侧注销会话。

---

## 11. 关键流程

### 11.1 首次接入（目标 10 分钟，全程手机）

1. 安装 App（TestFlight/商店）→ 邮箱登录。
2. 选目标：赛事日期/距离/目标成绩，或「先随便看看」。
3. 连接数据源：
   - Garmin：App 内打开登录 WebView，登录后自动上传会话。
   - COROS：App 内 OAuth 授权。
   - Apple：HealthKit 权限弹窗，允许读取训练与心率。
   - 文件上传：FIT/TCX/GPX。
   - 全部可跳过。
4. 首次同步：12 个月，显示进度与失败重试。
5. 加鞋：优先从 Garmin gear 导入；其余搜鞋库或自定义。
6. 确认归属：只列最近 10 次未归属活动，支持批量「这双默认用于 E 课」。
7. 生成矩阵 + 第一条建议。

### 11.2 每周闭环

- 同步完成 → 未归属提醒 → 矩阵更新 → 下次课选鞋 → 周末复盘。
- 令牌过期/同步失败：App 推送 + 邮件提醒，给出一步修复。

### 11.3 归属体验

- Garmin：活动级 gear 自动归属；无 gear 的活动进入待确认。
- COROS/Apple：按课型默认（用户可为每个课型设默认鞋），首次批量确认。
- 学习：用户连续 3 次把某双鞋用于某课型，自动设为该课型默认。
- 纠错：一键改归属，里程实时重算。

---

## 12. 里程碑

| 阶段 | 时间（单人，粗估） | 交付 |
|---|---|---|
| M0 自用验证 | 2 周 | 数据模型 + Garmin 自己的账号同步 + 矩阵屏；无账号系统；用真实数据跑通 |
| M1 内测 | 6–8 周 | Capacitor iOS 壳、Garmin 登录 WebView、HealthKit、COROS OAuth、FIT 导入、鞋库 60 款、接入向导、TestFlight 20–50 名内测用户 |
| M2 公开测试 | 4–6 周 | App Store 上架、鞋库 100 款、采购建议、导出/删除、ICP/App 备案、监控与告警、Android APK 内测 |
| M3 扩展 | 后续 | Android 商店、原生体验增强、华为/小米、课表生成、小白模式、AI 教练 |

M1 的第一个技术门槛不是页面，而是：**Garmin 登录 WebView 在真机上能完成登录并拿到可用会话**。这一步不成立，整个 Garmin 链路要退回 FIT 导入或重新评估官方 API；所以 M1 第一周就先做这个验证，不先做 UI。

M0 的关键不是功能，而是验证：**矩阵推荐是否真的比用户自己选更准**。用用户的实际选择做对照。

---

## 13. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| Garmin 非官方接口变更/封禁 | 同步中断 | 只读、用户主动连接、限速；保留 FIT 导入；申请官方 API |
| Garmin 在 WebView 中拦截登录或改版 | 链路不可用 | M1 第一周真机验证；FIT 兜底；桌面助手仅备用 |
| Garmin 令牌过期/MFA | 用户流失 | 提前提醒；一键重连；令牌约一年 |
| COROS MCP 无 webhook、无双向同步 | 数据延迟 | 每日轮询 + 手动刷新；不承诺实时 |
| HealthKit 审核与权限说明 | 上架被拒/延迟 | 最小权限、用途文案一致、隐私标签；按审核意见收敛 |
| App Review 最低功能要求（4.2） | 上架被拒 | UI 本地打包、原生能力（HealthKit/登录/离线/推送）、不是纯网页壳 |
| 中国区 App 备案/软著 | 无法上架 | 提前办理；TestFlight 内测先行；主体问题见第 14 节 |
| Capacitor 插件维护/iOS 升级 | 构建或功能中断 | 固定版本、自研插件保持最小、CI 真机冒烟 |
| Android 碎片化 | 后续延期 | iOS 验证后再投入；APK 内测 |
| 鞋款库不准/不全 | 推荐错误 | 置信度标注、自定义鞋、用户反馈闭环、持续修订 |
| 里程归属错误 | 磨损/采购错误 | provider vs 计算对账；批量确认；一键纠错 |
| 凭据泄露 | 严重信任危机 | 加密、最小权限、审计、只读、可断开 |
| 合规（ICP/PIPL） | 无法上线 | 提前备案、隐私政策、境内存储、删除权 |
| 范围蔓延 | 延期 | 非目标清单；v1 只做鞋矩阵闭环 |

---

## 14. 待拍板（需要你回答）

1. **主体与上线范围**：是否已有公司/个体户与 ICP？决定公开测试能否在境内合法上线，以及 App 备案/上架的时间。

已定：
- 产品名：盒练（英文 BoxGrid），核心功能名「鞋盒矩阵」，口号「穿对鞋，练对课」。
- Garmin 登录方式：App 内 WebView，桌面助手只作备用。
- 鞋款库首期由产品作者维护，M1 前 60 款，M2 前 100 款。

---

## 15. 已做出的技术决定（我的判断，可推翻）

- v1 形态：Web UI + Capacitor 薄原生壳（iOS 先行、Android 跟上）+ Python FastAPI 后端 + Node 计算侧车；不做完整原生 UI、不做小程序。
- 前端复用 vanilla JS 与 `engine.js`；不引入 React/Vue。
- Garmin 在 App 内用独立 WebView 登录并捕获会话；桌面助手仅备用；FIT 兜底。
- Apple 用原生 HealthKit 读取；快捷指令/Health Auto Export 仅作网页端兜底。
- COROS 走官方 MCP OAuth。
- 计算：`engine.js` 是唯一算法实现；Node 侧车负责服务端权威计算，App/浏览器同源预览。
- 首次回填 12 个月；每日增量；轮询而非 webhook。
- 邮箱登录；SQLite 内测、Postgres 公开。
- v1 不做完整周期化课表；用近 4 周同构的 7 天展望驱动选鞋/磨损。
- 恢复门禁只对 Garmin 启用；COROS/Apple 展示原生指标但不判定。
- 矩阵角色 5 个（比赛/速度/长距离/日常/恢复）；越野 v1.1。
- 档案包含步频与过度内旋，用于选鞋硬过滤。
- v1 不做支付、联盟链接、AI 对话、完整课表。
- 鞋款库首期由产品作者维护：M1 前 60 款、M2 前 100 款；自定义鞋兜底。

---

## 16. 留给实现者的空间

- Garmin 登录 WebView 的 cookie 捕获、成功判定、异常页（MFA/验证码/改版）处理。
- HealthKit 字段映射、增量游标与去重；后台交付是否开启。
- 课型识别的规则阈值与置信度展示。
- 矩阵屏的交互细节（主备切换、缺口点击后的推荐）。
- 同步任务的队列/重试实现。
- 令牌加密的具体方案与密钥轮换。
- 鞋款库后台的编辑与审核流程。
- Capacitor 插件结构、iOS/Android 差异、CI 真机构建与签名。
- App Review 材料、隐私标签、App 备案/软著流程。
- Node 计算侧车的接口契约、超时与降级（侧车挂掉时 App 如何提示）。
- 7 天展望的同构算法与「参考，不是计划」的文案。
- 故障与同步状态的文案。

---

## 17. M0 验收结果（2026-12-22）

M0 自用验证已完成，真实 Garmin 账号同步：

- 152 次跑步、23 件装备、19 双鞋（14 在役 / 5 双非跑鞋自动退役）、60 条活动自动归属。
- 矩阵 5 个角色均有主选/备选；按跑者实际用鞋调整后 5/5 落在其集合内：
  - 比赛：飞影 PB 4.0 / 飞影 Plaid 2.0
  - 速度：跑吧 3.0 / 强风 2 PRO
  - 长距离：C202 6 代 / 飞影 PB 4.0
  - 日常：赤兔 7 / 强风 2 PRO
  - 恢复：赤兔 7 / 强风 3 TR
- 发现的真实问题：Garmin 活动 gear UUID 带连字符、gear 库不带；Garmin `Shoes` 包含非跑鞋；鞋名与目录名存在品牌前缀/版本差异。
- M0 结论：鞋盒矩阵的方向成立；M1 必须把 `product/web/shoe-adapter.js` 里的个人 `PREFERENCES` 迁到用户设置，并增加冗余/采购缺口提示。
- M1 外部前置：Apple Developer 账号（TestFlight）、可访问域名/服务器（OAuth 回调、邮件登录）、鞋款库 60 款。
