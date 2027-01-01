const test = require('node:test');
const assert = require('node:assert');

const fs = require('node:fs');
const path = require('node:path');

const Adapter = require('../shoe-adapter.js');
const Matrix = require('../matrix.js');
const Engine = require('../../../assets/engine.js');

const catalog = [
  {
    id: 'plaid2', name: '飞影 Plaid 2.0', category: 'A', surface: 'road',
    lifeKm: 650, paceSweet: { fast: 210, slow: 270 }, paceUsable: { fast: 205, slow: 285 },
    maxDistanceKm: 42, minCadence: 185,
    traits: { cushion: 4, stability: 3, propulsion: 5, responsiveness: 5, durability: 4, weight: 5 },
  },
  {
    id: 'ct7', name: '李宁赤兔 7', category: 'C', surface: 'road',
    lifeKm: 800, paceSweet: { fast: 300, slow: 360 }, paceUsable: { fast: 290, slow: 380 },
    maxDistanceKm: 30,
    traits: { cushion: 4, stability: 4, propulsion: 2, responsiveness: 2, durability: 5, weight: 3 },
  },
  {
    id: 'c202v6', name: 'C202 6代', category: 'B', surface: 'road',
    lifeKm: 650, paceSweet: { fast: 270, slow: 330 }, paceUsable: { fast: 240, slow: 360 },
    maxDistanceKm: 42,
    traits: { cushion: 4, stability: 5, propulsion: 3, responsiveness: 3, durability: 3, weight: 4 },
  },
  {
    id: 'xk2000', name: '2000公里 2代', category: 'E', surface: 'road',
    lifeKm: 1000, paceSweet: { fast: 270, slow: 390 }, paceUsable: { fast: 260, slow: 405 },
    maxDistanceKm: 20,
    traits: { cushion: 2, stability: 3, propulsion: 1, responsiveness: 2, durability: 5, weight: 3 },
    notFor: ['R'],
  },
  {
    id: 'qf3tr', name: '强风3 TR', category: 'C', surface: 'road',
    lifeKm: 643, paceSweet: { fast: 330, slow: 420 }, paceUsable: { fast: 310, slow: 450 },
    maxDistanceKm: 10,
    traits: { cushion: 4, stability: 2, propulsion: 1, responsiveness: 2, durability: 3, weight: 3 },
    notFor: [],
  },
  {
    id: 'qf2pro', name: '强风2 PRO', category: 'B', surface: 'road',
    lifeKm: 643, paceSweet: { fast: 270, slow: 330 }, paceUsable: { fast: 210, slow: 420 },
    maxDistanceKm: 21,
    traits: { cushion: 2, stability: 5, propulsion: 3, responsiveness: 3, durability: 4, weight: 4 },
    notFor: [],
  },
  {
    id: 'yttc3', name: '一体成型 3代', category: 'C', surface: 'road',
    lifeKm: 800, paceSweet: { fast: 270, slow: 390 }, paceUsable: { fast: 260, slow: 405 },
    maxDistanceKm: 25,
    traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 3, durability: 2, weight: 4 },
    notFor: [],
  },
];

function apiShoe(overrides) {
  return Object.assign({
    id: 'shoe_1',
    nickname: '飞影 Plaid 2.0',
    display_km: 600,
    computed_km: 600,
    provider_km: 600,
    life_km: 650,
    status: 'active',
    rating: 5,
    mileage_conflict: false,
  }, overrides);
}

test('adapter maps API row to engine shoe and preserves wear/status', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ status: 'retired' }), catalog);
  assert.equal(shoe.id, 'shoe_1');
  assert.equal(shoe.retired, true);
  assert.equal(shoe.category, 'A');
  assert.equal(shoe.mileage, 600);
  assert.equal(shoe.lifeKm, 650);
  assert.equal(shoe.paceSweet.fast, 210);
});

test('adapter matches a shortened Garmin name against the catalog', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ nickname: '赤兔 7', life_km: 800 }), catalog);
  assert.equal(shoe.category, 'C');
  assert.equal(shoe.paceSweet.slow, 360);
});

test('adapter matches brand-prefixed and version-punctuated Garmin names', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ nickname: 'Li-Ning 赤兔 v7.0', life_km: 1000 }), catalog);
  assert.equal(shoe.category, 'C');
  assert.equal(shoe.maxDistanceKm, 30);
  assert.equal(shoe.lifeKm, 800);
});

