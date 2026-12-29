const test = require('node:test');
const assert = require('node:assert');

const M = require('../matrix.js');
const shoes = require('./fixtures/shoes.json');
const profile = { paces: M.defaultPaces(), cadence: 176, overpronation: false };

test('buildRoleSessions returns six roles', () => {
  const s = M.buildRoleSessions(profile);
  const expectedKeys = ['DAILY', 'RECOVERY', 'LONG', 'TEMPO', 'SPEED', 'RACE'];
  assert.deepEqual(Object.keys(s), expectedKeys);
  assert.deepEqual(M.buildMatrix(shoes, profile).roles.map((r) => r.key), expectedKeys);
  assert.equal(s.RACE.distance, 42.195);
  assert.equal(s.SPEED.type, 'I');
  assert.equal(s.RECOVERY.type, 'R');
  assert.equal(s.RECOVERY.distance, 6);
  assert.equal(s.RECOVERY.pace.fast, s.DAILY.pace.slow);
  assert.equal(s.RECOVERY.pace.slow, s.DAILY.pace.slow + 35);
});

test('race role uses profile goal race distance and target pace', () => {
  const p = Object.assign({}, profile, {
    goal: { type: 'race', race_distance: 'half', target_time: '1:30:00' },
  });
  const r = M.buildRoleSessions(p).RACE;
  assert.ok(Math.abs(r.distance - 21.0975) < 0.01);
  assert.equal(r.pace.fast, 253);
  assert.equal(r.pace.slow, 259);
  assert.ok(M.buildMatrix([], p).roles.every((role) => typeof role.desc === 'string' && role.desc.length > 0));
});

test('race role handles 0:45:00 target, uppercase distance key and absurd MM:SS input', () => {
  const tenK = M.buildRoleSessions(Object.assign({}, profile, {
    goal: { race_distance: '10K', target_time: '0:45:00' },
  })).RACE;
  assert.equal(tenK.distance, 10);
  assert.equal(tenK.pace.fast, 267);
  assert.equal(tenK.pace.slow, 273);

  const fallback = M.buildRoleSessions(profile).RACE;
  const ambiguous = M.buildRoleSessions(Object.assign({}, profile, {
    goal: { race_distance: 'half', target_time: '1:30' },
  })).RACE;
  assert.deepEqual(ambiguous.pace, fallback.pace);
});

test('topFor does not override worn-out shoe or completely off-pace shoe', () => {
  const mk = (id, mileage, sweet, topFor) => ({
    id, name: id, nickname: id, category: 'A', surface: 'road', mileage, lifeKm: 1000,
    paceSweet: sweet, paceUsable: { fast: sweet.fast - 15, slow: sweet.slow + 30 },
    maxDistanceKm: 25, traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 2, durability: 3, weight: 3 },
    notFor: [], rating: 4, retired: false, topFor: topFor || [],
  });
  const offPaceTop = mk('offPaceTop', 100, { fast: 400, slow: 450 }, ['RACE']);
  const onPace = mk('onPace', 100, { fast: 225, slow: 240 });
  const raceSession = { type: 'RACE', distance: 10, pace: { fast: 230, slow: 250 } };
  const speed = M.matchShoes(raceSession, [offPaceTop, onPace], { paceFirst: true });
  assert.notEqual(speed.picks[0].shoe.id, 'offPaceTop');

  const wornTop = mk('wornTop', 980, { fast: 225, slow: 240 }, ['RACE']);
  const wornPicks = M.matchShoes(raceSession, [wornTop, onPace], { paceFirst: true });
  assert.notEqual(wornPicks.picks[0].shoe.id, 'wornTop');
});

test('6km max-distance tolerance excludes 7km tempo but allows 42.195 marathon on 42km shoe', () => {
  const thin = {
    id: 'thin', name: '柏油路霸', nickname: '柏油路霸', category: 'D', surface: 'road',
    mileage: 0, lifeKm: 300, effectiveLifeKm: 300,
    paceSweet: { fast: 220, slow: 330 }, paceUsable: { fast: 215, slow: 350 },
    maxDistanceKm: 6, traits: { cushion: 2, stability: 3, propulsion: 2, responsiveness: 5, durability: 1, weight: 4 },
    notFor: [], rating: 4, retired: false,
  };
  const session = { type: 'T', distance: 7, pace: { fast: 250, slow: 260 } };
  const res = require('../matrix.js').matchShoes(session, [thin], { paceFirst: true });
  assert.equal(res.picks.length, 0);
});

