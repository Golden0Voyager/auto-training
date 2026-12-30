# 盒练 BoxGrid 前端界面与交互逻辑修改设计

- 日期：2026-12-29
- 状态：待评审
- 范围：多用户 Web 产品，计划优先 v2 的 T1 前端 + T2「滚动 7 天」+ T3「比赛周期」前端对接；T3.1 自动微调不在本期；只设计，不修改产品代码
- 侦察起点：`main`，HEAD `550ffa9` 加当时工作区已有未提交改动；以这些现状为事实来源，不回退、不覆盖
- 最终核对：策划期间并发主流程已提交上述改动并新增计划生成 API，HEAD 为 `2813739`；本次未修改、暂存或提交任何现有文件
- 契约更新：依据 T2 后端提交 `6369655` 与 T3 后端提交 `2813739`，将「生成 7 天」「生成比赛周期」都纳入可实施的草稿确认流；T3.1 自动微调不在本期
- 上游文档：`2026-12-26-plan-first-v2-design.md`；本文细化其第 9 节前端结构，不改变「计划 → 今天 → 鞋」主线

---

## 1. 目标、非目标与设计判断

### 1.1 目标

1. 让新用户能从登录、三问 onboarding、可选 Garmin 连接顺利到达「今天」，跳过连接也不会被阻断。
2. 让「今天」成为清楚的执行面板：练什么、为什么、穿哪双、记录什么，四者状态一致。
3. 让「计划」中的同步、上传、草稿确认、只读副本和激活切换具有明确且可预期的状态，不把「查看」误做成「激活」。
4. 让「鞋柜」的矩阵、轮换提示、角色推荐、寿命/退役和待归属活动形成一条可操作的链路。
5. 让「我的」承担画像、连接和数据管理，区分无数据、加载失败与操作成功。
6. 全部页面具备可恢复的空态、加载态、错误态，并满足移动端和键盘/读屏基本可访问性。

### 1.2 非目标与约束

- 不引入 React/Vue、组件库、CSS 框架、打包器或新测试框架；继续使用原生 JS、UMD 字符串模板、CSS 和 `node:test`。
- 不重写鞋推荐引擎；继续复用 `matrix.js`、`shoe-adapter.js`、`assets/engine.js`。
- T2「生成 7 天」后端已由 `6369655` 提供，T3「比赛周期」后端已由 `2813739` 提供；本设计纳入两者的前端调用、草稿说明和确认链路，不包含 T3.1 按完成情况自动微调。
- 不新增手动添加鞋、医疗建议、AI 对话、社交、支付或其他手表品牌流程。
- 不把上传解析、T2 或 T3 生成草稿直接生效；上传必须经过隐私勾选，上传/手动、T2、T3 三类确认入口都必须由用户核对；两类生成草稿不套用文件上传的隐私勾选。
- 本阶段没有代码 spike，没有 red-proof delta，也不需要重跑测试。

### 1.3 六个交互流的口径

任务书编号列出 onboarding、today、plan、shoes、profile 五项，同时要求覆盖六个交互流。为不漏掉 `/`、`/login` 和会话分流，本文将「登录与全局路由」补为 F1，其余依次为 F2–F6。

### 1.4 核心设计判断

1. **当前、预览、副本三态分离。**「当前计划」是今天实际使用的计划；「正在预览」只改变页面内容；「待激活副本」是可编辑但尚未生效的副本。三者不能只靠一条全局状态暗示。
2. **记录选择不等于完成训练。**「按计划 / 改轻松跑 / 今天休息」是今日执行选择，不修改原计划，也不应被文案暗示为已跑完。
3. **失败不能伪装成空态。**计划列表请求失败不能显示「还没有计划」，画像分析失败不能显示「暂时没有明显短板」，鞋数据失败也不能让今日课消失。
4. **只提供真实可执行的动作。**没有手动加鞋功能时，不写「去添加一双」的死路；T2/T3 都提供真实生成与确认流程，不保留可点击却无响应的假按钮。

---

## 2. 信息架构与全局界面

### 2.1 路由和职责

| 路由 | 当前实现 | 保留/修改后的职责 |
|---|---|---|
| `/` | `index.html` 通过 meta refresh 和 `location.replace('/today')` 跳转 | 保持立即进入 `/today`，不另建营销首页 |
| `/login` | `login.js` 发送邮箱登录链接，首次登录可填邀请码 | 登录请求、发送中和失败反馈；已认证分流见 F1 |
| `/onboarding` | `onboarding.js` 的 3 问 + 第 4 步可选 Garmin | 新用户最小画像、可选连接、显式跳过，完成后去 `/today` |
| `/today` | `today.js` + `view.js:renderToday` | 默认首页；今日课、检查、鞋、执行选择和最近训练 |
| `/plan` | `plan.js` + `plan-view.js` | 当前/预览计划、周课表、同步、生成 7 天、生成比赛周期、上传确认、副本和激活 |
| `/shoes` | `shoes.js` + `view.js` + `matrix.js` | 矩阵与轮换提示、角色推荐、鞋柜维护、活动归属 |
| `/profile` | `profile.js` + `settings.js` | 三问答案、画像反馈、Garmin 连接、导出和删除账号 |

底部四 tab 保持 `nav.js:ITEMS` 的「今天 / 计划 / 鞋柜 / 我的」，`/` 不进入 tab，`onboarding` 和 `login` 不显示底部导航。

### 2.2 页面优先级与视觉层级

继续沿用 `styles.css` 的 sport-dark 变量、橙色 accent、卡片和固定底部导航，不做品牌重做。

- 每屏一个主要任务；每个卡片区最多一个实心主按钮，其余用 `.btn--ghost`。
- `/today` 顺序固定为：日期与来源 → 今日课与检查 → 主选/备选鞋与手动换鞋 → 执行选择 → 最近训练。
- `/plan` 顺序固定为：当前/预览计划 → 本周检查与周切换 → 计划列表 → 同步/生成 7 天/生成比赛周期/上传 → 草稿确认。草稿出现时，焦点和滚动都进入草稿，而不是让用户在原位置猜测。
- `/shoes` 顺序保持：矩阵与轮换提示 → 角色推荐 → 鞋柜 → 待归属；账号设置不再重复出现在鞋柜顶部。
- `/profile` 顺序固定为：画像摘要 → 画像分析 → Garmin 连接 → 数据管理；危险操作独立置底。
- 顶部退出登录暂时保留，避免与信息架构调整捆绑；鞋柜的「设置」入口移除，统一去「我的」。

### 2.3 全局修改项

#### G-01　统一异步状态与错误恢复（P1）

- **现状：**各页都有 `setStatus`，但加载、空态和错误的粒度不同。`plan.js:loadPlans` 把失败吞成空数组；`profile.js:load` 把画像分析失败吞成 `null`；`api.js:request` 的网络错误可能直接显示浏览器英文信息。
- **方案：**每个数据区维护 `loading / ready / empty / error / saving`；整页初始化采用独立数据分区，非关键区失败不拖垮整页。操作按钮在请求期间显示具体动词并禁用，结束后恢复；错误保留用户输入并提供「重试」。`api.js` 只转换安全、通用的错误文案，不输出 token 或响应里的敏感内容。
- **文件/函数：**`api.js:request/uploadPlan`；`today.js:load`；`plan.js:load/loadPlans/loadCheck`；`shoes.js:load`；`profile.js:load`；`styles.css:.status/.panel`。
- **测试：**新增 `product/web/test/api.test.js`，用 `node:vm` 和 mock fetch 覆盖 401、网络失败、非 JSON 响应；修改 `plan-view.test.js`、`profile-view.test.js`、`today-view.test.js`、`view.test.js`，断言错误态不等同空态；新增对应 controller 测试时只使用 `node:test` + 最小 DOM/API fake，不引入 jsdom。

#### G-02　统一焦点、动态播报与减弱动态效果（P1）

