# 盒练 BoxGrid

> T1（当前版本）是计划优先：完成 onboarding 后，每天看「今天练什么、穿哪双」。
> M0 的鞋盒矩阵验证与 M1a 的多用户内测记录保留在下方。

## T1：计划优先（当前版本）

页面与路由：

- `/` → 跳转 `/today`
- `/onboarding`：3 个问题 + 可选手表连接
- `/today`：今日课、计划检查、主选/备选鞋与理由
- `/plan`：Garmin 计划同步、生成 7 天／比赛周期、上传/手动录入、计划检查
- `/shoes`：鞋盒矩阵（含轮换提示：同一双鞋兼任多个角色首选时提示分担）、鞋柜、待归属活动
- `/profile`：训练目标、画像分析、Garmin 连接、导出/删除
- `/login`：邮箱魔法链接登录（邀请制）

### Onboarding（3 个问题 + 可选手表）

1. 你想练什么：比赛 / 规律训练 / 减量恢复；比赛可补距离、日期、目标成绩。
2. 你想提高什么：可多选（耐力、速度、比赛成绩、稳定性、跑姿等）。
3. 你现在的水平：平均周跑量、最长距离、每周可训练天数；可选填最近比赛/PB 与力量习惯。

第 4 屏可选粘贴 `garmin_tokens.json` 连接 Garmin，也可跳过，之后在「我的」里连接。粘贴时需选择账号区域：中国大陆（`garmin.cn`）或国际区（`garmin.com`），区服按用户保存并用于后续同步/token 刷新。完成后进入 `/today`；未完成 onboarding 会被引导回 `/onboarding`。

### 训练方法

- Onboarding 第 3 步和「我的」页可选择生成计划使用的训练方法：**通用均衡**（默认）或 **汉森训练法**。
- 汉森训练法要求每周至少 5 天训练、当前周跑量至少 30 km；不满足时页面/接口会提示，需调整档案或改回通用均衡。
- 汉森训练法适配版使用 5–6 天训练结构、每周包含速度/节奏/长距离质量课，tempo 使用马拉松配速区间，长距离封顶为全马 26 km、半马 16 km、其他 14 km，比赛周赛前降为轻松/休息。
- 两种方法生成后都会先进入确认表，核对并保存后才生效。

### 计划：Garmin 同步或上传

- 在 `/plan` 点「同步 Garmin 计划」：读取进行中的训练计划或未来课表，写入账号。Garmin 来源计划只读；要改内容先点「复制为可编辑计划」。副本不携带原计划的已完成活动关联，也不重新匹配历史活动；活跃计划的课次仍会按日期与距离自动匹配跑步活动。
- 也可以随时上传整份计划（无论是否已有 Garmin 计划）：PNG / JPEG / WebP / PDF，单文件 ≤ 10 MB，PDF ≤ 5 页。
- 上传前需勾选隐私确认；解析结果进入确认表，可增删行、改课型/距离/配速，**确认后才会保存并生效**。
- 解析失败、超时或未配置视觉 provider 时，页面提供「手动填表」入口，不阻塞使用。
- 滚动 7 天生成（T2）：`POST /api/plans/generate/week` 按画像与最近 28 天跑量返回草稿。实测基线 +10%，无实测时用自报周量且不加量，都无数据返回 422；≤6 跑日、至少 1 天休息、强度课 ≤2 且不相邻；周量 <20km 或恢复目标全部轻松跑；配速取画像 E/T/I 区间。确认走 `POST /api/plans`（`source=generated_week`）后才生效。
- 比赛周期生成（T3）：`POST /api/plans/generate/race` 按 `goal.race_date` 输出 4–16 周草稿（不足 4 周或日期已过返回 422）。base/build/peak/taper 分段，周量 +8% 渐进、每 4 周减量 20%、峰值封顶基线 1.5 倍、赛前 2 周 taper；长距离每周 +1km，全马封顶 32km、半马 18km；peak/taper 的 tempo 用 M 配速带；有力量习惯时每周 1 次力量课；比赛日自动排 race 课。超过 16 周只生成前 16 周训练周（不带 taper/比赛周）并提示；目标激进、无实测均有 warnings。确认走 `POST /api/plans`（`source=generated_race`）后才生效。
- 计划检查按周给出结论、理由和依据；数据不足时明确说明，不编造结论。

### 今日页

