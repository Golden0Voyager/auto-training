const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const PlanView = require('../plan-view.js');
const original = fs.readFileSync(path.join(__dirname, '..', 'plan.js'), 'utf8');
const source = original.replace(
  "  if (document.readyState === 'loading') {",
  '  window.__planTest = { state, generateWeek, generateRace, confirmDraft, validatePlanFile };\n\n' +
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
