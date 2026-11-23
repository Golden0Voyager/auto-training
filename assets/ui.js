/* ============================================================================
 * ui.js — 渲染与交互
 * ========================================================================== */
(function (root) {
  'use strict';
  const E = root.Engine, S = root.Store, AI = root.AI;

  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const P = p => (p == null || !isFinite(p) ? '—' : E.fmtPace(p));
  const T = t => (t == null ? '—' : E.fmtTime(t));
  const n1 = v => (v == null || !isFinite(v) ? '—' : (Math.round(v * 10) / 10).toFixed(1));

  const BADGE = {
    REST: 'badge-rest', R: 'badge-r', E: 'badge-e', T: 'badge-t', I: 'badge-i',
    MP: 'badge-mp', REP: 'badge-i', LONG: 'badge-long', MP_LONG: 'badge-long',
    STRIDES: 'badge-st', RACE: 'badge-race',
  };
  const TYPE_SHORT = { REST: '休息', R: 'R', E: 'E', T: 'T', I: 'I', MP: 'MP', REP: 'REP', LONG: 'LONG', MP_LONG: 'LONG·MP', STRIDES: '激活', RACE: '比赛' };

  function badge(type) {
    const meta = E.SESSION_META[type] || {};
    return '<span class="tag ' + (BADGE[type] || 'badge-rest') + '">' + esc(meta.label || type) + '</span>';
  }
  function catBadge(cat) {
    const r = E.CATEGORY_RULES[cat];
    return '<span class="tag cat-' + cat + '" title="' + esc((r && r.label) || '') + '">' + cat + '</span>';
  }
  function wearClass(pct) { return pct > 75 ? 'b' : pct > 55 ? 'w' : 'g'; }

  const UI = {
    view: 'dash',
    weekIdx: null,
    ai: { messages: [], busy: false, mode: 'local' },
    matcher: { type: 'E', distance: 10, paceSec: null, sessionRef: null },
    gearFilter: 'all',

    /* ---------------------------------------------------------- 入口 */

    start() {
      S.init();
      this.weekIdx = 0;
      const d = S.derive();
      const cur = d.plan.weeks.findIndex(w => w.index === d.currentWeek.index);
      this.weekIdx = cur >= 0 ? cur : 0;
      this.render();
      window.addEventListener('hashchange', () => {
        const v = location.hash.replace('#', '') || 'dash';
        if (v !== this.view) { this.view = v; this.render(); }
      });
      const hv = location.hash.replace('#', '');
      if (hv) this.view = hv;
      this.render();
    },

    setView(v) {
      this.view = v;
      location.hash = v;
      this.render();
      window.scrollTo({ top: 0, behavior: 'instant' });
    },

    toast(msg) {
      let t = document.querySelector('.toast');
      if (!t) { t = document.createElement('div'); t.className = 'toast'; document.body.appendChild(t); }
      t.textContent = msg;
      t.classList.add('show');
      clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
    },

    /* ---------------------------------------------------------- 渲染 */

    render() {
      const d = S.derive();
      document.getElementById('app').innerHTML = this.shell(d);
      this.bind();
      if (this.view === 'dash') this.renderDash(d);
      else if (this.view === 'plan') this.renderPlan(d);
      else if (this.view === 'matcher') this.renderMatcher(d);
      else if (this.view === 'outfit') this.renderOutfit(d);
      else if (this.view === 'gear') this.renderGear(d);
      else if (this.view === 'ai') this.renderAI(d);
      else if (this.view === 'profile') this.renderProfile(d);
    },

    shell(d) {
      const s = S.state;
      const nav = [
        ['dash', '◉', '概览'], ['plan', '▤', '课表'], ['matcher', '◈', '选鞋'],
        ['outfit', '◷', '今日装备'],
        ['gear', '▦', '装备库'], ['ai', '✦', '诊断'], ['profile', '☰', '档案'],
      ];
      const navHtml = nav.map(([k, ico, label]) =>
        '<div class="nav-item' + (this.view === k ? ' active' : '') + '" data-nav="' + k + '">'
        + '<span class="ico">' + ico + '</span>' + label + '</div>').join('');

      const c = s.planCfg;
      const gate = d.gate;
      const gateCls = gate.level === 'go' ? 'ok' : gate.level === 'caution' ? 'warn' : 'bad';
      const gateText = { go: '可正常训练', caution: '降一档', downgrade: '砍强度', stop: '停强度' }[gate.level] || gate.level;

      return ''
        + '<div class="app">'
        + '<header class="topbar">'
        + '  <div class="brand">Marathon Coach <small>v1</small></div>'
        + '  <div class="topbar-goal">'
        + '    <span>' + esc(c.raceName) + ' · ' + esc(E.DIST_LABEL[c.raceDistance]) + ' · 目标 <b class="num">' + T(c.targetTimeSec) + '</b></span>'
        + '    <span>·</span><span>距比赛 <b class="num">' + d.weeksToRace + '</b> 周</span>'
        + '    <span>·</span><span class="' + gateCls + '">恢复 ' + gate.score + ' · ' + gateText + '</span>'
        + '  </div>'
        + '</header>'
        + '<aside class="side">' + navHtml
        + '  <div class="side-foot">VDOT <b class="mono">' + d.vdot + '</b><br>MP <b class="mono">' + P(d.paces.M.fast) + '</b><br>'
        + '  数据更新 ' + esc((s.updatedAt || '').slice(0, 10)) + '</div>'
        + '</aside>'
        + '<main class="main" id="main"></main>'
        + '</div>';
    },

    /* ---------------------------------------------------------- 概览 */

    renderDash(d) {
      const s = S.state, c = s.planCfg, p = s.profile;
      const main = document.getElementById('main');
      const w = d.currentWeek;
      const rows = w.sessions.filter(x => x.type !== 'REST');

      const verdictText = {
        comfortable: '保守目标', feasible: '可行', challenging: '有挑战',
        high_risk: '高风险', unrealistic: '不现实', conflict: '数据矛盾', unknown: '数据不足',
      };
      const verdictTag = (() => {
        const v = d.goal ? d.goal.verdict : 'unknown';
        if (v === 'feasible' || v === 'comfortable') return 'cat-E';
        if (v === 'challenging') return 'cat-B';
        return 'cat-A';
      })();

      const gateCls = d.gate.level === 'go' ? 'ok' : d.gate.level === 'caution' ? 'warn' : 'bad';

      const weekRows = w.sessions.map(x => {
        const shoe = x.type === 'REST' ? null : (S.shoesFor(x).picks[0] || null);
        return '<tr>'
          + '<td class="mute">' + esc(x.dow) + '<br><span class="num" style="font-size:11px">' + esc(x.date.slice(5)) + '</span></td>'
          + '<td>' + badge(x.type) + '</td>'
          + '<td class="num">' + (x.distance ? x.distance + ' km' : '—') + '</td>'
          + '<td class="num">' + (x.pace ? P(x.pace.fast) + '–' + P(x.pace.slow) : '—') + '</td>'
          + '<td class="dim">' + (shoe ? esc(shoe.shoe.name) + ' <span class="mute num">' + shoe.score + '</span>' : '—') + '</td>'
          + '</tr>';
      }).join('');

      const wearList = s.shoes.filter(x => !x.retired)
        .map(x => ({ x, w: E.shoeWear(x) }))
        .sort((a, b) => b.w.pct - a.w.pct)
        .map(o => {
          const cls = wearClass(o.w.pct);
          return '<div style="margin-bottom:9px">'
            + '<div class="row" style="justify-content:space-between;font-size:12px;margin-bottom:3px">'
            + '<span>' + catBadge(o.x.category) + ' ' + esc(o.x.name) + '</span>'
            + '<span class="mono ' + (o.w.pct > 75 ? 'bad' : o.w.pct > 55 ? 'warn' : 'dim') + '">'
            + Math.round(o.w.pct) + '% · 剩 ' + o.w.remainingKm + 'km</span></div>'
            + '<div class="bar ' + cls + '"><i style="width:' + Math.min(100, o.w.pct) + '%"></i></div>'
            + '</div>';
        }).join('');

      main.innerHTML = ''
        + '<div class="view-head"><div>'
        + '<h1>' + esc(c.raceName) + ' · ' + T(c.targetTimeSec) + '</h1>'
        + '<div class="sub">' + esc(c.raceDate) + ' · ' + esc(E.DIST_LABEL[c.raceDistance])
        + ' · 目标配速 ' + P(d.paces.M.fast) + '–' + P(d.paces.M.slow) + ' · 周期 ' + d.plan.meta.totalWeeks + ' 周</div>'
        + '</div><button data-act="sync-garmin-hint" class="ghost">数据来源说明</button></div>'

        + '<div class="grid g4">'
        + '<div class="kpi"><div class="lab">跑力 VDOT</div><div class="val">' + d.vdot + ' <small>/ ' + (d.cal.pbVdot || '—') + ' PB</small></div>'
        + '<div class="hint">' + (d.cal.method === 'anchor' ? '实测锚点校准' : 'PB 加权') + '</div></div>'
        + '<div class="kpi"><div class="lab">MP 配速</div><div class="val">' + P(d.paces.M.fast) + '<small>/km</small></div>'
        + '<div class="hint">E ' + P(d.paces.E.fast) + ' · T ' + P(d.paces.T.fast) + ' · I ' + P(d.paces.I.fast) + '</div></div>'
        + '<div class="kpi"><div class="lab">体重 / 体脂</div><div class="val">' + n1(p.weightKg) + '<small>kg</small></div>'
        + '<div class="hint">体脂 ' + n1(p.bodyFatPct) + '% · 骨骼肌 ' + n1(p.skeletalMuscleKg) + 'kg</div></div>'
        + '<div class="kpi"><div class="lab">恢复状态</div><div class="val ' + gateCls + '">' + d.gate.score + '<small>/100</small></div>'
        + '<div class="hint">HRV ' + s.recovery.hrv + 'ms · ' + esc(s.recovery.trainingStatus) + '</div></div>'
        + '</div>'

        + '<div class="card" style="margin-top:14px">'
        + '<div class="card-head"><h2>目标可行性</h2>'
        + '<span class="tag ' + verdictTag + '">' + (verdictText[d.goal ? d.goal.verdict : 'unknown'] || '—') + '</span></div>'
        + (d.goal && d.goal.predicted
          ? '<table style="margin-bottom:10px"><thead><tr><th>推算口径</th><th class="num">成绩</th><th class="num">对目标缺口</th><th class="hide-sm">可信度</th></tr></thead><tbody>'
          + '<tr><td>历史 PB 外推</td><td class="num">' + T(d.goal.predicted) + '</td>'
          + '<td class="num ' + (d.goal.gapPct > 3 ? 'bad' : d.goal.gapPct > 1.5 ? 'warn' : 'ok') + '">'
          + (d.goal.gapPct > 0 ? '+' : '') + d.goal.gapPct + '%</td>'
          + '<td class="mute hide-sm">低 · PB 是 ' + (S.state.pbs.length ? (S.state.pbs[S.state.pbs.length - 1].date || '') : '') + '</td></tr>'
          + (d.goal.anchorPredicted
            ? '<tr><td>当前实测能力</td><td class="num">' + T(d.goal.anchorPredicted) + '</td>'
            + '<td class="num ' + (d.goal.gapAnchorPct > 3 ? 'bad' : d.goal.gapAnchorPct > 1.5 ? 'warn' : 'ok') + '">'
            + (d.goal.gapAnchorPct > 0 ? '+' : '') + d.goal.gapAnchorPct + '%</td>'
            + '<td class="mute hide-sm">中 · 单次实测外推</td></tr>'
            : '')
          + '<tr style="background:rgba(74,158,255,.04)"><td>目标</td><td class="num">' + T(c.targetTimeSec) + '</td>'
          + '<td class="num mute">—</td><td class="mute hide-sm">' + P(d.paces.M.fast) + '/km</td></tr>'
          + '</tbody></table>'
          + '<div class="callout ' + (d.goal.conflict ? 'bad' : 'info') + '">' + esc(d.goal.advice) + '</div>'
          : '<div class="callout">PB 数据不足，无法推算。请到档案页补一条半马或全马成绩。</div>')
        + '</div>'

        + '<div class="grid g2" style="margin-top:14px">'
        + '<div class="card"><div class="card-head"><h2>恢复门禁</h2>'
        + '<span class="tag ' + (d.gate.level === 'go' ? 'cat-E' : d.gate.level === 'caution' ? 'cat-B' : 'cat-A') + '">' + d.gate.level + '</span></div>'
        + '<div class="gate"><div class="gate-score ' + gateCls + '">' + d.gate.score + '</div>'
        + '<div style="flex:1"><div class="bar ' + (d.gate.score >= 70 ? 'g' : d.gate.score >= 45 ? 'w' : 'b') + '"><i style="width:' + d.gate.score + '%"></i></div>'
        + '<div class="mute" style="font-size:11.5px;margin-top:6px">' + esc(d.gate.action) + '</div></div></div>'
        + (d.gate.reasons.length ? '<div class="hr"></div><ul style="font-size:12px;color:var(--text-dim);margin-left:15px">'
          + d.gate.reasons.map(r => '<li>' + esc(r) + '</li>').join('') + '</ul>' : '')
        + '</div>'

        + '<div class="card"><div class="card-head"><h2>本周 W' + w.index + ' · ' + esc(w.phase) + '</h2>'
        + '<span class="mute num" style="font-size:12px">' + w.plannedKm + ' km</span></div>'
        + '<table><thead><tr><th>日期</th><th>课型</th><th class="num">距离</th><th class="num">配速</th><th>鞋</th></tr></thead>'
        + '<tbody>' + weekRows + '</tbody></table>'
        + '<button class="sm" data-act="goto-plan" style="margin-top:10px">查看完整课表</button>'
        + '</div></div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>鞋库磨损状态</h2>'
        + '<span class="mute" style="font-size:11.5px">旧鞋优先 · 新鞋留给比赛与关键课</span></div>'
        + '<div class="grid g2" style="gap:8px 26px">' + wearList + '</div></div>';
    },

    /* ---------------------------------------------------------- 课表 */

    renderPlan(d) {
      const main = document.getElementById('main');
      const weeks = d.plan.weeks;
      if (this.weekIdx == null || this.weekIdx >= weeks.length) this.weekIdx = 0;
      const w = weeks[this.weekIdx];

      const strip = weeks.map((x, i) =>
        '<div class="week-chip' + (i === this.weekIdx ? ' active' : '') + '" data-week="' + i + '">'
        + '<div class="w">W' + x.index + ' · ' + esc(x.startDate.slice(5)) + '</div>'
        + '<div class="k">' + x.plannedKm + '<span style="font-size:11px;color:var(--text-mute)"> km</span></div>'
        + '<div class="p">' + esc(x.phase) + (x.down ? ' · down' : '') + '</div></div>').join('');

      const days = w.sessions.map(x => {
        const isToday = x.date === d.today;
        const res = x.type === 'REST' ? null : S.shoesFor(x);
        const cls = ['day'];
        if (x.type === 'REST') cls.push('rest');
        if (isToday) cls.push('today');
        if (x.type === 'RACE') cls.push('race');

        let shoeHtml = '<div class="shoe-box"><div class="lab">选鞋</div>';
        if (!res || !res.picks.length) {
          shoeHtml += '<div class="mute">—</div>';
        } else {
          res.picks.forEach((pk, i) => {
            const letter = ['A', 'B', 'C'][i];
            shoeHtml += '<div class="shoe-pick"><span class="mute mono" style="font-size:10px">' + letter + '</span>'
              + catBadge(pk.shoe.category) + '<span class="nm">' + esc(pk.shoe.name) + '</span>'
              + '<span class="sc">' + pk.score + '</span></div>';
            if (i === 0) {
              const why = pk.reasons[0] || pk.warnings[0] || '';
              if (why) shoeHtml += '<div class="shoe-why">' + esc(why) + '</div>';
            }
          });
        }
        shoeHtml += '</div>';

        const sets = x.sets && x.sets.length
          ? '<div class="sets">' + x.sets.map(s =>
            '<span class="set-chip">' + esc(s.label || (s.reps + '×' + s.dist + 'm'))
            + (s.pace ? ' <span class="mono">' + P(s.pace.fast) + '–' + P(s.pace.slow) + '</span>' : '')
            + (s.rest ? ' <span class="mute">/' + esc(s.rest) + '</span>' : '') + '</span>').join('') + '</div>'
          : '';

        const notes = x.notes && x.notes.length
          ? '<div class="notes"><ul>' + x.notes.map(n => '<li>' + esc(n) + '</li>').join('') + '</ul></div>' : '';

        const log = S.state.logs[x.date];
        const scored = log ? E.scoreSession(x, log) : null;
        const logBtn = x.type === 'REST' ? '' :
          '<button class="sm ghost" data-log="' + esc(x.date) + '" style="margin-top:7px">'
          + (log
            ? '已记录 ' + log.distance + 'km'
              + (scored ? ' · <b class="' + (scored.score >= 8.5 ? 'ok' : scored.score >= 7 ? 'warn' : 'bad') + '">' + scored.score + '分</b>' : '')
            : '记录执行')
          + '</button>';

        return '<div class="' + cls.join(' ') + '">'
          + '<div class="day-when"><b>' + esc(x.dow) + '</b>' + esc(x.date.slice(5))
          + (isToday ? '<div class="tag badge-e" style="margin-top:4px">今天</div>' : '') + '</div>'
          + '<div class="day-body"><div class="title">' + badge(x.type)
          + (x.distance ? '<span class="mono" style="font-size:13.5px">' + x.distance + ' km</span>' : '')
          + (x.durationMin ? '<span class="mute" style="font-size:11.5px">约 ' + Math.round(x.durationMin) + ' min</span>' : '')
          + '</div>'
          + (x.pace ? '<div class="metric">配速 <b>' + P(x.pace.fast) + '–' + P(x.pace.slow) + '</b>'
            + (x.type === 'RACE' && S.state.planCfg.targetTimeSec ? '<span>目标 <b>' + T(S.state.planCfg.targetTimeSec) + '</b></span>' : '')
            + (x.type === 'E' || x.type === 'R' || x.type === 'LONG' || x.type === 'MP_LONG'
              ? '<span class="warn" style="font-size:11.5px">心率优先</span>' : '') + '</div>' : '')
          + (x.purpose ? '<div class="metric" style="color:var(--text-mute);font-size:11.5px">' + esc(x.purpose) + '</div>' : '')
          + sets + notes + logBtn
          + '</div>'
          + shoeHtml + '</div>';
      }).join('');

      // 训练量曲线
      const maxKm = Math.max(...weeks.map(x => x.plannedKm), 1);
      const spark = weeks.map(x =>
        '<i class="' + (x.down ? 'down' : '') + (x.plannedKm === maxKm ? ' peak' : '') + '" style="height:'
        + Math.max(6, Math.round(x.plannedKm / maxKm * 100)) + '%" title="W' + x.index + ' ' + x.plannedKm + 'km"></i>').join('');

      const mpTotal = w.sessions.reduce((a, x) => {
        if (x.type === 'MP_LONG' && x.sets) { const mp = x.sets.find(y => /MP/.test(y.label)); return a + (mp ? mp.dist : 0); }
        if (x.type === 'MP') return a + x.distance * 0.7;
        return a;
      }, 0);

      const wkScore = E.scoreWeek(w, S.state.logs);
      const loggedCount = w.sessions.filter(x => S.state.logs[x.date]).length;
      const trainCount = w.sessions.filter(x => x.type !== 'REST').length;

      main.innerHTML = ''
        + '<div class="view-head"><div><h1>课表</h1>'
        + '<div class="sub">' + d.plan.meta.totalWeeks + ' 周 · 起点 ' + d.plan.meta.startKm + 'km → 峰值 '
        + d.plan.meta.peakKm + 'km · 总量 ' + d.plan.meta.totalPlannedKm + 'km</div></div>'
        + '<div class="row"><button class="sm" data-act="regen">按当前参数重算</button></div></div>'

        + '<div class="card" style="margin-bottom:14px"><div class="card-head"><h2>周跑量曲线</h2>'
        + '<span class="mute" style="font-size:11.5px">峰值 ' + d.plan.meta.peakKm + ' / 承载上限 ' + d.plan.meta.capacityKm + ' km</span></div>'
        + '<div class="spark">' + spark + '</div></div>'

        + '<div class="week-strip">' + strip + '</div>'

        + '<div class="card" style="margin-bottom:12px">'
        + '<div class="row" style="justify-content:space-between">'
        + '<div><h2>W' + w.index + ' · ' + esc(w.phase) + (w.isRaceWeek ? ' · 比赛周' : '') + '</h2>'
        + '<div class="mute" style="font-size:12px">' + esc(w.startDate) + ' ~ ' + esc(w.endDate) + ' · 计划 ' + w.plannedKm + ' km</div></div>'
        + '<div class="row" style="gap:18px;font-size:12px">'
        + '<div><div class="mute" style="font-size:10.5px">课时合计</div><div class="mono">' + n1(w.actualKm) + ' km</div></div>'
        + '<div><div class="mute" style="font-size:10.5px">MP 剂量</div><div class="mono">' + n1(mpTotal) + ' km</div></div>'
        + '<div><div class="mute" style="font-size:10.5px">已记录</div><div class="mono">' + loggedCount + '/' + trainCount + '</div></div>'
        + '<div><div class="mute" style="font-size:10.5px">周评分</div><div class="mono '
        + (wkScore.total == null ? '' : wkScore.total >= 8.5 ? 'ok' : wkScore.total >= 7 ? 'warn' : 'bad') + '">'
        + (wkScore.total == null ? '—' : wkScore.total) + '</div></div>'
        + '</div></div>'
        + (wkScore.total != null
          ? '<div class="hr"></div><div class="row" style="gap:16px;font-size:11.5px;flex-wrap:wrap">'
            + [['长距离', wkScore.dims.long], ['质量课', wkScore.dims.quality], ['轻松课', wkScore.dims.easy],
               ['跑量', wkScore.dims.volume], ['恢复纪律', wkScore.dims.recovery], ['神经肌肉', wkScore.dims.neuro]]
              .map(([k, v]) => '<span class="mute">' + k + ' <b class="mono" style="color:var(--text)">'
                + (v == null ? '—' : Math.round(v * 10) / 10) + '</b></span>').join('')
            + '</div>'
          : '')
        + '</div>'

        + days

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>配速区间对照</h2>'
        + '<span class="mute" style="font-size:11.5px">标「实测」的区间来自实跑校准，优先于模型推导</span></div>'
        + '<table><thead><tr><th>强度</th><th class="num">配速</th><th class="num">心率</th><th>用途</th></tr></thead><tbody>'
        + [['R', 'Z1'], ['E', 'Z2'], ['M', 'Z3'], ['T', 'Z4'], ['I', 'Z5']].map(([k, z]) => {
          const zz = d.zones ? d.zones[z] : null;
          const src = d.paces[k].source;
          return '<tr><td>' + esc(d.paces[k].label)
            + (src ? ' <span class="tag badge-st" style="font-size:9.5px">' + esc(src) + '</span>' : '') + '</td>'
            + '<td class="num">' + P(d.paces[k].fast) + '–' + P(d.paces[k].slow) + '</td>'
            + '<td class="num dim">' + (zz ? (zz.low == null ? '≤' + zz.high : zz.low + '–' + zz.high) : '—') + '</td>'
            + '<td class="mute" style="font-size:12px">' + esc((zz && zz.use) || '') + '</td></tr>';
        }).join('')
        + '</tbody></table></div>';
    },

    /* ---------------------------------------------------------- 选鞋 */

    renderMatcher(d) {
      const main = document.getElementById('main');
      const m = this.matcher;
      const typeOpts = ['E', 'R', 'T', 'I', 'MP', 'REP', 'LONG', 'MP_LONG', 'STRIDES', 'RACE']
        .map(t => '<option value="' + t + '"' + (m.type === t ? ' selected' : '') + '>' + esc(E.SESSION_META[t].label) + '</option>').join('');

      const fake = {
        type: m.type, distance: +m.distance || 10,
        pace: m.paceSec ? { fast: m.paceSec - 3, slow: m.paceSec + 3 } : { fast: d.paces[m.type === 'LONG' || m.type === 'MP_LONG' ? 'E' : (m.type === 'STRIDES' ? 'REP' : m.type)].fast, slow: d.paces[m.type === 'LONG' || m.type === 'MP_LONG' ? 'E' : (m.type === 'STRIDES' ? 'REP' : m.type)].slow },
        sets: [],
      };
      if (m.type === 'STRIDES') fake.basePace = { fast: d.paces.E.fast, slow: d.paces.E.slow };

      const res = E.matchShoes(fake, S.state.shoes, {
        cadence: S.state.profile.cadence, overPronation: S.state.profile.overPronation,
      });

      const pickCard = (pk, i) => {
        const w = E.shoeWear(pk.shoe);
        const letter = ['A · 首选', 'B · 备选', 'C · 兜底'][i];
        return '<div class="card" style="margin-top:10px">'
          + '<div class="row" style="justify-content:space-between;align-items:flex-start">'
          + '<div><div class="mute" style="font-size:10.5px;letter-spacing:.5px">' + letter + '</div>'
          + '<div style="font-size:15px;font-weight:620;margin-top:2px">' + catBadge(pk.shoe.category) + ' ' + esc(pk.shoe.name) + '</div>'
          + '<div class="mute" style="font-size:11.5px">' + esc(pk.shoe.brand) + ' · ' + pk.shoe.size + ' 码 · '
          + (pk.shoe.paceSweet ? '甜区 ' + P(pk.shoe.paceSweet.fast) + '–' + P(pk.shoe.paceSweet.slow) : '越野') + '</div></div>'
          + '<div style="text-align:right"><div class="mono" style="font-size:26px;font-weight:650;letter-spacing:-1px">' + pk.score + '</div>'
          + '<div class="mute" style="font-size:10.5px">匹配分</div></div></div>'
          + '<div class="hr"></div>'
          + '<div class="row" style="gap:16px;font-size:12px">'
          + '<span>用量 <b class="mono ' + (w.pct > 75 ? 'bad' : w.pct > 55 ? 'warn' : 'ok') + '">' + Math.round(w.pct) + '%</b></span>'
          + '<span>剩余 <b class="mono">' + w.remainingKm + ' km</b></span>'
          + '<span>单次上限 <b class="mono">' + (pk.shoe.maxDistanceKm || '—') + ' km</b></span>'
          + '<span>重 <b class="mono">' + (pk.shoe.weightG || '—') + ' g</b></span>'
          + '</div>'
          + (pk.reasons.length ? '<div style="margin-top:9px;font-size:12px;color:var(--green)">'
            + pk.reasons.map(r => '✓ ' + esc(r)).join('<br>') + '</div>' : '')
          + (pk.warnings.length ? '<div style="margin-top:6px;font-size:12px;color:var(--amber)">'
            + pk.warnings.map(r => '⚠ ' + esc(r)).join('<br>') + '</div>' : '')
          + (pk.shoe.note ? '<div class="gear-note">' + esc(pk.shoe.note) + '</div>' : '')
          + '</div>';
      };

      const excludedRows = res.excluded.map(x =>
        '<tr><td>' + esc(x.shoe.name) + '</td><td>' + catBadge(x.shoe.category) + '</td>'
        + '<td class="mute">' + esc(x.reason) + '</td></tr>').join('');

      main.innerHTML = ''
        + '<div class="view-head"><div><h1>选鞋</h1>'
        + '<div class="sub">按课型 + 距离 + 配速，从 ' + S.state.shoes.filter(x => !x.retired).length + ' 双在役装备里打分排序</div></div></div>'

        + '<div class="card"><div class="row" style="gap:12px;align-items:flex-end">'
        + '<label class="field" style="flex:0 0 168px;margin:0"><span>课型</span><select id="m-type">' + typeOpts + '</select></label>'
        + '<label class="field" style="flex:0 0 110px;margin:0"><span>距离 km</span><input id="m-dist" type="number" step="0.5" min="1" value="' + m.distance + '"></label>'
        + '<label class="field" style="flex:1;margin:0"><span>目标配速（留空按档位自动）</span>'
        + '<input id="m-pace" placeholder="如 4:15" value="' + (m.paceSec ? P(m.paceSec) : '') + '"></label>'
        + '<button class="primary" id="m-go" style="margin-bottom:1px">匹配</button>'
        + '</div>'
        + '<div class="row" style="gap:6px;margin-top:10px">'
        + [['比赛日 42.2km', 'RACE', 42.2], ['长距离 30km', 'MP_LONG', 30], ['门槛 12km', 'T', 12], ['E 有氧 12km', 'E', 12], ['神经激活 6km', 'STRIDES', 6]]
          .map(([label, t, dd]) => '<button class="sm ghost" data-quick="' + t + '|' + dd + '">' + label + '</button>').join('')
        + '</div></div>'

        + '<div id="m-result">'
        + (res.picks.length
          ? res.picks.map(pickCard).join('')
          : '<div class="card" style="margin-top:12px"><div class="callout bad">没有可用鞋。所有鞋子都被硬约束排除了：'
          + esc(res.excluded.slice(0, 3).map(x => x.shoe.name + '（' + x.reason + '）').join('；')) + '</div></div>')
        + '</div>'

        + (res.excluded.length ? '<div class="card" style="margin-top:14px"><div class="card-head"><h2>被排除的鞋（' + res.excluded.length + '）</h2>'
          + '<span class="mute" style="font-size:11.5px">硬约束优先于分数</span></div>'
          + '<table><thead><tr><th>鞋款</th><th>类别</th><th>原因</th></tr></thead><tbody>' + excludedRows + '</tbody></table></div>' : '')

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>打分规则</h2></div>'
        + '<table><thead><tr><th>维度</th><th class="num">权重</th><th>说明</th></tr></thead><tbody>'
        + '<tr><td>配速甜区</td><td class="num">34</td><td class="mute">课次配速带与鞋甜区的重叠度。完全不重叠降到 0</td></tr>'
        + '<tr><td>寿命策略</td><td class="num">26</td><td class="mute">磨损 40–65% 得分最高（该消耗）；65–78% 砍半；全新鞋只给 0.12</td></tr>'
        + '<tr><td>课型适配</td><td class="num">25</td><td class="mute">缓震/稳定/推进/响应/耐久/轻量 与课型需求向量的点积</td></tr>'
        + '<tr><td>状态评分</td><td class="num">15</td><td class="mute">你的主观评分，超期服役打 6 折</td></tr>'
        + '<tr><td>硬约束</td><td class="num">—</td><td class="mute">退役、越野上公路、单次上限、剩余寿命、分类禁忌。硬约束优先于任何分数</td></tr>'
        + '</tbody></table></div>';
    },

    /* ---------------------------------------------------------- 装备库 */

    renderGear(d) {
      const main = document.getElementById('main');
      const all = S.state.shoes;
      const f = this.gearFilter;
      const list = all.filter(x => {
        if (f === 'road') return x.surface === 'road' && !x.retired;
        if (f === 'trail') return x.surface === 'trail';
        if (f === 'retired') return x.retired;
        return !x.retired;
      });

      const cards = list.map(x => {
        const w = E.shoeWear(x);
        const cls = ['gear'];
        if (x.retired) cls.push('dead');
        if (w.pct > 75) cls.push('worn');
        const traits = E.TRAIT_KEYS.map(k => {
          const v = (x.traits && x.traits[k]) || 0;
          const name = { cushion: '缓震', stability: '稳定', propulsion: '推进', responsiveness: '响应', durability: '耐久', weight: '轻量' }[k];
          return '<span class="trait">' + name + ' ' + v + '</span>';
        }).join('');
        return '<div class="' + cls.join(' ') + '">'
          + '<div class="gear-head"><div><div class="gear-name">' + esc(x.name) + '</div>'
          + '<div class="gear-brand">' + esc(x.brand) + ' · ' + x.size + ' 码 · ¥' + (x.price || '—') + '</div></div>'
          + catBadge(x.category) + '</div>'
          + '<div class="gear-spec">'
          + (x.paceSweet ? '<span>甜区 <b>' + P(x.paceSweet.fast) + '–' + P(x.paceSweet.slow) + '</b></span>' : '<span class="mute">越野</span>')
          + (x.drop != null ? '<span>落差 <b>' + x.drop + 'mm</b></span>' : '')
          + (x.stackR != null ? '<span>后跟 <b>' + x.stackR + 'mm</b></span>' : '')
          + (x.weightG ? '<span>重 <b>' + x.weightG + 'g</b></span>' : '')
          + '</div>'
          + '<div class="gear-wear"><span class="mono ' + (w.pct > 75 ? 'bad' : w.pct > 55 ? 'warn' : 'dim') + '" style="min-width:38px">'
          + Math.round(w.pct) + '%</span>'
          + '<div class="bar ' + wearClass(w.pct) + '"><i style="width:' + Math.min(100, w.pct) + '%"></i></div>'
          + '<span class="mute mono" style="font-size:11px">' + w.remainingKm + 'km</span></div>'
          + '<div class="traits">' + traits + '</div>'
          + '<div class="gear-note">' + esc(x.note || '') + '</div>'
          + '<div class="row" style="margin-top:9px;gap:6px">'
          + '<button class="sm ghost" data-edit-shoe="' + esc(x.id) + '">编辑</button>'
          + '<button class="sm ghost" data-log-shoe="' + esc(x.id) + '">+里程</button>'
          + '<button class="sm ghost" data-retire-shoe="' + esc(x.id) + '">' + (x.retired ? '恢复在役' : '退役') + '</button>'
          + '</div></div>';
      }).join('');

      const proj = d.wear.summary;
      const projRows = proj.map(x =>
        '<tr><td>' + esc(x.name) + '</td>'
        + '<td class="num">' + x.usedKm + '</td>'
        + '<td class="num">' + x.uses + '</td>'
        + '<td class="num ' + (x.wearPct > 85 ? 'bad' : x.wearPct > 70 ? 'warn' : '') + '">' + x.wearPct + '%</td>'
        + '<td class="num">' + x.remainingKm + '</td></tr>').join('');

      main.innerHTML = ''
        + '<div class="view-head"><div><h1>装备库</h1>'
        + '<div class="sub">' + all.filter(x => !x.retired).length + ' 双在役 · 累计 '
        + Math.round(all.reduce((a, x) => a + (x.mileage || 0), 0)) + ' km</div></div>'
        + '<div class="row"><button class="sm" data-act="add-shoe">+ 新增鞋款</button></div></div>'

        + '<div class="row" style="margin-bottom:14px;gap:6px">'
        + [['all', '在役'], ['road', '路跑'], ['trail', '越野'], ['retired', '已退役']]
          .map(([k, l]) => '<button class="sm' + (f === k ? ' primary' : ' ghost') + '" data-filter="' + k + '">' + l + '</button>').join('')
        + '</div>'

        + '<div class="gear-grid">' + cards + '</div>'

        + '<div class="card" style="margin-top:18px"><div class="card-head"><h2>本周期鞋耗推演</h2>'
        + '<span class="mute" style="font-size:11.5px">按当前课表逐课匹配后的累计</span></div>'
        + (projRows ? '<table><thead><tr><th>鞋款</th><th class="num">本轮 km</th><th class="num">次数</th><th class="num">合计用量</th><th class="num">剩余 km</th></tr></thead><tbody>'
          + projRows + '</tbody></table>'
          : '<div class="mute">课表中没有可匹配的鞋。</div>')
        + '</div>';
    },

    /* ---------------------------------------------------------- 今日装备 */

    renderOutfit(d) {
      const main = document.getElementById('main');
      const data = root.OUTFIT_TODAY;
      if (!data) {
        main.innerHTML = '<div class="view-head"><div><h1>今日装备</h1>'
          + '<div class="sub">未找到 outfit-today.js</div></div></div>'
          + '<div class="card"><div class="mute">运行 docs/running/scripts/export_auto_training_outfit.py 生成数据。</div></div>';
        return;
      }
      if (data.rest_day) {
        main.innerHTML = '<div class="view-head"><div><h1>今日装备</h1>'
          + '<div class="sub">' + esc(data.summary || '休息日') + '</div></div></div>'
          + '<div class="card"><div class="outfit-empty">休息日，不需要跑步装备。</div></div>';
        return;
      }

      const labels = {
        upper_base: '上装', mid_layer: '中层', outer: '外层', insulation: '保暖',
        lower: '下装', lower_outer: '外层裤', socks: '袜子',
      };
      const itemCard = (item) => item
        ? '<div class="outfit-item">'
          + '<div class="outfit-item-name">' + esc(item.name) + '</div>'
          + '<div class="outfit-item-brand">' + esc(item.brand || '—') + '</div>'
          + '<div class="outfit-item-reason">' + esc(item.reason || '') + '</div>'
          + '</div>'
        : '';
      const col = (kind) => Object.keys(labels).map(k => {
        const slot = (data.items || {})[k] || {};
        const item = slot[kind];
        if (!item) return '';
        return '<div class="outfit-row"><div class="outfit-label">' + labels[k] + '</div>'
          + itemCard(item) + '</div>';
      }).join('');
      const acc = ((data.items || {}).accessories || []).map(itemCard).join('');

      main.innerHTML = ''
        + '<div class="view-head"><div><h1>今日装备</h1>'
        + '<div class="sub">' + esc(data.summary || '') + '</div>'
        + '<div class="mute" style="font-size:11.5px">' + esc(data.date || '') + ' · 数据由 docs/running 生成</div></div></div>'
        + '<div class="outfit-grid">'
        + '<div class="outfit-col"><div class="outfit-col-head">最合适</div>' + col('best') + '</div>'
        + '<div class="outfit-col"><div class="outfit-col-head">先用旧</div>' + col('use_old') + '</div>'
        + '</div>'
        + (acc ? '<div class="card" style="margin-top:14px"><div class="card-head"><h2>配件</h2></div>'
          + '<div class="outfit-acc">' + acc + '</div></div>' : '')
        + '<div class="mute" style="margin-top:12px;font-size:11.5px">鞋子沿用现有 Garmin 选鞋逻辑；本页只覆盖服装与配件。</div>';
    },

    /* ---------------------------------------------------------- 诊断 */

    renderAI(d) {
      const main = document.getElementById('main');
      const cloud = AI.cloudAvailable();
      const gateCls = d.gate.level === 'go' ? 'ok' : d.gate.level === 'caution' ? 'warn' : 'bad';

      const msgs = this.ai.messages.map(m =>
        '<div class="msg ' + (m.role === 'user' ? 'user' : 'bot') + '">'
        + '<div class="who">' + (m.role === 'user' ? '你' : '教练') + '</div>'
        + '<div class="md">' + (m.role === 'user' ? esc(m.content) : mdToHtml(m.content)) + '</div></div>').join('');

      main.innerHTML = ''
        + '<div class="view-head"><div><h1>诊断</h1>'
        + '<div class="sub">恢复门禁 + 周期诊断 · ' + (cloud ? '云端模型已连接' : '离线模式（本地规则引擎）') + '</div></div></div>'

        + '<div class="card"><div class="card-head"><h2>训练门禁</h2>'
        + '<span class="tag ' + (d.gate.level === 'go' ? 'cat-E' : d.gate.level === 'caution' ? 'cat-B' : 'cat-A') + '">' + d.gate.level + '</span></div>'
        + '<div class="gate"><div class="gate-score ' + gateCls + '">' + d.gate.score + '</div>'
        + '<div style="flex:1"><div class="bar ' + (d.gate.score >= 70 ? 'g' : d.gate.score >= 45 ? 'w' : 'b') + '"><i style="width:' + d.gate.score + '%"></i></div>'
        + '<div style="font-size:12.5px;margin-top:7px">' + esc(d.gate.action) + '</div></div></div>'
        + (d.gate.reasons.length ? '<div class="hr"></div><ul style="font-size:12px;color:var(--text-dim);margin-left:15px">'
          + d.gate.reasons.map(r => '<li>' + esc(r) + '</li>').join('') + '</ul>' : '')
        + '</div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>周期诊断报告</h2>'
        + '<div class="row" style="gap:6px">'
        + '<button class="sm' + (this.ai.mode === 'local' ? ' primary' : ' ghost') + '" data-mode="local">本地解读</button>'
        + '<button class="sm' + (this.ai.mode === 'ai' ? ' primary' : ' ghost') + '" data-mode="ai">AI 分析</button>'
        + '</div></div>'

        + (this.ai.mode === 'local'
          ? '<div class="md">' + mdToHtml(AI.localReport(S)) + '</div>'
          : '<div>'
          + (cloud
            ? '<div id="chat-log" class="chat-log">' + (msgs || '<div class="mute" style="font-size:12.5px">还没有对话。点下面的问题开始，或自己提问。</div>') + '</div>'
              + '<div class="row" style="gap:6px;margin-top:12px;flex-wrap:wrap">'
              + ['最可能让我失败的三件事是什么？', '这周我要不要砍掉质量课？', '按现在的鞋库，比赛日该穿哪双，为什么？', '目标成绩现实吗，如果不现实该怎么调？']
                .map(q => '<button class="sm ghost" data-ask="' + esc(q) + '">' + esc(q) + '</button>').join('')
              + '</div>'
              + '<div class="row" style="margin-top:10px;align-items:flex-end">'
              + '<textarea id="ai-input" placeholder="问具体问题，例如：周三的 4×1600m 心率上限要不要下调？" style="flex:1"></textarea>'
              + '<button class="primary" id="ai-send"' + (this.ai.busy ? ' disabled' : '') + '>' + (this.ai.busy ? '生成中…' : '发送') + '</button>'
              + '</div>'
            : '<div class="callout">云端模型未连接。当前是本地打开（file://），云服务要求域名 Origin 匹配，所以只能离线运行。</div>'
              + '<div class="row" style="gap:8px;margin-top:10px"><button class="primary" data-act="copy-prompt">复制完整 prompt</button>'
              + '<button class="ghost" data-act="copy-context">复制数据上下文</button></div>'
              + '<div class="callout info" style="margin-top:12px">把 prompt 粘贴到任意对话模型里，能拿到和这里同等质量的深度分析。')
          + '</div>')
        + '</div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>数据上下文</h2>'
        + '<span class="mute" style="font-size:11.5px">AI 实际看到的全部内容</span></div>'
        + '<pre class="md" style="max-height:280px;overflow:auto;font-size:11.5px;color:var(--text-dim);white-space:pre-wrap">'
        + esc(AI.buildContext(S)) + '</pre></div>';
    },

    /* ---------------------------------------------------------- 档案 */

    renderProfile(d) {
      const main = document.getElementById('main');
      const s = S.state, p = s.profile, c = s.planCfg;

      const pbRows = s.pbs.map((x, i) =>
        '<tr><td>' + esc(E.DIST_LABEL[x.distance] || x.distance) + '</td>'
        + '<td class="num">' + T(x.timeSec) + '</td>'
        + '<td class="num mute">' + P(x.timeSec / (E.DIST_M[x.distance] / 1000)) + '</td>'
        + '<td class="mute">' + esc(x.date || '—') + '</td>'
        + '<td class="mute">' + esc(x.note || '') + '</td>'
        + '<td><button class="sm ghost" data-del-pb="' + i + '">删</button></td></tr>').join('');

      const bodyRows = (s.bodyHistory || []).slice().reverse().map(x =>
        '<tr><td class="mute">' + esc(x.date) + '</td><td class="num">' + x.weightKg + '</td>'
        + '<td class="num">' + (x.bodyFatPct || '—') + '</td><td class="num">' + (x.skeletalMuscleKg || '—') + '</td>'
        + '<td class="num">' + (x.smi || '—') + '</td></tr>').join('');

      main.innerHTML = ''
        + '<div class="view-head"><div><h1>档案</h1>'
        + '<div class="sub">这些数字直接决定配速区间与选鞋判断，不要填模糊值</div></div>'
        + '<div class="row"><button class="sm" data-act="export">导出 JSON</button>'
        + '<button class="sm" data-act="import">导入 JSON</button>'
        + '<button class="sm ghost" data-act="reset">恢复种子数据</button></div></div>'

        + '<div class="grid g2">'
        + '<div class="card"><div class="card-head"><h2>基本资料</h2></div>'
        + '<div class="grid g2" style="gap:0 12px">'
        + field('身高 cm', 'p-height', p.heightCm, 'number')
        + field('体重 kg', 'p-weight', p.weightKg, 'number')
        + field('体脂率 %', 'p-fat', p.bodyFatPct, 'number')
        + field('骨骼肌 kg', 'p-muscle', p.skeletalMuscleKg, 'number')
        + field('静息心率', 'p-rest', p.restingHR, 'number')
        + field('最大心率', 'p-max', p.maxHR, 'number')
        + field('LTHR 阈值心率', 'p-lthr', p.lthr, 'number')
        + field('步频 spm', 'p-cad', p.cadence, 'number')
        + '</div>'
        + '<label class="field"><span>足型</span><select id="p-pronate">'
        + '<option value="0"' + (!p.overPronation ? ' selected' : '') + '>中性 / 正常</option>'
        + '<option value="1"' + (p.overPronation ? ' selected' : '') + '>足外翻（过度内旋）</option></select></label>'
        + '<button class="primary" data-act="save-profile">保存资料</button></div>'

        + '<div class="card"><div class="card-head"><h2>实测锚点</h2>'
        + '<span class="mute" style="font-size:11.5px">比一年前的 PB 更可信</span></div>'
        + '<div class="callout info" style="margin-bottom:11px">一次「4:15/km @ 162bpm 跑完 24km 末段」的实测，比 12 个月前的全马 PB 更能代表现在的能力。有实测就填这里。</div>'
        + '<div class="grid g2" style="gap:0 12px">'
        + field('锚点配速', 'a-pace', s.anchor && s.anchor.paceSec ? P(s.anchor.paceSec) : '', 'text')
        + field('当时平均心率', 'a-hr', (s.anchor && s.anchor.avgHr) || '', 'number')
        + '</div>'
        + '<label class="field"><span>说明</span><input id="a-note" value="' + esc((s.anchor && s.anchor.note) || '') + '"></label>'
        + '<div class="row" style="gap:8px"><button class="primary" data-act="save-anchor">保存锚点</button>'
        + '<button class="ghost" data-act="clear-anchor">清空</button></div>'
        + '<div class="hr"></div>'
        + '<div style="font-size:12px;color:var(--text-dim)">'
        + '当前 VDOT：<b class="mono">' + d.vdot + '</b> · PB 推算 <b class="mono">' + (d.cal.pbVdot || '—') + '</b>'
        + (d.cal.anchorVdot ? ' · 锚点 <b class="mono">' + d.cal.anchorVdot + '</b>' : '') + '</div>'
        + (d.cal.warning ? '<div class="callout" style="margin-top:9px">' + esc(d.cal.warning) + '</div>' : '')
        + '</div></div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>PB 记录</h2></div>'
        + '<table><thead><tr><th>距离</th><th class="num">成绩</th><th class="num">配速</th><th>日期</th><th>备注</th><th></th></tr></thead>'
        + '<tbody>' + (pbRows || '<tr><td colspan="6" class="mute">还没有 PB，点下面新增</td></tr>') + '</tbody></table>'
        + '<div class="row" style="gap:8px;margin-top:10px">'
        + '<select id="pb-dist" style="width:110px"><option value="5k">5K</option><option value="10k">10K</option>'
        + '<option value="half">半马</option><option value="marathon">全马</option></select>'
        + '<input id="pb-time" placeholder="成绩 如 1:33:31" style="width:130px">'
        + '<input id="pb-date" placeholder="日期 2025-12-13" style="width:140px">'
        + '<button class="sm primary" data-act="add-pb">新增 PB</button></div></div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>目标与周期参数</h2></div>'
        + '<div class="grid g3" style="gap:0 12px">'
        + field('赛事名称', 'c-name', c.raceName, 'text')
        + field('比赛日期', 'c-date', c.raceDate, 'date')
        + '<label class="field"><span>目标距离</span><select id="c-dist">'
        + ['marathon', 'half', '10k'].map(k => '<option value="' + k + '"' + (c.raceDistance === k ? ' selected' : '') + '>' + E.DIST_LABEL[k] + '</option>').join('')
        + '</select></label>'
        + field('目标成绩', 'c-time', T(c.targetTimeSec), 'text')
        + field('周期起点', 'c-start', c.startDate, 'date')
        + field('起点周跑量 km', 'c-km', c.startWeeklyKm, 'number')
        + field('每周训练天数', 'c-days', c.runDays, 'number')
        + field('长距离上限 km', 'c-long', c.longRunCap, 'number')
        + '</div>'
        + '<button class="primary" data-act="save-plan-cfg">保存并重算课表</button>'
        + '<div class="callout info" style="margin-top:11px">改完参数点保存，课表会按 VDOT '
        + d.vdot + '、周增幅上限 12%、峰值承载 ' + d.plan.meta.capacityKm + 'km 重新生成。</div>'
        + '</div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>恢复数据</h2>'
        + '<span class="mute" style="font-size:11.5px">来自 Garmin，可手动改</span></div>'
        + '<div class="grid g4" style="gap:0 12px">'
        + field('HRV ms', 'r-hrv', s.recovery.hrv, 'number')
        + field('基线低', 'r-low', s.recovery.hrvBaselineLow, 'number')
        + field('准备度', 'r-ready', s.recovery.readinessScore, 'number')
        + field('睡眠分', 'r-sleep', s.recovery.sleepScore, 'number')
        + '</div>'
        + '<label class="field"><span>训练状态</span><select id="r-status">'
        + ['Productive', 'Peaking', 'Maintaining', 'Recovery', 'Unproductive', 'Overreaching'].map(x =>
          '<option' + (s.recovery.trainingStatus === x ? ' selected' : '') + '>' + x + '</option>').join('')
        + '</select></label>'
        + '<button class="sm primary" data-act="save-recovery">保存恢复数据</button></div>'

        + '<div class="card" style="margin-top:14px"><div class="card-head"><h2>体成分历史</h2></div>'
        + '<table><thead><tr><th>日期</th><th class="num">体重</th><th class="num">体脂%</th><th class="num">骨骼肌</th><th class="num">SMI</th></tr></thead>'
        + '<tbody>' + bodyRows + '</tbody></table></div>';
    },

    /* ---------------------------------------------------------- 事件 */

    bind() {
      document.querySelectorAll('[data-nav]').forEach(el =>
        el.onclick = () => this.setView(el.dataset.nav));

      document.querySelectorAll('[data-week]').forEach(el =>
        el.onclick = () => { this.weekIdx = +el.dataset.week; this.render(); });

      document.querySelectorAll('[data-filter]').forEach(el =>
        el.onclick = () => { this.gearFilter = el.dataset.filter; this.render(); });

      document.querySelectorAll('[data-mode]').forEach(el =>
        el.onclick = () => { this.ai.mode = el.dataset.mode; this.render(); });

      document.querySelectorAll('[data-quick]').forEach(el =>
        el.onclick = () => {
          const [t, dd] = el.dataset.quick.split('|');
          this.matcher = { type: t, distance: +dd, paceSec: null };
          this.render();
        });

      // 选鞋表单
      const goOn = () => {
        const t = (document.getElementById('m-type') || {}).value;
        const dd = parseFloat((document.getElementById('m-dist') || {}).value);
        const pc = (document.getElementById('m-pace') || {}).value;
        this.matcher = { type: t || 'E', distance: dd || 10, paceSec: pc && /:/.test(pc) ? E.parsePace(pc) : null };
        this.render();
      };
      ['m-type', 'm-dist'].forEach(id => { const el = document.getElementById(id); if (el) el.onchange = goOn; });
      const mgo = document.getElementById('m-go'); if (mgo) mgo.onclick = goOn;
      const mp = document.getElementById('m-pace');
      if (mp) mp.onkeydown = e => { if (e.key === 'Enter') goOn(); };

      // 记录执行
      document.querySelectorAll('[data-log]').forEach(el =>
        el.onclick = () => this.openLogDialog(el.dataset.log));

      // 装备
      document.querySelectorAll('[data-edit-shoe]').forEach(el =>
        el.onclick = () => this.openShoeDialog(el.dataset.editShoe));
      document.querySelectorAll('[data-log-shoe]').forEach(el =>
        el.onclick = () => {
          const sh = S.shoeById(el.dataset.logShoe);
          const v = prompt('本次跑量（km）：', '10');
          if (v == null) return;
          const add = parseFloat(v);
          if (!isFinite(add) || add <= 0) return;
          S.updateShoe(sh.id, { mileage: Math.round(((sh.mileage || 0) + add) * 10) / 10 });
          this.toast('已加 ' + add + 'km → ' + (Math.round(E.shoeWear(S.shoeById(sh.id)).pct)) + '%');
          this.render();
        });
      document.querySelectorAll('[data-retire-shoe]').forEach(el =>
        el.onclick = () => {
          const sh = S.shoeById(el.dataset.retireShoe);
          S.updateShoe(sh.id, { retired: !sh.retired });
          this.render();
        });

      // 档案保存
      const bindAct = (act, fn) => document.querySelectorAll('[data-act="' + act + '"]').forEach(el => el.onclick = fn);
      bindAct('save-profile', () => this.saveProfile());
      bindAct('save-anchor', () => this.saveAnchor());
      bindAct('clear-anchor', () => { S.state.anchor = null; S.save(); this.toast('锚点已清空'); this.render(); });
      bindAct('save-plan-cfg', () => this.savePlanCfg());
      bindAct('save-recovery', () => this.saveRecovery());
      bindAct('add-pb', () => this.addPB());
      bindAct('export', () => this.exportJson());
      bindAct('import', () => this.importJson());
      bindAct('reset', () => {
        if (!confirm('恢复种子数据会清空你所有的修改和训练记录，确定？')) return;
        S.reset(); this.toast('已恢复'); this.render();
      });
      bindAct('regen', () => { S.save(); this.toast('已按当前参数重算'); this.render(); });
      bindAct('goto-plan', () => this.setView('plan'));
      bindAct('add-shoe', () => this.openShoeDialog(null));
      bindAct('copy-prompt', () => this.copy(AI.externalPrompt(S, ''), '完整 prompt 已复制'));
      bindAct('copy-context', () => this.copy(AI.buildContext(S), '数据上下文已复制'));
      bindAct('sync-garmin-hint', () => this.showSourceDialog());

      document.querySelectorAll('[data-del-pb]').forEach(el =>
        el.onclick = () => {
          S.state.pbs.splice(+el.dataset.delPb, 1); S.save(); this.render();
        });

      // AI 对话
      document.querySelectorAll('[data-ask]').forEach(el =>
        el.onclick = () => this.askAI(el.dataset.ask));
      const send = document.getElementById('ai-send');
      if (send) send.onclick = () => {
        const inp = document.getElementById('ai-input');
        this.askAI(inp ? inp.value.trim() : '');
      };
      const inp = document.getElementById('ai-input');
      if (inp) inp.onkeydown = e => {
        if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); this.askAI(inp.value.trim()); }
      };
    },

    /* ---------------------------------------------------------- 动作 */

    saveProfile() {
      const g = id => (document.getElementById(id) || {}).value;
      const p = S.state.profile;
      p.heightCm = +g('p-height') || p.heightCm;
      p.weightKg = +g('p-weight') || p.weightKg;
      p.bodyFatPct = +g('p-fat');
      p.skeletalMuscleKg = +g('p-muscle');
      p.restingHR = +g('p-rest') || p.restingHR;
      p.maxHR = +g('p-max') || p.maxHR;
      p.lthr = +g('p-lthr') || p.lthr;
      p.cadence = +g('p-cad') || p.cadence;
      p.overPronation = g('p-pronate') === '1';
      S.save(); this.toast('资料已保存，配速与选鞋已重算'); this.render();
    },

    saveAnchor() {
      const paceStr = (document.getElementById('a-pace') || {}).value || '';
      const hr = +(document.getElementById('a-hr') || {}).value;
      const note = (document.getElementById('a-note') || {}).value || '';
      if (!paceStr.trim()) { this.toast('填一个锚点配速，如 4:15'); return; }
      const sec = /:/.test(paceStr) ? E.parsePace(paceStr) : E.parseTime(paceStr);
      if (!isFinite(sec) || sec < 120 || sec > 900) { this.toast('配速格式不对，用 4:15 这种'); return; }
      S.state.anchor = { kind: 'mp', paceSec: sec, avgHr: hr || null, date: E.ymd(new Date()), note };
      S.save(); this.toast('锚点已保存，VDOT 重新校准'); this.render();
    },

    savePlanCfg() {
      const g = id => (document.getElementById(id) || {}).value;
      const c = S.state.planCfg;
      c.raceName = g('c-name') || c.raceName;
      c.raceDate = g('c-date') || c.raceDate;
      c.raceDistance = g('c-dist') || c.raceDistance;
      const tt = g('c-time');
      if (tt && /:/.test(tt)) c.targetTimeSec = E.parseTime(tt);
      c.startDate = g('c-start') || c.startDate;
      c.startWeeklyKm = +g('c-km') || c.startWeeklyKm;
      c.runDays = Math.min(6, Math.max(4, +g('c-days') || c.runDays));
      c.longRunCap = +g('c-long') || c.longRunCap;
      S.save();
      const d = S.derive();
      const idx = d.plan.weeks.findIndex(w => w.index === d.currentWeek.index);
      this.weekIdx = idx >= 0 ? idx : 0;
      this.toast('已重算：峰值 ' + d.plan.meta.peakKm + 'km，总量 ' + d.plan.meta.totalPlannedKm + 'km');
      this.render();
    },

    saveRecovery() {
      const g = id => (document.getElementById(id) || {}).value;
      const r = S.state.recovery;
      r.hrv = +g('r-hrv') || r.hrv;
      r.hrvBaselineLow = +g('r-low') || r.hrvBaselineLow;
      r.readinessScore = +g('r-ready') || r.readinessScore;
      r.sleepScore = +g('r-sleep') || r.sleepScore;
      r.trainingStatus = g('r-status') || r.trainingStatus;
      S.save(); this.toast('恢复数据已更新'); this.render();
    },

    addPB() {
      const dist = (document.getElementById('pb-dist') || {}).value;
      const timeStr = (document.getElementById('pb-time') || {}).value || '';
      const date = (document.getElementById('pb-date') || {}).value || '';
      const sec = E.parseTime(timeStr);
      if (!isFinite(sec)) { this.toast('成绩格式：1:33:31 或 42:22'); return; }
      S.state.pbs = S.state.pbs.filter(x => x.distance !== dist);
      S.state.pbs.push({ distance: dist, timeSec: sec, date, source: '手动录入' });
      const order = { '5k': 0, '10k': 1, half: 2, marathon: 3 };
      S.state.pbs.sort((a, b) => order[a.distance] - order[b.distance]);
      S.save(); this.toast('PB 已更新'); this.render();
    },

    openLogDialog(date) {
      const d = S.derive();
      const found = d.flat.find(x => x.session.date === date);
      const sess = found ? found.session : null;
      const existing = S.state.logs[date] || {};

      const dlg = document.createElement('dialog');
      dlg.innerHTML = '<h2 style="margin-bottom:12px">记录 ' + esc(date) + ' 执行</h2>'
        + (sess ? '<div class="callout info" style="margin-bottom:12px;font-size:12px">计划：'
          + esc((E.SESSION_META[sess.type] || {}).label) + ' ' + sess.distance + 'km @ '
          + P(sess.pace.fast) + '–' + P(sess.pace.slow) + '</div>' : '')
        + '<div class="grid g2" style="gap:0 12px">'
        + '<label class="field"><span>实际距离 km</span><input id="lg-dist" type="number" step="0.01" value="' + (existing.distance || '') + '"></label>'
        + '<label class="field"><span>平均配速</span><input id="lg-pace" placeholder="5:12" value="' + (existing.paceSec ? P(existing.paceSec) : '') + '"></label>'
        + '<label class="field"><span>平均心率</span><input id="lg-hr" type="number" value="' + (existing.avgHr || '') + '"></label>'
        + '<label class="field"><span>心率来源</span><select id="lg-belt">'
        + '<option value="1"' + (existing.hrBelt !== false ? ' selected' : '') + '>心率带（可信）</option>'
        + '<option value="0"' + (existing.hrBelt === false ? ' selected' : '') + '>光学腕表（存疑）</option></select></label>'
        + '</div>'
        + '<label class="field"><span>备注</span><textarea id="lg-note">' + esc(existing.note || '') + '</textarea></label>'
        + '<div class="row" style="justify-content:flex-end;gap:8px">'
        + '<button id="lg-cancel" class="ghost">取消</button>'
        + '<button id="lg-save" class="primary">保存</button></div>';

      document.body.appendChild(dlg);
      dlg.showModal();
      dlg.querySelector('#lg-cancel').onclick = () => dlg.close();
      dlg.querySelector('#lg-save').onclick = () => {
        const g = id => dlg.querySelector('#' + id).value;
        const paceSec = g('lg-pace') ? E.parsePace(g('lg-pace')) : null;
        const log = {
          distance: parseFloat(g('lg-dist')) || 0,
          paceSec: isFinite(paceSec) ? paceSec : null,
          avgHr: parseInt(g('lg-hr'), 10) || null,
          hrBelt: g('lg-belt') === '1',
          note: g('lg-note') || '',
        };
        if (!log.distance) { delete S.state.logs[date]; }
        else S.state.logs[date] = log;
        S.save();
        dlg.close(); dlg.remove();
        this.toast('已记录');
        this.render();
      };
      dlg.addEventListener('close', () => dlg.remove());
    },

    openShoeDialog(id) {
      const sh = id ? S.shoeById(id) : null;
      const x = sh || {
        name: '', brand: '', category: 'C', surface: 'road', size: 42, price: 0, rating: 3,
        weightG: 230, drop: 6, stackF: 24, stackR: 30, mileage: 0, lifeKm: 650, effectiveLifeKm: null,
        paceSweet: { fast: E.parsePace('4:30'), slow: E.parsePace('6:30') },
        paceUsable: null, maxDistanceKm: 15, minCadence: null,
        traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 3, durability: 3, weight: 3 },
        notFor: [], note: '',
      };
      const traitFields = E.TRAIT_KEYS.map(k => {
        const name = { cushion: '缓震', stability: '稳定', propulsion: '推进', responsiveness: '响应', durability: '耐久', weight: '轻量' }[k];
        return '<label class="field" style="margin-bottom:6px"><span>' + name + '</span>'
          + '<input type="number" min="1" max="5" step="1" data-trait="' + k + '" value="' + ((x.traits && x.traits[k]) || 3) + '"></label>';
      }).join('');

      const dlg = document.createElement('dialog');
      dlg.style.maxWidth = '560px';
      dlg.innerHTML = '<h2 style="margin-bottom:14px">' + (sh ? '编辑' : '新增') + '鞋款</h2>'
        + '<div class="grid g2" style="gap:0 12px">'
        + '<label class="field"><span>名称</span><input id="sh-name" value="' + esc(x.name) + '"></label>'
        + '<label class="field"><span>品牌</span><input id="sh-brand" value="' + esc(x.brand) + '"></label>'
        + '<label class="field"><span>分类</span><select id="sh-cat">'
        + ['A', 'B', 'C', 'D', 'E', 'T'].map(k => '<option value="' + k + '"' + (x.category === k ? ' selected' : '') + '>'
          + k + ' · ' + (E.CATEGORY_RULES[k] ? E.CATEGORY_RULES[k].label : '') + '</option>').join('') + '</select></label>'
        + '<label class="field"><span>场地</span><select id="sh-surface">'
        + '<option value="road"' + (x.surface === 'road' ? ' selected' : '') + '>路跑</option>'
        + '<option value="trail"' + (x.surface === 'trail' ? ' selected' : '') + '>越野</option></select></label>'
        + '<label class="field"><span>甜区起（快端）</span><input id="sh-sf" placeholder="4:30" value="' + (x.paceSweet ? P(x.paceSweet.fast) : '') + '"></label>'
        + '<label class="field"><span>甜区止（慢端）</span><input id="sh-ss" placeholder="6:30" value="' + (x.paceSweet ? P(x.paceSweet.slow) : '') + '"></label>'
        + '<label class="field"><span>已跑里程 km</span><input id="sh-mile" type="number" step="0.1" value="' + (x.mileage || 0) + '"></label>'
        + '<label class="field"><span>寿命上限 km</span><input id="sh-life" type="number" value="' + (x.lifeKm || 650) + '"></label>'
        + '<label class="field"><span>实测最佳寿命 km（可选）</span><input id="sh-eff" type="number" value="' + (x.effectiveLifeKm || '') + '"></label>'
        + '<label class="field"><span>单次上限 km</span><input id="sh-max" type="number" value="' + (x.maxDistanceKm || '') + '"></label>'
        + '<label class="field"><span>落差 mm</span><input id="sh-drop" type="number" step="0.5" value="' + (x.drop || '') + '"></label>'
        + '<label class="field"><span>重量 g</span><input id="sh-weight" type="number" value="' + (x.weightG || '') + '"></label>'
        + '</div>'
        + '<div class="row" style="gap:10px;align-items:flex-start;margin-bottom:10px"><span class="mute" style="font-size:11.5px;min-width:52px;padding-top:5px">特性 1–5</span>'
        + '<div class="grid" style="grid-template-columns:repeat(3,1fr);gap:0 8px;flex:1">' + traitFields + '</div></div>'
        + '<label class="field"><span>备注（会显示在卡片与选鞋理由里）</span><textarea id="sh-note">' + esc(x.note || '') + '</textarea></label>'
        + '<div class="row" style="justify-content:flex-end;gap:8px">'
        + '<button id="sh-cancel" class="ghost">取消</button>'
        + '<button id="sh-save" class="primary">保存</button></div>';

      document.body.appendChild(dlg);
      dlg.showModal();
      dlg.querySelector('#sh-cancel').onclick = () => dlg.close();
      dlg.querySelector('#sh-save').onclick = () => {
        const g = id => dlg.querySelector('#' + id).value;
        const sf = g('sh-sf'), ss = g('sh-ss');
        const traits = {};
        dlg.querySelectorAll('[data-trait]').forEach(el => { traits[el.dataset.trait] = clamp05(+el.value); });
        const obj = {
          name: g('sh-name') || '未命名',
          brand: g('sh-brand'),
          category: g('sh-cat'),
          surface: g('sh-surface'),
          mileage: parseFloat(g('sh-mile')) || 0,
          lifeKm: +g('sh-life') || 650,
          effectiveLifeKm: g('sh-eff') ? +g('sh-eff') : null,
          maxDistanceKm: g('sh-max') ? +g('sh-max') : null,
          drop: g('sh-drop') ? +g('sh-drop') : null,
          weightG: g('sh-weight') ? +g('sh-weight') : null,
          paceSweet: sf && ss && /:/.test(sf) && /:/.test(ss) ? { fast: E.parsePace(sf), slow: E.parsePace(ss) } : null,
          paceUsable: x.paceUsable || null,
          traits,
          notFor: x.notFor || [],
          note: g('sh-note'),
          rating: x.rating || 3,
          size: x.size || 42,
          price: x.price || 0,
        };
        if (sh) S.updateShoe(sh.id, obj);
        else S.addShoe(obj);
        dlg.close(); dlg.remove();
        this.toast('已保存');
        this.render();
      };
      dlg.addEventListener('close', () => dlg.remove());
    },

    showSourceDialog() {
      const dlg = document.createElement('dialog');
      dlg.style.maxWidth = '600px';
      dlg.innerHTML = '<h2 style="margin-bottom:12px">数据来源</h2>'
        + '<div class="md" style="font-size:12.5px">'
        + '<p>这个应用本身不联网，所有数据存在浏览器 localStorage 里。数据从两个地方来：</p>'
        + '<h3>1. 种子数据（已预置）</h3>'
        + '<ul><li>档案与体成分：<code>archive/InBody-20261117.csv</code>（InBody 260S，2026-11-16）</li>'
        + '<li>PB：Garmin personal_records（2026-11-18 拉取）</li>'
        + '<li>鞋库：<code>S26-27_跑鞋装备知识库.md</code> + Garmin gear 实测里程</li>'
        + '<li>恢复数据：Garmin training_status（2026-11-18）</li>'
        + '<li>实测锚点：<code>S26-27_南宁马拉松训练执行台账.md</code> W1（11.15 24km 末段）</li></ul>'
        + '<h3>2. 手动更新</h3>'
        + '<p>Garmin MCP 是本地 stdio 服务，浏览器调不到。要同步最新数据，在对话里让我拉 <code>garmin_gear</code>、'
        + '<code>garmin_training_status</code> 等接口，然后把数字填到「装备库 +里程」和「档案 / 恢复数据」里。'
        + '鞋里程也可以直接按鞋加。</p>'
        + '<h3>3. 备份</h3>'
        + '<p>档案页可以导出 JSON，换设备或清缓存前先导一份。</p>'
        + '</div>'
        + '<div class="row" style="justify-content:flex-end;margin-top:14px"><button id="src-ok" class="primary">知道了</button></div>';
      document.body.appendChild(dlg);
      dlg.showModal();
      dlg.querySelector('#src-ok').onclick = () => dlg.close();
      dlg.addEventListener('close', () => dlg.remove());
    },

    exportJson() {
      const blob = new Blob([S.exportJson()], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'marathon-coach-' + E.ymd(new Date()) + '.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      this.toast('已导出');
    },

    importJson() {
      const inp = document.createElement('input');
      inp.type = 'file';
      inp.accept = '.json,application/json';
      inp.onchange = () => {
        const f = inp.files && inp.files[0];
        if (!f) return;
        const r = new FileReader();
        r.onload = () => {
          try { S.importJson(String(r.result)); this.toast('已导入'); this.render(); }
          catch (e) { this.toast('导入失败：' + e.message); }
        };
        r.readAsText(f);
      };
      inp.click();
    },

    copy(text, msg) {
      const done = () => this.toast(msg || '已复制');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(() => this.fallbackCopy(text, done));
      } else this.fallbackCopy(text, done);
    },

    fallbackCopy(text, done) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); done(); } catch (e) { this.toast('复制失败，请手动选择'); }
      ta.remove();
    },

    async askAI(q) {
      if (!q || this.ai.busy) return;
      if (!AI.cloudAvailable()) {
        this.copy(AI.externalPrompt(S, q), 'prompt 已复制，粘贴到对话里即可');
        return;
      }
      this.ai.busy = true;
      this.ai.messages.push({ role: 'user', content: q });
      this.ai.messages.push({ role: 'assistant', content: '' });
      this.render();

      const last = this.ai.messages.length - 1;
      let acc = '';

      await AI.chat(S, q, {
        onChunk: chunk => {
          acc += chunk;
          this.ai.messages[last].content = acc;
          // render() 会重建 DOM，所以每次都重新查询容器，不能用闭包里的旧引用
          const log = document.getElementById('chat-log');
          if (!log) return;
          const bubbles = log.querySelectorAll('.msg.bot .md');
          const el = bubbles[bubbles.length - 1];
          if (el) el.innerHTML = mdToHtml(acc);
          else log.insertAdjacentHTML('beforeend',
            '<div class="msg bot"><div class="who">教练</div><div class="md">' + mdToHtml(acc) + '</div></div>');
          log.scrollTop = log.scrollHeight;
        },
        onDone: () => {
          this.ai.busy = false;
          this.render();
        },
        onError: e => {
          this.ai.busy = false;
          this.ai.messages[last].content = '调用失败：' + (e && e.message ? e.message : '未知错误')
            + '\n\n可以切到「本地解读」，或点「复制完整 prompt」到外部对话里用。';
          this.toast('模型调用失败');
          this.render();
        },
      });
    },
  };

  /* ---------------------------------------------------------- 小工具 */

  function clamp05(v) { return Math.min(5, Math.max(1, Math.round(v || 3))); }

  function field(label, id, value, type) {
    return '<label class="field"><span>' + label + '</span><input id="' + id + '" type="' + (type || 'text')
      + '" value="' + esc(value == null ? '' : value) + '"></label>';
  }

  /** 极简 Markdown → HTML（够用即可，全部转义后再替换） */
  function mdToHtml(src) {
    let t = String(src || '');
    const blocks = [];
    t = t.replace(/```([\s\S]*?)```/g, (m, code) => {
      blocks.push(code);
      return '\u0000PRE' + (blocks.length - 1) + '\u0000';
    });

    t = esc(t);

    // 标题
    t = t.replace(/^### (.*)$/gm, '<h3>$1</h3>');
    t = t.replace(/^## (.*)$/gm, '<h3>$1</h3>');
    // 引用
    t = t.replace(/^&gt; (.*)$/gm, '<blockquote>$1</blockquote>');
    // 粗斜
    t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
    // 表格
    t = t.replace(/^\|(.+)\|\s*$/gm, (m, row) => {
      if (/^[\s\-:|]+$/.test(row)) return '\u0000TBLSEP\u0000';
      const cells = row.split('|').map(c => c.trim());
      return '<tr>' + cells.map(c => '<td>' + c + '</td>').join('') + '</tr>';
    });
    t = t.replace(/(<tr>[\s\S]*?<\/tr>)(\s*\u0000TBLSEP\u0000)?/g, (m) => m.replace(/\u0000TBLSEP\u0000/g, ''));
    t = t.replace(/(?:<tr>[\s\S]*?<\/tr>\s*)+/g, m => '<table>' + m.replace(/\u0000TBLSEP\u0000/g, '') + '</table>');
    // 列表
    t = t.replace(/^(?:[-*]) (.*)$/gm, '<li>$1</li>');
    t = t.replace(/^\d+\. (.*)$/gm, '<li>$1</li>');
    t = t.replace(/(?:<li>[\s\S]*?<\/li>\s*)+/g, m => '<ul>' + m + '</ul>');
    // 段落
    t = t.split(/\n{2,}/).map(p => {
      if (/^\s*<(h3|ul|ol|table|blockquote|pre)/.test(p) || /^<\/(h3|ul|ol|table)>/.test(p)) return p;
      if (/^\u0000PRE/.test(p.trim())) return p;
      const s = p.trim();
      return s ? '<p>' + s.replace(/\n/g, '<br>') + '</p>' : '';
    }).join('');

    t = t.replace(/\u0000PRE(\d+)\u0000/g, (m, i) => '<pre><code>' + esc(blocks[+i]) + '</code></pre>');
    t = t.replace(/\u0000TBLSEP\u0000/g, '');
    return t;
  }

  root.UI = UI;
})(typeof window !== 'undefined' ? window : globalThis);
