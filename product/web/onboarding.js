(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridOnboarding = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const GOAL_TYPES = ['race', 'general', 'recovery'];
  const TRAINING_METHODS = ['balanced', 'hansons'];
  const DISTANCE_OPTIONS = ['5k', '10k', 'half', 'full', 'other'];
  const DISTANCE_KM = { '5k': 5, '10k': 10, half: 21.0975, full: 42.195 };

  function text(value) {
    return String(value == null ? '' : value).trim();
  }

  function toNumber(value) {
    if (value == null || typeof value === 'boolean') return NaN;
    if (typeof value === 'string' && value.trim() === '') return NaN;
    return Number(value);
  }

  function parseTime(value) {
    const raw = text(value);
    if (!raw || !/^\d+(?::\d{1,2}){1,2}$/.test(raw)) return null;
    const parts = raw.split(':').map(Number);
    let seconds;
    if (parts.length === 2) {
      if (parts[1] >= 60) return null;
      seconds = parts[0] * 60 + parts[1];
    } else {
      if (parts[1] >= 60 || parts[2] >= 60) return null;
      seconds = parts[0] * 3600 + parts[1] * 60 + parts[2];
    }
    return seconds > 0 ? seconds : null;
  }

  function raceDistance(kind, custom) {
    const value = text(kind);
    if (!value) return null;
    if (value === 'other') {
      const km = toNumber(custom);
      return Number.isFinite(km) && km > 0 ? km : null;
    }
    return DISTANCE_OPTIONS.indexOf(value) === -1 ? null : value;
  }

  function personalBestDistance(kind, custom) {
    const value = text(kind);
    if (!value) return null;
    if (value === 'other') {
      const km = toNumber(custom);
      return Number.isFinite(km) && km > 0 ? km : null;
    }
    return DISTANCE_KM[value] || null;
  }

  function selectedImprove(data) {
    if (Array.isArray(data && data.improve)) {
      return data.improve.map(text).filter(Boolean);
    }
    const single = text(data && data.improve);
    return single ? [single] : [];
  }

  function validateStep(step, data) {
    const source = data && typeof data === 'object' ? data : {};

    if (step === 1) {
      const errors = [];
      const goalType = text(source.goalType);
      if (!goalType) {
        errors.push('先选一个训练目标。');
      } else if (GOAL_TYPES.indexOf(goalType) === -1) {
        errors.push('训练目标不在可选范围内。');
      }
      if (goalType === 'race') {
        const kind = text(source.raceDistance);
        if (!kind) {
          errors.push('比赛目标需要选一个距离。');
        } else if (DISTANCE_OPTIONS.indexOf(kind) === -1) {
          errors.push('比赛距离不在可选范围内。');
        } else if (raceDistance(kind, source.raceDistanceCustom) === null) {
          errors.push('其他距离请填一个大于 0 的公里数。');
        }
        if (text(source.targetTime) && parseTime(source.targetTime) === null) {
          errors.push('目标成绩请用 45:00 或 1:35:00 的格式。');
        }
      }
      return errors;
    }

    if (step === 2) {
      const errors = [];
      const improve = selectedImprove(source);
      const freeText = text(source.improveOther);
      if (!improve.length && !freeText) {
        errors.push('至少选一个想提高的方向。');
      }
      if (improve.indexOf('other') !== -1 && !freeText) {
        errors.push('选了「其他」就写一句想提高什么。');
      }
      return errors;
    }

    if (step === 3) {
      const errors = [];
      const weeklyKm = toNumber(source.weeklyKm);
      if (!Number.isFinite(weeklyKm) || weeklyKm < 0) {
        errors.push('平均周跑量请填 0 或更大的数字。');
      }
      const longestKm = toNumber(source.longestKm);
      if (!Number.isFinite(longestKm) || longestKm < 0) {
        errors.push('最长距离请填 0 或更大的数字。');
      }
      const days = toNumber(source.daysPerWeek);
      if (!Number.isInteger(days) || days < 1 || days > 7) {
        errors.push('每周可训练天数请选 1–7 天。');
      }
      const method = text(source.trainingMethod) || 'balanced';
      if (TRAINING_METHODS.indexOf(method) === -1) {
        errors.push('训练方法不在可选范围内。');
      } else if (text(source.goalType) === 'recovery' && method === 'hansons') {
        errors.push('减量/恢复目标请使用通用均衡方法。');
      } else if (
        method === 'hansons' &&
        Number.isFinite(weeklyKm) &&
        Number.isInteger(days) &&
        (days < 5 || weeklyKm < 30)
      ) {
        errors.push('汉森训练法需要每周至少 5 天训练且当前周跑量至少 30 km。');
      }

      const pbKind = text(source.pbDistance);
      const pbTime = text(source.pbTime);
      if (pbKind || pbTime) {
        if (!pbKind) {
          errors.push('填了 PB 成绩，还需要选 PB 距离。');
        } else if (DISTANCE_OPTIONS.indexOf(pbKind) === -1) {
          errors.push('PB 距离不在可选范围内。');
        } else if (personalBestDistance(pbKind, source.pbDistanceCustom) === null) {
          errors.push('PB 其他距离请填一个大于 0 的公里数。');
        }
        if (!pbTime) {
          errors.push('填了 PB 距离，还需要填 PB 成绩。');
        } else if (parseTime(pbTime) === null) {
          errors.push('PB 成绩请用 45:00 或 1:35:00 的格式。');
        }
      }
      return errors;
    }

    if (step === 4) {
      const action = text(source.watchAction) || 'skip';
      if (action === 'connect') {
        if (!text(source.garminToken)) {
          return ['请粘贴 garmin_token.json 的内容，或选择先跳过。'];
        }
        const region = text(source.garminRegion);
        if (region !== 'cn' && region !== 'global') {
          return ['请选择 Garmin 账号区域（中国大陆或国际区）。'];
        }
      }
      return [];
    }

    return [];
  }

  function buildProfile(data) {
    const source = data && typeof data === 'object' ? data : {};
    const goalType = text(source.goalType);
    const goal = { type: GOAL_TYPES.indexOf(goalType) === -1 ? 'general' : goalType };
    if (goal.type === 'race') {
      const distance = raceDistance(source.raceDistance, source.raceDistanceCustom);
      if (distance !== null) goal.race_distance = distance;
      const raceDate = text(source.raceDate);
      if (raceDate) goal.race_date = raceDate;
      const targetTime = text(source.targetTime);
      if (targetTime) goal.target_time = targetTime;
    }

    const improve = [];
    selectedImprove(source).forEach(function (item) {
      if (improve.indexOf(item) === -1) improve.push(item);
    });
    const freeText = text(source.improveOther);
    if (freeText && improve.indexOf(freeText) === -1) improve.push(freeText);

    const level = {
      weekly_km: toNumber(source.weeklyKm),
      longest_km: toNumber(source.longestKm),
      days_per_week: toNumber(source.daysPerWeek),
      strength: Boolean(source.strength),
    };
    const pbKind = text(source.pbDistance);
    const pbTime = parseTime(source.pbTime);
    if (pbKind && pbTime !== null) {
      const distance = personalBestDistance(pbKind, source.pbDistanceCustom);
      if (distance !== null) {
        level.pb_distance_km = distance;
        level.pb_time_s = pbTime;
      }
    }

    const method = text(source.trainingMethod);
    const trainingMethod = TRAINING_METHODS.indexOf(method) === -1
      ? 'balanced'
      : method;
    return {
      goal: goal,
      improve: improve,
      level: level,
      training_method: trainingMethod,
    };
  }

  return {
    GOAL_TYPES: GOAL_TYPES,
    DISTANCE_OPTIONS: DISTANCE_OPTIONS,
    validateStep: validateStep,
    buildProfile: buildProfile,
  };
});