- **现状：**多数状态节点已有 `role="status"`，按钮有 `:focus-visible`，CSS 有 `prefers-reduced-motion`；但步骤切换只滚动页面，`scrollIntoView({behavior:'smooth'})` 未跟随减弱动态设置，tabs 缺少完整 tab 语义。
- **方案：**步骤/草稿/编辑区打开后聚焦其标题（`tabindex="-1"`）；校验失败先聚焦错误摘要，再可跳到字段；普通成功用 `role="status"`，阻断性错误摘要使用 `role="alert"`；JS 平滑滚动前检查 `matchMedia('(prefers-reduced-motion: reduce)')`；异步更新不重绘正在输入的整个表单。
- **文件/函数：**`onboarding.js:showStep/setStatus`；`plan.js:showUploadPrompt/showDraft/toggleEdit`；`shoes.js` tabs 事件；`nav.js:render`；`view.js`；`styles.css`。
- **测试：**修改 `onboarding.test.js`、`plan-view.test.js`、`nav.test.js`、`view.test.js`，断言 `aria-live/alert`、焦点目标、tab 语义和减弱动态分支；静态 DOM 属性继续用字符串断言。

#### G-03　移除鞋柜重复设置入口（P2）

- **现状：**`shoes.html` 有设置面板，`shoes.js` 重复实现 token、导出、删除账号；`profile.js` 也实现同一组操作。`settings.js:renderSettings` 的关闭按钮在 profile 仅由 CSS 隐藏。
- **方案：**设置只保留在 `/profile`。鞋柜顶部保留同步和退出；删除 `settings-panel` 及其重复事件。`renderSettings` 改为面向 profile 的「连接与数据」区，不再渲染无意义的关闭按钮。
- **文件/函数：**`shoes.html`；`shoes.js:openSettings/closeSettings/bindSettings/exportData/deleteAccount/saveGarminToken/disconnectGarmin`；`settings.js:renderSettings`；`profile.js:renderProfile`；`styles.css:.settings-panel/.profile__settings`。
- **测试：**修改 `settings.test.js`、`profile-view.test.js`；新增 `shoes-page.test.js` 或静态模板断言，确认鞋柜不再出现账号删除和 token 控件。

---

## 3. F1：登录、根路由与会话分流

### 3.1 现状

- `/` 已直接跳 `/today`。
- `today.js:boot`、`plan.js:boot`、`profile.js:boot` 都先 `API.getMe()`，失败后去 `/login`，再依据 `API.getProfile()` 的 `needs_onboarding` 分流。
- `shoes.js:boot` 只检查 `getMe`，没有 `needs_onboarding` 检查，成为新用户绕过 onboarding 的入口。
- `onboarding.js:boot` 检查登录；`login.js` 只负责发送链接。邮件链接的服务端落地不在本前端文件中，本设计不虚构验证码或密码流程。

### 3.2 目标文字流图

```text
访问 /
  → replace 到 /today
  → getMe
      ├─ 401/未登录 → /login
      │    → 填邮箱（首次登录填邀请码）
      │    → 发送中，按钮禁用
      │    ├─ 成功 → 显示「如果邮箱有效……登录链接已发送」，保留在此页
      │    └─ 失败 → 显示可重试错误，恢复按钮和输入
      └─ 已登录 → getProfile
           ├─ needs_onboarding=true → /onboarding
           └─ false → /today

已登录用户直接访问 /shoes、/plan、/profile
  → 同样先检查 needs_onboarding，不再由 /shoes 绕过

完成邮件链接认证后访问受保护页
  → 按上述同一规则分流
```

### 3.3 AUTH-01　补齐路由分流与登录反馈（P2）

- **修改：**`shoes.js:boot` 增加与其他页一致的 onboarding 检查；已登录访问 `/login` 时可直接 replace 到 `/today`，未登录不额外跳转。登录发送成功后保留邮箱还是清空维持现状均可，本设计选择保留现有 `form.reset()`，但成功文案旁提供「重新发送」按钮；发送期间使用 `aria-busy`。
- **取舍：**不增加 `next` 回跳参数，避免开放重定向校验和额外状态；所有认证后页面统一从 `/today` 开始。
- **文件/函数：**`login.js` submit/boot；`shoes.js:boot`；其余页面 `boot` 仅对齐行为；`index.html` 不改。
- **测试：**修改/新增 `login.test.js`、`shoes.test.js`；`nav.test.js` 确认四个受保护 tab 不变；覆盖未登录、需 onboarding、已完成 onboarding 三条路径。

---

## 4. F2：Onboarding 三问与可选 Garmin

### 4.1 现状

`onboarding.html` 是三个问题加第 4 步手表连接；`onboarding.js:validateStep` 已覆盖目标、比赛距离/成绩、提高方向、周跑量、最长距离、训练天数、PB 和 token 必填条件，`buildProfile` 负责类型转换。`showStep` 控制步骤，`finish` 只调用 `postOnboarding` 后进入 `/today`；连接路径先 `saveGarminToken` 再 `finish`，跳过路径直接 `finish`。

主要问题：

- 错误集中显示在底部 status，未关联字段，也没有把焦点移到新步骤标题或首个错误。
- 「补充说明（可选）」与选择「其他」后的实际必填规则不完全一致。
- token 已保存但画像保存失败时，用户无法从文案分清两个阶段的成败。
- 连接成功不等于活动/装备/计划已经同步，完成页不能暗示数据已就绪。

### 4.2 目标文字流图

```text
第 1 问：训练目标
  → validateStep(1)
  → 失败：字段错误 + 聚焦摘要；成功：第 2 问

第 2 问：想提高什么（多选）
  → validateStep(2)
  → 失败：保留全部选择；成功：第 3 问

第 3 问：当前水平（PB 可选）
  → validateStep(3)
  → 失败：定位字段；成功：可选 Garmin

可选 Garmin
  ├─ 先跳过
  │    → postOnboarding(buildProfile)
  │    ├─ 成功 → /today
  │    └─ 失败 → 留在第 4 步，答案仍在，可重试/返回
  └─ 连接并完成
       → token 为空：阻止并提示，也可改选先跳过
       → saveGarminToken
           ├─ 失败：留在第 4 步，不清空答案，可重试或跳过
           └─ 成功：记录「Garmin 已连接，画像待保存」阶段状态
                → postOnboarding
                    ├─ 成功 → /today
                    └─ 失败：明确「连接已保存，画像未保存」，重试只保存画像
```

到达 `/today` 后不自动宣称同步完成；用户下一步可去「计划」同步计划或去「鞋柜」同步活动与装备。

### 4.3 OB-01　让三问可校验、可回退、可键盘完成（P1）

- **修改：**保留 3+1 步，不增加问题。为每步加可见进度和标题焦点；错误摘要逐条链接到字段，字段使用 `aria-invalid` 和 `aria-describedby`。选择「其他」时把补充说明标签改为「补充说明（必填）」，取消选择后恢复可选；条件字段显示/隐藏时同步 `disabled`，避免隐藏值被误提交。
- **文件/函数：**`onboarding.html` 各 `[data-step]`、错误容器；`onboarding.js:readData/validateStep/showStep/updateConditionalFields/handleSubmit`；`styles.css:.step/.field`。
- **测试：**修改 `onboarding.test.js`：保留现有数值/时间/PB 校验，新增错误字段标识、other 条件必填、隐藏字段禁用、步骤焦点和返回后答案保留。

### 4.4 OB-02　拆分连接与画像保存状态（P1）

- **修改：**在浏览器状态中加入 `garminSaved`，token 成功后只重试 `postOnboarding`，避免重复提交 token；`setSaving` 禁用所有会改变提交结果的控件。按钮和状态分别显示「正在连接 Garmin」「Garmin 已连接，正在保存画像」「画像保存失败，请重试」。跳过始终是显式按钮，不因 token 校验失败而自动跳过。
- **文件/函数：**`onboarding.js:finish/handleSubmit/skipWatch/setSaving`；`api.js:saveGarminToken/postOnboarding` 保持契约。
- **测试：**新增 `onboarding-controller.test.js`，以 API fake 覆盖连接失败、画像失败、跳过、重复点击；修改 `onboarding.test.js` 覆盖第 4 步纯校验。

