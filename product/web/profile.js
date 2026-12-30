(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./settings.js'));
  } else {
    root.BoxGridProfile = factory(root.BoxGridSettings);
  }
})(typeof self !== 'undefined' ? self : this, function (Settings) {
  'use strict';

  const GOAL_LABELS = {
    race: '比赛',
    general: '规律训练 / 健康跑',
    recovery: '减量 / 恢复',
  };
  const IMPROVE_LABELS = {
    endurance: '耐力底子',
    speed: '速度 / 配速',
    race: '比赛成绩',
    consistency: '训练稳定性',
    form: '跑姿 / 步频',
    other: '其他',
  };
  const CONFIDENCE_LABELS = { high: '高', medium: '中', low: '低' };
  const ANALYSIS_LABELS = {
    endurance: '耐力底子',
    speed: '速度',
    consistency: '稳定性',
    load: '负荷',
    race_readiness: '比赛准备度',
  };
  const RACE_DISTANCE_LABELS = {
    half: '半程马拉松',
    full: '全程马拉松',
  };
  const TRAINING_METHOD_LABELS = {
    balanced: '通用均衡',
    hansons: '汉森训练法',
  };
  const TRAINING_METHOD_OPTIONS = [
    ['balanced', '通用均衡（默认）'],
    ['hansons', '汉森训练法'],
  ];

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
      }[ch];
    });
  }

  function text(value) {
    return String(value == null ? '' : value).trim();
  }

  function number(value) {
    if (value == null || typeof value === 'boolean') return null;
    if (typeof value === 'string' && value.trim() === '') return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function duration(seconds) {
    const total = Math.round(Number(seconds));
    if (!Number.isFinite(total) || total <= 0) return '';
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const ss = (secs < 10 ? '0' : '') + secs;
    if (hours) {
      return hours + ':' + (minutes < 10 ? '0' : '') + minutes + ':' + ss;
    }
    return minutes + ':' + ss;
  }

  function distance(value) {
    if (value == null || typeof value === 'boolean') return '';
    const raw = text(value);
    if (!raw) return '';
    if (RACE_DISTANCE_LABELS[raw]) return RACE_DISTANCE_LABELS[raw];
    const km = number(raw);
    if (km !== null && km > 0) return km + ' km';
    return raw;
  }

  function goalText(profile) {
    const goal = profile && profile.goal;
    if (!goal || typeof goal !== 'object') return '未设置';
    const label = GOAL_LABELS[goal.type] || text(goal.type) || '未设置';
    if (goal.type !== 'race') return label;
    const parts = [label];
    const raceDistance = distance(goal.race_distance);
    if (raceDistance) parts.push(raceDistance);
    if (text(goal.race_date)) parts.push(text(goal.race_date));
    if (text(goal.target_time)) parts.push('目标 ' + text(goal.target_time));
    return parts.join(' · ');
  }

  function improveText(profile) {
    const list = profile && profile.improve;
    if (!Array.isArray(list) || !list.length) return '未设置';
    const labels = list.map(function (item) {
      const value = text(item);
      return IMPROVE_LABELS[value] || value;
    }).filter(Boolean);
    return labels.length ? labels.join('、') : '未设置';
  }

  function levelText(profile) {
    const level = profile && profile.level;
    if (!level || typeof level !== 'object') return '未设置';
    const parts = [];
    const weekly = number(level.weekly_km);
    if (weekly !== null) parts.push('周均 ' + weekly + ' km');
    const longest = number(level.longest_km);
    if (longest !== null) parts.push('最长 ' + longest + ' km');
    const days = number(level.days_per_week);
    if (days !== null) parts.push('每周 ' + days + ' 天');
    const pbDistance = number(level.pb_distance_km);
    const pbTime = number(level.pb_time_s);
    if (pbDistance !== null && pbTime !== null) {
      parts.push('PB ' + pbDistance + ' km ' + duration(pbTime));
    }
    if (level.strength === true) parts.push('有力量训练');
    return parts.length ? parts.join(' · ') : '未设置';
  }

  function trainingMethod(profile) {
    const value = text(profile && profile.training_method);
    return Object.prototype.hasOwnProperty.call(TRAINING_METHOD_LABELS, value)
      ? value
      : 'balanced';
  }

  function renderTrainingMethod(profile) {
    const current = trainingMethod(profile);
    const options = TRAINING_METHOD_OPTIONS.map(function (item) {
      return '<option value="' + esc(item[0]) + '"' +
        (item[0] === current ? ' selected' : '') + '>' + esc(item[1]) + '</option>';
    }).join('');
    return [
      '<section class="panel">',
      '<div class="panel__head">',
      '<h2>训练方法</h2>',
      '<p>生成 7 天或比赛周期计划时，按所选方法安排周结构、周量和配速。</p>',
      '</div>',
      '<div class="panel__body">',
      '<label class="field"><span>训练方法</span>',
      '<select id="profile-training-method">' + options + '</select></label>',
      '<p class="muted">汉森训练法需要每周至少 5 天、当前周跑量至少 30 km；不满足时请选通用均衡。</p>',
      '<div class="settings__actions">',
      '<button id="profile-save-method" class="btn" type="button">保存训练方法</button>',
      '</div>',
      '<p id="profile-method-status" class="status" role="status"></p>',
      '</div>',
      '</section>',
    ].join('');
  }

  function answer(question, value) {
    return '<div class="profile__answer">' +
      '<span class="profile__question">' + esc(question) + '</span>' +
      '<span class="profile__value">' + esc(value) + '</span>' +
      '</div>';
  }

  function renderFinding(item) {
    const data = item && typeof item === 'object' ? item : {};
    const confidence = CONFIDENCE_LABELS[data.confidence] || '';
    const evidence = (Array.isArray(data.evidence) ? data.evidence : [])
      .map(function (line) {
        return '<li>' + esc(line) + '</li>';
      })
      .join('');
    const key = text(data.key);
    const actions = key
      ? '<div class="profile__finding-actions">' +
        '<button type="button" class="btn btn--small btn--ghost" ' +
          'data-analysis-key="' + esc(key) + '" data-analysis-accepted="true">' +
          '确认</button>' +
        '<button type="button" class="btn btn--small btn--ghost" ' +
          'data-analysis-key="' + esc(key) + '" data-analysis-accepted="false">' +
          '否定</button>' +
        '</div>'
      : '';
    return [
      '<li class="profile__finding">',
      '<div class="profile__finding-head">',
      '<strong>' + esc(data.label || key || '未命名') + '</strong>',
      confidence
        ? '<span class="profile__confidence">置信度 ' + confidence + '</span>'
        : '',
      '</div>',
      evidence ? '<ul class="profile__evidence">' + evidence + '</ul>' : '',
      actions,
      '</li>',
    ].join('');
  }

  function renderFindings(items, emptyText) {
    const list = Array.isArray(items) ? items : [];
    if (!list.length) {
      return '<p class="profile__empty">' + esc(emptyText) + '</p>';
    }
    return '<ul class="profile__findings">' + list.map(renderFinding).join('') + '</ul>';
  }

  function renderOverrides(overrides) {
    const data = overrides && typeof overrides === 'object' ? overrides : {};
    const keys = Object.keys(data).filter(function (key) {
      const value = data[key];
      return value === false ||
        (value && typeof value === 'object' && value.accepted === false);
    });
    if (!keys.length) return '';
    const rows = keys.map(function (key) {
      return '<li class="profile__finding">' +
        '<div class="profile__finding-head">' +
          '<strong>' + esc(ANALYSIS_LABELS[key] || key) + '</strong>' +
          '<span class="profile__confidence">已否定</span>' +
        '</div>' +
        '<div class="profile__finding-actions">' +
          '<button type="button" class="btn btn--small btn--ghost" ' +
            'data-analysis-key="' + esc(key) + '" data-analysis-accepted="true">' +
            '恢复</button>' +
        '</div>' +
      '</li>';
    }).join('');
    return '<h3>已否定的结论</h3><ul class="profile__findings">' + rows + '</ul>';
  }

  function renderSettings(profile) {
    if (!Settings || typeof Settings.renderSettings !== 'function') return '';
    return '<section class="panel profile__settings">' +
      Settings.renderSettings(profile) +
      '</section>';
  }

  function renderProfile(profile, analysis) {
    const data = profile && typeof profile === 'object' ? profile : {};
    const result = analysis && typeof analysis === 'object' ? analysis : {};
    const name = text(data.name) || '跑者';

    return [
      '<div class="profile">',
      '<section class="panel">',
      '<div class="panel__head">',
      '<h1>我的</h1>',
      '<p>' + esc(name) + ' 的训练目标、画像和连接。</p>',
      '</div>',
      '<div class="panel__body">',
      '<div class="profile__answers">',
      answer('训练目标', goalText(data)),
      answer('想提高', improveText(data)),
      answer('当前水平', levelText(data)),
      answer('训练方法', TRAINING_METHOD_LABELS[trainingMethod(data)]),
      '</div>',
      '</div>',
      '</section>',
      renderTrainingMethod(data),
      '<section class="panel">',
      '<div class="panel__head">',
      '<h2>画像分析</h2>',
      '<p>根据最近训练自动生成，附证据和置信度。</p>',
      '</div>',
      '<div class="panel__body profile__analysis">',
      '<h3>强项</h3>',
      renderFindings(result.strengths, '还没有足够数据判断强项。'),
      '<h3>待提高</h3>',
      renderFindings(result.weaknesses, '暂时没有明显短板。'),
      renderOverrides(result.overrides),
      '</div>',
      '</section>',
      renderSettings(data),
      '</div>',
    ].join('');
  }

  return {
    renderProfile: renderProfile,
    TRAINING_METHOD_LABELS: TRAINING_METHOD_LABELS,
  };
});