- 有生效计划：按当天课程给出课型、装备角色、计划检查，以及主选/备选鞋和理由；可记录「按计划 / 改轻松 / 休息」，默认带出主选鞋，也可用「手动换鞋」改选其他在役鞋，随记录一并保存。
- 没有计划也能点「生成今天」：根据最近 7 天是否跑步、28 天训练负荷给出 easy/rest 建议，不依赖计划。
- 最近跑步可补课型分类；鞋盒矩阵和待归属活动仍可在 `/shoes` 维护。

### 视觉 provider 配置

计划图片/PDF 解析走 OpenAI 兼容接口，可切换任意兼容 provider：

```bash
# product/.env（不要提交真实 key）
VISION_BASE_URL=https://api.example.com/v1   # 请求 {BASE_URL}/chat/completions
VISION_API_KEY=replace-with-provider-key     # 只在服务器/部署平台配置
VISION_MODEL=replace-with-vision-model       # 需支持图片输入
VISION_TIMEOUT_SECONDS=60                    # 单次请求超时，默认 60
```

`VISION_BASE_URL`、`VISION_API_KEY`、`VISION_MODEL` 三项都配置才会启用解析；缺省时 `/api/plans/upload` 返回 503，前端提示改用手动录入，其余功能不受影响。

### 计划上传隐私

- 上传文件只用于当次解析：页面图片或 PDF 文本会发送给配置的模型 provider；原始文件不长期持久化保存，解析后不保留。
- 服务端只保存结构化计划、解析结果和上传元数据（文件名、类型、状态、错误），不持久化保存原图/原文件。
- 用户需先勾选确认才会发送；结构化计划保存在本人账号下，可在 `/profile` 导出或删除账号数据。
- 不做医疗承诺；训练建议基于已有数据，数据不足时明确提示。

### 本地运行

```bash
cd product/server
uv sync
cp -n ../.env.example ../.env
# 存放真实 Garmin token 前，先把 ../.env 中的 BOXGRID_SECRET_KEY 改成 openssl rand -base64 32 的随机输出
BOXGRID_EMAIL_BACKEND=log uv run --env-file ../.env uvicorn boxgrid.main:app --port 8787
```

首次登录需要邀请码；`log` 邮件后端会把魔法链接写到 `product/var/outbox.log`：

```bash
cd product/server
uv run --env-file ../.env boxgrid invite create --email you@example.com
```

打开 `http://127.0.0.1:8787/`，会跳转到 `/today`。

### Docker 运行（本地/自有服务器）

```bash
# 仓库根目录构建；Dockerfile 不用改，视觉解析依赖已由 pyproject 带入
docker build -f product/Dockerfile -t boxgrid-t1 .

docker run -d --name boxgrid-t1 -p 8787:8787 \
  -v "$PWD/product/var:/data" \
  -e BOXGRID_EMAIL_BACKEND=log \
  -e BOXGRID_SECRET_KEY="$(openssl rand -base64 32)" \
  boxgrid-t1

curl http://127.0.0.1:8787/api/health
docker exec boxgrid-t1 uv run --no-dev boxgrid invite create --email you@example.com
```

`log` 邮件后端会把魔法链接写到 `product/var/outbox.log`（容器内 `/data/outbox.log`）；用完后 `docker rm -f boxgrid-t1` 清理。

带域名与 Caddy 的正式部署见下方 M1a 部署说明；把 `VISION_*` 加进服务器 `product/.env` 后重建即可启用上传解析。

### T1 验收清单

代码侧（本次在 worktree 内验证）：

- [x] 后端 `uv run pytest -q`、Web `node --test product/web/test/*.test.js`、engine `node test/engine.test.js` 全绿。
- [x] 本地 Docker 镜像构建成功；容器内 `/api/health`、`/today`、`/plan`、`/shoes`、`/profile` 冒烟通过。
- [ ] 真实用户验收（部署后执行，3 名 alpha 用户）：
  - [ ] 3 个 alpha 用户 onboarding ≤ 3 分钟。
  - [ ] Garmin 同步/上传计划至少各 1 例。
  - [ ] 解析表格可编辑/确认；失败可手动。
  - [ ] 今日页检查 + 主选/备选鞋 + 理由。
  - [ ] 无计划用户能生成今天。
  - [ ] 无医疗承诺；数据不足不编结论。
  - [ ] 旧矩阵/鞋柜/导出/删除不回归。

## M0（历史）

> M0 是自用验证：用自己的 Garmin 账号同步真实训练数据，建立鞋柜，跑出「鞋盒矩阵」，验证推荐是否比手选更准。

