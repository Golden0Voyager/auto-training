# TASKS

## 进行中

- [ ] 中乔路跑补参数至 100% 可推荐（Issue #21）：Draft PR #22（Phase 1）/ #23（Phase 2）/ #24（Phase 3）待 review 合并；三者合并后路跑可推荐 26/73，剩余中乔路跑 47 款按系列拆批（竞速历史线、强风/飞影/飞腾其余代际、日常缓震/支撑线）。
- [ ] 型号库品牌覆盖扩容：非中乔目前仅 7 款路跑（安踏 2 / 多威 2 / 特步 2 / 李宁 1）+ 2 款越野（安踏探野）；Nike / Adidas / ASICS / Hoka / Saucony / Brooks / On 等尚未录入，每款需字段级来源与置信度。

## 等待链

- [ ] 生产库迁移：备份 `product/var/boxgrid.db`（SQLite 在线备份）并获明确授权后执行 `boxgrid catalog import`；当前 `main` 仍是旧库。
- [ ] 真实用户验收：部署后由作者与 alpha 用户验证匹配、添加、刷新、跨账号隔离与移动端输入。
- [ ] 个人偏好迁移：把 `product/web/shoe-adapter.js` 的 `PREFERENCES`（personal 场景/禁忌）迁到正式个人档案，避免共享 CSV 混入个人判断。
- [ ] 型号申请队列（用户提交待审）与管理员编辑界面：spec 7.3 的后续能力，未实现。
