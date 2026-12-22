(function () {
  'use strict';

  const API = window.BoxGridAPI;
  const View = window.BoxGridView;
  const Matrix = window.BoxGridMatrix;
  const Adapter = window.BoxGridShoeAdapter;

  const state = {
    data: null,
    matrix: null,
    role: 'RACE',
  };

  function el(id) {
    return document.getElementById(id);
  }

  function setStatus(text, kind) {
    const node = el('status');
    node.textContent = text;
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function render() {
    if (!state.data) return;

    state.engineShoes = Adapter.toEngineShoes(
      state.data.shoes,
      window.Seed ? window.Seed.shoes : []
    );
    state.matrix = Matrix.buildMatrix(state.engineShoes, state.data.profile);
    el('matrix').innerHTML = View.renderMatrix(state.matrix);
    el('shoes').innerHTML = View.renderShoes(state.data.shoes);
    el('unassigned').innerHTML = View.renderUnassigned(state.data.unassigned, state.data.shoes);

    el('last-sync').textContent = state.data.last_sync
      ? '上次同步：' + state.data.last_sync.replace('T', ' ').slice(0, 19)
      : '还没有同步记录。';

    renderRecommendation();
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

  async function patchShoe(shoeId, fields) {
    setStatus('正在保存鞋…');
    try {
      await API.patchShoe(shoeId, fields);
      await load();
    } catch (error) {
      setStatus(error.message, 'error');
    }
  }

  el('sync').addEventListener('click', syncGarmin);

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
      const value = Number(input && input.value);
      if (!Number.isFinite(value) || value <= 0) {
        setStatus('寿命要填一个正数。', 'error');
        return;
      }
      patchShoe(item.dataset.shoe, { life_km: value });
      return;
    }

    if (event.target.closest('.js-retire-shoe')) {
      const next = item.dataset.status === 'retired' ? 'active' : 'retired';
      patchShoe(item.dataset.shoe, { status: next });
    }
  });

  load();
})();
