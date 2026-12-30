# T2／T3 前端对接实施汇报（给主 Agent）

- 汇报日期：2026-12-30
- 实施基线：`main` HEAD `2813739`
- 设计依据：`docs/superpowers/specs/2026-12-29-frontend-ux-design.md`
- 当前状态：前端实现完成，自动化测试通过；待主 Agent 审查、浏览器冒烟验证和提交
- 范围边界：仅修改前端及前端测试；未修改后端，未实现 T3.1 自动微调

## 1. 结论

已完成计划页 P-01／P-02 的主要实现：

1. T2「生成 7 天」与 T3「生成比赛周期」均已接入真实后端端点。
2. 两类生成草稿复用现有编辑确认表，确认时分别携带 `source='generated_week'` 和 `source='generated_race'`，且 `upload_id=null`。
3. 已覆盖生成 meta／warnings、422 错误、长周期折叠编辑、移动端课程卡、字段错误定位、dirty 草稿保护、并发拦截和周预览。
4. 最终执行 `node --test product/web/test/*.test.js`，结果为 **105／105 通过**；JS 语法检查与 `git diff --check` 均通过。

后端未改动。后端 Agent 通报的 352 项测试全绿属于其交付记录，本轮没有重跑后端测试。

## 2. 已完成的交互与契约

### 2.1 T2／T3 生成入口

- `plan.html` 新增可用的 `#generate-week` 与 `#generate-race` 按钮，移除“后续版本开放”的占位文案。
- `api.js` 新增：
  - `generateWeekPlan()` → `POST /api/plans/generate/week`
  - `generateRacePlan()` → `POST /api/plans/generate/race`
- `plan.js` 新增 `generateWeek()`、`generateRace()` 和共用的 `generatePlan(kind)`。
- 两个生成入口共享 `state.busy`；任一请求进行中，两个按钮均禁用，避免并发响应覆盖草稿。
- 请求期间保留当前计划和已有草稿；只有成功响应才替换草稿。失败时保留原状态并展示后端错误原因。

### 2.2 草稿与确认来源

`state` 新增并维护：

- `draftSource`
- `draftMeta`
- `draftDirty`
- `generationKind`
- `selectedWeek`

`showDraft` 覆盖以下来源：

- `upload`
- `manual`
- `generated_week`
- `generated_race`

`api.js:confirmPlan` 已扩展为：

```js
confirmPlan(draft, uploadId, source)
```

第三参可选，保持旧调用兼容：

- 未传 `source` 时，仍按 `uploadId ? 'upload' : 'manual'` 推断。
- T2 显式传 `generated_week`。
- T3 显式传 `generated_race`。
- 两类生成确认均传 `upload_id=null`。

保存成功并收到服务端返回的 active 计划后，才更新 `currentPlanId`，随后刷新本周检查和计划列表；保存或取消后清理 draft、source、meta、dirty 和 uploadId。

### 2.3 生成说明与 warnings

`plan-view.js` 新增 `renderGenerationMeta(meta)`：

- T2 展示最近 28 天实测／自报基线、目标周量、跑日数，以及对应的 +10%／不加量说明。
- T3 展示基线来源、基线周量、峰值周量和实际周数。
- `meta.warnings` 全部转义渲染，不只显示第一条，也不阻断确认。
- 缺失或非法数值不会显示为 `NaN`／`undefined`。

422 使用后端 `detail`，并提示用户可通过现有「鞋柜」同步 Garmin 或在「我的」查看画像；没有虚构画像编辑入口。

### 2.4 T3 长周期草稿

- 多周草稿使用原生 `<details>` 按周折叠，`<summary>` 展示周次和后端 `focus`。
- 默认展开第一周和实际包含 `type='race'` 课程的比赛周。
- 超过 16 周的截断草稿不会被误认为有比赛周。
- 所有周保留在同一 DOM；`readDraftFromTable` 读取全部 `[data-session]`，折叠周不会被漏掉。
- `focus` 用于展示，确认 payload 继续沿用既有 draft 结构。
- 字段错误会报告具体周次和字段；控制器展开对应 `<details>`、设置 `aria-invalid` 并聚焦字段。