test('prefix matching attaches C202 and 2000km specs', () => {
  const c202 = Adapter.toEngineShoe(apiShoe({ nickname: 'Anta C 202 V6 涅槃色 43' }), catalog);
  assert.equal(c202.category, 'B');
  assert.ok(c202.preferredFor.includes('LONG'));
  assert.ok(c202.notFor.includes('E'));

  const xk = Adapter.toEngineShoe(apiShoe({ nickname: 'Xtep 特步 2000km V2 亮蓝 42' }), catalog);
  assert.equal(xk.category, 'E');
  assert.ok(xk.notFor.includes('R'));

  const qf = Adapter.toEngineShoe(apiShoe({ nickname: 'Qiandan 强风 3.0 TR 樱花粉 42.5' }), catalog);
  assert.ok(qf.preferredFor.includes('RECOVERY'));

  const qf2 = Adapter.toEngineShoe(apiShoe({ nickname: 'Qiandan 强风 2.0 PRO 白/荧光亮黄 42.5' }), catalog);
  assert.ok(qf2.notFor.includes('LONG'));
  assert.ok(qf2.notFor.includes('E'));

  const yt = Adapter.toEngineShoe(apiShoe({ nickname: 'Xtep 特步 一体成型 V3 势如破竹 42' }), catalog);
  assert.ok(yt.notFor.includes('R'));

  const plaid = Adapter.toEngineShoe(apiShoe({ nickname: 'Qiaodan 飞影 Plaid 2.0 耀火红/冰蓝 43' }), catalog);
  assert.ok(plaid.preferredFor.includes('RACE'));
  assert.ok(plaid.topFor.includes('RACE'));

  assert.ok(xk.preferredFor.includes('E'));

  const bylb = Adapter.toEngineShoe(apiShoe({ nickname: 'Anta 柏油路霸 V2 荧光黄 43' }), catalog);
  assert.ok(bylb.usageTags.includes('通勤'));
  assert.ok(bylb.usageTags.includes('健身房'));
});

test('short generic nickname does not inherit an unrelated shoe preference', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ nickname: '鞋' }), catalog);
  assert.deepEqual(shoe.usageTags || [], []);
  assert.deepEqual(shoe.topFor || [], []);
});

test('adapter falls back to conservative defaults for unknown shoes', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ nickname: '未知品牌 1 代' }), catalog);
  assert.equal(shoe.category, 'C');
  assert.equal(shoe.surface, 'road');
  assert.equal(shoe.traits.cushion, 3);
});

test('catalog life wins unless the user manually overrode life', () => {
  const fromCatalog = Adapter.toEngineShoe(apiShoe({ life_km: 1000, life_km_manual: 0 }), catalog);
  assert.equal(fromCatalog.lifeKm, 650);

  const manual = Adapter.toEngineShoe(apiShoe({ life_km: 1000, life_km_manual: 1 }), catalog);
  assert.equal(manual.lifeKm, 1000);
});

test('retired API shoe is excluded by the real matrix path', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const engineShoes = Adapter.toEngineShoes([apiShoe({ status: 'retired' })], catalog);
  const matrix = Matrix.buildMatrix(engineShoes, profile);
  const picked = matrix.roles.flatMap((role) => role.picks.map((pick) => pick.shoe.id));
  assert.ok(!picked.includes('shoe_1'));
});

test('one active shoe still leaves genuine gaps', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const engineShoes = Adapter.toEngineShoes([apiShoe({})], catalog);
  const matrix = Matrix.buildMatrix(engineShoes, profile);
  assert.ok(matrix.roles.some((role) => role.status === 'gap'));
  assert.ok(matrix.roles.every((role) => role.picks.every((pick) => pick.shoe.id === 'shoe_1')));
});

test('adapter prefers authoritative backend model over fuzzy catalog', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '用户自定义昵称',
    life_km_manual: 1,
    model: {
      spec: {
        id: 'qiaodan.pb4', name: '飞影 PB 4.0', brand: 'Qiaodan', category: 'A', surface: 'road',
        lifeKm: 800, paceSweet: { fast: 240, slow: 330 }, paceUsable: { fast: 235, slow: 340 },
        maxDistanceKm: 42, traits: { cushion: 4, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 },
      },
    },
  }), []);
  assert.equal(shoe.name, '用户自定义昵称');
  assert.equal(shoe.brand, 'Qiaodan');
  assert.equal(shoe.lifeKm, 650, '用户手工寿命仍优先');
  assert.equal(shoe.paceSweet.fast, 240);
  assert.equal(shoe.matchStatus, 'matched');
});

