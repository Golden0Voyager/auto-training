const store = require('../../utils/store.js');
const V = require('../../utils/view.js');
const E = require('../../utils/engine.js');

const VERDICT = {
  comfortable: '保守目标', feasible: '可行', challenging: '有挑战',
  high_risk: '高风险', unrealistic: '不现实', conflict: '数据矛盾', unknown: '数据不足',
};

Page({
  data: {
    raceName: '',
    raceDate: '',
    distLabel: '',
    targetTime: '',
    weeksToRace: 0,
    kpis: [],
    goal: null,
    gate: null,
    week: null,
    todayCard: null,
    hasData: false,
  },

  onShow() {
    this.refresh();
  },

  onPullDownRefresh() {
    this.refresh();
    wx.stopPullDownRefresh();
  },

  refresh() {
    const d = store.derive();
    const s = store.get();
    const c = s.planCfg;

    // KPI
    const gateCls = d.gate.level === 'go' ? 'ok' : d.gate.level === 'caution' ? 'warn' : 'bad';
    const kpis = [
      {
        lab: '跑力 VDOT', val: d.vdot, unit: '/ ' + (d.cal.pbVdot || '—'),
        hint: d.cal.method === 'anchor' ? '实测锚点校准' : 'PB 加权',
      },
      {
        lab: 'MP 配速', val: V.pace(d.paces.M.fast), unit: '/km',
        hint: 'E ' + V.pace(d.paces.E.fast) + ' · T ' + V.pace(d.paces.T.fast),
      },
      {
        lab: '体重 / 体脂', val: V.num1(s.profile.weightKg), unit: 'kg',
        hint: '体脂 ' + V.num1(s.profile.bodyFatPct) + '% · 骨骼肌 ' + V.num1(s.profile.skeletalMuscleKg) + 'kg',
      },
      {
        lab: '恢复状态', val: d.gate.score, unit: '/100',
        hint: 'HRV ' + s.recovery.hrv + 'ms · ' + (s.recovery.trainingStatus || ''),
        valClass: gateCls,
      },
    ];

    // 目标可行性
    const g = d.goal;
    let goal = null;
    if (g && g.predicted) {
      const rows = [{
        label: '历史 PB 外推',
        time: V.time(g.predicted),
        gap: (g.gapPct > 0 ? '+' : '') + g.gapPct + '%',
        cls: g.gapPct > 3 ? 'bad' : g.gapPct > 1.5 ? 'warn' : 'ok',
      }];
      if (g.anchorPredicted) {
        rows.push({
          label: '当前实测能力',
          time: V.time(g.anchorPredicted),
          gap: (g.gapAnchorPct > 0 ? '+' : '') + g.gapAnchorPct + '%',
          cls: g.gapAnchorPct > 3 ? 'bad' : g.gapAnchorPct > 1.5 ? 'warn' : 'ok',
        });
      }
      rows.push({ label: '目标', time: V.time(c.targetTimeSec), gap: '—', cls: 'mute' });

      goal = {
        rows,
        verdict: VERDICT[g.verdict] || '—',
        tag: g.verdict === 'feasible' || g.verdict === 'comfortable' ? 't-long'
          : g.verdict === 'challenging' ? 't-t' : 't-i',
        advice: g.advice,
        conflict: !!g.conflict,
      };
    }

    // 门禁
    const gate = {
      score: d.gate.score,
      level: d.gate.level,
      cls: gateCls,
      barCls: d.gate.score >= 70 ? 'g' : d.gate.score >= 45 ? 'w' : 'b',
      tag: d.gate.level === 'go' ? 't-long' : d.gate.level === 'caution' ? 't-t' : 't-i',
      action: d.gate.action,
      reasons: d.gate.reasons || [],
    };

    // 本周
    const w = d.currentWeek;
    const week = {
      index: w.index,
      phase: w.phase,
      plannedKm: w.plannedKm,
      rows: w.sessions.map(x => {
        const dv = V.dayView(x, store);
        return {
          date: dv.date,
          dow: dv.dow,
          dateShort: dv.dateShort,
          label: dv.label,
          badge: dv.badge,
          distText: dv.distText,
          paceText: dv.paceText,
          isToday: dv.date === d.today,
        };
      }),
    };

    // 今天 / 下一课
    const todaySess = d.flat.find(x => x.session.date === d.today);
    let todayCard = null;
    if (todaySess) {
      todayCard = V.dayView(todaySess.session, store);
      todayCard.title = todaySess.session.type === 'REST' ? '今天休息' : '今天';
    } else if (d.nextSession) {
      todayCard = V.dayView(d.nextSession.session, store);
      todayCard.title = '下一课 · ' + todayCard.dateShort;
    }

    this.setData({
      hasData: true,
      raceName: c.raceName,
      raceDate: c.raceDate,
      distLabel: E.DIST_LABEL[c.raceDistance] || c.raceDistance,
      targetTime: V.time(c.targetTimeSec),
      weeksToRace: d.weeksToRace,
      kpis, goal, gate, week, todayCard,
    });
  },

  goPlan() {
    wx.switchTab({ url: '/pages/plan/plan' });
  },

  goGear() {
    wx.switchTab({ url: '/pages/gear/gear' });
  },
});
