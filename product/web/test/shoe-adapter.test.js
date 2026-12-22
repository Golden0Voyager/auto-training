const test = require('node:test');
const assert = require('node:assert');

const Adapter = require('../shoe-adapter.js');
const Matrix = require('../matrix.js');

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
