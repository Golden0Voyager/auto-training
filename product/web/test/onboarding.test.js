const test = require('node:test');
const assert = require('node:assert');

const O = require('../onboarding.js');

test('onboarding requires goal, improve and level', () => {
  assert.ok(O.validateStep(1, {}).length > 0);
  assert.deepEqual(O.validateStep(1, {goalType: 'general'}), []);
});

test('race goal requires a distance', () => {
  assert.ok(O.validateStep(1, {goalType: 'race'}).length > 0);
  assert.deepEqual(O.validateStep(1, {goalType: 'race', raceDistance: '10k'}), []);
  assert.ok(O.validateStep(1, {goalType: 'race', raceDistance: 'other'}).length > 0);
  assert.deepEqual(
    O.validateStep(1, {goalType: 'race', raceDistance: 'other', raceDistanceCustom: 15}),
    []
  );
  assert.ok(
    O.validateStep(1, {goalType: 'race', raceDistance: '10k', targetTime: 'abc'}).length > 0
  );
  assert.deepEqual(
    O.validateStep(1, {goalType: 'race', raceDistance: '10k', targetTime: '1:10:00'}),
    []
  );
});

test('improve step requires at least one direction', () => {
  assert.ok(O.validateStep(2, {}).length > 0);
  assert.deepEqual(O.validateStep(2, {improve: ['endurance']}), []);
  assert.ok(O.validateStep(2, {improve: ['other']}).length > 0);
  assert.deepEqual(O.validateStep(2, {improve: ['other'], improveOther: '爬坡'}), []);
  assert.deepEqual(O.validateStep(2, {improve: [], improveOther: '爬坡'}), []);
});

test('level step requires numbers and integer training days', () => {
  assert.ok(O.validateStep(3, {}).length > 0);
  assert.deepEqual(
    O.validateStep(3, {weeklyKm: 40, longestKm: 18, daysPerWeek: 4}),
    []
  );
  assert.ok(
    O.validateStep(3, {weeklyKm: 40, longestKm: 18, daysPerWeek: 2.5}).length > 0
  );
  assert.ok(
    O.validateStep(3, {weeklyKm: 40, longestKm: 18, daysPerWeek: 0}).length > 0
  );
  assert.ok(
    O.validateStep(3, {weeklyKm: 40, longestKm: 18, daysPerWeek: 8}).length > 0
  );
  assert.deepEqual(
    O.validateStep(3, {weeklyKm: '40', longestKm: '18', daysPerWeek: '4'}),
    []
  );
  assert.ok(
    O.validateStep(3, {weeklyKm: -1, longestKm: 18, daysPerWeek: 4}).length > 0
  );
  assert.ok(
    O.validateStep(3, {weeklyKm: 40, longestKm: '', daysPerWeek: 4}).length > 0
  );
  assert.ok(
    O.validateStep(3, {weeklyKm: true, longestKm: 18, daysPerWeek: 4}).length > 0
  );
});

test('PB inputs must be paired and well formed', () => {
  const base = {weeklyKm: 40, longestKm: 18, daysPerWeek: 4};
  assert.ok(O.validateStep(3, Object.assign({pbDistance: '10k'}, base)).length > 0);
  assert.ok(O.validateStep(3, Object.assign({pbTime: '45:00'}, base)).length > 0);
  assert.deepEqual(
    O.validateStep(3, Object.assign({pbDistance: '10k', pbTime: '45:00'}, base)),
    []
  );
  assert.ok(
    O.validateStep(3, Object.assign({pbDistance: '10k', pbTime: 'abc'}, base)).length > 0
  );
  assert.ok(
    O.validateStep(3, Object.assign({pbDistance: 'other', pbTime: '45:00'}, base)).length > 0
  );
  assert.deepEqual(
    O.validateStep(
      3,
      Object.assign(
        {pbDistance: 'other', pbDistanceCustom: 8, pbTime: '40:00'},
        base
      )
    ),
    []
  );
});

test('watch step is optional except when connecting', () => {
  assert.deepEqual(O.validateStep(4, {}), []);
  assert.deepEqual(O.validateStep(4, {garminToken: ''}), []);
  assert.ok(
    O.validateStep(4, {watchAction: 'connect', garminToken: ''}).length > 0
  );
  assert.ok(
    O.validateStep(4, {watchAction: 'connect', garminToken: '{"token": 1}'}).length > 0
  );
  assert.ok(
    O.validateStep(4, {watchAction: 'connect', garminToken: '{"token": 1}', garminRegion: 'mars'}).length > 0
  );
  assert.deepEqual(
    O.validateStep(4, {watchAction: 'connect', garminToken: '{"token": 1}', garminRegion: 'cn'}),
    []
  );
  assert.deepEqual(
    O.validateStep(4, {watchAction: 'connect', garminToken: '{"token": 1}', garminRegion: 'global'}),
    []
  );
});

