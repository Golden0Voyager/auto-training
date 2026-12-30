/* 通用演示种子数据：仅用于示例与测试，非真实用户数据。 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Seed = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  return {
  "version": 3,
  "profile": {
    "name": "DemoRunner",
    "heightCm": 175,
    "weightKg": 70.0,
    "bodyFatPct": 18.0,
    "skeletalMuscleKg": 32.0,
    "bodyFatKg": 12.6,
    "smi": 7.8,
    "bmi": 22.9,
    "restingHR": 52,
    "maxHR": 188,
    "lthr": 158,
    "cadence": 176,
    "vo2maxGarmin": 48,
    "overPronation": false,
    "targetWeightKg": 68.0,
    "notes": "通用演示档案，非真实用户数据。",
    "paceOverrides": {
      "R": {
        "fast": 340,
        "slow": 370
      },
      "E": {
        "fast": 300,
        "slow": 325
      },
      "M": {
        "fast": 280,
        "slow": 288
      },
      "T": {
        "fast": 260,
        "slow": 266
      },
      "I": {
        "fast": 230,
        "slow": 236
      }
    }
  },
  "pbs": [
    {
      "distance": "5k",
      "timeSec": 1320,
      "date": "2026-03-01",
      "source": "演示数据",
      "note": "通用示例成绩"
    },
    {
      "distance": "10k",
      "timeSec": 2700,
      "date": "2026-05-10",
      "source": "演示数据",
      "note": "通用示例成绩"
    },
    {
      "distance": "half",
      "timeSec": 6000,
      "date": "2026-08-16",
      "source": "演示数据",
      "note": "通用示例成绩"
    },
    {
      "distance": "marathon",
      "timeSec": 12600,
      "date": "2026-11-01",
      "source": "演示数据",
      "note": "通用示例成绩"
    }
  ],
  "anchor": {
    "kind": "mp",
    "paceSec": 295,
    "avgHr": 152,
    "date": "2026-12-06",
    "note": "演示配速锚点"
  },
  "recovery": {
    "date": "2026-12-07",
    "hrv": 56,
    "hrvBaselineLow": 50,
    "hrvBaselineHigh": 64,
    "restingHR": 52,
    "trainingStatus": "Productive",
    "readinessScore": 72,
    "sleepScore": 80,
    "acuteLoad": 460,
    "loadFocus": {
      "aerobicLow": 900,
      "aerobicHigh": 700,
      "anaerobic": 80,
      "focusPhrase": "BALANCED"
    },
    "note": "通用演示恢复状态"
  },
  "planCfg": {
    "raceDate": "2027-02-07",
    "raceName": "示例马拉松",
    "raceDistance": "marathon",
    "targetTimeSec": 12600,
    "startDate": "2027-01-05",
    "startWeeklyKm": 40,
    "runDays": 5,
    "longRunCap": 28
  },
  "bodyHistory": [
    {
      "date": "2026-08-01",
      "weightKg": 72.0,
      "skeletalMuscleKg": 31.8,
      "bodyFatKg": 14.0,
      "bodyFatPct": 19.4,
      "smi": 7.7,
      "bmr": 1650
    },
    {
      "date": "2026-09-01",
      "weightKg": 71.5,
      "skeletalMuscleKg": 31.9,
      "bodyFatKg": 13.5,
      "bodyFatPct": 18.9,
      "smi": 7.7,
      "bmr": 1660
    },
    {
      "date": "2026-10-01",
      "weightKg": 71.0,
      "skeletalMuscleKg": 32.0,
      "bodyFatKg": 13.1,
      "bodyFatPct": 18.5,
      "smi": 7.8,
      "bmr": 1665
    },
    {
      "date": "2026-11-01",
      "weightKg": 70.0,
      "skeletalMuscleKg": 32.0,
      "bodyFatKg": 12.6,
      "bodyFatPct": 18.0,
      "smi": 7.8,
      "bmr": 1670
    }
  ],
  "shoes": [
    {
      "id": "plaid2",
      "name": "飞影 Plaid 2.0",
      "brand": "Qiaodan",
      "category": "A",
      "surface": "road",
      "size": 43,
      "weightG": 220,
      "drop": 7,
      "stackF": 30,
      "stackR": 37,
      "lifeKm": 650,
      "paceSweet": {
        "fast": 210,
        "slow": 270
      },
      "paceUsable": {
        "fast": 205,
        "slow": 285
      },
      "maxDistanceKm": 42,
      "minCadence": 185,
      "traits": {
        "cushion": 4,
        "stability": 3,
        "propulsion": 5,
        "responsiveness": 5,
        "durability": 4,
        "weight": 5
      },
      "price": 224,
      "rating": 4,
      "mileage": 20,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "pb4",
      "name": "飞影 PB 4.0",
      "brand": "Qiaodan",
      "category": "A",
      "surface": "road",
      "size": 43,
      "weightG": 196,
      "drop": 7,
      "stackF": 27,
      "stackR": 34,
      "lifeKm": 643,
      "paceSweet": {
        "fast": 240,
        "slow": 330
      },
      "paceUsable": {
        "fast": 235,
        "slow": 340
      },
      "maxDistanceKm": 42,
      "minCadence": null,
      "traits": {
        "cushion": 4,
        "stability": 3,
        "propulsion": 3,
        "responsiveness": 3,
        "durability": 4,
        "weight": 5
      },
      "price": 279,
      "rating": 4,
      "mileage": 120,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "c202v6",
      "name": "C202 6代",
      "brand": "Anta",
      "category": "B",
      "surface": "road",
      "size": 43,
      "weightG": 220,
      "drop": 6,
      "stackF": 27,
      "stackR": 33,
      "lifeKm": 650,
      "paceSweet": {
        "fast": 270,
        "slow": 330
      },
      "paceUsable": {
        "fast": 240,
        "slow": 360
      },
      "maxDistanceKm": 42,
      "minCadence": null,
      "traits": {
        "cushion": 4,
        "stability": 5,
        "propulsion": 3,
        "responsiveness": 3,
        "durability": 3,
        "weight": 4
      },
      "price": 118,
      "rating": 4,
      "mileage": 80,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "paoba3",
      "name": "跑吧 3.0",
      "brand": "Do-win",
      "category": "B",
      "surface": "road",
      "size": 42,
      "weightG": 207,
      "drop": 8,
      "stackF": 26,
      "stackR": 34,
      "lifeKm": 643,
      "paceSweet": {
        "fast": 240,
        "slow": 300
      },
      "paceUsable": {
        "fast": 235,
        "slow": 320
      },
      "maxDistanceKm": 21,
      "minCadence": null,
      "traits": {
        "cushion": 3,
        "stability": 3,
        "propulsion": 3,
        "responsiveness": 3,
        "durability": 4,
        "weight": 5
      },
      "price": 152,
      "rating": 4,
      "mileage": 40,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "qf2pro",
      "name": "强风2 PRO",
      "brand": "Qiaodan",
      "category": "B",
      "surface": "road",
      "size": 42.5,
      "weightG": 224,
      "drop": 9.5,
      "stackF": 23.5,
      "stackR": 33,
      "lifeKm": 643,
      "paceSweet": {
        "fast": 270,
        "slow": 330
      },
      "paceUsable": {
        "fast": 210,
        "slow": 420
      },
      "maxDistanceKm": 21,
      "minCadence": null,
      "traits": {
        "cushion": 2,
        "stability": 5,
        "propulsion": 3,
        "responsiveness": 3,
        "durability": 4,
        "weight": 4
      },
      "price": 107,
      "rating": 4,
      "mileage": 160,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "yttc3",
      "name": "一体成型 3代",
      "brand": "Xtep",
      "category": "C",
      "surface": "road",
      "size": 42.5,
      "weightG": 249,
      "drop": 7,
      "stackF": 22,
      "stackR": 29,
      "lifeKm": 800,
      "paceSweet": {
        "fast": 270,
        "slow": 390
      },
      "paceUsable": {
        "fast": 260,
        "slow": 405
      },
      "maxDistanceKm": 25,
      "minCadence": null,
      "traits": {
        "cushion": 3,
        "stability": 3,
        "propulsion": 2,
        "responsiveness": 3,
        "durability": 2,
        "weight": 4
      },
      "price": 140,
      "rating": 4,
      "mileage": 30,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "ct7",
      "name": "李宁赤兔 7",
      "brand": "Li-Ning",
      "category": "C",
      "surface": "road",
      "size": 42,
      "weightG": 255,
      "drop": 6,
      "stackF": 18,
      "stackR": 26,
      "lifeKm": 643,
      "paceSweet": {
        "fast": 270,
        "slow": 390
      },
      "paceUsable": {
        "fast": 260,
        "slow": 405
      },
      "maxDistanceKm": 15,
      "minCadence": null,
      "traits": {
        "cushion": 4,
        "stability": 4,
        "propulsion": 1,
        "responsiveness": 2,
        "durability": 5,
        "weight": 2
      },
      "price": 127,
      "rating": 4,
      "mileage": 90,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "qf3tr",
      "name": "强风3 TR",
      "brand": "Qiaodan",
      "category": "C",
      "surface": "road",
      "size": 42.5,
      "weightG": 250,
      "drop": 6,
      "stackF": 23,
      "stackR": 31,
      "lifeKm": 643,
      "paceSweet": {
        "fast": 330,
        "slow": 420
      },
      "paceUsable": {
        "fast": 310,
        "slow": 450
      },
      "maxDistanceKm": 10,
      "minCadence": null,
      "traits": {
        "cushion": 4,
        "stability": 2,
        "propulsion": 1,
        "responsiveness": 2,
        "durability": 3,
        "weight": 3
      },
      "price": 136,
      "rating": 4,
      "mileage": 200,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "bylb2",
      "name": "柏油路霸 2",
      "brand": "Anta",
      "category": "D",
      "surface": "road",
      "size": 43,
      "weightG": 225,
      "drop": 6,
      "stackF": 22.5,
      "stackR": 28.5,
      "lifeKm": 643,
      "paceSweet": {
        "fast": 220,
        "slow": 330
      },
      "paceUsable": {
        "fast": 215,
        "slow": 350
      },
      "maxDistanceKm": 6,
      "minCadence": null,
      "traits": {
        "cushion": 2,
        "stability": 3,
        "propulsion": 2,
        "responsiveness": 5,
        "durability": 1,
        "weight": 4
      },
      "price": 163,
      "rating": 4,
      "mileage": 60,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "dw6",
      "name": "多威六边形",
      "brand": "Do-win",
      "category": "D",
      "surface": "road",
      "size": 42,
      "weightG": 230,
      "drop": 6,
      "stackF": 26,
      "stackR": 32,
      "lifeKm": 1000,
      "paceSweet": {
        "fast": 270,
        "slow": 390
      },
      "paceUsable": {
        "fast": 260,
        "slow": 405
      },
      "maxDistanceKm": 15,
      "minCadence": null,
      "traits": {
        "cushion": 3,
        "stability": 2,
        "propulsion": 2,
        "responsiveness": 3,
        "durability": 4,
        "weight": 4
      },
      "price": 99,
      "rating": 4,
      "mileage": 15,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "xk2000",
      "name": "2000公里 2代",
      "brand": "Xtep",
      "category": "E",
      "surface": "road",
      "size": 42,
      "weightG": 250,
      "drop": 6.5,
      "stackF": 17.5,
      "stackR": 24,
      "lifeKm": 1000,
      "paceSweet": {
        "fast": 270,
        "slow": 390
      },
      "paceUsable": {
        "fast": 260,
        "slow": 405
      },
      "maxDistanceKm": 20,
      "minCadence": null,
      "traits": {
        "cushion": 2,
        "stability": 3,
        "propulsion": 1,
        "responsiveness": 2,
        "durability": 5,
        "weight": 3
      },
      "price": 155,
      "rating": 4,
      "mileage": 50,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "typrov2",
      "name": "探野 PRO V2",
      "brand": "Anta",
      "category": "T",
      "surface": "trail",
      "size": 43,
      "weightG": null,
      "drop": null,
      "stackF": null,
      "stackR": null,
      "lifeKm": 643,
      "paceSweet": null,
      "paceUsable": null,
      "maxDistanceKm": 25,
      "minCadence": null,
      "traits": {
        "cushion": 4,
        "stability": 4,
        "propulsion": 2,
        "responsiveness": 2,
        "durability": 4,
        "weight": 2
      },
      "price": 203,
      "rating": 4,
      "mileage": 70,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    },
    {
      "id": "ty1",
      "name": "探野 1代",
      "brand": "Anta",
      "category": "T",
      "surface": "trail",
      "size": 42.5,
      "weightG": null,
      "drop": null,
      "stackF": null,
      "stackR": null,
      "lifeKm": 643,
      "paceSweet": null,
      "paceUsable": null,
      "maxDistanceKm": 25,
      "minCadence": null,
      "traits": {
        "cushion": 2,
        "stability": 4,
        "propulsion": 1,
        "responsiveness": 1,
        "durability": 5,
        "weight": 1
      },
      "price": 308,
      "rating": 4,
      "mileage": 10,
      "effectiveLifeKm": null,
      "notFor": [],
      "note": "演示里程与档案数据"
    }
  ]
};
});
