/**
 * 小程序数据层冒烟测试（node 环境，stub 掉 wx）
 * 目的：在没有微信开发者工具的情况下，验证 derive / 选鞋 / 记录链路能跑通。
 * 运行：node mp/test/store.test.js
 */

// --- 最小 wx stub ---
const mem = {};
global.wx = {
  getStorageSync: k => (k in mem ? mem[k] : ''),
  setStorageSync: (k, v) => { mem[k] = JSON.parse(JSON.stringify(v)); },
};

const path = require('path');
const store = require(path.join(__dirname, '../miniprogram/utils/store.js'));
const V = require(path.join(__dirname, '../miniprogram/utils/view.js'));
const E = require(path.join(__dirname, '../miniprogram/utils/engine.js'));

let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('  \x1b[32m✓\x1b[0m ' + name + (extra ? '  ' + extra : '')); }
  else { fail++; console.log('  \x1b[31m✗\x1b[0m ' + name + (extra ? '  ' + extra : '')); }
}

console.log('\n== 1. 初始化 ==');
store.init();
const s = store.get();
ok('种子数据已灌入', s.shoes.length === 13, s.shoes.length + ' 双鞋');
ok('profile 完整', s.profile.weightKg === 73.5, s.profile.weightKg + 'kg');

console.log('\n== 2. derive ==');
const d = store.derive();
ok('VDOT 用锚点校准', d.vdot > 53 && d.vdot < 56, 'vdot=' + d.vdot + '（PB ' + d.cal.pbVdot + '）');
ok('E 配速为实测值', d.paces.E.fast === 310 && d.paces.E.slow === 330,
  V.pace(d.paces.E.fast) + '–' + V.pace(d.paces.E.slow));
ok('M 配速为目标值', Math.abs(d.paces.M.fast - 252) <= 1,
  V.pace(d.paces.M.fast) + '–' + V.pace(d.paces.M.slow));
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
ok('神经激活选薄底鞋', r2.picks[0] && r2.picks[0].shoe.name.indexOf('柏油路霸') >= 0,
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
store.saveLog('2026-11-17', { distance: 6.5, paceSec: 320, avgHr: 138, hrBelt: true, note: '' });
ok('记录写入', !!store.get().logs['2026-11-17'], '6.5km');
const d2 = store.derive();
const w1 = d2.plan.weeks[0];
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

console.log('\n----------------------------------------');
console.log(fail === 0 ? '\x1b[32m全部通过 (' + pass + ')\x1b[0m' : '\x1b[31m' + fail + ' 项失败\x1b[0m / 通过 ' + pass);
process.exit(fail === 0 ? 0 : 1);