---

## 5. F3：Today 今日执行面板

### 5.1 现状

- `view.js:renderToday` 已包含今日课、`renderCheck`、主选/备选、`renderShoeSelector`、三种执行选择、无计划的「上传计划 / 生成今天」以及最近训练课型编辑。
- `today.js:load` 顺序请求 `getToday` 和 `getBootstrap`；`recommendationFor` 用 `Matrix.recommendForPlan` 计算鞋。
- `choose(choice)` 总是把 `shoeId` 传 `null`，会清掉用户先前明确选择的手动鞋；`chooseShoe` 则保留当前 choice。
- `currentShoeId()` 在没有手动选择时返回推荐第一名，导致下拉框看起来已手动选中推荐鞋，而不是「按推荐」。
- 生成今天后调用 `choose` 会重新 `load()`；无激活计划时 `getToday` 回到 `no_plan`，生成建议从页面消失，但状态却显示已记录。
- 三个选择按钮没有当前选中态；服务端已返回 `planned_type`，视图没有利用它解释「原计划 → 已改为」。
- `today.js` 的 `busy` 能阻止重复请求，但按钮没有一致的禁用和忙碌表现。

### 5.2 目标文字流图

```text
加载 /today
  ├─ 有计划/有今日课
  │    → 今日课 + 检查 + 主选/备选鞋
  │    → 默认「按推荐」，不伪装成手动选择
  │    → 可手动换鞋：保存当前 choice + 明确 shoe_id
  │    → 按计划/改轻松跑/今天休息
  │         → 保存 choice + 保留已有明确 shoe_id
  │         → 重新获取有效今日课与鞋推荐
  │         → 显示选中态；改轻松/休息时说明原计划未改
  ├─ 无计划
  │    → 上传计划 / 生成今天
  │         → 生成后保留 generated_today 面板
  │         → 记录选择时更新本地生成面板，不跳回无计划
  │         → 刷新后仍可再次生成；不宣称生成了完整持久计划
  └─ 休息/力量/交叉
       → 显示「今天不用跑鞋」，隐藏鞋下拉
```

### 5.3 T-01　统一今日课、检查与执行选择状态（P0）

- **修改：**按钮使用 `aria-pressed` 和可见选中样式；未记录时默认「按计划」。若 `session.planned_type` 存在，显示「原计划：间歇」之类的短标签，并把当前有效课型与选择按钮对齐。按钮组下增加一句「只记录今天的执行选择，不修改原计划」。保存期间只禁用该按钮组和鞋下拉，最近训练仍可阅读。
- **文件/函数：**`view.js:sessionHeading/renderTodayActions/renderToday`；`today.js:choose/load/render`；`styles.css:.today__actions/.today__note`。
- **测试：**修改 `today-view.test.js`：默认 planned、`easy/rest` 选中态、`planned_type` 提示、rest 无鞋、保存禁用态；新增 `today-controller.test.js` 覆盖请求期间防重复和失败后选择可重试。

### 5.4 T-02　区分手动换鞋与按推荐（P0）

- **修改：**只有 `payload.choice.shoe_id` 才构成手动选择；无该值时下拉选中「按推荐」。执行选择提交时保留已有明确 `shoe_id`，选择「按推荐」才传 `null`。切换到休息可隐藏鞋 UI，但不无故清空上次明确选择；恢复跑步课时仍可看到该选择。卡片同时显示「当前：手动指定 / 当前：按推荐」，主选/备选仍来自最新有效课型。
- **文件/函数：**`view.js:renderShoeSelector/renderChosenShoe/renderTodayPicks`；`today.js:currentShoeId/choose/chooseShoe`；`api.js:postTodayChoice` 契约不变。
- **测试：**修改 `today-view.test.js` 现有手动换鞋用例，新增无手动选择时空值 selected、改轻松保留鞋、按推荐清除鞋、rest 不显示下拉；`today-controller.test.js` 断言 POST body 不再把已有 shoe_id 无条件写成 null。

### 5.5 T-03　修正「生成今天 → 记录」的当次页面状态（P0）

- **修改：**保存 `generatedBasePayload`。生成模式记录成功后用响应更新 `choice`，在本地从基础生成课计算有效课型并渲染，不调用会返回 `no_plan` 的全量 `load`；上传/同步计划后再以服务端计划为准。该改动只保证当次页面一致，不伪造刷新后的生成计划持久化；刷新后的再次生成维持 T1 兜底定位。
- **取舍：**不把生成建议静默转成完整训练计划，也不新增本地 localStorage 计划。若未来要求刷新后恢复同一条生成建议，再单独立项持久化契约。
- **文件/函数：**`today.js:generate/choose`；新增纯函数可放 `view.js`（如 `effectiveGeneratedToday`，UMD 导出），不在 DOM 事件里隐式修改全局对象。
- **测试：**修改 `today-view.test.js` 覆盖生成课的 planned/easy/rest；新增 `today-controller.test.js` 覆盖生成后记录仍显示 generated_today、不会回到「今天还没有计划」。

### 5.6 T-04　最近训练课型编辑的反馈与防错（P2）

- **修改：**每条活动显示行内保存状态；失败时恢复原选中值并提示重试。当前「未分类」空值会被 `classify` 直接忽略，因此首版把它作为只读当前状态，不提供一个看似可保存却无效的选项；若需「清除手动分类」，另列后端契约，不用空字符串猜测。
- **文件/函数：**`view.js:runTypeOptions/renderRecentActivities`；`today.js:classify`；`api.js:classifyActivity`。
- **测试：**修改 `today-view.test.js` 的 null classification 和 options 用例；`today-controller.test.js` 覆盖失败回滚与重复变更。

---

## 6. F4：Plan 同步、上传、生成、副本与激活

### 6.1 现状

- `plan.js:syncGarmin` 支持 Garmin 计划同步，0 个跑步课时滚动到上传面板；`uploadPlan` 强制文件和隐私勾选，`showDraft` 渲染确认表。
- `plan-view.js:renderDraft` 支持计划字段、按周课程、添加/删除；`readDraftFromTable` 校验并生成 draft。失败时 `confirmDraft` 只有一条通用错误，移动端草稿表最小宽度 760px。
- 确认保存后 `confirmDraft` 设置新 `state.plan`，但没有同步更新 `currentPlanId` 和计划列表；当前卡片与「我的计划」可能短暂互相矛盾。
- `renderWeek` 只显示推算的一周，没有周切换；列表中的非当前计划只能「切换到此计划」，不能先查看。
- `copyPlan` 已把复制结果显示为「副本（待激活）」，后端当前 `copy_plan` 也写入 `completed_activity_id=NULL`。前端需要把这个语义固定到视图和测试，不能从原计划继承完成标记。
- T2 后端 `6369655` 已提供 `POST /api/plans/generate/week`，返回 `{draft, meta}`；`draft.weeks[0].sessions` 为今天起连续 7 天，`meta` 已核实包含 `basis`、`baseline_weekly_km`、`target_weekly_km`、`run_days` 和 `source='generated_week'`。
- T3 后端 `2813739` 已提供 `POST /api/plans/generate/race`，同样返回 `{draft, meta}`。`draft` 包含 `plan_name`、`start_date`（本周一）、`race_date` 和 4–16 个 `weeks`；每周包含 `week_index`、`focus`、`sessions`，`focus` 已带阶段/比赛周与约周量。`meta` 包含 `source='generated_race'`、`basis`、`baseline_weekly_km`、`peak_weekly_km`、`weeks`、`warnings`。
- T3 比赛超过 16 周时只返回前 16 个训练周，不错误加入减量期、比赛周或 race 课；无实测基线、目标激进和截断说明都在 `meta.warnings` 中。缺少比赛目标、比赛日期已过、不足 4 周或跑量数据不足通过 422 `detail` 报错。
- 当前前端 `api.js` 尚无 `generateWeekPlan`，`confirmPlan(draft, uploadId)` 也只会在 `upload/manual` 间选择 source；`plan.html` 仍仅用一段文字提到后续生成能力。因此两个生成入口都需要新增调用封装，并在确认时分别显式携带 `generated_week`/`generated_race`，不需要改后端响应形状。

