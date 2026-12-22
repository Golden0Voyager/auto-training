const test = require('node:test');
const assert = require('node:assert');

const V = require('../view.js');

const matrix = {
  roles: [
    {
      key: 'RACE', label: '比赛', status: 'covered',
      picks: [{
        shoe: { nickname: '飞影 Plaid 2.0' },
        score: 88,
        wear: { pct: 10, remainingKm: 585 },
        reasons: ['配速甜区完全覆盖'],
        warnings: [],
      }],
    },
    { key: 'RECOVERY', label: '恢复', status: 'gap', picks: [] },
    { key: 'SPEED', label: '速度', status: 'covered', picks: [] },
    { key: 'LONG', label: '长距离', status: 'covered', picks: [] },
    { key: 'DAILY', label: '日常', status: 'covered', picks: [] },
  ],
};

test('matrix renders five roles and gap marker', () => {
  const html = V.renderMatrix(matrix);
  ['比赛', '速度', '长距离', '日常', '恢复', '缺口'].forEach((s) => assert.ok(html.includes(s)));
});

test('matrix renders reasons and remaining km', () => {
  const html = V.renderMatrix(matrix);
  assert.ok(html.includes('配速甜区完全覆盖'));
  assert.ok(html.includes('585'));
});

test('shoes render without undefined', () => {
  const html = V.renderShoes([
    { nickname: '赤兔 7', display_km: 100, remaining_km: 300, mileage_conflict: false },
  ]);
  assert.ok(html.includes('赤兔 7'));
  assert.ok(!html.includes('undefined'));
});

test('recommendation renders primary pick and reasons', () => {
  const html = V.renderRecommendation({
    picks: [{ shoe: { nickname: '赤兔 7' }, score: 82, reasons: ['配速甜区完全覆盖'] }],
    excluded: [{ shoe: { nickname: '飞影 Plaid 2.0' }, reason: '比赛日竞速 不用于有氧/恢复课' }],
  });
  assert.ok(html.includes('赤兔 7'));
  assert.ok(html.includes('配速甜区完全覆盖'));
  assert.ok(html.includes('不用于有氧/恢复课'));
});
