(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BoxGridShoeAdapter = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const DEFAULT_TRAITS = {
    cushion: 3, stability: 3, propulsion: 2, responsiveness: 2, durability: 3, weight: 3,
  };
  const DEFAULT_SWEET = { fast: 300, slow: 360 };
  const DEFAULT_USABLE = { fast: 290, slow: 380 };

  const BRAND_WORDS = [
    '李宁', 'li-ning', 'lining', 'qiaodan', '乔丹', 'qiandan', 'anta', '安踏',
    'do-win', '多威', 'xtep', '特步', 'nike', 'puma', 'asics', '亚瑟士',
    '361°', '361º', '361', 'jordan', 'adidas', 'hoka', 'saucony', 'brooks',
  ];

  function normalizeName(value) {
    let text = String(value == null ? '' : value).toLowerCase();
    BRAND_WORDS.forEach(function (brand) {
      text = text.split(brand).join('');
    });
    return text
      .replace(/v(?=\d)/g, '')
      .replace(/\.0/g, '')
      .replace(/km/g, '公里')
      .replace(/[^0-9a-z\u4e00-\u9fa5]/g, '');
  }

  function commonPrefixLength(a, b) {
    let index = 0;
    while (index < a.length && index < b.length && a[index] === b[index]) index += 1;
    return index;
  }

  const PREFERENCES = {
    '飞影plaid2': { preferredFor: ['RACE'], topFor: ['RACE'] },
    '2000公里2代': { preferredFor: ['E'] },
    '柏油路霸2': { usageTags: ['通勤', '健身房'] },
    'c2026代': { preferredFor: ['LONG'], notFor: ['E'] },
    '飞影pb4': { preferredFor: ['LONG'] },
    '强风3tr': { preferredFor: ['RECOVERY'] },
    '强风2pro': { notFor: ['LONG', 'E'] },
    '一体成型3代': { notFor: ['R'] },
  };

  function findPreference(preferenceKey, nicknameKey) {
    if (PREFERENCES[preferenceKey]) return PREFERENCES[preferenceKey];
    const matches = Object.keys(PREFERENCES).filter(function (key) {
      if (!nicknameKey || key.length < 3) return false;
      return nicknameKey.indexOf(key) >= 0 ||
        (nicknameKey.length >= 4 && key.indexOf(nicknameKey) >= 0);
    });
    matches.sort(function (a, b) { return b.length - a.length; });
    return matches.length ? PREFERENCES[matches[0]] : {};
  }

  function finitePositive(value) {
    if (value == null || value === '' || typeof value === 'boolean') return null;
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : null;
  }

  function uniq(values) {
    const out = [];
    (values || []).forEach(function (value) {
      if (value != null && value !== '' && out.indexOf(value) < 0) out.push(value);
    });
    return out;
  }

  function findSpec(nickname, catalog) {
    const name = normalizeName(nickname);
    if (!name) return null;
    const list = catalog || [];
    const exact = list.find(function (spec) { return normalizeName(spec.name) === name; });
    if (exact) return exact;
    return list.find(function (spec) {
      const candidate = normalizeName(spec.name);
      if (!candidate) return false;
      if (candidate.includes(name) || name.includes(candidate)) return true;
      const prefix = commonPrefixLength(name, candidate);
      return prefix >= Math.max(4, Math.floor(Math.min(name.length, candidate.length) * 0.8));
    }) || null;
  }

  function toEngineShoe(apiShoe, catalog) {
    const authoritative = apiShoe.model && apiShoe.model.spec ? apiShoe.model.spec : null;
    const spec = authoritative || findSpec(apiShoe.nickname, catalog) || {};
    const preferenceKey = normalizeName(spec.name || apiShoe.nickname);
    const preference = findPreference(preferenceKey, normalizeName(apiShoe.nickname));
    const scenePreference = authoritative
      ? { topFor: preference.topFor, preferredFor: [], notFor: [], usageTags: [] }
      : preference;
    const traitKeys = [
      'cushion', 'stability', 'propulsion', 'responsiveness', 'durability', 'weight',
    ];
    const authoritativeTraits = authoritative && spec.traits
      && typeof spec.traits === 'object' ? spec.traits : null;
    const completeTraits = authoritativeTraits && traitKeys.every(function (key) {
      return typeof authoritativeTraits[key] === 'number'
        && Number.isFinite(authoritativeTraits[key]);
    });
    const backendRecommendable = authoritative && apiShoe.model
      && typeof apiShoe.model.recommendable === 'boolean'
      ? apiShoe.model.recommendable
      : null;
    const recommendable = authoritative
      ? (backendRecommendable === null ? !!completeTraits : backendRecommendable)
      : true;
    const rejected = apiShoe.rejected_match && typeof apiShoe.rejected_match === 'object'
      ? apiShoe.rejected_match
      : null;
    const rejectedBlocked = !authoritative && rejected && rejected.recommendable === false;
    const rejectedReasons = rejectedBlocked
      ? (Array.isArray(rejected.exclusion_reasons) && rejected.exclusion_reasons.length
        ? rejected.exclusion_reasons : ['型号置信度低'])
      : [];
    const manualLifeInvalid = !!(apiShoe.life_km_manual
      && finitePositive(apiShoe.life_km) === null);
    const recommendationReasons = (authoritative && apiShoe.model
      ? (apiShoe.model.exclusion_reasons || [])
      : rejectedReasons).slice();
    if (manualLifeInvalid && recommendationReasons.indexOf('个人寿命无效') < 0) {
      recommendationReasons.push('个人寿命无效');
    }
    const preferredFor = uniq((spec.preferredFor || []).concat(scenePreference.preferredFor || []));
    const notFor = uniq((spec.notFor || []).concat(scenePreference.notFor || []));
    const mileage = apiShoe.display_km != null
      ? apiShoe.display_km
      : (apiShoe.computed_km || 0);

    const lifeKm = manualLifeInvalid
      ? null
      : (apiShoe.life_km_manual
        ? finitePositive(apiShoe.life_km)
        : (authoritative ? finitePositive(spec.lifeKm)
          : (finitePositive(spec.lifeKm) || finitePositive(apiShoe.life_km) || 650)));
    const effectiveLifeKm = apiShoe.life_km_manual
      ? null
      : finitePositive(spec.effectiveLifeKm);

    return {
      id: apiShoe.id,
      name: apiShoe.nickname,
      nickname: apiShoe.nickname,
      brand: spec.brand || '',
      category: spec.category || 'C',
      surface: spec.surface || 'road',
      mileage: mileage,
      lifeKm: lifeKm,
      effectiveLifeKm: effectiveLifeKm,
      paceSweet: authoritative ? (spec.paceSweet || null) : (spec.paceSweet || DEFAULT_SWEET),
      paceUsable: authoritative ? (spec.paceUsable || null) : (spec.paceUsable || DEFAULT_USABLE),
      maxDistanceKm: authoritative
        ? (spec.maxDistanceKm == null ? null : spec.maxDistanceKm)
        : (spec.maxDistanceKm || 42),
      minCadence: spec.minCadence || null,
      traits: authoritative ? authoritativeTraits : (spec.traits || DEFAULT_TRAITS),
      specIncomplete: authoritative
        ? (!recommendable || manualLifeInvalid)
        : (!!rejectedBlocked || manualLifeInvalid),
      recommendationReasons: recommendationReasons,
      notFor: notFor,
      preferredFor: preferredFor,
      topFor: uniq((spec.topFor || []).concat(preference.topFor || [])),
      usageTags: uniq((spec.usageTags || []).concat(scenePreference.usageTags || [])),
      matchStatus: authoritative ? 'matched' : 'unmatched',
      rating: apiShoe.rating || spec.rating || 3,
      retired: apiShoe.status === 'retired',
      display_km: apiShoe.display_km,
      computed_km: apiShoe.computed_km,
      provider_km: apiShoe.provider_km,
      mileage_delta_km: apiShoe.mileage_delta_km,
      mileage_conflict: apiShoe.mileage_conflict,
      remaining_km: apiShoe.remaining_km,
      life_km: apiShoe.life_km,
      status: apiShoe.status,
    };
  }

  function toEngineShoes(apiShoes, catalog) {
    return (apiShoes || []).map(function (shoe) {
      return toEngineShoe(shoe, catalog);
    });
  }

  return {
    toEngineShoe: toEngineShoe,
    toEngineShoes: toEngineShoes,
  };
});