### 6.2 目标文字流图

```text
进入 /plan
  → 当前计划 + 当前周检查 + 计划列表
  → 可切换周查看，不改变激活计划

Garmin 分支
  → 同步中，禁用同步按钮
  ├─ 有跑步课 → 刷新当前计划/列表 → 显示同步摘要
  ├─ 只有力量或 0 跑步课 → 显示原因 → 引导上传，不伪造跑步计划
  └─ 失败 → 保留原计划，显示重试

上传/手动分支
  → 选图片或 PDF（或手动填表）
  → 上传前必须勾选隐私说明
  → 解析中，文件和隐私状态保留
  ├─ 解析失败 → 原因 + 重试 + 手动填表
  └─ 解析成功 → 可编辑确认表
       → 添加/删除/修改，定位字段错误
       ├─ 取消：有改动先确认，计划不变
       └─ 「保存并启用」：与当前自动激活行为一致
            → 重新加载当前计划、检查和列表
            → 当前标记、列表和今日页使用同一新计划

只读计划分支
  → 复制为可编辑计划
  → 显示「待激活副本」，课程不显示原计划完成关联
  → 可编辑副本，当前计划仍是原计划
  → 激活副本后才成为当前计划

计划列表
  → 「查看」只预览；「激活」才切换当前计划

T2「生成 7 天」
  → 点击生成，两个生成按钮共享忙碌态，当前计划与已有草稿保持不变
  → POST /api/plans/generate/week
      ├─ 422 数据不足 → 显示 detail，提供同步 Garmin/查看画像入口，可重试
      ├─ 其他失败 → 显示安全错误，可重试，不出现空草稿
      └─ 成功 {draft, meta}
           → draftSource=generated_week，uploadId=null
           → 显示基线来源、基线周量、目标周量和跑日数
           → draft 直接复用现有可编辑确认表，无需隐私勾选
           → 取消：当前计划不变
           → 「保存并启用」：POST /api/plans
                body={draft, upload_id:null, source:'generated_week'}
                → 刷新当前计划/检查/列表，Today 使用新计划

T3「生成比赛周期」
  → 点击生成，与 T2 共用忙碌态，当前计划与已有草稿保持不变
  → POST /api/plans/generate/race
      ├─ 422 → 显示 detail（无比赛目标/日期已过/不足 4 周/数据不足）
      │        提供同步 Garmin/查看画像入口，可重试
      ├─ 其他失败 → 显示安全错误，可重试，保留当前计划和已有草稿
      └─ 成功 {draft, meta}
           → draftSource=generated_race，uploadId=null
           → 显示基线来源、基线周量、峰值周量、周数及全部 warnings
           → warnings 可见但不阻断编辑或确认
           → 4–16 周草稿按周折叠，复用同一套可编辑确认表，无需隐私勾选
           → 取消：当前计划不变
           → 「保存并启用」：POST /api/plans
                body={draft, upload_id:null, source:'generated_race'}
                → 服务端确认并 active 后刷新当前计划/检查/列表，Today 使用新计划
```

### 6.3 P-01　补齐计划来源、周导航与 T2/T3 生成（P1）

- **来源与周导航：**把同步、生成和上传称为「添加/更新计划来源」，保留 Garmin 优先但不阻塞上传或生成。`renderWeek` 接受 `selectedWeek`，按计划已有 `sessions` 生成上一周/下一周或周下拉；提供「返回当前周」。周切换只改预览周，不调用 activate。
- **T2 调用：**`plan.html` 增加可用的 `#generate-week` 按钮；`api.js` 新增 `generateWeekPlan()`，以 POST 调用 `/api/plans/generate/week`。`plan.js` 新增 `generateWeek()`，成功后设置 `state.draft=result.draft`、`state.draftMeta=result.meta`、`state.draftSource='generated_week'`、`state.uploadId=null`，再调用现有 `showDraft`。
- **T3 调用：**`plan.html` 增加可用的 `#generate-race` 按钮；`api.js` 新增 `generateRacePlan()`，以 POST 调用 `/api/plans/generate/race`。`plan.js` 新增 `generateRace()`，成功后设置相同的草稿状态，但 `draftSource='generated_race'`，再复用 `showDraft`。前端不复制周期划分、周量、长距离或配速生成规则。
- **并发与草稿替换：**两个生成按钮共享 `state.busy`，任一生成请求期间两个入口都禁用，防止并发响应争写 `state.draft/draftMeta/draftSource`。已有 dirty 草稿时先确认是否替换，取消替换则不发请求；请求期间保留原草稿，只有成功响应才替换。失败时清除忙碌态，保留当前计划和已有草稿；没有已有草稿时不得打开空草稿。
- **生成说明：**在确认表顶部由 `renderGenerationMeta` 渲染真实 meta，不重新计算规则。T2 的 `basis='recent_28d'` 显示「最近 28 天实测周均 {baseline_weekly_km} km，目标 {target_weekly_km} km（+10%）」；`basis='self_reported'` 显示「按自报周跑量 {baseline_weekly_km} km，目标 {target_weekly_km} km（不加量）」；另显示「7 天共 {run_days} 个跑日」。T3 按同一 basis 映射基线来源，并显示基线周量、峰值周量和实际返回周数；`warnings` 数组逐项转义显示，不能只取第一项，也不因 warning 禁止确认。数值先经有限数校验，缺失时隐藏对应行，不显示 NaN/undefined。
- **422 与恢复：**T2/T3 都保留后端 `detail`，提供「去鞋柜同步 Garmin」和「去我的查看画像」两个真实入口。T3 还可依据 detail 显示「先在档案中设置比赛目标」等后端已有说明，但当前没有画像编辑能力，因此不写「马上去修改周跑量/比赛日期」的假动作；如需补数或编辑目标，另立画像编辑任务。
- **确认契约：**`api.js:confirmPlan` 扩展为 `confirmPlan(draft, uploadId, source)`，第三个参数可选；缺省仍按 `uploadId ? 'upload' : 'manual'`，T2/T3 分别显式传 `'generated_week'`/`'generated_race'`，`upload_id` 均为 null。上传/手动既有调用保持兼容。只有服务端确认并返回 active 后才统一刷新 `plan/currentPlanId/plans/check`，Today 随后读取新当前计划；前端不得先改 `currentPlanId` 再补请求。
- **文件/函数：**`plan.html` 来源工具区；`api.js:generateWeekPlan/generateRacePlan/confirmPlan`；`plan.js` state、`generateWeek/generateRace/showDraft/hideDraft/confirmDraft/syncGarmin/renderPlan` 与周事件；`plan-view.js:weekIndexes/weekSessions/renderWeek/renderDraft`，新增 `renderGenerationMeta`；`styles.css:.plan__week/.plan-tools/.draft__hint`。
- **测试：**修改 `plan-view.test.js`：周列表、空周、返回当前周、T2 两种 basis、T3 基线/峰值/周数、全部 warnings、非法 meta 不渲染；新增或扩充 `api.test.js`，断言 generate/week 与 generate/race 的方法、两类 generated confirm body 及 upload/manual 向后兼容；新增 `plan-html.test.js` 断言两个生成入口均可用；新增 `plan-controller.test.js` 覆盖成功、422、其他失败、warnings 不阻断、取消、dirty 替换确认、两个入口防并发和 `draftSource/draftMeta` 清理。

### 6.4 P-02　让上传与 T2/T3 生成草稿在移动端可纠错（P0）