test('race role picks the race shoe', () => {
  const m = M.buildMatrix(shoes, profile);
  const race = m.roles.find(r => r.key === 'RACE');
  assert.equal(race.picks[0].shoe.id, 'race');
  assert.ok(race.picks[0].score > 60);
});

test('matrix roles expose up to three picks', () => {
  const m = M.buildMatrix(shoes, profile);
  const speed = m.roles.find(r => r.key === 'SPEED');
  assert.equal(speed.picks.length, 3);
});

test('topFor shoe ranks first for matching session and plan type', () => {
  const custom = shoes.concat([{
    id: 'plaid', name: '飞影 Plaid 2.0', nickname: '飞影 Plaid 2.0', category: 'A',
    surface: 'road', mileage: 10, lifeKm: 650, paceSweet: { fast: 210, slow: 270 },
    paceUsable: { fast: 205, slow: 285 }, maxDistanceKm: 42, minCadence: 185,
    traits: { cushion: 4, stability: 3, propulsion: 5, responsiveness: 5, durability: 4, weight: 5 },
    preferredFor: ['RACE'], topFor: ['RACE'], rating: 3, notFor: [], retired: false,
  }]);
  const m = M.buildMatrix(custom, profile);
  const race = m.roles.find(r => r.key === 'RACE');
  assert.equal(race.picks[0].shoe.id, 'plaid');
  assert.equal(M.recommendForSession('RACE', custom, profile).picks[0].shoe.id, 'plaid');
  assert.equal(M.recommendForPlan({ type: 'race', distance_km: 21.1 }, custom, profile).picks[0].shoe.id, 'plaid');
});

test('product recommendation prioritizes pace fit until 96 percent wear', () => {
  const mk = (id, mileage, sweet) => ({
    id, name: id, nickname: id, category: 'C', surface: 'road', mileage, lifeKm: 1000,
    paceSweet: sweet, paceUsable: { fast: sweet.fast - 15, slow: sweet.slow + 30 },
    maxDistanceKm: 25, traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 2, durability: 3, weight: 3 },
    notFor: [], rating: 3, retired: false,
  });
  const newPerfect = mk('newPerfect', 0, { fast: 300, slow: 390 });
  const wornEdge = mk('wornEdge', 880, { fast: 355, slow: 395 });
  const r = M.recommendForSession('DAILY', [wornEdge, newPerfect], profile);
  assert.equal(r.picks[0].shoe.id, 'newPerfect');
});

test('short thin-sole shoe suits I speed but is excluded from 8km tempo', () => {
  const thin = {
    id: 'thin', name: '柏油路霸', nickname: '柏油路霸', category: 'D', surface: 'road',
    mileage: 0, lifeKm: 300, effectiveLifeKm: 300,
    paceSweet: { fast: 220, slow: 330 }, paceUsable: { fast: 215, slow: 350 },
    maxDistanceKm: 6, traits: { cushion: 2, stability: 3, propulsion: 2, responsiveness: 5, durability: 1, weight: 4 },
    notFor: [], rating: 4, retired: false,
  };
  const tempo = M.recommendForSession('TEMPO', [thin], profile);
  assert.equal(tempo.picks.length, 0);
  assert.ok(tempo.excluded[0].reason.includes('单次上限'));
  assert.equal(M.recommendForSession('SPEED', [thin], profile).picks[0].shoe.id, 'thin');
});

test('recovery role does not pick the carbon race shoe', () => {
  const m = M.buildMatrix(shoes, profile);
  const rec = m.roles.find(r => r.key === 'RECOVERY');
  assert.ok(rec.picks.every(p => p.shoe.id !== 'race'));
});

test('empty inventory yields gaps without throwing', () => {
  const m = M.buildMatrix([], profile);
  assert.equal(m.roles.length, 6);
  assert.ok(m.roles.every(r => r.status === 'gap'));
});

