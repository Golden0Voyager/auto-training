// 由 scripts/sync-shared.sh 从 assets/seed.js 复制，不要手改这个文件
/* ============================================================================
 * seed.js — 种子数据
 * 来源：
 *   档案/体成分 —— archive/InBody-20261117.csv（InBody 260S，2026-11-16）
 *   PB —— Garmin personal_records（2026-11-18 拉取）
 *   鞋库 —— S26-27_跑鞋装备知识库.md + Garmin gear 实测里程（2026-11-23）
 *   恢复 —— Garmin training_status（2026-11-18）
 *   锚点 —— S26-27_南宁马拉松训练执行台账.md W1（11.15 24km 渐速跑末段）
 *
 * 配速字段全为「秒/公里」。traits 为 1–5 分主观评级。
 * ========================================================================== */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Seed = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const P = (s) => { const m = s.split(':'); return +m[0] * 60 + +m[1]; };

  return {
    version: 3,

    profile: {
      name: 'Haining',
      heightCm: 182,
      weightKg: 73.5,
      bodyFatPct: 15.8,
      skeletalMuscleKg: 35.0,
      bodyFatKg: 11.6,
      smi: 8.4,
      bmi: 22.2,
      restingHR: 44,
      maxHR: 183,
      lthr: 166,
      cadence: 181,
      vo2maxGarmin: 56,
      overPronation: false,
      targetWeightKg: 72.0,
      notes: '体成分取自 InBody 260S（2026-11-16）。Garmin 体脂读数 17.0% 与 InBody 15.8% 口径不同，以 InBody 为准。',

      /**
       * 实测配速锚点。VDOT 是人群平均模型，对这个跑者会失真：
       * 从 MP 4:15 反算 VDOT 54.2 会把 E 配速推出 4:41（实测 E 课 5:20 心率才 142），
       * 而按 PB 反算 VDOT 49 又会把 M 配速压到 4:26（实测可守 4:13）。
       * 说明他的耐力曲线偏离标准模型 —— 这种时候以实测区间为准，模型只作兜底。
       * 来源：S26-27_南宁马拉松训练方案-定稿.md 第三节「强度区间锚点」。
       */
      paceOverrides: {
        R: { fast: P('5:35'), slow: P('6:00') },
        E: { fast: P('5:10'), slow: P('5:30') },
        M: { fast: P('4:12'), slow: P('4:15') },
        T: { fast: P('4:05'), slow: P('4:08') },
        I: { fast: P('3:45'), slow: P('3:50') },
      },
    },

    pbs: [
      { distance: '5k', timeSec: 20 * 60 + 49, date: '2025-10-13', source: 'Garmin PR', note: '漢森 Z4P 14K 中段' },
      { distance: '10k', timeSec: 43 * 60 + 52, date: '2025-12-14', source: 'Garmin PR', note: '福州市，训练跑' },
      { distance: 'half', timeSec: 93 * 60 + 31, date: '2025-12-13', source: 'Garmin PR', note: '福州市' },
      { distance: 'marathon', timeSec: 3 * 3600 + 9 * 60 + 15, date: '2025-12-13', source: 'Garmin PR', note: '福州市，一年前' },
    ],

    // 实测锚点：比一年前的 PB 更能代表当前能力
    anchor: {
      kind: 'mp',
      paceSec: P('4:15'),
      avgHr: 162,
      date: '2026-11-15',
      note: '24km 渐速跑末段 5km @4:15，心率 162（心率带）',
    },

    recovery: {
      date: '2026-11-18',
      hrv: 46,
      hrvBaselineLow: 49,
      hrvBaselineHigh: 66,
      restingHR: 45,
      trainingStatus: 'Unproductive',
      readinessScore: 53,
      sleepScore: 74,
      acuteLoad: 725,
      loadFocus: { aerobicLow: 1181, aerobicHigh: 992, anaerobic: 132, focusPhrase: 'ANAEROBIC_SHORTAGE' },
      note: 'HRV 周均 43ms 连续 6 天低于下限，11-18 回升至 46。负荷焦点：无氧缺口。',
    },

    planCfg: {
      raceDate: '2026-12-20',
      raceName: '南宁马拉松',
      raceDistance: 'marathon',
      targetTimeSec: 2 * 3600 + 58 * 60 + 30,
      startDate: '2026-11-17',
      startWeeklyKm: 48,
      runDays: 5,
      longRunCap: 32,
    },

    bodyHistory: [
      { date: '2025-10-27', weightKg: 71.0, skeletalMuscleKg: 34.9, bodyFatKg: 9.4, bodyFatPct: 13.3, smi: 8.2, bmr: 1700 },
      { date: '2026-10-11', weightKg: 73.2, skeletalMuscleKg: 34.9, bodyFatKg: 12.5, bodyFatPct: 17.1, smi: null, bmr: 1681 },
      { date: '2026-10-29', weightKg: 73.5, skeletalMuscleKg: 34.9, bodyFatKg: 11.7, bodyFatPct: 15.9, smi: 8.3, bmr: 1705 },
      { date: '2026-11-16', weightKg: 73.5, skeletalMuscleKg: 35.0, bodyFatKg: 11.6, bodyFatPct: 15.8, smi: 8.4, bmr: 1707 },
    ],

    shoes: [
      {
        id: 'plaid2', name: '飞影 Plaid 2.0', brand: 'Qiaodan', category: 'A', surface: 'road',
        size: 43, price: 224, rating: 5, weightG: 220, drop: 7, stackF: 30, stackR: 37,
        mileage: 0, lifeKm: 650, effectiveLifeKm: null,
        paceSweet: { fast: P('3:30'), slow: P('4:30') },
        paceUsable: { fast: P('3:25'), slow: P('4:45') },
        maxDistanceKm: 42, minCadence: 185,
        traits: { cushion: 4, stability: 3, propulsion: 5, responsiveness: 5, durability: 4, weight: 5 },
        notFor: [],
        note: '95% 回弹，全库最强。驾驭门槛高：需步频 ≥185、全马 330 内。宽脚/低足弓会顶足弓。',
      },
      {
        id: 'pb4', name: '飞影 PB 4.0', brand: 'Qiaodan', category: 'A', surface: 'road',
        size: 43, price: 279, rating: 5, weightG: 196, drop: 7, stackF: 27, stackR: 34,
        mileage: 178.6, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: { fast: P('4:00'), slow: P('5:30') },
        paceUsable: { fast: P('3:55'), slow: P('5:40') },
        maxDistanceKm: 42, minCadence: null,
        traits: { cushion: 4, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 },
        notFor: [],
        note: '舒适度与足弓支撑顶级，推进感平庸。能快能慢（4:00–5:30）。外翻跑者不推荐，后跟磨脚踝需穿厚袜。',
      },
      {
        id: 'c202v6', name: 'C202 6代', brand: 'Anta', category: 'B', surface: 'road',
        size: 43, price: 118, rating: 5, weightG: 220, drop: 6, stackF: 27, stackR: 33,
        mileage: 24.0, lifeKm: 650, effectiveLifeKm: null,
        paceSweet: { fast: P('4:30'), slow: P('5:30') },
        paceUsable: { fast: P('4:00'), slow: P('6:00') },
        maxDistanceKm: 42, minCadence: null,
        traits: { cushion: 4, stability: 5, propulsion: 3, responsiveness: 3, durability: 3, weight: 4 },
        notFor: [],
        note: '稳定性第一梯队，30km 不塌，足外翻可穿。脚感偏硬（初上脚像踩板砖）。官方定位最易驾驭的通用款，不是竞速款。',
      },
      {
        id: 'paoba3', name: '跑吧 3.0', brand: 'Do-win', category: 'B', surface: 'road',
        size: 42, price: 152, rating: 4, weightG: 207, drop: 8, stackF: 26, stackR: 34,
        mileage: 183.2, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: { fast: P('4:00'), slow: P('5:00') },
        paceUsable: { fast: P('3:55'), slow: P('5:20') },
        maxDistanceKm: 21, minCadence: null,
        traits: { cushion: 3, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 },
        notFor: [],
        note: '性价比核心，207g 全库第二轻。鞋面强度差（过弯外侧空出），门槛高需 5:20 以内，21km 以上不用。',
      },
      {
        id: 'qf2pro', name: '强风2 PRO', brand: 'Qiaodan', category: 'B', surface: 'road',
        size: 42.5, price: 107, rating: 3, weightG: 224, drop: 9.5, stackF: 23.5, stackR: 33,
        mileage: 253.8, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: { fast: P('4:30'), slow: P('5:30') },
        paceUsable: { fast: P('3:30'), slow: P('7:00') },
        maxDistanceKm: 21, minCadence: null,
        traits: { cushion: 2, stability: 5, propulsion: 3, responsiveness: 3, durability: 4, weight: 4 },
        notFor: [],
        note: '硬质稳定的低门槛碳板，稳定性与耐磨是卖点，硬是唯一槽点。9.5mm 落差，跟腱偏紧者慎用。',
      },
      {
        id: 'yttc3', name: '一体成型 3代', brand: 'Xtep', category: 'C', surface: 'road',
        size: 42.5, price: 140, rating: 4, weightG: 249, drop: 7, stackF: 22, stackR: 29,
        mileage: 0, lifeKm: 800, effectiveLifeKm: null,
        paceSweet: { fast: P('4:30'), slow: P('6:30') },
        paceUsable: { fast: P('4:20'), slow: P('6:45') },
        maxDistanceKm: 25, minCadence: null,
        traits: { cushion: 3, stability: 3, propulsion: 2, responsiveness: 3, durability: 2, weight: 4 },
        notFor: [],
        note: '平价竞训鞋该有的样子：轻、透气、前后掌分离。鞋面偏薄不适合窄脚，大底不耐磨。尺码偏大。',
      },
      {
        id: 'ct7', name: '李宁赤兔 7', brand: 'Li-Ning', category: 'C', surface: 'road',
        size: 42, price: 127, rating: 3, weightG: 255, drop: 6, stackF: 18, stackR: 26,
        mileage: 306.8, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: { fast: P('4:30'), slow: P('6:30') },
        paceUsable: { fast: P('4:20'), slow: P('6:45') },
        maxDistanceKm: 15, minCadence: null,
        traits: { cushion: 4, stability: 4, propulsion: 1, responsiveness: 2, durability: 5, weight: 2 },
        notFor: [],
        note: 'PROBAR LOC 足弓支撑，抗扭好、耐磨。回弹弱（无䨻中底），255g 全库最重。10km 以上中底变软塌。',
      },
      {
        id: 'qf3tr', name: '强风3 TR', brand: 'Qiaodan', category: 'C', surface: 'road',
        size: 42.5, price: 136, rating: 4, weightG: 250, drop: 6, stackF: 23, stackR: 31,
        mileage: 442.6, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: { fast: P('5:30'), slow: P('7:00') },
        paceUsable: { fast: P('5:10'), slow: P('7:30') },
        maxDistanceKm: 10, minCadence: null,
        traits: { cushion: 4, stability: 2, propulsion: 1, responsiveness: 2, durability: 3, weight: 3 },
        notFor: [],
        note: '⚠️ 已 68.8% 磨损，超期服役。稳定性是最大短板（软泡棉+内侧偏置）。社区共识「10km 以内最可靠」，建议降级通勤。',
      },
      {
        id: 'bylb2', name: '柏油路霸 2', brand: 'Anta', category: 'D', surface: 'road',
        size: 43, price: 163, rating: 5, weightG: 225, drop: 6, stackF: 22.5, stackR: 28.5,
        mileage: 0, lifeKm: 643, effectiveLifeKm: 300,
        paceSweet: { fast: P('3:40'), slow: P('5:30') },
        paceUsable: { fast: P('3:35'), slow: P('5:50') },
        maxDistanceKm: 6, minCadence: null,
        traits: { cushion: 2, stability: 3, propulsion: 2, responsiveness: 5, durability: 1, weight: 4 },
        notFor: [],
        preferredFor: ['STRIDES'],
        note: '薄底 28.5mm 全库最薄，宽楦，贴地响应最好。大底实测 300km 内报废（124km 就有人磨穿），只适合短距离速度课。',
      },
      {
        id: 'dw6', name: '多威六边形', brand: 'Do-win', category: 'D', surface: 'road',
        size: 42, price: 99, rating: 4, weightG: 230, drop: 6, stackF: 26, stackR: 32,
        mileage: 26.2, lifeKm: 1000, effectiveLifeKm: null,
        paceSweet: { fast: P('4:30'), slow: P('6:30') },
        paceUsable: { fast: P('4:20'), slow: P('6:45') },
        maxDistanceKm: 15, minCadence: null,
        traits: { cushion: 3, stability: 2, propulsion: 2, responsiveness: 3, durability: 4, weight: 4 },
        notFor: [],
        note: '中底同价位最好（韧中带软），但后掌稳定性很一般、无足弓支撑。名字是六边形，实际是五版堆量鞋。',
      },
      {
        id: 'xk2000', name: '2000公里 2代', brand: 'Xtep', category: 'E', surface: 'road',
        size: 42, price: 155, rating: 4, weightG: 250, drop: 6.5, stackF: 17.5, stackR: 24,
        mileage: 91.6, lifeKm: 1000, effectiveLifeKm: null,
        paceSweet: { fast: P('4:30'), slow: P('6:30') },
        paceUsable: { fast: P('4:20'), slow: P('6:45') },
        maxDistanceKm: 20, minCadence: null,
        traits: { cushion: 2, stability: 3, propulsion: 1, responsiveness: 2, durability: 5, weight: 3 },
        notFor: ['R'],
        note: '耐磨是最大长板，但中底 1000km 先到期。15km 后脚感变硬，多次反馈脚麻。不做恢复课、不做长距离。',
      },
      {
        id: 'typrov2', name: '探野 PRO V2', brand: 'Anta', category: 'T', surface: 'trail',
        size: 43, price: 203, rating: 5, weightG: null, drop: null, stackF: null, stackR: null,
        mileage: 0, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: null, paceUsable: null, maxDistanceKm: 25, minCadence: null,
        traits: { cushion: 4, stability: 4, propulsion: 2, responsiveness: 2, durability: 4, weight: 2 },
        notFor: [],
        note: 'Vibram MegaGrip 大底，湿地抓地第一梯队。15–25km 单日轻越野。不上公路。',
      },
      {
        id: 'ty1', name: '探野 1代', brand: 'Anta', category: 'T', surface: 'trail',
        size: 42.5, price: 308, rating: 4, weightG: null, drop: null, stackF: null, stackR: null,
        mileage: 193.7, lifeKm: 643, effectiveLifeKm: null,
        paceSweet: null, paceUsable: null, maxDistanceKm: 25, minCadence: null,
        traits: { cushion: 2, stability: 4, propulsion: 1, responsiveness: 1, durability: 5, weight: 1 },
        notFor: [],
        note: '⚠️ 磨损 60%（文档口径），自研橡胶湿地不如 V 底。接近退役，建议降级郊野徒步。',
      },
    ],
  };
});
