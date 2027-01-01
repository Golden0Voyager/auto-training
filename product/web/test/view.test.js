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

test('matrix renders role buttons with one selected panel and keeps other panels hidden', () => {
  const html = V.renderMatrix(matrix);
  assert.ok(!html.includes('undefined'));
  ['比赛', '速度', '长距离', '日常', '恢复', '缺口'].forEach((s) => assert.ok(html.includes(s)));
  assert.ok(html.includes('role="tablist"'));
  assert.strictEqual((html.match(/role="tab"/g) || []).length, 5);
  assert.strictEqual((html.match(/role="tabpanel"/g) || []).length, 5);
  assert.strictEqual((html.match(/aria-selected="true"/g) || []).length, 1);
  assert.strictEqual((html.match(/role="tabpanel"[^>]* hidden/g) || []).length, 4);
});

function openingTag(html, id) {
  const match = new RegExp('<div[^>]*id="' + id + '"[^>]*>').exec(html);
  assert.ok(match, 'expected an opening tag for #' + id);
  return match[0];
}

function hasHiddenAttribute(tag) {
  return /(^|\s)hidden(=|\s|>)/.test(tag);
}

function assertPanelVisible(html, id, tabId) {
  const tag = openingTag(html, id);
  assert.ok(tag.includes('aria-labelledby="' + tabId + '"'), 'missing aria-labelledby on ' + id + ': ' + tag);
  assert.ok(!hasHiddenAttribute(tag), id + ' panel must not render a hidden attribute: ' + tag);
}

test('matrix renders requested role as selected tab and visible panel', () => {
  const html = V.renderMatrix(matrix, 'LONG');
  assert.match(html, /id="matrix-tab-LONG"[^>]*aria-selected="true"/);
  assertPanelVisible(html, 'matrix-panel-LONG', 'matrix-tab-LONG');
  const raceTag = openingTag(html, 'matrix-panel-RACE');
  assert.ok(hasHiddenAttribute(raceTag), 'RACE panel must render hidden: ' + raceTag);
});

test('visible panel check catches a panel rendered with tabindex and hidden', () => {
  const html = V.renderMatrix(matrix, 'LONG');
  const mutated = html.replace(
    'aria-labelledby="matrix-tab-LONG" tabindex="0"',
    'aria-labelledby="matrix-tab-LONG" tabindex="0" hidden'
  );
  assert.notStrictEqual(mutated, html, 'mutation fixture must actually change the html');
  assert.throws(
    () => assertPanelVisible(mutated, 'matrix-panel-LONG', 'matrix-tab-LONG'),
    /must not render a hidden attribute/
  );
});

test('matrix renders up to three picks per role', () => {
  const three = {
    roles: [{
      key: 'SPEED', label: '速度', status: 'covered',
      picks: [
        { shoe: { nickname: '鞋一' }, score: 90 },
        { shoe: { nickname: '鞋二' }, score: 80 },
        { shoe: { nickname: '鞋三' }, score: 70 },
        { shoe: { nickname: '鞋四' }, score: 60 },
      ],
    }],
  };
  const html = V.renderMatrix(three);
  assert.ok(html.includes('鞋三'));
  assert.ok(!html.includes('鞋四'));
});

test('matrix renders role description when present', () => {
  const html = V.renderMatrix({
    roles: [{ key: 'RACE', label: '比赛', status: 'covered', desc: '赛日按目标配速跑', picks: [] }],
  });
  assert.ok(html.includes('role__desc') && html.includes('赛日按目标配速跑'));
});

test('matrix renders reasons and remaining km', () => {
  const html = V.renderMatrix(matrix);
  assert.ok(html.includes('配速甜区完全覆盖'));
  assert.ok(html.includes('585'));
});

test('matrix highlights top pick and renders life bar', () => {
  const html = V.renderMatrix({
    roles: [{
      key: 'RACE', label: '比赛', status: 'covered',
      picks: [
        { shoe: { nickname: '首选鞋' }, score: 90, wear: { remainingKm: 500, pct: 20 }, reasons: [] },
        { shoe: { nickname: '第二鞋' }, score: 80, wear: { remainingKm: 300, pct: 50 }, reasons: [] },
      ],
    }],
  });
  assert.ok(html.includes('role__item--top'));
  assert.ok(html.includes('首选'));
  assert.ok(html.includes('life-bar'));
  assert.ok(html.includes('width:20%'));
});

test('pick without wear omits life bar', () => {
  const html = V.renderMatrix({
    roles: [{ key: 'SPEED', label: '速度', status: 'covered', picks: [{ shoe: { nickname: '鞋一' }, score: 90 }] }],
  });
  assert.ok(!html.includes('life-bar'));
});

