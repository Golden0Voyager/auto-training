/**
 * view.js — 把引擎数据转成 wxml 能直接渲染的形状
 * 小程序 WXML 不能调用函数（除个别），所有格式化必须在这里做完。
 */
const E = require('./engine.js');

const BADGE = {
  REST: 't-rest', R: 't-r', E: 't-e', T: 't-t', I: 't-i',
  MP: 't-mp', REP: 't-i', LONG: 't-long', MP_LONG: 't-long',
  STRIDES: 't-st', RACE: 't-race',
};

const pace = p => (p == null || !isFinite(p) ? '—' : E.fmtPace(p));
const time = t => (t == null ? '—' : E.fmtTime(t));
const num1 = v => (v == null || !isFinite(v) ? '—' : (Math.round(v * 10) / 10).toFixed(1));

function typeInfo(type) {
  const meta = E.SESSION_META[type] || {};
  return { label: meta.label || type, badge: BADGE[type] || 't-rest' };
}

function wearClass(pct) {
  return pct > 75 ? 'b' : pct > 55 ? 'w' : 'g';
}

/** 单日卡片：把 plan session 压成渲染对象 */
function dayView(sess, store) {
  const t = typeInfo(sess.type);
  const picks = sess.type === 'REST' ? [] : (store.shoesFor(sess).picks || []);
  const log = store.get().logs[sess.date] || null;
  const scored = log ? E.scoreSession(sess, log) : null;

  return {
    date: sess.date,
    dow: sess.dow,
    dateShort: sess.date.slice(5),
    type: sess.type,
    label: t.label,
    badge: t.badge,
    distance: sess.distance || 0,
    distText: sess.distance ? sess.distance + ' km' : '—',
    durationText: sess.durationMin ? Math.round(sess.durationMin) + ' min' : '',
    paceText: sess.pace ? pace(sess.pace.fast) + '–' + pace(sess.pace.slow) : '',
    purpose: sess.purpose || '',
    notes: sess.notes || [],
    sets: (sess.sets || []).map(x => ({
      label: x.label || (x.reps + '×' + x.dist + 'm'),
      paceText: x.pace ? pace(x.pace.fast) + '–' + pace(x.pace.slow) : '',
      rest: x.rest || '',
    })),
    shoes: picks.map((p, i) => ({
      rank: ['A', 'B', 'C'][i],
      name: p.shoe.name,
      cat: p.shoe.category,
      score: p.score,
      why: (p.reasons && p.reasons[0]) || (p.warnings && p.warnings[0]) || '',
    })),
    hasLog: !!log,
    logText: log ? '已记录 ' + log.distance + 'km' + (scored ? ' · ' + scored.score + '分' : '') : '',
    logScore: scored ? scored.score : null,
  };
}

/** 装备卡 */
function shoeView(sh) {
  const w = E.shoeWear(sh);
  const traits = E.TRAIT_KEYS.map(k => ({
    name: { cushion: '缓震', stability: '稳定', propulsion: '推进', responsiveness: '响应', durability: '耐久', weight: '轻量' }[k],
    value: (sh.traits && sh.traits[k]) || 0,
  }));

  return {
    id: sh.id,
    name: sh.name,
    brand: sh.brand || '',
    cat: sh.category,
    catLabel: (E.CATEGORY_RULES[sh.category] || {}).label || '',
    retired: !!sh.retired,
    size: sh.size,
    sweetText: sh.paceSweet ? pace(sh.paceSweet.fast) + '–' + pace(sh.paceSweet.slow) : '越野',
    dropText: sh.drop != null ? sh.drop + 'mm' : '',
    stackText: sh.stackR != null ? sh.stackR + 'mm' : '',
    weightText: sh.weightG ? sh.weightG + 'g' : '',
    maxDistText: sh.maxDistanceKm ? sh.maxDistanceKm + 'km' : '—',
    mileage: Math.round(sh.mileage || 0),
    wearPct: Math.round(w.pct),
    wearClass: wearClass(w.pct),
    remaining: w.remainingKm,
    lifeKm: w.lifeKm,
    traits,
    note: sh.note || '',
  };
}

module.exports = { BADGE, pace, time, num1, typeInfo, wearClass, dayView, shoeView };
