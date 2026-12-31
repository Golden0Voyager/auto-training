const test = require('node:test');
const assert = require('node:assert');

const P = require('../plan-view.js');

function fakeNode(value) {
  return {
    value: value == null ? '' : String(value),
    dataset: {},
    getAttribute: function () {
      return null;
    },
    querySelector: function () {
      return null;
    },
  };
}

function fakeRow(week, fields) {
  const values = fields || {};
  return {
    dataset: { week: String(week) },
    getAttribute: function (name) {
      return name === 'data-week' ? String(week) : null;
    },
    querySelector: function (selector) {
      const match = /\[data-field="([^"]+)"\]/.exec(selector);
      if (!match) return null;
      const name = match[1];
      return Object.prototype.hasOwnProperty.call(values, name)
        ? fakeNode(values[name])
        : null;
    },
  };
}

function fakeRoot(options) {
  const config = options || {};
  const rows = config.rows || [];
  const header = config.header || {};
  return {
    querySelectorAll: function (selector) {
      return selector === '[data-session]' ? rows : [];
    },
    querySelector: function (selector) {
      const match = /\[data-draft-field="([^"]+)"\]/.exec(selector);
      if (!match) return null;
      return Object.prototype.hasOwnProperty.call(header, match[1])
        ? fakeNode(header[match[1]])
        : null;
    },
  };
}

function fakeRootWithNoRows() {
  return fakeRoot({ rows: [] });
}

test('renderDraft shows editable session fields', () => {
  const html = P.renderDraft({weeks:[{week_index:1,sessions:[
    {day_of_week:1,type:'easy',distance_km:8,target_pace:'5:45-6:15',notes:null}]}]});
  assert.ok(html.includes('第 1 周'));
  assert.ok(html.includes('8'));
  assert.ok(html.includes('data-session'));
});

test('readDraftFromTable rejects empty plan', () => {
  assert.equal(P.readDraftFromTable(fakeRootWithNoRows()), null);
});

test('renderDraft keeps editable inputs and add/remove controls', () => {
  const html = P.renderDraft({weeks:[{week_index:1,sessions:[]}]});
  assert.ok(html.includes('data-add-session'));
  assert.ok(html.includes('data-remove-session') === false);

  const withRow = P.renderDraft({weeks:[{week_index:1,sessions:[
    {day_of_week:2,type:'tempo',distance_km:10,duration_min:40,
     target_pace:'4:30',intensity:'hard',notes:'节奏跑'}]}]});
  assert.ok(withRow.includes('data-session'));
  assert.ok(withRow.includes('data-remove-session'));
  assert.ok(withRow.includes('data-field="type"'));
  assert.ok(withRow.includes('data-field="distance_km"'));
  assert.ok(withRow.includes('data-field="target_pace"'));
  assert.ok(withRow.includes('data-field="intensity"'));
  assert.ok(withRow.includes('data-field="notes"'));
  assert.ok(withRow.includes('value="10"'));
  assert.ok(withRow.includes('value="节奏跑"'));
});

test('renderDraft includes plan name and dates and escapes markup', () => {
  const html = P.renderDraft({
    plan_name: '<script>x</script>',
    start_date: '2026-12-28',
    race_date: '2027-03-01',
    weeks: [{week_index: 1, sessions: [{
      day_of_week: 3, type: 'long', distance_km: 24,
      target_pace: '<b>5:30</b>', notes: '带 "引号"',
    }]}],
  });
  assert.ok(!html.includes('<script>x</script>'));
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(html.includes('data-draft-field="plan_name"'));
  assert.ok(html.includes('data-draft-field="start_date"'));
  assert.ok(html.includes('data-draft-field="race_date"'));
  assert.ok(html.includes('value="2026-12-28"'));
  assert.ok(!html.includes('undefined'));
});

test('renderDraft falls back to one empty week', () => {
  const html = P.renderDraft(null);
  assert.ok(html.includes('第 1 周'));
  assert.ok(html.includes('data-add-session'));
  assert.ok(!html.includes('undefined'));
});

