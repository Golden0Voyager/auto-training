(function () {
  'use strict';

  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  const API = window.BoxGridAPI;
  const View = window.BoxGridView;
  const Matrix = window.BoxGridMatrix;
  const Adapter = window.BoxGridShoeAdapter;

  const state = {
    profile: null,
    payload: null,
    shoes: [],
    engineShoes: [],
    recommendation: { picks: [], excluded: [] },
    busy: false,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function setStatus(message, kind) {
    const node = el('today-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function seedCatalog() {
    return (window.Seed && window.Seed.shoes) || [];
  }

  function recommendationFor(payload) {
    if (!payload || !payload.session) return { picks: [], excluded: [] };
    try {
      return Matrix.recommendForPlan(payload.session, state.engineShoes, state.profile) ||
        { picks: [], excluded: [] };
    } catch (error) {
      return { picks: [], excluded: [] };
    }
  }

  function render() {
    const host = el('today');
    if (!host) return;
    state.recommendation = recommendationFor(state.payload);
    host.innerHTML = View.renderToday(
      state.payload || { mode: 'no_plan' },
      state.recommendation,
      {
        shoes: state.shoes,
        selectedShoeId: currentShoeId(),
      }
    );
  }

  function currentSessionId() {
    const session = state.payload && state.payload.session;
    return session && session.id ? session.id : null;
  }

  function currentShoeId() {
    const choice = state.payload && state.payload.choice;
    if (choice && choice.shoe_id) return choice.shoe_id;
    const top = state.recommendation.picks && state.recommendation.picks[0];
    return top && top.shoe ? top.shoe.id : null;
  }

  function activeShoes(shoes) {
    return (shoes || []).filter(function (shoe) {
      return shoe && !shoe.retired && (!shoe.status || shoe.status === 'active');
    });
  }

  async function load() {
    setStatus('正在加载…');
    try {
      const payload = await API.getToday();
      const bootstrap = await API.getBootstrap();
      state.payload = payload;
      state.profile = (bootstrap && bootstrap.profile) || state.profile || {};
      state.shoes = activeShoes((bootstrap && bootstrap.shoes) || []);
      state.engineShoes = Adapter.toEngineShoes(
        state.shoes,
        seedCatalog()
      );
      render();
      setStatus('');
    } catch (error) {
      setStatus(error.message || '加载失败，请重试。', 'error');
    }
  }

  async function choose(choice) {
    if (state.busy) return;
    state.busy = true;
    setStatus('正在记录…');
    try {
      await API.postTodayChoice(
        choice,
        currentSessionId(),
        null
      );
      await load();
      const messages = {
        planned: '已记录：按计划。',
        easy: '已记录：改轻松跑。',
        rest: '已记录：今天休息。',
      };
      setStatus(messages[choice] || '已记录。', 'ok');
    } catch (error) {
      setStatus(error.message || '记录失败，请重试。', 'error');
    } finally {
      state.busy = false;
    }
  }

  async function chooseShoe(shoeId) {
    if (state.busy) return;
    state.busy = true;
    setStatus('正在记录鞋…');
    try {
      const choice = (state.payload && state.payload.choice &&
        state.payload.choice.choice) || 'planned';
      await API.postTodayChoice(choice, currentSessionId(), shoeId || null);
      await load();
      setStatus('已更新今天的鞋。', 'ok');
    } catch (error) {
      setStatus(error.message || '记录失败，请重试。', 'error');
    } finally {
      state.busy = false;
    }
  }

  async function generate() {
    if (state.busy) return;
    state.busy = true;
    setStatus('正在生成今天…');
    try {
      state.payload = await API.generateToday();
      render();
      setStatus('已生成今天的建议。', 'ok');
    } catch (error) {
      setStatus(error.message || '生成失败，请重试。', 'error');
    } finally {
      state.busy = false;
    }
  }

  async function classify(activityId, runType) {
    if (!activityId || !runType) return;
    setStatus('正在保存课型…');
    try {
      const result = await API.classifyActivity(activityId, runType);
      const items = (state.payload && state.payload.recent_activities) || [];
      const target = items.find(function (item) {
        return String(item.id) === String(activityId);
      });
      if (target) {
        target.classification = (result && result.classification) || null;
      }
      render();
      setStatus('课型已更新。', 'ok');
    } catch (error) {
      setStatus(error.message || '课型保存失败。', 'error');
    }
  }

  async function logout() {
    try {
      await API.logout();
    } finally {
      window.location.href = '/login';
    }
  }

  async function boot() {
    try {
      await API.getMe();
    } catch (error) {
      window.location.href = '/login';
      return;
    }

    try {
      const profile = await API.getProfile();
      state.profile = (profile && profile.profile) || {};
      if (profile && profile.needs_onboarding) {
        window.location.href = '/onboarding';
        return;
      }
    } catch (error) {
      setStatus(error.message || '加载失败，请重试。', 'error');
      return;
    }

    await load();
  }

  function bind() {
    const host = el('today');
    if (host) {
      host.addEventListener('click', function (event) {
        if (event.target.closest('.js-generate-today')) {
          generate();
          return;
        }
        const button = event.target.closest('[data-choice]');
        if (button) choose(button.dataset.choice);
      });

      host.addEventListener('change', function (event) {
        const shoeSelect = event.target.closest('.js-shoe-pick');
        if (shoeSelect) {
          chooseShoe(shoeSelect.value);
          return;
        }
        const select = event.target.closest('.js-run-type');
        if (!select) return;
        const item = select.closest('[data-activity]');
        const activityId = item ? item.dataset.activity : select.dataset.activity;
        classify(activityId, select.value);
      });
    }

    const logoutButton = el('logout');
    if (logoutButton) logoutButton.addEventListener('click', logout);

    if (window.BoxGridNav) window.BoxGridNav.mount('/today');
  }

  function init() {
    if (!el('today')) return;
    bind();
    boot();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
