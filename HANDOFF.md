# HANDOFF

## Current State

- 日期：2027-01-02；工具：WorkBuddy（DeepSeek-V4.1-Flash）。
- 主线：`main`（CI 绿）。盒练 BoxGrid T1/T2/T3/T3.1 已完成；当前活跃任务是 **Issue #21：正式 CSV 路跑型号 100% 可推荐**（真实数据门禁，越野另算）。
- 型号库现状：**79 款**（路跑 73 = 中乔 66 + 非中乔 7；越野 6 = 中乔山神 4 + 安踏探野 2），别名 170、来源 387、测量 19；`catalog validate` 0 错误。
  - 路跑可推荐 **11/73**：中乔 4（`pb4 / plaid2 / qf2pro / qf3tr`），非中乔 7 全部达标（安踏 2 / 多威 2 / 特步 2 / 李宁 1）。
- 已合并的中乔批次：#16（2025 缺口 B2）、#17（2026 核心 C1）、#18（2024–2026 日常/缓震 C2）、#19（剩余核定 C3）、#20（山神越野 T1，4 款 `surface=trail`）。
- 补参数 3 个 Draft PR（都基于 `main`、`model_id` 互不重叠、CI 双绿、MERGEABLE，待 review/合并，不自行合并）：
  - **#22 Phase 1**：`pb5 / qf3pro / qf3` → 路跑可推荐 14/73（中乔 7）。
  - **#23 Phase 2**：`pb3 / ll2gt / fy4 / ft2pro / fypro2 / qf4pro / qf4 / plaid3` → 19/73（中乔 12）。
  - **#24 Phase 3**：`pb2 / qf2 / pb6 / pb7` → 15/73（中乔 8）。
  - 三者全部合并后：**26/73**（中乔 19/66）。
- 对应 worktree：`.worktrees/feat-qiaodan-params-{1,2,3}`；`feat/qiaodan-params-4` 已并入 main，可清理。
- 验证证据（2027-01-02 本机）：engine 39、web 187、小程序 20 全过；后端 492 passed / 32 failed 全部是沙箱 pytest 临时目录 `FileExistsError`（环境伪失败，GitHub CI 绿）；`catalog validate` 79 款 0 错误。

## Blockers & Waiting Chains

- #22 / #23 / #24 待用户 review 与合并；合并后 Issue #21 剩余中乔路跑 47 款按系列拆批（竞速历史线、强风/飞影/飞腾其余代际、日常缓震/支撑线）。
- 生产库迁移未执行：`product/var/boxgrid.db` 仍是旧型号库，迁移前必须 SQLite 在线备份并获得明确授权。
- 真实用户验收（匹配、添加、刷新、跨账号隔离、移动端输入）未做。
- `product/web/shoe-adapter.js` 的 `PREFERENCES` 迁移到正式个人档案是独立任务。
- 型号申请队列（用户提交待审）与管理员编辑界面（spec 7.3 后续）未做。

## Disproven Paths

- 模糊匹配自动绑定：已否定。`SequenceMatcher` 只产出候选，`not_found` 不创建正式型号。
- 从 `model_id` 解析品牌/系列/代际：禁止；身份只读结构化字段。
- 用 Garmin `max_distance_km` 当厂商寿命：错误口径；共享库用 `life_km_min/max`，个人提醒阈值留在 `user_shoes`。
- 把个人里程/价格/配色写进 CSV：已否定；共享表与个人数据分离。
- 用同系列推算值补物理参数：已否定（Issue #21 底线）；无可靠来源就留空，本批不升推荐档。
- 用 `42k.tools` 作物理参数来源：已否定（#24 起）。
- 低置信度身份升档没有官方旗舰店/官网一级来源：不成立；测评与社区只能作辅证。

## Exact Next Step

1. 用户 review 并合并 #22 → #23 → #24（三者改不同 `model_id` 行，可线性累加）。
2. 合并后清理 worktree 与分支（含已合并的 `feat/qiaodan-params-4`），主 checkout `git pull --ff-only origin main`。
3. 按 Issue #21 继续下一批中乔路跑：每批一个 Draft PR，附字段级来源清单、`recommendable=True` 断言与 `missing_fields=[]`。
4. 闭环通过后：备份真实库 → `uv run boxgrid catalog validate --data boxgrid/data/shoe_catalog` → `sqlite3 ../../product/var/boxgrid.db ".backup '...'"` → `uv run boxgrid catalog import --data boxgrid/data/shoe_catalog` → 真实账号走一遍添加/刷新。
5. 历史战报见 `docs/superpowers/plans/2026-12-31-shoe-catalog-csv.md` 与提交历史。