- **修改：**上传按钮文案保持「解析并生成确认表」；生成按钮分别为「生成 7 天」「生成比赛周期」。上传/手动、T2、T3 草稿的确认按钮均为「保存并启用」，与当前 `create_plan` 后自动激活的事实一致。文件选择后先校验扩展名/MIME 和 ≤10MB；PDF 页数仍由服务端校验，不为前端页数检查引入库。
- **共用与隔离：**`showDraft` 同时服务 upload/manual/generated_week/generated_race，但 `draftSource` 必须在整个编辑周期保持，不能被通用的 `hideDraft` 提前清空后才读取。两类生成草稿只显示各自 meta，不显示文件、上传记录或隐私勾选；上传草稿不要求 `draftMeta`。保存成功后统一回到中立草稿状态，取消和失败也不能把 source 错留给下一种草稿。
- **草稿编辑：**桌面保留表格；窄屏通过 CSS 将同一 `<tr data-session>` 转为课程卡片，每个 `<td>` 增加 `data-label`，不复制第二套 `[data-field]`，确保 `readDraftFromTable` 仍只读一份数据。保留全部字段、添加和删除；删除有内容的行需要确认。
- **T3 长草稿：**4–16 周使用原生 `<details>` 按周折叠，`<summary>` 显示 `week_index` 与后端 `focus`；默认展开第一周和实际包含 `type='race'` 课程的比赛周。超过 16 周的截断草稿没有比赛周，不得假定最后一周是比赛周。所有周仍保留在同一 DOM，`readDraftFromTable` 必须读取折叠周课程，不能只序列化展开周。`showDraft` 保留后端 `draft.weeks` 的 `week_index/focus/sessions`；`focus` 仅作展示信息，确认 payload 沿用现有 draft 契约，不要求额外提交 focus。
- **校验：**新增结构化校验结果（错误字段、周次、行号），`readDraftFromTable` 可继续作为兼容包装；错误摘要定位到对应输入，定位折叠周时先展开对应 `<details>` 再聚焦字段，空计划、非法日期、负数、未知课型分别说明。跟踪 dirty，取消草稿、生成新草稿或离开时有改动先确认；解析失败保留文件和勾选，保存成功后统一清空草稿、文件、consent、source 和 meta。
- **文件/函数：**`plan.html` 文件/consent；`plan.js:chosenFile/updateUploadButton/uploadPlan/showDraft/hideDraft/confirmDraft/cancelDraft/bindDraft`；`plan-view.js:renderSessionRow/renderDraftWeek/renderDraft/readDraftSession/readDraftFromTable`；`styles.css:.draft-table-wrap/.draft-table/.draft-row/.draft-week`。
- **测试：**大幅扩充 `plan-view.test.js`：现有合法 draft payload 不变，逐字段错误、空行、dirty 取消、`data-label`、单套 data-field、添加/删除；T3 覆盖 `focus` 展示、首周/实际比赛周默认展开、截断草稿无比赛周、折叠周仍进入 payload、字段错误展开对应周；新增 `plan-controller.test.js` 覆盖 consent 门槛、文件错误、解析失败保留输入、保存成功清理和防重复提交。

### 6.5 P-03　建立「当前 / 预览 / 待激活副本」状态机（P0）

- **修改：**状态拆为 `currentPlanId`、`viewedPlanId`、`pendingCopyId`。`renderWeek` 的标题据此显示「当前计划」「预览计划（未激活）」或「待激活副本」；列表每项提供「查看」，非当前 active 项另提供「激活」。激活前用计划名说明「今天将改用此计划」，成功后统一刷新；查看和取消预览绝不发激活请求。
- **复制：**副本只使用 `API.copyPlan` 返回的新 plan 和 sessions；`sessionState` 对副本没有 `completed_activity_id` 时显示「未完成」，不得读取原计划对象补全。复制后 `currentPlanId` 保持原值，副本可编辑，激活按钮只指向副本。
- **保存：**上传/手动/T2/T3 确认成功后调用统一刷新或原子更新 `plan/currentPlanId/plans/check`，消除新当前卡片与旧列表标记并存。`loadPlans` 失败显示「计划列表加载失败，重试」，不能显示「还没有保存的计划」。
- **文件/函数：**`plan.js` state、`renderPlan/load/loadPlans/copyPlan/activatePlan/confirmDraft`；`plan-view.js:sessionState/renderWeek/renderPlanList`；`api.js:getActivePlan/getPlans/copyPlan/activatePlan/confirmPlan` 契约不变。
- **测试：**修改 `plan-view.test.js` 的 pending/copy/list/sessionState 用例：原计划已完成而副本显示未完成、查看不等于当前、当前标记唯一；新增 `plan-controller.test.js` 覆盖复制后原 current 不变、激活后 current 更新、上传与两类生成确认后列表刷新、列表失败可重试。

### 6.6 后端边界

本方案不要求新端点。需要实施者遵守现有契约事实：

- `POST /api/plans` 当前会保存并设为当前计划，所以按钮必须写「保存并启用」。若产品改为「仅保存」，那是独立 API/产品变更，不在本期暗中改变。
- 副本的干净完成状态应由 API 数据持续保证；前端不能靠 CSS 隐藏「已完成」来掩盖后续重新关联问题。若 `copy` 后的后续 GET 又出现原完成关联，应另开后端缺陷，不在本前端方案中改匹配算法。
- T2 直接使用 `POST /api/plans/generate/week` 的现有 `{draft, meta}`；`meta.basis` 只按 `recent_28d/self_reported` 映射说明，前端不复制 +10%、跑日或强度规则。
- T3 直接使用 `POST /api/plans/generate/race` 的现有 `{draft, meta}`；展示实际周数、阶段 `focus` 和全部 `meta.warnings`，前端不重新推导 4–16 周、周期阶段、周量、长距离、配速或 warning 规则。
- T2/T3 确认分别使用 `POST /api/plans` 的 `source='generated_week'`/`source='generated_race'`、`upload_id=null`，服务端确认后才 active；前端不得先改 `currentPlanId` 再补请求。
- T3 `draft.start_date` 是本周一，前端不得擅自改为今天或裁掉本周一前的课次；确认后的历史活动关联由服务端现有机制处理，前端刷新后展示真实结果。T3.1 自动微调不在本期，不新增完成情况触发的重新生成或隐式改计划。

---

## 7. F5：Shoes 矩阵、轮换与鞋柜维护

### 7.1 现状

- `shoes.js:render` 依次执行 `Adapter.toEngineShoes`、`Matrix.buildMatrix`、`View.renderMatrix/renderShoes/renderUnassigned`，`renderRecommendation` 按 `state.role` 调 `recommendForSession`。
- `matrix.js:buildMatrix` 已输出 `redundancy`；`view.js:renderMatrix` 已显示「轮换提示」，并列出同一首选鞋承担的多个角色。
- tabs 目前只有 `.is-active`，没有 `role="tab"`、`aria-selected`、键盘方向键和 tabpanel 关系；推荐列表没有主选/备选的明确层级。
- 鞋缺口文案提到「补一双/放宽课型」，但当前页面没有这些直接功能；有待归属活动但没有可用 active 鞋时，下拉为空且按钮无反馈。
- `syncGarmin` 先设置同步摘要再 `await load()`，`load` 又用「已加载……」覆盖摘要；部分失败也先标为 ok。
- 寿命和退役保存都通过全量 `load`，没有行内 busy；退役无确认。

### 7.2 目标文字流图

```text
加载 /shoes
  → bootstrap
  → API 鞋 → Adapter → Engine 鞋 → Matrix
  → 鞋盒矩阵 + 轮换提示 + 角色推荐 + 鞋柜 + 待归属

轮换提示
  → 某鞋是多个角色首选
  → 显示角色名称与集中磨损说明
  → 用户可点对应角色 tab 查看主选/备选/排除原因

角色 tabs
  → 点击或左右方向键
  → aria-selected/焦点/推荐内容同步
  → 只切换推荐，不重算或修改鞋数据

鞋柜
  → 修改寿命 → 行内校验/保存 → 更新寿命条与剩余里程
  → 退役：先确认 → 保存 → 不再出现在推荐和归属下拉
  → 启用：直接恢复 active

待归属
  → 选 active 鞋 → 归属 → 行内成功后刷新数据
  → 无 active 鞋：禁用归属并说明先同步/启用鞋
```

