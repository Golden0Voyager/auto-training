/**
 * 小程序数据层冒烟测试（node 环境，stub 掉 wx）
 * 目的：在没有微信开发者工具的情况下，验证 derive / 选鞋 / 记录链路能跑通。
 * 运行：node mp/test/store.test.js
 * 干净克隆下 mp/miniprogram/utils/seed.js 不存在时，会先用公共种子自动生成。
 */

// --- 最小 wx stub ---
const mem = {};
global.wx = {
  getStorageSync: k => (k in mem ? mem[k] : ''),
  setStorageSync: (k, v) => { mem[k] = JSON.parse(JSON.stringify(v)); },
};

const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const utilsDir = path.join(__dirname, '../miniprogram/utils');
if (!fs.existsSync(path.join(utilsDir, 'seed.js'))) {
  execFileSync('sh', [path.join(__dirname, '../../scripts/sync-shared.sh')], {
    env: { ...process.env, SEED_PUBLIC_ONLY: '1' },
    stdio: 'inherit',
  });
}

const Seed = require(path.join(utilsDir, 'seed.js'));
const store = require(path.join(utilsDir, 'store.js'));
const V = require(path.join(utilsDir, 'view.js'));
const E = require(path.join(utilsDir, 'engine.js'));

let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('  \x1b[32m✓\x1b[0m ' + name + (extra ? '  ' + extra : '')); }
  else { fail++; console.log('  \x1b[31m✗\x1b[0m ' + name + (extra ? '  ' + extra : '')); }
}

console.log('\n== 1. 初始化 ==');
store.init();
const s = store.get();
ok('种子数据已灌入', s.shoes.length === 13, s.shoes.length + ' 双鞋');
ok('profile 完整', s.profile.weightKg === Seed.profile.weightKg && s.profile.weightKg > 0,
  s.profile.weightKg + 'kg');

console.log('\n== 2. derive ==');
const d = store.derive();
ok('VDOT 在合理区间', d.vdot > 35 && d.vdot < 60, 'vdot=' + d.vdot + '（PB ' + d.cal.pbVdot + '）');
const eOverride = Seed.profile.paceOverrides.E;
ok('E 配速采用实测覆盖且 fast<slow', d.paces.E.fast === eOverride.fast && d.paces.E.slow === eOverride.slow && d.paces.E.source === '实测' && d.paces.E.fast < d.paces.E.slow,
  V.pace(d.paces.E.fast) + '–' + V.pace(d.paces.E.slow));
const targetPace = s.planCfg.targetTimeSec / (E.DIST_M[s.planCfg.raceDistance] / 1000);
ok('M 配速按目标成绩 ±2 秒覆盖', Math.abs(d.paces.M.fast - (targetPace - 2)) < 1e-9 && Math.abs(d.paces.M.slow - (targetPace + 2)) < 1e-9 && d.paces.M.source === '目标成绩',
  V.pace(d.paces.M.fast) + '–' + V.pace(d.paces.M.slow));
ok('配速区间带 label', typeof d.paces.E.label === 'string' && typeof d.paces.M.label === 'string',
  d.paces.E.label + ' / ' + d.paces.M.label);
ok('课表生成', d.plan.weeks.length === 5, d.plan.weeks.length + ' 周');
ok('当前周存在', !!d.currentWeek, 'W' + d.currentWeek.index + ' ' + d.currentWeek.phase);
ok('目标可行性含双口径', !!d.goal && !!d.goal.anchorPredicted,
  'verdict=' + d.goal.verdict);

console.log('\n== 3. 选鞋 ==');
const longSess = (() => {
  for (const w of d.plan.weeks) for (const x of w.sessions) if (x.type === 'LONG') return x;
  return null;
})();
const res = store.shoesFor(longSess);
ok('长距离有推荐', res.picks.length > 0,
  res.picks.map(p => p.shoe.name + '(' + p.score + ')').join(' > '));
const strideSess = (() => {
  for (const w of d.plan.weeks) for (const x of w.sessions) if (x.type === 'STRIDES') return x;
  return null;
})();
const r2 = store.shoesFor(strideSess);
ok('神经激活有推荐且分数有效',
  r2.picks.length > 0 && Number.isFinite(r2.picks[0].score) && r2.picks[0].score > 0,
  r2.picks[0] ? r2.picks[0].shoe.name + '(' + r2.picks[0].score + ')' : '无');

console.log('\n== 4. view 层格式化 ==');
const dv = V.dayView(longSess, store);
ok('dayView 可渲染', typeof dv.distText === 'string' && dv.shoes.length > 0,
  dv.dow + ' ' + dv.distText + ' @ ' + dv.paceText);
const qf = s.shoes.find(x => x.id === 'qf3tr');
const sv = V.shoeView(qf);
ok('shoeView 磨损正确', sv.wearPct === Math.round(qf.mileage / qf.lifeKm * 100)
  && sv.remaining === Math.round(qf.lifeKm - qf.mileage),
  sv.name + ' ' + sv.wearPct + '% 剩 ' + sv.remaining + 'km');

console.log('\n== 5. 写入与持久化 ==');
const d2 = store.derive();
const w1 = d2.plan.weeks[0];
const scoredSess = w1.sessions.find(x => x.type !== 'REST');
store.saveLog(scoredSess.date, { distance: 6.5, paceSec: 320, avgHr: 138, hrBelt: true, note: '' });
ok('记录写入', !!store.get().logs[scoredSess.date], '6.5km @ ' + scoredSess.date);
const sc = E.scoreWeek(w1, store.get().logs);
ok('周评分可计算', sc.total != null, '总分 ' + sc.total);

const beforeMileage = store.get().shoes.find(x => x.id === 'qf3tr').mileage;
store.addMileage('qf3tr', 10);
const after = store.get().shoes.find(x => x.id === 'qf3tr');
ok('加里程生效', after.mileage === Math.round((beforeMileage + 10) * 10) / 10,
  after.mileage + ' km → ' + Math.round(E.shoeWear(after).pct) + '%');

store.updateProfile({ weightKg: 72.5 });
ok('改档案触发重算', store.get().profile.weightKg === 72.5, '72.5kg');

console.log('\n== 6. 导出 ==');
const json = store.exportJson();
ok('导出 JSON 可解析', (() => { try { JSON.parse(json); return true; } catch (e) { return false; } })(),
  Math.round(json.length / 1024) + ' KB');
ok('导出含用户改动', json.indexOf(String(after.mileage)) >= 0);

console.log('\n== 7. 受控锚点夹具校准 ==');
const savedAnchor = s.anchor ? JSON.parse(JSON.stringify(s.anchor)) : null;
store.updateAnchor({ kind: 'mp', paceSec: 270, avgHr: 155, date: '2026-10-25', note: '测试受控锚点' });
const dAnchor = store.derive();
ok('受控锚点走锚点校准且 VDOT 等于锚点 VDOT',
  dAnchor.cal.method === 'anchor' && dAnchor.cal.anchorVdot != null && Math.abs(dAnchor.vdot - dAnchor.cal.anchorVdot) < 1e-9,
  'vdot=' + dAnchor.vdot + ' method=' + dAnchor.cal.method);
store.updateAnchor(savedAnchor);

console.log('\n----------------------------------------');
console.log(fail === 0 ? '\x1b[32m全部通过 (' + pass + ')\x1b[0m' : '\x1b[31m' + fail + ' 项失败\x1b[0m / 通过 ' + pass);
process.exit(fail === 0 ? 0 : 1);
