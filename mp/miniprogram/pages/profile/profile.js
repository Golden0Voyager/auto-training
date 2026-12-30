const store = require('../../utils/store.js');
const V = require('../../utils/view.js');
const E = require('../../utils/engine.js');

Page({
  data: {
    profile: {},
    plan: {},
    recovery: {},
    anchor: {},
    pbs: [],
    cal: {},
    pbOpen: false,
    pbForm: { distance: '10k', time: '', date: '' },
    distOptions: ['5k', '10k', 'half', 'marathon'],
    distLabels: ['5K', '10K', '半马', '全马'],
    distIndex: 1,
  },

  onShow() {
    this.refresh();
  },

  refresh() {
    const d = store.derive();
    const s = store.get();

    this.setData({
      profile: {
        heightCm: s.profile.heightCm,
        weightKg: s.profile.weightKg,
        bodyFatPct: s.profile.bodyFatPct,
        skeletalMuscleKg: s.profile.skeletalMuscleKg,
        restingHR: s.profile.restingHR,
        maxHR: s.profile.maxHR,
        lthr: s.profile.lthr,
        cadence: s.profile.cadence,
        overPronation: !!s.profile.overPronation,
      },
      plan: {
        raceName: s.planCfg.raceName,
        raceDate: s.planCfg.raceDate,
        targetTime: V.time(s.planCfg.targetTimeSec),
        startDate: s.planCfg.startDate,
        startWeeklyKm: s.planCfg.startWeeklyKm,
        runDays: s.planCfg.runDays,
        longRunCap: s.planCfg.longRunCap,
        raceDistance: s.planCfg.raceDistance,
      },
      recovery: {
        hrv: s.recovery.hrv,
        hrvBaselineLow: s.recovery.hrvBaselineLow,
        readinessScore: s.recovery.readinessScore,
        sleepScore: s.recovery.sleepScore,
        trainingStatus: s.recovery.trainingStatus,
      },
      anchor: {
        paceText: s.anchor && s.anchor.paceSec ? V.pace(s.anchor.paceSec) : '',
        avgHr: (s.anchor && s.anchor.avgHr) || '',
        note: (s.anchor && s.anchor.note) || '',
      },
      pbs: s.pbs.map(p => ({
        distance: p.distance,
        label: E.DIST_LABEL[p.distance] || p.distance,
        time: V.time(p.timeSec),
        pace: V.pace(p.timeSec / (E.DIST_M[p.distance] / 1000)),
        date: p.date || '',
      })),
      cal: {
        vdot: d.vdot,
        pbVdot: d.cal.pbVdot || '—',
        anchorVdot: d.cal.anchorVdot || null,
        warning: d.cal.warning || '',
        method: d.cal.method === 'anchor' ? '实测锚点' : 'PB 加权',
      },
    });
  },

  onInput(e) {
    const group = e.currentTarget.dataset.group;
    const field = e.currentTarget.dataset.field;
    const patch = {};
    patch[group + '.' + field] = e.detail.value;
    this.setData(patch);
  },

  onPronate(e) {
    this.setData({ 'profile.overPronation': e.detail.value });
  },

  saveProfile() {
    const p = this.data.profile;
    store.updateProfile({
      heightCm: Number(p.heightCm) || undefined,
      weightKg: Number(p.weightKg) || undefined,
      bodyFatPct: Number(p.bodyFatPct),
      skeletalMuscleKg: Number(p.skeletalMuscleKg),
      restingHR: Number(p.restingHR),
      maxHR: Number(p.maxHR),
      lthr: Number(p.lthr),
      cadence: Number(p.cadence),
      overPronation: !!p.overPronation,
    });
    getApp().refresh();
    this.refresh();
    wx.showToast({ title: '已保存并重算', icon: 'success' });
  },

  saveAnchor() {
    const a = this.data.anchor;
    if (!a.paceText) {
      wx.showToast({ title: '填一个锚点配速', icon: 'none' });
      return;
    }
    const sec = E.parsePace(a.paceText);
    if (!isFinite(sec)) {
      wx.showToast({ title: '配速格式如 4:15', icon: 'none' });
      return;
    }
    store.updateAnchor({
      kind: 'mp',
      paceSec: sec,
      avgHr: Number(a.avgHr) || null,
      date: E.ymd(new Date()),
      note: a.note || '',
    });
    getApp().refresh();
    this.refresh();
    wx.showToast({ title: '锚点已校准', icon: 'success' });
  },

  savePlan() {
    const p = this.data.plan;
    const t = E.parseTime(p.targetTime);
    if (!isFinite(t)) {
      wx.showToast({ title: '目标成绩如 3:30:00', icon: 'none' });
      return;
    }
    store.updatePlanCfg({
      raceName: p.raceName,
      raceDate: p.raceDate,
      targetTimeSec: t,
      startDate: p.startDate,
      startWeeklyKm: Number(p.startWeeklyKm) || undefined,
      runDays: Math.min(6, Math.max(4, Number(p.runDays) || 5)),
      longRunCap: Number(p.longRunCap) || undefined,
    });
    const d = getApp().refresh();
    this.refresh();
    wx.showToast({ title: '已重算 ' + d.plan.meta.totalPlannedKm + 'km', icon: 'none' });
  },

  saveRecovery() {
    const r = this.data.recovery;
    store.updateRecovery({
      hrv: Number(r.hrv),
      hrvBaselineLow: Number(r.hrvBaselineLow),
      readinessScore: Number(r.readinessScore),
      sleepScore: Number(r.sleepScore),
      trainingStatus: r.trainingStatus,
    });
    getApp().refresh();
    this.refresh();
    wx.showToast({ title: '已更新', icon: 'success' });
  },

  /* ---------- PB ---------- */

  openPb() {
    this.setData({ pbOpen: true, pbForm: { distance: '10k', time: '', date: '' }, distIndex: 1 });
  },
  closePb() {
    this.setData({ pbOpen: false });
  },
  noop() {},
  onPbTime(e) {
    this.setData({ 'pbForm.time': e.detail.value });
  },
  onPbDate(e) {
    this.setData({ 'pbForm.date': e.detail.value });
  },
  onPbDist(e) {
    const i = Number(e.detail.value);
    this.setData({ distIndex: i, 'pbForm.distance': this.data.distOptions[i] });
  },

  savePb() {
    const f = this.data.pbForm;
    const sec = E.parseTime(f.time);
    if (!isFinite(sec)) {
      wx.showToast({ title: '成绩格式如 1:40:00', icon: 'none' });
      return;
    }
    store.upsertPb({ distance: f.distance, timeSec: sec, date: f.date, source: '手动录入' });
    getApp().refresh();
    this.refresh();
    this.setData({ pbOpen: false });
    wx.showToast({ title: 'PB 已更新', icon: 'success' });
  },

  deletePb(e) {
    const dist = e.currentTarget.dataset.distance;
    wx.showModal({
      title: '删除 PB',
      content: '删掉这条成绩后能力校准会重新计算。',
      success: res => {
        if (!res.confirm) return;
        store.deletePb(dist);
        getApp().refresh();
        this.refresh();
      },
    });
  },

  /* ---------- 数据 ---------- */

  exportData() {
    const json = store.exportJson();
    wx.setClipboardData({
      data: json,
      success: () => wx.showModal({
        title: '已复制到剪贴板',
        content: '共 ' + Math.round(json.length / 1024) + ' KB。粘贴到备忘录或发给自己保存。',
        showCancel: false,
      }),
    });
  },

  resetData() {
    wx.showModal({
      title: '恢复种子数据',
      content: '会清空你的所有修改和训练记录，不可撤销。确定？',
      confirmColor: '#ff5f5f',
      success: res => {
        if (!res.confirm) return;
        store.reset();
        getApp().refresh();
        this.refresh();
        wx.showToast({ title: '已重置', icon: 'success' });
      },
    });
  },
});