test('adapter marks legacy catalog fallback as unmatched', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ nickname: '赤兔 7' }), catalog);
  assert.equal(shoe.matchStatus, 'unmatched');
  assert.equal(shoe.category, 'C');
});

test('manual life overrides linked catalog effective life for wear consumers', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '柏油路霸 2',
    display_km: 400,
    life_km: 1000,
    life_km_manual: 1,
    model: {
      spec: {
        id: 'anta.bylb2', name: '柏油路霸 2', brand: 'Anta', category: 'D', surface: 'road',
        lifeKm: 300, effectiveLifeKm: 300, maxDistanceKm: 25,
      },
    },
  }), []);
  assert.equal(shoe.lifeKm, 1000);
  assert.equal(shoe.effectiveLifeKm, null);
  const wear = Engine.shoeWear(shoe);
  assert.equal(wear.lifeKm, 1000);
  assert.equal(wear.remainingKm, 600);
});

test('authoritative model keeps personal race priority for matrix ordering', () => {
  const profile = {
    paces: Matrix.defaultPaces(),
    cadence: 176,
    overpronation: false,
    goal: { type: 'race', race_distance: 'half', target_time: '1:40:00' },
  };
  const plaidSpec = {
    id: 'qiaodan.plaid2', name: '飞影 Plaid 2.0', brand: 'Qiaodan', category: 'A',
    surface: 'road', lifeKm: 650, effectiveLifeKm: 650,
    paceSweet: { fast: 210, slow: 270 }, paceUsable: { fast: 205, slow: 285 },
    maxDistanceKm: 42,
    traits: { cushion: 4, stability: 3, propulsion: 5, responsiveness: 5, durability: 4, weight: 5 },
    preferredFor: ['RACE'], notFor: [],
  };
  const pb4Spec = {
    id: 'qiaodan.pb4', name: '飞影 PB 4.0', brand: 'Qiaodan', category: 'A',
    surface: 'road', lifeKm: 800, effectiveLifeKm: 800,
    paceSweet: { fast: 240, slow: 330 }, paceUsable: { fast: 235, slow: 340 },
    maxDistanceKm: 42,
    traits: { cushion: 4, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 },
    preferredFor: ['LONG'], notFor: [],
  };
  const plaid = Adapter.toEngineShoe(apiShoe({
    id: 'shoe_plaid', nickname: '比赛鞋', display_km: 100,
    model: { spec: plaidSpec },
  }), []);
  const pb4 = Adapter.toEngineShoe(apiShoe({
    id: 'shoe_pb4', nickname: '训练鞋', display_km: 100,
    model: { spec: pb4Spec },
  }), []);
  assert.ok(plaid.topFor.includes('RACE'));
  const race = Matrix.recommendForSession('RACE', [plaid, pb4], profile);
  assert.equal(race.picks[0].shoe.id, 'shoe_plaid');
});


function loadCsvModel(modelId) {
  const file = path.join(__dirname, '../../server/boxgrid/data/shoe_catalog/shoe_models.csv');
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  const header = lines[0].split(',');
  const cols = lines.slice(1).map((line) => line.split(',')).find((row) => row[0] === modelId);
  const record = {};
  header.forEach((key, index) => { record[key] = cols[index]; });
  return {
    id: record.model_id,
    name: record.display_name,
    brand: record.brand_name,
    category: record.category,
    surface: record.surface,
    lifeKm: Number(record.life_km_max),
    paceSweet: { fast: Number(record.pace_sweet_fast_s), slow: Number(record.pace_sweet_slow_s) },
    paceUsable: { fast: Number(record.pace_usable_fast_s), slow: Number(record.pace_usable_slow_s) },
    maxDistanceKm: Number(record.max_distance_km),
    traits: {
      cushion: Number(record.cushion), stability: Number(record.stability),
      propulsion: Number(record.propulsion), responsiveness: Number(record.responsiveness),
      durability: Number(record.durability), weight: Number(record.weight_score),
    },
    preferredFor: record.preferred_for.split('|').filter(Boolean),
    notFor: record.not_for.split('|').filter(Boolean),
  };
}

