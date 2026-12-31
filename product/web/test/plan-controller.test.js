const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const PlanView = require('../plan-view.js');
const original = fs.readFileSync(path.join(__dirname, '..', 'plan.js'), 'utf8');
const source = original.replace(
  "  if (document.readyState === 'loading') {",
  '  window.__planTest = { state, generateWeek, generateRace, confirmDraft, validatePlanFile, previewAdjust, applyAdjust, setAdjustStrategy, activatePlan, copyPlan };\n\n' +
  "  if (document.readyState === 'loading') {"
);

function fakeNode() {
  const attributes = {};
  return {
    innerHTML: '', textContent: '', className: '', value: '',
    hidden: false, disabled: false, checked: false, files: [],
    focused: false,
    addEventListener() {}, scrollIntoView() {},
    focus() { this.focused = true; },
    setAttribute(name, value) { attributes[name] = String(value); },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attributes, name) ? attributes[name] : null;
    },
    removeAttribute(name) { delete attributes[name]; },
    querySelector() { return null; },
  };
}

function loadController(apiOverrides, viewOverrides) {
  const nodes = {};
  const document = {
    readyState: 'loading',
    addEventListener() {},
    getElementById(id) {
      if (!nodes[id]) nodes[id] = fakeNode();
      return nodes[id];
    },
    querySelector() { return null; },
  };
  const api = Object.assign({
    async generateWeekPlan() { throw new Error('unexpected week call'); },
    async generateRacePlan() { throw new Error('unexpected race call'); },
    async getPlanCheck() { return { check: null }; },
    async getPlans() { return { plans: [] }; },
  }, apiOverrides);
  const window = {
    BoxGridAPI: api,
    BoxGridPlanView: Object.assign({}, PlanView, viewOverrides),
    location: { href: '' },
    confirm: () => true,
    addEventListener() {},
  };
  vm.runInNewContext(source, { window, document, console });
  return { controller: window.__planTest, nodes, window, document };
}

const weekResult = {
  draft: { plan_name: '7 天', weeks: [{ week_index: 1, sessions: [{ type: 'easy' }] }] },
  meta: { source: 'generated_week', basis: 'self_reported', baseline_weekly_km: 20 },
};

test('generation success stores source and meta and renders draft', async () => {
  const raceResult = {
    draft: { plan_name: '比赛', weeks: [{ week_index: 1, sessions: [{ type: 'race' }] }] },
    meta: { source: 'generated_race', basis: 'recent_28d', baseline_weekly_km: 40, weeks: 4,
      warnings: ['目标激进'] },
  };
  const { controller, nodes } = loadController({ generateRacePlan: async () => raceResult });
  await controller.generateRace();
  assert.equal(controller.state.draft, raceResult.draft);
  assert.equal(controller.state.draftMeta, raceResult.meta);
  assert.equal(controller.state.draftSource, 'generated_race');
  assert.equal(controller.state.uploadId, null);
  assert.equal(controller.state.draftDirty, false);
  assert.ok(nodes['plan-draft'].innerHTML.includes('目标激进'));
  assert.ok(nodes['plan-draft'].innerHTML.includes('保存并启用'));
  assert.ok(nodes['plan-draft'].innerHTML.includes('id="draft-error"'));
  assert.ok(nodes['plan-draft'].innerHTML.includes('role="alert"'));
  assert.equal(nodes['plan-status'].getAttribute('role'), 'status');
});

test('draft validation focuses alert summary and links the invalid field', async () => {
  const { controller, nodes, document } = loadController({}, {
    readDraftFromTable: (root, issues) => {
      issues.push({ field: 'start_date', message: '开始日期格式无效。' });
      return null;
    },
  });
  const host = document.getElementById('plan-draft');
  const summary = fakeNode();
  const field = fakeNode();
  summary.hidden = true;
  host.querySelector = (selector) => {
    if (selector === '#draft-error') return summary;
    if (selector === '[data-draft-field="start_date"]') return field;
    return null;
  };
  await controller.confirmDraft();
  assert.equal(summary.hidden, false);
  assert.equal(summary.textContent, '开始日期格式无效。');
  assert.equal(summary.focused, true);
  assert.equal(field.focused, false);
  assert.equal(field.getAttribute('aria-invalid'), 'true');
  assert.equal(field.getAttribute('aria-describedby'), 'draft-error');
  assert.equal(nodes['plan-status'].getAttribute('role'), 'alert');
  assert.equal(nodes['plan-status'].textContent, '开始日期格式无效。');
});

