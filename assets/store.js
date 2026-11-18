/* ============================================================================
 * store.js — 状态管理、持久化、派生计算
 * ========================================================================== */
(function (root) {
  'use strict';
  const E = root.Engine;
  const KEY = 'marathon-coach-state';
  const VERSION = 4;

  const listeners = [];
  let cache = null;

  const Store = {
    state: null,

    init() {
      let loaded = null;
      try {
        const raw = localStorage.getItem(KEY);
        if (raw) loaded = JSON.parse(raw);
      } catch (e) { console.warn('读取本地数据失败', e); }

      if (loaded && loaded.version === VERSION) {
        this.state = loaded;
      } else {
        this.state = this.freshState();
        if (loaded) {
          // 旧版本：尽量保留用户数据，模板类字段用新种子
          const keep = ['logs', 'shoes', 'pbs', 'profile', 'planCfg', 'anchor', 'recovery', 'bodyHistory'];
          keep.forEach(k => {
            if (!loaded[k]) return;
            if (k === 'profile') {
              // 合并而不是替换：新版本新增的字段（如 paceOverrides）要补上
              this.state.profile = Object.assign({}, this.state.profile, loaded.profile);
              if (!this.state.profile.paceOverrides) {
                this.state.profile.paceOverrides = JSON.parse(JSON.stringify(root.Seed.profile.paceOverrides));
              }
            } else {
              this.state[k] = loaded[k];
            }
          });
        }
        this.save();
      }
      return this.state;
    },

    freshState() {
      const S = root.Seed;
      return {
        version: VERSION,
        profile: JSON.parse(JSON.stringify(S.profile)),
        pbs: JSON.parse(JSON.stringify(S.pbs)),
        anchor: JSON.parse(JSON.stringify(S.anchor)),
        recovery: JSON.parse(JSON.stringify(S.recovery)),
        planCfg: JSON.parse(JSON.stringify(S.planCfg)),
        shoes: JSON.parse(JSON.stringify(S.shoes)),
        bodyHistory: JSON.parse(JSON.stringify(S.bodyHistory)),
        logs: {},
        settings: {
          llmEnabled: true,
          autoSelectShoe: true,
          paceDisplay: 'pace',
          cloud: null, // 发布时注入 {endpoint, publishableKey}
        },
        updatedAt: new Date().toISOString(),
      };
    },

    save() {
      this.state.updatedAt = new Date().toISOString();
      try {
        localStorage.setItem(KEY, JSON.stringify(this.state));
      } catch (e) { console.warn('保存失败', e); }
      cache = null;
      listeners.forEach(fn => fn(this.state));
    },

    subscribe(fn) { listeners.push(fn); return () => { const i = listeners.indexOf(fn); if (i >= 0) listeners.splice(i, 1); }; },

    reset() {
      this.state = this.freshState();
      this.save();
    },

    exportJson() {
      return JSON.stringify({
        app: 'marathon-coach',
        version: VERSION,
        exportedAt: new Date().toISOString(),
        data: this.state,
      }, null, 2);
    },

    importJson(text) {
      const obj = JSON.parse(text);
      const d = obj.data || obj;
      if (!d || !d.profile) throw new Error('文件格式不对：缺少 profile 字段');
      if (d.shoes) this.state.shoes = d.shoes;
      if (d.pbs) this.state.pbs = d.pbs;
      if (d.anchor) this.state.anchor = d.anchor;
      if (d.profile) this.state.profile = d.profile;
      if (d.planCfg) this.state.planCfg = d.planCfg;
      if (d.recovery) this.state.recovery = d.recovery;
      if (d.logs) this.state.logs = d.logs;
      if (d.bodyHistory) this.state.bodyHistory = d.bodyHistory;
      this.state.version = VERSION;
      this.save();
    },

    /**
     * 派生计算（有缓存）。所有视图都从这里取数，保证一致性。
     */
    derive() {
      if (cache) return cache;
      const s = this.state;
      const cal = E.calibrateVDOT({
        pbs: s.pbs,
        anchor: s.anchor,
        lthr: s.profile.lthr,
      });
      const vdot = cal.vdot || 45;
      const paces = E.pacesFromVDOT(vdot);

      // 实测配速覆盖：VDOT 是人群平均模型，个体耐力曲线偏离时以实测为准
      const ov = s.profile.paceOverrides || {};
      Object.keys(ov).forEach(k => {
        const o = ov[k];
        if (o && o.fast && o.slow && paces[k]) {
          paces[k] = { fast: o.fast, slow: o.slow, label: paces[k].label, source: '实测' };
        }
      });

      // 目标成绩覆盖 M 配速（目标是最强约束）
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
      // 当前周：优先取包含今天的一周，否则取第一周
      let currentWeek = plan.weeks.find(w => today >= w.startDate && today <= w.endDate) || plan.weeks[0];
      // 今日/下一课
      const flat = [];
      plan.weeks.forEach(w => w.sessions.forEach(x => flat.push({ week: w, session: x })));
      const nextSession = flat.find(x => x.session.date >= today && x.session.type !== 'REST') || null;
      const todaySessions = flat.filter(x => x.session.date === today);

      cache = {
        cal, vdot, paces, zones, goal, body, gate, plan, wear,
        today, currentWeek, nextSession, todaySessions, flat,
        weeksToRace: Math.max(0, Math.round(E.daysBetween(new Date(), E.parseYmd(cfg.raceDate)) / 7)),
      };
      return cache;
    },

    /** 某一天的鞋推荐（缓存到 session 上，避免重复计算） */
    shoesFor(session) {
      if (!session || session.type === 'REST') return { picks: [], excluded: [] };
      if (session.__shoeRes) return session.__shoeRes;
      const d = this.derive();
      const res = E.matchShoes(session, this.state.shoes, {
        cadence: this.state.profile.cadence,
        overPronation: this.state.profile.overPronation,
      });
      session.__shoeRes = res;
      return res;
    },

    /** 记录/更新一次训练日志 */
    logSession(date, log) {
      if (!log || (!log.distance && !log.note)) { delete this.state.logs[date]; }
      else this.state.logs[date] = log;
      this.save();
    },

    shoeById(id) { return this.state.shoes.find(s => s.id === id); },

    updateShoe(id, patch) {
      const sh = this.shoeById(id);
      if (!sh) return;
      Object.assign(sh, patch);
      this.save();
    },

    addShoe(shoe) {
      shoe.id = shoe.id || ('shoe-' + Date.now());
      this.state.shoes.push(shoe);
      this.save();
    },

    deleteShoe(id) {
      this.state.shoes = this.state.shoes.filter(s => s.id !== id);
      this.save();
    },
  };

  root.Store = Store;
})(typeof window !== 'undefined' ? window : globalThis);
