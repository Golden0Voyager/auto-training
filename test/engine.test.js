/* 引擎单测：验证 VDOT、配速区间、课表生成、选鞋匹配的数值合理性 */
const E = require('../assets/engine.js');

let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('  \x1b[32m✓\x1b[0m ' + name + (extra ? '  ' + extra : '')); }
  else { fail++; console.log('  \x1b[31m✗\x1b[0m ' + name + (extra ? '  ' + extra : '')); }
}

console.log('\n== 1. VDOT 反算（与 Daniels 表对照）==');
const cases = [
  ['5K 20:00', '5k', 1200, 48, 51],
  ['10K 45:00', '10k', 2700, 44, 47],
  ['半马 1:40:00', 'half', 6000, 44, 47],
  ['全马 3:30:00', 'marathon', 12600, 43, 46],
];
cases.forEach(([label, d, t, lo, hi]) => {
  const v = E.vdotFromRace(E.DIST_M[d], t);
  ok(label + ' → VDOT', v >= lo && v <= hi, v.toFixed(1) + ' (期望 ' + lo + '~' + hi + ')');
});

console.log('\n== 2. VDOT → 配速区间（VDOT 50，Daniels 表参照）==');
const p = E.pacesFromVDOT(50);
const expect = { E: ['5:00', '5:30'], M: ['4:20', '4:35'], T: ['4:10', '4:20'], I: ['3:45', '3:58'], REP: ['3:30', '3:45'] };
Object.keys(expect).forEach(k => {
  const [f, s] = expect[k];
  const got = p[k];
  const inRange = got.fast >= E.parsePace(f) - 12 && got.fast <= E.parsePace(s) + 12;
  ok(k + ' 配速', inRange, E.fmtPace(got.fast) + '–' + E.fmtPace(got.slow) + ' (期望 ' + f + '–' + s + ')');
});

console.log('\n== 3. 多 PB 加权 ==');
const pbs = [
  { distance: '10k', timeSec: 43 * 60 + 52, date: '2025-12-14' },
  { distance: 'half', timeSec: 93 * 60 + 31, date: '2025-12-13' },
  { distance: 'marathon', timeSec: 3 * 3600 + 9 * 60 + 15, date: '2025-12-13' },
];
const wr = E.vdotFromPBs(pbs);
ok('加权 VDOT', wr.vdot > 46 && wr.vdot < 53, '=' + wr.vdot);
console.log('    明细: ' + wr.rows.map(r => r.label + ' ' + r.vdot).join(' | '));

console.log('\n== 4. 实测锚点校准（核心：PB 过时 vs 实测能力）==');
const cal = E.calibrateVDOT({
  pbs, lthr: 166,
  anchor: { kind: 'mp', paceSec: E.parsePace('4:13'), avgHr: 162, date: '2026-11-15', note: '24km 末段' },
});
ok('PB VDOT 约 49', cal.pbVdot > 47 && cal.pbVdot < 51, '=' + cal.pbVdot);
ok('锚点 VDOT 约 54', cal.anchorVdot > 52 && cal.anchorVdot < 56, '=' + cal.anchorVdot);
ok('默认以锚点为准', cal.method === 'anchor' && cal.vdot === cal.anchorVdot, 'vdot=' + cal.vdot);
ok('分歧被显式提示', !!cal.warning, cal.divergence + '%');
console.log('    ' + cal.warning);

console.log('\n== 5. 目标可行性（用校准后的 VDOT）==');
const g = E.assessGoal({
  pbs, targetDistance: 'marathon', targetTimeSec: 2 * 3600 + 58 * 60 + 30,
  weeksAvailable: 5, vdot: cal.vdot,
});
console.log('    PB 推算成绩: ' + E.fmtTime(g.predicted) + ' · 缺口 ' + g.gapPct + '% · ' + g.verdict);
ok('可行性判定可输出', ['feasible', 'challenging', 'high_risk', 'unrealistic', 'comfortable', 'conflict'].includes(g.verdict), g.verdict);