### 准备

1. Garmin 登录一次（复用现有的 `garmin-mcp-lite`）：

```bash
GARMIN_EMAIL=you@example.com GARMIN_PASSWORD=*** garmin-mcp-lite-login
# 佳明中国账号：
GARMIN_IS_CN=true GARMIN_EMAIL=you@example.com GARMIN_PASSWORD=*** garmin-mcp-lite-login
```

token 默认在 `~/.garmin-mcp-lite/garmin_tokens.json`；可用 `GARMIN_TOKEN_DIR` 指向别处。

2. 安装依赖：

```bash
cd product/server
uv sync
cp -n ../.env.example ../.env
```

### 同步 + 打开页面

```bash
cd product/server
uv run --env-file ../.env boxgrid sync --since 2026-09-01
uv run --env-file ../.env boxgrid report --out ../var/m0-report.json
BOXGRID_EMAIL_BACKEND=log uv run --env-file ../.env uvicorn boxgrid.main:app --port 8787
```

打开 `http://127.0.0.1:8787/`。

页面会显示：

- 5 个角色（比赛/速度/长距离/日常/恢复）的鞋盒矩阵：主选、备选、缺口。
- 每个角色的 A/B/C 选鞋方案与理由。
- 鞋柜与 provider/计算里程对账。
- 最近未归属的跑步，可手动归属。

### M0 验收记录

真实同步（2026-12-22，`--since 2026-09-01`）：

- [x] 活动数：152；装备 23 件；鞋 19 双（14 双在役，5 双非跑鞋自动退役）；重复 sync 后活动数不变。
- [x] 自动归属：60 条活动从 Garmin gear 自动归属；最近 50 条里仍有 20 条未归属（历史活动未绑鞋）。
- [x] 矩阵缺口：无。14 双在役鞋覆盖全部 5 个角色。
- [x] 冗余：赤兔 7 同时占据日常/恢复两个角色；M1 应增加「同一双鞋占太多角色」的冗余提示。
- [x] 推荐 vs 实际选择（按你给出的实际用鞋调完角色与偏好后，5/5 落在你的集合里）：
  - 比赛：飞影 PB 4.0（86 分，37%，剩 406 km）/ 飞影 Plaid 2.0（76 分，10%，剩 583 km）
  - 速度：跑吧 3.0（80 分，28%，剩 460 km）/ 强风 2 PRO（71 分，44%，剩 358 km）
  - 长距离：C202 6 代（98 分，4%，剩 626 km）/ 飞影 PB 4.0（85 分，37%，剩 406 km）
  - 日常：赤兔 7（89 分，48%，剩 336 km）/ 强风 2 PRO（87 分，44%，剩 358 km）
  - 恢复：赤兔 7（89 分，48%，剩 336 km）/ 强风 3 TR（51 分，82%，剩 115 km）
- [x] 至少 3 条推荐一致或理由可接受：5/5 一致。
- [ ] 进入 M1 前必须修的问题：把 adapter 里的 `PREFERENCES` 用户偏好迁到用户设置；长距离/恢复的备选寿命偏短需要显式提示。

#### 真实同步发现

- Garmin 活动 gear 的 UUID 带连字符，gear 库的 UUID 不带；已在 `normalize_gear_id` 统一，自动归属从 0 条恢复到 60 条。
- Garmin `gearType=Shoes` 包含羽毛球鞋、登山靴、综合训练鞋；导入时按名称关键词跳过，并把已存在的非跑鞋标记为退役。
- 矩阵已使用真实 provider 里程和寿命：比赛鞋不再被恢复课推荐，退鞋不参与推荐。



#### Hoody 免费机 alpha（临时）

不用 Caddy，只跑 app，把 8787 绑到 0.0.0.0，再用 Hoody 的 `http-8787` 默认 URL 暴露（不是 `https-8787`）：

```bash
cd product
cp .env.example .env
# BOXGRID_EMAIL_BACKEND=log
# BOXGRID_SECRET_KEY=$(openssl rand -base64 32)
# BOXGRID_BASE_URL 先填 http://127.0.0.1:8787，拿到 Hoody URL 后改成 https://...
docker compose -f docker-compose.yml -f docker-compose.hoody.yml up -d app
curl http://127.0.0.1:8787/api/health
hoody open http 8787 --url   # 得到 ...-http-8787... 的 HTTPS URL
```

