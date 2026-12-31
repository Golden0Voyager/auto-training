# TASKS

## 待办

- [ ] 型号库扩容：从 13 款扩到 60–100 款（覆盖 Nike/Adidas/ASICS/Hoka/Saucony/Brooks/On/李宁/安踏/特步/乔丹/361°/匹克/必迈/多威），每款补字段级来源与置信度；扩容前先确认 13 款闭环验收通过。
- [ ] 个人偏好迁移：把 `product/web/shoe-adapter.js` 的 `PREFERENCES`（personal 场景/禁忌）迁到正式个人档案，避免共享 CSV 混入个人判断。
- [ ] 真实用户验收：生产部署后由作者与 alpha 用户验证匹配、添加、刷新、跨账号隔离与移动端输入。
- [ ] 生产库迁移：备份 `product/var/boxgrid.db` 并获明确授权后执行 `boxgrid catalog import`；当前分支未执行。
- [ ] 型号申请队列（用户提交待审）与管理员编辑界面：spec 7.3 的后续能力，未在本分支实现。