console.log('\n== 6. 课表生成（5 周 · 全马 · 5 天 · 11/17 起）==');
const plan = E.generatePlan({
  raceDate: '2026-12-20', raceDistance: 'marathon', targetTimeSec: 2 * 3600 + 58 * 60 + 30,
  startDate: '2026-11-17', startWeeklyKm: 48, runDays: 5, vdot: cal.vdot,
});
ok('周数 = 5', plan.weeks.length === 5, plan.weeks.length + ' 周');
ok('含 taper', plan.weeks.some(w => w.phase === 'taper'));
ok('含比赛日', plan.weeks.some(w => w.sessions.some(s => s.type === 'RACE')));
const totalKm = plan.weeks.reduce((a, w) => a + w.plannedKm, 0);
ok('总跑量合理', totalKm > 180 && totalKm < 420, totalKm + ' km');
ok('峰值周 ≤ 承载上限', Math.max(...plan.weeks.map(w => w.plannedKm)) <= plan.meta.capacityKm,
  Math.max(...plan.weeks.map(w => w.plannedKm)) + ' / ' + plan.meta.capacityKm + ' 承载');

console.log('\n  周次  阶段   计划  实际   结构');
plan.weeks.forEach(w => {
  const struct = w.sessions.map(s => s.type === 'REST' ? '·' : s.type).join(' ');
  console.log('  W' + w.index + '   ' + w.phase.padEnd(6) + String(w.plannedKm).padStart(4) + '  '
    + String(w.actualKm.toFixed(1)).padStart(5) + '  ' + struct);
  const long = w.sessions.find(s => s.type === 'LONG' || s.type === 'MP_LONG');
  if (long) console.log('        长距离 ' + long.distance + 'km · ' + E.fmtPace(long.pace.fast) + '–' + E.fmtPace(long.pace.slow)
    + (long.sets.length ? ' · ' + long.sets.map(s => s.label + s.dist + 'km').join(' + ') : ''));
});

console.log('\n== 7. 课表合理性硬检查 ==');
let errs = [];
plan.weeks.forEach(w => {
  if (w.plannedKm > plan.meta.capacityKm) errs.push('W' + w.index + ' 超承载');
  const deviation = Math.abs(w.actualKm - w.plannedKm) / w.plannedKm;
  if (deviation > 0.18) errs.push('W' + w.index + ' 课时合计(' + w.actualKm + ')偏离计划(' + w.plannedKm + ') ' + Math.round(deviation * 100) + '%');
  const long = w.sessions.find(s => ['LONG', 'MP_LONG'].includes(s.type));
  if (long && long.distance > 34) errs.push('W' + w.index + ' 长距离超 34km');
  w.sessions.forEach(s => {
    if (s.type === 'REST' && s.distance > 0) errs.push('W' + w.index + ' 休息日有距离');
    if (s.distance > 0 && (!s.pace || !isFinite(s.pace.fast))) errs.push('W' + w.index + ' ' + s.type + ' 缺配速');
    if (s.type === 'E' && s.distance > 14) errs.push('W' + w.index + ' E 课超 14km (' + s.distance + ')');
  });
});
for (let i = 1; i < plan.weeks.length; i++) {
  const a = plan.weeks[i - 1].plannedKm, b = plan.weeks[i].plannedKm;
  if ((b - a) / a > 0.15 && plan.weeks[i].phase !== 'taper') errs.push('W' + (i + 1) + ' 增幅过大');
}
ok('硬约束全部通过', errs.length === 0, errs.join('; ') || '无违规');