test('buildProfile maps answers', () => {
  const p = O.buildProfile({goalType: 'race', raceDistance: '10k',
    improve: ['endurance'], weeklyKm: 40, longestKm: 18, daysPerWeek: 4});
  assert.equal(p.goal.type, 'race');
  assert.equal(p.goal.race_distance, '10k');
  assert.equal(p.level.weekly_km, 40);
  assert.equal(p.level.longest_km, 18);
  assert.equal(p.level.days_per_week, 4);
});

test('buildProfile sends numbers for numeric inputs', () => {
  const p = O.buildProfile({goalType: 'general', improve: ['speed'],
    weeklyKm: '42.5', longestKm: '20', daysPerWeek: '5', strength: true});
  assert.equal(p.level.weekly_km, 42.5);
  assert.equal(p.level.longest_km, 20);
  assert.equal(p.level.days_per_week, 5);
  assert.equal(typeof p.level.weekly_km, 'number');
  assert.equal(typeof p.level.days_per_week, 'number');
  assert.equal(Number.isInteger(p.level.days_per_week), true);
  assert.equal(p.goal.race_distance, undefined);
  assert.equal(p.level.strength, true);
});

test('buildProfile maps race extras, free text and PB', () => {
  const p = O.buildProfile({
    goalType: 'race', raceDistance: 'other', raceDistanceCustom: '15',
    raceDate: '2027-03-01', targetTime: '1:10:00',
    improve: ['race', 'other'], improveOther: '爬坡',
    weeklyKm: 50, longestKm: 25, daysPerWeek: 5,
    pbDistance: '10k', pbTime: '42:30',
  });
  assert.equal(p.goal.race_distance, 15);
  assert.equal(p.goal.race_date, '2027-03-01');
  assert.equal(p.goal.target_time, '1:10:00');
  assert.deepEqual(p.improve, ['race', 'other', '爬坡']);
  assert.equal(p.level.pb_distance_km, 10);
  assert.equal(p.level.pb_time_s, 2550);
});

test('buildProfile omits empty PB and accepts custom PB distance', () => {
  const p = O.buildProfile({goalType: 'general', improve: ['endurance'],
    weeklyKm: 30, longestKm: 12, daysPerWeek: 3});
  assert.equal(p.level.pb_distance_km, undefined);
  assert.equal(p.level.pb_time_s, undefined);

  const q = O.buildProfile({goalType: 'general', improve: ['endurance'],
    weeklyKm: 30, longestKm: 12, daysPerWeek: 3,
    pbDistance: 'other', pbDistanceCustom: '8', pbTime: '40:00'});
  assert.equal(q.level.pb_distance_km, 8);
  assert.equal(q.level.pb_time_s, 2400);
});

test('training method defaults to balanced and validates Hansons eligibility', () => {
  const base = {weeklyKm: 40, longestKm: 18, daysPerWeek: 5};
  assert.deepEqual(O.validateStep(3, base), []);  assert.deepEqual(
    O.validateStep(3, Object.assign({trainingMethod: 'balanced'}, base)),
    []
  );
  assert.ok(
    O.validateStep(3, Object.assign({trainingMethod: 'magic'}, base)).length > 0
  );
  assert.ok(
    O.validateStep(
      3,
      Object.assign({}, base, {trainingMethod: 'hansons', daysPerWeek: 4})
    ).length > 0
  );
  assert.ok(
    O.validateStep(
      3,
      Object.assign({}, base, {trainingMethod: 'hansons', weeklyKm: 20})
    ).length > 0
  );
  assert.deepEqual(
    O.validateStep(3, Object.assign({trainingMethod: 'hansons'}, base)),
    []
  );
});

test('recovery goal cannot choose Hansons method', () => {
  const base = {goalType: 'recovery', weeklyKm: 40, longestKm: 10, daysPerWeek: 5};
  const errors = O.validateStep(
    3, Object.assign({trainingMethod: 'hansons'}, base)
  );
  assert.ok(errors.length > 0);
  assert.ok(errors.some((message) => message.includes('通用均衡')));

  assert.deepEqual(
    O.validateStep(3, Object.assign({trainingMethod: 'balanced'}, base)),
    []
  );
  assert.deepEqual(
    O.validateStep(
      3,
      Object.assign({}, base, {goalType: 'general', trainingMethod: 'hansons'})
    ),
    []
  );
});

test('buildProfile sends training method with balanced default', () => {
  const plain = O.buildProfile({goalType: 'general', improve: [], weeklyKm: 30,
    longestKm: 12, daysPerWeek: 3});
  assert.equal(plain.training_method, 'balanced');
  const hansons = O.buildProfile({goalType: 'general', improve: [], weeklyKm: 40,
    longestKm: 18, daysPerWeek: 5, trainingMethod: 'hansons'});
  assert.equal(hansons.training_method, 'hansons');
});
