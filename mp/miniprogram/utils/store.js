/**
 * store.js — 小程序端数据层
 * 与 web 版 assets/store.js 保持同一套 derive 逻辑，只把 localStorage 换成 wx.setStorageSync。
 * 任何字段变动后必须调 persist()，它会把缓存置空，让下一次 derive 重算。
 */
const E = require('./engine.js');
const Seed = require('./seed.js');

const KEY = 'mc_state_v1';

let state = null;
let cache = null;

const copy = o => JSON.parse(JSON.stringify(o));

function freshState() {
  return {
    version: 1,
    profile: copy(Seed.profile),
    pbs: copy(Seed.pbs),
    anchor: copy(Seed.anchor),
    recovery: copy(Seed.recovery),
    planCfg: copy(Seed.planCfg),
    shoes: copy(Seed.shoes),
    logs: {},
    updatedAt: '',
  };
}

function init() {
  let loaded = null;
  try {
    loaded = wx.getStorageSync(KEY);
  } catch (e) {
    console.warn('[store] 读取失败', e);
  }
  if (loaded && loaded.version && loaded.profile) {
    state = loaded;
  } else {
    state = freshState();
    persist();
  }
  cache = null;
  return state;
}

function get() {
  if (!state) init();
  return state;
}

function persist() {
  try {
    state.updatedAt = new Date().toISOString();
    wx.setStorageSync(KEY, state);
  } catch (e) {
    console.error('[store] 保存失败', e);
  }
  cache = null;
}

/* ------------------------------------------------------------ 派生计算 */

function derive() {
  if (cache) return cache;

  const s = get();
  const cal = E.calibrateVDOT({
    pbs: s.pbs,
    anchor: s.anchor,
    lthr: s.profile.lthr,
  });
  const vdot = cal.vdot || 45;
  const paces = E.pacesFromVDOT(vdot);

  // 实测覆盖优先于模型
  const ov = s.profile.paceOverrides || {};
  Object.keys(ov).forEach(k => {
    const o = ov[k];
    if (o && o.fast && o.slow && paces[k]) {
      paces[k] = { fast: o.fast, slow: o.slow, label: paces[k].label, source: '实测' };
    }
  });

  const cfg = s.planCfg;
  let racePace = null;
  if (cfg.targetTimeSec) {
    racePace = cfg.targetTimeSec / (E.DIST_M[cfg.raceDistance] / 1000);
    paces.M = { fast: racePace - 2, slow: racePace + 2, label: 'M 马拉松', source: '目标成绩' };
  }

  const zones = E.hrZones({ lthr: s.profile.lthr });

  const goal = E.assessGoal({
    pbs: s.pbs,
    targetDistance: cfg.raceDistance,
    targetTimeSec: cfg.targetTimeSec,
    weeksAvailable: Math.max(1, Math.round(E.daysBetween(new Date(), E.parseYmd(cfg.raceDate)) / 7)),
    vdot,
  });

  const body = E.assessBody({
    weightKg: s.profile.weightKg,
    heightCm: s.profile.heightCm,
    bodyFatPct: s.profile.bodyFatPct,
    smi: s.profile.smi,
    ffmi: s.profile.ffmi,
    targetWeightKg: s.profile.targetWeightKg,
  });

  const gate = E.readinessGate({
    hrv: s.recovery.hrv,
    hrvBaselineLow: s.recovery.hrvBaselineLow,
    trainingStatus: s.recovery.trainingStatus,
    readinessScore: s.recovery.readinessScore,
    loadFocus: s.recovery.loadFocus,
  });

  const plan = E.generatePlan({
    raceDate: cfg.raceDate,
    raceDistance: cfg.raceDistance,
    targetTimeSec: cfg.targetTimeSec,
    startDate: cfg.startDate,
    startWeeklyKm: cfg.startWeeklyKm,
    runDays: cfg.runDays,
    vdot,
    paces,
    longRunCap: cfg.longRunCap,
  });

  const wear = E.projectWear(plan, s.shoes, {
    cadence: s.profile.cadence,
    overPronation: s.profile.overPronation,
  });

  const today = E.ymd(new Date());
  const currentWeek = plan.weeks.find(w => today >= w.startDate && today <= w.endDate) || plan.weeks[0];

  const flat = [];
  plan.weeks.forEach(w => w.sessions.forEach(x => flat.push({ week: w, session: x })));
  const nextSession = flat.find(x => x.session.date >= today && x.session.type !== 'REST') || null;

  cache = {
    cal, vdot, paces, zones, goal, body, gate, plan, wear,
    today, currentWeek, nextSession, flat,
    weeksToRace: Math.max(0, Math.round(E.daysBetween(new Date(), E.parseYmd(cfg.raceDate)) / 7)),
  };
  return cache;
}

/** 某课的选鞋结果，缓存在 session 对象上（plan 每次重建，缓存自然失效） */
function shoesFor(session) {
  if (!session || session.type === 'REST') return { picks: [], excluded: [] };
  if (session.__shoeRes) return session.__shoeRes;
  const s = get();
  const res = E.matchShoes(session, s.shoes, {
    cadence: s.profile.cadence,
    overPronation: s.profile.overPronation,
  });
  session.__shoeRes = res;
  return res;
}

/* ------------------------------------------------------------ 变更操作 */

const api = {
  init,
  get,
  derive,
  shoesFor,

  updateProfile(patch) {
    Object.assign(get().profile, patch);
    persist();
  },

  updateAnchor(anchor) {
    get().anchor = anchor;
    persist();
  },

  updatePlanCfg(patch) {
    Object.assign(get().planCfg, patch);
    persist();
  },

  updateRecovery(patch) {
    Object.assign(get().recovery, patch);
    persist();
  },

  upsertPb(pb) {
    const s = get();
    s.pbs = s.pbs.filter(x => x.distance !== pb.distance);
    s.pbs.push(pb);
    const order = { '5k': 0, '10k': 1, half: 2, marathon: 3 };
    s.pbs.sort((a, b) => order[a.distance] - order[b.distance]);
    persist();
  },

  deletePb(distance) {
    const s = get();
    s.pbs = s.pbs.filter(x => x.distance !== distance);
    persist();
  },

  updateShoe(id, patch) {
    const sh = get().shoes.find(x => x.id === id);
    if (!sh) return;
    Object.assign(sh, patch);
    persist();
  },

  addMileage(id, km) {
    const sh = get().shoes.find(x => x.id === id);
    if (!sh) return;
    sh.mileage = Math.round(((sh.mileage || 0) + km) * 10) / 10;
    persist();
    return sh;
  },

  toggleRetire(id) {
    const sh = get().shoes.find(x => x.id === id);
    if (!sh) return;
    sh.retired = !sh.retired;
    persist();
  },

  saveLog(date, log) {
    const s = get();
    if (!log || (!log.distance && !log.note)) delete s.logs[date];
    else s.logs[date] = log;
    persist();
  },

  reset() {
    state = freshState();
    persist();
  },

  exportJson() {
    return JSON.stringify({ app: 'auto_training', version: 1, exportedAt: new Date().toISOString(), data: get() }, null, 2);
  },

  importJson(text) {
    const obj = JSON.parse(text);
    const d = obj.data || obj;
    if (!d || !d.profile) throw new Error('文件格式不对：缺少 profile');
    state = Object.assign(freshState(), d);
    state.version = 1;
    persist();
  },
};

module.exports = api;
