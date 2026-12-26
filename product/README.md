# 盒练 BoxGrid · M0

> M0 是自用验证：用自己的 Garmin 账号同步真实训练数据，建立鞋柜，跑出「鞋盒矩阵」，验证推荐是否比手选更准。

## 准备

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
```

## 同步 + 打开页面

```bash
cd product/server
uv run boxgrid sync --since 2026-09-01
uv run boxgrid report --out ../var/m0-report.json
uv run uvicorn boxgrid.main:app --port 8787
```

打开 `http://127.0.0.1:8787/`。

页面会显示：

- 5 个角色（比赛/速度/长距离/日常/恢复）的鞋盒矩阵：主选、备选、缺口。
- 每个角色的 A/B/C 选鞋方案与理由。
- 鞋柜与 provider/计算里程对账。
- 最近未归属的跑步，可手动归属。

## 测试

```bash
cd product/server && uv run pytest -q
node --test product/web/test/*.test.js
node test/engine.test.js
```

## M0 验收记录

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

### 真实同步发现

- Garmin 活动 gear 的 UUID 带连字符，gear 库的 UUID 不带；已在 `normalize_gear_id` 统一，自动归属从 0 条恢复到 60 条。
- Garmin `gearType=Shoes` 包含羽毛球鞋、登山靴、综合训练鞋；导入时按名称关键词跳过，并把已存在的非跑鞋标记为退役。
- 矩阵已使用真实 provider 里程和寿命：比赛鞋不再被恢复课推荐，退鞋不参与推荐。



### Hoody 免费机 alpha（临时）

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

## M1a 验收记录（代码侧）

- [x] 邀请码 → 魔法链接 → session → bootstrap → logout 全链路测试通过。
- [x] 双用户隔离：A 同步后的鞋/活动不出现在 B 的 bootstrap。
- [x] Garmin token 加密存储；API 不回显 token；无连接同步返回 400。
- [x] 导出 JSON 不含 token；删除账号后 session 失效、数据清除。
- [x] `docker compose config`、镜像构建、容器 `/api/health` 与 `/login` 冒烟通过。
- [ ] 3–5 名真实用户邀请与体验记录（待部署到你的域名后执行；这是 M1a 唯一未完成的外部验收）。

真实内测步骤：部署后 `docker compose exec app uv run boxgrid invite create --email friend@example.com`，把邀请码和 `/login` 地址发给对方；每人至少完成一次 Garmin token 连接/同步，并确认 A/B 看不到彼此数据。

## M1a 多用户 Web 部署（Docker + Caddy）

M1a 是邀请制多用户 Web 内测：邮箱魔法链接登录、每用户独立数据/档案/Garmin 连接、导出/删除。App 壳、COROS、HealthKit、鞋款库在 M1b/M1c。

### 服务器准备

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

### 运维

- 日志：`docker compose logs -f app`；Caddy：`docker compose logs -f caddy`。
- 备份：备份 `product/var/boxgrid.db`（SQLite）和 `product/.env`；`product/var/` 已 gitignore。
- 升级：`git pull && docker compose up -d --build`；数据库是追加式迁移，启动时自动补列/建表。
- 停止：`docker compose down`；数据卷 `caddy_data/caddy_config` 保留证书。
- 换 `BOXGRID_SECRET_KEY` 会让已保存的 Garmin token 和 session 失效，非必要不要换。
- SMTP 当前用 587 STARTTLS；465 直连未实现。
- 只有 Caddy 暴露 80/443；app 只在 Compose 内网。M1a 还没做登录限流，邀请制内测够用，公开注册前必须补。

## 说明

- M0 只接 Garmin，只读；Apple / COROS / App 壳 / 鞋款库 / 通知 / 课表生成在 M1。
- 计算在浏览器：页面加载 `assets/engine.js` 与 `product/web/matrix.js` 算矩阵；M1 把同一份代码搬进 Node 计算侧车。
- 数据与 token 都不提交：`product/var/`、`*.db`、`~/.garmin-mcp-lite` 已在 `.gitignore` 或本机。
