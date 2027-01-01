(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    root.BoxGridShoes = api;
    api.boot();
  }
})(typeof self !== 'undefined' ? self : this, function (root) {
  'use strict';

  const API = root.BoxGridAPI;
  const View = root.BoxGridView;
  const Matrix = root.BoxGridMatrix;
  const Adapter = root.BoxGridShoeAdapter;
  const Settings = root.BoxGridSettings;

  const state = {
    data: null,
    matrix: null,
    matrixRole: 'DAILY',
    role: 'RACE',
    user: null,
    matchResult: null,
  };
  let searchSequence = 0;

  function el(id) {
    return document.getElementById(id);
  }

  function setStatus(text, kind) {
    const node = el('status');
    node.textContent = text;
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function matchQuery(input) {
    const query = {};
    ['brand', 'name', 'generation', 'variant'].forEach(function (key) {
      const value = String(input && input[key] != null ? input[key] : '').trim();
      if (value) query[key] = value;
    });
    return query;
  }

  function shoeEditFields(current, values) {
    const fields = {};
    const nickname = String(values && values.nickname != null ? values.nickname : '').trim();
    const life = Number(values && values.life_km);
    if (nickname && nickname !== current.nickname) fields.nickname = nickname;
    if (Number.isFinite(life) && life > 0 && life !== Number(current.life_km)) {
      fields.life_km = life;
    }
    return fields;
  }

  function selectedCandidateId(result, value) {
    if (!value || !result || !Array.isArray(result.candidates)) return null;
    const found = result.candidates.find(function (candidate) {
      return candidate && (candidate.id === value || (candidate.spec && candidate.spec.id === value));
    });
    return found ? (found.id || (found.spec && found.spec.id) || null) : null;
  }

  function readMatchForm() {
    function value(id) {
      const node = el(id);
      return node ? node.value : '';
    }
    return matchQuery({
      brand: value('shoe-brand'),
      name: value('shoe-name'),
      generation: value('shoe-generation'),
      variant: value('shoe-variant'),
    });
  }

  function captureMatrixFocus(container, activeElement) {
    if (!container || !activeElement || !container.contains(activeElement)) return null;
    const tab = activeElement.closest('[role="tab"]');
    if (tab) return { type: 'tab', id: tab.id };
    const panel = activeElement.closest('[role="tabpanel"]');
    if (panel) return { type: 'panel', id: panel.id };
    return null;
  }

  function restoreMatrixFocus(container, focus) {
    if (!container || !focus) return false;
    let target = null;
    if (focus.type === 'tab') {
      const tab = container.querySelector('[id="' + focus.id + '"]');
      if (tab && tab.getAttribute('role') === 'tab') target = tab;
    } else if (focus.type === 'panel') {
      const panel = container.querySelector('[id="' + focus.id + '"]');
      if (panel && panel.getAttribute('role') === 'tabpanel' && !panel.hidden) target = panel;
    }
    if (!target) target = container.querySelector('[role="tab"][aria-selected="true"]');
    if (!target) return false;
    target.focus({ preventScroll: true });
    return true;
  }

  function render() {
    if (!state.data) return;

    state.engineShoes = Adapter.toEngineShoes(
      state.data.shoes,
      window.Seed ? window.Seed.shoes : []
    );
    state.matrix = Matrix.buildMatrix(state.engineShoes, state.data.profile);
    const matrixContainer = el('matrix');
    const matrixFocus = captureMatrixFocus(matrixContainer, document.activeElement);
    matrixContainer.innerHTML = View.renderMatrix(state.matrix, state.matrixRole);
    restoreMatrixFocus(matrixContainer, matrixFocus);
    el('shoes').innerHTML = View.renderShoes(state.engineShoes);
    el('unassigned').innerHTML = View.renderUnassigned(state.data.unassigned, state.data.shoes);

    el('last-sync').textContent = state.data.last_sync
      ? '上次同步：' + state.data.last_sync.replace('T', ' ').slice(0, 19)
      : '还没有同步记录。';

    renderRecommendation();
  }

  function selectMatrixRole(roleKey, focus) {
    const container = el('matrix');
    const tabs = Array.from(container.querySelectorAll('[role="tab"]'));
    const selected = tabs.find(function (tab) { return tab.dataset.role === roleKey; });
    if (!selected) return;
    state.matrixRole = roleKey;
    tabs.forEach(function (tab) {
      const active = tab === selected;
      tab.classList.toggle('is-active', active);
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
      tab.tabIndex = active ? 0 : -1;
      const panel = el('matrix-panel-' + tab.dataset.role);
      if (panel) {
        panel.hidden = !active;
        if (active) panel.setAttribute('tabindex', '0');
        else panel.removeAttribute('tabindex');
      }
    });
    selected.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (focus) selected.focus();
  }

  function renderRecommendation() {
    if (!state.data) return;
    try {
      const result = Matrix.recommendForSession(state.role, state.engineShoes, state.data.profile);
      el('recommendation').innerHTML = View.renderRecommendation(result);
    } catch (error) {
      el('recommendation').innerHTML = '<p class="muted">这个训练类型暂时算不出来。</p>';
    }
  }

  async function load() {
    setStatus('正在加载…');
    try {
      state.data = await API.getBootstrap();
      render();
      setStatus('已加载 ' + state.data.activities.length + ' 次跑步、' + state.data.shoes.length + ' 双鞋。', 'ok');
    } catch (error) {
      setStatus(error.message, 'error');
    }
  }

  async function syncGarmin() {
    const button = el('sync');
    button.disabled = true;
    setStatus('正在同步 Garmin…（首次会拉最近 90 天）');
    try {
      const result = await API.syncGarmin();
      const errors = result.errors && result.errors.length ? '，' + result.errors.length + ' 条明细失败' : '';
      setStatus('同步完成：' + result.activities + ' 次跑步，' + result.gear + ' 件装备' + errors + '。', 'ok');
      await load();
    } catch (error) {
      setStatus(error.message, 'error');
    } finally {
      button.disabled = false;
    }
  }

  async function assign(activityId, shoeId) {
    setStatus('正在归属…');
    try {
      await API.assign(activityId, shoeId);
      await load();
    } catch (error) {
      setStatus(error.message, 'error');
    }
  }

  async function searchModel() {
    const requestId = ++searchSequence;
    const query = readMatchForm();
    if (!query.name) {
      setStatus('请输入系列名称。', 'error');
      return;
    }
    setStatus('正在查找鞋款…');
    try {
      const result = await API.matchShoeModel(query);
      if (requestId !== searchSequence) return;
      state.matchResult = result;
      el('shoe-match-result').innerHTML = View.renderShoeMatch(result);
      if (result.status === 'matched') {
        setStatus('匹配到正式型号：' + result.model.spec.name + '。', 'ok');
      } else if (result.status === 'ambiguous') {
        setStatus('找到多个版本，请选择后再添加。');
      } else {
        setStatus('未找到精确型号，请检查代际或版本。', 'error');
      }
    } catch (error) {
      if (requestId !== searchSequence) return;
      setStatus(error.message, 'error');
    }
  }

  async function addShoe(modelId, button) {
    if (!modelId) {
      setStatus('先选择一个鞋款版本。', 'error');
      return;
    }
    if (button) button.disabled = true;
    setStatus('正在添加到鞋柜…');
    try {
      const result = await API.createShoe({ model_id: modelId });
      const shoe = result && result.shoe;
      setStatus('已添加到鞋柜：' + (shoe && shoe.nickname ? shoe.nickname : modelId) + '。', 'ok');
      if (button) button.textContent = '已添加';
      await load();
    } catch (error) {
      if (button) button.disabled = false;
      setStatus(error.message, 'error');
    }
  }

  async function patchShoe(shoeId, fields) {
    setStatus('正在保存鞋…');
    try {
      await API.patchShoe(shoeId, fields);
      await load();
    } catch (error) {
      setStatus(error.message, 'error');
    }
  }

  function setSettingsStatus(text, kind) {
    const node = el('settings-conn-status');
    if (!node) return;
    node.textContent = text;
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function openSettings() {
    const panel = el('settings-panel');
    if (!panel || !Settings) return;
    panel.innerHTML = Settings.renderSettings(state.data ? state.data.profile : {});
    panel.hidden = false;
  }

  function closeSettings() {
    const panel = el('settings-panel');
    if (panel) panel.hidden = true;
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
      if (input) input.value = '';
      setSettingsStatus('Garmin 连接已保存，可以点顶部“同步 Garmin”。', 'ok');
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

  function bindSettings() {
    const panel = el('settings-panel');
    if (!panel) return;
    panel.addEventListener('click', function (event) {
      if (event.target.closest('#settings-close')) {
        closeSettings();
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
      if (event.target.closest('#settings-save-token')) {
        saveGarminToken();
        return;
      }
      if (event.target.closest('#settings-remove-token')) {
        disconnectGarmin();
      }
    });
  }

  function bindEvents() {
    el('sync').addEventListener('click', syncGarmin);
    const matchForm = el('shoe-match-form');
    if (matchForm) {
      matchForm.addEventListener('submit', function (event) {
        event.preventDefault();
        searchModel();
      });
    }
    const matchResult = el('shoe-match-result');
    if (matchResult) {
      matchResult.addEventListener('click', function (event) {
        const direct = event.target.closest('.js-add-model');
        if (direct) {
          addShoe(direct.dataset.model, direct);
          return;
        }
        if (event.target.closest('.js-add-candidate')) {
          const checked = matchResult.querySelector('input[name="shoe-candidate"]:checked');
          addShoe(
            selectedCandidateId(state.matchResult, checked ? checked.value : ''),
            event.target.closest('.js-add-candidate')
          );
        }
      });
    }
    el('settings').addEventListener('click', openSettings);
    el('logout').addEventListener('click', logout);
    bindSettings();
    if (root.BoxGridNav) root.BoxGridNav.mount('/shoes');

    el('matrix').addEventListener('click', function (event) {
      const button = event.target.closest('[role="tab"]');
      if (button) selectMatrixRole(button.dataset.role, false);
    });

    el('matrix').addEventListener('keydown', function (event) {
      const button = event.target.closest('[role="tab"]');
      if (!button) return;
      const tabs = Array.from(el('matrix').querySelectorAll('[role="tab"]'));
      const index = tabs.indexOf(button);
      let nextIndex = null;
      if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length;
      else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length;
      else if (event.key === 'Home') nextIndex = 0;
      else if (event.key === 'End') nextIndex = tabs.length - 1;
      if (nextIndex === null) return;
      event.preventDefault();
      selectMatrixRole(tabs[nextIndex].dataset.role, true);
    });

    el('role-tabs').addEventListener('click', function (event) {
      const button = event.target.closest('[data-role]');
      if (!button) return;
      state.role = button.dataset.role;
      Array.from(el('role-tabs').querySelectorAll('[data-role]')).forEach(function (node) {
        node.classList.toggle('is-active', node === button);
      });
      renderRecommendation();
    });

    el('unassigned').addEventListener('click', function (event) {
      const button = event.target.closest('.js-assign');
      if (!button) return;
      const item = button.closest('[data-activity]');
      const select = item && item.querySelector('.unassigned__select');
      if (!item || !select || !select.value) return;
      assign(item.dataset.activity, select.value);
    });

    el('shoes').addEventListener('click', function (event) {
      const item = event.target.closest('[data-shoe]');
      if (!item) return;

      if (event.target.closest('.js-save-shoe')) {
        const input = item.querySelector('.js-life');
        const nicknameInput = item.querySelector('.js-nickname');
        if (input && input.validity && input.validity.badInput) {
          setStatus('寿命要填一个正数。', 'error');
          return;
        }
        const rawLife = input ? String(input.value).trim() : '';
        const currentRawLife = item.dataset.life == null ? '' : String(item.dataset.life).trim();
        const currentLife = Number(currentRawLife);
        const currentLifeKnown = currentRawLife !== '' && Number.isFinite(currentLife) && currentLife > 0;
        let value = null;
        if (!rawLife) {
          if (currentLifeKnown) {
            setStatus('寿命要填一个正数。', 'error');
            return;
          }
        } else {
          value = Number(rawLife);
          if (!Number.isFinite(value) || value <= 0) {
            setStatus('寿命要填一个正数。', 'error');
            return;
          }
        }
        const nickname = nicknameInput ? nicknameInput.value.trim() : '';
        if (!nickname) {
          setStatus('昵称不能为空。', 'error');
          return;
        }
        const fields = shoeEditFields(
          { nickname: item.dataset.nickname || '', life_km: currentLifeKnown ? currentLife : null },
          { nickname: nickname, life_km: value }
        );
        if (!Object.keys(fields).length) {
          setStatus('没有修改。');
          return;
        }
        patchShoe(item.dataset.shoe, fields);
        return;
      }

      if (event.target.closest('.js-retire-shoe')) {
        const next = item.dataset.status === 'retired' ? 'active' : 'retired';
        patchShoe(item.dataset.shoe, { status: next });
      }
    });
  }

  async function boot() {
    bindEvents();
    try {
      const me = await API.getMe();
      state.user = me.user;
    } catch (error) {
      window.location.href = '/login';
      return;
    }
    await load();
  }

  return {
    boot: boot,
    captureMatrixFocus: captureMatrixFocus,
    restoreMatrixFocus: restoreMatrixFocus,
    matchQuery: matchQuery,
    shoeEditFields: shoeEditFields,
    selectedCandidateId: selectedCandidateId,
  };
});
