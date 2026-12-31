# auto_training · Marathon Coach

马拉松训练的本地应用：能力评估 → 周期化课表 → 逐课选鞋 → 磨损推演 → 诊断。

双击 `index.html` 就能用。没有构建步骤、没有后端、没有网络请求（AI 分析除外）。
数据存在浏览器 localStorage 里，档案页可以导出 JSON 备份。

> 项目代号 `auto_training`，当前只实现马拉松场景。引擎（VDOT 校准、周期化生成、装备匹配）与距离无关，
> 后续扩到半马/10K/越野只需改 `planCfg.raceDistance` 与 `DIST_M`。

**当前主线是 `product/` 下的多用户 Web 产品「盒练 BoxGrid」**（计划优先：onboarding → 今日课 + 选鞋，
FastAPI + SQLite + Docker，邀请制），见 [`product/README.md`](product/README.md)。
本 README 其余部分描述单文件网页版与两端共用引擎。

---

## 它解决什么

跑马拉松的人常年在三个问题上凭感觉：

1. **我现在的目标现实吗** —— 靠 PB 外推，但 PB 可能是一年前的
2. **这周该练什么** —— 靠抄课表，但课表不看你上周的 HRV
3. **今天穿哪双** —— 靠心情，结果 40km 长距离穿着还剩 50km 寿命的鞋

这个应用把这三件事变成可计算的。

---

## 核心机制

### 1. 能力校准：PB 与实测锚点交叉验证

PB 推算用 Daniels 的 VDOT 模型（`vdotFromRace`）。但 PB 会过时。

所以支持填**实测锚点**：一次「4:55/km @ 152bpm 跑完 24km 末段」的记录。引擎会：

- 按 MP 强度（83% VO2max）反算等效 VDOT
- 用心率修正：实测心率低于 LTHR 说明还有余力，VDOT 上调
- 与 PB 推算对比，分歧 > 4% 时**显式警告**，默认采用锚点

两条线的分歧不是噪声。如果全马 PB 停在几个月前、而近期锚点明显更快，那就是「PB 过时、能力已经涨了」的明确信号；反过来则说明锚点那天的状态不可复现。引擎把分歧百分比显式摆出来，默认以锚点为准。

### 2. 配速区间：实测优先于模型

VDOT 是人群平均模型。当个体耐力曲线偏离标准时，它会同时说错两头：

- 按 MP 锚点反算的 VDOT 偏高时，E 配速会被推到心率根本压不住的区间
- 按 PB 反算的 VDOT 偏低时，M 配速会被压到明显低于当前能力

所以 `profile.paceOverrides` 支持逐区间实测覆盖，优先级高于模型推导；但 M 区间还会被目标成绩覆盖。下表是演示种子在叠加目标成绩约束后的实际区间：

| 强度 | 区间 | 来源 |
|---|---|---|
| R | 5:40–6:10 | 实测 |
| E | 5:00–5:25 | 实测 |
| M | 4:57–5:01 | 目标成绩 |
| T | 4:20–4:26 | 实测 |
| I | 3:50–3:56 | 实测 |

区间表上会标出来源。模型只在没有实测值时兜底。

### 3. 目标可行性：两套口径，拒绝取平均

同时算两条线并排展示：

- **历史 PB 外推**（Riegel 1.06 加权）
- **当前实测能力**（VDOT 反推，二分求解）

缺口差 > 3 个百分点时判定 `conflict`，不给「有一定挑战」这种和稀泥结论，而是明确写出：**数据脱节了，先用一次 30km 末段 MP 或 B 级赛事重新定标**。

### 4. 周期化课表

从起点周跑量到峰值，按 base/build/peak/taper 分段生成。硬约束：

- 非减量周环比增幅 ≤ **12%**（周量台阶是业余跑者受伤的第一诱因）
- 峰值 ≤ VDOT 对应的承载上限
- 减量最多占周期 40%，且至少留 2 个训练周
- 长距离 ≤ 周量 45%，且 ≤ 设定的上限（默认全马 32km）
- E 课单次 ≤ 14km（超出说明周量分配有问题，回填长距离）
- MP 剂量全部嵌在长距离或专门 MP 课里

课型轮换由阶段决定：base 期 T + 短 REP，build 期 T/I/MP 轮转，peak 期 MP 剂量最大化，taper 期只留 MP 触点。

### 5. 选鞋：硬约束优先于分数

每个课次都跑一次匹配。流程：