test('readDraftFromTable reads header and grouped sessions', () => {
  const root = fakeRoot({
    header: {
      plan_name: '冬训 10K',
      start_date: '2026-12-28',
      race_date: '',
    },
    rows: [
      fakeRow(1, {
        day_of_week: '1', date: '', type: 'easy', distance_km: '8',
        duration_min: '', target_pace: '5:45-6:15', intensity: 'easy', notes: '',
      }),
      fakeRow(2, {
        day_of_week: '', date: '2027-01-10', type: 'race', distance_km: '10',
        duration_min: '50', target_pace: '', intensity: 'hard', notes: '比赛日',
      }),
    ],
  });
  assert.deepEqual(P.readDraftFromTable(root), {
    plan_name: '冬训 10K',
    start_date: '2026-12-28',
    race_date: null,
    current_week: null,
    weeks: [
      {
        week_index: 1,
        sessions: [{
          day_of_week: 1, date: null, type: 'easy', distance_km: 8,
          duration_min: null, target_pace: '5:45-6:15',
          intensity: 'easy', notes: null,
        }],
      },
      {
        week_index: 2,
        sessions: [{
          day_of_week: null, date: '2027-01-10', type: 'race',
          distance_km: 10, duration_min: 50, target_pace: null,
          intensity: 'hard', notes: '比赛日',
        }],
      },
    ],
  });
});

test('readDraftFromTable skips blank rows and rejects invalid values', () => {
  const blank = fakeRow(1, {
    day_of_week: '', date: '', type: '', distance_km: '',
    duration_min: '', target_pace: '', intensity: '', notes: '',
  });
  const valid = fakeRow(1, { type: 'rest' });
  assert.ok(P.readDraftFromTable(fakeRoot({ rows: [blank, valid] })));

  assert.equal(P.readDraftFromTable(fakeRoot({ rows: [blank] })), null);
  assert.equal(
    P.readDraftFromTable(fakeRoot({ rows: [fakeRow(1, { type: 'walk' })] })),
    null
  );
  assert.equal(
    P.readDraftFromTable(fakeRoot({ rows: [fakeRow(1, { type: 'easy', distance_km: '-3' })] })),
    null
  );
  assert.equal(
    P.readDraftFromTable(fakeRoot({ rows: [fakeRow(99, { type: 'easy' })] })),
    null
  );
  assert.equal(
    P.readDraftFromTable(fakeRoot({
      header: { start_date: '2026/12/28' },
      rows: [fakeRow(1, { type: 'easy' })],
    })),
    null
  );
});

test('renderWeek shows plan header, current week and session state', () => {
  const html = P.renderWeek({
    name: '示例马拉松 12 周',
    goal_type: 'race',
    start_date: '2026-11-09',
    race_date: '2027-02-01',
    current_week: 2,
    read_only: true,
    sessions: [
      { id: 's1', week_index: 1, day_of_week: 3, session_type: 'easy', distance_km: 8 },
      {
        id: 's2', week_index: 2, day_of_week: 1, date: '2026-12-21',
        session_type: 'long', distance_km: 24, target_pace: '5:30-5:45',
        intensity: 'moderate', completed_activity_id: 5,
      },
      { id: 's3', week_index: 2, day_of_week: 7, session_type: 'rest' },
    ],
  });
  assert.ok(html.includes('示例马拉松 12 周'));
  assert.ok(html.includes('第 2 周'));
  assert.ok(html.includes('长距离'));
  assert.ok(html.includes('24'));
  assert.ok(html.includes('5:30-5:45'));
  assert.ok(html.includes('只读'));
  assert.ok(html.includes('已完成'));
  assert.ok(html.includes('休息'));
  assert.ok(!html.includes('轻松跑'));
  assert.ok(!html.includes('undefined'));
});