console.log('\n== 8. 选鞋匹配 ==');
const shoes = [
  { id: 's1', name: '飞影 Plaid 2.0', category: 'A', paceSweet: { fast: 210, slow: 270 }, paceUsable: { fast: 205, slow: 285 }, maxDistanceKm: 42, mileage: 0, lifeKm: 650, rating: 5, minCadence: 185, traits: { cushion: 4, stability: 3, propulsion: 5, responsiveness: 5, durability: 4, weight: 5 } },
  { id: 's2', name: '飞影 PB 4.0', category: 'A', paceSweet: { fast: 240, slow: 330 }, paceUsable: { fast: 235, slow: 340 }, maxDistanceKm: 42, mileage: 178.6, lifeKm: 643, rating: 5, traits: { cushion: 4, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 } },
  { id: 's3', name: 'C202 6代', category: 'B', paceSweet: { fast: 270, slow: 330 }, paceUsable: { fast: 240, slow: 360 }, maxDistanceKm: 42, mileage: 24, lifeKm: 650, rating: 5, traits: { cushion: 4, stability: 5, propulsion: 3, responsiveness: 3, durability: 3, weight: 4 } },
  { id: 's4', name: '强风2 PRO', category: 'B', paceSweet: { fast: 270, slow: 330 }, paceUsable: { fast: 210, slow: 420 }, maxDistanceKm: 21, mileage: 253.8, lifeKm: 643, rating: 3, traits: { cushion: 2, stability: 5, propulsion: 3, responsiveness: 3, durability: 4, weight: 4 } },
  { id: 's6', name: '李宁赤兔 7', category: 'C', paceSweet: { fast: 270, slow: 390 }, paceUsable: { fast: 260, slow: 420 }, maxDistanceKm: 15, mileage: 298.3, lifeKm: 643, rating: 3, traits: { cushion: 4, stability: 4, propulsion: 1, responsiveness: 2, durability: 5, weight: 2 } },
  { id: 's7', name: '一体成型 3代', category: 'C', paceSweet: { fast: 270, slow: 390 }, paceUsable: { fast: 260, slow: 420 }, maxDistanceKm: 25, mileage: 0, lifeKm: 800, rating: 4, traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 3, durability: 2, weight: 4 } },
  { id: 's8', name: '强风3 TR', category: 'C', paceSweet: { fast: 330, slow: 420 }, paceUsable: { fast: 310, slow: 460 }, maxDistanceKm: 10, mileage: 433.3, lifeKm: 643, rating: 4, traits: { cushion: 4, stability: 2, propulsion: 1, responsiveness: 2, durability: 3, weight: 3 } },
  { id: 's9', name: '柏油路霸 2', category: 'D', paceSweet: { fast: 220, slow: 330 }, paceUsable: { fast: 215, slow: 350 }, maxDistanceKm: 6, mileage: 0, lifeKm: 300, rating: 5, traits: { cushion: 2, stability: 3, propulsion: 2, responsiveness: 5, durability: 1, weight: 4 } },
  { id: 's10', name: '2000公里 2代', category: 'E', paceSweet: { fast: 270, slow: 390 }, paceUsable: { fast: 260, slow: 420 }, maxDistanceKm: 20, mileage: 91.6, lifeKm: 1000, rating: 4, traits: { cushion: 2, stability: 3, propulsion: 1, responsiveness: 2, durability: 5, weight: 3 } },
];

function findSession(type) {
  for (const w of plan.weeks) for (const s of w.sessions) if (s.type === type) return s;
  return null;
}

['E', 'T', 'MP', 'LONG', 'STRIDES', 'RACE'].forEach(t => {
  const s = findSession(t);
  if (!s) { console.log('  (无 ' + t + ' 课次)'); return; }
  const r = E.matchShoes(s, shoes, { cadence: 181 });
  const top = r.picks[0];
  const label = (E.SESSION_META[t] || {}).label || t;
  ok(label + ' ' + s.distance + 'km', !!top,
    top ? top.shoe.name + ' ' + top.score + '分' + (r.picks[1] ? ' > ' + r.picks[1].shoe.name + ' ' + r.picks[1].score : '') : '无可用鞋 / 排除 ' + r.excluded.length + ' 双');
  if (top) console.log('     ' + (top.reasons.join('；') || '—') + (top.warnings.length ? '  ⚠ ' + top.warnings.join('；') : ''));
});

console.log('\n== 9. 分类禁忌验证 ==');
const eSess = findSession('E');
const eRes = E.matchShoes(eSess, shoes, {});
ok('A 类不出现在有氧课候选', eRes.picks.every(x => x.shoe.category !== 'A'),
  eRes.picks.map(x => x.shoe.name + '(' + x.shoe.category + ')').join(' > '));
const raceSess = findSession('RACE');
const rRes = E.matchShoes(raceSess, shoes, {});
ok('C 类不出现在比赛候选', rRes.picks.every(x => x.shoe.category !== 'C'),
  rRes.picks.map(x => x.shoe.name + '(' + x.shoe.category + ')').join(' > '));

console.log('\n== 10. 全周期磨损推演 ==');
const proj = E.projectWear(plan, shoes, {});
console.log('  鞋款                  起始用量  本周期  合计用量  剩余    次数');
proj.summary.forEach(s => {
  const orig = shoes.find(x => x.id === s.id);
  console.log('  ' + s.name.padEnd(18) + String(Math.round(orig.mileage / (orig.lifeKm) * 100) + '%').padStart(8)
    + String(s.usedKm + 'km').padStart(9) + String(s.wearPct + '%').padStart(9)
    + String(s.remainingKm + 'km').padStart(9) + String(s.uses).padStart(6));
});
ok('推演有输出', proj.summary.length > 0, proj.summary.length + ' 双被使用');
ok('无「无可用鞋」事件', proj.events.filter(e => e.note === '无可用鞋').length === 0);