### 7.3 S-01　让矩阵和轮换提示可理解、可行动（P1）

- **修改：**保留 `buildMatrix` 的输出结构，不改推荐算法。轮换提示使用 `<aside>` 和真实小标题；每条列出鞋名、首选角色和「查看角色」动作，动作只切换 tab 并滚动到推荐区。角色推荐复用 Today 的「主选 / 备选」标签，排除原因仍在 `<details>`。缺口文案改成真实动作「同步 Garmin 装备」或「查看其他角色」，不承诺手动加鞋/编辑课型。
- **tabs：**静态按钮补 `role="tab"`、id、`aria-controls`、`aria-selected` 和 roving tabindex；推荐容器为 `tabpanel`，支持左右键、Home、End，点击行为不变。
- **文件/函数：**`matrix.js:buildMatrix` 保持；`view.js:renderMatrix/renderRecommendation`；`shoes.js:render/renderRecommendation` 与 tab 键盘事件；`shoes.html:#role-tabs/#recommendation`；`styles.css:.matrix__redundancy/.tabs/.tab`。
- **测试：**保留并扩充 `matrix.test.js` 的 redundancy 算法用例；修改 `view.test.js` 的轮换提示、缺口、推荐层级断言；新增 `shoes.test.js` 覆盖 tab 选中、键盘和「查看角色」。

### 7.4 S-02　保留操作结果，修正鞋柜与归属边界（P1）

- **修改：**`load` 接受是否播报的选项；同步、归属、寿命、退役操作在刷新完成后最后写入各自结果，不被「已加载」覆盖。同步有部分 errors 时使用 warning 而不是纯成功。每双鞋有行内 busy/error，寿命输入保留到成功；退役需确认、启用不需要。归属期间禁用该活动控件，成功结果可显示「已归属为 ××」。
- **空 active 鞋：**有待归属活动但无可归属鞋时，显示说明和「同步 Garmin」动作，归属按钮 disabled；空待归属仍显示「最近没有待归属的跑步」。
- **文件/函数：**`shoes.js:load/syncGarmin/assign/patchShoe`；`view.js:renderShoes/renderUnassigned/lifeBar`；`shoe-adapter.js:toEngineShoe` 仅在确实需要展示字段时扩展，不改匹配偏好。
- **测试：**修改 `view.test.js` 的寿命、退役鞋过滤、空 active 鞋、归属 disabled、进度条 `aria-valuetext`；新增 `shoes.test.js` 覆盖同步摘要不被覆盖、部分失败 warning、寿命校验、退役确认和归属防重复。

---

## 8. F6：Profile 画像、连接与数据管理

### 8.1 现状

- `profile.js:renderProfile` 显示三问答案、强项、待提高、置信度、证据、确认/否定和恢复；`settings.js:renderSettings` 显示配速、Garmin token、导出和删除。
- `profile.js:load` 在分析请求失败时把 `state.analysis=null`，最终与真正无结论使用相同空文案。
- `api.js:getConnections` 已存在但 profile 未使用，因此无法可靠展示已连接、已断开和 last sync；保存 token/断开后只更新一条文字。
- 画像结论按钮没有明确已确认状态；导出、删除、连接操作没有统一 busy。
- 删除账号已有原生 confirm 和不可恢复说明，这是应保留的底线。

### 8.2 目标文字流图

```text
加载 /profile
  ├─ 画像 profile 成功 → 显示三问答案
  ├─ 分析 analysis 成功 → 强项/待提高/证据/置信度
  │    └─ 失败 → 分析区错误 + 重试，三问和连接仍可用
  └─ 连接 connections 成功 → Garmin 状态/上次同步
       └─ 失败 → 连接状态未知 + 重试，不谎称已断开

画像结论
  → 确认/否定 → 行内 busy → 使用 PATCH 返回结果刷新 → 显示当前状态
  → 已否定结论可恢复

Garmin
  → 未连接：粘贴 token → 保存 → 清空输入 → 重新获取连接状态
  → 已连接：显示状态，提供替换 token 和断开
  → 断开需确认，活动和鞋保留

数据
  → 导出：busy → 下载 JSON → 成功/失败反馈
  → 删除账号：说明范围 → 二次确认 → busy → 成功去 /login，失败留在本页
```

### 8.3 PR-01　区分画像空态、错误态和反馈状态（P1）

- **修改：**state 增加 `analysisLoading/analysisError/overridesBusyKey`；分析失败显示独立错误和重试。`renderFinding` 根据返回的 overrides 显示「已确认/已否定」，操作按钮增加 `aria-pressed` 或明确状态文本；单条保存期间只禁用该条按钮，失败保留原结论。
- **文件/函数：**`profile.js` state、`load/render/overrideFinding`；`profile.js:renderFinding/renderFindings/renderOverrides/renderProfile`；`styles.css:.profile__finding/.profile__empty`。
- **测试：**修改 `profile-view.test.js`：真正空数组、分析错误、单条 busy、已确认/已否定/恢复、HTML escaping；新增 `profile-controller.test.js` 覆盖分析失败不影响 profile、PATCH 失败可重试。

### 8.4 PR-02　让 Garmin 连接与数据操作可见、可恢复（P1）

- **修改：**加载时并行获取 profile、analysis、connections，各自独立降级。`settings.renderSettings(profile, connections)` 显示「已连接 / 未连接 / 状态未知 / 上次同步」；不展示已保存 token。已连接时 token 输入放入「替换连接」的 `<details>`，保存/断开后重新拉 connections。
- **数据：**导出按钮显示「正在打包…」并禁用，失败使用安全默认文案；删除账号使用二次确认，确认文案列出活动、鞋、画像、计划和连接，请求期间防重复，失败留在原页且不清空其他状态。
- **文件/函数：**`settings.js:renderSettings`；`profile.js:load/saveGarminToken/disconnectGarmin/exportData/deleteAccount`；`api.js:getConnections/saveGarminToken/deleteGarmin/exportData/deleteAccount` 契约不变；`profile.html` 只保留宿主和导航。
- **测试：**修改 `settings.test.js`、`profile-view.test.js` 覆盖连接各态、无 token 回显、危险操作；新增 `profile-controller.test.js` 覆盖保存后刷新、断开确认、导出失败、删除防重复。

---

## 9. 空态、加载态、错误态清单

