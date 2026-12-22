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

真实同步后填写：

- [ ] 活动数：____；鞋数：____；重复 sync 后活动数是否不变：是 / 否
- [ ] 矩阵缺口：____（角色 / 原因）
- [ ] 推荐 vs 实际选择：
  - 比赛：一致 / 不一致，原因：____
  - 速度：一致 / 不一致，原因：____
  - 长距离：一致 / 不一致，原因：____
  - 日常：一致 / 不一致，原因：____
  - 恢复：一致 / 不一致，原因：____
- [ ] 至少 3 条推荐一致或理由可接受
- [ ] 进入 M1 前必须修的问题：____

## 说明

- M0 只接 Garmin，只读；Apple / COROS / App 壳 / 鞋款库 / 通知 / 课表生成在 M1。
- 计算在浏览器：页面加载 `assets/engine.js` 与 `product/web/matrix.js` 算矩阵；M1 把同一份代码搬进 Node 计算侧车。
- 数据与 token 都不提交：`product/var/`、`*.db`、`~/.garmin-mcp-lite` 已在 `.gitignore` 或本机。
