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
      throw new Error(detail || ('请求失败：' + response.status));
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
    syncGarmin: function () {
      return request('/api/sync/garmin', { method: 'POST' });
    },
    getConnections: function () {
      return request('/api/connections');
    },
    saveGarminToken: function (token) {
      return request('/api/connections/garmin/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token }),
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
