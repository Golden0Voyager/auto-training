(function (root) {
  'use strict';

  async function request(url, options) {
    const settings = Object.assign({ credentials: 'same-origin' }, options || {});
    const response = await fetch(url, settings);
    if (!response.ok) {
      let detail = '';
      try {
        const body = await response.json();
        detail = body && body.detail ? body.detail : '';
      } catch (error) {
        detail = '';
      }
      if (response.status === 401 && url !== '/api/me') {
        window.location.href = '/login';
      }
      const err = new Error(detail || ('请求失败：' + response.status));
      err.status = response.status;
      throw err;
    }
    const text = await response.text();
    return text ? JSON.parse(text) : null;
  }

  root.BoxGridAPI = {
    getMe: function () {
      return request('/api/me');
    },
    logout: function () {
      return request('/api/auth/logout', { method: 'POST' });
    },
    getBootstrap: function () {
      return request('/api/bootstrap');
    },
    matchShoeModel: function (params) {
      const query = new URLSearchParams();
      ['brand', 'name', 'generation', 'variant'].forEach(function (key) {
        if (params[key]) query.set(key, params[key]);
      });
      return request('/api/shoe-models/match?' + query.toString());
    },
    createShoe: function (fields) {
      return request('/api/shoes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(fields),
      });
    },
    getProfile: function () {
      return request('/api/profile');
    },
    saveProfile: function (patch) {
      return request('/api/profile', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: patch || {} }),
      });
    },
    postOnboarding: function (profile) {
      return request('/api/onboarding', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: profile }),
      });
    },
    getProfileAnalysis: function () {
      return request('/api/profile/analysis');
    },
    patchProfileAnalysis: function (key, accepted) {
      return request('/api/profile/analysis', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: key, accepted: !!accepted }),
      });
    },
    getToday: function (date) {
      const query = date ? '?date=' + encodeURIComponent(date) : '';
      return request('/api/today' + query);
    },
    generateToday: function () {
      return request('/api/today/generate', { method: 'POST' });
    },
    syncGarminPlans: function () {
      return request('/api/plans/sync-garmin', { method: 'POST' });
    },
    generateWeekPlan: function () {
      return request('/api/plans/generate/week', { method: 'POST' });
    },
    generateRacePlan: function () {
      return request('/api/plans/generate/race', { method: 'POST' });
    },
    previewPlanAdjust: function (planId, strategy) {
      return request('/api/plans/' + encodeURIComponent(planId) + '/adjust/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ strategy: strategy || 'conservative' }),
      });
    },
    applyPlanAdjust: function (planId, body) {
      return request('/api/plans/' + encodeURIComponent(planId) + '/adjust/apply', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          strategy: body && body.strategy ? body.strategy : 'conservative',
          base_fingerprint: body && body.base_fingerprint ? body.base_fingerprint : '',
        }),
      });
    },
    getActivePlan: function () {
      return request('/api/plans/active');
    },
    getPlans: function () {
      return request('/api/plans');
    },
    getPlanCheck: function (planId, date) {
      const query = date ? '?date=' + encodeURIComponent(date) : '';
      return request(
        '/api/plans/' + encodeURIComponent(planId) + '/check' + query
      );
    },
    activatePlan: function (planId) {
      return request('/api/plans/' + encodeURIComponent(planId) + '/activate', {
        method: 'POST',
      });
    },
    uploadPlan: async function (file) {
      const form = new FormData();
      form.append('file', file);
      let response;
      try {
        response = await fetch('/api/plans/upload', {
          method: 'POST',
          credentials: 'same-origin',
          body: form,
        });
      } catch (error) {
        throw new Error('上传失败，请检查网络后重试');
      }
      let body = null;
      try {
        body = await response.json();
      } catch (error) {
        body = null;
      }
      if (response.status === 401) {
        window.location.href = '/login';
      }
      const result = body && typeof body === 'object' ? body : {};
      result.ok = response.ok;
      result.http_status = response.status;
      if (!response.ok && !result.error) {
        result.error = result.detail || ('请求失败：' + response.status);
      }
      return result;
    },
    confirmPlan: function (draft, uploadId, source) {
      return request('/api/plans', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          draft: draft,
          upload_id: uploadId || null,
          source: source || (uploadId ? 'upload' : 'manual'),
        }),
      });
    },
    copyPlan: function (planId) {
      return request('/api/plans/' + encodeURIComponent(planId) + '/copy', {
        method: 'POST',
      });
    },
    updatePlanSession: function (planId, sessionId, fields) {
      return request(
        '/api/plans/' + encodeURIComponent(planId) +
          '/sessions/' + encodeURIComponent(sessionId),
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(fields || {}),
        }
      );
    },
    postTodayChoice: function (choice, planSessionId, shoeId) {
      const payload = choice && typeof choice === 'object'
        ? choice
        : {
          choice: choice,
          plan_session_id: planSessionId || null,
          shoe_id: shoeId || null,
        };
      return request('/api/today/choice', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
    },
    classifyActivity: function (activityId, runType) {
      return request(
        '/api/activities/' + encodeURIComponent(activityId) + '/classification',
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ run_type: runType }),
        }
      );
    },
    syncGarmin: function () {
      return request('/api/sync/garmin', { method: 'POST' });
    },
    getConnections: function () {
      return request('/api/connections');
    },
    saveGarminToken: function (token, isCn) {
      const payload = isCn === undefined ? { token: token } : { token: token, is_cn: Boolean(isCn) };
      return request('/api/connections/garmin/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
    },
    deleteGarmin: function () {
      return request('/api/connections/garmin', { method: 'DELETE' });
    },
    exportData: function () {
      return request('/api/export');
    },
    deleteAccount: function () {
      return request('/api/account', { method: 'DELETE' });
    },
    assign: function (activityId, shoeId) {
      return request('/api/activities/' + encodeURIComponent(activityId) + '/assign', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ shoe_id: shoeId }),
      });
    },
    patchShoe: function (shoeId, fields) {
      return request('/api/shoes/' + encodeURIComponent(shoeId), {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(fields),
      });
    },
  };
})(self);
