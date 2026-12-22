(function (root) {
  'use strict';

  async function request(url, options) {
    const response = await fetch(url, options);
    if (!response.ok) {
      let detail = '';
      try {
        const body = await response.json();
        detail = body && body.detail ? body.detail : '';
      } catch (error) {
        detail = '';
      }
      throw new Error(detail || ('请求失败：' + response.status));
    }
    return response.json();
  }

  root.BoxGridAPI = {
    getBootstrap: function () {
      return request('/api/bootstrap');
    },
    syncGarmin: function () {
      return request('/api/sync/garmin', { method: 'POST' });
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