### 2.5 移动端、编辑保护与上传校验

- 草稿每个 `<td>` 增加 `data-label`。
- ≤640px 时，同一张表转换为课程卡片，没有复制第二套字段 DOM。
- 添加、删除和编辑会标记 dirty；删除已填写课程需要确认。
- 取消 dirty 草稿、用新草稿替换 dirty 草稿、离开未保存页面均有保护。
- 上传前检查扩展名、MIME 与扩展名匹配，以及文件 ≤10MB。
- 上传解析失败保留文件、隐私勾选和已有草稿。

### 2.6 周预览

- `renderWeek(plan, { selectedWeek })` 支持上一周／下一周。
- 非当前周显示「返回当前周」。
- 周切换只更新本地 `selectedWeek` 并重绘，不调用激活 API。
- 加载新计划、复制计划或确认新计划时重置周预览。

## 3. 文件清单

| 文件 | 变更 |
|---|---|
| `product/web/api.js` | 两个生成 API；`confirmPlan` 可选 source 参数 |
| `product/web/plan.html` | 两个生成入口、说明文案、静态资源版本号 |
| `product/web/plan.js` | 生成状态机、来源隔离、dirty／并发保护、确认刷新、周事件、文件校验 |
| `product/web/plan-view.js` | meta／warnings、长周折叠、移动卡片字段、结构化错误、周导航 |
| `product/web/styles.css` | 生成说明、折叠周、周导航和移动课程卡样式 |
| `product/web/test/plan-view.test.js` | 扩充 meta、warnings、16 周截断、字段错误和周预览测试 |
| `product/web/test/api.test.js` | 新增；生成端点、generated source、upload／manual 兼容测试 |
| `product/web/test/plan-controller.test.js` | 新增；成功、失败、dirty、并发、确认刷新和文件校验测试 |
| `product/web/test/plan-html.test.js` | 新增；两个初始可用入口及上传静态契约测试 |

## 4. 验证记录

实施最后执行：

```bash
node --check product/web/api.js
node --check product/web/plan.js
node --check product/web/plan-view.js
node --test product/web/test/*.test.js
git diff --check
```

结果：

- JS 语法检查通过。
- 前端测试：**105 项通过，0 失败**。
- `git diff --check` 通过。

专项测试覆盖：

- week／race 两个 POST 端点。
- 两类 generated confirm body 及 upload／manual 向后兼容。
- T3 meta、全部 warnings 和 HTML 转义。
- 第一周／实际比赛周展开，以及 16 周截断不伪造比赛周。
- 生成成功、422／失败保留草稿、dirty 取消替换、两个入口防并发。
- `generated_race` 确认后的当前计划刷新和 source／meta 清理。
- 文件类型、MIME 和 10MB 上限。
- 周预览不改变激活行为。

## 5. 尚未验证／不在本轮范围

- 未使用真实 Garmin 或真实训练数据试跑。
- 未做浏览器端端到端冒烟；目前验证为静态、视图纯函数和 `node:vm` 控制器测试。
- 未人工检查 320px／390px／768px 三档布局，也未做读屏抽查。
- 未实现 T3.1 按完成情况自动微调。
- 未修改后端，也未重跑后端测试。

## 6. 工作区状态与主 Agent 接手建议

当前前端代码改动尚未暂存或提交。三个新增测试文件和原设计文档仍为未跟踪文件：

```text
product/web/test/api.test.js
product/web/test/plan-controller.test.js
product/web/test/plan-html.test.js
docs/superpowers/specs/2026-12-29-frontend-ux-design.md
```

`exercises-dataset/` 是原有未跟踪目录，与本任务无关，未触碰。

建议主 Agent：

1. 审查上述差异，并重跑前端 105 项测试。
2. 用测试账号做浏览器冒烟：T2 两种 basis、T3 正常／422／warnings／16 周截断、两类 source 确认，以及确认后 Today 生效。
3. 补做移动端和键盘检查。
4. 验证通过后，仅暂存本任务明确列出的文件；不要使用 `git add .`，避免带入无关目录。
