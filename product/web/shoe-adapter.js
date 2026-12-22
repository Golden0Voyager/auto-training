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
      .replace(/[^0-9a-z\u4e00-\u9fa5]/g, '');
  }

  function findSpec(nickname, catalog) {
    const name = normalizeName(nickname);
    if (!name) return null;
    const list = catalog || [];
    const exact = list.find(function (spec) { return normalizeName(spec.name) === name; });
    if (exact) return exact;
    return list.find(function (spec) {
      const candidate = normalizeName(spec.name);
      return candidate && (candidate.includes(name) || name.includes(candidate));
    }) || null;
  }

  function toEngineShoe(apiShoe, catalog) {
    const spec = findSpec(apiShoe.nickname, catalog) || {};
    const mileage = apiShoe.display_km != null
      ? apiShoe.display_km
      : (apiShoe.computed_km || 0);

    const lifeKm = apiShoe.life_km_manual
      ? apiShoe.life_km
      : (spec.lifeKm || apiShoe.life_km || 650);

    return {
      id: apiShoe.id,
      name: apiShoe.nickname,
      nickname: apiShoe.nickname,
      brand: spec.brand || '',
      category: spec.category || 'C',
      surface: spec.surface || 'road',
      mileage: mileage,
      lifeKm: lifeKm,
      effectiveLifeKm: spec.effectiveLifeKm || null,
      paceSweet: spec.paceSweet || DEFAULT_SWEET,
      paceUsable: spec.paceUsable || DEFAULT_USABLE,
      maxDistanceKm: spec.maxDistanceKm || 42,
      minCadence: spec.minCadence || null,
      traits: spec.traits || DEFAULT_TRAITS,
      notFor: spec.notFor || [],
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
