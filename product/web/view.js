(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridView = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const STATUS_TEXT = { covered: '覆盖', weak: '偏弱', gap: '缺口' };
  const CHECK_TEXT = {
    on_track: '按计划',
    adjust: '建议调整',
    rest: '建议休息',
    insufficient_data: '数据不足',
  };
  const SESSION_TEXT = {
    race: '比赛',
    interval: '间歇',
    tempo: '节奏跑',
    long: '长距离',
    easy: '轻松跑',
    recovery: '恢复跑',
    rest: '休息',
    strength: '力量训练',
    cross: '交叉训练',
    other: '其他训练',
  };
  const INTENSITY_TEXT = { easy: '轻松', moderate: '中等', hard: '高强度' };
  const RUN_TYPES = [
    { value: 'easy', label: '轻松跑' },
    { value: 'long', label: '长距离' },
    { value: 'tempo', label: '节奏跑' },
    { value: 'interval', label: '间歇' },
    { value: 'race', label: '比赛' },
    { value: 'other', label: '其他' },
  ];
  const RUN_TYPE_LABELS = {
    easy: '轻松跑',
    long: '长距离',
    tempo: '节奏跑',
    interval: '间歇',
    race: '比赛',
    other: '其他',
    hard: '高强度',
    unclassified: '未分类',
  };
  const RUN_TYPE_VALUES = RUN_TYPES.map(function (item) { return item.value; });

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function lifeBar(pct) {
    if (pct == null || !Number.isFinite(Number(pct))) return '';
    const clamped = Math.min(100, Math.max(0, Math.round(Number(pct))));
    const tone = clamped >= 85 ? 'bad' : (clamped >= 65 ? 'warn' : 'ok');
    return (
      '<div class="life-bar" role="progressbar" aria-label="寿命已用比例" ' +
        'aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + clamped + '">' +
        '<div class="life-bar__fill life-bar__fill--' + tone + '" style="width:' + clamped + '%"></div>' +
      '</div>'
    );
  }

  function usageTagsHtml(tags) {
    if (!Array.isArray(tags) || !tags.length) return '';
    return '<span class="usage-tags">' + tags.map(function (tag) {
      return '<span class="tag tag--usage">' + esc(tag) + '</span>';
    }).join('') + '</span>';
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
        usageTagsHtml(shoe.usageTags) +
        '<div class="pick__meta">' + esc(pick.score == null ? '-' : pick.score) + ' 分' +
          ' · 剩余 ' + esc(wear.remainingKm == null ? '-' : wear.remainingKm) + ' km' +
          ' · 磨损 ' + esc(wear.pct == null ? '-' : Math.round(wear.pct)) + '%</div>' +
        lifeBar(wear.pct) +
        reasons +
        (warning ? '<div class="pick__warn">' + esc(warning) + '</div>' : '') +
      '</div>'
    );
  }

  function renderMatrix(matrix, selectedRole) {
    const roles = (matrix && matrix.roles) || [];
    const activeRole = roles.some(function (role) { return role.key === selectedRole; })
      ? selectedRole
      : (roles[0] && roles[0].key);
    const tabs = roles.map(function (role) {
      const active = role.key === activeRole;
      return (
        '<button type="button" class="tab matrix__tab' + (active ? ' is-active' : '') + '" role="tab" id="matrix-tab-' +
          esc(role.key) + '" data-role="' + esc(role.key) + '" aria-selected="' + (active ? 'true' : 'false') +
          '" tabindex="' + (active ? '0' : '-1') + '">' + esc(role.label || role.key) + '</button>'
      );
    }).join('');
    const panels = roles.map(function (role) {
      const active = role.key === activeRole;
      const rankLabels = ['首选', '次选', '备选'];
      const picks = (role.picks || []).slice(0, 3).map(function (pick, index) {
        return (
          '<div class="role__item' + (index === 0 ? ' role__item--top' : '') + '">' +
            '<div class="role__rank">' + rankLabels[index] + '</div>' +
            renderPick(pick) +
          '</div>'
        );
      }).join('');
      const status = role.status || (role.picks && role.picks.length ? 'covered' : 'gap');
      const empty = status === 'gap'
        ? '<div class="role__empty">这个角色还没有合适的鞋。先补一双，或把现有鞋的适用课型放宽。</div>'
        : (picks || '<div class="role__empty">待评估。</div>');
      return (
        '<div class="matrix__panel" role="tabpanel" id="matrix-panel-' + esc(role.key) +
          '" aria-labelledby="matrix-tab-' + esc(role.key) + '"' +
          (active ? ' tabindex="0">' : ' hidden>') +
          '<article class="role role--' + esc(status) + '">' +
            '<header class="role__head">' +
              '<span class="role__name">' + esc(role.label || role.key) + '</span>' +
              '<span class="role__status">' + esc(STATUS_TEXT[status] || status) + '</span>' +
            '</header>' +
            (role.desc ? '<p class="role__desc">' + esc(role.desc) + '</p>' : '') +
            '<div class="role__body">' + empty + '</div>' +
          '</article>' +
        '</div>'
      );
    }).join('');
    const tablist = tabs
      ? '<div class="tabs matrix__tabs" role="tablist" aria-label="跑鞋矩阵分类">' + tabs + '</div>' + panels
      : '<p class="muted">暂无跑鞋角色数据。</p>';

    const redundancy = ((matrix && matrix.redundancy) || []).map(function (entry) {
      const shoe = entry.shoe || {};
      const name = shoe.nickname || shoe.name || '未命名';
      const labels = (entry.roles || []).map(function (role) {
        return role.label || role.key;
      }).join('、');
      return (
        '<li><strong>' + esc(name) + '</strong> 同时是 ' + esc(labels) +
        ' 的首选。多个角色靠同一双鞋，磨损会更集中，建议分担给备选或补一双。</li>'
      );
    }).join('');
    const notice = redundancy
      ? '<div class="matrix__redundancy"><strong>轮换提示</strong><ul>' + redundancy + '</ul></div>'
      : '';

    return '<section class="matrix" aria-label="鞋盒矩阵">' + notice + tablist + '</section>';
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

  function formatPace(seconds) {
    const value = Number(seconds);
    if (!Number.isFinite(value) || value <= 0) return '';
    const minutes = Math.floor(value / 60);
    const rest = Math.round(value % 60);
    return minutes + ':' + (rest < 10 ? '0' : '') + rest;
  }

  function paceRange(pace) {
    if (!pace || pace.fast == null || pace.slow == null) return '';
    return formatPace(pace.fast) + '–' + formatPace(pace.slow) + '/km';
  }

  function listText(values) {
    return (values || []).filter(function (value) { return value; }).join('、');
  }

  function modelSpec(model) {
    return (model && model.spec) || {};
  }

  function modelId(model) {
    return (model && (model.id || (model.spec && model.spec.id))) || '';
  }

  function renderShoeMatch(result) {
    result = result || {};
    if (result.status === 'matched' && result.model) {
      return renderMatchedModel(result.model, result);
    }
    if (result.status === 'ambiguous' && (result.candidates || []).length) {
      return renderCandidatePicker(result.candidates);
    }
    return renderNotFound(result.candidates);
  }

  function renderMatchedModel(model, result) {
    const spec = modelSpec(model);
    const id = modelId(model);
    const facts = [];
    if (spec.weightG != null) {
      facts.push('重量 ' + spec.weightG + ' g' +
        (spec.weightSize ? '（' + spec.weightSize + ' 码）' : ''));
    }
    if (spec.stackR != null && spec.stackF != null) {
      facts.push('厚度 ' + spec.stackR + '/' + spec.stackF + ' mm');
    }
    if (spec.drop != null) facts.push('落差 ' + spec.drop + ' mm');
    const sweet = paceRange(spec.paceSweet);
    if (sweet) facts.push('甜区 ' + sweet);
    const usable = paceRange(spec.paceUsable);
    if (usable) facts.push('可用 ' + usable);
    if (spec.maxDistanceKm != null) facts.push('单次上限 ' + spec.maxDistanceKm + ' km');
    const range = spec.lifeRangeKm || {};
    if (range.min != null || range.max != null) {
      facts.push('参考寿命 ' + (range.min == null ? '-' : range.min) + '–' +
        (range.max == null ? '-' : range.max) + ' km');
    } else if (spec.lifeKm != null) {
      facts.push('参考寿命 ' + spec.lifeKm + ' km');
    }
    if (spec.lifeBasis) facts.push('寿命依据 ' + spec.lifeBasis);

    const foam = spec.foam || {};
    const foamText = [foam.tech, foam.material, foam.process].filter(Boolean).join(' · ');
    const plate = spec.plate || {};
    const plateText = [plate.type, plate.name].filter(Boolean).join(' · ');
    const traitKeys = ['cushion', 'stability', 'propulsion', 'responsiveness', 'durability', 'weight'];
    const traitLabels = {
      cushion: '缓震', stability: '稳定', propulsion: '推进',
      responsiveness: '响应', durability: '耐久', weight: '轻量',
    };
    const presentTraits = spec.traits && typeof spec.traits === 'object'
      ? traitKeys.filter(function (key) { return spec.traits[key] != null; })
      : [];
    const hasTraits = presentTraits.length > 0;
    const traitText = hasTraits
      ? presentTraits.map(function (key) {
          return traitLabels[key] + ' ' + spec.traits[key];
        }).join(' · ') + (presentTraits.length === traitKeys.length ? '' : '（部分待补）')
      : '';
    const reasons = (result && result.exclusion_reasons)
      || model.exclusion_reasons || [];
    const scenes = [];
    if (listText(spec.preferredFor)) scenes.push('适合：' + listText(spec.preferredFor));
    if (listText(spec.notFor)) scenes.push('不宜：' + listText(spec.notFor));
    if (listText(spec.usageTags)) scenes.push('场景：' + listText(spec.usageTags));

    const measurements = (model.measurements || []).map(function (row) {
      const bits = [];
      if (row.size_system || row.size_value) {
        bits.push([row.size_system, row.size_value].filter(Boolean).join(' '));
      }
      if (row.weight_g != null) bits.push(row.weight_g + ' g');
      if (row.stack_heel_mm != null && row.stack_forefoot_mm != null) {
        bits.push(row.stack_heel_mm + '/' + row.stack_forefoot_mm + ' mm');
      }
      if (row.measurement_type) bits.push(row.measurement_type);
      if (row.note) bits.push(row.note);
      return '<li>' + esc(bits.join(' · ')) + '</li>';
    }).join('');
    const sources = (model.sources || []).map(function (row) {
      const label = [row.field_name, row.source_type, row.citation, row.confidence]
        .filter(Boolean).join(' · ');
      const link = row.url
        ? ' <a class="match__source-link" href="' + esc(row.url) + '" target="_blank" rel="noreferrer noopener">来源</a>'
        : '';
      return '<li>' + esc(label) + link + '</li>';
    }).join('');

    return '<section class="match" role="status" aria-live="polite">' +
      '<article class="match__card" data-model="' + esc(id) + '">' +
        '<h3 class="match__title">' + esc(spec.name || '未命名型号') + '</h3>' +
        '<p class="match__brand">' + esc([
          spec.brand,
          spec.surface === 'trail' ? '越野' : '路跑',
          spec.category ? spec.category + ' 类' : '',
        ].filter(Boolean).join(' · ')) + '</p>' +
        (reasons.length
          ? '<p class="match__warn">不参与推荐：' + esc(reasons.join('、')) + '</p>'
          : '') +
        (facts.length
          ? '<ul class="match__params">' + facts.map(function (fact) {
              return '<li>' + esc(fact) + '</li>';
            }).join('') + '</ul>'
          : '') +
        (foamText ? '<p class="match__section-title">泡棉</p><p class="match__text">' + esc(foamText) + '</p>' : '') +
        (plateText ? '<p class="match__section-title">板材</p><p class="match__text">' + esc(plateText) + '</p>' : '') +
        (traitText
          ? '<p class="match__section-title">六维评分</p><p class="match__text">' + esc(traitText) + '</p>'
          : '<p class="match__section-title">六维评分</p><p class="match__text">六维评分待补（暂不参与推荐）。</p>') +
        (scenes.length ? '<p class="match__section-title">场景</p><ul class="match__list">' +
          scenes.map(function (line) { return '<li>' + esc(line) + '</li>'; }).join('') + '</ul>' : '') +
        (measurements ? '<p class="match__section-title">测量口径</p><ul class="match__list">' + measurements + '</ul>' : '') +
        (sources ? '<p class="match__section-title">来源</p><ul class="match__list">' + sources + '</ul>' : '') +
        (spec.note ? '<p class="match__note">' + esc(spec.note) + '</p>' : '') +
        '<div class="match__actions">' +
          '<button type="button" class="btn js-add-model" data-model="' + esc(id) + '">添加到鞋柜</button>' +
        '</div>' +
      '</article>' +
    '</section>';
  }

  function renderCandidatePicker(candidates) {
    const options = (candidates || []).map(function (model) {
      const spec = modelSpec(model);
      const variantRaw = model.variant ? String(model.variant).toLowerCase() : '';
      const variant = {
        standard: '标准', pro: 'PRO', tr: 'TR', se: 'SE', pb: 'PB', gt: 'GT',
      }[variantRaw] || variantRaw;
      const meta = [
        model.series,
        model.generation ? model.generation + ' 代' : '',
        variant,
      ].filter(Boolean).join(' · ');
      return '<label class="match__candidate" data-variant="' + esc(variantRaw) + '">' +
        '<input type="radio" name="shoe-candidate" value="' + esc(modelId(model)) + '">' +
        '<span>' + esc(spec.name || '未命名型号') +
          (meta ? ' <span class="match__candidate-meta">' + esc(meta) + '</span>' : '') +
        '</span>' +
      '</label>';
    }).join('');
    return '<section class="match" role="status" aria-live="polite">' +
      '<p class="match__empty">找到多个版本，请确认后再添加。</p>' +
      '<fieldset class="match__candidates"><legend>候选版本</legend>' + options + '</fieldset>' +
      '<div class="match__actions">' +
        '<button type="button" class="btn js-add-candidate">添加所选版本</button>' +
      '</div>' +
    '</section>';
  }

  function renderNotFound(candidates) {
    const names = (candidates || []).map(function (model) {
      const spec = modelSpec(model);
      return '<li>' + esc(spec.name || modelId(model) || '未命名型号') + '</li>';
    }).join('');
    return '<section class="match" role="status" aria-live="polite">' +
      '<p class="match__empty">未找到精确型号，请检查代际或版本。</p>' +
      '<p class="muted">模糊匹配只提供参考，不会自动加入鞋柜。</p>' +
      (names ? '<p class="match__section-title">可能的候选</p><ul class="match__list">' + names + '</ul>' : '') +
    '</section>';
  }

  function renderShoes(shoes) {
    const rows = (shoes || []).map(function (shoe) {
      const retired = shoe.status === 'retired';
      const lifeValue = shoe.lifeKm != null ? shoe.lifeKm : shoe.life_km;
      const unmatched = shoe.matchStatus === 'unmatched';
      const edit =
        '<details class="shoe__edit">' +
          '<summary>改鞋</summary>' +
          '<label class="shoe__field">昵称 ' +
            '<input class="js-nickname" type="text" maxlength="160" value="' +
              esc(shoe.nickname) + '">' +
          '</label>' +
          '<label class="shoe__field">寿命 km ' +
            '<input class="js-life" type="number" min="1" step="10" value="' +
              esc(lifeValue == null ? '' : lifeValue) + '">' +
          '</label>' +
          '<div class="shoe__actions">' +
            '<button type="button" class="btn btn--small js-save-shoe">保存</button>' +
            '<button type="button" class="btn btn--small btn--ghost js-retire-shoe">' +
              (retired ? '启用' : '退役') +
            '</button>' +
          '</div>' +
        '</details>';

      const usedKm = Number(shoe.display_km);
      const rawLifeKm = shoe.effectiveLifeKm || shoe.lifeKm || shoe.life_km;
      const lifeKm = Number(rawLifeKm);
      const lifeKnown = rawLifeKm != null && Number.isFinite(lifeKm) && lifeKm > 0;
      const lifePct = lifeKnown ? (usedKm / lifeKm) * 100 : null;
      const remainingKm = lifePct != null
        ? Math.round(Math.max(0, lifeKm - usedKm) * 10) / 10
        : shoe.remaining_km;

      return (
        '<li class="shoe" data-shoe="' + esc(shoe.id) + '" data-status="' + esc(shoe.status) +
          '" data-nickname="' + esc(shoe.nickname) + '" data-life="' + esc(lifeValue == null ? '' : lifeValue) + '">' +
          '<div class="shoe__name">' + esc(shoe.nickname) +
            (retired ? '<span class="tag">已退役</span>' : '') +
            (unmatched ? '<span class="tag tag--warn">未匹配型号</span>' : '') +
            (shoe.specIncomplete
              ? '<details class="tag tag--warn shoe__blockers"><summary>不参与推荐</summary>' +
                '<span class="shoe__blockers-text">' +
                esc((Array.isArray(shoe.recommendationReasons)
                  ? shoe.recommendationReasons.filter(Boolean) : []).join('、')
                  || '参数不完整，暂不参与推荐') +
                '</span></details>'
              : '') +
            usageTagsHtml(shoe.usageTags) +
          '</div>' +
          '<div class="shoe__meta">已用 ' + esc(shoe.display_km == null ? '-' : shoe.display_km) +
            ' km · ' + (lifeKnown
              ? '剩余 ' + esc(remainingKm == null ? '-' : remainingKm) + ' km'
              : '寿命未知') + '</div>' +
          lifeBar(lifePct) +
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
    const options = (shoes || []).filter(function (shoe) {
      return (!shoe.status || shoe.status === 'active') && !shoe.retired;
    }).map(function (shoe) {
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

  function sessionType(session) {
    if (!session) return '';
    const value = session.type || session.session_type;
    return typeof value === 'string' ? value.trim().toLowerCase() : '';
  }

  function numberText(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return '';
    return String(Math.round(number * 10) / 10);
  }

  function dateLabel(value) {
    const raw = String(value == null ? '' : value).trim();
    if (!raw) return '';
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw.slice(0, 10));
    if (!match) return raw;
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    if (!year || !month || !day) return raw;
    const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][
      new Date(year, month - 1, day).getDay()
    ];
    return month + '/' + day + ' ' + weekday;
  }

  function dateTimeLabel(value) {
    const raw = String(value == null ? '' : value).trim();
    if (!raw) return '';
    return raw.replace('T', ' ').slice(0, 16);
  }

  function sessionHeading(session) {
    const type = sessionType(session);
    const label = SESSION_TEXT[type] || (type ? type.toUpperCase() : '训练');
    const facts = [];
    if (session && session.distance_km != null && numberText(session.distance_km)) {
      facts.push(numberText(session.distance_km) + ' km');
    }
    if (session && session.duration_min != null && numberText(session.duration_min)) {
      facts.push(numberText(session.duration_min) + ' 分钟');
    }
    if (session && session.target_pace) {
      facts.push('配速 ' + session.target_pace);
    }
    const intensity = session && session.intensity;
    if (intensity && INTENSITY_TEXT[intensity]) {
      facts.push('强度 ' + INTENSITY_TEXT[intensity]);
    }
    return { label: label, facts: facts };
  }

  function renderCheck(check) {
    if (!check) return '';
    const status = check.status || '';
    const label = CHECK_TEXT[status] || status || '待检查';
    const reasons = (check.reasons || []).map(function (reason) {
      return '<li>' + esc(reason) + '</li>';
    }).join('');
    return (
      '<div class="today__check today__check--' + esc(status) + '">' +
        '<p class="today__verdict">结论：<strong>' + esc(label) + '</strong></p>' +
        (reasons ? '<ul class="today__reasons">' + reasons + '</ul>' : '') +
      '</div>'
    );
  }

  function shoeLabel(shoe) {
    return shoe && (shoe.nickname || shoe.name) ? (shoe.nickname || shoe.name) : '未命名';
  }

  function renderShoeSelector(payload, result, options) {
    if (!payload || !payload.shoe_role) return '';
    const shoes = ((options && options.shoes) || []).filter(function (shoe) {
      return shoe && shoe.id && !shoe.retired && (!shoe.status || shoe.status === 'active');
    });
    if (!shoes.length) return '';

    const picks = Array.isArray(result) ? result : ((result && result.picks) || []);
    const topId = picks[0] && picks[0].shoe ? picks[0].shoe.id : '';
    const selected = String(
      (options && options.selectedShoeId) || topId || ''
    );
    let html = '<label class="today__shoe-select">手动换鞋' +
      '<select class="js-shoe-pick">' +
      '<option value="">按推荐</option>';
    shoes.forEach(function (shoe) {
      html += '<option value="' + esc(shoe.id) + '"' +
        (String(shoe.id) === String(selected) ? ' selected' : '') + '>' +
        esc(shoeLabel(shoe)) + '</option>';
    });
    return html + '</select></label>';
  }

  function renderChosenShoe(payload, options) {
    const choice = payload && payload.choice;
    if (!choice || !choice.shoe_id) return '';
    const shoes = ((options && options.shoes) || []);
    const chosen = shoes.find(function (shoe) {
      return shoe && String(shoe.id) === String(choice.shoe_id);
    });
    if (!chosen) return '';
    return '<p class="today__chosen">已选：' + esc(shoeLabel(chosen)) + '</p>';
  }

  function renderTodayPicks(payload, result, options) {
    const picks = Array.isArray(result) ? result : ((result && result.picks) || []);
    const selector = renderShoeSelector(payload, result, options);
    const chosen = renderChosenShoe(payload, options);
    if (!picks.length) {
      if (payload && payload.shoe_role) {
        return (
          '<article class="today__card">' +
            '<h2>今天穿</h2>' +
            chosen +
            '<p class="today__empty">这个角色还没有合适的鞋。去' +
              '<a href="/shoes">鞋柜</a>看看缺口，或把鞋的适用课型放宽。</p>' +
            selector +
          '</article>'
        );
      }
      return (
        '<article class="today__card">' +
          '<h2>今天穿</h2>' +
          '<p class="today__empty">今天不用跑鞋。</p>' +
        '</article>'
      );
    }

    const blocks = picks.slice(0, 2).map(function (pick, index) {
      return (
        '<div class="today__pick">' +
          '<div class="today__pick-label">' + (index === 0 ? '主选' : '备选') + '</div>' +
          renderPick(pick) +
        '</div>'
      );
    }).join('');

    return '<article class="today__card"><h2>今天穿</h2>' +
      chosen + blocks + selector + '</article>';
  }

  function renderTodayActions(payload) {
    if (!payload || !payload.session) return '';
    return (
      '<div class="today__actions" role="group" aria-label="今天的训练选择">' +
        '<button type="button" class="btn js-today-choice" data-choice="planned">按计划</button>' +
        '<button type="button" class="btn btn--ghost js-today-choice" data-choice="easy">改轻松跑</button>' +
        '<button type="button" class="btn btn--ghost js-today-choice" data-choice="rest">今天休息</button>' +
      '</div>'
    );
  }

  function classificationType(item) {
    const classification = item && item.classification;
    if (!classification) return '';
    if (typeof classification === 'string') return classification;
    const value = classification.run_type;
    return typeof value === 'string' ? value : '';
  }

  function runTypeOptions(current) {
    const selected = current === 'unclassified' ? '' : current;
    let html = '<option value=""' + (selected ? '' : ' selected') + '>未分类</option>';
    if (selected && RUN_TYPE_VALUES.indexOf(selected) === -1) {
      html += '<option value="' + esc(selected) + '" selected disabled>' +
        esc(RUN_TYPE_LABELS[selected] || selected) + '（自动）</option>';
    }
    RUN_TYPES.forEach(function (type) {
      html += '<option value="' + esc(type.value) + '"' +
        (selected === type.value ? ' selected' : '') + '>' + esc(type.label) + '</option>';
    });
    return html;
  }

  function renderRecentActivities(activities) {
    const items = activities || [];
    const body = items.length
      ? '<ul class="recent">' + items.map(function (item) {
        const distance = Number(item.distance_m);
        const km = Number.isFinite(distance) && distance > 0
          ? (distance / 1000).toFixed(1) + ' km'
          : '距离未知';
        return (
          '<li class="recent__item" data-activity="' + esc(item.id) + '">' +
            '<div class="recent__meta">' +
              '<strong>' + esc(item.name || '跑步') + '</strong>' +
              '<span>' + esc(dateTimeLabel(item.started_at)) + ' · ' + esc(km) + '</span>' +
            '</div>' +
            '<label class="recent__type">' +
              '<span>课型</span>' +
              '<select class="recent__select js-run-type" data-activity="' + esc(item.id) + '">' +
                runTypeOptions(classificationType(item)) +
              '</select>' +
            '</label>' +
          '</li>'
        );
      }).join('') + '</ul>'
      : '<p class="muted">最近还没有跑步记录。</p>';

    return (
      '<article class="today__card">' +
        '<h2>最近训练</h2>' +
        '<p class="muted">课型可改，改完会用于今日检查。</p>' +
        body +
      '</article>'
    );
  }

  function renderNoPlan() {
    return (
      '<article class="today__card today__card--empty">' +
        '<h2>今天还没有计划</h2>' +
        '<p class="muted">上传一份计划，或让盒练先给一条今天的建议。</p>' +
        '<div class="today__actions">' +
          '<a class="btn" href="/plan">上传计划</a>' +
          '<button type="button" class="btn btn--ghost js-generate-today">生成今天</button>' +
        '</div>' +
      '</article>'
    );
  }

  function renderToday(payload, result, options) {
    const data = payload && typeof payload === 'object' ? payload : {};
    const session = data.session || null;
    const mode = data.mode || (session ? 'planned' : 'no_plan');
    const day = dateLabel(data.date);
    const parts = [
      '<header class="today__head">' +
        '<h1>今天</h1>' +
        (day ? '<p class="today__date">' + esc(day) + '</p>' : '') +
      '</header>',
    ];

    if (mode === 'no_plan' || !session) {
      parts.push(renderNoPlan());
    } else {
      if (mode === 'generated_today') {
        parts.push(
          '<p class="today__note">今天没有计划，这是根据最近训练生成的建议。' +
            '<a href="/plan">上传计划</a>可以获得更贴合的排课。</p>'
        );
      }
      const heading = sessionHeading(session);
      parts.push(
        '<article class="today__card today__card--hero">' +
          '<p class="today__eyebrow">' + (mode === 'generated_today' ? '今日建议' : '今日计划') + '</p>' +
          '<h2 class="today__session">' + esc(heading.label) +
            (heading.facts.length ? ' <span class="today__facts">' + esc(heading.facts.join(' · ')) + '</span>' : '') +
          '</h2>' +
          (data.plan && data.plan.name
            ? '<p class="today__plan-name">' + esc(data.plan.name) + '</p>'
            : '') +
          renderCheck(data.check) +
        '</article>'
      );
      parts.push(renderTodayPicks(data, result, options));
      parts.push(renderTodayActions(data));
    }

    parts.push(renderRecentActivities(data.recent_activities));
    return '<section class="today" aria-label="今天">' + parts.join('') + '</section>';
  }

  return {
    renderMatrix: renderMatrix,
    renderRecommendation: renderRecommendation,
    renderShoes: renderShoes,
    renderShoeMatch: renderShoeMatch,
    renderUnassigned: renderUnassigned,
    renderToday: renderToday,
  };
});
