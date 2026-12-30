const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const P = require('../profile.js');

const original = fs.readFileSync(path.join(__dirname, '..', 'profile.js'), 'utf8');
const source = original.replace(
  "  if (document.readyState === 'loading') {",
  '  window.__profileTest = { saveTrainingMethod, render, saveGarminToken };\n\n' +
  "  if (document.readyState === 'loading') {"
);

function fakeNode() {
  return {
    innerHTML: '', textContent: '', className: '', value: '',
    hidden: false, disabled: false, checked: false,
    addEventListener() {},
  };
}

function loadController(apiOverrides) {
  const nodes = {};
  const document = {
    readyState: 'loading',
    addEventListener() {},
    getElementById(id) {
      if (!nodes[id]) {
        const node = fakeNode();
        if (id === 'profile') {
          let html = '';
          Object.defineProperty(node, 'innerHTML', {
            get() { return html; },
            set(value) {
              html = String(value);
              Object.keys(nodes).forEach((key) => {
                if (key !== 'profile') delete nodes[key];
              });
            },
          });
        }
        nodes[id] = node;
      }
      return nodes[id];
    },
    querySelector() { return null; },
  };
  const api = Object.assign({
    async getProfile() { return { profile: {} }; },
    async saveProfile() { throw new Error('unexpected save'); },
  }, apiOverrides);
  const window = {
    BoxGridAPI: api,
    BoxGridProfile: P,
    location: { href: '' },
    confirm: () => true,
    addEventListener() {},
  };
  vm.runInNewContext(source, { window, document, console });
  for (const id of ['profile', 'profile-training-method', 'profile-method-status']) {
    document.getElementById(id);
  }
  return { controller: window.__profileTest, nodes, window, document };
}

test('saving training method shows success without error status', async () => {
  const { controller, nodes } = loadController({
    async saveProfile() {
      return { profile: { training_method: 'hansons', goal: { type: 'general' } } };
    },
  });
  nodes['profile-training-method'].value = 'hansons';
  await controller.saveTrainingMethod();
  const status = nodes['profile-method-status'];
  assert.equal(status.textContent, '训练方法已更新为「汉森训练法」。');
  assert.equal(status.className, 'status status--ok');
  assert.ok(!status.className.includes('error'));
  assert.ok(!status.textContent.includes('is not defined'));
});

test('saving training method maps failure to error status', async () => {
  const { controller, nodes } = loadController({
    async saveProfile() { throw new Error('汉森训练法需要每周至少 5 天训练'); },
  });
  nodes['profile-training-method'].value = 'hansons';
  await controller.saveTrainingMethod();
  const status = nodes['profile-method-status'];
  assert.ok(status.className.includes('error'));
  assert.ok(status.textContent.includes('汉森训练法需要每周至少 5 天训练'));
});

test('training method saves are serialized and keep unrelated form drafts', async () => {
  let resolveFirst;
  let calls = 0;
  const { controller, nodes, document: doc } = loadController({
    saveProfile(payload) {
      calls += 1;
      if (calls === 1) {
        return new Promise((resolve) => { resolveFirst = resolve; });
      }
      return Promise.resolve({ profile: { training_method: payload.training_method } });
    },
  });
  nodes['profile-training-method'].value = 'hansons';
  const oldTokenNode = doc.getElementById('settings-token');
  oldTokenNode.value = 'draft-token';
  doc.getElementById('settings-garmin-region').value = 'cn';

  const first = controller.saveTrainingMethod();
  assert.equal(nodes['profile-training-method'].disabled, true);
  assert.equal(nodes['profile-save-method'].disabled, true);

  nodes['profile-training-method'].value = 'balanced';
  await controller.saveTrainingMethod();
  assert.equal(calls, 1, 'second concurrent save must be ignored while first is in flight');

  resolveFirst({ profile: { training_method: 'hansons' } });
  await first;
  assert.equal(nodes['profile-training-method'].disabled, false);
  assert.equal(nodes['profile-save-method'].disabled, false);
  assert.notStrictEqual(doc.getElementById('settings-token'), oldTokenNode);
  assert.equal(doc.getElementById('settings-token').value, 'draft-token');
  assert.equal(nodes['settings-garmin-region'].value, 'cn');
});

test('profile render shows goal and analysis evidence', () => {
  const html = P.renderProfile(
    {goal:{type:'race',race_distance:'10k'}, level:{weekly_km:40}},
    {strengths:[{key:'endurance',label:'耐力底子',evidence:['周均 42 km']}],
     weaknesses:[{key:'speed',label:'速度',evidence:['hard 次数少']}]}
  );
  assert.ok(html.includes('10k'));
  assert.ok(html.includes('耐力底子'));
  assert.ok(html.includes('周均 42 km'));
});