**硬过滤**
- 已退役
- 越野鞋上公路
- 鞋款级 `notFor`（如「柏油路霸 2 不做长距离」）
- 分类禁忌（A 类不做 E/R、C 类不做比赛、D 类不做长距离、E 类不做恢复）
- 剩余寿命 < 本次距离 × 0.8
- 单次上限（容差为上限的 15%、封顶 3km：让 42km 上限的鞋能跑 42.195 的全马，同时不把 6km 薄底鞋放宽进 8km 节奏课）

**打分（100 分）**

引擎有两种打分模式：

- **产品页默认的配速主导模式**（`opts.paceFirst: true`，矩阵与今日配鞋均开启）：

  | 维度 | 权重 | 逻辑 |
  |---|---|---|
  | 配速甜区 | 60 | 课次配速带与鞋甜区的重叠度；不重叠时看可用范围 |
  | 课型适配 | 25 | 缓震/稳定/推进/响应/耐久/轻量 与课型需求向量点积 |
  | 状态评分 | 15 | 用户主观评分 |

  寿命在 96% 用量以下不扣分（不偏好新鞋或旧鞋）；用量 ≥96% 起扣 `20 + (pct-96)×2` 分降级推荐。
- **常规模式**（`opts.paceFirst` 默认 `false`，供计划生成/磨损推演等调用）：

  | 维度 | 权重 | 逻辑 |
  |---|---|---|
  | 配速甜区 | 34 | 课次配速带与鞋甜区的重叠度 |
  | 寿命策略 | 26 | 40–65% 磨损得满分（该消耗）；65–78% 砍半；全新 0.12 |
  | 课型适配 | 25 | 特性向量点积 |
  | 状态评分 | 15 | 用户主观评分 |

**降级惩罚**：A 类跑长距离 −18、含 MP 段长距离 −8（竞速鞋跑门槛 T 不额外扣分）；常规模式下全新鞋（<2%）跑非关键课 −8。矩阵的 `topFor` 个人首选只在配速甜区非零重叠且寿命 <96% 时优先。

输出 A/B/C 三个方案，附理由与被排除原因。

### 6. 磨损推演

按当前课表逐课匹配，累计里程，预测哪双先耗尽、什么时候耗尽。

### 7. 训练门禁

把 Garmin 的 HRV / 训练状态 / 准备度翻译成四档：`go` / `caution` / `downgrade` / `stop`，每档给具体动作（砍几组、降多少心率、还是全停）。

---

## 数据来源

首次打开灌的是种子数据。公开仓库内置的 `assets/seed.js` 是**通用虚构演示种子**（DemoRunner
演示档案 + 13 双虚构里程的演示跑鞋），不含任何真实用户数据，可直接用于试用与测试。

产品版（`product/`）的共享鞋款参数不在 `seed.js`：以
`product/server/boxgrid/data/shoe_catalog/` 的四张 CSV 为唯一维护源，服务启动时校验并导入
SQLite。`seed.js` 只保留本地演示与引擎单测所需的数据。维护方式见 `product/README.md` 的
「鞋款型号库（CSV）」。

想用自己的数据：把个人种子写成本地完整的 UMD 覆盖文件 `assets/seed.local.js`。它被
`.gitignore` 忽略、不会进仓库；网页版会在 `assets/seed.js` 之后自动加载它并覆盖
`window.Seed`，`sh scripts/sync-shared.sh` 生成小程序种子时也优先用它（设
`SEED_PUBLIC_ONLY=1` 可强制走公共种子）。

### 怎么更新

**Garmin MCP 是本地 stdio 服务，浏览器调不到。** 所以同步走手动：

1. 在对话里让 AI 拉 `garmin_gear` / `garmin_training_status` / `garmin_personal_records`
2. 鞋里程：装备库 → 某双鞋 → `+里程`
3. 恢复数据：档案 → 恢复数据 → 改 HRV / 状态 / 准备度
4. PB：档案 → PB 记录 → 新增

---

## AI 分析

两层：

- **本地解读**（默认，永远可用）：把引擎的量化结论翻译成短句，不依赖网络
- **云端大模型**：发布上线后自动启用，走 WorkBuddy 云服务，免密钥

本地 `file://` 打开时云端不可用 —— 云服务要求域名 Origin 匹配。这时点「复制完整 prompt」可以粘贴到任意对话模型里，拿到同等质量的分析。

---

## 文件