test('renderWeek labels a copied plan as pending, not current', () => {
  const copy = {
    id: 'manual:u:1',
    name: '冬训 10K（副本）',
    current_week: 1,
    read_only: false,
    sessions: [{
      id: 's1', week_index: 1, day_of_week: 1,
      session_type: 'easy', distance_km: 8,
    }],
  };

  const current = P.renderWeek(copy);
  assert.ok(current.includes('当前计划'));
  assert.ok(!current.includes('副本（待激活）'));
  assert.ok(!current.includes('plan--pending'));

  const pending = P.renderWeek(copy, { pendingActivation: true });
  assert.ok(pending.includes('副本（待激活）'));
  assert.ok(pending.includes('还没有激活'));
  assert.ok(pending.includes('plan--pending'));
  assert.ok(!pending.includes('当前计划'));
});

test('renderWeek tolerates no plan and missing sessions', () => {
  assert.ok(P.renderWeek(null).includes('还没有计划'));
  const html = P.renderWeek({ name: '空计划', current_week: 1 });
  assert.ok(html.includes('空计划'));
  assert.ok(html.includes('这一周还没有课'));
  assert.ok(!html.includes('undefined'));
});

test('renderCheck shows status reasons and evidence', () => {
  const html = P.renderCheck({
    status: 'adjust',
    reasons: ['计划周量增幅偏大'],
    evidence: ['最近 4 周共 40.0 km'],
    metrics: { planned_week_km: 50 },
  });
  assert.ok(html.includes('建议调整'));
  assert.ok(html.includes('计划周量增幅偏大'));
  assert.ok(html.includes('最近 4 周共 40.0 km'));
  assert.equal(P.renderCheck(null), '');
});

test('renderDraft includes current week and readDraftFromTable reads it', () => {
  const rendered = P.renderDraft({
    plan_name: '冬训',
    weeks: [{ week_index: 1, sessions: [] }],
  });
  assert.ok(rendered.includes('data-draft-field="current_week"'));

  const root = fakeRoot({
    header: { plan_name: '冬训', current_week: '3' },
    rows: [fakeRow(1, { type: 'easy', distance_km: '8' })],
  });
  const draft = P.readDraftFromTable(root);
  assert.equal(draft.current_week, 3);
});

test('renderWeek shows session edit controls only for editable plans', () => {
  const editable = P.renderWeek({
    id: 'manual:u:1',
    name: '可编辑计划',
    current_week: 1,
    read_only: false,
    sessions: [{
      id: 's1', week_index: 1, day_of_week: 1,
      session_type: 'easy', distance_km: 8, notes: '轻松',
    }],
  });
  assert.ok(editable.includes('data-edit-session="s1"'));
  assert.ok(editable.includes('data-edit-row="s1"'));
  assert.ok(editable.includes('data-save-session="s1"'));
  assert.ok(editable.includes('data-edit-field="date"'));
  assert.ok(editable.includes('data-edit-field="session_type"'));
  assert.ok(editable.includes('data-edit-field="distance_km"'));
  assert.ok(editable.includes('data-edit-field="notes"'));

  const readOnly = P.renderWeek({
    id: 'garmin:u:1',
    name: '只读计划',
    current_week: 1,
    read_only: true,
    sessions: [{
      id: 's1', week_index: 1, day_of_week: 1,
      session_type: 'easy', distance_km: 8,
    }],
  });
  assert.ok(!readOnly.includes('data-edit-session'));
  assert.ok(!readOnly.includes('data-save-session'));
});

test('renderPlanList lists plans and activate actions', () => {
  const html = P.renderPlanList([
    {
      id: 'manual:u:1', name: '当前计划', source: 'manual',
      status: 'active', current_week: 2, sessions: [{ id: 's1' }],
    },
    {
      id: 'manual:u:2', name: '旧计划（副本）', source: 'manual',
      status: 'active', current_week: 1, sessions: [],
    },
    {
      id: 'garmin:u:1', name: '完成的计划', source: 'garmin_active',
      status: 'completed', sessions: [],
    },
  ], 'manual:u:1');

  assert.ok(html.includes('当前计划'));
  assert.ok(html.includes('旧计划（副本）'));
  assert.ok(html.includes('data-plan-activate="manual:u:2"'));
  assert.ok(!html.includes('data-plan-activate="manual:u:1"'));
  assert.ok(!html.includes('data-plan-activate="garmin:u:1"'));
  assert.ok(html.includes('已完成'));
  assert.ok(!html.includes('undefined'));
});


