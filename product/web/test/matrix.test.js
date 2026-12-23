const test = require('node:test');
const assert = require('node:assert');

const M = require('../matrix.js');
const shoes = require('./fixtures/shoes.json');
const profile = { paces: M.defaultPaces(), cadence: 181, overpronation: false };

test('buildRoleSessions returns five roles', () => {
  const s = M.buildRoleSessions(profile);
  assert.deepEqual(Object.keys(s), ['RACE', 'SPEED', 'LONG', 'DAILY', 'RECOVERY']);
  assert.equal(s.RACE.distance, 42.195);
  assert.equal(s.SPEED.type, 'T');
  assert.equal(s.RECOVERY.type, 'R');
  assert.equal(s.RECOVERY.distance, 6);
});

test('race role picks the race shoe', () => {
  const m = M.buildMatrix(shoes, profile);
  const race = m.roles.find(r => r.key === 'RACE');
  assert.equal(race.picks[0].shoe.id, 'race');
  assert.ok(race.picks[0].score > 60);
});

test('recovery role does not pick the carbon race shoe', () => {
  const m = M.buildMatrix(shoes, profile);
  const rec = m.roles.find(r => r.key === 'RECOVERY');
  assert.ok(rec.picks.every(p => p.shoe.id !== 'race'));
});

test('empty inventory yields gaps without throwing', () => {
  const m = M.buildMatrix([], profile);
  assert.equal(m.roles.length, 5);
  assert.ok(m.roles.every(r => r.status === 'gap'));
});
