(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridView = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const STATUS_TEXT = { covered: '覆盖', weak: '偏弱', gap: '缺口' };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function renderPick(pick) {
    const shoe = pick.shoe || {};
    const wear = pick.wear || {};
    const reasons = (pick.reasons || []).slice(0, 2).map(function (r) {
      return '<div class="pick__reason">' + esc(r) + '</div>';
    }).join('');
    const warning = (pick.warnings || [])[0];
    return (
      '<div class="pick">' +
        '<div class="pick__shoe">' + esc(shoe.nickname || shoe.name || '未命名') + '</div>' +
        '<div class="pick__meta">' + esc(pick.score == null ? '-' : pick.score) + ' 分' +
          ' · 剩余 ' + esc(wear.remainingKm == null ? '-' : wear.remainingKm) + ' km' +
          ' · 磨损 ' + esc(wear.pct == null ? '-' : Math.round(wear.pct)) + '%</div>' +
        reasons +
        (warning ? '<div class="pick__warn">' + esc(warning) + '</div>' : '') +
      '</div>'
    );
  }

  function renderMatrix(matrix) {
    const roles = (matrix && matrix.roles) || [];
    const rows = roles.map(function (role) {
      const picks = (role.picks || []).slice(0, 2).map(renderPick).join('');
      const status = role.status || (role.picks && role.picks.length ? 'covered' : 'gap');
      const empty = status === 'gap'
        ? '<div class="role__empty">这个角色还没有合适的鞋。先补一双，或把现有鞋的适用课型放宽。</div>'
        : (picks || '<div class="role__empty">待评估。</div>');
      return (
        '<article class="role role--' + esc(status) + '">' +
          '<header class="role__head">' +
            '<span class="role__name">' + esc(role.label || role.key) + '</span>' +
            '<span class="role__status">' + esc(STATUS_TEXT[status] || status) + '</span>' +
          '</header>' +
          '<div class="role__body">' + empty + '</div>' +
        '</article>'
      );
    }).join('');

    return '<section class="matrix" aria-label="鞋盒矩阵">' + rows + '</section>';
  }

  function renderRecommendation(result) {
    const picks = (result && result.picks) || [];
    if (!picks.length) {
      return '<div class="recommend recommend--empty">这次没有合适的鞋。先看矩阵缺口，或换一个训练类型。</div>';
    }
    const top = picks.map(renderPick).join('');
    const excluded = ((result && result.excluded) || []).slice(0, 3).map(function (item) {
      return '<li>' + esc(item.shoe && (item.shoe.nickname || item.shoe.name)) + '：' + esc(item.reason) + '</li>';
    }).join('');
    return (
      '<div class="recommend">' + top +
        (excluded ? '<details class="recommend__why"><summary>为什么不是别的鞋</summary><ul>' + excluded + '</ul></details>' : '') +
      '</div>'
    );
  }

  function renderShoes(shoes) {
    const rows = (shoes || []).map(function (shoe) {
      const conflict = shoe.mileage_conflict
        ? '<span class="tag tag--warn">里程不一致</span>'
        : '';
      const conflictDetail = shoe.mileage_conflict
        ? '<div class="shoe__conflict">Garmin 记 ' + esc(shoe.provider_km) +
          ' km，已归属活动算 ' + esc(shoe.computed_km) +
          ' km（差 ' + esc(shoe.mileage_delta_km) + ' km）。M0 以 Garmin 为准；可在下面改寿命。</div>'
        : '';
      const retired = shoe.status === 'retired';
      const edit =
        '<details class="shoe__edit">' +
          '<summary>改鞋</summary>' +
          '<label class="shoe__field">寿命 km ' +
            '<input class="js-life" type="number" min="1" step="10" value="' +
              esc(shoe.life_km == null ? '' : shoe.life_km) + '">' +
          '</label>' +
          '<div class="shoe__actions">' +
            '<button type="button" class="btn btn--small js-save-shoe">保存</button>' +
            '<button type="button" class="btn btn--small btn--ghost js-retire-shoe">' +
              (retired ? '启用' : '退役') +
            '</button>' +
          '</div>' +
        '</details>';

      return (
        '<li class="shoe" data-shoe="' + esc(shoe.id) + '" data-status="' + esc(shoe.status) + '">' +
          '<div class="shoe__name">' + esc(shoe.nickname) + conflict +
            (retired ? '<span class="tag">已退役</span>' : '') +
          '</div>' +
          '<div class="shoe__meta">已用 ' + esc(shoe.display_km == null ? '-' : shoe.display_km) +
            ' km · 剩余 ' + esc(shoe.remaining_km == null ? '-' : shoe.remaining_km) + ' km</div>' +
          conflictDetail +
          edit +
        '</li>'
      );
    }).join('');
    return rows ? '<ul class="shoes">' + rows + '</ul>' : '<p class="muted">还没有鞋。先同步 Garmin 装备。</p>';
  }

  function renderUnassigned(items, shoes) {
    if (!items || !items.length) {
      return '<p class="muted">最近没有待归属的跑步。</p>';
    }
    const options = (shoes || []).map(function (shoe) {
      return '<option value="' + esc(shoe.id) + '">' + esc(shoe.nickname) + '</option>';
    }).join('');

    return '<ul class="unassigned">' + items.map(function (item) {
      const km = item.distance_m ? (item.distance_m / 1000).toFixed(1) + ' km' : '距离未知';
      return (
        '<li class="unassigned__item" data-activity="' + esc(item.id) + '">' +
          '<div class="unassigned__meta">' +
            '<strong>' + esc(item.name || '跑步') + '</strong>' +
            '<span>' + esc(item.started_at) + ' · ' + esc(km) + '</span>' +
          '</div>' +
          '<div class="unassigned__action">' +
            '<select class="unassigned__select">' + options + '</select>' +
            '<button type="button" class="btn btn--small js-assign">归属</button>' +
          '</div>' +
        '</li>'
      );
    }).join('') + '</ul>';
  }

  return {
    renderMatrix: renderMatrix,
    renderRecommendation: renderRecommendation,
    renderShoes: renderShoes,
    renderUnassigned: renderUnassigned,
  };
});