console.log('\n== 11. 训练状态门禁 ==');
const gate = E.readinessGate({ hrv: 43, hrvBaselineLow: 49, trainingStatus: 'Unproductive', readinessScore: 53, loadFocus: { focusPhrase: 'ANAEROBIC_SHORTAGE' } });
ok('低 HRV 触发降级', ['downgrade', 'stop'].includes(gate.level), gate.level + ' (score ' + gate.score + ')');
console.log('    ' + gate.action);

console.log('\n== 12. 单课评分 ==');
const ease = { date: 'x', type: 'E', distance: 10, pace: { fast: 305, slow: 331 }, hr: { high: 140 } };
const sc1 = E.scoreSession(ease, { distance: 13.34, paceSec: 317, avgHr: 142, hrBelt: true });
ok('超速+超心率 → 不达标', sc1.verdict !== 'ok', sc1.score + ' 分 · ' + sc1.notes.join('；'));
const sc2 = E.scoreSession(ease, { distance: 10.1, paceSec: 320, avgHr: 138, hrBelt: true });
ok('严格守心率 → 达标', sc2.verdict === 'ok', sc2.score + ' 分');

console.log('\n== 13. paceFirst 配速主导与 96% 寿命降级 ==');
(function () {
  const mk = (id, mileage, sweet) => ({
    id, name: id, category: 'C', surface: 'road', mileage, lifeKm: 1000,
    paceSweet: sweet, paceUsable: { fast: sweet.fast - 15, slow: sweet.slow + 30 },
    maxDistanceKm: 25, traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 2, durability: 3, weight: 3 },
    notFor: [], rating: 3,
  });
  const s = { type: 'E', distance: 10, pace: { fast: 300, slow: 330 } };
  const perfectNew = mk('perfectNew', 0, { fast: 290, slow: 340 });
  const edgeMid = mk('edgeMid', 550, { fast: 325, slow: 345 });
  const r1 = E.matchShoes(s, [edgeMid, perfectNew], { paceFirst: true });
  ok('paceFirst 全新甜区鞋优先于磨损55%甜区外鞋', r1.picks[0].shoe.id === 'perfectNew', r1.picks.map(p => p.shoe.id + ':' + p.score).join(' > '));
  ok('paceFirst 不再输出新鞋留关键课警告', !r1.picks[0].warnings.some(w => w.includes('全新鞋')), r1.picks[0].warnings.join('；'));

  const nearEnd = mk('nearEnd', 970, { fast: 290, slow: 340 });
  const r2 = E.matchShoes(s, [nearEnd, perfectNew], { paceFirst: true });
  ok('paceFirst 97% 寿命用量降级排后并提示 96%', r2.picks[0].shoe.id === 'perfectNew' && r2.picks[1].warnings.some(w => w.includes('96%')), r2.picks.map(p => p.shoe.id + ':' + p.score).join(' > '));
})();

console.log('\n== 14. 公开仓库覆盖机制文件检查 ==');
(function () {
  const fs = require('fs');
  const path = require('path');
  const html = fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8');
  const idxSeed = html.indexOf('assets/seed.js');
  const idxLocal = html.indexOf('assets/seed.local.js');
  const idxStore = html.indexOf('assets/store.js');
  ok('index.html: seed.local.js 在 seed.js 之后、store.js 之前',
    idxSeed >= 0 && idxLocal > idxSeed && idxStore > idxLocal,
    'seed@' + idxSeed + ' local@' + idxLocal + ' store@' + idxStore);
  const gi = fs.readFileSync(path.join(__dirname, '../.gitignore'), 'utf8');
  ok('.gitignore 含私有种子与小程序生成物规则',
    /^assets\/seed\.local\.js$/m.test(gi) && /^mp\/miniprogram\/utils\/seed\.js$/m.test(gi));
})();

console.log('\n----------------------------------------');
console.log(fail === 0 ? '\x1b[32m全部通过 (' + pass + ')\x1b[0m' : '\x1b[31m' + fail + ' 项失败\x1b[0m / 通过 ' + pass);
process.exit(fail === 0 ? 0 : 1);
