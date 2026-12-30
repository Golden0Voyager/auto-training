/* ============================================================================
 * ai.js — AI 分析层
 * 双通道：
 *   1) 云端大模型（WorkBuddy 云服务，免密钥）—— 有配置时启用
 *   2) 本地确定性解读 —— 无配置/离线时的降级，不是占位符，结论一样硬
 * ========================================================================== */
(function (root) {
  'use strict';
  const E = root.Engine;
  const esc = s => String(s == null ? '' : s);

  const SYSTEM_PROMPT = [
    '你是一名马拉松教练，兼运动生理学背景。你在为一个具体跑者做周期化训练诊断。',
    '',
    '工作要求：',
    '1. 只基于给定的数据做判断，不编造数字。数据不足就明说「数据不足」。',
    '2. 直接给结论和理由，不要客套、不要「希望对你有帮助」式的收尾。',
    '3. 量化优先：说「缺口 5.3%」而不是「有一定差距」。',
    '4. 指出风险时给出可执行的替代方案，不要只描述风险。',
    '5. 心率与配速冲突时，以心率优先（这是本训练体系的铁律）。',
    '6. 不要推荐具体商品或品牌营销话术，只做训练与装备匹配的技术判断。',
    '7. 输出用 Markdown，结构清晰，每节不超过 5 行。总长度控制在 600 字以内。',
  ].join('\n');

  function fmtPace(s) { return E.fmtPace(s); }
  function fmtTime(s) { return E.fmtTime(s); }

  /** 把状态压缩成模型能读的紧凑上下文 */
  function buildContext(store) {
    const d = store.derive();
    const s = store.state;
    const p = s.profile;
    const L = [];

    L.push('## 跑者档案');
    L.push('- 身高 ' + p.heightCm + 'cm · 体重 ' + p.weightKg + 'kg · BMI ' + (d.body ? d.body.bmi : '—')
      + ' · 体脂 ' + p.bodyFatPct + '% · 骨骼肌 ' + p.skeletalMuscleKg + 'kg · SMI ' + p.smi);
    L.push('- 静息 ' + p.restingHR + ' bpm · 最大 ' + p.maxHR + ' · LTHR ' + p.lthr + ' · 步频 ' + p.cadence + ' spm · Garmin VO2max ' + p.vo2maxGarmin);
    L.push('- 足型：' + (p.overPronation ? '足外翻' : '中性/正常') + '，体重目标 ' + (p.targetWeightKg || '—') + 'kg');

    L.push('');
    L.push('## 能力校准');
    L.push('- PB 推算 VDOT ' + d.cal.pbVdot + '：' + d.cal.pbRows.map(r => r.label + ' ' + fmtTime(r.timeSec) + '→' + r.vdot).join('，'));
    if (d.cal.anchorVdot) L.push('- 实测锚点 VDOT ' + d.cal.anchorVdot + '（' + d.cal.anchorNote + '，' + d.cal.anchorDate + '）');
    L.push('- 采用 VDOT ' + d.vdot + '（依据：' + (d.cal.method === 'anchor' ? '实测锚点' : 'PB 加权') + '）');
    if (d.cal.warning) L.push('- ⚠ ' + d.cal.warning);

    L.push('');
    L.push('## 配速区间（秒/公里）');
    ['R', 'E', 'M', 'T', 'I', 'REP'].forEach(k => {
      if (d.paces[k]) L.push('- ' + d.paces[k].label + '：' + fmtPace(d.paces[k].fast) + '–' + fmtPace(d.paces[k].slow));
    });
    if (d.zones) {
      L.push('## 心率区间（LTHR ' + p.lthr + ' 比例法）');
      L.push(Object.keys(d.zones).map(k => d.zones[k].label + ' ' + d.zones[k].low + '–' + d.zones[k].high).join(' · '));
    }

    L.push('');
    L.push('## 目标');
    const c = s.planCfg;
    L.push('- ' + c.raceName + ' ' + c.raceDate + ' · ' + E.DIST_LABEL[c.raceDistance] + ' · 目标 ' + fmtTime(c.targetTimeSec)
      + '（' + fmtPace(d.paces.M.fast) + '/km）· 剩余 ' + d.weeksToRace + ' 周');
    if (d.goal) {
      L.push('- PB 推算成绩 ' + fmtTime(d.goal.predicted) + '，缺口 ' + d.goal.gapPct + '%，判定 ' + d.goal.verdict);
      L.push('- ' + d.goal.advice);
    }

    L.push('');
    L.push('## 恢复状态（' + s.recovery.date + '）');
    L.push('- HRV ' + s.recovery.hrv + 'ms（基线下限 ' + s.recovery.hrvBaselineLow + '）· 训练状态 ' + s.recovery.trainingStatus
      + ' · 准备度 ' + s.recovery.readinessScore + ' · 睡眠 ' + s.recovery.sleepScore);
    L.push('- 负荷焦点：有氧低 ' + s.recovery.loadFocus.aerobicLow + ' / 有氧高 ' + s.recovery.loadFocus.aerobicHigh
      + ' / 无氧 ' + s.recovery.loadFocus.anaerobic + '（' + s.recovery.loadFocus.focusPhrase + '）');
    L.push('- 门禁判定：' + d.gate.level + '（' + d.gate.score + '/100）→ ' + d.gate.action);

    L.push('');
    L.push('## 周期结构（' + d.plan.meta.totalWeeks + ' 周）');
    L.push('- 阶段：基础 ' + d.plan.meta.phases.base + ' / 专项 ' + d.plan.meta.phases.build + ' / 巅峰 ' + d.plan.meta.phases.peak + ' / 减量 ' + d.plan.meta.taperWeeks);
    L.push('- 起点 ' + d.plan.meta.startKm + 'km/周 → 峰值 ' + d.plan.meta.peakKm + 'km/周（承载上限 ' + d.plan.meta.capacityKm + '）· 总量 ' + d.plan.meta.totalPlannedKm + 'km');
    d.plan.weeks.forEach(w => {
      const struct = w.sessions.filter(x => x.type !== 'REST').map(x => x.type + x.distance).join(' ');
      L.push('- W' + w.index + ' ' + w.startDate + ' ' + w.phase + ' ' + w.plannedKm + 'km：' + struct);
    });

    L.push('');
    L.push('## 本周逐日（' + d.currentWeek.startDate + ' 起）');
    d.currentWeek.sessions.forEach(x => {
      if (x.type === 'REST') { L.push('- ' + x.date + ' 休息'); return; }
      const res = store.shoesFor(x);
      const shoe = res.picks[0] ? res.picks[0].shoe.name + '(' + res.picks[0].score + ')' : '无可用鞋';
      L.push('- ' + x.date + ' ' + (E.SESSION_META[x.type] || {}).label + ' ' + x.distance + 'km @ '
        + fmtPace(x.pace.fast) + '–' + fmtPace(x.pace.slow) + ' → ' + shoe);
    });

    L.push('');
    L.push('## 装备库（' + s.shoes.filter(x => !x.retired).length + ' 双在役）');
    s.shoes.filter(x => !x.retired).forEach(sh => {
      const w = E.shoeWear(sh);
      L.push('- ' + sh.name + ' [' + (E.CATEGORY_RULES[sh.category] || {}).label + '] 甜区 '
        + (sh.paceSweet ? fmtPace(sh.paceSweet.fast) + '–' + fmtPace(sh.paceSweet.slow) : '越野')
        + ' · 用量 ' + Math.round(w.pct) + '%（剩 ' + w.remainingKm + 'km）· 单次上限 ' + (sh.maxDistanceKm || '—') + 'km'
        + (sh.note ? ' · ' + sh.note.split('。')[0] : ''));
    });

    if (d.wear && d.wear.summary.length) {
      L.push('');
      L.push('## 本周期鞋耗预测');
      d.wear.summary.slice(0, 6).forEach(x => {
        L.push('- ' + x.name + '：本周期 ' + x.usedKm + 'km / ' + x.uses + ' 次 → 合计用量 ' + x.wearPct + '%，剩 ' + x.remainingKm + 'km');
      });
    }

    const logDates = Object.keys(s.logs || {}).sort();
    if (logDates.length) {
      L.push('');
      L.push('## 已记录的执行（最近 8 条）');
      logDates.slice(-8).forEach(k => {
        const g = s.logs[k];
        L.push('- ' + k + ' ' + g.distance + 'km @ ' + (g.paceSec ? fmtPace(g.paceSec) : '—')
          + ' ' + (g.avgHr || '—') + 'bpm' + (g.hrBelt ? '' : '（光学，存疑）') + (g.note ? ' · ' + g.note : ''));
      });
    }

    return L.join('\n');
  }

  /* ------------------------------------------------------------ 本地解读 */

  /**
   * 无大模型时的确定性解读。
   * 这不是「AI 味」的模板填空，而是把引擎的量化结论翻译成短句。
   */
  function localReport(store) {
    const d = store.derive();
    const s = store.state;
    const out = [];

    // 1. 能力
    out.push('### 1. 能力基线');
    if (d.cal.anchorVdot) {
      out.push('- PB 推算 VDOT **' + d.cal.pbVdot + '**，实测锚点 **' + d.cal.anchorVdot + '**，采用 **' + d.vdot + '**。');
      if (d.cal.warning) out.push('- ⚠️ ' + d.cal.warning);
      else out.push('- 两者相差 ' + Math.abs(d.cal.divergence || 0) + '%，在可接受范围内，PB 仍可作参考。');
    } else {
      out.push('- 仅用 PB 加权，VDOT **' + d.vdot + '**。建议补一条实测锚点（MP 配速 + 心率），否则能力判断会滞后于实际。');
    }
    out.push('- 当前 MP 配速 **' + fmtPace(d.paces.M.fast) + '–' + fmtPace(d.paces.M.slow) + '**，T 配速 '
      + fmtPace(d.paces.T.fast) + '–' + fmtPace(d.paces.T.slow) + '，I 配速 ' + fmtPace(d.paces.I.fast) + '–' + fmtPace(d.paces.I.slow) + '。');

    // 2. 目标
    out.push('\n### 2. 目标可行性');
    if (d.goal) {
      out.push('- 历史 PB 外推 ' + E.DIST_LABEL[s.planCfg.raceDistance] + ' **' + fmtTime(d.goal.predicted) + '**，'
        + '目标 ' + fmtTime(s.planCfg.targetTimeSec) + ' → 缺口 **' + d.goal.gapPct + '%**。');
      if (d.goal.anchorPredicted) {
        out.push('- 当前实测能力外推 **' + fmtTime(d.goal.anchorPredicted) + '** → 缺口 **' + d.goal.gapAnchorPct + '%**。');
      }
      out.push('- 判定：**' + d.goal.verdict + '**。' + d.goal.advice);
      if (d.goal.conflict) {
        out.push('- ⚠️ 两套口径分歧超过 3 个百分点，说明历史 PB 与当前能力脱节。这不是「取平均」能解决的问题，'
          + '**必须用一次实测（30km 末段 MP 段或 B 级赛事）重新定标**，否则整个周期的配速与剂量都建在错误的能力假设上。');
      }
    }

    // 3. 身体
    out.push('\n### 3. 体成分');
    if (d.body) {
      out.push('- BMI ' + d.body.bmi + ' · 体脂 ' + s.profile.bodyFatPct + '%（' + d.body.fatNote + '）· 去脂体重 ' + d.body.leanKg + 'kg。');
      if (d.body.weightGain > 0) {
        out.push('- 距目标体重还差 ' + d.body.weightGain.toFixed(1) + 'kg，理论全马收益约 ' + d.body.marathonGainSec + ' 秒。'
          + '**这不是本周期该优化的项**：同样的精力投到长距离耐力上收益大得多，而且热量缺口会拖慢恢复。');
      } else {
        out.push('- 体重已达目标区间，不需要减重。训练期维持即可。');
      }
    }

    // 4. 恢复
    out.push('\n### 4. 恢复门禁');
    out.push('- 判定 **' + d.gate.level + '**（' + d.gate.score + '/100）。' + d.gate.action);
    if (d.gate.reasons.length) out.push('- 依据：' + d.gate.reasons.join('；') + '。');

    // 5. 周期
    out.push('\n### 5. 周期诊断');
    const m = d.plan.meta;
    out.push('- ' + m.totalWeeks + ' 周：基础 ' + m.phases.base + ' / 专项 ' + m.phases.build + ' / 巅峰 ' + m.phases.peak + ' / 减量 ' + m.taperWeeks + '。'
      + '起点 ' + m.startKm + 'km → 峰值 ' + m.peakKm + 'km（承载上限 ' + m.capacityKm + 'km），总量 ' + m.totalPlannedKm + 'km。');
    const mpKm = d.plan.weeks.reduce((a, w) => a + w.sessions.reduce((b, x) => {
      if (x.type === 'MP_LONG' && x.sets) { const mp = x.sets.find(y => /MP/.test(y.label)); return b + (mp ? mp.dist : 0); }
      if (x.type === 'MP') return b + x.distance * 0.7;
      return b;
    }, 0), 0);
    out.push('- MP 总剂量约 **' + Math.round(mpKm) + 'km**，全部嵌在长距离或专门 MP 课里。这是当前目标的关键变量，不是可选项。');
    const longest = Math.max.apply(null, d.plan.weeks.map(w => Math.max.apply(null,
      w.sessions.filter(x => ['LONG', 'MP_LONG'].indexOf(x.type) >= 0).map(x => x.distance || 0))));
    out.push('- 训练最长单次 **' + longest + 'km**。' + (longest < 30
      ? '⚠️ 不足 30km，全马后半程的神经肌肉耐力没有被验证，比赛日 30km 后掉速风险高。'
      : '够用。这一课的执行质量决定比赛日 30km 后能不能守住配速。'));

    // 6. 装备
    out.push('\n### 6. 装备风险');
    const worn = s.shoes.filter(x => !x.retired).map(x => ({ x, w: E.shoeWear(x) })).sort((a, b) => b.w.pct - a.w.pct);
    const critical = worn.filter(o => o.w.pct > 75);
    if (critical.length) {
      critical.forEach(o => out.push('- 🔴 **' + o.x.name + '** 已 ' + Math.round(o.w.pct) + '% 磨损（剩 ' + o.w.remainingKm + 'km），降级通勤，不要再上训练课。'));
    }
    const fresh = worn.filter(o => o.w.pct < 5);
    if (fresh.length) {
      const virgin = fresh.filter(o => o.w.pct < 0.5).map(o => o.x.name);
      const tested = fresh.filter(o => o.w.pct >= 0.5).map(o => o.x.name + '（' + Math.round(o.w.pct) + '%）');
      const parts = [];
      if (virgin.length) parts.push('全新未使用：' + virgin.join('、'));
      if (tested.length) parts.push('几乎全新：' + tested.join('、'));
      out.push('- 🟢 ' + parts.join('；') + '。按「旧鞋优先」原则留到比赛日与关键课。');
    }
    const overUse = d.wear.summary.filter(x => x.wearPct > 85);
    if (overUse.length) out.push('- ⚠️ 按当前课表推演，本轮结束后 ' + overUse.map(x => x.name + '（' + x.wearPct + '%）').join('、') + ' 将接近寿命终点，需提前备鞋。');
    const gaps = checkShoeGaps(store);
    if (gaps.length) gaps.forEach(g => out.push('- ' + g));

    // 7. 本周
    out.push('\n### 7. 本周要点');
    const cw = d.currentWeek;
    out.push('- W' + cw.index + '（' + cw.startDate + '~' + cw.endDate + '）阶段 ' + cw.phase + '，计划 ' + cw.plannedKm + 'km。');
    const quality = cw.sessions.find(x => ['T', 'I', 'MP', 'REP'].indexOf(x.type) >= 0);
    const long = cw.sessions.find(x => ['LONG', 'MP_LONG'].indexOf(x.type) >= 0);
    if (quality) out.push('- 质量课：' + (E.SESSION_META[quality.type] || {}).label + ' ' + quality.distance + 'km @ '
      + fmtPace(quality.pace.fast) + '–' + fmtPace(quality.pace.slow) + '。' + (quality.notes[0] || ''));
    if (long) out.push('- 长距离：' + long.distance + 'km' + (long.sets.length ? '，含 ' + long.sets.map(x => x.label + x.dist + 'km').join(' + ') : '')
      + '。' + (long.notes[0] || ''));
    out.push('- E/R 课一律看心率不看配速。心率超上限就是跑快了，配速再好看也不算达标。');

    return out.join('\n');
  }

  /** 检查装备库的结构性缺口（面向目标距离） */
  function checkShoeGaps(store) {
    const s = store.state;
    const d = store.derive();
    const out = [];
    const alive = s.shoes.filter(x => !x.retired && x.surface === 'road');
    const dist = s.planCfg.raceDistance;

    const raceCapable = alive.filter(x => x.category === 'A' || x.category === 'B');
    if (!raceCapable.length) out.push('装备库没有 A/B 类竞速鞋，比赛日只能用训练鞋，会损失 2–4 分钟。');
    else {
      const best = raceCapable.map(x => ({ x, w: E.shoeWear(x) })).filter(o => o.w.remainingKm > 60);
      if (!best.length) out.push('A/B 类竞速鞋剩余寿命均不足 60km，比赛日没有可靠用鞋。');
    }

    const longCapable = alive.filter(x => (x.maxDistanceKm || 0) >= 30);
    if (E.DIST_M[dist] / 1000 > 30 && !longCapable.length) out.push('没有鞋能覆盖 30km+ 长距离，长距离课会缺鞋。');

    // 甜区覆盖检查
    const mp = d.paces.M;
    const coversMP = alive.filter(x => x.paceSweet && x.paceSweet.fast <= mp.slow && x.paceSweet.slow >= mp.fast);
    if (!coversMP.length) out.push('没有鞋的配速甜区覆盖 MP 配速 ' + fmtPace(mp.fast) + '，比赛日脚感会不匹配。');

    return out;
  }

  /* ------------------------------------------------------------ 云端调用 */

  function getCloud() {
    const cfg = (root.Store && root.Store.state.settings.cloud) || root.CLOUD_CONFIG || null;
    if (!cfg || !cfg.endpoint || !cfg.publishableKey) return null;
    if (typeof root.WorkBuddyCloud === 'undefined') return null;
    if (!getCloud._client) {
      getCloud._client = root.WorkBuddyCloud.createWorkBuddyCloud({
        endpoint: cfg.endpoint,
        oauthRelayBaseUrl: cfg.oauthRelayBaseUrl,
        publishableKey: cfg.publishableKey,
      });
    }
    return getCloud._client;
  }

  function cloudAvailable() { return !!getCloud(); }

  let modelCache = null;
  async function pickModel(cloud) {
    if (modelCache) return modelCache;
    const models = await cloud.llm.models.list();
    if (!models || !models.length) return null;
    const m = models.find(x => x.disabled !== true) || null;
    modelCache = m;
    return m;
  }

  /**
   * 流式对话
   * @param question 用户的问题（已做长度限制）
   * @param handlers {onChunk, onDone, onError}
   */
  async function chat(store, question, handlers) {
    const h = handlers || {};
    const cloud = getCloud();
    if (!cloud) {
      const err = new Error('云端模型未配置');
      err.code = 'no_cloud';
      if (h.onError) h.onError(err);
      return;
    }
    let model;
    try {
      model = await pickModel(cloud);
    } catch (e) {
      if (h.onError) h.onError(e);
      return;
    }
    if (!model) {
      const err = new Error('云端暂无可用模型');
      err.code = 'no_model';
      if (h.onError) h.onError(err);
      return;
    }

    const ctx = buildContext(store);
    const q = String(question || '').slice(0, 500);
    const messages = [
      { role: 'system', content: SYSTEM_PROMPT },
      { role: 'user', content: '以下是我的训练数据：\n\n' + ctx + '\n\n---\n\n我的问题：' + (q || '请诊断当前周期，指出最可能让我失败的三件事，并给出本周可执行的调整。') },
    ];

    try {
      for await (const chunk of cloud.llm.chat.completions.create({
        model: model.id,
        messages,
        stream: true,
        stream_options: { include_usage: true },
        temperature: 0.4,
      })) {
        const delta = chunk.choices && chunk.choices[0] && chunk.choices[0].delta;
        if (delta && delta.content && h.onChunk) h.onChunk(delta.content);
      }
      if (h.onDone) h.onDone();
    } catch (e) {
      if (h.onError) h.onError(e);
    }
  }

  /** 给用户复制到外部对话用的 prompt */
  function externalPrompt(store, question) {
    return '你是一名马拉松教练，兼运动生理学背景。下面是完整训练数据，请做周期化诊断。\n\n'
      + buildContext(store)
      + '\n\n---\n\n要求：只基于数据判断，量化优先，指出最可能让我失败的三件事并给出可执行调整。'
      + (question ? '\n\n补充问题：' + question : '');
  }

  root.AI = { buildContext, localReport, chat, cloudAvailable, externalPrompt, checkShoeGaps, SYSTEM_PROMPT };
})(typeof window !== 'undefined' ? window : globalThis);