```
index.html          网页版入口（双击即用）
assets/
  engine.js         算法引擎（纯函数，Node 可单测）
  seed.js           演示种子数据（UMD，虚构数据；个人种子用本地 seed.local.js 覆盖）
  store.js          状态与持久化（localStorage）
  ai.js             AI 层（云端 + 本地降级）
  ui.js             渲染与交互
  app.css           样式
test/engine.test.js 引擎单测（node test/engine.test.js）
product/            盒练 BoxGrid 多用户 Web 产品（当前主线）
  server/           FastAPI + SQLite 后端与 pytest 测试
  web/              Web 前端与 node --test 测试
mp/                 微信小程序工程
  miniprogram/      小程序源码
  project.config.json
  test/store.test.js 数据层冒烟测试（node mp/test/store.test.js）
docs/
  brand-copy-v1.md  盒练品牌文案包
  个体工商户上架流程.md
scripts/sync-shared.sh  生成小程序侧 engine.js / seed.js（本机有 seed.local.js 时优先用私有种子）
```

算法层与数据在两端共用：`engine.js` 和 `seed.js` 是 UMD，网页用 `<script>` 引入，
小程序用 `require`。`mp/miniprogram/utils/seed.js` 是由脚本生成的**本地产物**（已被
git 忽略、不入库）。改完 `assets/` 下的源文件跑一次 `sh scripts/sync-shared.sh`，
不要直接改 `mp/` 下的副本；设 `SEED_PUBLIC_ONLY=1` 可强制用公共演示种子生成。

---

## 小程序

需要**微信开发者工具 Nightly ≥ 2.02.2608312**（[下载](https://developers.weixin.qq.com/miniprogram/dev/devtools/nightly.html)）。

0. 干净克隆后 `mp/miniprogram/utils/seed.js` 并不存在（本地产物），先在仓库根目录跑
   `sh scripts/sync-shared.sh` 生成；直接跑 `node mp/test/store.test.js` 也会自动用公共种子生成
1. 打开工具 → 导入项目 → 目录选 `mp/`
2. AppID 处填自己的 AppID；没有就点「测试号」，能预览但**不能云开发和发布**
3. 编译即可看到四个 tab：概览 / 课表 / 装备 / 档案

上架流程（主体、类目、备案、隐私）见 [`docs/个体工商户上架流程.md`](docs/个体工商户上架流程.md)。

### 小程序与网页版的差异

| | 网页版 | 小程序 |
|---|---|---|
| 存储 | localStorage | `wx.setStorageSync`（同一份数据结构） |
| AI 分析 | 可选云端 / 本地规则 | 首版只有本地规则（云端需企业主体 + 算法备案） |
| Garmin 数据 | 手动录入 | 同样手动录入（Garmin API 不对个人开放） |
| 训练门禁 | 可直接接 HRV | 需手动填 HRV |

---

## 引擎单测

引擎是纯函数，不碰 DOM，所以能直接跑单测验证数值：

```bash
node test/engine.test.js      # 39 项，覆盖算法（含覆盖机制文件检查）
node mp/test/store.test.js    # 19 项，覆盖小程序数据层（缺生成物时自动用公共种子生成）
```

产品端（盒练 BoxGrid）：

```bash
bash scripts/quality.sh                # 一键质检：后端 lint/类型/覆盖率/依赖审计 + 前端/引擎/小程序测试
```

也可以单独运行：

```bash
(cd product/server && uv run pytest -q)
node --test product/web/test/*.test.js  # Web 前端
```

39 项断言覆盖 VDOT 反算（对 Daniels 表）、配速区间、PB 加权、锚点校准、目标可行性、课表结构硬约束、选鞋排序、磨损推演、门禁、单课评分、公开仓库覆盖机制文件检查。
19 项冒烟覆盖小程序端 derive / 选鞋 / 记录写入 / 导出链路。

---

## 已知限制

1. **VDOT 是人群模型**，对耐力曲线偏离标准的跑者会同时说错 E 和 M 两端。这就是为什么实测覆盖优先。
2. **体重换算**（2.5 s/km/kg）是经验值，只用于判断量级，不是精确模型。
3. **磨损百分比**按「Garmin 累计里程 ÷ 自定义寿命上限」算，不是厂商标准。柏油路霸 2 用实测 300km 作为上限而非标称 800km。
4. **没有自动同步**。Garmin 数据要手动搬。
5. **周评分只在有记录的课才算分**，没记录的课不计入，不会被当成 0 分。所以周评分反映的是「已执行部分的偏差」，不是「完成度」。

---

## 许可证

本项目采用 [GNU Affero General Public License v3.0（AGPL-3.0）](LICENSE)。

仓库内置的种子数据（`assets/seed.js` 等）均为虚构演示数据。请不要在公开 issue / PR 中提交
`garmin_tokens.json`、`.env` 或任何个人健康数据导出；个人数据请走本地被忽略的
`assets/seed.local.js`。安全问题请按 [`SECURITY.md`](SECURITY.md) 私下报告。
