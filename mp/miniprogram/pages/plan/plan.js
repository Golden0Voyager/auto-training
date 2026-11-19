const store = require('../../utils/store.js');
const V = require('../../utils/view.js');
const E = require('../../utils/engine.js');

Page({
  data: {
    weeks: [],
    currentIdx: 0,
    days: [],
    summary: null,
    paces: [],
    logOpen: false,
    logDate: '',
    log: { distance: '', pace: '', hr: '', belt: true, note: '' },
    logPlanText: '',
  },

  onShow() {
    const d = store.derive();
    const idx = this.data.currentIdx || Math.max(0, d.currentWeek.index - 1);
    this.refresh(idx);
  },

  refresh(idx) {
    const d = store.derive();
    const weeks = d.plan.weeks.map(w => ({
      index: w.index,
      phase: w.phase,
      plannedKm: w.plannedKm,
      startShort: w.startDate.slice(5),
      isRaceWeek: !!w.isRaceWeek,
    }));

    const i = Math.max(0, Math.min(weeks.length - 1, idx));
    const w = d.plan.weeks[i];

    const days = w.sessions.map(x => {
      const dv = V.dayView(x, store);
      dv.isToday = dv.date === d.today;
      return dv;
    });

    const sc = E.scoreWeek(w, store.get().logs);
    const mpTotal = w.sessions.reduce((a, x) => {
      if (x.type === 'MP_LONG' && x.sets) {
        const mp = x.sets.find(y => /MP/.test(y.label || ''));
        return a + (mp ? mp.dist : 0);
      }
      if (x.type === 'MP') return a + x.distance * 0.7;
      return a;
    }, 0);

    const summary = {
      plannedKm: w.plannedKm,
      actualKm: V.num1(w.actualKm),
      mpTotal: V.num1(mpTotal),
      logged: w.sessions.filter(x => store.get().logs[x.date]).length,
      trainCount: w.sessions.filter(x => x.type !== 'REST').length,
      score: sc.total,
      scoreCls: sc.total == null ? '' : sc.total >= 8.5 ? 'ok' : sc.total >= 7 ? 'warn' : 'bad',
      dims: sc.total == null ? [] : [
        { k: '长距离', v: sc.dims.long },
        { k: '质量课', v: sc.dims.quality },
        { k: '轻松课', v: sc.dims.easy },
        { k: '跑量', v: sc.dims.volume },
        { k: '恢复', v: sc.dims.recovery },
        { k: '神经', v: sc.dims.neuro },
      ].map(x => ({ k: x.k, v: x.v == null ? '—' : V.num1(x.v) })),
    };

    const paces = [
      ['R', 'Z1'], ['E', 'Z2'], ['M', 'Z3'], ['T', 'Z4'], ['I', 'Z5'],
    ].map(([k, z]) => {
      const zz = d.zones ? d.zones[z] : null;
      return {
        label: d.paces[k].label,
        pace: V.pace(d.paces[k].fast) + '–' + V.pace(d.paces[k].slow),
        hr: zz ? (zz.low == null ? '≤' + zz.high : zz.low + '–' + zz.high) : '—',
        source: d.paces[k].source || '',
        use: (zz && zz.use) || '',
      };
    });

    this.setData({ weeks, currentIdx: i, days, summary, paces });
  },

  selectWeek(e) {
    const i = Number(e.currentTarget.dataset.i);
    this.refresh(i);
  },

  openLog(e) {
    const date = e.currentTarget.dataset.date;
    const sess = this.data.days.find(x => x.date === date);
    const existing = store.get().logs[date] || {};
    this.setData({
      logOpen: true,
      logDate: date,
      logPlanText: sess ? sess.label + ' ' + sess.distText + (sess.paceText ? ' @ ' + sess.paceText : '') : '',
      log: {
        distance: existing.distance != null ? String(existing.distance) : '',
        pace: existing.paceSec ? V.pace(existing.paceSec) : '',
        hr: existing.avgHr ? String(existing.avgHr) : '',
        belt: existing.hrBelt !== false,
        note: existing.note || '',
      },
    });
  },

  closeLog() {
    this.setData({ logOpen: false });
  },

  noop() {},

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    this.setData({ ['log.' + field]: e.detail.value });
  },

  onBeltChange(e) {
    this.setData({ 'log.belt': e.detail.value });
  },

  saveLog() {
    const { logDate, log } = this.data;
    const paceSec = log.pace ? E.parsePace(log.pace) : null;
    const payload = {
      distance: parseFloat(log.distance) || 0,
      paceSec: isFinite(paceSec) ? paceSec : null,
      avgHr: parseInt(log.hr, 10) || null,
      hrBelt: log.belt,
      note: log.note || '',
    };
    store.saveLog(logDate, payload);
    getApp().refresh();
    this.setData({ logOpen: false });
    this.refresh(this.data.currentIdx);
    wx.showToast({ title: '已记录', icon: 'success' });
  },

  quickAddMileage() {
    wx.showModal({
      title: '本周跑量更新',
      content: '这是手动记录入口，装备里程请到「装备」页加',
      showCancel: false,
    });
  },
});
