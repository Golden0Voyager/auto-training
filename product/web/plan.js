(function () {
  'use strict';

  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  const API = window.BoxGridAPI;
  const View = window.BoxGridPlanView;

  const state = {
    plan: null,
    plans: [],
    currentPlanId: null,
    check: null,
    checkError: false,
    draft: null,
    uploadId: null,
    activateId: null,
    pendingActivation: false,
    busy: false,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function setStatus(message, kind) {
    const node = el('plan-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function setUploadStatus(message, kind) {
    const node = el('upload-result');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function renderPlan() {
    const host = el('plan-current');
    if (host) {
      host.innerHTML = View.renderWeek(state.plan, {
        pendingActivation: state.pendingActivation,
      });
    }

    const checkHost = el('plan-check');
    if (checkHost) {
      if (state.check) {
        checkHost.innerHTML = View.renderCheck(state.check);
      } else if (state.checkError && state.plan) {
        checkHost.innerHTML = '<p class="muted">本周检查暂不可用。</p>';
      } else {
        checkHost.innerHTML = '';
      }
    }

    const copy = el('copy-plan');
    if (copy) copy.hidden = !(state.plan && state.plan.read_only);
    const activate = el('activate-plan');
    if (activate) activate.hidden = !state.activateId;

    const listHost = el('plan-list');
    if (listHost) {
      listHost.innerHTML = View.renderPlanList(
        state.plans,
        state.currentPlanId
      );
    }
  }

  async function loadPlans() {
    try {
      const payload = await API.getPlans();
      state.plans = payload && Array.isArray(payload.plans)
        ? payload.plans
        : [];
    } catch (error) {
      state.plans = [];
    }
    renderPlan();
  }

  async function loadCheck() {
    state.check = null;
    state.checkError = false;
    if (!state.plan || !state.plan.id) return;
    try {
      const payload = await API.getPlanCheck(state.plan.id);
      state.check = payload && payload.check ? payload.check : null;
    } catch (error) {
      state.check = null;
      state.checkError = true;
    }
  }

  async function load() {
    setStatus('正在加载…');
    try {
      const payload = await API.getActivePlan();
      state.plan = payload && payload.plan ? payload.plan : null;
      state.currentPlanId = state.plan ? state.plan.id : null;
      state.activateId = null;
      state.pendingActivation = false;
      await loadCheck();
      renderPlan();
      await loadPlans();
      setStatus(
        state.plan ? '' : '还没有计划。可以同步 Garmin，或上传一份计划。',
        state.plan ? '' : 'muted'
      );
    } catch (error) {
      renderPlan();
      setStatus(error.message || '加载失败，请重试。', 'error');
    }
  }

  function showUploadPrompt() {
    const panel = el('upload-panel');
    if (panel && typeof panel.scrollIntoView === 'function') {
      panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  async function syncGarmin() {
    if (state.busy) return;
    state.busy = true;
    const button = el('sync-garmin');
    if (button) button.disabled = true;
    setStatus('正在同步 Garmin 计划…');
    try {
      const result = (await API.syncGarminPlans()) || {};
      const errors = Array.isArray(result.errors) ? result.errors : [];
      const summary =
        '同步完成：' + (result.sessions || 0) + ' 节课（跑步 ' +
        (result.running_sessions || 0) + '，力量 ' +
        (result.strength_sessions || 0) + '）。';
      const errorText = errors.length ? ' 错误：' + errors.join('；') : '';
      if ((result.running_sessions || 0) === 0) {
        await load();
        showUploadPrompt();
        setStatus(
          summary + ' 没有发现跑步课，请上传你的训练计划。' + errorText,
          'warn'
        );
      } else {
        state.activateId = null;
        await load();
        setStatus(summary + errorText, errors.length ? 'warn' : 'ok');
      }
    } catch (error) {
      setStatus(error.message || '同步失败，请重试。', 'error');
    } finally {
      state.busy = false;
      if (button) button.disabled = false;
    }
  }

  async function copyPlan() {
    if (state.busy || !state.plan || !state.plan.id) return;
    state.busy = true;
    setStatus('正在复制计划…');
    try {
      const payload = await API.copyPlan(state.plan.id);
      const copied = payload && payload.plan ? payload.plan : null;
      if (!copied || !copied.id) {
        state.activateId = null;
        state.pendingActivation = false;
        renderPlan();
        setStatus('复制失败，请重试。', 'error');
        return;
      }
      state.plan = copied;
      state.activateId = copied.id;
      state.pendingActivation = true;
      await loadCheck();
      renderPlan();
      await loadPlans();
      setStatus('已复制成可编辑副本，还没有激活。点「激活此计划」后才会生效。', 'ok');
    } catch (error) {
      setStatus(error.message || '复制失败，请重试。', 'error');
    } finally {
      state.busy = false;
    }
  }

  async function activatePlan(planId) {
    const target = planId || state.activateId;
    if (state.busy || !target) return;
    state.busy = true;
    setStatus('正在激活计划…');
    try {
      await API.activatePlan(target);
      state.activateId = null;
      state.pendingActivation = false;
      await load();
      setStatus('已激活该计划。', 'ok');
    } catch (error) {
      setStatus(error.message || '激活失败，请重试。', 'error');
    } finally {
      state.busy = false;
    }
  }

  function chosenFile() {
    const input = el('plan-file');
    return input && input.files && input.files[0] ? input.files[0] : null;
  }

  function consentChecked() {
    const checkbox = el('upload-consent');
    return !!(checkbox && checkbox.checked);
  }

  function updateUploadButton() {
    const button = el('upload-plan');
    if (button) {
      button.disabled = state.busy || !chosenFile() || !consentChecked();
    }
  }

  async function uploadPlan() {
    if (state.busy) return;
    const file = chosenFile();
    if (!file) {
      setUploadStatus('请选择计划文件。', 'error');
      return;
    }
    if (!consentChecked()) {
      setUploadStatus('请先勾选隐私确认，再上传计划。', 'error');
      return;
    }

    state.busy = true;
    updateUploadButton();
    setUploadStatus('正在解析计划，可能需要一点时间…');
    try {
      const result = await API.uploadPlan(file);
      if (result && result.status === 'parsed' && result.draft) {
        state.draft = result.draft;
        state.uploadId = result.upload_id || null;
        showDraft(result.draft);
        setUploadStatus('解析完成。请核对确认表，确认后才会保存。', 'ok');
      } else {
        state.draft = null;
        state.uploadId = null;
        hideDraft();
        const message = (result && result.error) || '解析失败，请手动录入计划。';
        const manual = !!(result && result.manual_entry_required);
        setUploadStatus(
          message + (manual ? ' 可以点「手动填表」继续。' : ''),
          'error'
        );
        if (manual) showUploadPrompt();
      }
    } catch (error) {
      setUploadStatus(error.message || '上传失败，请重试。', 'error');
    } finally {
      state.busy = false;
      updateUploadButton();
    }
  }

  function hideDraft() {
    const host = el('plan-draft');
    if (host) {
      host.hidden = true;
      host.innerHTML = '';
    }
    state.draft = null;
    state.uploadId = null;
  }

  function showDraft(draft) {
    const host = el('plan-draft');
    if (!host) return;
    host.hidden = false;
    host.innerHTML =
      '<section class="panel plan-draft-panel">' +
        '<div class="panel__head">' +
          '<h2>确认计划</h2>' +
          '<p>确认前不会生效。点「添加一节课」补行，不确定的字段留空。</p>' +
        '</div>' +
        '<div class="panel__body plan-draft">' +
          View.renderDraft(draft) +
          '<div class="plan-draft__actions">' +
            '<button type="button" class="btn" data-confirm-draft>确认计划</button>' +
            '<button type="button" class="btn btn--ghost" data-cancel-draft>取消</button>' +
          '</div>' +
        '</div>' +
      '</section>';
    if (typeof host.scrollIntoView === 'function') {
      host.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function openManualDraft() {
    state.uploadId = null;
    state.draft = {
      plan_name: '',
      start_date: '',
      race_date: '',
      current_week: '',
      weeks: [{ week_index: 1, sessions: [] }],
    };
    showDraft(state.draft);
    setStatus(
      '手动填表：没有日期的课程需要填写开始日期或当前周，再确认。',
      'muted'
    );
    setUploadStatus('手动填表不会上传文件。', 'muted');
  }

  async function confirmDraft() {
    if (state.busy) return;
    const host = el('plan-draft');
    const draft = View.readDraftFromTable(host);
    if (!draft) {
      setStatus('请至少填写一节课，并检查周次、课型和日期。', 'error');
      setUploadStatus('请至少填写一节课，并检查周次、课型和日期。', 'error');
      return;
    }

    state.busy = true;
    setStatus('正在保存计划…');
    try {
      const payload = await API.confirmPlan(draft, state.uploadId);
      if (payload && payload.plan) state.plan = payload.plan;
      state.activateId = null;
      state.pendingActivation = false;
      state.uploadId = null;
      hideDraft();
      await loadCheck();
      renderPlan();
      setStatus('计划已保存并生效。', 'ok');
      setUploadStatus('计划已保存。', 'ok');
      const fileInput = el('plan-file');
      if (fileInput) fileInput.value = '';
      const consent = el('upload-consent');
      if (consent) consent.checked = false;
      updateUploadButton();
    } catch (error) {
      setStatus(error.message || '保存失败，请重试。', 'error');
      setUploadStatus(error.message || '保存失败，请重试。', 'error');
    } finally {
      state.busy = false;
    }
  }

  function cancelDraft() {
    state.draft = null;
    state.uploadId = null;
    hideDraft();
    setStatus('已取消，计划没有变化。', 'muted');
  }

  function bindDraft() {
    const host = el('plan-draft');
    if (!host) return;
    host.addEventListener('click', function (event) {
      if (event.target.closest('[data-add-session]')) {
        const button = event.target.closest('[data-add-session]');
        const week = button.getAttribute('data-week') || '1';
        const section = button.closest('.draft-week');
        const body = section ? section.querySelector('tbody') : null;
        if (body) {
          body.insertAdjacentHTML(
            'beforeend',
            View.renderSessionRow(week, {})
          );
        }
        return;
      }
      if (event.target.closest('[data-remove-session]')) {
        const row = event.target.closest('[data-session]');
        if (row) row.remove();
        return;
      }
      if (event.target.closest('[data-confirm-draft]')) {
        confirmDraft();
        return;
      }
      if (event.target.closest('[data-cancel-draft]')) cancelDraft();
    });
  }

  function toggleEdit(sessionId) {
    const row = document.querySelector(
      '[data-edit-row="' + String(sessionId).replace(/"/g, '\\"') + '"]'
    );
    if (row) row.hidden = !row.hidden;
  }

  function readEditFields(row) {
    const fields = {};
    const date = row.querySelector('[data-edit-field="date"]');
    const type = row.querySelector('[data-edit-field="session_type"]');
    const distance = row.querySelector('[data-edit-field="distance_km"]');
    const notes = row.querySelector('[data-edit-field="notes"]');
    if (date) fields.date = date.value.trim() || null;
    if (type && type.value) fields.session_type = type.value;
    if (distance) {
      fields.distance_km = distance.value.trim() === ''
        ? null
        : Number(distance.value);
    }
    if (notes) fields.notes = notes.value.trim() || null;
    return fields;
  }

  async function saveSession(sessionId) {
    if (state.busy || !state.plan || !state.plan.id) return;
    const row = document.querySelector(
      '[data-edit-row="' + String(sessionId).replace(/"/g, '\\"') + '"]'
    );
    if (!row) return;
    state.busy = true;
    setStatus('正在保存课程…');
    try {
      const payload = await API.updatePlanSession(
        state.plan.id,
        sessionId,
        readEditFields(row)
      );
      const updated = payload && payload.session;
      if (updated && Array.isArray(state.plan.sessions)) {
        state.plan.sessions = state.plan.sessions.map(function (session) {
          return String(session.id) === String(updated.id) ? updated : session;
        });
      }
      await loadCheck();
      renderPlan();
      setStatus('课程已更新。', 'ok');
    } catch (error) {
      setStatus(error.message || '课程保存失败，请重试。', 'error');
    } finally {
      state.busy = false;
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
    const sync = el('sync-garmin');
    if (sync) sync.addEventListener('click', syncGarmin);
    const copy = el('copy-plan');
    if (copy) copy.addEventListener('click', copyPlan);
    const activate = el('activate-plan');
    if (activate) activate.addEventListener('click', function () {
      activatePlan();
    });
    const upload = el('upload-plan');
    if (upload) upload.addEventListener('click', uploadPlan);
    const manual = el('manual-entry');
    if (manual) manual.addEventListener('click', openManualDraft);
    const file = el('plan-file');
    if (file) file.addEventListener('change', updateUploadButton);
    const consent = el('upload-consent');
    if (consent) consent.addEventListener('change', updateUploadButton);
    const logoutButton = el('logout');
    if (logoutButton) logoutButton.addEventListener('click', logout);

    const currentHost = el('plan-current');
    if (currentHost) {
      currentHost.addEventListener('click', function (event) {
        const edit = event.target.closest('[data-edit-session]');
        if (edit) {
          toggleEdit(edit.dataset.editSession);
          return;
        }
        const save = event.target.closest('[data-save-session]');
        if (save) {
          saveSession(save.dataset.saveSession);
          return;
        }
        const cancel = event.target.closest('[data-cancel-edit]');
        if (cancel) toggleEdit(cancel.dataset.cancelEdit);
      });
    }

    const listHost = el('plan-list');
    if (listHost) {
      listHost.addEventListener('click', function (event) {
        const button = event.target.closest('[data-plan-activate]');
        if (button) activatePlan(button.dataset.planActivate);
      });
    }

    bindDraft();
    updateUploadButton();
    if (window.BoxGridNav) window.BoxGridNav.mount('/plan');
  }

  function init() {
    if (!el('plan-current')) return;
    bind();
    boot();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
