const test = require('node:test');
const assert = require('node:assert');
const P = require('../profile.js');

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