test('profile render shows all three onboarding answers', () => {
  const html = P.renderProfile({
    goal: { type: 'general' },
    improve: ['endurance', '速度'],
    level: { weekly_km: 40, longest_km: 18, days_per_week: 4 },
  }, { strengths: [], weaknesses: [] });
  assert.ok(html.includes('规律训练'));
  assert.ok(html.includes('耐力底子'));
  assert.ok(html.includes('速度'));
  assert.ok(html.includes('周均 40 km'));
  assert.ok(html.includes('每周 4 天'));
});

test('profile render shows confidence and connection actions', () => {
  const html = P.renderProfile({ name: 'DemoRunner' }, {
    strengths: [{ key: 'speed', label: '速度', evidence: ['PB 10 km 45:00'], confidence: 'high' }],
    weaknesses: [],
  });
  assert.ok(html.includes('置信度 高'));
  assert.ok(html.includes('Garmin token'));
  assert.ok(html.includes('导出我的数据'));
  assert.ok(html.includes('删除账号'));
  assert.ok(!html.includes('undefined'));
});

test('profile render escapes user supplied text', () => {
  const html = P.renderProfile(
    { name: '<script>x</script>', goal: { type: 'general' }, improve: ['<b>hi</b>'] },
    null
  );
  assert.ok(!html.includes('<script>x</script>'));
  assert.ok(!html.includes('<b>hi</b>'));
  assert.ok(html.includes('&lt;b&gt;hi&lt;/b&gt;'));
});

test('profile render exposes accept and reject controls for findings', () => {
  const html = P.renderProfile({ name: 'DemoRunner' }, {
    strengths: [{
      key: 'endurance', label: '耐力底子', evidence: ['周均 42 km'],
      confidence: 'high',
    }],
    weaknesses: [],
    overrides: {},
  });
  assert.ok(html.includes('data-analysis-key="endurance"'));
  assert.ok(html.includes('data-analysis-accepted="true"'));
  assert.ok(html.includes('data-analysis-accepted="false"'));
  assert.ok(html.includes('确认'));
  assert.ok(html.includes('否定'));
});

test('profile render shows rejected findings with a restore control', () => {
  const html = P.renderProfile({ name: 'DemoRunner' }, {
    strengths: [],
    weaknesses: [],
    overrides: { speed: { accepted: false } },
  });
  assert.ok(html.includes('已否定的结论'));
  assert.ok(html.includes('速度'));
  assert.ok(html.includes('data-analysis-key="speed"'));
  assert.ok(html.includes('data-analysis-accepted="true"'));
  assert.ok(html.includes('恢复'));
});

test('profile render shows training method answer and selector', () => {
  const html = P.renderProfile({
    name: 'DemoRunner',
    training_method: 'hansons',
    goal: { type: 'general' },
    improve: [],
    level: { weekly_km: 40, days_per_week: 5 },
  }, { strengths: [], weaknesses: [] });
  assert.ok(html.includes('训练方法'));
  assert.ok(html.includes('汉森训练法'));
  assert.ok(html.includes('id="profile-training-method"'));
  assert.ok(html.includes('id="profile-save-method"'));
  assert.ok(html.includes('value="hansons" selected'));
  assert.ok(html.includes('value="balanced"'));
});

test('profile render defaults training method to balanced', () => {
  const html = P.renderProfile({ name: 'DemoRunner' }, null);
  assert.ok(html.includes('通用均衡'));
  assert.ok(html.includes('value="balanced" selected'));
});


test('saving Garmin token clears live input after method re-render only when unchanged', async () => {
  let resolveToken;
  const harness = loadController({
    saveGarminToken() {
      return new Promise((resolve) => { resolveToken = resolve; });
    },
    async saveProfile() {
      return { profile: { training_method: 'hansons' } };
    },
  });
  const doc = harness.document;
  doc.getElementById('settings-token').value = 'first-token-json';
  doc.getElementById('settings-garmin-region').value = 'cn';
  const tokenSave = harness.controller.saveGarminToken();

  doc.getElementById('profile-training-method').value = 'hansons';
  await harness.controller.saveTrainingMethod();
  assert.equal(doc.getElementById('settings-token').value, 'first-token-json');

  resolveToken({});
  await tokenSave;
  assert.equal(doc.getElementById('settings-token').value, '');

  let resolveSecond;
  const secondHarness = loadController({
    saveGarminToken() { return new Promise((resolve) => { resolveSecond = resolve; }); },
  });
  const doc2 = secondHarness.document;
  doc2.getElementById('settings-token').value = 'second-token-json';
  doc2.getElementById('settings-garmin-region').value = 'cn';
  const secondSave = secondHarness.controller.saveGarminToken();
  doc2.getElementById('settings-token').value = 'newer-draft';
  resolveSecond({});
  await secondSave;
  assert.equal(doc2.getElementById('settings-token').value, 'newer-draft');
});