test('renderGenerationMeta explains both week baselines without inventing values', () => {
  const measured = P.renderGenerationMeta({
    source: 'generated_week', basis: 'recent_28d',
    baseline_weekly_km: 40, target_weekly_km: 44, run_days: 5,
  });
  assert.ok(measured.includes('最近 28 天实测周均 40 km'));
  assert.ok(measured.includes('目标周量 44 km（+10%）'));
  assert.ok(measured.includes('7 天共 5 个跑日'));

  const reported = P.renderGenerationMeta({
    source: 'generated_week', basis: 'self_reported',
    baseline_weekly_km: 20, target_weekly_km: 20,
  });
  assert.ok(reported.includes('按自报周跑量 20 km'));
  assert.ok(reported.includes('（不加量）'));
  assert.ok(!reported.includes('undefined'));
  assert.ok(!reported.includes('NaN'));
  assert.ok(!reported.includes('0 个跑日'));
});

test('renderGenerationMeta shows race metrics and every escaped warning', () => {
  const html = P.renderGenerationMeta({
    source: 'generated_race', basis: 'self_reported',
    baseline_weekly_km: 30, peak_weekly_km: 45, weeks: 16,
    warnings: ['距离比赛超过 16 周，之后重新生成', '目标激进 <请核对>'],
  });
  assert.ok(html.includes('基线来源：自报周跑量'));
  assert.ok(html.includes('基线周量 30 km'));
  assert.ok(html.includes('峰值周量 45 km'));
  assert.ok(html.includes('共 16 周'));
  assert.ok(html.includes('距离比赛超过 16 周'));
  assert.ok(html.includes('目标激进 &lt;请核对&gt;'));
  assert.ok(!html.includes('<请核对>'));
  assert.equal(P.renderGenerationMeta({ source: 'unknown' }), '');
});

test('renderDraft collapses long drafts and opens first and actual race weeks', () => {
  const html = P.renderDraft({ weeks: [
    { week_index: 1, focus: '基础期 · 周量约 40 km', sessions: [{ type: 'easy' }] },
    { week_index: 2, focus: '强化期', sessions: [{ type: 'tempo' }] },
    { week_index: 3, focus: '比赛周', sessions: [{ type: 'race' }] },
  ] });
  const tags = html.match(/<details class="draft-week"[^>]*>/g);
  assert.equal(tags.length, 3);
  assert.ok(tags[0].includes(' open'));
  assert.ok(!tags[1].includes(' open'));
  assert.ok(tags[2].includes(' open'));
  assert.ok(html.includes('基础期 · 周量约 40 km'));
  assert.ok(html.includes('data-label="目标配速"'));
});

test('renderDraft does not invent a race week for truncated drafts', () => {
  const weeks = Array.from({ length: 16 }, (_, index) => ({
    week_index: index + 1,
    focus: index % 2 ? '强化期' : '基础期',
    sessions: [{ type: 'easy' }],
  }));
  const html = P.renderDraft({ weeks });
  const tags = html.match(/<details class="draft-week"[^>]*>/g);
  assert.equal(tags.length, 16);
  assert.equal(tags.filter(tag => tag.includes(' open')).length, 1);
  assert.ok(!html.includes('比赛周'));
});

test('readDraftFromTable reports the invalid field and week', () => {
  const row = fakeRow(4, { type: 'easy', distance_km: '-2' });
  const issues = [];
  assert.equal(P.readDraftFromTable(fakeRoot({ rows: [row] }), issues), null);
  assert.equal(issues.length, 1);
  assert.equal(issues[0].field, 'distance_km');
  assert.equal(issues[0].row, row);
  assert.ok(issues[0].message.includes('第 4 周'));
});


