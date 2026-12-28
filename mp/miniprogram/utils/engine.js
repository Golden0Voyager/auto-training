// 由 scripts/sync-shared.sh 从 assets/engine.js 复制，不要手改这个文件
/* ============================================================================
 * engine.js — 马拉松训练算法引擎
 * 纯函数，无 DOM 依赖，可在浏览器与 Node 双端运行（Node 用于单测）
 *
 * 数据约定：
 *   - 配速统一用「秒/公里」的数值，区间用 [fast, slow]，fast < slow
 *   - 距离单位 km（PB 计算时内部转 m）
 *   - 时间为秒
 * ========================================================================== */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Engine = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  /* ---------------------------------------------------------------- 工具 */

  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const round = (v, d) => { const p = Math.pow(10, d || 0); return Math.round(v * p) / p; };

  /** 秒/公里 → "4:13" */
  function fmtPace(sec) {
    if (!isFinite(sec) || sec <= 0) return '—';
    const s = Math.round(sec);
    return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }

  /** "4:13" → 253 */
  function parsePace(str) {
    if (typeof str === 'number') return str;
    const m = String(str).trim().match(/^(\d+):(\d{1,2})$/);
    if (!m) return NaN;
    return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
  }

  /** 秒 → "2:58:30" */
  function fmtTime(sec) {
    if (!isFinite(sec) || sec <= 0) return '—';
    const s = Math.round(sec);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
    return (h > 0 ? h + ':' + String(m).padStart(2, '0') : String(m)) + ':' + String(ss).padStart(2, '0');
  }

  /** "2:58:30" → 10710 */
  function parseTime(str) {
    if (typeof str === 'number') return str;
    const parts = String(str).trim().split(':').map(Number);
    if (parts.some(isNaN)) return NaN;
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    if (parts.length === 2) return parts[0] * 60 + parts[1];
    return NaN;
  }

  const DIST_M = { '5k': 5000, '10k': 10000, half: 21097.5, marathon: 42195 };
  const DIST_LABEL = { '5k': '5K', '10k': '10K', half: '半马', marathon: '全马' };

  /* ------------------------------------------------- VDOT（Daniels 模型） */

  /** 跑步速度 v (m/min) → 摄氧量 VO2 (ml/kg/min) */
  function vo2FromVelocity(v) {
    return -4.60 + 0.182258 * v + 0.000104 * v * v;
  }

  /** VO2 → 速度（解一元二次方程，取正根） */
  function velocityFromVO2(vo2) {
    const a = 0.000104, b = 0.182258, c = -(4.60 + vo2);
    const disc = b * b - 4 * a * c;
    if (disc < 0) return null;
    return (-b + Math.sqrt(disc)) / (2 * a);
  }

  /** 耐力衰减：成绩时间 t (min) 对应的可维持 %VO2max */
  function pctVO2max(tMin) {
    return 0.8 + 0.1894393 * Math.exp(-0.012778 * tMin) + 0.2989558 * Math.exp(-0.1932605 * tMin);
  }

  /** 由「某强度下的配速」反算等效 VDOT（用于实测锚点校准） */
  function vdotFromPace(paceSec, pct) {
    if (!paceSec || !pct) return null;
    const v = 60000 / paceSec;
    return vo2FromVelocity(v) / pct;
  }

  /** 单场比赛 → VDOT */
  function vdotFromRace(distM, timeSec) {
    if (!distM || !timeSec) return null;
    const tMin = timeSec / 60;
    const v = distM / tMin;
    const vo2 = vo2FromVelocity(v);
    const pct = pctVO2max(tMin);
    const vdot = vo2 / pct;
    return isFinite(vdot) && vdot > 15 && vdot < 95 ? vdot : null;
  }

  /**
   * 多 PB 交叉验证。
   * 短距离 PB 反映速度上限、长距离 PB 反映耐力，直接取最大 VDOT 会高估。
   * 策略：按距离加权（长距离权重更高），并标记离群值。
   */
  function vdotFromPBs(pbs) {
    const rows = [];
    (pbs || []).forEach(pb => {
      if (!pb || !pb.distance || !pb.timeSec) return;
      const distM = DIST_M[pb.distance] || pb.distanceM;
      if (!distM) return;
      const vdot = vdotFromRace(distM, pb.timeSec);
      if (vdot == null) return;
      rows.push({
        distance: pb.distance,
        label: DIST_LABEL[pb.distance] || pb.distance,
        timeSec: pb.timeSec,
        date: pb.date || '',
        source: pb.source || '',
        vdot: round(vdot, 1),
        weight: pb.distance === 'marathon' ? 3 : pb.distance === 'half' ? 2.5 : pb.distance === '10k' ? 1.5 : 1,
      });
    });
    if (!rows.length) return { vdot: null, rows: [] };
    const totalW = rows.reduce((s, r) => s + r.weight, 0);
    const weighted = rows.reduce((s, r) => s + r.vdot * r.weight, 0) / totalW;
    const max = Math.max.apply(null, rows.map(r => r.vdot));
    // 长距离 PB 通常最可信：若有全马/半马，用它压住短距离的上浮
    const hasLong = rows.some(r => r.distance === 'marathon' || r.distance === 'half');
    const vdot = hasLong ? weighted : Math.min(weighted * 1.02, max);
    rows.forEach(r => { r.deltaFromWeighted = round(r.vdot - weighted, 1); });
    return { vdot: round(clamp(vdot, 25, 85), 1), rows, weighted: round(weighted, 1) };
  }

  /** Riegel 等效成绩：由 (distFrom, timeSec) 推算 distTo 的成绩 */
  function riegel(timeSec, distFromM, distToM, exp) {
    const e = exp || 1.06;
    return timeSec * Math.pow(distToM / distFromM, e);
  }

  /** 由 VDOT 反推某距离的等效成绩（二分，f(t) 单调递减） */
  function timeFromVDOT(vdot, distM) {
    if (!vdot || !distM) return null;
    // 不用 vdotFromRace：它带 15~95 的合法性校验，二分过程中会踩到边界返回 null
    const f = t => {
      const tMin = t / 60;
      return vo2FromVelocity(distM / tMin) / pctVO2max(tMin);
    };
    let lo = 600, hi = 8 * 3600;
    if (!isFinite(f(lo)) || !isFinite(f(hi))) return null;
    if (f(lo) < vdot || f(hi) > vdot) return null;
    for (let i = 0; i < 80; i++) {
      const mid = (lo + hi) / 2;
      if (f(mid) > vdot) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
  }

  /**
   * 能力校准：PB 与「近期实测锚点」交叉验证。
   *
   * 为什么需要锚点：PB 可能是几个月甚至一年前的，期间跑量、体重、有氧底盘都会变。
   * 而一次「4:15/km @ 162bpm 跑完 24km 末段」的实测，比一年前的全马 PB 更能代表现在的你。
   * 两者分歧 >4% 时必须显式提示，不能默默取平均。
   *
   * anchor = { kind: 'mp' | 'threshold' | 'race', paceSec, distance, timeSec, avgHr, date, note }
   */
  function calibrateVDOT(cfg) {
    const pb = vdotFromPBs(cfg.pbs || []);
    const out = {
      pbVdot: pb.vdot, pbRows: pb.rows,
      anchorVdot: null, anchorNote: null, anchorDate: null,
      vdot: pb.vdot, method: 'pb', divergence: null, warning: null,
    };

    const a = cfg.anchor;
    if (!a) return out;

    let anchorVdot = null, note = '';
    if (a.kind === 'race' && a.timeSec && a.distance && DIST_M[a.distance]) {
      anchorVdot = vdotFromRace(DIST_M[a.distance], a.timeSec);
      note = '实测比赛 ' + DIST_LABEL[a.distance] + ' ' + fmtTime(a.timeSec);
    } else if (a.paceSec) {
      const pct = a.kind === 'threshold' ? 0.88 : a.kind === 'easy' ? 0.68 : 0.83;
      // 心率修正：MP 锚点若心率明显低于 LTHR，说明还有余力，等效 VDOT 略高
      let adj = 1;
      if (a.avgHr && cfg.lthr && a.kind === 'mp') {
        const margin = (cfg.lthr - a.avgHr) / cfg.lthr; // 0.02 = 低 2%
        adj = 1 + clamp(margin * 0.9, -0.02, 0.03);
      }
      anchorVdot = vdotFromPace(a.paceSec, pct) * adj;
      note = '实测 ' + fmtPace(a.paceSec) + '/km' + (a.avgHr ? ' @ ' + a.avgHr + 'bpm' : '')
        + (a.kind === 'mp' ? '（按 MP 强度换算）' : a.kind === 'threshold' ? '（按门槛强度换算）' : '');
    }
    if (anchorVdot == null || !isFinite(anchorVdot)) return out;

    out.anchorVdot = round(clamp(anchorVdot, 25, 85), 1);
    out.anchorNote = note;
    out.anchorDate = a.date || null;

    if (out.pbVdot) {
      const diff = (out.anchorVdot - out.pbVdot) / out.pbVdot * 100;
      out.divergence = round(diff, 1);
      if (Math.abs(diff) > 4) {
        out.warning = '实测锚点（VDOT ' + out.anchorVdot + '）与 PB 推算（VDOT ' + out.pbVdot + '）相差 '
          + Math.abs(round(diff, 1)) + '%。' + (diff > 0
            ? '实测更高说明 PB 已过时或当时未全力，建议以实测为准。'
            : 'PB 更高说明近期状态或耐力下滑，建议以实测为准并检查恢复。');
      }
      // 默认采用锚点：它更近、更具体
      out.vdot = out.anchorVdot;
      out.method = 'anchor';
    } else {
      out.vdot = out.anchorVdot;
      out.method = 'anchor';
    }
    return out;
  }

  /* -------------------------------------------------------- 配速区间 */

  /**
   * VDOT → 各强度配速（秒/km）
   * 依据 Daniels 的 %VO2max 映射，R 用速度系数（Daniels 的 R 是速度导向而非 VO2 导向）
   *
   * E  65~72%  （慢端给恢复日）
   * M  83%     （若有目标成绩，由调用方用目标配速覆盖）
   * T  88%
   * I  100%    （vVO2max）
   * R  vVO2max × 1.05~1.08
   */
  function paceFromPct(vdot, pct) {
    const vo2 = vdot * pct;
    const v = velocityFromVO2(vo2);
    if (!v) return null;
    return 60000 / v; // m/min → sec/km
  }

  function pacesFromVDOT(vdot) {
    if (!vdot) return null;
    const vVO2 = velocityFromVO2(vdot); // m/min at 100%
    const rFast = 60000 / (vVO2 * 1.08);
    const rSlow = 60000 / (vVO2 * 1.05);
    return {
      R:  { fast: paceFromPct(vdot, 0.62), slow: paceFromPct(vdot, 0.68), label: 'R 恢复' },
      E:  { fast: paceFromPct(vdot, 0.72), slow: paceFromPct(vdot, 0.65), label: 'E 有氧' },
      M:  { fast: paceFromPct(vdot, 0.835), slow: paceFromPct(vdot, 0.825), label: 'M 马拉松' },
      T:  { fast: paceFromPct(vdot, 0.885), slow: paceFromPct(vdot, 0.875), label: 'T 门槛' },
      I:  { fast: paceFromPct(vdot, 1.005), slow: paceFromPct(vdot, 0.995), label: 'I 最大摄氧' },
      REP:{ fast: rFast, slow: rSlow, label: 'R 重复' },
    };
  }

  /* -------------------------------------------------------- 心率区间 */

  /**
   * 用 LTHR（乳酸阈心率）比例法定区间 —— 比 %HRmax 稳定，且能直接对上阈值配速。
   * 有实测区间时由调用方覆盖。
   */
  function hrZones(cfg) {
    const lthr = cfg.lthr;
    if (!lthr) return null;
    const z = (lo, hi, label, use) => ({ low: lo == null ? null : Math.round(lthr * lo), high: Math.round(lthr * hi), label, use });
    return {
      Z1: z(null, 0.78, 'Z1 恢复', '排酸、副交感恢复'),
      Z2: z(0.78, 0.86, 'Z2 有氧', '线粒体密度、毛细血管'),
      Z3: z(0.86, 0.96, 'Z3 马拉松', '专项经济性、节奏记忆'),
      Z4: z(0.96, 1.00, 'Z4 门槛', '推迟乳酸拐点'),
      Z5: z(1.00, 1.08, 'Z5 最大摄氧', '提升泵血上限'),
    };
  }

  /* ------------------------------------------------ 目标可行性评估 */

  /**
   * 用 PB 推算目标距离成绩，量化缺口。
   * 返回需要「比当前快多少 %」，以及按有氧周期化经验（每周 0.3~0.5%）折算的所需周数。
   */
  function assessGoal(cfg) {
    const { pbs, targetDistance, targetTimeSec, weeksAvailable, vdot } = cfg;
    const targetM = DIST_M[targetDistance];
    if (!targetM) return null;

    const projections = [];
    (pbs || []).forEach(pb => {
      const fromM = DIST_M[pb.distance];
      if (!fromM || !pb.timeSec) return;
      const predicted = riegel(pb.timeSec, fromM, targetM, 1.06);
      projections.push({
        from: DIST_LABEL[pb.distance] || pb.distance,
        fromTime: pb.timeSec,
        predicted,
        date: pb.date || '',
        confidence: pb.distance === targetDistance ? 1 : (Math.abs(Math.log(targetM / fromM)) < 1 ? 0.85 : 0.65),
      });
    });

    if (!projections.length) {
      return { projections: [], note: '没有可用 PB，无法推算。请至少填一项 10K 或半马成绩。', verdict: 'unknown' };
    }

    // 置信度加权：与目标距离越接近越可信
    let wSum = 0, pSum = 0;
    projections.forEach(p => { wSum += p.confidence; pSum += p.predicted * p.confidence; });
    const predicted = pSum / wSum;

    const gapSec = predicted - targetTimeSec;          // >0 表示目标比推算更快
    const gapPct = (gapSec / predicted) * 100;
    const weeks = Math.max(1, weeksAvailable || 0);

    // 全马有氧周期化大致 0.3~0.5 %/周，取保守 0.35
    const weeksNeeded = gapPct > 0 ? Math.ceil(gapPct / 0.35) : 0;

    let verdict, advice;
    if (gapPct <= 0) {
      verdict = 'comfortable';
      advice = '目标低于当前推算水平，属于保守目标。训练重点转为稳定性与执行纪律。';
    } else if (gapPct <= 1.5) {
      verdict = 'feasible';
      advice = '缺口在 1.5% 以内，一个完整专项化周期内可达。关键变量是长距离执行质量，而不是心肺。';
    } else if (gapPct <= 3) {
      verdict = 'challenging';
      advice = '缺口 1.5~3%，有挑战但现实。需要完整周期 + 长距离中后段 MP 剂量充足，且不能有中断。';
    } else if (gapPct <= 5) {
      verdict = 'high_risk';
      advice = '缺口 3~5%，风险偏高。除非剩余周数 ≥ ' + weeksNeeded + ' 周且当前无伤病，否则建议下调目标。';
    } else {
      verdict = 'unrealistic';
      advice = '缺口 > 5%，在现有时间窗内不现实。按推算水平定目标，把这次当训练赛。';
    }
    if (weeksNeeded > weeks && gapPct > 0) {
      advice += '（按 0.35%/周 的保守增速，需要约 ' + weeksNeeded + ' 周，当前只有 ' + weeks + ' 周。）';
      if (verdict === 'feasible') verdict = 'challenging';
    }

    // 第二个视角：用当前能力值（VDOT）反推，而不是历史 PB。
    // 两者分歧大时不能取平均 —— 那会把「数据矛盾」伪装成「有一定挑战」。
    let anchorPredicted = null, gapAnchorPct = null, conflict = false;
    if (vdot) {
      anchorPredicted = timeFromVDOT(vdot, targetM);
      if (anchorPredicted) {
        gapAnchorPct = round((anchorPredicted - targetTimeSec) / anchorPredicted * 100, 1);
        conflict = Math.abs(gapAnchorPct - gapPct) > 3;
        if (conflict) {
          verdict = 'conflict';
          advice = '两套数据给出矛盾结论：按 PB 外推需要提速 ' + round(gapPct, 1) + '%，'
            + '按当前实测能力只需 ' + (gapAnchorPct > 0 ? '提速 ' + gapAnchorPct + '%' : '甚至可以更快')
            + '。历史 PB 与现在的能力已经脱节，必须用一次实测验证（30km 长距离末段 MP 段，或一场 B 级赛事），'
            + '再决定比赛目标。在此之前不要按乐观口径排课。';
        }
      }
    }

    return {
      predicted, anchorPredicted,
      gapSec, gapPct: round(gapPct, 1), gapAnchorPct,
      conflict,
      weeksNeeded, weeks,
      projections, verdict, advice,
      targetPace: targetM ? targetTimeSec / (targetM / 1000) : null,
      vdotAtTarget: targetM ? vdotFromRace(targetM, targetTimeSec) : null,
      vdotNow: vdot || null,
    };
  }

  /* ------------------------------------------------ 体成分与训练解读 */

  /**
   * 体成分对马拉松的影响评估。
   * 注意：跑步经济性与体重的关系是非线性的，这里的换算只做「量级参考」。
   */
  function assessBody(b) {
    if (!b || !b.weightKg) return null;
    const w = b.weightKg, h = b.heightCm;
    const bmi = b.bmi || (h ? w / Math.pow(h / 100, 2) : null);
    const fatPct = b.bodyFatPct;
    const fatKg = fatPct ? w * fatPct / 100 : null;
    const leanKg = fatPct ? w - fatKg : null;

    let fatNote = '未填体脂率';
    if (fatPct != null) {
      if (fatPct > 20) fatNote = '偏高，能量成本大，配速提升受阻';
      else if (fatPct > 15) fatNote = '健康区间，长距离表现正常';
      else if (fatPct > 10) fatNote = '精英区间，需严格控制饮食';
      else fatNote = '过低，免疫与内分泌风险';
    }

    // 每减 1kg 体重约等于全马每公里省 2~3 秒（经验值，非精确模型）
    const perKgSecPerKm = 2.5;
    const targetW = b.targetWeightKg || null;
    const weightGain = targetW ? (w - targetW) : null;
    const marathonGain = weightGain && weightGain > 0 ? round(weightGain * perKgSecPerKm * 42.195, 0) : null;

    return {
      bmi: bmi ? round(bmi, 1) : null,
      fatPct, fatKg: fatKg ? round(fatKg, 1) : null, leanKg: leanKg ? round(leanKg, 1) : null,
      fatNote,
      smi: b.smi || null,
      ffmi: b.ffmi || null,
      targetWeightKg: targetW,
      weightGain,
      marathonGainSec: marathonGain,
      note: '体重换算按 2.5 s/km/kg 的经验值，只用于判断量级【经验值，非精确模型】。减重不是当前周期的优先项：体脂与体重的边际收益远小于长距离耐力。',
    };
  }

  /* ------------------------------------------------ 恢复状态 → 训练调整 */

  /**
   * 把 Garmin 的 HRV / 训练状态 / 准备度翻译成「今天该不该上强度」。
   * 返回 level：go / caution / downgrade / stop
   */
  function readinessGate(r) {
    if (!r) return { level: 'go', score: null, reasons: [], action: '未接入恢复数据，按计划执行。' };
    const reasons = [];
    let score = 100;

    if (r.hrv != null && r.hrvBaselineLow != null) {
      if (r.hrv < r.hrvBaselineLow) {
        const deficit = r.hrvBaselineLow - r.hrv;
        score -= clamp(deficit * 2.2, 5, 35);
        reasons.push('HRV ' + r.hrv + ' ms 低于基线下限 ' + r.hrvBaselineLow + ' ms');
      } else {
        reasons.push('HRV ' + r.hrv + ' ms 在基线内');
      }
    }
    if (r.trainingStatus) {
      const s = String(r.trainingStatus).toLowerCase();
      if (s.includes('unproductive') || s.includes('overreaching')) { score -= 25; reasons.push('训练状态 ' + r.trainingStatus); }
      else if (s.includes('strained')) { score -= 15; reasons.push('训练状态 ' + r.trainingStatus); }
      else if (s.includes('productive') || s.includes('peaking')) { score += 5; reasons.push('训练状态 ' + r.trainingStatus); }
    }
    if (r.readinessScore != null && r.readinessScore < 50) {
      score -= (50 - r.readinessScore) * 0.8;
      reasons.push('准备度仅 ' + r.readinessScore);
    }
    if (r.loadFocus && String(r.loadFocus.focusPhrase || '').includes('ANAEROBIC_SHORTAGE')) {
      score -= 5;
      reasons.push('负荷焦点显示无氧缺口（说明高强度刺激不足）');
    }

    score = clamp(Math.round(score), 0, 100);
    let level, action;
    if (score >= 80) { level = 'go'; action = '按计划执行，质量课不降级。'; }
    else if (score >= 65) { level = 'caution'; action = '质量课保留但砍 1 组，E 课心率上限下调 3~5 bpm。'; }
    else if (score >= 45) { level = 'downgrade'; action = '本周质量课改为门槛下限配速或直接降到 E 课；不碰 VO2。'; }
    else { level = 'stop'; action = '停掉所有强度，只做 ≤130 恢复跑或全休。现在加练的代价远大于收益。'; }

    return { level, score, reasons, action };
  }

  /* ================================================================
   *  周期化课表生成
   * ================================================================ */

  const DOW = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];

  function ymd(d) {
    const x = new Date(d);
    return x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0');
  }
  function parseYmd(s) {
    const [y, m, d] = String(s).split('-').map(Number);
    return new Date(y, (m || 1) - 1, d || 1);
  }
  function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }
  function weekStart(d) { const x = new Date(d); const diff = (x.getDay() + 6) % 7; x.setDate(x.getDate() - diff); x.setHours(0,0,0,0); return x; }
  function daysBetween(a, b) { return Math.round((new Date(b) - new Date(a)) / 86400000); }

  /** VDOT → 全马周跑量承载上限（km/周） */
  function capacityKm(vdot, distance) {
    if (!vdot) return 60;
    // 经验曲线：VDOT 40≈55km, 50≈85km, 60≈115km, 70≈140km
    const base = 55 + (vdot - 40) * 2.9 + Math.max(0, vdot - 50) * 0.3;
    const mult = distance === 'marathon' ? 1 : distance === 'half' ? 0.78 : 0.62;
    return Math.round(base * mult);
  }

  /** 课型元信息 */
  const SESSION_META = {
    REST:     { label: '完全休息', intensity: 'rest',    need: { cushion: 0, stability: 0, propulsion: 0, weight: 0, durability: 0, responsiveness: 0 } },
    R:        { label: '恢复跑',   intensity: 'easy',    need: { cushion: 0.45, stability: 0.35, durability: 0.1, weight: 0.1, propulsion: 0, responsiveness: 0 } },
    E:        { label: '有氧跑',   intensity: 'easy',    need: { cushion: 0.4, stability: 0.3, durability: 0.2, weight: 0.1, propulsion: 0, responsiveness: 0 } },
    STRIDES:  { label: '神经激活', intensity: 'neuromuscular', need: { responsiveness: 0.4, weight: 0.3, propulsion: 0.2, stability: 0.1, cushion: 0, durability: 0 } },
    T:        { label: '门槛跑',   intensity: 'threshold', need: { propulsion: 0.35, responsiveness: 0.3, stability: 0.2, weight: 0.15, cushion: 0, durability: 0 } },
    I:        { label: '最大摄氧间歇', intensity: 'interval', need: { propulsion: 0.4, responsiveness: 0.35, weight: 0.2, stability: 0.05, cushion: 0, durability: 0 } },
    REP:      { label: '重复跑',   intensity: 'repetition', need: { responsiveness: 0.4, weight: 0.3, propulsion: 0.25, stability: 0.05, cushion: 0, durability: 0 } },
    MP:       { label: 'MP 专项',  intensity: 'marathon', need: { propulsion: 0.35, stability: 0.25, cushion: 0.25, weight: 0.15, responsiveness: 0, durability: 0 } },
    LONG:     { label: '长距离',   intensity: 'long',     need: { cushion: 0.3, stability: 0.35, durability: 0.2, weight: 0.15, propulsion: 0, responsiveness: 0 } },
    MP_LONG:  { label: '长距离含 MP', intensity: 'long',   need: { cushion: 0.3, stability: 0.3, durability: 0.2, weight: 0.2, propulsion: 0, responsiveness: 0 } },
    RACE:     { label: '比赛',     intensity: 'race',     need: { propulsion: 0.45, weight: 0.3, cushion: 0.15, stability: 0.1, responsiveness: 0, durability: 0 } },
  };

  /**
   * 鞋类分类的默认使用边界。
   * 这不是厂商说明，而是「训练经济学」判断：
   *   A 类全掌碳板为比赛日设计，拿去跑有氧课是在烧竞速寿命；
   *   C 类缓震竞训不具备比赛所需推进，跑比赛是浪费一场比赛。
   * 鞋款级的 notFor 会在这些默认值之上追加。
   */
  const CATEGORY_RULES = {
    // A 类的降级惩罚按课型区分：纯长距离最不该用竞速鞋（后程足踝代偿 + 烧鞋），
    // 含 MP 段的长距离则可以接受（MP 段本来就需要推进）。
    A: { label: '比赛日竞速', notFor: ['E', 'R', 'STRIDES'], softPenalty: { LONG: 18, MP_LONG: 8 } },
    B: { label: '全能碳板竞训', notFor: ['R'], softPenalty: { STRIDES: 10 } },
    C: { label: '日常竞训', notFor: ['RACE'], softPenalty: {} },
    D: { label: '薄底竞训', notFor: ['LONG', 'MP_LONG', 'R'], softPenalty: {} },
    E: { label: '高耐久堆量', notFor: ['R', 'RACE'], softPenalty: {} },
    T: { label: '越野', notFor: ['E', 'R', 'STRIDES', 'T', 'I', 'REP', 'MP', 'MP_LONG', 'LONG', 'RACE'], softPenalty: {} },
  };

  /**
   * 生成周期化课表
   *
   * cfg = {
   *   raceDate, raceDistance, targetTimeSec,
   *   startDate, startWeeklyKm, runDays (4|5|6), vdot,
   *   longRunCap (可选，全马默认 34),
   *   anchors: { E: {...}, M: {...}, ... } 可选实测覆盖
   * }
   */
  function generatePlan(cfg) {
    const raceDate = parseYmd(cfg.raceDate);
    const startDate = weekStart(parseYmd(cfg.startDate));
    const dist = cfg.raceDistance || 'marathon';
    const vdot = cfg.vdot || 45;
    const runDays = clamp(cfg.runDays || 5, 4, 6);
    // 优先用外部传入的配速区间（含实测覆盖）。VDOT 推导只是兜底。
    const paces = cfg.paces ? JSON.parse(JSON.stringify(cfg.paces)) : pacesFromVDOT(vdot);

    // 目标配速覆盖 M（比赛目标比 VDOT 推算更直接）
    let racePace = null;
    if (cfg.targetTimeSec) {
      racePace = cfg.targetTimeSec / (DIST_M[dist] / 1000);
      paces.M = { fast: racePace - 2, slow: racePace + 2, label: 'M 马拉松' };
    }
    if (cfg.anchors) Object.keys(cfg.anchors).forEach(k => { if (cfg.anchors[k]) paces[k] = Object.assign({}, paces[k], cfg.anchors[k]); });

    const totalWeeks = Math.max(1, Math.round(daysBetween(startDate, weekStart(raceDate)) / 7) + 1);
    const capEarly = capacityKm(vdot, dist);
    // 理想减量：全马 2~3 周（视承载水平）、半马 2 周、10K 1 周
    // 但减量不能吃掉训练本身：最多占周期的 40%，且至少要留 2 个训练周
    const taperIdeal = dist === 'marathon' ? (capEarly >= 85 ? 3 : 2) : dist === 'half' ? 2 : 1;
    const taperWeeks = clamp(taperIdeal, 1, Math.max(1, Math.min(Math.floor(totalWeeks * 0.4), totalWeeks - 2)));
    const trainingWeeks = Math.max(1, totalWeeks - taperWeeks);

    // 阶段划分
    let nBase = Math.max(1, Math.round(trainingWeeks * 0.3));
    let nBuild = Math.max(1, Math.round(trainingWeeks * 0.42));
    let nPeak = Math.max(0, trainingWeeks - nBase - nBuild);
    if (nPeak === 0) { nBuild = Math.max(1, nBuild - 1); nPeak = trainingWeeks - nBase - nBuild; }

    const cap = capacityKm(vdot, dist);
    const startKm = cfg.startWeeklyKm || Math.min(45, cap * 0.6);
    // 周期长度决定「真实可达」的峰值：短周期不可能一步跳到承载上限
    const reachable = startKm * Math.pow(1.12, trainingWeeks);
    const desired = Math.max(startKm * 1.25, cap * 0.85);
    const targetPeak = Math.round(clamp(Math.min(desired, reachable), startKm, cap));

    // 周跑量曲线：分段线性 + 每 4 周减量周
    const weeklyKm = [];
    for (let i = 0; i < trainingWeeks; i++) {
      const phase = i < nBase ? 'base' : i < nBase + nBuild ? 'build' : 'peak';
      const phaseIdx = phase === 'base' ? i : phase === 'build' ? i - nBase : i - nBase - nBuild;
      const phaseLen = phase === 'base' ? nBase : phase === 'build' ? nBuild : Math.max(1, nPeak);
      const t = (phaseIdx + 1) / phaseLen;
      let km = startKm + (targetPeak - startKm) * t;
      // 每 4 周一个减量周（不放在最后一周，避免与 taper 重叠）
      const isDown = (i + 1) % 4 === 0 && i < trainingWeeks - 1;
      if (isDown) km *= 0.78;
      weeklyKm.push({ phase, km: Math.round(km), down: isDown });
    }

    // 硬约束：非减量周的环比增幅 ≤12%。
    // 这条比任何模板都重要 —— 周量台阶是业余跑者受伤的第一诱因。
    let refKm = startKm;
    weeklyKm.forEach(wk => {
      if (wk.down) return;
      const limit = Math.round(refKm * 1.12);
      if (wk.km > limit) wk.km = limit;
      refKm = wk.km;
    });

    // taper
    const taperPcts = taperWeeks === 3 ? [0.74, 0.56, 0.42] : taperWeeks === 2 ? [0.68, 0.46] : [0.55];
    const peakUsed = Math.round(clamp(targetPeak, startKm, cap));
    for (let i = 0; i < taperWeeks; i++) {
      const isRaceWeek = i === taperWeeks - 1;
      weeklyKm.push({
        phase: 'taper',
        km: Math.round(peakUsed * taperPcts[i] * (isRaceWeek ? 0.9 : 1)),
        down: false,
        isRaceWeek,
      });
    }

    // 长距离上限
    const longCap = cfg.longRunCap || (dist === 'marathon' ? 34 : dist === 'half' ? 18 : 12);

    const weeks = [];
    let weekIdx = 0;
    let cursor = new Date(startDate);
    let accumulated = {};

    weeklyKm.forEach((wk, wi) => {
      const weekDates = [];
      for (let d = 0; d < 7; d++) weekDates.push(addDays(cursor, d));
      const sessions = buildWeekSessions({
        weekDates, phase: wk.phase, weekKm: wk.km, isRaceWeek: wk.isRaceWeek,
        runDays, paces, vdot, dist, longCap, racePace,
        weekIndexInPhase: wk.phase === 'base' ? Math.min(wi, nBase - 1)
          : wk.phase === 'build' ? Math.min(wi - nBase, nBuild - 1)
          : wk.phase === 'peak' ? Math.min(wi - nBase - nBuild, Math.max(0, nPeak - 1)) : 0,
        phaseLen: wk.phase === 'base' ? nBase : wk.phase === 'build' ? nBuild : Math.max(1, nPeak),
        totalTrainingWeeks: trainingWeeks,
      });

      sessions.forEach(s => {
        // 比赛日替换
        if (wk.isRaceWeek && sameDay(s.date, raceDate)) {
          s.type = 'RACE';
          Object.assign(s, raceSession(dist, paces, cfg.targetTimeSec, raceDate));
        }
        accumulated[s.type] = (accumulated[s.type] || 0) + (s.distance || 0);
      });

      weeks.push({
        index: weeks.length + 1,
        phase: wk.phase,
        startDate: ymd(weekDates[0]),
        endDate: ymd(weekDates[6]),
        plannedKm: wk.km,
        actualKm: sessions.reduce((a, s) => a + (s.type === 'RACE' ? 0 : (s.distance || 0)), 0),
        down: wk.down,
        isRaceWeek: !!wk.isRaceWeek,
        sessions,
      });
      cursor = addDays(cursor, 7);
    });

    return {
      weeks,
      meta: {
        totalWeeks,
        trainingWeeks,
        taperWeeks,
        phases: { base: nBase, build: nBuild, peak: nPeak },
        startKm: Math.round(startKm),
        peakKm: peakUsed,
        capacityKm: cap,
        totalPlannedKm: weeks.reduce((a, w) => a + w.plannedKm, 0),
        paces,
        raceDate: ymd(raceDate),
        raceDistance: dist,
        targetTimeSec: cfg.targetTimeSec || null,
        racePace,
        vdot,
      },
    };
  }

  function sameDay(a, b) { return ymd(a) === ymd(b); }

  /** 单周课表 */
  function buildWeekSessions(o) {
    const { weekDates, phase, weekKm, isRaceWeek, runDays, paces, vdot, dist, longCap, racePace, weekIndexInPhase, phaseLen } = o;
    const sessions = [];
    const progress = phaseLen > 1 ? weekIndexInPhase / (phaseLen - 1) : 1;

    // 1) 先定质量课 —— 它的距离由组数×距离刚性决定，不能被百分比随意缩放
    const quality = pickQuality(phase, progress, weekKm, paces, dist, weekIndexInPhase);
    const qKm = quality.distance;

    // 2) 长距离按阶段目标（占 longCap 的比例随进度推进）
    const longBand = { base: [0.58, 0.76], build: [0.76, 0.90], peak: [0.92, 1.0], taper: [0.5, 0.5] }[phase] || [0.7, 0.8];
    let longKm = longCap * (longBand[0] + (longBand[1] - longBand[0]) * progress);
    if (phase === 'taper') longKm = isRaceWeek ? 0 : longCap * 0.5;
    longKm = Math.round(longKm * 2) / 2;
    // 长距离不超过周量 45%（超出说明周量给小了，由下面的余量逻辑反向补）
    longKm = Math.min(longKm, Math.round(weekKm * 0.45 * 2) / 2);
    longKm = isRaceWeek ? 0 : clamp(longKm, 6, longCap);

    // 3) 剩余量给 E 课，单次上限 14km；超出的部分回填长距离
    const easyCount = runDays >= 6 ? 3 : runDays >= 5 ? 2 : 1;
    const stridesKm = phase === 'taper' ? 4 : 6;
    const EASY_CAP = 14, EASY_MIN = 5;
    let remaining = weekKm - qKm - longKm - stridesKm;
    let easyKm = easyCount > 0 ? remaining / easyCount : 0;
    if (easyKm > EASY_CAP) {
      const excess = (easyKm - EASY_CAP) * easyCount;
      longKm = Math.min(longCap, Math.round((longKm + excess) * 2) / 2);
      remaining = weekKm - qKm - longKm - stridesKm;
      easyKm = easyCount > 0 ? remaining / easyCount : 0;
    }
    if (easyKm < EASY_MIN) {
      // 周量偏小时，先压缩长距离而不是把 E 课压到没有意义
      const need = (EASY_MIN - easyKm) * easyCount;
      longKm = Math.max(6, Math.round((longKm - need) * 2) / 2);
      remaining = weekKm - qKm - longKm - stridesKm;
      easyKm = easyCount > 0 ? remaining / easyCount : 0;
    }
    easyKm = clamp(Math.round(easyKm * 2) / 2, 3, EASY_CAP);

    // 星期映射
    const map = {};
    if (runDays >= 6) {
      map[0] = 'E'; map[1] = 'E'; map[2] = 'QUALITY'; map[3] = 'E'; map[4] = 'R'; map[5] = 'STRIDES'; map[6] = 'LONG';
    } else if (runDays === 5) {
      map[0] = 'REST'; map[1] = 'E'; map[2] = 'QUALITY'; map[3] = 'E'; map[4] = 'REST'; map[5] = 'STRIDES'; map[6] = 'LONG';
    } else {
      map[0] = 'REST'; map[1] = 'E'; map[2] = 'QUALITY'; map[3] = 'REST'; map[4] = 'REST'; map[5] = 'STRIDES'; map[6] = 'LONG';
    }

    // 质量课内容已在上面生成

    weekDates.forEach((d, i) => {
      const slot = map[i];
      const date = new Date(d);
      const base = { date: ymd(date), dow: DOW[i], rawDate: date, sets: [], notes: [] };

      if (slot === 'REST') {
        sessions.push(Object.assign(base, { type: 'REST', distance: 0, durationMin: 0, pace: null, hr: null, purpose: '完全休息，不插入任何训练' }));
        return;
      }
      if (slot === 'R') {
        const km = Math.max(4, Math.round(easyKm * 0.5 * 2) / 2);
        sessions.push(Object.assign(base, {
          type: 'R', distance: km, durationMin: Math.round(km * paces.R.slow / 60),
          pace: { fast: paces.R.fast, slow: paces.R.slow },
          hr: { low: null, high: null, note: '心率优先：宁慢勿快' },
          purpose: '排酸、副交感恢复',
          notes: ['按心率跑，不按配速', '跑不动就改跑走交替'],
        }));
        return;
      }
      if (slot === 'E') {
        const km = Math.max(5, easyKm);
        sessions.push(Object.assign(base, {
          type: 'E', distance: km, durationMin: Math.round(km * (paces.E.fast + paces.E.slow) / 2 / 60),
          pace: { fast: paces.E.fast, slow: paces.E.slow },
          hr: { low: null, high: null, note: 'E 课看心率不看配速' },
          purpose: '线粒体密度、毛细血管、有氧底盘',
          notes: ['心率超上限就是跑快了，立刻降速'],
        }));
        return;
      }
      if (slot === 'STRIDES') {
        const km = stridesKm;
        const reps = phase === 'taper' ? 4 : (dist === 'marathon' ? 6 : 5);
        const dd = phase === 'taper' ? 100 : 200;
        sessions.push(Object.assign(base, {
          type: 'STRIDES', distance: km, durationMin: Math.round(km * 5.5),
          pace: { fast: paces.REP.fast, slow: paces.REP.slow },
          basePace: { fast: paces.E.fast, slow: paces.E.slow },
          hr: null,
          purpose: '神经募集、步幅打开，不产生乳酸债',
          sets: [{ reps, dist: dd, pace: { fast: paces.REP.fast, slow: paces.REP.slow }, rest: '慢跑 ' + dd + 'm / 90s' }],
          notes: ['跑完若腿沉，次日严格全休', '这不是速度课，不要顶'],
        }));
        return;
      }
      if (slot === 'QUALITY') {
        sessions.push(Object.assign(base, quality, { date: base.date, dow: base.dow, rawDate: base.rawDate }));
        return;
      }
      if (slot === 'LONG') {
        const isMP = (phase === 'build' && progress > 0.35) || phase === 'peak';
        const mpKm = isMP ? Math.round(clamp(longKm * (phase === 'peak' ? 0.3 : 0.18), 3, 10)) : 0;
        const type = isMP ? 'MP_LONG' : 'LONG';
        const s = Object.assign(base, {
          type, distance: longKm, durationMin: 0,
          pace: { fast: paces.E.fast, slow: paces.E.slow },
          hr: { low: null, high: null, note: '前段心率优先' },
          purpose: isMP ? '完整演练比赛后半段：MP 嵌入长距离' : '脂肪氧化、肌肉耐力、鞋与补给磨合',
          sets: [],
          notes: [],
        });
        if (isMP) {
          const easyPart = Math.round((longKm - mpKm) * 10) / 10;
          s.sets = [
            { label: '有氧段', dist: easyPart, pace: { fast: paces.E.fast, slow: paces.E.slow } },
            { label: 'MP 段', dist: mpKm, pace: { fast: paces.M.fast, slow: paces.M.slow } },
          ];
          s.notes.push('MP 段是这堂课的全部意义，前段必须压住');
          if (dist === 'marathon' && longKm >= 28) {
            s.notes.push('按比赛日补给执行：每 7km 一支胶，测胃肠耐受');
          }
        }
        const avg = isMP
          ? ((longKm - mpKm) * (paces.E.fast + paces.E.slow) / 2 + mpKm * (paces.M.fast + paces.M.slow) / 2) / longKm
          : (paces.E.fast + paces.E.slow) / 2;
        s.durationMin = Math.round(longKm * avg / 60);
        sessions.push(s);
      }
    });

    return sessions;
  }

  /** 按阶段与进度挑质量课 */
  function pickQuality(phase, progress, qKm, paces, dist, idx) {
    const warm = 2, cool = 2;
    const mk = (type, sets, purpose, notes) => {
      const repKm = sets.reduce((a, s) => a + s.reps * s.dist / 1000, 0);
      const restKm = sets.reduce((a, s) => a + (s.reps - 1) * (s.restDist || 400) / 1000, 0);
      const total = Math.round((warm + repKm + restKm + cool) * 10) / 10;
      return {
        type, distance: total, durationMin: Math.round(total * 4.6), purpose,
        pace: { fast: sets[0].pace.fast, slow: sets[0].pace.slow },
        hr: { low: null, high: null },
        sets, notes: notes || [],
      };
    };

    if (phase === 'taper') {
      if (dist === 'marathon') {
        const km = 5;
        return mk('MP', [{ label: 'MP 主段', reps: 1, dist: km * 1000, pace: { fast: paces.M.fast, slow: paces.M.slow } }],
          '维持节奏记忆，不产生疲劳', ['不追加，跑完即走', '这是触点，不是训练']);
      }
      return mk('REP', [{ label: '短重复', reps: 4, dist: 400, pace: { fast: paces.REP.fast, slow: paces.REP.slow }, restDist: 400 }],
        '神经激活，保持腿部锐度', ['全程不喘，只求快而松']);
    }

    if (phase === 'base') {
      const opts = [
        () => mk('T', [{ label: '巡航间歇', reps: progress > 0.5 ? 3 : 2, dist: 2000, pace: { fast: paces.T.fast, slow: paces.T.slow }, restDist: 400 }],
          '推迟乳酸拐点，建立阈值耐受', ['心率 159~166，配速达标但心率超上限即停']),
        () => mk('REP', [{ label: '短重复', reps: progress > 0.5 ? 8 : 6, dist: 200, pace: { fast: paces.REP.fast, slow: paces.REP.slow }, restDist: 200 }],
          '跑姿经济性、神经募集', ['不是无氧课，组间充分恢复']),
      ];
      return opts[idx % opts.length]();
    }

    if (phase === 'build') {
      const opts = [
        () => mk('T', [{ label: '门槛间歇', reps: 4, dist: 1600, pace: { fast: paces.T.fast, slow: paces.T.slow }, restDist: 400 }],
          '提高乳酸清除率', ['心率 159~166；晨 HRV 低于基线则改 3×1200m']),
        () => mk('I', [{ label: 'VO2 间歇', reps: 5, dist: 1000, pace: { fast: paces.I.fast, slow: paces.I.slow }, restDist: 400, rest: '2.5 min 慢跑' }],
          '提升最大摄氧与泵血上限', ['掉速即停，不要在最后一组硬撑']),
        () => mk('MP', [{ label: 'MP 组', reps: 3, dist: 3000, pace: { fast: paces.M.fast, slow: paces.M.slow }, restDist: 800 }],
          '专项节奏记忆', ['重点是「稳」不是「快」']),
      ];
      return opts[idx % opts.length]();
    }

    // peak
    const opts = [
      () => mk('MP', [{ label: 'MP 组', reps: progress > 0.5 ? 4 : 3, dist: 3000, pace: { fast: paces.M.fast, slow: paces.M.slow }, restDist: 800 }],
        '峰值 MP 剂量，模拟比赛配速下的代谢环境', ['本周核心是长距离，这堂课不要飙']),
      () => mk('I', [{ label: 'VO2 间歇', reps: 5, dist: 1000, pace: { fast: paces.I.fast, slow: paces.I.slow }, restDist: 400, rest: '2.5 min 慢跑' }],
        '维持 VO2 刺激，防止峰值期只做 MP 导致上限回落', ['状态好也别进 3:40 以内（按实际配速区间）']),
      () => mk('T', [{ label: '门槛巡航', reps: 2, dist: 5000, pace: { fast: paces.T.fast, slow: paces.T.slow }, restDist: 800 }],
        '长时间贴阈值，巩固耐力', ['这两个 5km 的心率应稳定不漂移']),
    ];
    return opts[idx % opts.length]();
  }

  function raceSession(dist, paces, targetTimeSec, raceDate) {
    const distM = DIST_M[dist];
    const pace = targetTimeSec ? targetTimeSec / (distM / 1000) : (paces.M.fast + paces.M.slow) / 2;
    return {
      distance: round(distM / 1000, 2),
      durationMin: Math.round((targetTimeSec || distM / 1000 * pace) / 60),
      pace: { fast: pace - 2, slow: pace + 2 },
      hr: { low: null, high: null },
      purpose: '比赛日',
      sets: buildRaceSplits(dist, pace, paces),
      notes: ['前 3km 压心率，绝不跟第一集团', '熔断规则写死，不许临场改'],
      targetTimeSec: targetTimeSec || null,
    };
  }

  /** 比赛分段战术 */
  function buildRaceSplits(dist, racePace, paces) {
    if (dist !== 'marathon') {
      return [{ label: '全程', dist: round(DIST_M[dist] / 1000, 2), pace: { fast: racePace - 2, slow: racePace + 2 } }];
    }
    const p = racePace;
    return [
      { label: '0~3 km 压制', dist: 3, pace: { fast: p + 5, slow: p + 7 }, note: '压心率，不跟人' },
      { label: '3~10 km 巡航', dist: 7, pace: { fast: p - 1, slow: p + 1 }, note: '机械化' },
      { label: '10~30 km 纪律', dist: 20, pace: { fast: p - 1, slow: p + 1 }, note: '补给纪律核心段' },
      { label: '30~38 km 决胜', dist: 8, pace: { fast: p - 1, slow: p + 2 }, note: '掉出上限即告警' },
      { label: '38~42.195 倾尽', dist: 4.195, pace: { fast: p - 8, slow: p - 3 }, note: '余力全出' },
    ];
  }

  /* ================================================================
   *  跑鞋匹配引擎
   * ================================================================ */

  const TRAIT_KEYS = ['cushion', 'stability', 'propulsion', 'responsiveness', 'durability', 'weight'];

  function shoeWear(s) {
    const life = s.effectiveLifeKm || s.lifeKm || 650;
    const mile = s.mileage || 0;
    const pct = clamp(mile / life * 100, 0, 130);
    return { pct, remainingKm: Math.max(0, Math.round(life - mile)), lifeKm: life };
  }

  /** 课次的目标配速：质量课取主段配速，长距离取加权平均 */
  function sessionPaceBand(s) {
    if (!s || !s.pace) return null;
    // 神经激活课主体是有氧慢跑，200m 冲刺只是点缀，不能拿冲刺配速去比鞋的甜区
    if (s.type === 'STRIDES' && s.basePace) return s.basePace;
    if (s.sets && s.sets.length) {
      // MP_LONG：以有氧段为主，但鞋要能承受 MP 段
      const mp = s.sets.find(x => /MP/.test(x.label || ''));
      if (mp) return { fast: Math.min(s.pace.fast, mp.pace.fast), slow: mp.pace.slow };
    }
    return { fast: s.pace.fast, slow: s.pace.slow };
  }

  function overlapScore(band, sweet, usable) {
    const ov = Math.min(band.slow, sweet.slow) - Math.max(band.fast, sweet.fast);
    if (ov > 0) {
      const cover = ov / Math.max(1, band.slow - band.fast);
      return cover >= 0.98 ? 1 : 0.55 + cover * 0.45;
    }
    if (usable) {
      const ov2 = Math.min(band.slow, usable.slow) - Math.max(band.fast, usable.fast);
      if (ov2 > 0) return 0.55 * (ov2 / Math.max(1, band.slow - band.fast));
    }
    return 0;
  }

  function traitScore(shoe, need) {
    let dot = 0, norm = 0;
    TRAIT_KEYS.forEach(k => {
      const w = need[k] || 0;
      if (!w) return;
      const v = ((shoe.traits && shoe.traits[k]) || 3) / 5;
      dot += w * v; norm += w;
    });
    return norm ? dot / norm : 0.6;
  }

  /**
   * 为主课匹配跑鞋
   * @param session 课次对象
   * @param shoes 鞋库
   * @param opts { recentShoeIds: [], preferNew: bool }
   * @returns { picks: [{shoe, score, reasons[], warnings[]}], excluded: [...] }
   */
  function matchShoes(session, shoes, opts) {
    const o = opts || {};
    if (!session || session.type === 'REST') return { picks: [], excluded: [], note: '休息日无需选鞋' };
    const band = sessionPaceBand(session);
    const dist = session.distance || 0;
    const need = (SESSION_META[session.type] || SESSION_META.E).need;
    const recent = o.recentShoeIds || [];

    const scored = [];
    const excluded = [];

    (shoes || []).forEach(shoe => {
      if (shoe.retired) { excluded.push({ shoe, reason: '已退役' }); return; }
      if (shoe.surface === 'trail' && session.type !== 'TRAIL') { excluded.push({ shoe, reason: '越野鞋不上公路' }); return; }
      if (shoe.notFor && shoe.notFor.indexOf(session.type) >= 0) {
        excluded.push({ shoe, reason: (SESSION_META[session.type] || {}).label + ' 是这双鞋的明确禁忌' });
        return;
      }
      const catRule = CATEGORY_RULES[shoe.category];
      if (catRule && catRule.notFor.indexOf(session.type) >= 0) {
        const reason = session.type === 'E' || session.type === 'R'
          ? catRule.label + ' 不用于有氧/恢复课（烧竞速寿命）'
          : catRule.label + ' 不用于' + ((SESSION_META[session.type] || {}).label || session.type);
        excluded.push({ shoe, reason });
        return;
      }
      const wear = shoeWear(shoe);
      if (wear.remainingKm < Math.max(3, dist * 0.8)) {
        excluded.push({ shoe, reason: '剩余寿命 ' + wear.remainingKm + 'km 不足本次 ' + dist + 'km' });
        return;
      }
      // 单次距离上限容差按上限的 15% 封顶 3km：允许 42km 上限跑 42.195 全马，但不把 6km 短鞋放宽到 7.6km
      const distToleranceKm = Math.min(3, shoe.maxDistanceKm * 0.15);
      if (shoe.maxDistanceKm && dist > shoe.maxDistanceKm + distToleranceKm) {
        excluded.push({ shoe, reason: '单次上限 ' + shoe.maxDistanceKm + 'km，本次 ' + dist + 'km' });
        return;
      }

      const reasons = [], warnings = [];
      // 1. 配速甜区（常规模式权重 34；opts.paceFirst 模式权重 60）
      let paceScore = 0.6;
      if (band && shoe.paceSweet) {
        paceScore = overlapScore(band, shoe.paceSweet, shoe.paceUsable);
        if (paceScore >= 0.98) reasons.push('配速甜区完全覆盖（' + fmtPace(shoe.paceSweet.fast) + '–' + fmtPace(shoe.paceSweet.slow) + '）');
        else if (paceScore > 0.5) reasons.push('配速落在甜区边缘');
        else if (paceScore > 0) warnings.push('配速仅在可用范围边缘，非最佳区间');
        else warnings.push('配速不在设计区间内');
      }

      // 2. 寿命策略 26（仅常规模式；配速主导模式改为 ≥96% 寿命才降级）
      // 长距离与 MP 课也算关键课：这两类课决定比赛成败，用未磨合的新鞋是赌博
      const isKey = ['RACE', 'I', 'MP', 'LONG', 'MP_LONG', 'T'].indexOf(session.type) >= 0;
      let lifeScore;
      if (session.type === 'RACE') lifeScore = wear.pct < 55 ? 0.95 : 0.6;
      else if (wear.pct >= 40 && wear.pct < 65) lifeScore = 1;
      else if (wear.pct >= 65 && wear.pct <= 78) lifeScore = 0.55;
      else if (wear.pct > 78) lifeScore = 0.3;
      else if (wear.pct >= 18) lifeScore = 0.8;
      else lifeScore = isKey ? 0.55 : 0.12;
      if (!o.paceFirst) {
        if (wear.pct >= 40 && wear.pct < 65) reasons.push('磨损 ' + round(wear.pct, 1) + '%，优先消耗库存');
        if (wear.pct >= 65) warnings.push('磨损 ' + round(wear.pct, 1) + '%，已进入临界区，只适合短距离非关键课');
        if (wear.pct < 10 && session.type !== 'RACE' && !isKey) warnings.push('全新鞋，留到比赛日与关键课');
      }

      // 3. 课型适配 25
      const tScore = traitScore(shoe, need);

      // 4. 状态与评分 15
      let stateScore = (shoe.rating || 3) / 5;
      if (!o.paceFirst && wear.pct > 90) stateScore *= 0.6;

      let score;
      if (o.paceFirst) {
        // 配速主导（60）+ 课型特性（25）+ 评分（15）；寿命仅在 ≥96% 时降级
        score = paceScore * 60 + tScore * 25 + stateScore * 15;
        if (wear.pct >= 96) {
          score -= 20 + (wear.pct - 96) * 2;
          warnings.push('寿命已用 ' + round(wear.pct, 1) + '%（≥96%），临近报废降级推荐');
        }
      } else {
        score = paceScore * 34 + lifeScore * 26 + tScore * 25 + stateScore * 15;
      }

      let catPenalty = 0;
      const sp = catRule && catRule.softPenalty;
      if (sp && sp[session.type]) {
        catPenalty = sp[session.type];
        score -= catPenalty;
        warnings.push(catRule.label + ' 用于' + ((SESSION_META[session.type] || {}).label || session.type) + '，属于降级使用（-' + catPenalty + '）');
      }
      // 全新鞋去做非关键课，额外压一档（用户原则：能穿旧鞋就不开新鞋）
      // 完全未开封与「穿过两三次」要区别对待：后者已经完成初步磨合
      if (!o.paceFirst && session.type !== 'RACE' && !isKey) {
        if (wear.pct < 2) score -= 8;
        else if (wear.pct < 10) score -= 4;
      }

      // 显式专长：有些鞋就是为某类课买的（如薄底鞋专门练 200m 触地）。
      // 这是人工判断，通用模型抓不到，所以单列一项覆盖打分。
      if (shoe.preferredFor && shoe.preferredFor.indexOf(session.type) >= 0) {
        score += 20;
        reasons.push('专长课型（' + ((SESSION_META[session.type] || {}).label || session.type) + '）');
      }

      // 轮换惩罚
      if (recent.indexOf(shoe.id) >= 0) { score -= 6; warnings.push('最近刚穿过，建议轮换'); }
      // 步频门槛
      if (shoe.minCadence && o.cadence && o.cadence < shoe.minCadence) {
        score -= 15; warnings.push('驾驭门槛：需步频 ≥' + shoe.minCadence);
      }
      // 足外翻禁忌
      if (shoe.noOverPronation && o.overPronation) { score = -1; excluded.push({ shoe, reason: '外翻跑者不推荐' }); return; }

      score = clamp(Math.round(score), 0, 100);
      scored.push({ shoe, score, reasons, warnings, wear, paceScore });
    });

    scored.sort((a, b) => b.score - a.score);
    return { picks: scored.slice(0, 3), excluded, note: '' };
  }

  /**
   * 全周期磨损推演：把课表逐课分配鞋子，累计里程，预测哪双先耗尽
   */
  function projectWear(plan, shoes, opts) {
    const sim = (shoes || []).map(s => Object.assign({}, s, { simKm: s.mileage || 0, uses: 0 }));
    const recent = [];
    const events = [];

    // 支持 plan 直接是 weeks 数组或 {weeks}
    const weeks = Array.isArray(plan) ? plan : (plan.weeks || []);
    weeks.forEach(w => {
      (w.sessions || []).forEach(sess => {
        const s = sess.session || sess;
        if (!s || s.type === 'REST' || !s.distance) return;
        const res = matchShoes(s, sim, { recentShoeIds: recent, cadence: opts && opts.cadence, overPronation: opts && opts.overPronation });
        const pick = res.picks[0];
        if (!pick) { events.push({ date: s.date, type: s.type, km: s.distance, shoe: null, note: '无可用鞋' }); return; }
        const target = sim.find(x => x.id === pick.shoe.id);
        const before = shoeWear(target).pct;
        target.simKm += s.distance;
        target.uses += 1;
        const after = shoeWear(target).pct;
        events.push({ date: s.date, type: s.type, km: s.distance, shoe: target.name, shoeId: target.id, wearBefore: round(before, 1), wearAfter: round(after, 1) });
        recent.unshift(target.id);
        if (recent.length > 2) recent.pop();
        if (before < 100 && after >= 100) {
          events.push({ date: s.date, type: 'ALERT', km: 0, shoe: target.name, note: '本次课后寿命耗尽' });
        }
      });
    });

    const summary = sim
      .filter(s => s.uses > 0)
      .map(s => {
        const w = shoeWear(s);
        return {
          id: s.id, name: s.name, category: s.category,
          usedKm: round(s.simKm - (s.mileage || 0), 1),
          totalKm: round(s.simKm, 1),
          lifeKm: w.lifeKm,
          remainingKm: Math.max(0, Math.round(w.lifeKm - s.simKm)),
          wearPct: round(clamp(s.simKm / w.lifeKm * 100, 0, 130), 1),
          uses: s.uses,
        };
      })
      .sort((a, b) => b.wearPct - a.wearPct);

    return { summary, events, byShoe: sim };
  }

  /* ================================================================
   *  执行评分（对照计划 vs 实际）
   * ================================================================ */

  /**
   * 单课评分：配速/心率/距离三项，心率优先
   * actual = { distance, paceSec, avgHr, hrBelt: bool }
   */
  function scoreSession(planned, actual) {
    if (!planned || !actual) return null;
    if (planned.type === 'REST') {
      const ok = !actual.distance || actual.distance < 1;
      return { score: ok ? 10 : 2, detail: { rest: ok }, verdict: ok ? 'ok' : 'violated', notes: ok ? ['按计划休息'] : ['休息日做了训练，这是最常见的失分项'] };
    }

    const notes = [];
    let sPace = 10, sHr = 10, sDist = 10;

    if (actual.paceSec && planned.pace) {
      // 神经激活课的 pace 是 200m 冲刺配速，整课均配去比它必然"偏离"。
      // 这类课的主体是有氧慢跑，用 basePace 校验才有意义。
      const ref = (planned.type === 'STRIDES' && planned.basePace) ? planned.basePace : planned.pace;
      const mid = (ref.fast + ref.slow) / 2;
      const tol = (ref.slow - ref.fast) / 2 + 8;
      const dev = actual.paceSec - mid;
      if (Math.abs(dev) <= tol) sPace = 10;
      else if (Math.abs(dev) <= tol * 2) { sPace = 7; notes.push('配速偏离 ' + (dev > 0 ? '慢' : '快') + ' ' + Math.abs(Math.round(dev)) + 's/km'); }
      else { sPace = 4; notes.push('配速明显偏离 ' + Math.abs(Math.round(dev)) + 's/km'); }
    }

    // 心率优先：E/R 课心率超上限直接扣分
    const easy = planned.type === 'E' || planned.type === 'R' || planned.type === 'LONG' || planned.type === 'MP_LONG';
    if (actual.avgHr && planned.hr && planned.hr.high) {
      if (actual.avgHr <= planned.hr.high) sHr = 10;
      else {
        const over = actual.avgHr - planned.hr.high;
        sHr = clamp(10 - over * 0.9, 0, 10);
        notes.push('心率超上限 ' + Math.round(over) + ' bpm');
      }
    }
    if (easy && actual.avgHr && planned.hr && planned.hr.high && actual.avgHr > planned.hr.high) {
      sPace = Math.min(sPace, 6); // 心率优先：配速达标但心率超标 = 不算达标
      notes.push('心率优先原则：配速再好看也不算达标');
    }
    if (!actual.hrBelt && actual.avgHr) notes.push('光学腕表心率，质量课数据可信度低');

    if (planned.distance && actual.distance) {
      const dev = (actual.distance - planned.distance) / planned.distance;
      if (Math.abs(dev) <= 0.1) sDist = 10;
      else if (Math.abs(dev) <= 0.25) { sDist = 6; notes.push('距离偏离 ' + (dev > 0 ? '+' : '') + Math.round(dev * 100) + '%'); }
      else { sDist = 3; notes.push('距离偏离 ' + Math.round(dev * 100) + '%'); }
    }

    const weight = planned.type === 'RACE' ? { p: 0.3, h: 0.4, d: 0.3 }
      : planned.type === 'LONG' || planned.type === 'MP_LONG' ? { p: 0.35, h: 0.35, d: 0.3 }
      : easy ? { p: 0.25, h: 0.55, d: 0.2 }
      : { p: 0.5, h: 0.3, d: 0.2 };

    const score = sPace * weight.p + sHr * weight.h + sDist * weight.d;
    return {
      score: round(score, 1),
      detail: { pace: sPace, hr: sHr, distance: sDist },
      verdict: score >= 8.5 ? 'ok' : score >= 7 ? 'partial' : 'off',
      notes,
    };
  }

  /** 周综合评分（六维度，与台账口径一致）。没有记录时返回 null，不伪造分数。 */
  function scoreWeek(week, logs) {
    const rows = (week.sessions || []).map(s => {
      const log = (logs || {})[s.date];
      return { session: s, log, scored: log ? scoreSession(s, log) : null };
    });

    const hasTrainingLog = rows.some(r => r.log && r.session.type !== 'REST' && (r.log.distance || r.log.avgHr || r.log.paceSec));
    if (!hasTrainingLog) {
      return { dims: {}, total: null, actualKm: 0, filled: rows.filter(r => r.log).length, rows };
    }
    const longS = rows.find(r => r.session.type === 'LONG' || r.session.type === 'MP_LONG');
    const qualS = rows.find(r => ['T', 'I', 'MP', 'REP'].indexOf(r.session.type) >= 0);
    const easyRows = rows.filter(r => ['E', 'R'].indexOf(r.session.type) >= 0);
    const restRows = rows.filter(r => r.session.type === 'REST');
    const strideS = rows.find(r => r.session.type === 'STRIDES');

    const avg = arr => arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null;
    const sc = r => (r && r.scored ? r.scored.score : null);

    const dims = {
      long: sc(longS) != null ? sc(longS) : null,
      quality: sc(qualS) != null ? sc(qualS) : null,
      easy: avg(easyRows.map(sc).filter(v => v != null)),
      volume: null,
      recovery: null,
      neuro: sc(strideS) != null ? sc(strideS) : null,
    };

    const actualKm = rows.reduce((a, r) => a + (r.log && r.log.distance ? r.log.distance : 0), 0);
    if (week.plannedKm) {
      const dev = Math.abs(actualKm - week.plannedKm) / week.plannedKm;
      dims.volume = dev <= 0.1 ? 10 : dev <= 0.25 ? 7 : dev <= 0.4 ? 4 : 2;
    }
    // 恢复日纪律
    const restViolations = restRows.filter(r => r.log && r.log.distance > 1).length;
    dims.recovery = restRows.length ? clamp(10 - restViolations * 5, 0, 10) : 10;

    const weights = { long: 0.2, quality: 0.2, easy: 0.15, volume: 0.15, recovery: 0.15, neuro: 0.15 };
    let sum = 0, wsum = 0;
    Object.keys(dims).forEach(k => { if (dims[k] != null) { sum += dims[k] * weights[k]; wsum += weights[k]; } });
    const total = wsum ? round(sum / wsum, 1) : null;

    return { dims, total, actualKm: round(actualKm, 1), filled: rows.filter(r => r.log).length, rows };
  }

  /* ------------------------------------------------------------ 导出 */

  return {
    // 工具
    clamp, round, fmtPace, parsePace, fmtTime, parseTime,
    DIST_M, DIST_LABEL, DOW, SESSION_META, TRAIT_KEYS, CATEGORY_RULES,
    ymd, parseYmd, addDays, weekStart, daysBetween,
    // 生理模型
    vo2FromVelocity, velocityFromVO2, pctVO2max, vdotFromRace, vdotFromPBs, riegel,
    vdotFromPace, timeFromVDOT, calibrateVDOT,
    pacesFromVDOT, paceFromPct, hrZones,
    assessGoal, assessBody, readinessGate,
    // 计划
    generatePlan, capacityKm, buildRaceSplits,
    // 装备
    shoeWear, matchShoes, projectWear, sessionPaceBand, traitScore,
    // 评分
    scoreSession, scoreWeek,
  };
});
