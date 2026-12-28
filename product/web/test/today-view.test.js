const test = require('node:test');
const assert = require('node:assert');

const V = require('../view.js');

const pick = {
  shoe: { nickname: '赤兔 7' },
  score: 89,
  wear: { remainingKm: 336, pct: 48 },
  reasons: ['配速甜区'],
};

test('today render includes check and shoe', () => {
  const html = V.renderToday({session: {type:'easy',distance_km:10},
    check:{status:'on_track',reasons:['本周量 +8%']}, shoe_role:'DAILY'},
    {picks:[{shoe:{nickname:'赤兔 7'},score:89,wear:{remainingKm:336,pct:48},reasons:['配速甜区']}]});
  assert.ok(html.includes('按计划'));
  assert.ok(html.includes('赤兔 7'));
});

test('today render shows check reasons, session and picks', () => {
  const html = V.renderToday({
    date: '2026-12-26',
    mode: 'planned',
    plan: { name: '冬训 10K' },
    session: { type: 'easy', distance_km: 10, target_pace: '5:40-6:00' },
    check: { status: 'on_track', reasons: ['本周量 +8%'] },
    shoe_role: 'DAILY',
  }, { picks: [pick] });

  assert.ok(html.includes('today__card--hero'));
  assert.ok(html.includes('轻松跑'));
  assert.ok(html.includes('10 km'));
  assert.ok(html.includes('5:40-6:00'));
  assert.ok(html.includes('本周量 +8%'));
  assert.ok(html.includes('主选'));
  assert.ok(html.includes('赤兔 7'));
});

test('today render separates primary and backup picks', () => {
  const html = V.renderToday({
    session: { type: 'long', distance_km: 24 },
    check: { status: 'adjust', reasons: ['建议降低强度'] },
    shoe_role: 'LONG',
  }, {
    picks: [
      pick,
      { shoe: { nickname: '强风 2 PRO' }, score: 76, wear: { remainingKm: 210, pct: 65 }, reasons: [] },
    ],
  });

  assert.ok(html.includes('主选'));
  assert.ok(html.includes('备选'));
  assert.ok(html.includes('赤兔 7'));
  assert.ok(html.includes('强风 2 PRO'));
  assert.ok(html.includes('建议调整'));
});

test('today render shows upload and generate when there is no plan', () => {
  const html = V.renderToday({
    mode: 'no_plan',
    plan: null,
    session: null,
    check: null,
    shoe_role: null,
    recent_activities: [],
  }, { picks: [] });

  assert.ok(html.includes('上传计划'));
  assert.ok(html.includes('href="/plan"'));
  assert.ok(html.includes('生成今天'));
  assert.ok(html.includes('js-generate-today'));
});

test('today render shows rest days need no running shoe', () => {
  const html = V.renderToday({
    session: { type: 'rest' },
    check: { status: 'on_track', reasons: ['按计划执行'] },
    shoe_role: null,
  }, { picks: [] });

  assert.ok(html.includes('今天不用跑鞋'));
  assert.ok(!html.includes('赤兔 7'));
});

test('today render shows a gap when the role has no shoe', () => {
  const html = V.renderToday({
    session: { type: 'easy', distance_km: 10 },
    check: { status: 'insufficient_data', reasons: ['数据不足'] },
    shoe_role: 'DAILY',
  }, { picks: [] });

  assert.ok(html.includes('数据不足'));
  assert.ok(html.includes('还没有合适的鞋'));
  assert.ok(html.includes('href="/shoes"'));
});

test('today render handles recent activities with null classification', () => {
  const html = V.renderToday({
    mode: 'no_plan',
    recent_activities: [
      {
        id: 7,
        name: '晚间跑步',
        started_at: '2026-12-26T19:00:00',
        distance_m: 8000,
        classification: null,
      },
      {
        id: 8,
        name: '节奏跑',
        started_at: '2026-12-25T07:00:00',
        distance_m: 12000,
        classification: { run_type: 'tempo' },
      },
    ],
  }, { picks: [] });

  assert.ok(html.includes('最近训练'));
  assert.ok(html.includes('晚间跑步'));
  assert.ok(html.includes('8.0 km'));
  assert.ok(!html.includes('undefined'));
  assert.ok(html.includes('data-activity="7"'));
  assert.ok(html.includes('value="tempo" selected'));
});

test('today render exposes choice buttons and run type options', () => {
  const html = V.renderToday({
    session: { id: 's1', type: 'easy' },
    check: { status: 'on_track' },
    shoe_role: 'DAILY',
    recent_activities: [{
      id: 9,
      name: '晨跑',
      started_at: '2026-12-26T07:00:00',
      distance_m: 5000,
      classification: null,
    }],
  }, { picks: [] });

  assert.ok(html.includes('data-choice="planned"'));
  assert.ok(html.includes('data-choice="easy"'));
  assert.ok(html.includes('data-choice="rest"'));
  ['easy', 'long', 'tempo', 'interval', 'race', 'other'].forEach((type) => {
    assert.ok(html.includes('value="' + type + '"'), type);
  });
});

test('today render tolerates an empty payload', () => {
  const html = V.renderToday(null, null);
  assert.ok(html.includes('今天'));
  assert.ok(!html.includes('undefined'));
});

test('today render shows a manual shoe selector from active shoes', () => {
  const html = V.renderToday({
    session: { id: 's1', type: 'easy', distance_km: 10 },
    check: { status: 'on_track' },
    shoe_role: 'DAILY',
    choice: { choice: 'planned', shoe_id: 'shoe_2' },
  }, { picks: [{ shoe: { id: 'shoe_1', nickname: '赤兔 7' }, score: 89 }] }, {
    shoes: [
      { id: 'shoe_1', nickname: '赤兔 7', status: 'active' },
      { id: 'shoe_2', nickname: '强风 2 PRO', status: 'active' },
      { id: 'shoe_3', nickname: '退役鞋', status: 'retired' },
    ],
    selectedShoeId: 'shoe_2',
  });

  assert.ok(html.includes('js-shoe-pick'));
  assert.ok(html.includes('手动换鞋'));
  assert.ok(html.includes('value="shoe_1"'));
  assert.ok(html.includes('value="shoe_2" selected'));
  assert.ok(!html.includes('退役鞋'));
  assert.ok(html.includes('已选：强风 2 PRO'));
});

test('today rest day has no shoe selector', () => {
  const html = V.renderToday({
    session: { type: 'rest' },
    check: { status: 'on_track' },
    shoe_role: null,
    choice: { choice: 'rest', shoe_id: null },
  }, { picks: [] }, {
    shoes: [{ id: 'shoe_1', nickname: '赤兔 7', status: 'active' }],
  });

  assert.ok(html.includes('今天不用跑鞋'));
  assert.ok(!html.includes('js-shoe-pick'));
});