(function () {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  const O = window.BoxGridOnboarding;
  const TOTAL_STEPS = 4;
  let step = 1;
  let saving = false;

  function el(id) {
    return document.getElementById(id);
  }

  function value(id) {
    const node = el(id);
    return node ? node.value : '';
  }

  function checked(name) {
    const node = document.querySelector('input[name="' + name + '"]:checked');
    return node ? node.value : '';
  }

  function readData() {
    return {
      goalType: checked('goal-type'),
      raceDistance: value('race-distance'),
      raceDistanceCustom: value('race-distance-custom'),
      raceDate: value('race-date'),
      targetTime: value('target-time'),
      improve: Array.prototype.map.call(
        document.querySelectorAll('input[name="improve"]:checked'),
        function (node) { return node.value; }
      ),
      improveOther: value('improve-other'),
      weeklyKm: value('weekly-km'),
      longestKm: value('longest-km'),
      daysPerWeek: value('days-per-week'),
      pbDistance: value('pb-distance'),
      pbDistanceCustom: value('pb-distance-custom'),
      pbTime: value('pb-time'),
      trainingMethod: value('training-method'),
      strength: Boolean(el('strength') && el('strength').checked),
      garminToken: value('garmin-token'),
      garminRegion: value('garmin-region'),
    };
  }

  function setStatus(message, kind) {
    const node = el('onboarding-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function setSaving(next) {
    saving = next;
    ['next', 'back', 'skip-watch'].forEach(function (id) {
      const node = el(id);
      if (node) node.disabled = next;
    });
  }

  function updateConditionalFields() {
    const raceFields = el('race-fields');
    if (raceFields) raceFields.hidden = checked('goal-type') !== 'race';
    const raceCustom = el('race-distance-custom-field');
    if (raceCustom) raceCustom.hidden = value('race-distance') !== 'other';
    const pbCustom = el('pb-distance-custom-field');
    if (pbCustom) pbCustom.hidden = value('pb-distance') !== 'other';
  }

  function showStep(next) {
    step = Math.min(Math.max(next, 1), TOTAL_STEPS);
    Array.prototype.forEach.call(document.querySelectorAll('[data-step]'), function (node) {
      node.hidden = Number(node.getAttribute('data-step')) !== step;
    });
    const progress = el('onboarding-progress');
    if (progress) {
      progress.textContent = step === TOTAL_STEPS
        ? '连接手表（可选）'
        : '第 ' + step + ' 步 / 3';
    }
    const back = el('back');
    if (back) back.hidden = step === 1;
    const skip = el('skip-watch');
    if (skip) skip.hidden = step !== TOTAL_STEPS;
    const nextButton = el('next');
    if (nextButton) nextButton.textContent = step === TOTAL_STEPS ? '连接并完成' : '下一步';
    setStatus('');
    window.scrollTo(0, 0);
  }

  async function finish(data, message) {
    setSaving(true);
    setStatus(message || '正在保存…');
    try {
      await window.BoxGridAPI.postOnboarding(O.buildProfile(data));
      window.location.href = '/today';
    } catch (error) {
      setStatus(error.message || '保存失败，请重试。', 'error');
      setSaving(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (saving) return;

    const data = readData();
    if (step === TOTAL_STEPS) data.watchAction = 'connect';
    const errors = O.validateStep(step, data);
    if (errors.length) {
      setStatus(errors.join(' '), 'error');
      return;
    }

    if (step < TOTAL_STEPS) {
      showStep(step + 1);
      return;
    }

    setSaving(true);
    setStatus('正在连接 Garmin…');
    try {
      await window.BoxGridAPI.saveGarminToken(
        data.garminToken.trim(),
        data.garminRegion === 'cn'
      );
      await finish(data, 'Garmin 已连接，正在保存…');
    } catch (error) {
      setStatus(error.message || '连接失败，可以先跳过，稍后在「我的」里连接。', 'error');
      setSaving(false);
    }
  }

  function skipWatch() {
    if (saving) return;
    finish(readData(), '正在保存…');
  }

  async function boot() {
    try {
      await window.BoxGridAPI.getMe();
    } catch (error) {
      window.location.href = '/login';
      return;
    }
    const form = el('onboarding-form');
    if (form) form.hidden = false;
    showStep(1);
  }

  function init() {
    const form = el('onboarding-form');
    if (!form) return;
    form.addEventListener('submit', handleSubmit);
    const skip = el('skip-watch');
    if (skip) skip.addEventListener('click', skipWatch);
    const back = el('back');
    if (back) {
      back.addEventListener('click', function () {
        if (!saving) showStep(step - 1);
      });
    }
    Array.prototype.forEach.call(
      document.querySelectorAll('input[name="goal-type"]'),
      function (node) { node.addEventListener('change', updateConditionalFields); }
    );
    const raceDistance = el('race-distance');
    if (raceDistance) raceDistance.addEventListener('change', updateConditionalFields);
    const pbDistance = el('pb-distance');
    if (pbDistance) pbDistance.addEventListener('change', updateConditionalFields);
    updateConditionalFields();
    boot();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
