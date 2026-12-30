(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.BoxGridSettings = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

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

  function pace(value) {
    if (!value || !Number.isFinite(Number(value.fast)) || !Number.isFinite(Number(value.slow))) {
      return '未设置';
    }
    function fmt(seconds) {
      const total = Math.round(Number(seconds));
      const min = Math.floor(total / 60);
      const sec = total % 60;
      return min + ':' + (sec < 10 ? '0' + sec : sec);
    }
    return fmt(value.fast) + '–' + fmt(value.slow);
  }

  function renderSettings(profile) {
    const data = profile || {};
    const paces = data.paces || {};
    const rows = ['E', 'M', 'T', 'I'].map(function (key) {
      return '<div class="settings__row"><span>' + key + '</span><strong>' +
        esc(pace(paces[key])) + '</strong></div>';
    }).join('');

    return [
      '<div class="settings">',
      '<div class="settings__head"><h2>设置</h2>',
      '<button id="settings-close" class="btn btn--ghost btn--small" type="button">关闭</button></div>',
      '<p class="muted">当前账号：<strong>' + esc(data.name || '跑者') + '</strong> · 步频 ' +
        esc(data.cadence || '未设置') + '</p>',
      '<div class="settings__paces">' + rows + '</div>',
      '<h3>Garmin 连接</h3>',
      '<p class="muted">粘贴 garmin_tokens.json 的内容；只保存在你的账号下，加密存储。</p>',
      '<label class="field"><span>Garmin 账号区域</span>',
      '<select id="settings-garmin-region">',
      '<option value="">请选择</option>',
      '<option value="cn">中国大陆（garmin.cn）</option>',
      '<option value="global">国际区（garmin.com）</option>',
      '</select></label>',
      '<p class="muted">大陆手机号 / 佳明中国账号选中国区，其他选国际区。</p>',
      '<textarea id="settings-token" rows="4" placeholder="garmin_tokens.json 内容"></textarea>',
      '<div class="settings__actions"><button id="settings-save-token" class="btn" type="button">保存 Garmin token</button>',
      '<button id="settings-remove-token" class="btn btn--ghost" type="button">断开 Garmin</button></div>',
      '<p id="settings-conn-status" class="status" role="status"></p>',
      '<h3>数据</h3>',
      '<div class="settings__actions"><button id="settings-export" class="btn btn--ghost" type="button">导出我的数据</button>',
      '<button id="settings-delete" class="btn btn--danger" type="button">删除账号</button></div>',
      '<p class="muted">删除会移除活动、鞋、档案和连接，不可恢复。</p>',
      '</div>',
    ].join('');
  }

  return { renderSettings: renderSettings };
});