test('two generation entries share busy state and prevent concurrent drafts', async () => {
  let resolveWeek;
  let raceCalls = 0;
  const { controller, nodes } = loadController({
    generateWeekPlan: () => new Promise(resolve => { resolveWeek = resolve; }),
    generateRacePlan: async () => { raceCalls += 1; return weekResult; },
  });
  const first = controller.generateWeek();
  await controller.generateRace();
  assert.equal(raceCalls, 0);
  assert.equal(nodes['generate-week'].disabled, true);
  assert.equal(nodes['generate-race'].disabled, true);
  resolveWeek(weekResult);
  await first;
  assert.equal(controller.state.draftSource, 'generated_week');
  assert.equal(nodes['generate-week'].disabled, false);
  assert.equal(nodes['generate-race'].disabled, false);
});

test('generation failure preserves current draft and dirty replacement can cancel', async () => {
  const currentDraft = { weeks: [{ week_index: 1, sessions: [{ type: 'easy' }] }] };
  let weekCalls = 0;
  const { controller, window, nodes } = loadController({
    generateWeekPlan: async () => { weekCalls += 1; return weekResult; },
    generateRacePlan: async () => { throw new Error('距比赛不足 4 周'); },
  });
  controller.state.draft = currentDraft;
  controller.state.draftSource = 'manual';
  controller.state.draftDirty = true;
  window.confirm = () => false;
  await controller.generateWeek();
  assert.equal(weekCalls, 0);
  controller.state.draftDirty = false;
  await controller.generateRace();
  assert.equal(controller.state.draft, currentDraft);
  assert.equal(controller.state.draftSource, 'manual');
  assert.ok(nodes['plan-status'].textContent.includes('距比赛不足 4 周'));
});

test('generated race confirmation refreshes current plan and clears draft state', async () => {
  const draft = { plan_name: '比赛', weeks: [{ week_index: 1, sessions: [{ type: 'race' }] }] };
  const plan = { id: 'p-race', name: '比赛', source: 'generated_race', sessions: [] };
  let confirmation;
  let listLoads = 0;
  const { controller } = loadController({
    confirmPlan: async (...args) => { confirmation = args; return { plan }; },
    getPlans: async () => { listLoads += 1; return { plans: [plan] }; },
  }, {
    readDraftFromTable: () => draft,
  });
  controller.state.draft = draft;
  controller.state.draftSource = 'generated_race';
  controller.state.draftMeta = { source: 'generated_race', warnings: [] };
  await controller.confirmDraft();
  assert.equal(confirmation[0], draft);
  assert.equal(confirmation[1], null);
  assert.equal(confirmation[2], 'generated_race');
  assert.equal(controller.state.plan, plan);
  assert.equal(controller.state.currentPlanId, 'p-race');
  assert.equal(controller.state.draft, null);
  assert.equal(controller.state.draftSource, null);
  assert.equal(controller.state.draftMeta, null);
  assert.equal(listLoads, 1);
});


test('plan file validation rejects unsupported types, MIME mismatch and oversized files', () => {
  const { controller } = loadController();
  assert.equal(controller.validatePlanFile({ name: 'plan.pdf', type: 'application/pdf', size: 1024 }), '');
  assert.ok(controller.validatePlanFile({ name: 'plan.txt', type: 'text/plain', size: 10 }));
  assert.ok(controller.validatePlanFile({ name: 'plan.pdf', type: 'image/png', size: 10 }));
  assert.ok(controller.validatePlanFile({
    name: 'plan.png', type: 'image/png', size: 10 * 1024 * 1024 + 1,
  }));
});