(function () {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  const API = window.BoxGridAPI;
  const Profile = window.BoxGridProfile;

  const state = {
    profile: null,
    analysis: null,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function setStatus(message, kind) {
    const node = el('profile-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function setSettingsStatus(message, kind) {
    const node = el('settings-conn-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function setMethodStatus(message, kind) {
    const node = el('profile-method-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function render() {
    const host = el('profile');
    if (!host) return;
    host.innerHTML = Profile.renderProfile(state.profile || {}, state.analysis);
  }

  async function load() {
    setStatus('正在加载…');
    try {
      const payload = await API.getProfile();
      if (payload && payload.needs_onboarding) {
        window.location.href = '/onboarding';
        return;
      }
      state.profile = (payload && payload.profile) || {};
      try {
        state.analysis = await API.getProfileAnalysis();
      } catch (error) {
        state.analysis = null;
      }
      render();
      setStatus('');
    } catch (error) {
      setStatus(error.message || '加载失败，请重试。', 'error');
    }
  }

  async function exportData() {
    setSettingsStatus('正在打包数据…');
    try {
      const data = await API.exportData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'boxgrid-export.json';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setSettingsStatus('已导出 boxgrid-export.json。', 'ok');
    } catch (error) {
      setSettingsStatus(error.message, 'error');
    }
  }

  async function deleteAccount() {
    if (!window.confirm('确定删除账号？活动、鞋、档案和连接都会移除，不可恢复。')) return;
    setSettingsStatus('正在删除…');
    try {
      await API.deleteAccount();
      window.location.href = '/login';
    } catch (error) {
      setSettingsStatus(error.message, 'error');
    }
  }

  let methodSaving = false;

  function setMethodControlsDisabled(disabled) {
    ['profile-training-method', 'profile-save-method'].forEach(function (id) {
      const node = el(id);
      if (node) node.disabled = disabled;
    });
  }

  async function saveTrainingMethod() {
    if (methodSaving) return;
    const select = el('profile-training-method');
    const method = select ? select.value : '';
    if (method !== 'balanced' && method !== 'hansons') {
      setMethodStatus('请选择训练方法。', 'error');
      return;
    }
    methodSaving = true;
    setMethodControlsDisabled(true);
    setMethodStatus('正在保存…');
    try {
      const payload = await API.saveProfile({ training_method: method });
      state.profile = (payload && payload.profile) ||
        Object.assign({}, state.profile || {}, { training_method: method });
      const tokenInput = el('settings-token');
      const regionInput = el('settings-garmin-region');
      const tokenDraft = tokenInput ? tokenInput.value : null;
      const regionDraft = regionInput ? regionInput.value : null;
      render();
      const nextToken = el('settings-token');
      const nextRegion = el('settings-garmin-region');
      if (nextToken && tokenDraft !== null) nextToken.value = tokenDraft;
      if (nextRegion && regionDraft !== null) nextRegion.value = regionDraft;
      const labels = (Profile && Profile.TRAINING_METHOD_LABELS) || {};
      const label = labels[method] || method;
      setMethodStatus('训练方法已更新为「' + label + '」。', 'ok');
    } catch (error) {
      setMethodStatus(error.message || '保存失败，请重试。', 'error');
    } finally {
      methodSaving = false;
      setMethodControlsDisabled(false);
    }
  }

  async function saveGarminToken() {
    const input = el('settings-token');
    const token = input ? input.value.trim() : '';
    const region = el('settings-garmin-region');
    const regionValue = region ? region.value : '';
    if (!token) {
      setSettingsStatus('先粘贴 garmin_tokens.json 的内容。', 'error');
      return;
    }
    if (regionValue !== 'cn' && regionValue !== 'global') {
      setSettingsStatus('请选择 Garmin 账号区域（中国大陆或国际区）。', 'error');
      return;
    }
    setSettingsStatus('正在保存…');
    try {
      await API.saveGarminToken(token, regionValue === 'cn');
      const liveInput = el('settings-token');
      if (liveInput && liveInput.value.trim() === token) liveInput.value = '';
      setSettingsStatus('Garmin 连接已保存。', 'ok');
    } catch (error) {
      setSettingsStatus(error.message, 'error');
    }
  }

  async function disconnectGarmin() {
    if (!window.confirm('断开 Garmin？现有活动和鞋不会删除。')) return;
    setSettingsStatus('正在断开…');
    try {
      await API.deleteGarmin();
      setSettingsStatus('已断开 Garmin。', 'ok');
    } catch (error) {
      setSettingsStatus(error.message, 'error');
    }
  }

  async function logout() {
    try {
      await API.logout();
    } finally {
      window.location.href = '/login';
    }
  }

  async function overrideFinding(key, accepted) {
    setStatus('正在保存画像结论…');
    try {
      const analysis = await API.patchProfileAnalysis(key, accepted);
      state.analysis = analysis || null;
      render();
      setStatus(accepted ? '已恢复该结论。' : '已否定该结论。', 'ok');
    } catch (error) {
      setStatus(error.message || '保存失败，请重试。', 'error');
    }
  }

  function bind() {
    const host = el('profile');
    if (host) {
      host.addEventListener('click', function (event) {
        const analysisButton = event.target.closest('[data-analysis-key]');
        if (analysisButton) {
          overrideFinding(
            analysisButton.dataset.analysisKey,
            analysisButton.dataset.analysisAccepted === 'true'
          );
          return;
        }
        if (event.target.closest('#settings-export')) {
          exportData();
          return;
        }
        if (event.target.closest('#settings-delete')) {
          deleteAccount();
          return;
        }
        if (event.target.closest('#profile-save-method')) {
          saveTrainingMethod();
          return;
        }
        if (event.target.closest('#settings-save-token')) {
          saveGarminToken();
          return;
        }
        if (event.target.closest('#settings-remove-token')) {
          disconnectGarmin();
        }
      });
    }

    const logoutButton = el('logout');
    if (logoutButton) logoutButton.addEventListener('click', logout);

    if (window.BoxGridNav) window.BoxGridNav.mount('/profile');
  }

  async function boot() {
    try {
      await API.getMe();
    } catch (error) {
      window.location.href = '/login';
      return;
    }
    await load();
  }

  function init() {
    if (!el('profile')) return;
    bind();
    boot();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