test('shoes render life bar safely without life_km', () => {
  const html = V.renderShoes([
    { nickname: '赤兔 7', display_km: 325, remaining_km: 325, life_km: 650, mileage_conflict: false },
    { nickname: '无寿命鞋', display_km: 100, remaining_km: 300, mileage_conflict: false },
  ]);
  assert.ok(html.includes('life-bar__fill--'));
  assert.ok(html.includes('width:50%'));
  assert.ok(!html.includes('NaN'));
});

test('shoes and picks render usage tags', () => {
  const tags = ['通勤', '健身房'];
  const shoesHtml = V.renderShoes([{ nickname: '柏油路霸', display_km: 0, remaining_km: 643, life_km: 643, usageTags: tags }]);
  const recHtml = V.renderRecommendation({ picks: [{ shoe: { nickname: '柏油路霸', usageTags: tags }, score: 70 }], excluded: [] });
  assert.ok(shoesHtml.includes('通勤') && shoesHtml.includes('健身房'));
  assert.ok(recHtml.includes('通勤') && recHtml.includes('健身房'));
});

test('shoes render without undefined', () => {
  const html = V.renderShoes([
    { nickname: '赤兔 7', display_km: 100, remaining_km: 300, mileage_conflict: false },
  ]);
  assert.ok(html.includes('赤兔 7'));
  assert.ok(!html.includes('undefined'));
});

test('shoes use Garmin mileage without window-comparison conflict warning and keep edit controls', () => {
  const html = V.renderShoes([{
    id: 'shoe_1',
    nickname: '飞影 PB 4.0',
    status: 'active',
    display_km: 178.6,
    computed_km: 10,
    provider_km: 178.6,
    mileage_delta_km: -168.6,
    mileage_conflict: false,
    life_km: 650,
    remaining_km: 471.4,
  }]);
  assert.ok(html.includes('178.6'));
  assert.ok(!html.includes('差 -168.6'));
  assert.ok(!html.includes('里程不一致'));
  assert.ok(html.includes('js-save-shoe'));
  assert.ok(html.includes('js-retire-shoe'));
});