Hoody 免费机无 SLA、SMTP 默认封；只用于 3–5 人 alpha。拿到默认 URL 后：

```bash
docker compose -f docker-compose.yml -f docker-compose.hoody.yml exec app uv run boxgrid invite create --email you@example.com
```

## M1a（历史）

### 验收记录（代码侧）

- [x] 邀请码 → 魔法链接 → session → bootstrap → logout 全链路测试通过。
- [x] 双用户隔离：A 同步后的鞋/活动不出现在 B 的 bootstrap。
- [x] Garmin token 加密存储；API 不回显 token；无连接同步返回 400。
- [x] 导出 JSON 不含 token；删除账号后 session 失效、数据清除。
- [x] `docker compose config`、镜像构建、容器 `/api/health` 与 `/login` 冒烟通过。
- [ ] 3–5 名真实用户邀请与体验记录（待部署到你的域名后执行；这是 M1a 唯一未完成的外部验收）。

真实内测步骤：部署后 `docker compose exec app uv run boxgrid invite create --email friend@example.com`，把邀请码和 `/login` 地址发给对方；每人至少完成一次 Garmin token 连接/同步，并确认 A/B 看不到彼此数据。

### 多用户 Web 部署（Docker + Caddy）

M1a 是邀请制多用户 Web 内测：邮箱魔法链接登录、每用户独立数据/档案/Garmin 连接、导出/删除。App 壳、COROS、HealthKit、鞋款库在 M1b/M1c。

#### 服务器准备

1. 域名 A/AAAA 记录指向服务器；安全组放行 80/443。
2. 安装 Docker + Compose。
3. 在服务器上拉代码，进入 `product/`：

```bash
cd product
cp .env.example .env
# 编辑 .env：BOXGRID_DOMAIN、BOXGRID_SECRET_KEY、SMTP_*
openssl rand -base64 32   # 填入 BOXGRID_SECRET_KEY
docker compose up -d --build
```

4. 打开 `https://你的域名/`；首次启动 Caddy 自动申请证书。
5. 创建邀请码：

```bash
docker compose exec app uv run boxgrid invite create --email friend@example.com
```

把邀请码和登录地址发给对方；对方在 `/login` 输入邮箱 + 邀请码，收邮件登录。

#### 运维

- 日志：`docker compose logs -f app`；Caddy：`docker compose logs -f caddy`。
- 备份：`product/var/boxgrid.db` 为 WAL 模式，直接复制运行中的文件可能不含已提交事务；用 SQLite 在线备份 API `sqlite3 product/var/boxgrid.db ".backup 'product/var/boxgrid.db.bak-$(date +%Y%m%d)'"`，或先 `docker compose down` 停服再复制；同时备份 `product/.env`；`product/var/` 已 gitignore。
- 升级：`git pull && docker compose up -d --build`；数据库是追加式迁移，启动时自动补列/建表。
- 停止：`docker compose down`；数据卷 `caddy_data/caddy_config` 保留证书。
- 换 `BOXGRID_SECRET_KEY` 会让已保存的 Garmin token 和 session 失效，非必要不要换。
- SMTP 当前用 587 STARTTLS；465 直连未实现。
- 只有 Caddy 暴露 80/443；app 只在 Compose 内网。M1a 还没做登录限流，邀请制内测够用，公开注册前必须补。

## 鞋款型号库（CSV）

产品版共享鞋款参数以 `product/server/boxgrid/data/shoe_catalog/` 下四张 UTF-8 CSV 为唯一人工维护源；服务启动时校验后幂等导入 SQLite，运行查询只读数据库。

| 文件 | 职责 |
|---|---|
| `shoe_models.csv` | 型号主档：品牌、系列、代际、版本、参数、六维、配速、寿命、场景 |
| `shoe_aliases.csv` | 型号别名：Garmin 装备名、简称、官方名 |
| `shoe_measurements.csv` | 按尺码记录的重量与厚度测量 |
| `shoe_sources.csv` | 字段级来源：来源类型、引用、URL、访问日期、置信度 |

规则：