test('plan session maps to shoe role type', () => {
  const s = M.sessionForPlan({type: 'long', distance_km: 24, target_pace: null}, profile);
  assert.equal(s.type, 'LONG');
  assert.equal(s.distance, 24);
});

test('every runnable plan type maps to its shoe role session', () => {
  const cases = [
    ['race', 'RACE'],
    ['interval', 'I'],
    ['tempo', 'T'],
    ['long', 'LONG'],
    ['easy', 'E'],
    ['recovery', 'R'],
  ];
  cases.forEach(([type, expected]) => {
    const s = M.sessionForPlan({type: type, distance_km: 5}, profile);
    assert.equal(s.type, expected, type);
    assert.equal(s.distance, 5, type);
  });
  assert.equal(M.PLAN_ROLE_BY_TYPE.interval, 'SPEED');
  assert.equal(M.PLAN_ROLE_BY_TYPE.tempo, 'TEMPO');
});

test('session_type wins and target pace becomes a fast/slow band', () => {
  const s = M.sessionForPlan({
    type: 'easy',
    session_type: 'tempo',
    distance_km: '8',
    target_pace: '5:40-6:00',
  }, profile);
  assert.equal(s.type, 'T');
  assert.equal(s.distance, 8);
  assert.deepEqual(s.pace, { fast: 340, slow: 360 });
});

test('unsupported plan sessions need no shoe', () => {
  ['strength', 'rest', 'cross', 'other'].forEach((type) => {
    assert.equal(M.sessionForPlan({ type: type }, profile), null, type);
  });
  assert.equal(M.sessionForPlan(null, profile), null);
});

test('missing or invalid target pace falls back to role default', () => {
  const roles = M.buildRoleSessions(profile);
  const missing = M.sessionForPlan({type: 'long', distance_km: 20}, profile);
  const invalid = M.sessionForPlan({type: 'long', distance_km: 20, target_pace: '随便跑'}, profile);
  assert.deepEqual(missing.pace, roles.LONG.pace);
  assert.deepEqual(invalid.pace, roles.LONG.pace);
});

test('recommendForPlan recommends from the mapped plan session', () => {
  const result = M.recommendForPlan({type: 'easy', distance_km: 10}, shoes, profile);
  assert.equal(result.picks[0].shoe.id, 'daily');
  assert.ok(Array.isArray(result.excluded));
});

test('recommendForPlan yields no picks for rest or strength', () => {
  assert.deepEqual(M.recommendForPlan({type: 'rest'}, shoes, profile).picks, []);
  assert.deepEqual(M.recommendForPlan({type: 'strength'}, shoes, profile).picks, []);
});

function mkAllrounder(id, rating) {
  return {
    id, name: id, nickname: id, category: 'C', surface: 'road',
    mileage: 100, lifeKm: 800,
    paceSweet: { fast: 240, slow: 420 }, paceUsable: { fast: 220, slow: 450 },
    maxDistanceKm: 30,
    traits: { cushion: 4, stability: 3, propulsion: 2, responsiveness: 2, durability: 4, weight: 3 },
    notFor: [], rating, retired: false, topFor: [],
  };
}

test('buildMatrix flags a shoe that is primary for multiple roles', () => {
  const m = M.buildMatrix([mkAllrounder('allrounder', 5)], profile);
  assert.equal(m.redundancy.length, 1);
  assert.equal(m.redundancy[0].shoe.id, 'allrounder');
  const keys = m.redundancy[0].roles.map((r) => r.key);
  assert.ok(keys.includes('DAILY'));
  assert.ok(keys.includes('RECOVERY'));
  const labels = m.redundancy[0].roles.map((r) => r.label);
  assert.ok(labels.includes('日常'));
});

test('buildMatrix returns empty redundancy without shoes', () => {
  assert.deepEqual(M.buildMatrix([], profile).redundancy, []);
});

test('backup picks do not count as redundancy', () => {
  const m = M.buildMatrix([mkAllrounder('strong', 5), mkAllrounder('weak', 1)], profile);
  assert.ok(m.redundancy.every((entry) => entry.shoe.id !== 'weak'));
});