test('renderShoes life bar uses effectiveLifeKm when present and unassigned dropdown omits retired shoes', () => {
  const html = V.renderShoes([{
    id: 's1', nickname: '柏油路霸', status: 'active', display_km: 150,
    life_km: 643, effectiveLifeKm: 300, remaining_km: 150,
  }]);
  assert.ok(html.includes('width:50%'));
  assert.ok(html.includes('剩余 150 km'));

  const dropdown = V.renderUnassigned([{ id: 'a1', distance_m: 8000 }], [
    { id: 'active-1', nickname: '在役鞋', status: 'active' },
    { id: 'retired-1', nickname: '退役鞋', status: 'retired' },
  ]);
  assert.ok(dropdown.includes('在役鞋'));
  assert.ok(!dropdown.includes('退役鞋'));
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

test('matrix renders redundancy notice for shared primary shoe', () => {
  const html = V.renderMatrix({
    roles: [{ key: 'DAILY', label: '日常', status: 'covered', picks: [] }],
    redundancy: [{
      shoe: { nickname: '赤兔 7' },
      roles: [{ key: 'DAILY', label: '日常' }, { key: 'RECOVERY', label: '恢复' }],
    }],
  });
  assert.ok(html.includes('matrix__redundancy'));
  assert.ok(html.includes('赤兔 7'));
  assert.ok(html.includes('日常、恢复'));
});

test('matrix without redundancy renders no notice', () => {
  const html = V.renderMatrix(matrix);
  assert.ok(!html.includes('matrix__redundancy'));
});

test('match result escapes model text and exposes matched model id', () => {
  const html = V.renderShoeMatch({
    status: 'matched',
    model: {
      id: 'qiaodan.pb4',
      spec: { name: '<img src=x>', foam: { tech: 'GOPRO SP' } },
      measurements: [],
      sources: [],
    },
    candidates: [],
  });
  assert.ok(!html.includes('<img src=x>'));
  assert.ok(html.includes('data-model="qiaodan.pb4"'));
  assert.ok(html.includes('role="status"'));
});

test('ambiguous result offers native radio candidates only', () => {
  const html = V.renderShoeMatch({
    status: 'ambiguous',
    model: null,
    candidates: [
      { id: 'anta.c202v6', spec: { name: 'C202 6代' }, measurements: [], sources: [] },
      { id: 'anta.c202v6pro', spec: { name: 'C202 6 PRO' }, measurements: [], sources: [] },
    ],
  });
  assert.ok(html.includes('type="radio"'));
  assert.ok(html.includes('<label'));
  assert.ok(html.includes('name="shoe-candidate"'));
  assert.ok(html.includes('value="anta.c202v6"'));
  assert.ok(html.includes('value="anta.c202v6pro"'));
});

test('not found never claims a match and asks to check generation', () => {
  const html = V.renderShoeMatch({
    status: 'not_found',
    model: null,
    candidates: [{ id: 'qiaodan.pb4', spec: { name: '飞影 PB 4.0' }, measurements: [], sources: [] }],
  });
  assert.ok(html.includes('未找到精确型号，请检查代际或版本'));
  assert.ok(!html.includes('已自动匹配'));
  assert.ok(!html.includes('js-add-model'));
});

test('shoe list exposes an editable nickname field with escaped value', () => {
  const html = V.renderShoes([{
    id: 'shoe_manual_1',
    nickname: '比赛 <鞋>',
    status: 'active',
    display_km: 0,
    remaining_km: 800,
    lifeKm: 800,
    life_km: 800,
  }]);
  assert.ok(html.includes('js-nickname'));
  assert.ok(!html.includes('比赛 <鞋>'));
  assert.ok(html.includes('比赛 &lt;鞋&gt;'));
});

test('ambiguous candidates expose variant so identical display names differ', () => {
  const html = V.renderShoeMatch({
    status: 'ambiguous',
    candidates: [
      { id: 'anta.c202v6', series: 'C202', generation: '6', variant: 'standard', spec: { name: 'C202 6代' } },
      { id: 'anta.c202v6pro', series: 'C202', generation: '6', variant: 'pro', spec: { name: 'C202 6代' } },
    ],
  });
  assert.ok(html.includes('data-variant="standard"'));
  assert.ok(html.includes('data-variant="pro"'));
  assert.ok(html.includes('标准'));
  assert.ok(html.includes('PRO'));
});

test('unmatched legacy shoe is marked in the list', () => {
  const html = V.renderShoes([{
    id: 'shoe_unknown',
    nickname: '未知鞋',
    status: 'active',
    display_km: 10,
    remaining_km: 640,
    lifeKm: 650,
    life_km: 650,
    matchStatus: 'unmatched',
  }]);
  assert.ok(html.includes('未匹配型号'));
});

test('match card marks blank traits as pending instead of defaults', () => {
  const html = V.renderShoeMatch({
    status: 'matched',
    model: {
      id: 'qiaodan.pb5',
      spec: { name: '飞影 PB 5.0', brand: 'Qiaodan', traits: null },
      measurements: [],
      sources: [],
    },
  });
  assert.ok(html.includes('六维评分待补'));
  assert.ok(!html.includes('缓震 3'));
});

test('partial trait scores render known values with a pending marker', () => {
  const html = V.renderShoeMatch({
    status: 'matched',
    model: {
      id: 'qiaodan.pb5',
      spec: { name: '飞影 PB 5.0', traits: { cushion: 4, propulsion: 5 } },
      measurements: [],
      sources: [],
    },
  });
  assert.ok(html.includes('缓震 4'));
  assert.ok(html.includes('部分待补'));
});

test('unrecommendable shoe shows unknown life and exclusion reasons', () => {
  const html = V.renderShoes([{
    id: 'shoe_unknown_life',
    nickname: '未知寿命鞋',
    status: 'active',
    display_km: 10,
    remaining_km: null,
    lifeKm: null,
    life_km: null,
    specIncomplete: true,
    recommendationReasons: ['参考寿命未知', '六维评分不完整'],
  }]);
  assert.ok(html.includes('寿命未知'));
  assert.ok(html.includes('<details'));
  assert.ok(html.includes('<summary>不参与推荐</summary>'));
  assert.ok(html.includes('>参考寿命未知、六维评分不完整<'));
  assert.ok(!html.includes('title='));
});

test('unrecommendable shoe blocker reasons are escaped in visible details text', () => {
  const html = V.renderShoes([{
    id: 'shoe_xss',
    nickname: '风险鞋',
    status: 'active',
    display_km: 10,
    remaining_km: null,
    lifeKm: null,
    life_km: null,
    specIncomplete: true,
    recommendationReasons: ['<img src=x onerror=alert(1)>'],
  }]);
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
  assert.ok(!html.includes('<img src=x'));
  assert.ok(!html.includes('title='));
});

test('unrecommendable shoe with no reasons shows the generic blocker text', () => {
  const html = V.renderShoes([{
    id: 'shoe_no_reason',
    nickname: '参数缺鞋',
    status: 'active',
    display_km: 10,
    remaining_km: null,
    lifeKm: null,
    life_km: null,
    specIncomplete: true,
    recommendationReasons: [],
  }]);
  assert.ok(html.includes('<summary>不参与推荐</summary>'));
  assert.ok(html.includes('参数不完整，暂不参与推荐'));
});

test('match card shows exclusion reasons for unrecommendable model', () => {
  const html = V.renderShoeMatch({
    status: 'matched',
    model: {
      id: 'qiaodan.qf3pro',
      spec: { name: '强风3 PRO', traits: { cushion: 4 } },
      measurements: [],
      sources: [],
      recommendable: false,
      exclusion_reasons: ['型号置信度低', '六维评分不完整'],
    },
    candidates: [],
  });
  assert.ok(html.includes('不参与推荐'));
  assert.ok(html.includes('型号置信度低'));
});
