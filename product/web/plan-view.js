(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridPlanView = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const SESSION_TYPES = [
    'easy', 'long', 'tempo', 'interval', 'race', 'strength', 'rest', 'cross',
  ];
  const SESSION_TEXT = {
    easy: '轻松跑',
    long: '长距离',
    tempo: '节奏跑',
    interval: '间歇',
    race: '比赛',
    strength: '力量训练',
    rest: '休息',
    cross: '交叉训练',
  };
  const INTENSITIES = ['easy', 'moderate', 'hard'];
  const INTENSITY_TEXT = { easy: '轻松', moderate: '中等', hard: '高强度' };
  const DAY_TEXT = {
    1: '周一', 2: '周二', 3: '周三', 4: '周四',
    5: '周五', 6: '周六', 7: '周日',
  };
  const CHECK_TEXT = {
    on_track: '按计划',
    adjust: '建议调整',
    rest: '建议休息',
    insufficient_data: '数据不足',
  };
  const GOAL_TEXT = { race: '比赛', general: '持续训练', recovery: '恢复' };
  const SOURCE_TEXT = {
    garmin_active: 'Garmin 训练计划',
    garmin_scheduled: 'Garmin 课表',
    upload: '上传计划',
    manual: '手动计划',
    generated_today: '生成今天',
    generated_week: '生成 7 天',
    generated_race: '比赛周期',
  };
  const STATUS_TEXT = {
    active: '使用中',
    draft: '草稿',
    completed: '已完成',
    archived: '已归档',
  };
  const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
  const MAX_WEEKS = 30;

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function text(value) {
    return String(value == null ? '' : value).trim();
  }

  function numberText(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return '';
    return String(Math.round(number * 10) / 10);
  }

  function optionalNumberText(value) {
    const label = numberText(value);
    return label || '';
  }

  function integer(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return null;
    const rounded = Math.round(number);
    return Math.abs(number - rounded) < 1e-9 ? rounded : null;
  }

  function dateLabel(value) {
    const raw = text(value);
    const match = DATE_RE.exec(raw.slice(0, 10));
    if (!match) return raw;
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    if (!year || !month || !day) return raw;
    const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][
      new Date(year, month - 1, day).getDay()
    ];
    return month + '/' + day + ' ' + weekday;
  }

  function todayISO() {
    const now = new Date();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return now.getFullYear() + '-' + month + '-' + day;
  }

  function sessionType(session) {
    const value = session && (session.session_type || session.type);
    return text(value).toLowerCase();
  }

  function sessionDayLabel(session) {
    const dated = dateLabel(session && session.date);
    if (dated) return dated;
    const day = integer(session && session.day_of_week);
    return day && DAY_TEXT[day] ? DAY_TEXT[day] : '待定';
  }

  function sessionState(session) {
    if (session && session.completed_activity_id) {
      return { text: '已完成', className: 'plan-session--done' };
    }
    const date = text(session && session.date);
    if (date && date.slice(0, 10) === todayISO()) {
      return { text: '今天', className: 'plan-session--today' };
    }
    return { text: '未完成', className: 'plan-session--todo' };
  }

  function renderSessionEditRow(session) {
    const item = session && typeof session === 'object' ? session : {};
    const id = text(item.id);
    if (!id) return '';
    return (
      '<tr class="plan-edit-row" data-edit-row="' + esc(id) + '" hidden>' +
        '<td colspan="8">' +
          '<div class="plan-edit">' +
            '<label class="field">日期' +
              '<input type="date" data-edit-field="date" value="' +
                esc(valueText(text(item.date).slice(0, 10))) + '">' +
            '</label>' +
            '<label class="field">课型' +
              '<select data-edit-field="session_type">' +
                typeOptions(sessionType(item)) +
              '</select>' +
            '</label>' +
            '<label class="field">距离 km' +
              '<input type="number" min="0" step="0.1" data-edit-field="distance_km" value="' +
                esc(valueText(item.distance_km)) + '">' +
            '</label>' +
            '<label class="field">备注' +
              '<input type="text" data-edit-field="notes" value="' +
                esc(valueText(item.notes)) + '">' +
            '</label>' +
            '<div class="plan-edit__actions">' +
              '<button type="button" class="btn btn--small" data-save-session="' +
                esc(id) + '">保存</button>' +
              '<button type="button" class="btn btn--small btn--ghost" ' +
                'data-cancel-edit="' + esc(id) + '">取消</button>' +
            '</div>' +
          '</div>' +
        '</td>' +
      '</tr>'
    );
  }

  function renderWeekSession(session, editable) {
    const item = session && typeof session === 'object' ? session : {};
    const type = sessionType(item);
    const state = sessionState(item);
    const distance = optionalNumberText(item.distance_km);
    const duration = optionalNumberText(item.duration_min);
    const intensity = text(item.intensity);
    const pace = text(item.target_pace);
    const id = text(item.id);
    const edit = editable && id
      ? '<td><button type="button" class="btn btn--small btn--ghost" ' +
        'data-edit-session="' + esc(id) + '">编辑</button></td>'
      : '<td></td>';
    return (
      '<tr class="plan-session ' + state.className + '"' +
        (id ? ' data-plan-session="' + esc(id) + '"' : '') + '>' +
        '<td>' + esc(sessionDayLabel(item)) + '</td>' +
        '<td>' + esc(SESSION_TEXT[type] || type || '训练') + '</td>' +
        '<td>' + (distance ? esc(distance) + ' km' : '—') + '</td>' +
        '<td>' + (duration ? esc(duration) + ' 分钟' : '—') + '</td>' +
        '<td>' + (pace ? esc(pace) : '—') + '</td>' +
        '<td>' + (intensity ? esc(INTENSITY_TEXT[intensity] || intensity) : '—') + '</td>' +
        '<td>' + esc(state.text) + '</td>' +
        edit +
      '</tr>'
    );
  }

  function weekIndexes(sessions) {
    const seen = [];
    sessions.forEach(function (session) {
      const index = integer(session && session.week_index);
      if (index && seen.indexOf(index) === -1) seen.push(index);
    });
    return seen.sort(function (a, b) { return a - b; });
  }

  function weekSessions(sessions, weekIndex) {
    return sessions.filter(function (session) {
      return integer(session && session.week_index) === weekIndex;
    }).sort(function (a, b) {
      const aDate = text(a.date);
      const bDate = text(b.date);
      if (aDate && bDate && aDate !== bDate) return aDate < bDate ? -1 : 1;
      if (aDate && !bDate) return -1;
      if (!aDate && bDate) return 1;
      return (integer(a.day_of_week) || 0) - (integer(b.day_of_week) || 0);
    });
  }

  function renderWeek(plan, options) {
    if (!plan || typeof plan !== 'object') {
      return (
        '<section class="plan plan--empty" aria-label="当前计划">' +
          '<p class="muted">还没有计划。同步 Garmin 或上传一份计划后会显示在这里。</p>' +
        '</section>'
      );
    }

    const pending = !!(options && options.pendingActivation);
    const sessions = Array.isArray(plan.sessions) ? plan.sessions : [];
    const indexes = weekIndexes(sessions);
    const current = integer(plan.current_week);
    let activeWeek = current && current > 0 ? current : (indexes[0] || 1);
    let currentSessions = weekSessions(sessions, activeWeek);
    if (!currentSessions.length && indexes.length) {
      activeWeek = indexes[0];
      currentSessions = weekSessions(sessions, activeWeek);
    }

    const goalType = text(plan.goal_type);
    const goal = goalType
      ? (GOAL_TEXT[goalType] || goalType)
      : (text(plan.race_date) ? '比赛' : '训练');
    const meta = [];
    meta.push('目标：' + goal);
    if (text(plan.start_date)) meta.push('开始 ' + text(plan.start_date));
    if (text(plan.race_date)) meta.push('比赛 ' + text(plan.race_date));
    meta.push('第 ' + activeWeek + ' 周');
    if (indexes.length > 1) meta.push('共 ' + indexes.length + ' 周');

    const badge = plan.read_only
      ? '<span class="tag tag--warn">只读</span>'
      : '<span class="tag">可编辑</span>';
    const editable = !plan.read_only && !!text(plan.id);
    const eyebrow = pending ? '副本（待激活）' : '当前计划';
    let note = plan.read_only
      ? '<p class="plan__note">Garmin 同步的计划是只读快照。复制成自己的计划后可以编辑课程。</p>'
      : '';
    if (pending) {
      note =
        '<p class="plan__note">这是副本，还没有激活；点「激活此计划」后才会用于今天的课表。</p>';
    }

    const table = currentSessions.length
      ? (
        '<div class="plan-week-wrap">' +
          '<table class="plan-week">' +
            '<thead><tr><th>日期</th><th>课型</th><th>距离</th><th>时长</th>' +
              '<th>目标配速</th><th>强度</th><th>状态</th><th></th></tr></thead>' +
            '<tbody>' + currentSessions.map(function (session) {
              return renderWeekSession(session, editable) +
                (editable ? renderSessionEditRow(session) : '');
            }).join('') + '</tbody>' +
          '</table>' +
        '</div>'
      )
      : '<p class="muted">这一周还没有课。</p>';

    return (
      '<section class="plan' + (pending ? ' plan--pending' : '') +
        '" aria-label="' + esc(eyebrow) + '">' +
        '<header class="plan__head">' +
          '<p class="plan__eyebrow">' + esc(eyebrow) + ' ' + badge + '</p>' +
          '<h2>' + esc(plan.name || '训练计划') + '</h2>' +
          '<p class="plan__meta">' + esc(meta.join(' · ')) + '</p>' +
          note +
        '</header>' +
        '<div class="plan__week">' +
          '<h3>第 ' + activeWeek + ' 周课表</h3>' +
          table +
        '</div>' +
      '</section>'
    );
  }

  function renderCheck(check) {
    if (!check || typeof check !== 'object') return '';
    const status = text(check.status);
    const label = CHECK_TEXT[status] || status || '待检查';
    const reasons = Array.isArray(check.reasons) ? check.reasons : [];
    const evidence = Array.isArray(check.evidence) ? check.evidence : [];
    const reasonItems = reasons.map(function (reason) {
      return '<li>' + esc(reason) + '</li>';
    }).join('');
    let metricText = '';
    if (check.metrics && typeof check.metrics === 'object') {
      const km = optionalNumberText(check.metrics.planned_week_km);
      const longKm = optionalNumberText(check.metrics.planned_long_km);
      const parts = [];
      if (km) parts.push('计划周量 ' + km + ' km');
      if (longKm) parts.push('最长课 ' + longKm + ' km');
      if (parts.length) metricText = parts.join(' · ');
    }
    return (
      '<article class="plan-check plan-check--' + esc(status) + '">' +
        '<h3>本周检查</h3>' +
        '<p class="plan-check__verdict">结论：<strong>' + esc(label) + '</strong></p>' +
        (reasonItems ? '<ul class="plan-check__reasons">' + reasonItems + '</ul>' : '') +
        (evidence.length
          ? '<p class="plan-check__evidence">依据：' +
            esc(evidence.join('；')) + '</p>'
          : '') +
        (metricText ? '<p class="plan-check__evidence">' + esc(metricText) + '</p>' : '') +
      '</article>'
    );
  }

  function typeOptions(current) {
    const selected = SESSION_TYPES.indexOf(current) === -1 ? '' : current;
    let html = '<option value="">选择课型</option>';
    SESSION_TYPES.forEach(function (type) {
      html += '<option value="' + esc(type) + '"' +
        (selected === type ? ' selected' : '') + '>' +
        esc(SESSION_TEXT[type]) + '</option>';
    });
    return html;
  }

  function dayOptions(current) {
    const selected = integer(current);
    let html = '<option value="">未指定</option>';
    Object.keys(DAY_TEXT).forEach(function (key) {
      html += '<option value="' + key + '"' +
        (selected === Number(key) ? ' selected' : '') + '>' +
        esc(DAY_TEXT[key]) + '</option>';
    });
    return html;
  }

  function intensityOptions(current) {
    const selected = INTENSITIES.indexOf(current) === -1 ? '' : current;
    let html = '<option value="">未指定</option>';
    INTENSITIES.forEach(function (value) {
      html += '<option value="' + esc(value) + '"' +
        (selected === value ? ' selected' : '') + '>' +
        esc(INTENSITY_TEXT[value]) + '</option>';
    });
    return html;
  }

  function valueText(value) {
    return value == null ? '' : String(value);
  }

  function renderSessionRow(weekIndex, session) {
    const item = session && typeof session === 'object' ? session : {};
    const week = integer(weekIndex) || 1;
    return (
      '<tr class="draft-row" data-session data-week="' + week + '">' +
        '<td><select data-field="day_of_week" aria-label="星期">' +
          dayOptions(item.day_of_week) + '</select></td>' +
        '<td><input type="date" data-field="date" aria-label="日期" value="' +
          esc(valueText(item.date)) + '"></td>' +
        '<td><select data-field="type" aria-label="课型">' +
          typeOptions(sessionType(item)) + '</select></td>' +
        '<td><input type="number" min="0" step="0.1" data-field="distance_km" ' +
          'aria-label="距离 km" value="' +
          esc(valueText(item.distance_km)) + '"></td>' +
        '<td><input type="number" min="0" step="1" data-field="duration_min" ' +
          'aria-label="时长 分钟" value="' +
          esc(valueText(item.duration_min)) + '"></td>' +
        '<td><input type="text" data-field="target_pace" aria-label="目标配速" value="' +
          esc(valueText(item.target_pace)) + '"></td>' +
        '<td><select data-field="intensity" aria-label="强度">' +
          intensityOptions(text(item.intensity).toLowerCase()) + '</select></td>' +
        '<td><input type="text" data-field="notes" aria-label="备注" value="' +
          esc(valueText(item.notes)) + '"></td>' +
        '<td><button type="button" class="btn btn--small btn--ghost" ' +
          'data-remove-session>删除</button></td>' +
      '</tr>'
    );
  }

  function draftWeeks(draft) {
    const weeks = draft && Array.isArray(draft.weeks) ? draft.weeks : [];
    if (!weeks.length) return [{ week_index: 1, sessions: [] }];
    return weeks.map(function (week, position) {
      const item = week && typeof week === 'object' ? week : {};
      const index = integer(item.week_index) || position + 1;
      return { week_index: index, sessions: Array.isArray(item.sessions) ? item.sessions : [] };
    }).sort(function (a, b) { return a.week_index - b.week_index; });
  }

  function renderDraftWeek(week) {
    const rows = week.sessions.map(function (session) {
      return renderSessionRow(week.week_index, session);
    }).join('');
    return (
      '<fieldset class="draft-week" data-week="' + week.week_index + '">' +
        '<legend>第 ' + week.week_index + ' 周</legend>' +
        '<div class="draft-table-wrap">' +
          '<table class="draft-table">' +
            '<thead><tr><th>星期</th><th>日期</th><th>课型</th><th>距离 km</th>' +
              '<th>时长 min</th><th>目标配速</th><th>强度</th><th>备注</th><th></th></tr></thead>' +
            '<tbody>' + rows + '</tbody>' +
          '</table>' +
        '</div>' +
        '<button type="button" class="btn btn--small btn--ghost" ' +
          'data-add-session data-week="' + week.week_index + '">添加一节课</button>' +
      '</fieldset>'
    );
  }

  function renderDraft(draft) {
    const data = draft && typeof draft === 'object' ? draft : {};
    const weeks = draftWeeks(data);
    return (
      '<div class="draft">' +
        '<div class="draft-head">' +
          '<label class="field">计划名称' +
            '<input type="text" data-draft-field="plan_name" value="' +
              esc(valueText(data.plan_name)) + '">' +
          '</label>' +
          '<label class="field">开始日期' +
            '<input type="date" data-draft-field="start_date" value="' +
              esc(valueText(data.start_date)) + '">' +
          '</label>' +
          '<label class="field">比赛日期' +
            '<input type="date" data-draft-field="race_date" value="' +
              esc(valueText(data.race_date)) + '">' +
          '</label>' +
          '<label class="field">当前第几周' +
            '<input type="number" min="1" max="' + MAX_WEEKS + '" step="1" ' +
              'data-draft-field="current_week" value="' +
              esc(valueText(data.current_week)) + '">' +
          '</label>' +
        '</div>' +
        '<p class="draft__hint">没有日期的课程需要填写开始日期或当前周；确认前不会生效。</p>' +
        weeks.map(renderDraftWeek).join('') +
      '</div>'
    );
  }

  function nodeList(value) {
    if (!value) return [];
    return Array.prototype.slice.call(value);
  }

  function nodeValue(node) {
    return node ? text(node.value) : '';
  }

  function readField(row, name) {
    if (!row || typeof row.querySelector !== 'function') return '';
    return nodeValue(row.querySelector('[data-field="' + name + '"]'));
  }

  function readHeader(root, name) {
    if (!root || typeof root.querySelector !== 'function') return '';
    return nodeValue(root.querySelector('[data-draft-field="' + name + '"]'));
  }

  function nodeAttribute(node, name) {
    if (!node) return '';
    if (typeof node.getAttribute === 'function') {
      const attribute = node.getAttribute(name);
      if (attribute != null) return text(attribute);
    }
    if (node.dataset && node.dataset.week != null) return text(node.dataset.week);
    return '';
  }

  function parseOptionalInt(raw, minimum, maximum) {
    if (!raw) return { ok: true, value: null };
    if (!/^-?\d+$/.test(raw)) return { ok: false, value: null };
    const value = Number(raw);
    if (value < minimum || value > maximum) return { ok: false, value: null };
    return { ok: true, value: value };
  }

  function parseOptionalNumber(raw) {
    if (!raw) return { ok: true, value: null };
    const value = Number(raw);
    if (!Number.isFinite(value) || value < 0) return { ok: false, value: null };
    return { ok: true, value: value };
  }

  function parseOptionalDate(raw) {
    if (!raw) return { ok: true, value: null };
    if (!DATE_RE.test(raw)) return { ok: false, value: null };
    const value = new Date(raw + 'T00:00:00');
    if (Number.isNaN(value.getTime())) return { ok: false, value: null };
    return { ok: true, value: raw };
  }

  function readDraftSession(row) {
    const day = parseOptionalInt(readField(row, 'day_of_week'), 1, 7);
    const date = parseOptionalDate(readField(row, 'date'));
    const type = readField(row, 'type').toLowerCase();
    const distance = parseOptionalNumber(readField(row, 'distance_km'));
    const duration = parseOptionalNumber(readField(row, 'duration_min'));
    const intensity = readField(row, 'intensity').toLowerCase();
    const pace = readField(row, 'target_pace');
    const notes = readField(row, 'notes');

    if (
      !day.ok || !date.ok || !distance.ok || !duration.ok ||
      (intensity && INTENSITIES.indexOf(intensity) === -1)
    ) {
      return { ok: false };
    }
    const hasContent = !!(
      date.value || type || distance.value != null || duration.value != null ||
      pace || intensity || notes || day.value != null
    );
    if (!hasContent) return { ok: true, empty: true };
    if (SESSION_TYPES.indexOf(type) === -1) return { ok: false };

    return {
      ok: true,
      empty: false,
      session: {
        day_of_week: day.value,
        date: date.value,
        type: type,
        distance_km: distance.value,
        duration_min: duration.value,
        target_pace: pace || null,
        intensity: intensity || null,
        notes: notes || null,
      },
    };
  }

  function readDraftFromTable(root) {
    if (!root || typeof root.querySelectorAll !== 'function') return null;

    const startDate = parseOptionalDate(readHeader(root, 'start_date'));
    const raceDate = parseOptionalDate(readHeader(root, 'race_date'));
    const currentWeek = parseOptionalInt(
      readHeader(root, 'current_week'),
      1,
      MAX_WEEKS
    );
    if (!startDate.ok || !raceDate.ok || !currentWeek.ok) return null;

    const rows = nodeList(root.querySelectorAll('[data-session]'));
    const weeks = [];
    const byWeek = {};
    for (let index = 0; index < rows.length; index += 1) {
      const row = rows[index];
      const week = parseOptionalInt(nodeAttribute(row, 'data-week'), 1, MAX_WEEKS);
      if (!week.ok || week.value == null) return null;
      const parsed = readDraftSession(row);
      if (!parsed.ok) return null;
      if (parsed.empty) continue;

      if (!byWeek[week.value]) {
        byWeek[week.value] = { week_index: week.value, sessions: [] };
        weeks.push(byWeek[week.value]);
      }
      byWeek[week.value].sessions.push(parsed.session);
    }

    if (!weeks.length) return null;
    weeks.sort(function (a, b) { return a.week_index - b.week_index; });

    return {
      plan_name: readHeader(root, 'plan_name') || null,
      start_date: startDate.value,
      race_date: raceDate.value,
      current_week: currentWeek.value,
      weeks: weeks,
    };
  }

  function renderPlanList(plans, currentId) {
    const list = Array.isArray(plans) ? plans : [];
    if (!list.length) {
      return '<p class="muted">还没有保存的计划。</p>';
    }
    const current = text(currentId);
    return '<ul class="plan-list">' + list.map(function (plan) {
      const item = plan && typeof plan === 'object' ? plan : {};
      const id = text(item.id);
      const status = text(item.status) || 'active';
      const source = text(item.source);
      const isCurrent = id && id === current;
      const meta = [];
      if (source) meta.push(SOURCE_TEXT[source] || source);
      meta.push(STATUS_TEXT[status] || status);
      if (text(item.start_date)) meta.push('开始 ' + text(item.start_date));
      if (item.current_week) meta.push('第 ' + integer(item.current_week) + ' 周');
      if (Array.isArray(item.sessions)) {
        meta.push(item.sessions.length + ' 节课');
      }
      const action = isCurrent
        ? '<span class="tag">当前</span>'
        : (status === 'active' && id
          ? '<button type="button" class="btn btn--small btn--ghost" ' +
            'data-plan-activate="' + esc(id) + '">切换到此计划</button>'
          : '');
      return (
        '<li class="plan-list__item' + (isCurrent ? ' plan-list__item--current' : '') + '"' +
          (id ? ' data-plan="' + esc(id) + '"' : '') + '>' +
          '<div class="plan-list__meta">' +
            '<strong>' + esc(item.name || '训练计划') + '</strong>' +
            '<span>' + esc(meta.join(' · ')) + '</span>' +
          '</div>' +
          action +
        '</li>'
      );
    }).join('') + '</ul>';
  }

  return {
    renderWeek: renderWeek,
    renderCheck: renderCheck,
    renderDraft: renderDraft,
    renderPlanList: renderPlanList,
    renderSessionRow: renderSessionRow,
    readDraftFromTable: readDraftFromTable,
  };
});