test('csv scenes keep a worn qf3tr out of quality roles', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const spec = loadCsvModel('qiaodan.qf3tr');
  const engineShoe = Adapter.toEngineShoe(apiShoe({
    nickname: '强风3 TR',
    display_km: 640,
    life_km: 900,
    model: { spec: spec },
  }), []);
  const matrix = Matrix.buildMatrix([engineShoe], profile);
  const picked = matrix.roles
    .filter((role) => role.picks.some((pick) => pick.shoe.id === 'shoe_1'))
    .map((role) => role.key);
  assert.ok(!picked.includes('TEMPO'), picked.join(','));
  assert.ok(!picked.includes('SPEED'), picked.join(','));
  assert.ok(!picked.includes('RACE'), picked.join(','));
  assert.ok(picked.includes('DAILY'), picked.join(','));
});

test('authoritative model with blank traits is marked incomplete', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '飞影 PB 5.0',
    model: {
      spec: {
        id: 'qiaodan.pb5', name: '飞影 PB 5.0', brand: 'Qiaodan', category: 'A', surface: 'road',
        traits: null,
      },
    },
  }), []);
  assert.equal(shoe.traits, null);
  assert.equal(shoe.specIncomplete, true);
  assert.equal(shoe.matchStatus, 'matched');
});

test('legacy fallback still uses default traits', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({ nickname: '未知鞋' }), catalog);
  assert.equal(shoe.specIncomplete, false);
  assert.equal(shoe.traits.cushion, 3);
});

test('incomplete shoes are excluded from matrix recommendations with a reason', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '飞影 PB 5.0',
    id: 'shoe_pb5',
    model: { spec: { id: 'qiaodan.pb5', name: '飞影 PB 5.0', category: 'A', surface: 'road', traits: null } },
  }), []);
  const matrix = Matrix.buildMatrix([shoe], profile);
  const picked = matrix.roles.flatMap((role) => role.picks.map((pick) => pick.shoe.id));
  assert.deepEqual(picked, []);
  const daily = matrix.roles.find((role) => role.key === 'DAILY');
  const excluded = daily.excluded.find((item) => item.shoe.id === 'shoe_pb5');
  assert.ok(excluded, 'incomplete shoe must appear in excluded');
  assert.equal(excluded.reason, '参数不完整，暂不参与推荐');
});

test('partial trait scores are marked incomplete and excluded from matrix', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const partial = {
    id: 'qiaodan.pb5', name: '飞影 PB 5.0', brand: 'Qiaodan', category: 'A', surface: 'road',
    lifeKm: 800,
    traits: { cushion: 4, propulsion: 5, responsiveness: 5, durability: 4, weight: 5 },
  };
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '飞影 PB 5.0',
    display_km: 10,
    model: { spec: partial },
  }), []);
  assert.equal(shoe.specIncomplete, true);
  assert.equal(shoe.traits.stability, undefined);
  assert.equal(shoe.traits.cushion, 4);
  const matrix = Matrix.buildMatrix([shoe], profile);
  const picked = matrix.roles.flatMap((role) => role.picks.map((pick) => pick.shoe.id));
  assert.deepEqual(picked, []);
});

test('authoritative low-confidence model is not recommendable', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const spec = {
    id: 'qiaodan.qf3pro', name: '强风3 PRO', brand: 'Qiaodan', category: 'B', surface: 'road',
    weightG: 214, stackR: 32, stackF: 24, drop: 8, lifeKm: 900,
    paceSweet: { fast: 240, slow: 330 }, maxDistanceKm: 21,
    traits: { cushion: 4, stability: 3, propulsion: 4, responsiveness: 4, durability: 4, weight: 4 },
  };
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '强风3 PRO',
    model: {
      spec: spec,
      confidence: 'low',
      recommendable: false,
      exclusion_reasons: ['型号置信度低'],
    },
  }), []);
  assert.equal(shoe.specIncomplete, true);
  assert.deepEqual(shoe.recommendationReasons, ['型号置信度低']);
  const matrix = Matrix.buildMatrix([shoe], profile);
  const picked = matrix.roles.flatMap((role) => role.picks.map((pick) => pick.shoe.id));
  assert.deepEqual(picked, []);
  for (const role of matrix.roles) {
    const excluded = role.excluded.find((item) => item.shoe.id === 'shoe_1');
    assert.ok(excluded, 'low-confidence shoe must appear in excluded for ' + role.key);
    assert.equal(excluded.reason, '型号置信度低');
  }
});