- `model_id` 是稳定 slug（如 `qiaodan.pb4`），不随配色、价格、个人尺码或里程变化；品牌/系列/代际只能从字段读取，不要解析 ID。半代 `model_id` 用下划线分隔数字（`qiaodan.plaid1_5` = 1.5），整数代保留纯数字（未来 Plaid 15 用 `qiaodan.plaid15`）。
- `generation` 只放代际（`4`、`6`，半代 `1.5`、`3.5`、`6.5`）。作为型号名一部分的 `PB`（如飞影 PB）、`Plaid`（飞影 Plaid / 雷雳 Plaid）、`TEAM`、`领航600` 属于 `series`；只有作为版本后缀的 `PRO / TR / SE / GT / LITE / MAX / PLUS` 才放 `variant`。同名同代不同版本必须各自建行，匹配会返回 `ambiguous`，不会静默取第一条。
- 数值字段只写数字，单位写在字段名里（`weight_g`、`stack_heel_mm`、`pace_sweet_fast_s` 为秒/公里）；未知值留空，不要用 `0` 代替。
- 多值字段用 `|` 分隔；单元格内不许换行；文件保持 UTF-8 + LF。
- 六维评分是编辑判断，不是官方实验数据；`confidence` 与 `shoe_sources.csv` 必须如实标注。
- 型号参考寿命（`life_km_min/max`、`effective_life_km`）属于共享档案；`gear_items.max_distance_km` 是 Garmin 原始个人提醒阈值。
- `shoe_models.spec_json.maxDistanceKm` 是共享鞋款级建议单次上限（单次训练/比赛适合跑多远），不是寿命；`user_shoes.life_km` 是应用内个人寿命，`life_km_manual` 表示个人覆盖。`initial_km` / `provider_km` / `computed_km` 是个人里程，均不得回写共享 CSV。
- `surface=trail` 的越野型号统一 `category=T`，单独列清单（不混入路跑推荐矩阵），如中乔山神系列。`trail` 型号同样遵守字段留空与字段级来源规则。

### 添加或修订型号

1. 在 `shoe_models.csv` 增加/修改一行，补 `shoe_aliases.csv` 与 `shoe_measurements.csv`，并在 `shoe_sources.csv` 为关键字段写来源。
2. 校验 CSV：

```bash
cd product/server
uv run boxgrid catalog validate --data boxgrid/data/shoe_catalog
```

3. 用临时库验证导入，不要直接指向真实数据库：

```bash
BOXGRID_DB=/tmp/boxgrid-catalog-test.db uv run boxgrid catalog import --data boxgrid/data/shoe_catalog
```

4. 修改真实数据库前先用 SQLite 在线备份（服务运行中也可安全执行）`sqlite3 ../../product/var/boxgrid.db ".backup '../../product/var/boxgrid.db.bak-$(date +%Y%m%d)'"`，或停服后复制 `product/var/boxgrid.db`；确认后再执行不带 `BOXGRID_DB` 的 `catalog import`。

匹配是确定性的：先按「品牌 + 系列 + 代际 + 版本」，再按唯一别名；模糊相似度只生成候选，永远不会自动绑定。未知型号返回 `not_found`，不会伪造正式参数；可由维护者补录后再匹配。

从四张 CSV 中删除的型号在下次 `catalog import` 时标记为 retired：不再参与匹配，也不会被新建鞋引用，但数据库记录保留，已关联的 `user_shoes` 仍可展示其参数。重新加回 CSV 后自动恢复。

## 测试与质检

本地一键质检（与 GitHub Actions CI 一致）：

```bash
bash scripts/quality.sh
```

会依次运行后端 `ruff check`、`mypy`（软门禁）、`bandit`（提示）、依赖审计（冻结 `uv.lock` + `pip-audit@2.10.1`）、`pytest --cov` 与 85% 覆盖率门禁，以及前端 / 引擎 / 小程序 Node 测试与 JS 语法检查。CI 配置见 `.github/workflows/ci.yml`。

也可以单独运行：

```bash
(cd product/server && uv run pytest -q)
node --test product/web/test/*.test.js
node test/engine.test.js
node mp/test/store.test.js
```

## 说明

- T1 仍只接 Garmin，只读；Apple / COROS / App 壳 / 鞋款库在后续版本。T2 滚动 7 天与 T3 比赛周期生成均已实现并接入前端入口；T3.1 按完成情况微调（未来 7 天保守恢复 / 顺延补课预览确认、Garmin 只读计划复制副本应用）已实现。
- 计算在浏览器：页面加载 `assets/engine.js` 与 `product/web/matrix.js` 算矩阵；M1 把同一份代码搬进 Node 计算侧车。
- 数据与 token 都不提交：`product/var/`、`*.db`、`~/.garmin-mcp-lite` 已在 `.gitignore` 或本机。
