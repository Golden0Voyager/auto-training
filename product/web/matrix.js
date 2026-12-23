(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('../../assets/engine.js'));
  else root.BoxGridMatrix = factory(root.Engine);
})(typeof self !== 'undefined' ? self : this, function (Engine) {
  'use strict';

  const ROLE_DEFS = [
    { key: 'RACE', label: '比赛', type: 'RACE', distanceKm: 42.195, paceKey: 'M' },
    { key: 'SPEED', label: '速度', type: 'T', distanceKm: 8, paceKey: 'T' },
    { key: 'LONG', label: '长距离', type: 'LONG', distanceKm: 24, paceKey: 'E' },
    { key: 'DAILY', label: '日常', type: 'E', distanceKm: 10, paceKey: 'E' },
    { key: 'RECOVERY', label: '恢复', type: 'R', distanceKm: 6, paceKey: 'E' },
  ];

  function defaultPaces() {
    return Engine.pacesFromVDOT(50);
  }

  function optionsFor(profile) {
    return {
      cadence: profile && profile.cadence,
      overPronation: profile && profile.overpronation,
      recentShoeIds: [],
    };
  }

  function buildRoleSessions(profile) {
    const paces = (profile && profile.paces) || defaultPaces();
    const fallback = paces.E || defaultPaces().E;
    const sessions = {};
    ROLE_DEFS.forEach(function (def) {
      const pace = paces[def.paceKey] || fallback;
      sessions[def.key] = {
        type: def.type,
        distance: def.distanceKm,
        pace: { fast: pace.fast, slow: pace.slow },
      };
    });
    return sessions;
  }

  function buildMatrix(shoes, profile) {
    const sessions = buildRoleSessions(profile);
    const opts = optionsFor(profile);

    const roles = ROLE_DEFS.map(function (def) {
      const result = Engine.matchShoes(sessions[def.key], shoes || [], opts);
      const picks = (result.picks || []).slice(0, 2).map(function (pick) {
        return {
          shoe: pick.shoe,
          score: pick.score,
          reasons: pick.reasons || [],
          warnings: pick.warnings || [],
          wear: Engine.shoeWear(pick.shoe),
        };
      });
      const status = picks.length === 0 ? 'gap' : (picks[0].score < 60 ? 'weak' : 'covered');
      return {
        key: def.key,
        label: def.label,
        status: status,
        session: sessions[def.key],
        picks: picks,
        excluded: result.excluded || [],
      };
    });

    return { roles: roles, generated_at: new Date().toISOString() };
  }

  function recommendForSession(roleKey, shoes, profile) {
    const sessions = buildRoleSessions(profile);
    if (!sessions[roleKey]) throw new Error('unknown role: ' + roleKey);
    return Engine.matchShoes(sessions[roleKey], shoes || [], optionsFor(profile));
  }

  return {
    ROLE_DEFS: ROLE_DEFS,
    defaultPaces: defaultPaces,
    buildRoleSessions: buildRoleSessions,
    buildMatrix: buildMatrix,
    recommendForSession: recommendForSession,
  };
});
