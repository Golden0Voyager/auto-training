const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'api.js'), 'utf8');

function loadApi() {
  const calls = [];
  const context = {
    self: {},
    window: { location: { href: '' } },
    FormData: function () { this.append = function () {}; },
    fetch: async function (url, options) {
      calls.push({ url, options });
      return { ok: true, status: 200, text: async () => '{}' };
    },
  };
  vm.runInNewContext(source, context);
  return { api: context.self.BoxGridAPI, calls };
}

test('generation APIs POST to week and race endpoints', async () => {
  const { api, calls } = loadApi();
  await api.generateWeekPlan();
  await api.generateRacePlan();
  assert.equal(calls[0].url, '/api/plans/generate/week');
  assert.equal(calls[0].options.method, 'POST');
  assert.equal(calls[1].url, '/api/plans/generate/race');
  assert.equal(calls[1].options.method, 'POST');
});

test('confirmPlan preserves generated sources and null upload ids', async () => {
  const { api, calls } = loadApi();
  const draft = { weeks: [{ week_index: 1, sessions: [{ type: 'easy' }] }] };
  await api.confirmPlan(draft, null, 'generated_week');
  await api.confirmPlan(draft, null, 'generated_race');
  const week = JSON.parse(calls[0].options.body);
  const race = JSON.parse(calls[1].options.body);
  assert.equal(week.source, 'generated_week');
  assert.equal(week.upload_id, null);
  assert.deepEqual(week.draft, draft);
  assert.equal(race.source, 'generated_race');
  assert.equal(race.upload_id, null);
});

test('confirmPlan keeps upload and manual compatibility', async () => {
  const { api, calls } = loadApi();
  await api.confirmPlan({ weeks: [] }, 'up-1');
  await api.confirmPlan({ weeks: [] });
  assert.equal(JSON.parse(calls[0].options.body).source, 'upload');
  assert.equal(JSON.parse(calls[0].options.body).upload_id, 'up-1');
  assert.equal(JSON.parse(calls[1].options.body).source, 'manual');
  assert.equal(JSON.parse(calls[1].options.body).upload_id, null);
});

test('saveGarminToken sends selected account region', async () => {
  const { api, calls } = loadApi();
  await api.saveGarminToken('token-cn', true);
  await api.saveGarminToken('token-global', false);
  assert.equal(calls[0].url, '/api/connections/garmin/token');
  assert.equal(calls[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].options.body), { token: 'token-cn', is_cn: true });
  assert.deepEqual(JSON.parse(calls[1].options.body), { token: 'token-global', is_cn: false });
});

test('saveProfile sends a profile patch with PUT', async () => {
  const { api, calls } = loadApi();
  await api.saveProfile({ training_method: 'hansons' });
  assert.equal(calls[0].url, '/api/profile');
  assert.equal(calls[0].options.method, 'PUT');
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    profile: { training_method: 'hansons' },
  });
});

function loadApiWithFetch(fetchImpl) {
  const context = {
    self: {},
    window: { location: { href: '' } },
    FormData: function () { this.append = function () {}; },
    fetch: fetchImpl,
  };
  vm.runInNewContext(source, context);
  return { api: context.self.BoxGridAPI, context };
}

test('plan adjust APIs post to expected endpoints with strategy and fingerprint', async () => {
  const calls = [];
  const { api } = loadApiWithFetch(async (url, options) => {
    calls.push({ url, options });
    return { ok: true, status: 200, text: async () => '{"ok":true}' };
  });
  await api.previewPlanAdjust('p/1', 'catch_up');
  await api.applyPlanAdjust('p/1', { strategy: 'catch_up', base_fingerprint: 'abc123' });
  assert.equal(calls[0].url, '/api/plans/p%2F1/adjust/preview');
  assert.equal(calls[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].options.body), { strategy: 'catch_up' });
  assert.equal(calls[1].url, '/api/plans/p%2F1/adjust/apply');
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    strategy: 'catch_up', base_fingerprint: 'abc123',
  });
});

test('request errors expose http status code', async () => {
  const { api } = loadApiWithFetch(async () => ({
    ok: false,
    status: 409,
    json: async () => ({ detail: '计划课表或完成情况已变化，请重新生成微调预览' }),
  }));
  let caught = null;
  try {
    await api.applyPlanAdjust('p1', { strategy: 'conservative', base_fingerprint: '0'.repeat(64) });
  } catch (error) {
    caught = error;
  }
  assert.ok(caught, 'expected rejection');
  assert.equal(caught.status, 409);
  assert.ok(caught.message.includes('重新生成微调预览'));
});