function adjustPreviewFixture(overrides) {
  return Object.assign({
    plan_id: 'p1',
    strategy: 'conservative',
    requires_copy: false,
    base_fingerprint: 'fp-conservative',
    changes: [{
      session_id: 's1', date: '2027-01-01',
      before: { session_type: 'easy', distance_km: 10, duration_min: null, target_pace: '5:30-6:00', intensity: 'easy', notes: '轻松跑' },
      after: { session_type: 'easy', distance_km: 7, duration_min: null, target_pace: '5:30-6:00', intensity: 'easy', notes: '轻松跑' },
      reasons: ['建议参考近期完成情况'],
    }],
    meta: { past_planned_km: 20, past_actual_km: 12, completion_ratio: 0.6, orig_future_km: 10, new_future_km: 7, warnings: [], message: null },
  }, overrides || {});
}

const adjustViewStub = {
  renderAdjustPreview: (p) => '<div class="stub-adjust">' + p.changes.length + ':' + p.strategy + '</div>',
};

test('previewAdjust requests current strategy and renders changes', async () => {
  const calls = [];
  const { controller, nodes } = loadController({
    previewPlanAdjust: async (planId, strategy) => {
      calls.push({ planId, strategy });
      return adjustPreviewFixture({ strategy });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1', name: '测试计划' };
  await controller.previewAdjust();
  assert.deepEqual(calls, [{ planId: 'p1', strategy: 'conservative' }]);
  assert.equal(controller.state.adjust.dirtyStrategy, false);
  assert.ok(nodes['plan-adjust-preview'].innerHTML.includes('1:conservative'));
  assert.equal(nodes['adjust-apply-btn'].hidden, false);
  assert.equal(nodes['adjust-apply-btn'].disabled, false);
});

test('mode switch marks dirty and keeps confirm disabled until new preview returns', async () => {
  let resolveNext = null;
  const calls = [];
  const { controller, nodes } = loadController({
    previewPlanAdjust: (planId, strategy) => {
      calls.push(strategy);
      return new Promise((resolve) => { resolveNext = () => resolve(adjustPreviewFixture({ strategy, base_fingerprint: 'fp2' })); });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture();
  const pending = controller.setAdjustStrategy('catch_up');
  assert.equal(controller.state.adjust.loading, true);
  assert.equal(controller.state.adjust.dirtyStrategy, true);
  assert.equal(nodes['adjust-apply-btn'].disabled, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0], 'catch_up');

  resolveNext();
  await pending;
  assert.equal(controller.state.adjust.loading, false);
  assert.equal(controller.state.adjust.dirtyStrategy, false);
  assert.equal(controller.state.adjust.preview.strategy, 'catch_up');
  assert.equal(nodes['adjust-apply-btn'].disabled, false);
});

test('previewAdjust ignores concurrent clicks', async () => {
  let calls = 0;
  let resolveReq = null;
  const { controller } = loadController({
    previewPlanAdjust: () => {
      calls += 1;
      return new Promise((resolve) => { resolveReq = resolve; });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  const first = controller.previewAdjust();
  const second = controller.previewAdjust();
  resolveReq(adjustPreviewFixture());
  await Promise.all([first, second]);
  assert.equal(calls, 1);
});

test('applyAdjust in-place refresh keeps plan id and updates plan', async () => {
  const { controller, nodes } = loadController({
    applyPlanAdjust: async (planId, body) => ({
      applied_count: 1, strategy: body.strategy, plan_id: 'p1',
      plan: { id: 'p1', name: '原地已更新', sessions: [] },
      changes: [{ session_id: 's1' }],
    }),
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [] }),
  }, adjustViewStub);
  controller.state.plan = { id: 'p1', name: '旧计划', sessions: [] };
  controller.state.adjust.preview = adjustPreviewFixture();
  await controller.applyAdjust();
  assert.equal(controller.state.adjust.preview, null);
  assert.equal(controller.state.plan.name, '原地已更新');
  assert.ok(nodes['plan-status'].textContent.includes('已应用 1 处微调'));
});

test('applyAdjust copy response reloads active plan and switches to new plan id', async () => {
  const { controller } = loadController({
    applyPlanAdjust: async () => ({
      applied_count: 2, strategy: 'conservative', plan_id: 'copy-new',
      plan: { id: 'copy-new', name: '副本', sessions: [] }, changes: [],
    }),
    getActivePlan: async () => ({ plan: { id: 'copy-new', name: '副本', sessions: [] } }),
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [{ id: 'copy-new', status: 'active' }, { id: 'g1', status: 'active' }] }),
  }, adjustViewStub);
  controller.state.plan = { id: 'g1', name: 'Garmin' };
  controller.state.adjust.preview = adjustPreviewFixture({ plan_id: 'g1' });
  await controller.applyAdjust();
  assert.equal(controller.state.plan.id, 'copy-new');
  assert.equal(controller.state.adjust.preview, null);
});

test('applyAdjust 409 auto refreshes preview without auto re-applying', async () => {
  let applyCalls = 0;
  let previewCalls = 0;
  const { controller } = loadController({
    applyPlanAdjust: async () => {
      applyCalls += 1;
      throw Object.assign(new Error('conflict'), { status: 409 });
    },
    previewPlanAdjust: async () => {
      previewCalls += 1;
      return adjustPreviewFixture({ base_fingerprint: 'fp-after-409' });
    },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture({ base_fingerprint: 'fp-old' });
  await controller.applyAdjust();
  assert.equal(applyCalls, 1);
  assert.equal(previewCalls, 1);
  assert.equal(controller.state.adjust.applying, false);
  assert.equal(controller.state.adjust.preview.base_fingerprint, 'fp-after-409');
  assert.equal(controller.state.adjust.dirtyStrategy, false);
});

test('applyAdjust non-409 failure keeps preview and allows retry', async () => {
  const { controller, nodes } = loadController({
    applyPlanAdjust: async () => { throw new Error('网络波动'); },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture();
  await controller.applyAdjust();
  assert.ok(controller.state.adjust.preview);
  assert.equal(controller.state.adjust.applying, false);
  assert.equal(nodes['adjust-apply-btn'].disabled, false);
  assert.equal(nodes['adjust-status'].textContent, '网络波动');
});

test('applyAdjust refuses to submit dirtyStrategy or empty changes', async () => {
  let applyCalls = 0;
  const { controller } = loadController({
    applyPlanAdjust: async () => { applyCalls += 1; return {}; },
  }, adjustViewStub);
  controller.state.plan = { id: 'p1' };
  controller.state.adjust.preview = adjustPreviewFixture();
  controller.state.adjust.dirtyStrategy = true;
  await controller.applyAdjust();
  controller.state.adjust.dirtyStrategy = false;
  controller.state.adjust.preview = adjustPreviewFixture({ changes: [] });
  await controller.applyAdjust();
  assert.equal(applyCalls, 0);
});


test('activating plan restores adjust and generation controls after busy clears', async () => {
  const { controller, nodes } = loadController({
    activatePlan: async () => ({}),
    getActivePlan: async () => ({ plan: { id: 'p1', name: 'P1', sessions: [] } }),
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [] }),
  }, adjustViewStub);
  controller.state.plan = { id: 'p1', name: 'P1', sessions: [] };
  controller.state.activateId = 'p1';
  await controller.activatePlan('p1');
  assert.equal(controller.state.busy, false);
  assert.equal(nodes['generate-week'].disabled, false);
  assert.equal(nodes['adjust-preview-btn'].disabled, false);
  assert.equal(nodes['adjust-strategy-conservative'].disabled, false);
});

test('late preview response for plan A is discarded after switching to plan B', async () => {
  let resolvePreview = null;
  const { controller, nodes } = loadController({
    previewPlanAdjust: () => new Promise((resolve) => { resolvePreview = resolve; }),
  }, adjustViewStub);
  controller.state.plan = { id: 'A' };
  const pending = controller.previewAdjust();
  // Simulate plan switch while request in flight
  controller.state.plan = { id: 'B' };
  resolvePreview(adjustPreviewFixture({ plan_id: 'A' }));
  await pending;
  assert.equal(controller.state.adjust.preview, null);
});

test('applyAdjust refuses when displayed plan differs from preview plan_id', async () => {
  let applyCalls = 0;
  const { controller, nodes } = loadController({
    applyPlanAdjust: async () => { applyCalls += 1; return {}; },
  }, adjustViewStub);
  controller.state.plan = { id: 'B' };
  controller.state.adjust.preview = adjustPreviewFixture({ plan_id: 'A' });
  await controller.applyAdjust();
  assert.equal(applyCalls, 0);
  assert.equal(nodes['adjust-status'].className.includes('error'), true);
});

test('applyAdjust copy keeps result.plan visible even when subsequent refresh fails', async () => {
  const { controller, nodes } = loadController({
    applyPlanAdjust: async () => ({
      applied_count: 1, strategy: 'conservative', plan_id: 'copy-1',
      plan: { id: 'copy-1', name: '微调副本', sessions: [] }, changes: [],
    }),
    getActivePlan: async () => { throw new Error('refresh boom'); },
    getPlans: async () => { throw new Error('list boom'); },
    getPlanCheck: async () => { throw new Error('check boom'); },
  }, adjustViewStub);
  controller.state.plan = { id: 'g1', name: 'Garmin' };
  controller.state.adjust.preview = adjustPreviewFixture({ plan_id: 'g1' });
  await controller.applyAdjust();
  assert.equal(controller.state.plan.id, 'copy-1');
  assert.equal(controller.state.currentPlanId, 'copy-1');
  assert.ok(nodes['plan-status'].textContent.includes('刷新失败'), nodes['plan-status'].textContent);
});

test("activatePlan and copyPlan are blocked while applyAdjust is in flight", async () => {
  let resolveApply = null;
  let activateCalls = 0;
  let copyCalls = 0;
  const { controller } = loadController({
    applyPlanAdjust: () => new Promise((resolve) => {
      resolveApply = () => resolve({ applied_count: 1, strategy: "conservative", plan_id: "p1", plan: { id: "p1", name: "P1", sessions: [] } });
    }),
    activatePlan: async () => { activateCalls += 1; return {}; },
    copyPlan: async () => { copyCalls += 1; return { plan: { id: "copy-x" } }; },
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [] }),
  }, adjustViewStub);
  controller.state.plan = { id: "p1", name: "P1", sessions: [] };
  controller.state.currentPlanId = "p1";
  controller.state.adjust.preview = adjustPreviewFixture({ plan_id: "p1" });
  const applying = controller.applyAdjust();
  assert.equal(controller.state.busy, true);
  await controller.activatePlan("other");
  await controller.copyPlan();
  assert.equal(activateCalls, 0);
  assert.equal(copyCalls, 0);
  resolveApply();
  await applying;
  assert.equal(controller.state.busy, false);
});

test("in-place adjust on an unactivated copy preserves currentPlanId", async () => {
  const { controller } = loadController({
    applyPlanAdjust: async () => ({ applied_count: 1, strategy: "conservative", plan_id: "copy_unact", plan: { id: "copy_unact", name: "副本", sessions: [] }, changes: [] }),
    getPlanCheck: async () => ({ check: null }),
    getPlans: async () => ({ plans: [{ id: "orig", status: "active" }] }),
  }, adjustViewStub);
  controller.state.plan = { id: "copy_unact", name: "副本", sessions: [] };
  controller.state.currentPlanId = "orig";
  controller.state.adjust.preview = adjustPreviewFixture({ plan_id: "copy_unact" });
  await controller.applyAdjust();
  assert.equal(controller.state.plan.id, "copy_unact");
  assert.equal(controller.state.currentPlanId, "orig");
});
