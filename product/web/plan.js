(function () {
  'use strict';

  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  const API = window.BoxGridAPI;
  const View = window.BoxGridPlanView;

  const state = {
    plan: null,
    plans: [],
    currentPlanId: null,
    selectedWeek: null,
    check: null,
    checkError: false,
    draft: null,
    draftSource: null,
    draftMeta: null,
    draftDirty: false,
    uploadId: null,
    generationKind: null,
    activateId: null,
    pendingActivation: false,
    adjust: {
      strategy: 'conservative',
      preview: null,
      loading: false,
      applying: false,
      dirtyStrategy: false,
    },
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
    if (typeof node.setAttribute === 'function') {
      node.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    }
  }

  function setUploadStatus(message, kind) {
    const node = el('upload-result');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
    if (typeof node.setAttribute === 'function') {
      node.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    }
  }

  function renderPlan() {
    const host = el('plan-current');
    if (host) {
      host.innerHTML = View.renderWeek(state.plan, {
        pendingActivation: state.pendingActivation,
        selectedWeek: state.selectedWeek,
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
    renderAdjustPanel();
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
      if (state.adjust.preview && (!state.plan || state.adjust.preview.plan_id !== state.plan.id)) {
        state.adjust.preview = null;
      }
      state.selectedWeek = null;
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
      renderAdjustPanel();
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
      state.selectedWeek = null;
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
      renderAdjustPanel();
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
      renderAdjustPanel();
    }
  }

  function chosenFile() {
    const input = el('plan-file');
    return input && input.files && input.files[0] ? input.files[0] : null;
  }

  function validatePlanFile(file) {
    if (!file) return '请选择计划文件。';
    const name = String(file.name || '').toLowerCase();
    const extension = name.includes('.') ? name.split('.').pop() : '';
    const mimeTypes = {
      png: ['image/png'],
      jpg: ['image/jpeg'],
      jpeg: ['image/jpeg'],
      webp: ['image/webp'],
      pdf: ['application/pdf'],
    };
    if (!mimeTypes[extension]) return '仅支持 PNG、JPEG、WebP 或 PDF 文件。';
    const mime = String(file.type || '').toLowerCase();
    if (mime && mimeTypes[extension].indexOf(mime) === -1) {
      return '文件类型与扩展名不一致，请重新选择。';
    }
    if (Number(file.size) > 10 * 1024 * 1024) return '文件不能超过 10 MB。';
    return '';
  }

  function consentChecked() {
    const checkbox = el('upload-consent');
    return !!(checkbox && checkbox.checked);
  }

  function updateUploadButton() {
    const button = el('upload-plan');
    if (button) {
      button.disabled = state.busy || !chosenFile() || !consentChecked() ||
        !!validatePlanFile(chosenFile());
    }
  }

  function updateGenerationButtons() {
    const week = el('generate-week');
    const race = el('generate-race');
    if (week) {
      week.disabled = state.busy || state.adjust.loading || state.adjust.applying;
      week.textContent = state.generationKind === 'week' ? '正在生成…' : '生成 7 天';
    }
    if (race) {
      race.disabled = state.busy || state.adjust.loading || state.adjust.applying;
      race.textContent = state.generationKind === 'race' ? '正在生成…' : '生成比赛周期';
    }
  }

  function setAdjustStatus(message, kind) {
    const node = el('adjust-status');
    if (!node) return;
    node.textContent = message || '';
    node.className = 'status' + (kind ? ' status--' + kind : '');
    if (typeof node.setAttribute === 'function') {
      node.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    }
  }

  function renderAdjustPanel() {
    const a = state.adjust;
    const panel = el('plan-adjust-panel');
    if (panel) panel.hidden = !state.plan;

    const busy = a.loading || a.applying || state.busy;
    const previewBtn = el('adjust-preview-btn');
    if (previewBtn) {
      previewBtn.disabled = busy || !state.plan;
      previewBtn.textContent = a.loading ? '正在生成预览…' : '生成微调预览';
    }
    const rc = el('adjust-strategy-conservative');
    if (rc) {
      rc.disabled = busy;
      rc.checked = a.strategy === 'conservative';
    }
    const rk = el('adjust-strategy-catch_up');
    if (rk) {
      rk.disabled = busy;
      rk.checked = a.strategy === 'catch_up';
    }
    const applyBtn = el('adjust-apply-btn');
    if (applyBtn) {
      const count = a.preview && Array.isArray(a.preview.changes) ? a.preview.changes.length : 0;
      applyBtn.hidden = !a.preview;
      applyBtn.disabled = !a.preview || count === 0 || busy || a.dirtyStrategy;
      applyBtn.textContent = a.applying
        ? '正在应用微调…'
        : '确认应用微调（' + count + ' 处变更）';
    }
    const closeBtn = el('adjust-close-btn');
    if (closeBtn) closeBtn.hidden = !a.preview;
    const host = el('plan-adjust-preview');
    if (host) host.innerHTML = a.preview ? View.renderAdjustPreview(a.preview) : '';
    updateGenerationButtons();
  }

  async function previewAdjust() {
    const a = state.adjust;
    if (a.loading || a.applying || state.busy || !state.plan || !state.plan.id) return;
    const planId = state.plan.id;
    const reqStrategy = a.strategy;
    a.loading = true;
    setAdjustStatus('正在生成微调预览…');
    renderAdjustPanel();
    try {
      const payload = await API.previewPlanAdjust(planId, reqStrategy);
      if (!state.plan || state.plan.id !== planId || a.strategy !== reqStrategy) {
        if (a.preview && (!state.plan || a.preview.plan_id !== state.plan.id)) a.preview = null;
        a.dirtyStrategy = true;
        setAdjustStatus('当前计划或模式已变化，已忽略过期的预览响应。');
        return;
      }
      if (payload && payload.strategy && payload.strategy !== reqStrategy) {
        a.dirtyStrategy = true;
      } else {
        a.preview = payload;
        a.dirtyStrategy = false;
        setAdjustStatus('');
      }
    } catch (error) {
      a.dirtyStrategy = true;
      setAdjustStatus(error && error.message ? error.message : '微调预览生成失败，请稍后重试', 'error');
    } finally {
      a.loading = false;
      renderAdjustPanel();
    }
  }

  function setAdjustStrategy(strategy) {
    if (strategy !== 'conservative' && strategy !== 'catch_up') return Promise.resolve();
    if (state.adjust.loading || state.adjust.applying) return Promise.resolve();
    state.adjust.strategy = strategy;
    state.adjust.dirtyStrategy = true;
    return previewAdjust();
  }

  function closeAdjustPreview() {
    if (state.adjust.loading || state.adjust.applying) return;
    state.adjust.preview = null;
    state.adjust.dirtyStrategy = false;
    setAdjustStatus('');
    renderAdjustPanel();
  }

  async function applyAdjust() {
    const a = state.adjust;
    const preview = a.preview;
    if (!preview || a.loading || a.applying || state.busy) return;
    if (!state.plan || preview.plan_id !== state.plan.id) {
      a.preview = null;
      a.dirtyStrategy = true;
      renderAdjustPanel();
      setAdjustStatus('当前显示的计划已变化，请重新生成微调预览。', 'error');
      return;
    }
    if (a.dirtyStrategy || !Array.isArray(preview.changes) || !preview.changes.length) return;
    a.applying = true;
    state.busy = true;
    setAdjustStatus('正在应用微调…');
    renderAdjustPanel();
    try {
      const result = await API.applyPlanAdjust(preview.plan_id, {
        strategy: preview.strategy,
        base_fingerprint: preview.base_fingerprint,
      });
      const count = result && typeof result.applied_count === 'number' ? result.applied_count : 0;
      const copied = result && result.plan_id && result.plan_id !== preview.plan_id;
      a.preview = null;
      a.dirtyStrategy = false;
      if (copied) {
        if (result && result.plan) {
          state.plan = result.plan;
          state.currentPlanId = state.plan.id;
        } else {
          state.currentPlanId = result.plan_id;
        }
        state.selectedWeek = null;
        state.activateId = null;
        renderPlan();
        await loadCheck();
        await loadPlans();
        if (state.checkError) {
          setStatus('已应用 ' + count + ' 处微调；本周检查刷新失败，请稍后刷新页面。', 'warn');
        } else {
          setStatus('已应用 ' + count + ' 处微调（已生成可编辑副本）', 'ok');
        }
      } else {
        if (result && result.plan) {
          state.plan = result.plan;
          if (!state.currentPlanId) state.currentPlanId = state.plan.id;
        }
        await loadCheck();
        renderPlan();
        await loadPlans();
        if (state.checkError) {
          setStatus('已应用 ' + count + ' 处微调；本周检查刷新失败，请稍后刷新页面。', 'warn');
        } else {
          setStatus('已应用 ' + count + ' 处微调', 'ok');
        }
      }
      setAdjustStatus('已应用 ' + count + ' 处微调');
    } catch (error) {
      if (error && error.status === 409) {
        a.preview = null;
        a.dirtyStrategy = true;
        a.applying = false;
        state.busy = false;
        setAdjustStatus('计划课表或完成情况已更新，正在刷新预览…');
        renderAdjustPanel();
        await previewAdjust();
        if (!state.adjust.dirtyStrategy && state.adjust.preview) {
          setAdjustStatus('课表或完成情况已更新，请核对新预览后再次确认。');
        }
      } else {
        setAdjustStatus(error && error.message ? error.message : '微调应用失败，请稍后重试', 'error');
      }
    } finally {
      a.applying = false;
      state.busy = false;
      renderAdjustPanel();
    }
  }

  function confirmDraftReplacement() {
    if (!state.draft || !state.draftDirty) return true;
    return window.confirm('当前草稿有未保存修改，确定用新草稿替换吗？');
  }

  function generateWeek() {
    return generatePlan('week');
  }

  function generateRace() {
    return generatePlan('race');
  }

  async function generatePlan(kind) {
    if (state.busy || !confirmDraftReplacement()) return;
    const isWeek = kind === 'week';
    state.busy = true;
    state.generationKind = kind;
    updateGenerationButtons();
    updateUploadButton();
    setStatus(isWeek ? '正在生成 7 天计划…' : '正在生成比赛周期…');
    try {
      const result = isWeek ? await API.generateWeekPlan() : await API.generateRacePlan();
      if (!result || !result.draft || !Array.isArray(result.draft.weeks)) {
        throw new Error('生成结果不完整，请重试。');
      }
      state.draftSource = isWeek ? 'generated_week' : 'generated_race';
      state.draftMeta = result.meta || null;
      state.uploadId = null;
      showDraft(result.draft);
      setStatus('草稿已生成，请核对后保存并启用。', 'ok');
    } catch (error) {
      setStatus(
        (error.message || '生成失败，请重试。') +
          ' 可在「鞋柜」同步 Garmin，或在「我的」查看画像后重试。',
        'error'
      );
    } finally {
      state.busy = false;
      renderAdjustPanel();
      state.generationKind = null;
      updateGenerationButtons();
      updateUploadButton();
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
    const fileError = validatePlanFile(file);
    if (fileError) {
      setUploadStatus(fileError, 'error');
      updateUploadButton();
      return;
    }
    if (!confirmDraftReplacement()) return;

    state.busy = true;
    updateUploadButton();
    updateGenerationButtons();
    setUploadStatus('正在解析计划，可能需要一点时间…');
    try {
      const result = await API.uploadPlan(file);
      if (result && result.status === 'parsed' && result.draft) {
        state.draftSource = 'upload';
        state.draftMeta = null;
        state.uploadId = result.upload_id || null;
        showDraft(result.draft);
        setUploadStatus('解析完成。请核对确认表，确认后才会保存。', 'ok');
      } else {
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
      renderAdjustPanel();
      updateUploadButton();
      updateGenerationButtons();
    }
  }

  function hideDraft() {
    const host = el('plan-draft');
    if (host) {
      host.hidden = true;
      host.innerHTML = '';
    }
    state.draft = null;
    state.draftSource = null;
    state.draftMeta = null;
    state.draftDirty = false;
    state.uploadId = null;
  }

  function showDraft(draft) {
    const host = el('plan-draft');
    if (!host) return;
    state.draft = draft;
    state.draftDirty = false;
    host.hidden = false;
    host.innerHTML =
      '<section class="panel plan-draft-panel">' +
        '<div class="panel__head">' +
          '<h2 tabindex="-1">确认计划</h2>' +
          '<p>确认前不会生效。点「添加一节课」补行，不确定的字段留空。</p>' +
        '</div>' +
        '<div class="panel__body plan-draft">' +
          '<p class="status draft__error" id="draft-error" role="alert" tabindex="-1" hidden></p>' +
          View.renderGenerationMeta(state.draftMeta) +
          View.renderDraft(draft) +
          '<div class="plan-draft__actions">' +
            '<button type="button" class="btn" data-confirm-draft>保存并启用</button>' +
            '<button type="button" class="btn btn--ghost" data-cancel-draft>取消</button>' +
          '</div>' +
        '</div>' +
      '</section>';
    const heading = host.querySelector('h2');
    if (heading && typeof heading.focus === 'function') heading.focus();
    if (typeof host.scrollIntoView === 'function') {
      host.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function openManualDraft() {
    if (state.busy || !confirmDraftReplacement()) return;
    state.draftSource = 'manual';
    state.draftMeta = null;
    state.uploadId = null;
    const draft = {
      plan_name: '',
      start_date: '',
      race_date: '',
      current_week: '',
      weeks: [{ week_index: 1, sessions: [] }],
    };
    showDraft(draft);
    setStatus(
      '手动填表：没有日期的课程需要填写开始日期或当前周，再确认。',
      'muted'
    );
    setUploadStatus('手动填表不会上传文件。', 'muted');
  }

  function revealDraftError(issue) {
    const host = el('plan-draft');
    if (!host || !issue) return;
    const summary = host.querySelector ? host.querySelector('#draft-error') : null;
    let field = null;
    if (issue.row) {
      const week = issue.row.closest('.draft-week');
      if (week && week.tagName === 'DETAILS') week.open = true;
      field = issue.row.querySelector('[data-field="' + issue.field + '"]');
    } else if (issue.field) {
      field = host.querySelector('[data-draft-field="' + issue.field + '"]');
    }
    if (summary) {
      summary.textContent = issue.message || '';
      summary.hidden = false;
    }
    if (field) {
      field.setAttribute('aria-invalid', 'true');
      if (summary) field.setAttribute('aria-describedby', 'draft-error');
    }
    if (summary && typeof summary.focus === 'function') {
      summary.focus();
    } else if (field && typeof field.focus === 'function') {
      field.focus();
    }
  }

  async function confirmDraft() {
    if (state.busy) return;
    const host = el('plan-draft');
    const issues = [];
    const draft = View.readDraftFromTable(host, issues);
    if (!draft) {
      const message = issues.length
        ? issues[0].message
        : '请至少填写一节课，并检查周次、课型和日期。';
      revealDraftError(issues[0] || { field: '', message: message });
      setStatus(message, 'error');
      setUploadStatus(message, 'error');
      return;
    }

    const source = state.draftSource || (state.uploadId ? 'upload' : 'manual');
    const uploadId = state.uploadId;
    const confirmButton = host ? host.querySelector('[data-confirm-draft]') : null;
    state.busy = true;
    if (confirmButton) confirmButton.disabled = true;
    updateGenerationButtons();
    updateUploadButton();
    setStatus('正在保存计划…');
    try {
      const payload = await API.confirmPlan(draft, uploadId, source);
      if (!payload || !payload.plan) throw new Error('保存结果不完整，请重试。');
      state.plan = payload.plan;
      state.currentPlanId = state.plan.id || null;
      state.selectedWeek = null;
      state.activateId = null;
      state.pendingActivation = false;
      hideDraft();
      await loadCheck();
      await loadPlans();
      renderPlan();
      setStatus('计划已保存并生效。', 'ok');
      setUploadStatus('计划已保存。', 'ok');
      const fileInput = el('plan-file');
      if (fileInput) fileInput.value = '';
      const consent = el('upload-consent');
      if (consent) consent.checked = false;
    } catch (error) {
      setStatus(error.message || '保存失败，请重试。', 'error');
      setUploadStatus(error.message || '保存失败，请重试。', 'error');
    } finally {
      state.busy = false;
      renderAdjustPanel();
      if (confirmButton) confirmButton.disabled = false;
      updateGenerationButtons();
      updateUploadButton();
    }
  }

  function cancelDraft() {
    if (state.busy) return;
    if (state.draftDirty && !window.confirm('草稿有未保存修改，确定取消吗？')) return;
    hideDraft();
    setStatus('已取消，计划没有变化。', 'muted');
  }

  function rowHasContent(row) {
    if (!row || typeof row.querySelectorAll !== 'function') return false;
    return Array.prototype.some.call(
      row.querySelectorAll('input, select'),
      function (field) { return !!String(field.value || '').trim(); }
    );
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
          body.insertAdjacentHTML('beforeend', View.renderSessionRow(week, {}));
          state.draftDirty = true;
        }
        return;
      }
      if (event.target.closest('[data-remove-session]')) {
        const row = event.target.closest('[data-session]');
        if (row && rowHasContent(row) && !window.confirm('删除这节已填写课程？')) return;
        if (row) {
          row.remove();
          state.draftDirty = true;
        }
        return;
      }
      if (event.target.closest('[data-confirm-draft]')) {
        confirmDraft();
        return;
      }
      if (event.target.closest('[data-cancel-draft]')) cancelDraft();
    });
    function markDirty(event) {
      const field = event.target.closest('[data-field], [data-draft-field]');
      if (!field) return;
      state.draftDirty = true;
      field.removeAttribute('aria-invalid');
      field.removeAttribute('aria-describedby');
      const summary = host.querySelector ? host.querySelector('#draft-error') : null;
      if (summary) {
        summary.hidden = true;
        summary.textContent = '';
      }
    }
    host.addEventListener('input', markDirty);
    host.addEventListener('change', markDirty);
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
      renderAdjustPanel();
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
    const week = el('generate-week');
    if (week) week.addEventListener('click', generateWeek);
    const race = el('generate-race');
    if (race) race.addEventListener('click', generateRace);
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
    if (file) file.addEventListener('change', function () {
      const selected = chosenFile();
      const error = selected ? validatePlanFile(selected) : '';
      setUploadStatus(error, error ? 'error' : '');
      updateUploadButton();
    });
    const consent = el('upload-consent');
    if (consent) consent.addEventListener('change', updateUploadButton);
    const logoutButton = el('logout');
    if (logoutButton) logoutButton.addEventListener('click', logout);

    const currentHost = el('plan-current');
    if (currentHost) {
      currentHost.addEventListener('click', function (event) {
        const selected = event.target.closest('[data-select-week]');
        if (selected && !selected.disabled) {
          state.selectedWeek = Number(selected.getAttribute('data-select-week')) || null;
          renderPlan();
          return;
        }
        if (event.target.closest('[data-current-week]')) {
          state.selectedWeek = null;
          renderPlan();
          return;
        }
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

    const adjustPreviewBtn = el('adjust-preview-btn');
    if (adjustPreviewBtn) adjustPreviewBtn.addEventListener('click', function () {
      previewAdjust();
    });
    const adjustApplyBtn = el('adjust-apply-btn');
    if (adjustApplyBtn) adjustApplyBtn.addEventListener('click', function () {
      applyAdjust();
    });
    const adjustCloseBtn = el('adjust-close-btn');
    if (adjustCloseBtn) adjustCloseBtn.addEventListener('click', closeAdjustPreview);
    const adjustConservative = el('adjust-strategy-conservative');
    if (adjustConservative) adjustConservative.addEventListener('change', function () {
      setAdjustStrategy('conservative');
    });
    const adjustCatchUp = el('adjust-strategy-catch_up');
    if (adjustCatchUp) adjustCatchUp.addEventListener('change', function () {
      setAdjustStrategy('catch_up');
    });

    bindDraft();
    updateUploadButton();
    updateGenerationButtons();
    window.addEventListener('beforeunload', function (event) {
      if (!state.draftDirty) return;
      event.preventDefault();
      event.returnValue = '';
    });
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