test('low-confidence rejected match stays unlinked but blocked with reasons', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const shoe = Adapter.toEngineShoe(apiShoe({
    id: 'shoe_low',
    nickname: '强风3 PRO',
    model: null,
    rejected_match: {
      model_id: 'qiaodan.qf3pro',
      match_confidence: 'exact',
      model_confidence: 'low',
      recommendable: false,
      exclusion_reasons: ['型号置信度低', '六维评分不完整'],
    },
  }), []);
  assert.equal(shoe.matchStatus, 'unmatched');
  assert.equal(shoe.specIncomplete, true);
  assert.deepEqual(shoe.recommendationReasons, ['型号置信度低', '六维评分不完整']);
  const result = Matrix.recommendForSession('DAILY', [shoe], profile);
  assert.deepEqual(result.picks, []);
  const excluded = result.excluded.find((item) => item.shoe.id === 'shoe_low');
  assert.ok(excluded);
  assert.equal(excluded.reason, '型号置信度低、六维评分不完整');
});

test('authoritative invalid life is treated as unknown and blocked', () => {
  const values = [0, -100, NaN, Infinity];
  for (const value of values) {
    const shoe = Adapter.toEngineShoe(apiShoe({
      id: 'shoe_bad_life',
      nickname: '飞影 5.0',
      life_km: null,
      model: {
        spec: {
          id: 'qiaodan.fy5', name: '飞影 5.0', brand: 'Qiaodan', category: 'C', surface: 'road',
          lifeKm: value, effectiveLifeKm: value, traits: null,
        },
        confidence: 'high',
        recommendable: false,
        exclusion_reasons: ['参考寿命无效'],
      },
    }), []);
    assert.equal(shoe.lifeKm, null);
    assert.equal(shoe.effectiveLifeKm, null);
    assert.equal(shoe.specIncomplete, true);
    assert.ok(shoe.recommendationReasons.includes('参考寿命无效'));
  }
});

test('manual invalid life is blocked for linked and legacy shoes', () => {
  const profile = { paces: Matrix.defaultPaces(), cadence: 176, overpronation: false };
  const linkedSpec = {
    id: 'qiaodan.pb4', name: '飞影 PB 4.0', brand: 'Qiaodan', category: 'A', surface: 'road',
    lifeKm: 800, paceSweet: { fast: 240, slow: 330 }, paceUsable: { fast: 235, slow: 340 },
    maxDistanceKm: 42,
    traits: { cushion: 4, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 },
  };
  for (const linked of [true, false]) {
    const shoe = Adapter.toEngineShoe(apiShoe({
      id: linked ? 'manual_bad_linked' : 'manual_bad_legacy',
      nickname: linked ? '飞影 PB 4.0' : '未知鞋',
      life_km: 0,
      life_km_manual: 1,
      model: linked ? { spec: linkedSpec, recommendable: true, exclusion_reasons: [] } : null,
    }), catalog);
    assert.equal(shoe.specIncomplete, true);
    assert.ok(shoe.recommendationReasons.includes('个人寿命无效'));
    const result = Matrix.recommendForSession('LONG', [shoe], profile);
    assert.deepEqual(result.picks, []);
    const excluded = result.excluded.find((item) => item.shoe.id === shoe.id);
    assert.ok(excluded);
    assert.equal(excluded.reason, '个人寿命无效');
  }
});

test('authoritative unknown life stays unknown', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '未知寿命',
    life_km: null,
    model: {
      spec: {
        id: 'qiaodan.fy5', name: '飞影 5.0', brand: 'Qiaodan', category: 'C', surface: 'road',
        lifeKm: null, traits: null,
      },
      confidence: 'low',
      recommendable: false,
      exclusion_reasons: ['参考寿命未知', '六维评分不完整'],
    },
  }), []);
  assert.equal(shoe.lifeKm, null);
  assert.ok(shoe.recommendationReasons.includes('参考寿命未知'));
});