| 页面/区域 | 空态 | 加载/保存态 | 错误态与恢复 |
|---|---|---|---|
| 登录 | 不适用 | 「正在发送…」，submit disabled | 邮箱/邀请输入保留策略一致，显示「发送失败，请重试」；无效链接继续解释重新发送 |
| Onboarding | 不适用；隐藏表单在 getMe 期间显示明确加载 | 当前步骤保存动词；全表单防重复 | 校验定位字段；连接失败可重试或跳过；画像失败保留三问和连接阶段 |
| Today 今日课 | 无计划：上传计划/生成今天；有计划的休息日显示休息，不当空态 | 初始 `aria-busy`；生成、记录分别显示动词 | getToday 失败显示整区重试；getBootstrap 失败仍显示今日课，鞋区显示「推荐暂不可用」 |
| Today 鞋 | 无跑鞋课显示「今天不用跑鞋」；有角色无匹配显示真实缺口 | 换鞋时禁用下拉和选择组 | 保留之前选择，失败可重试；不显示 NaN/undefined |
| Today 最近训练 | 「最近还没有跑步记录」 | 单活动保存中 | 单活动失败回滚选择，不影响今日课 |
| Plan 当前计划 | 无计划时直接给同步/生成/上传/手动填表入口 | 当前计划、检查、列表分别加载 | 当前计划失败与列表失败分开；检查失败只显示「本周检查暂不可用，重试」 |
| Plan 列表 | 真空数组才显示「还没有保存的计划」 | 激活/复制中禁用对应动作 | 请求失败显示错误，不伪装空列表；原 current 不变 |
| Plan 上传/生成/草稿 | 手动填表从一周空草稿开始；T2/T3 数据不足不是空计划，截断或目标激进 warning 也不是错误 | 解析、生成、保存分别显示；两个生成入口共享忙碌态并防重复 | 文件、隐私、T2/T3 422、解析、字段、保存错误分级；当前计划和已有草稿不丢，可重试/取消；生成错误显示可执行的同步/查看画像入口 |
| Shoes 矩阵 | 无鞋时六个角色可显示缺口，但整体以中性空鞋柜说明为主 | 矩阵局部 skeleton 或简短加载，不用假推荐填充 | 矩阵计算异常显示重试/数据问题，不显示全红色系统错误 |
| Shoes 鞋柜 | 「还没有鞋。先同步 Garmin 装备」 | 单行保存/退役中 | 单行错误，保留输入；同步部分失败为 warning |
| Shoes 待归属 | 无活动与无 active 鞋是两种不同空态 | 单活动归属中 | 无 active 鞋禁用并解释；请求失败可重试 |
| Profile 画像分析 | 真空结论才显示「还没有足够数据」等 | 分析区独立加载，单条反馈 busy | 分析失败不写成无短板；重试不影响三问答案 |
| Profile 连接/数据 | 未连接显示粘贴入口；连接状态未知不是未连接 | 保存/断开/导出/删除各有 busy | 安全错误文案；token 不回显；删除失败留在本页 |

加载骨架不是硬性视觉要求；首版可以用固定最小高度 + `aria-busy` 的简短文本，避免为了 skeleton 引入大量模板。所有错误恢复都复用同一数据加载函数，不复制另一套渲染路径。

---

## 10. 移动端与可访问性规范

### 10.1 移动端

- 维持 `.page` 最大宽度和固定底部导航；所有主页面底部保留至少 `84px + safe-area`，草稿保存按钮不能被 nav 遮挡。
- 主要按钮、输入、select、tab、summary 的可点击区域至少 44×44 CSS px；小按钮的视觉可小，但点击区域要补足。
- 计划只读表和草稿表在 ≤640px 转为单列课程卡，使用同一 DOM 和 `data-label`；更宽屏恢复表格。横滚只作为极少数宽内容的兜底，不作为主要编辑方式。
- T3 长周期草稿按周使用原生 `<details>`，折叠状态不影响数据读取；第一周和实际比赛周默认展开，字段报错时自动展开目标周。周标题和 warnings 保持完整文本，不用横向滚动或截断隐藏关键信息。
- Today 三个执行选择可换行，但当前选中态不能只靠颜色；主按钮不挤成三个等宽小字。
- 底部 tab 横向不滚动；角色 tabs 可以横向滚动，并提供可见焦点和选中项 `scrollIntoView({block:'nearest', inline:'nearest'})`。
- 所有 `scrollIntoView` 和滚动动画尊重 reduced motion；安全区继续使用 `env(safe-area-inset-*)`。

### 10.2 可访问性

- 每页一个明确 `<h1>`；卡片标题按层级使用 h2/h3，不用纯样式代替标题。
- 所有 input/select/textarea 有持久 label；错误通过 `aria-describedby` 关联，设置 `aria-invalid` 后要在修正时移除。
- 执行选择用 `aria-pressed`；tabs 按 WAI-ARIA tab 模式实现；底部当前页继续 `aria-current="page"`。
- 寿命条保留 `role="progressbar"`，增加包含已用百分比的 `aria-valuetext`，旁边有文本里程，不能只看颜色。
- 成功信息用 polite status；提交失败的错误摘要可用 alert，但避免每次按键都播报。
- 打开草稿/编辑行后移动焦点，保存或取消后焦点回到触发按钮；若触发按钮已因重绘消失，回到最近稳定标题。
- T2/T3 生成时的忙碌状态、422 恢复入口和全部 warnings 都必须是文本，不只靠 spinner 或颜色；两个生成按钮的禁用状态要有可理解的加载文案。长草稿使用原生 `<summary>` 提供键盘展开/收起，错误定位展开目标周后移动焦点；任何功能说明不能只放在 hover、title 或颜色中。
- 保持现有文本与背景对比设计要求，实施时用自动化或人工对比检查确认普通文本至少 4.5:1、大文本至少 3:1；不凭目测宣称通过。
- token textarea 使用 `autocomplete="off"`、`spellcheck="false"`，保存后清空；界面和测试日志都不得打印真实 token。

---

## 11. 按优先级的实施清单

优先级含义：P0 先修核心数据/状态一致性和主流程；P1 完成可理解、可恢复、可访问的 T1 体验；P2 在核心稳定后去重和补细节。每项都应先写失败测试，再实现；渲染层继续使用字符串断言，控制器测试可使用 `node:vm` + 最小 fake，不新增依赖。

| 顺序 | 项目 | 涉及文件/函数 | 需新增或修改的测试 | 取舍理由 |
|---|---|---|---|---|
| 1 | **P0 / T-02** 手动鞋与按推荐一致 | `view.js:renderShoeSelector/renderChosenShoe`；`today.js:currentShoeId/choose/chooseShoe` | `today-view.test.js`；新增 `today-controller.test.js` | 直接避免用户选择被后续记录清掉；API 不变 |
| 2 | **P0 / T-01** 今日选择状态与原计划说明 | `view.js:renderTodayActions/renderToday`；`today.js:choose/render`；`styles.css` | `today-view.test.js`；`today-controller.test.js` | 让用户知道记录了什么；不改引擎 |
| 3 | **P0 / T-03** 生成今天后的当次状态 | `today.js:generate/choose`；`view.js` 纯函数 | `today-view.test.js`；`today-controller.test.js` | 避免成功后回到无计划；不扩大到生成计划持久化 |
| 4 | **P0 / P-03** 当前/预览/副本状态机 | `plan.js` state 与 `renderPlan/copyPlan/activatePlan/confirmDraft`；`plan-view.js:sessionState/renderWeek/renderPlanList` | `plan-view.test.js`；新增 `plan-controller.test.js` | 计划是 T1 主线，先保证当前计划唯一、副本干净、列表一致 |
| 5 | **P0 / P-02** 上传/T2/T3 草稿移动编辑与校验 | `plan.js:uploadPlan/showDraft/confirmDraft/cancelDraft/bindDraft`；`plan-view.js:renderDraft/readDraftFromTable`；`styles.css` | `plan-view.test.js`；`plan-controller.test.js`；新增 `plan-html.test.js` | 三类确认入口共用纠错和确认，但隔离 source、meta 与隐私状态；长周期按周折叠且单 DOM 避免双份数据 |
| 6 | **P1 / OB-02** 连接与画像分阶段保存 | `onboarding.js:finish/handleSubmit/skipWatch/setSaving` | 新增 `onboarding-controller.test.js`；`onboarding.test.js` | 新用户首流程不能被阶段不明阻断；API 不变 |
| 7 | **P1 / OB-01** 三问字段错误与焦点 | `onboarding.html`；`onboarding.js:validateStep/showStep/updateConditionalFields` | `onboarding.test.js` | 复用现有校验，主要改呈现和焦点 |
| 8 | **P1 / P-01** 来源、周切换与 T2/T3 生成 | `plan.html`；`api.js:generateWeekPlan/generateRacePlan/confirmPlan`；`plan.js:generateWeek/generateRace/showDraft/confirmDraft`；`plan-view.js:renderWeek/renderGenerationMeta` | `plan-view.test.js`；`api.test.js`；`plan-html.test.js`；`plan-controller.test.js` | 直接复用两个 `{draft, meta}` 与现有确认链路，无须改后端；共享忙碌态并保留 warnings |
| 9 | **P1 / G-01** 分区错误与友好反馈 | `api.js:request/uploadPlan`；各页 `load`；`plan.js:loadPlans`；`profile.js:load` | 新增 `api.test.js`；各 view/controller 测试 | 防止错误伪装空态，是其他恢复交互的基础 |
| 10 | **P1 / S-01** 轮换提示与角色 tabs | `view.js:renderMatrix/renderRecommendation`；`shoes.js` tabs；`shoes.html`；`styles.css` | `matrix.test.js` 保持；`view.test.js`；新增 `shoes.test.js` | 复用已存在 redundancy，不重写算法 |
| 11 | **P1 / S-02** 同步、寿命、退役和归属反馈 | `shoes.js:load/syncGarmin/assign/patchShoe`；`view.js:renderShoes/renderUnassigned` | `view.test.js`；`shoes.test.js` | 修复结果被覆盖和空下拉死路；API 不变 |
| 12 | **P1 / PR-01** 画像错误与反馈状态 | `profile.js:load/renderFinding/renderOverrides/overrideFinding` | `profile-view.test.js`；新增 `profile-controller.test.js` | 消除「失败=无短板」的误导 |
| 13 | **P1 / PR-02** 连接状态、导出与删除 | `settings.js:renderSettings`；`profile.js` 连接/数据函数；`api.js:getConnections` | `settings.test.js`；`profile-view.test.js`；`profile-controller.test.js` | 使用已有 connections API，不新增后端 |
| 14 | **P1 / G-02** 全局焦点、tabs、动态播报与 reduced motion | 各页面交互函数；`nav.js`；`styles.css` | `onboarding.test.js`、`plan-view.test.js`、`nav.test.js`、`view.test.js` 及各 controller 测试 | 随各功能同步落地，避免最后另起大改造 |
| 15 | **P2 / G-03** 设置只留在我的 | `shoes.html/shoes.js`；`settings.js`；`profile.js`；`styles.css` | `settings.test.js`、`profile-view.test.js`、`shoes.test.js` | 去重有价值，但不应阻塞 P0 主流程 |
| 16 | **P2 / AUTH-01** 路由分流和登录反馈 | `login.js`；`shoes.js:boot`；其他 boot 对齐 | 新增 `login.test.js`；`shoes.test.js`；`nav.test.js` | 改动小，但与并发中的页面状态调整分开更安全 |
| 17 | **P2 / T-04** 最近训练编辑细节 | `view.js:runTypeOptions/renderRecentActivities`；`today.js:classify` | `today-view.test.js`；`today-controller.test.js` | 不阻塞今日主流程；清除分类需要契约时另立项 |

