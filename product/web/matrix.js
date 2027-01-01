(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('../../assets/engine.js'));
  else root.BoxGridMatrix = factory(root.Engine);
})(typeof self !== 'undefined' ? self : this, function (Engine) {
  'use strict';

  const ROLE_DEFS = [
    { key: 'DAILY', label: '日常', type: 'E', distanceKm: 10, paceKey: 'E', desc: '10 km 轻松堆量，图舒服、百搭、耐造。' },
    { key: 'RECOVERY', label: '恢复', type: 'R', distanceKm: 6, paceKey: 'E', desc: '6 km 慢摇放松，要柔和缓震、别穿硬板。' },
    { key: 'LONG', label: '长距离', type: 'LONG', distanceKm: 24, paceKey: 'E', desc: '24 km 有氧长跑，考后程缓震和耐久。' },
    { key: 'TEMPO', label: '乳酸阈值', type: 'T', distanceKm: 8, paceKey: 'T', desc: '8 km 节奏/门槛跑，要稳要顺、能扛住整堂课。' },
    { key: 'SPEED', label: '速度', type: 'I', distanceKm: 4, paceKey: 'I', desc: '4 km 最大摄氧间歇，拼推进和回弹。' },
    { key: 'RACE', label: '比赛', type: 'RACE', distanceKm: 42.195, paceKey: 'M', desc: '赛日按目标配速跑，穿最对脚的那双。' },
  ];

  const RACE_DIST_KM = {
    '5k': 5, '10k': 10, '15k': 15, '20k': 20, 'half': 21.0975, 'hm': 21.0975,
    'full': 42.195, 'marathon': 42.195, '42k': 42.195,
  };

  const PLAN_ROLE_BY_TYPE = {
    race: 'RACE',
    interval: 'SPEED',
    tempo: 'TEMPO',
    long: 'LONG',
    easy: 'DAILY',
    recovery: 'RECOVERY',
  };

  function defaultPaces() {
    return Engine.pacesFromVDOT(50);
  }

  function optionsFor(profile) {
    return {
      cadence: profile && profile.cadence,
      overPronation: profile && profile.overpronation,
      recentShoeIds: [],
      paceFirst: true,
    };
  }

  function raceSession(profile, paces, fallback) {
    const goal = (profile && profile.goal) || {};
    const distKey = String(goal.race_distance == null ? '' : goal.race_distance).trim().toLowerCase();
    const distance = RACE_DIST_KM[distKey] || positiveNumber(goal.race_distance) || 42.195;
    const targetSeconds = paceFromText(goal.target_time);
    const mBand = paces.M || fallback;
    if (targetSeconds && distance > 0) {
      const secPerKm = targetSeconds / distance;
      if (secPerKm >= 120 && secPerKm <= 900) {
        return {
          type: 'RACE',
          distance: distance,
          pace: { fast: Math.round(secPerKm - 3), slow: Math.round(secPerKm + 3) },
        };
      }
    }
    return { type: 'RACE', distance: distance, pace: { fast: mBand.fast, slow: mBand.slow } };
  }

  function buildRoleSessions(profile) {
    const paces = (profile && profile.paces) || defaultPaces();
    const fallback = paces.E || defaultPaces().E;
    const sessions = {};
    ROLE_DEFS.forEach(function (def) {
      if (def.key === 'RACE') {
        sessions[def.key] = raceSession(profile, paces, fallback);
        return;
      }
      const pace = paces[def.paceKey] || fallback;
      sessions[def.key] = {
        type: def.type,
        distance: def.distanceKm,
        pace: def.key === 'RECOVERY'
          ? { fast: fallback.slow, slow: fallback.slow + 35 }
          : { fast: pace.fast, slow: pace.slow },
      };
    });
    return sessions;
  }

  function isTopFor(shoe, sessionType) {
    return !!(shoe && Array.isArray(shoe.topFor) && shoe.topFor.indexOf(sessionType) >= 0);
  }

  function isPromotedTop(pick, sessionType) {
    if (!isTopFor(pick.shoe, sessionType)) return false;
    const wornOut = pick.wear && pick.wear.pct >= 96;
    const offPace = pick.paceScore != null && pick.paceScore <= 0;
    return !wornOut && !offPace;
  }

  function usableShoes(shoes) {
    return (shoes || []).filter(function (shoe) {
      return !shoe.specIncomplete;
    });
  }

  function blockerReason(shoe) {
    const reasons = Array.isArray(shoe.recommendationReasons)
      ? shoe.recommendationReasons.filter(function (reason) {
        return typeof reason === 'string' && reason.trim();
      })
      : [];
    return reasons.length ? reasons.join('、') : '参数不完整，暂不参与推荐';
  }

  function matchShoes(session, shoes, opts) {
    const allShoes = shoes || [];
    const incomplete = allShoes.filter(function (shoe) {
      return shoe && shoe.specIncomplete;
    });
    const result = Engine.matchShoes(session, usableShoes(allShoes), opts);
    const excluded = (result.excluded || []).slice();
    const excludedIds = new Set();
    excluded.forEach(function (item) {
      if (item && item.shoe && item.shoe.id != null) excludedIds.add(String(item.shoe.id));
    });
    incomplete.forEach(function (shoe) {
      const id = shoe.id != null ? String(shoe.id) : null;
      if (id != null && excludedIds.has(id)) return;
      excluded.push({ shoe: shoe, reason: blockerReason(shoe) });
      if (id != null) excludedIds.add(id);
    });
    const order = new Map();
    const picks = (result.picks || []).map(function (pick, index) {
      const copy = Object.assign({}, pick);
      copy.reasons = isPromotedTop(pick, session.type) && (pick.reasons || []).indexOf('个人指定首选') === -1
        ? ['个人指定首选'].concat(pick.reasons || [])
        : (pick.reasons || []);
      order.set(copy, index);
      return copy;
    });
    picks.sort(function (a, b) {
      const atop = isPromotedTop(a, session.type) ? 0 : 1;
      const btop = isPromotedTop(b, session.type) ? 0 : 1;
      if (atop !== btop) return atop - btop;
      return order.get(a) - order.get(b);
    });
    return {
      picks: picks,
      excluded: excluded,
      note: result.note || '',
    };
  }

  function buildMatrix(shoes, profile) {
    const sessions = buildRoleSessions(profile);
    const opts = optionsFor(profile);

    const roles = ROLE_DEFS.map(function (def) {
      const result = matchShoes(sessions[def.key], shoes || [], opts);
      const picks = (result.picks || []).slice(0, 3).map(function (pick) {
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
        desc: def.desc,
        status: status,
        session: sessions[def.key],
        picks: picks,
        excluded: result.excluded || [],
      };
    });

    const primaryByShoe = new Map();
    roles.forEach(function (role) {
      const top = role.picks[0];
      if (!top || !top.shoe || top.shoe.id == null) return;
      const id = String(top.shoe.id);
      if (!primaryByShoe.has(id)) primaryByShoe.set(id, { shoe: top.shoe, roles: [] });
      primaryByShoe.get(id).roles.push({ key: role.key, label: role.label });
    });
    const redundancy = Array.from(primaryByShoe.values())
      .filter(function (entry) { return entry.roles.length > 1; })
      .sort(function (a, b) { return b.roles.length - a.roles.length; });

    return { roles: roles, redundancy: redundancy, generated_at: new Date().toISOString() };
  }

  function recommendForSession(roleKey, shoes, profile) {
    const sessions = buildRoleSessions(profile);
    if (!sessions[roleKey]) throw new Error('unknown role: ' + roleKey);
    return matchShoes(sessions[roleKey], shoes || [], optionsFor(profile));
  }

  function planType(planSession) {
    if (!planSession) return '';
    const candidates = [planSession.session_type, planSession.type];
    for (let index = 0; index < candidates.length; index += 1) {
      const value = candidates[index];
      if (typeof value === 'string' && value.trim()) {
        return value.trim().toLowerCase();
      }
    }
    return '';
  }

  function positiveNumber(value) {
    if (value == null || value === '' || typeof value === 'boolean') return null;
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : null;
  }

  function paceFromText(value) {
    const raw = String(value == null ? '' : value)
      .replace(/\s*(?:min\s*)?\/\s*(?:km|公里|千米)\s*$/i, '')
      .trim();
    if (!raw) return null;
    const normalized = raw
      .replace(/：/g, ':')
      .replace(/[’′']/g, ':')
      .replace(/[”″"]/g, '');
    const parts = normalized.split(':');
    if (parts.length !== 2 && parts.length !== 3) return null;
    const numbers = parts.map(Number);
    if (numbers.some(function (number) {
      return !Number.isFinite(number) || number < 0;
    })) return null;
    let seconds;
    if (numbers.length === 2) {
      if (numbers[1] >= 60) return null;
      seconds = numbers[0] * 60 + numbers[1];
    } else {
      if (numbers[1] >= 60 || numbers[2] >= 60) return null;
      seconds = numbers[0] * 3600 + numbers[1] * 60 + numbers[2];
    }
    return seconds > 0 ? Math.round(seconds) : null;
  }

  function paceNumber(value) {
    if (typeof value === 'number' && Number.isFinite(value) && value > 0) {
      return Math.round(value);
    }
    return paceFromText(value);
  }

  function parsePaceBand(value) {
    if (value && typeof value === 'object') {
      const fast = paceNumber(value.fast);
      const slow = paceNumber(value.slow);
      if (fast == null || slow == null) return null;
      return fast <= slow ? { fast: fast, slow: slow } : { fast: slow, slow: fast };
    }
    const raw = String(value == null ? '' : value).trim();
    if (!raw) return null;
    const tokens = raw.split(/\s*(?:-|–|—|~|～|至|到)\s*/).filter(Boolean);
    if (!tokens.length) return null;
    const parsed = tokens.map(paceFromText);
    if (parsed.some(function (number) { return number == null; })) return null;
    const fast = parsed[0];
    const slow = parsed.length > 1 ? parsed[1] : parsed[0];
    return fast <= slow ? { fast: fast, slow: slow } : { fast: slow, slow: fast };
  }

  function sessionForPlan(planSession, profile) {
    const type = planType(planSession);
    const roleKey = PLAN_ROLE_BY_TYPE[type];
    if (!roleKey) return null;
    const role = buildRoleSessions(profile)[roleKey];
    if (!role) return null;
    const distance = positiveNumber(planSession.distance_km);
    const pace = parsePaceBand(planSession.target_pace);
    return {
      type: role.type,
      distance: distance == null ? role.distance : distance,
      pace: pace || { fast: role.pace.fast, slow: role.pace.slow },
    };
  }

  function recommendForPlan(planSession, shoes, profile) {
    const session = sessionForPlan(planSession, profile);
    if (!session) {
      return { picks: [], excluded: [], note: '今天不用跑鞋' };
    }
    return matchShoes(session, shoes || [], optionsFor(profile));
  }

  return {
    ROLE_DEFS: ROLE_DEFS,
    PLAN_ROLE_BY_TYPE: PLAN_ROLE_BY_TYPE,
    defaultPaces: defaultPaces,
    matchShoes: matchShoes,
    buildRoleSessions: buildRoleSessions,
    buildMatrix: buildMatrix,
    recommendForSession: recommendForSession,
    sessionForPlan: sessionForPlan,
    recommendForPlan: recommendForPlan,
  };
});