test('renderWeek marks session cells with data-label for mobile cards', () => {
  const html = P.renderWeek({
    id: 'p1', name: '计划', current_week: 1, read_only: true,
    sessions: [{
      id: 's1', week_index: 1, day_of_week: 1,
      session_type: 'easy', distance_km: 8,
    }],
  });
  for (const label of ['日期', '课型', '距离', '时长', '目标配速', '强度', '状态']) {
    assert.ok(html.includes('data-label="' + label + '"'), label);
  }
});

test('renderWeek switches only the previewed week and offers return to current', () => {
  const plan = {
    name: '12 周计划', current_week: 2, read_only: true,
    sessions: [
      { week_index: 1, day_of_week: 1, session_type: 'easy' },
      { week_index: 2, day_of_week: 1, session_type: 'tempo' },
      { week_index: 3, day_of_week: 1, session_type: 'long' },
    ],
  };
  const current = P.renderWeek(plan);
  assert.ok(current.includes('第 2 周课表'));
  assert.ok(current.includes('节奏跑'));
  assert.ok(!current.includes('返回当前周'));

  const preview = P.renderWeek(plan, { selectedWeek: 1 });
  assert.ok(preview.includes('第 1 周课表'));
  assert.ok(preview.includes('轻松跑'));
  assert.ok(!preview.includes('节奏跑'));
  assert.ok(preview.includes('data-select-week="2"'));
  assert.ok(preview.includes('返回当前周'));
  assert.ok(!preview.includes('data-plan-activate'));

  const invalid = P.renderWeek(plan, { selectedWeek: 99 });
  assert.ok(invalid.includes('第 2 周课表'));
});

test('renderGenerationMeta shows training method label', () => {
  const html = P.renderGenerationMeta({
    source: 'generated_race',
    basis: 'recent_28d',
    baseline_weekly_km: 40,
    weeks: 12,
    training_method: 'hansons',
    training_method_label: '汉森训练法',
  });
  assert.ok(html.includes('训练方法：汉森训练法'));
});

test('renderAdjustPreview escapes user text and renders diff rows', () => {
  const html = P.renderAdjustPreview({
    requires_copy: true,
    changes: [{
      session_id: 's1',
      date: '2026-12-31',
      before: { session_type: 'tempo', distance_km: 10.0, duration_min: null, target_pace: '4:45-4:50', intensity: 'hard', notes: '<script>alert(1)</script>' },
      after: { session_type: 'easy', distance_km: 7.0, duration_min: null, target_pace: '5:30-6:00', intensity: 'easy', notes: '轻松跑' },
      reasons: ['过去 7 天完成率偏低 <script>x</script>'],
    }],
    meta: { past_planned_km: 20.0, past_actual_km: 12.0, completion_ratio: 0.6, orig_future_km: 20.0, new_future_km: 14.0, warnings: ['警告 <b>加粗</b>'], message: null },
  });
  assert.ok(!html.includes('<script>alert(1)</script>'));
  assert.ok(!html.includes('<script>x</script>'));
  assert.ok(!html.includes('<b>加粗</b>'));
  assert.ok(html.includes('节奏跑'));
  assert.ok(html.includes('轻松跑'));
  assert.ok(html.includes('60%'));
  assert.ok(html.includes('data-label="原计划"'));
  assert.ok(html.includes('复制可编辑副本'));
});

test('renderAdjustPreview empty changes renders message without fake rows', () => {
  const html = P.renderAdjustPreview({
    requires_copy: false,
    changes: [],
    meta: { past_planned_km: 0, past_actual_km: 0, completion_ratio: null, orig_future_km: 12.0, new_future_km: 12.0, warnings: [], message: '未来 7 天课表已符合近期完成情况，无需调整' },
  });
  assert.ok(html.includes('无需调整'));
  assert.ok(!html.includes('data-adjust-session='));
});
