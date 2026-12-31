# HANDOFF

## Current State

- 日期：2026-12-31；工具：DevEco Code（DeepSeek-V4.1-Flash-1017）。
- 分支/worktree：`feat/shoe-catalog` @ `.worktrees/feat-shoe-catalog`，从 `main` 的 `6b1e8fe`（PR #8 merge）切出；尚未合并。
- 本分支完成：四张 CSV 型号库（13 款）、完整校验、SQLite 幂等导入、确定性匹配（身份 → 唯一别名 → 仅候选）、用户鞋柜关联与回填、匹配/创建 API、前端查找-候选确认-参数展示-添加流程、昵称编辑、维护文档。
- CodeRabbit PR #11 review 处理（2026-12-31）：12 inline + 2 nitpick 全部修复——CSV 多余列校验、identity 归一化、半区间配速拦截、下架型号 retired、来源刷新清理、半码/中文代际匹配、回填手工保护、`effectiveLifeKm`/个人 race 优先级、搜索防串序、WAL 在线备份文档。
- 验证证据：
  - 后端 `uv run pytest --cov -q` → 429 passed；coverage 88.12%（≥85%）；`uv run ruff check boxgrid tests` → clean；`mypy` 既有软失败。
  - Web `node --test product/web/test/*.test.js` → 147 passed；engine 39；小程序 20；JS 语法检查全过。
  - `uv run boxgrid catalog validate --data boxgrid/data/shoe_catalog` → `CSV 校验通过：13 款型号`。
  - 真实 Garmin 名称回填（在真实库副本上）：19 双中 11 双库内路跑鞋全部关联，非库内鞋保持 NULL。
- 隔离库浏览器验收（Chromium，`product/var/shoe-catalog-test.db`，验收后已删除）：PB4 完整参数与来源、C202 正代/歧义、强风3 TR 版本精确匹配、未知型号 not_found、PB4 41/42 码测量差异、provider 里程 236.8 刷新不变、跨账号隔离、键盘/390×844/控制台 0 errors。截图在已删除的 SDD workspace 内，不作为交付物。
- 详细实施记录：本分支提交历史；计划 `docs/superpowers/plans/2026-12-31-shoe-catalog-csv.md`。

## Blockers & Waiting Chains

- 真实数据库迁移未执行：`product/var/boxgrid.db` 升级前必须单独备份并获得明确授权；本分支只验证了临时库。
- 生产/alpha 用户验收未做（13 款真实匹配与页面流程仅本地隔离库验证）。
- 型号扩容（60–100 款）未开始，依赖本闭环验收通过。
- 个人 `PREFERENCES`（前端 `shoe-adapter.js` 的本地偏好表）迁移到正式型号字段是独立任务，尚未做。

## Disproven Paths

- 模糊匹配自动绑定：已否定。`SequenceMatcher` 只产出候选，`not_found` 不创建正式型号。
- 从 `model_id` 解析品牌/系列/代际：禁止；身份只读结构化字段。
- 用 Garmin `max_distance_km` 当厂商寿命：错误口径；共享库用 `life_km_min/max`，个人提醒阈值留在 `user_shoes`。
- 把个人里程/价格/配色写进 CSV：已否定；共享表与个人数据分离。
- 一次性批量爬取 60–100 款：不在本分支范围，先验证 13 款闭环。

## Exact Next Step

1. 合并前复查 `git log --oneline main..feat/shoe-catalog` 与 `git status --short`。
2. 备份真实库后执行迁移（需授权；库为 WAL 模式，不要直接复制运行中的文件，用 SQLite 在线备份）：
   ```bash
   cd product/server
   uv run boxgrid catalog validate --data boxgrid/data/shoe_catalog
   sqlite3 ../../product/var/boxgrid.db ".backup '../../product/var/boxgrid.db.bak-20261231'"
   uv run boxgrid catalog import --data boxgrid/data/shoe_catalog
   ```
3. 部署后用真实账号走一遍「Qiaodan 飞影 PB 4.0 添加 → 刷新 → 昵称/尺码/Garmin 里程」。
4. 闭环通过后按 `TASKS.md` 扩容型号库。