### 11.1 推荐实施批次

1. **批次 A（P0）：**T-01/T-02/T-03 → P-03 → P-02。每批保持现有后端 API，先稳定「今天」和「计划」。
2. **批次 B（P1 首流程）：**OB-01/OB-02 → G-01/G-02 的通用部分。
3. **批次 C（P1 辅助页）：**P-01 → S-01/S-02 → PR-01/PR-02。
4. **批次 D（P2）：**G-03 → AUTH-01 → T-04，最后做跨页回归。

后续实际实施若改动 ≥2 文件，按任务书使用隔离 worktree；不要与当前未提交改动混写，也不要使用 `git add .`。

---

## 12. 测试与验收策略

### 12.1 自动化

实现阶段统一运行：

```bash
node --test product/web/test/*.test.js
```

测试分层：

- **纯函数：**onboarding 校验/profile 构造、matrix 映射和 redundancy 继续直接 `require`。
- **HTML 字符串：**view/plan-view/profile/settings/nav 继续断言真实类名、文案、ARIA、selected/disabled/hidden、 escaping。
- **控制器：**只对异步状态回归新增 `node:vm` + 最小 DOM/API fake；不引入 jsdom、 jest 或浏览器测试依赖。
- **静态 HTML：**仅对文件 accept、T2/T3 两个可用生成按钮与脚本等不能由 UMD render 覆盖的内容增加模板测试；断言初始 HTML 不含 disabled 生成入口，请求期间再由控制器禁用。

### 12.2 六流手工验收

- **F1：**未登录、需 onboarding、已完成 onboarding 三种身份访问 `/`、`/today`、`/shoes` 都落到正确页面；登录发送失败可重试。
- **F2：**三问校验、返回保留答案、other 条件必填、Garmin 成功/失败、画像保存失败、显式跳过全部符合 F2 流图。
- **F3：**主选/备选正确；手动鞋在改轻松后仍保留；按推荐可恢复；rest 无鞋；生成今天后记录不跳回无计划；重复点击只发一次请求。
- **F4：**Garmin 0 跑步课能去上传；未勾隐私不能上传。T2 两种 basis 都显示真实 meta，422 可恢复，确认 body 为 `source='generated_week'` 且 `upload_id=null`。T3 显示基线、峰值、周数、阶段 `focus` 和全部 warnings；warning 可继续确认，无比赛目标/日期已过/不足 4 周/数据不足均展示 detail；正常比赛周默认展开，超过 16 周截断时不伪造比赛周，折叠周仍完整保存；确认 body 为 `source='generated_race'` 且 `upload_id=null`。两个生成入口防并发，dirty 草稿替换需确认，失败不丢当前计划或已有草稿，保存后 Today 生效。所有草稿可增删改和定位错误；确认后当前与列表一致；查看不激活；副本无原完成关联；激活后 Today 改用它。
- **F5：**轮换提示来自真实 redundancy；tabs 鼠标/键盘均可；退役鞋不推荐也不可归属；无 active 鞋有解释；同步摘要不会被覆盖。
- **F6：**分析失败与空结论不同；确认/否定/恢复有状态；连接保存/断开后刷新；导出失败可重试；删除确认且防重复。

### 12.3 移动与可访问性抽查

至少检查 320px、390px、768px 三档宽度：无横向页面溢出、草稿字段可编辑、底部 nav 不遮按钮；只用键盘完成 onboarding、Today 记录、上传草稿、T3 按周展开/收起和 tabs；用读屏抽查步骤标题、周 `focus`、warnings、错误摘要、保存结果和当前计划状态。

---

## 13. 需要产品拍板的决策（含默认建议）

1. **上传/手动/T2/T3 生成计划是否保存即启用。**默认保持现有后端行为，按钮明确为「保存并启用」；若希望「仅保存后去列表激活」，需另改产品与 API 流程。
2. **生成今天是否需要刷新后持久恢复。**默认 T1 不当成完整计划持久化，只修当次页面记录一致性；若要求刷新恢复同一建议，再设计生成建议 ID 和存储契约。
3. **非当前计划是否都可预览。**默认开放「查看」并把激活作为独立动作；这是减少误切换的推荐方案。
4. **鞋柜设置去重的节奏。**默认 P2 再删除重复入口，避免与 P0/P1 状态修改互相干扰。

除以上事项外，本文的交互和测试口径可直接实施，不需要新增框架或新后端接口。

---

## 14. 文档覆盖自查

- [x] 信息架构覆盖 `/`、`/login`、`/onboarding`、`/today`、`/plan`、`/shoes`、`/profile`。
- [x] 六个交互流均有真实现状、文件/函数引用和目标文字流图。
- [x] onboarding 包含三问、可选 token、显式跳过和阶段失败。
- [x] Today 包含今日课、检查、主选/备选、手动换鞋、三种记录和无计划生成。
- [x] Plan 包含 Garmin、图片/PDF、隐私、可编辑草稿、确认保存、只读副本、无原完成关联、激活，以及 T2/T3 生成、meta/warnings、422、长周期按周编辑和 `generated_week`/`generated_race` 确认；T3.1 明确排除。
- [x] Shoes 包含矩阵、轮换提示、角色 tabs、寿命/退役和待归属。
- [x] Profile 包含画像分析、Garmin、导出和删除。
- [x] 空态/加载/错误态、移动端、键盘和读屏均有明确规范。
- [x] 每项修改均标注涉及文件/函数及测试，实施清单按 P0/P1/P2 排序并说明取舍。
- [x] 不引入新框架或构建步骤；本阶段无代码 spike、无 red-proof delta。
