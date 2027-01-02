# 跑鞋 CSV 型号库与自动匹配 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用户输入品牌、系列名称、代际和可选版本后，后台从本地维护的 CSV 型号库返回唯一鞋款的参数、性能、场景、科技、泡棉、参考寿命与来源，并把该型号安全关联到用户鞋柜。

**Architecture:** 四张 UTF-8 CSV 是唯一人工维护源；启动时经完整校验后幂等导入 SQLite，运行查询只读 SQLite。型号匹配采用“结构化身份 → 唯一别名 → 仅推荐候选”的确定性流程；用户里程、尺码、购买信息仍属于 `user_shoes`，不写入共享 CSV。

**Tech Stack:** Python 3.12、FastAPI、SQLite、标准库 `csv/json/sqlite3/difflib`、Vanilla JS、原生 HTML 表单、pytest、Node `node:test`。

## Global Constraints

- 仓库：`/Users/hainingyu/Code/auto_training`；实施时在独立 worktree 中工作，禁止直接在 `main` 改代码。
- 仅使用项目现有依赖；CSV 解析、匹配、校验不得引入 pandas、fuzzywuzzy 或新 Web 库。
- Python 包管理只用 `uv`；Python 新代码和公共接口必须有类型标注。
- 一文件一提交，提交信息英文块在前、中文摘要在后；禁止 `git add .`。
- 四张 CSV 为 `shoe_models.csv`、`shoe_aliases.csv`、`shoe_measurements.csv`、`shoe_sources.csv`，采用 UTF-8、LF、逗号分隔；多值字段使用 `|`，禁止单元格内换行。
- 数值字段只存数字，单位在字段名中；配速统一为秒/公里；未知值留空，不能用 `0` 代替未知。
- `model_id` 是稳定 slug，不从 ID 解析品牌、系列或代际，不随配色、购买价、个人尺码或里程变化。
- `PRO / TR / SE / PB / GT` 属于 `variant`，不属于代际；同一名称对应多个版本时必须返回 `ambiguous`，不得静默取第一项。
- 模糊匹配只生成候选，不得自动绑定；未知型号返回 `not_found`，不得伪造正式鞋款参数。
- 六维评分是编辑判断，不是官方实验数据；`confidence`、来源类型和测量口径必须保留。
- Garmin `max_distance_km` 是提醒阈值，不等于厂商寿命；个人 `provider_km/computed_km/life_km_override` 不得回写共享型号库。
- `assets/seed.js` 的个人档案和非鞋款数据保留；共享鞋款权威源迁到本计划的 CSV。个人 `PREFERENCES` 迁移是独立任务，不在本计划顺手重构。
- 首批仅迁移现有 13 款（11 道路跑 + 2 款越野），不批量爬取、不虚构来源 URL、不扩到 60–100 款；验证闭环后再扩容。
- 不读取或提交 `.env`、真实 token、生产数据库；所有迁移验证使用临时测试库。真实数据库升级前必须单独备份并获明确授权。
- 参考设计：`docs/superpowers/specs/2026-12-17-shoe-matrix-v1-design.md` 第 6、7、8 节；静态内容来源为 `/Users/hainingyu/Code/docs/running/S26-27_跑鞋装备知识库.md` 与 `assets/seed.js`，旧 `archive/跑鞋装备清单.csv` 只作历史证据。

## Implementation Preparation

```bash
cd /Users/hainingyu/Code/auto_training
git status --short
git check-ignore -q .worktrees
git worktree add .worktrees/feat-shoe-catalog -b feat/shoe-catalog main
cd .worktrees/feat-shoe-catalog/product/server
uv sync
cd ../..
bash scripts/quality.sh
```

主 checkout 有未提交改动、分支已存在或 worktree 被占用时停止并询问，不能换名绕过。记录基线输出；既有 mypy 软失败与 bandit 提示单独归档，不能当成本功能失败，也不能借本任务修无关问题。

## File Map

- `product/server/boxgrid/shoe_catalog.py`：CSV 契约、校验、SQLite 导入、标准化、型号匹配和公开序列化。
- `product/server/boxgrid/data/shoe_catalog/*.csv`：随包发布的四张人工维护表。
- `product/server/boxgrid/schema.sql`：共享型号表、别名表、测量表、来源表和用户鞋关联字段。
- `product/server/boxgrid/db.py`：旧库补列、启动导入与既有用户鞋高置信度回填。
- `product/server/boxgrid/shoes.py`：用户鞋 CRUD、型号关联、Garmin 导入后链接、型号与里程组合输出。
- `product/server/boxgrid/api.py`：匹配查询与创建用户鞋接口。
- `product/server/boxgrid/cli.py`：`boxgrid catalog validate` 和 `boxgrid catalog import`。
- `product/web/shoe-adapter.js`：优先使用后端返回的正式 `model.spec`，旧未匹配鞋保留显式降级。
- `product/web/api.js`：匹配查询和创建用户鞋请求。
- `product/web/shoes.html`、`shoes.js`、`view.js`、`styles.css`：输入、候选确认、参数展示和添加鞋柜流程。
- `product/server/tests/test_shoe_catalog.py`、`test_shoe_catalog_api.py`、`test_shoes.py`：后端回归。
- `product/web/test/shoe-adapter.test.js`、`view.test.js`、`shoes.test.js`：前端回归。

## Data Contract

`shoe_models.csv` 的表头固定为：

```text
model_id,brand_id,brand_name,display_name,series,generation,variant,release_year,gender,surface,category,weight_g,weight_size,stack_heel_mm,stack_forefoot_mm,drop_mm,plate_type,plate_name,foam_tech,foam_material,foam_process,upper_tech,outsole_tech,energy_return_pct,pace_sweet_fast_s,pace_sweet_slow_s,pace_usable_fast_s,pace_usable_slow_s,max_distance_km,min_cadence,cushion,stability,propulsion,responsiveness,durability,weight_score,life_km_min,life_km_max,effective_life_km,life_basis,preferred_for,not_for,usage_tags,note,confidence,reviewed_at,schema_version
```

`shoe_aliases.csv`：

```text
model_id,brand_id,alias,alias_type,source_id
```

`shoe_measurements.csv`：

```text
model_id,size_system,size_value,weight_g,stack_heel_mm,stack_forefoot_mm,drop_mm,measurement_type,is_reference,source_id,note
```

`shoe_sources.csv`：

```text
model_id,source_id,field_name,source_type,citation,url,accessed_at,confidence,note
```

主表导入 SQLite 时，身份字段进入可查询列，其余字段映射为引擎兼容的 `spec_json`。公开结构示例：

```json
{
  "id": "qiaodan.pb4",
  "name": "飞影 PB 4.0",
  "brand": "Qiaodan",
  "category": "A",
  "surface": "road",
  "weightG": 196,
  "drop": 7,
  "stackF": 27,
  "stackR": 34,
  "lifeKm": 800,
  "effectiveLifeKm": null,
  "paceSweet": {"fast": 240, "slow": 330},
  "paceUsable": {"fast": 235, "slow": 340},
  "maxDistanceKm": 42,
  "minCadence": null,
  "traits": {"cushion": 4, "stability": 3, "propulsion": 3, "responsiveness": 3, "durability": 4, "weight": 5},
  "notFor": [],
  "preferredFor": ["LONG"],
  "usageTags": [],
  "foam": {"tech": "GOPRO SP", "material": "EVA + TPEE", "process": "混合发泡"},
  "lifeRangeKm": {"min": 400, "max": 800},
  "lifeBasis": "知识库综合建议",
  "energyReturnPct": null,
  "note": "舒适度与足弓支撑突出；静态厚度为官方纯中底口径。"
}
```

匹配接口始终返回以下三种状态之一：

```json
{
  "status": "matched | ambiguous | not_found",
  "model": null,
  "candidates": [],
  "confidence": null,
  "missing_fields": []
}
```

`matched` 时 `model` 包含 `spec`、`measurements`、`sources`；`ambiguous` 时 `candidates` 最多 5 条；`not_found` 时可包含最多 5 条建议候选，但不得自动绑定。

---

### Task 1: 建立四表 CSV 契约与完整校验器

**Files:**
- Create: `product/server/boxgrid/shoe_catalog.py`
- Test: `product/server/tests/test_shoe_catalog.py`

**Interfaces:**
- Consumes: 四张 CSV 的 Data Contract。
- Produces: `Catalog`、`load_catalog(directory)`、`validate_catalog(catalog)`、`read_rows(path)`；后续任务依赖这些函数。

- [ ] **Step 1: 写失败测试，覆盖重复 ID、悬空引用、数值与多值解析**

```python
from pathlib import Path

from boxgrid.shoe_catalog import Catalog, load_catalog, validate_catalog


def write_minimal_catalog(root: Path) -> None:
    root.mkdir()
    (root / "shoe_models.csv").write_text(
        "model_id,brand_id,brand_name,display_name,series,generation,variant,release_year,gender,surface,category,weight_g,weight_size,stack_heel_mm,stack_forefoot_mm,drop_mm,plate_type,plate_name,foam_tech,foam_material,foam_process,upper_tech,outsole_tech,energy_return_pct,pace_sweet_fast_s,pace_sweet_slow_s,pace_usable_fast_s,pace_usable_slow_s,max_distance_km,min_cadence,cushion,stability,propulsion,responsiveness,durability,weight_score,life_km_min,life_km_max,effective_life_km,life_basis,preferred_for,not_for,usage_tags,note,confidence,reviewed_at,schema_version\n"
        "qiaodan.pb4,qiaodan,Qiaodan,飞影 PB 4.0,飞影 PB,4,standard,2024,men,road,A,196,42,34,27,7,carbon,全掌铲形碳板,GOPRO SP,EVA + TPEE,混合发泡,绞综网布,Q-ASU,,240,330,235,340,42,,4,3,3,3,4,5,400,800,,知识库综合建议,LONG,,,测试档案,high,2026-12-31,1\n",
        encoding="utf-8",
    )
    (root / "shoe_aliases.csv").write_text(
        "model_id,brand_id,alias,alias_type,source_id\n"
        "qiaodan.pb4,qiaodan,飞影PB4,abbreviation,official\n",
        encoding="utf-8",
    )
    (root / "shoe_measurements.csv").write_text(
        "model_id,size_system,size_value,weight_g,stack_heel_mm,stack_forefoot_mm,drop_mm,measurement_type,is_reference,source_id,note\n"
        "qiaodan.pb4,EU,42,196,34,27,7,third_party,1,review-1,单只\n",
        encoding="utf-8",
    )
    (root / "shoe_sources.csv").write_text(
        "model_id,source_id,field_name,source_type,citation,url,accessed_at,confidence,note\n"
        "qiaodan.pb4,official,foam_tech,official,品牌公开资料,,2026-12-31,high,\n"
        "qiaodan.pb4,review-1,weight_g,review,第三方 42 码实测,,2026-12-31,medium,\n",
        encoding="utf-8",
    )


def test_minimal_catalog_loads_and_parses_lists(tmp_path):
    catalog = load_catalog(tmp_path)
    assert validate_catalog(catalog) == []
    assert catalog.models[0]["preferred_for"] == ["LONG"]
    assert catalog.models[0]["weight_g"] == 196


def test_alias_with_unknown_model_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    (tmp_path / "shoe_aliases.csv").write_text(
        "model_id,brand_id,alias,alias_type,source_id\n"
        "missing.model,qiaodan,不存在,abbreviation,official\n",
        encoding="utf-8",
    )
    catalog = Catalog(**load_catalog(tmp_path).__dict__)
    errors = validate_catalog(catalog)
    assert any("missing.model" in error for error in errors)
```

- [ ] **Step 2: 运行测试并确认因模块尚不存在而失败**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py`
Expected: FAIL，`ModuleNotFoundError: No module named 'boxgrid.shoe_catalog'`。

- [ ] **Step 3: 实现数据类、读取、类型转换和跨表校验**

实现要求：

```python
from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Catalog:
    models: list[dict[str, Any]]
    aliases: list[dict[str, Any]]
    measurements: list[dict[str, Any]]
    sources: list[dict[str, Any]]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"缺少表头：{path}")
        return [dict(row) for row in reader]


def _number(value: str) -> int | float | None:
    text = value.strip()
    if not text:
        return None
    number = float(text)
    return int(number) if number.is_integer() else number


def _list(value: str) -> list[str]:
    return [part.strip() for part in value.split("|") if part.strip()]


def _convert(row: dict[str, str]) -> dict[str, Any]:
    numeric = {
        "release_year", "weight_g", "stack_heel_mm", "stack_forefoot_mm", "drop_mm",
        "energy_return_pct", "pace_sweet_fast_s", "pace_sweet_slow_s", "pace_usable_fast_s",
        "pace_usable_slow_s", "max_distance_km", "min_cadence", "cushion", "stability",
        "propulsion", "responsiveness", "durability", "weight_score", "life_km_min",
        "life_km_max", "effective_life_km", "schema_version",
    }
    list_fields = {"preferred_for", "not_for", "usage_tags"}
    converted: dict[str, Any] = {}
    for key, value in row.items():
        text = (value or "").strip()
        converted[key] = _number(text) if key in numeric else _list(text) if key in list_fields else (text or None)
    return converted


def load_catalog(directory: Path) -> Catalog:
    rows = {
        "models": read_rows(directory / "shoe_models.csv"),
        "aliases": read_rows(directory / "shoe_aliases.csv"),
        "measurements": read_rows(directory / "shoe_measurements.csv"),
        "sources": read_rows(directory / "shoe_sources.csv"),
    }
    return Catalog(**{key: [_convert(row) for row in values] for key, values in rows.items()})


def validate_catalog(catalog: Catalog) -> list[str]:
    errors: list[str] = []
    ids = [row["model_id"] for row in catalog.models]
    for model_id in sorted({value for value in ids if ids.count(value) > 1}):
        errors.append(f"model_id 重复：{model_id}")
    known = set(ids)
    for table_name, rows in (("alias", catalog.aliases), ("measurement", catalog.measurements), ("source", catalog.sources)):
        for row in rows:
            if row["model_id"] not in known:
                errors.append(f"{table_name} 引用未知型号：{row['model_id']}")
    for row in catalog.models:
        if row["schema_version"] != 1:
            errors.append(f"schema_version 必须为 1：{row['model_id']}")
        for key in ("pace_sweet_fast_s", "pace_sweet_slow_s", "pace_usable_fast_s", "pace_usable_slow_s"):
            value = row[key]
            if value is not None and not 120 <= value <= 900:
                errors.append(f"配速越界：{row['model_id']}.{key}={value}")
        if row["life_km_min"] and row["life_km_max"] and row["life_km_min"] > row["life_km_max"]:
            errors.append(f"寿命区间颠倒：{row['model_id']}")
        if row["confidence"] not in {"high", "medium", "low"}:
            errors.append(f"置信度无效：{row['model_id']}")
    source_keys = {(row["model_id"], row["source_id"]) for row in catalog.sources}
    for row in catalog.aliases + catalog.measurements:
        if (row["model_id"], row["source_id"]) not in source_keys:
            errors.append(f"来源引用不存在：{row['model_id']}/{row['source_id']}")
    return errors
```

同时校验四张表表头与 Data Contract 完全一致、必填身份字段非空、`generation/variant` 组合唯一、`surface/category/gender` 枚举有效、六维评分在 1–5、`source_type` 为 `official/review/community/personal/measurement`，以及 `citation` 非空。把上述 `sqlite3` 导入保留给后续导入任务，避免再改模块头部。

- [ ] **Step 4: 运行测试并补充失败边界用例**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py`
Expected: 已写测试全部 PASS；再各写一个重复 `model_id`、越界配速和错误来源引用的测试，先 FAIL 后补齐校验并 PASS。

- [ ] **Step 5: 分文件提交**

```bash
git add product/server/tests/test_shoe_catalog.py
git commit -m "test(catalog): cover CSV contracts and validation" -m "测试：覆盖四张 CSV 的契约与校验"
git add product/server/boxgrid/shoe_catalog.py
git commit -m "feat(catalog): add CSV parser and validator" -m "功能：新增跑鞋 CSV 解析器与校验器"
```

### Task 2: 建立 SQLite 型号表与幂等导入

**Files:**
- Modify: `product/server/boxgrid/schema.sql`
- Modify: `product/server/boxgrid/db.py`
- Modify: `product/server/boxgrid/shoe_catalog.py`
- Test: `product/server/tests/test_shoe_catalog.py`

**Interfaces:**
- Consumes: `Catalog`、`load_catalog`、`validate_catalog`。
- Produces: `import_catalog(conn, directory) -> dict[str, int]`、`models_by_id(conn, model_ids)`、`model_to_spec(row)`。

- [ ] **Step 1: 写导入与旧库迁移失败测试**

```python
import sqlite3
from pathlib import Path

from boxgrid import db
from boxgrid.shoe_catalog import import_catalog


def test_import_is_idempotent(conn, tmp_path):
    write_minimal_catalog(tmp_path)
    first = import_catalog(conn, tmp_path)
    second = import_catalog(conn, tmp_path)
    assert first == {"models": 1, "aliases": 1, "measurements": 1, "sources": 2}
    assert second == first
    assert conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM shoe_aliases").fetchone()[0] == 1


def test_old_user_shoes_gain_model_columns(tmp_path):
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE user_shoes (id TEXT PRIMARY KEY, nickname TEXT)")
    raw.close()
    migrated = db.connect(path)
    db.init_db(migrated, load_default_catalog=False)
    columns = {row["name"] for row in migrated.execute("PRAGMA table_info(user_shoes)")}
    assert {"model_id", "model_id_manual", "size"} <= columns
    migrated.close()
```

- [ ] **Step 2: 运行测试并确认表和函数不存在**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py -k 'import_is_idempotent or old_user_shoes'`
Expected: FAIL，分别为 `no such table: shoe_models` 与意外关键字参数 `load_default_catalog`。

- [ ] **Step 3: 添加 SQLite 表结构**

在 `schema.sql` 的 `user_shoes` 前加入：

```sql
CREATE TABLE IF NOT EXISTS shoe_models (
  id TEXT PRIMARY KEY,
  brand_id TEXT NOT NULL,
  brand_name TEXT NOT NULL,
  series TEXT NOT NULL,
  series_key TEXT NOT NULL,
  generation TEXT NOT NULL,
  variant TEXT NOT NULL,
  release_year INTEGER,
  surface TEXT NOT NULL,
  category TEXT NOT NULL,
  spec_json TEXT NOT NULL,
  confidence TEXT NOT NULL,
  reviewed_at TEXT NOT NULL,
  schema_version INTEGER NOT NULL,
  UNIQUE(brand_id, series_key, generation, variant)
);

CREATE TABLE IF NOT EXISTS shoe_sources (
  model_id TEXT NOT NULL REFERENCES shoe_models(id),
  source_id TEXT NOT NULL,
  field_name TEXT NOT NULL,
  source_type TEXT NOT NULL,
  citation TEXT NOT NULL,
  url TEXT,
  accessed_at TEXT NOT NULL,
  confidence TEXT NOT NULL,
  note TEXT,
  PRIMARY KEY(model_id, source_id, field_name)
);

CREATE TABLE IF NOT EXISTS shoe_aliases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  model_id TEXT NOT NULL REFERENCES shoe_models(id) ON DELETE CASCADE,
  brand_id TEXT NOT NULL,
  alias TEXT NOT NULL,
  normalized_alias TEXT NOT NULL,
  alias_type TEXT NOT NULL,
  source_id TEXT,
  UNIQUE(model_id, normalized_alias, alias_type)
);

CREATE TABLE IF NOT EXISTS shoe_measurements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  model_id TEXT NOT NULL REFERENCES shoe_models(id) ON DELETE CASCADE,
  size_system TEXT NOT NULL,
  size_value TEXT NOT NULL,
  weight_g REAL,
  stack_heel_mm REAL,
  stack_forefoot_mm REAL,
  drop_mm REAL,
  measurement_type TEXT NOT NULL,
  is_reference INTEGER NOT NULL DEFAULT 0,
  source_id TEXT,
  note TEXT,
  UNIQUE(model_id, size_system, size_value, measurement_type, source_id)
);
```

给 `user_shoes` 增加 `model_id TEXT`、`model_id_manual INTEGER NOT NULL DEFAULT 0`、`size TEXT`；`db._ensure_columns` 对旧库添加同名列。旧库补列不伪造外键，全新库保留应用层引用校验。

- [ ] **Step 4: 实现导入与公开 spec 映射**

`import_catalog` 必须先完成全量校验；有任何错误则不写数据库。合法时在单个 `with conn:` 事务内 upsert 型号、替换该型号别名/测量，并 upsert 来源。不得删除任何 `shoe_models`，避免破坏既有用户关联。

核心转换如下，未列字段按 Data Contract 原样放入 `spec_json`：

```python
import json


def model_to_spec(row: dict) -> dict:
    life_km = row["effective_life_km"] or row["life_km_max"]
    return {
        "id": row["model_id"],
        "name": row["display_name"],
        "brand": row["brand_name"],
        "category": row["category"],
        "surface": row["surface"],
        "weightG": row["weight_g"],
        "weightSize": row["weight_size"],
        "drop": row["drop_mm"],
        "stackF": row["stack_forefoot_mm"],
        "stackR": row["stack_heel_mm"],
        "plate": {"type": row["plate_type"], "name": row["plate_name"]},
        "upperTech": row["upper_tech"],
        "outsoleTech": row["outsole_tech"],
        "lifeKm": life_km,
        "effectiveLifeKm": row["effective_life_km"],
        "paceSweet": {"fast": row["pace_sweet_fast_s"], "slow": row["pace_sweet_slow_s"]} if row["pace_sweet_fast_s"] else None,
        "paceUsable": {"fast": row["pace_usable_fast_s"], "slow": row["pace_usable_slow_s"]} if row["pace_usable_fast_s"] else None,
        "maxDistanceKm": row["max_distance_km"],
        "minCadence": row["min_cadence"],
        "traits": {key: row[key] for key in ("cushion", "stability", "propulsion", "responsiveness", "durability")},
        "notFor": row["not_for"],
        "preferredFor": row["preferred_for"],
        "usageTags": row["usage_tags"],
        "foam": {"tech": row["foam_tech"], "material": row["foam_material"], "process": row["foam_process"]},
        "lifeRangeKm": {"min": row["life_km_min"], "max": row["life_km_max"]},
        "lifeBasis": row["life_basis"],
        "energyReturnPct": row["energy_return_pct"],
        "note": row["note"],
    }
```

`traits` 最终还要加入 `weight: row["weight_score"]`。`models_by_id` 返回 `{model_id: {"id": model_id, "spec": ..., "measurements": [...], "sources": [...], "confidence": ...}}`，其中顶层 `id` 供关联使用；`db.init_db(conn, load_default_catalog=True)` 在默认目录存在且四表齐全时导入，旧测试传 `False` 可完全隔离。

- [ ] **Step 5: 验证导入、重复执行和提交**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py tests/test_schema_auth.py`
Expected: 全部 PASS，重复导入行数不变，旧库新增三列。

```bash
git add product/server/boxgrid/schema.sql
git commit -m "feat(schema): add shared shoe catalog tables" -m "功能：新增共享跑鞋型号表"
git add product/server/boxgrid/shoe_catalog.py
git commit -m "feat(catalog): import CSV into SQLite" -m "功能：实现 CSV 到 SQLite 的幂等导入"
git add product/server/boxgrid/db.py
git commit -m "feat(db): migrate and load shoe catalog" -m "功能：旧库补列并加载型号库"
git add product/server/tests/test_shoe_catalog.py
git commit -m "test(catalog): verify idempotent imports" -m "测试：验证幂等导入与旧库迁移"
```

### Task 3: 实现确定性的型号匹配

**Files:**
- Modify: `product/server/boxgrid/shoe_catalog.py`
- Test: `product/server/tests/test_shoe_catalog.py`

**Interfaces:**
- Consumes: SQLite 四表和 `models_by_id`。
- Produces: `normalize_brand(value)`、`normalize_generation(value)`、`normalize_name(value)`、`match_model(conn, brand, name, generation=None, variant=None)`。

- [ ] **Step 1: 写精确、别名、歧义、未知与中文版本写法测试**

```python
import pytest

from boxgrid.shoe_catalog import match_model, normalize_generation


@pytest.mark.parametrize("value", ["2", "2.0", "v2", "V2.0", "2代", "第二代"])
def test_integer_generation_forms(value):
    assert normalize_generation(value) == "2"


def test_unique_alias_matches(conn, tmp_path):
    write_minimal_catalog(tmp_path)
    from boxgrid.shoe_catalog import import_catalog
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="乔丹", name="飞影PB4", generation="4.0")
    assert result["status"] == "matched"
    assert result["model"]["spec"]["id"] == "qiaodan.pb4"


def test_unknown_never_autobinds_fuzzy_candidate(conn, tmp_path):
    write_minimal_catalog(tmp_path)
    from boxgrid.shoe_catalog import import_catalog
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="Qiaodan", name="飞影 PB 5")
    assert result["status"] == "not_found"
    assert result["model"] is None


def test_same_name_two_variants_is_ambiguous(conn, tmp_path):
    write_minimal_catalog(tmp_path)
    rows = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    pro = rows.splitlines()[1].replace("qiaodan.pb4", "qiaodan.pb4pro").replace(",4,standard,", ",4,pro,")
    (tmp_path / "shoe_models.csv").write_text(rows + pro + "\n", encoding="utf-8")
    from boxgrid.shoe_catalog import import_catalog
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="Qiaodan", name="飞影 PB", generation="4")
    assert result["status"] == "ambiguous"
    assert len(result["candidates"]) == 2
```

- [ ] **Step 2: 运行匹配测试并确认函数缺失**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py -k 'generation or alias_matches or autobinds or ambiguous'`
Expected: FAIL，提示 `ImportError` 或 `TypeError`。

- [ ] **Step 3: 实现标准化与匹配顺序**

```python
import re
from difflib import SequenceMatcher


BRAND_ALIASES = {
    "qiaodan": "qiaodan", "qiandan": "qiaodan", "乔丹": "qiaodan", "中乔": "qiaodan",
    "li-ning": "li-ning", "lining": "li-ning", "李宁": "li-ning",
    "anta": "anta", "安踏": "anta", "do-win": "do-win", "多威": "do-win",
    "xtep": "xtep", "特步": "xtep", "361": "361", "361°": "361", "361º": "361",
}


def normalize_brand(value: str) -> str:
    text = str(value or "").strip().lower()
    return BRAND_ALIASES.get(text, re.sub(r"[^0-9a-z\u4e00-\u9fa5]+", "-", text).strip("-"))


def normalize_generation(value: str | None) -> str | None:
    text = str(value or "").strip().lower().replace("第二代", "2").replace("第一代", "1")
    text = re.sub(r"^(?:v|ver\.?|version)\s*", "", text)
    text = re.sub(r"\s*代$", "", text)
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text or None


def normalize_name(value: str) -> str:
    text = str(value or "").lower().replace("km", "公里")
    text = re.sub(r"v(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\.0(?!\d)", "", text)
    return re.sub(r"[^0-9a-z\u4e00-\u9fa5]", "", text)
```

匹配顺序必须严格为：

1. `brand_id + normalize_name(series) + generation + variant` 查身份；省略版本时仅在全部候选唯一时自动匹配。
2. `brand_id + normalized_alias` 查别名；一个型号则 `matched`，多个型号则 `ambiguous`。
3. 在同品牌 `series/alias` 上用 `SequenceMatcher` 计算相似度，按分数降序取最多 5 个，仅作 `candidates`。
4. `generation` 提供时，身份与别名阶段必须一致；模糊建议不得绕过代际冲突。

`matched.confidence`：结构化身份为 `exact`，唯一别名为 `alias`；不得把 `SequenceMatcher` 分数写成匹配置信度。

- [ ] **Step 4: 验证并提交**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py`
Expected: 全部 PASS，模糊候选始终不自动绑定。

```bash
git add product/server/boxgrid/shoe_catalog.py
git commit -m "feat(catalog): match models by identity and alias" -m "功能：按身份与别名确定性匹配跑鞋"
git add product/server/tests/test_shoe_catalog.py
git commit -m "test(catalog): cover ambiguous and unknown matches" -m "测试：覆盖歧义与未知鞋款匹配"
```

### Task 4: 迁移 13 款种子数据并提供维护命令

**Files:**
- Create: `product/server/boxgrid/data/shoe_catalog/shoe_models.csv`
- Create: `product/server/boxgrid/data/shoe_catalog/shoe_aliases.csv`
- Create: `product/server/boxgrid/data/shoe_catalog/shoe_measurements.csv`
- Create: `product/server/boxgrid/data/shoe_catalog/shoe_sources.csv`
- Modify: `product/server/boxgrid/cli.py`
- Test: `product/server/tests/test_shoe_catalog.py`

**Interfaces:**
- Consumes: `assets/seed.js` 的引擎字段、跑鞋知识库的泡棉/场景/来源、Task 1–3 接口。
- Produces: 可随包导入的 13 款正式型号；`boxgrid catalog validate --data <dir>` 与 `boxgrid catalog import --data <dir>`。

- [ ] **Step 1: 先写真实种子完整性测试**

```python
from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model


EXPECTED = [
    ("qiaodan", "飞影 Plaid 2.0", "2", "standard", "qiaodan.plaid2"),
    ("qiaodan", "飞影 PB 4.0", "4", "standard", "qiaodan.pb4"),
    ("anta", "C202 6代", "6", "standard", "anta.c202v6"),
    ("do-win", "跑吧 3.0", "3", "standard", "do-win.paoba3"),
    ("qiaodan", "强风2 PRO", "2", "pro", "qiaodan.qf2pro"),
    ("xtep", "一体成型 3代", "3", "standard", "xtep.yttc3"),
    ("li-ning", "李宁赤兔 7", "7", "standard", "li-ning.ct7"),
    ("qiaodan", "强风3 TR", "3", "tr", "qiaodan.qf3tr"),
    ("anta", "柏油路霸 2", "2", "standard", "anta.bylb2"),
    ("do-win", "多威六边形", "1", "standard", "do-win.dw6"),
    ("xtep", "2000公里 2代", "2", "standard", "xtep.xk2000"),
    ("anta", "探野 PRO V2", "2", "pro", "anta.typrov2"),
    ("anta", "探野 1代", "1", "standard", "anta.ty1"),
]


def test_all_seed_models_import_and_match(conn):
    import_catalog(conn, DEFAULT_CATALOG_DIR)
    assert conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0] == 13
    for brand, name, generation, variant, model_id in EXPECTED:
        result = match_model(conn, brand=brand, name=name, generation=generation, variant=variant)
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name
```

测试使用 `(brand, name, generation, variant, model_id)` 五元组，13 项逐一 `matched`。`C202 6代` 的 `variant` 为 `standard`，`强风2 PRO` 为 `pro`，`强风3 TR` 为 `tr`。

- [ ] **Step 2: 运行种子测试并确认默认目录不存在**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog.py -k seed_models`
Expected: FAIL，`FileNotFoundError: shoe_models.csv`。

- [ ] **Step 3: 填充四张正式 CSV**

型号 ID 沿用现有 seed 的可识别性并加品牌前缀，固定映射：`plaid2→qiaodan.plaid2`、`pb4→qiaodan.pb4`、`c202v6→anta.c202v6`、`paoba3→do-win.paoba3`、`qf2pro→qiaodan.qf2pro`、`yttc3→xtep.yttc3`、`ct7→li-ning.ct7`、`qf3tr→qiaodan.qf3tr`、`bylb2→anta.bylb2`、`dw6→do-win.dw6`、`xk2000→xtep.xk2000`、`typrov2→anta.typrov2`、`ty1→anta.ty1`。

飞影 PB 4.0 主表数据行采用：

```text
qiaodan.pb4,qiaodan,Qiaodan,飞影 PB 4.0,飞影 PB,4,standard,2024,men,road,A,196,42,34,27,7,carbon,全掌铲形碳板,GOPRO SP,EVA + TPEE,混合发泡,全掌绞综网布,Q-ASU 耐磨橡胶,,240,330,235,340,42,,4,3,3,3,4,5,400,800,,知识库综合建议,LONG,,,静态厚度为官方纯中底口径；第三方动态体感单独记录,high,2026-12-31,1
```

别名、测量和来源对应行采用：

```text
qiaodan.pb4,qiaodan,飞影 PB 4.0,official,official
qiaodan.pb4,qiaodan,飞影PB4,abbreviation,official
qiaodan.pb4,qiaodan,Qiaodan 飞影 PB 4.0 落叶橙,garmin,personal
```

```text
qiaodan.pb4,EU,41,194,34,27,7,third_party,0,review-tt,单只实测
qiaodan.pb4,EU,42,196,34,27,7,third_party,1,kb,42 码参考值
```

```text
qiaodan.pb4,official,stack_heel_mm,official,品牌公开厚度：34/27 mm 纯中底,,2026-11-23,high,不含鞋垫与大底
qiaodan.pb4,review-tt,weight_g,review,天天的跑步频道：41 码 194g,,2026-11-23,medium,B 站测评标题记录于知识库
qiaodan.pb4,kb,life_km_max,community,S26-27 跑鞋装备知识库：400–800 km,,2026-12-27,medium,不是 Garmin 默认提醒线
```

其余 12 款逐字段从 `assets/seed.js` 拷贝引擎参数，再用最新知识库补齐 `foam_*`、`life_basis`、场景和来源；旧 CSV 与 seed 中的个人里程、价格、舒适度、配色不得进入主表。没有实际 URL 时只填 `citation`，`url` 留空。重量存在多尺码时全部进 `shoe_measurements.csv`，主表只保留一个 `is_reference=1` 的参考值。

- [ ] **Step 4: 添加 CLI 并验证真实数据**

`cli.py` 增加子命令：

```python
catalog = sub.add_parser("catalog", help="校验或导入跑鞋型号 CSV")
catalog_sub = catalog.add_subparsers(dest="catalog_command", required=True)
for command in ("validate", "import"):
    child = catalog_sub.add_parser(command)
    child.add_argument("--data", type=Path, default=None)
    child.set_defaults(catalog_action=command)
```

在 `main` 分支中，`validate` 仅打印错误并以 `1` 退出；合法打印 `CSV 校验通过：13 款型号` 并返回 `0`。`import` 调用 `_open_db()` 与 `import_catalog`，打印四表导入数量；测试数据库路径由 `BOXGRID_DB` 指定。

Run:

```bash
cd product/server
uv run boxgrid catalog validate --data boxgrid/data/shoe_catalog
uv run pytest -q tests/test_shoe_catalog.py -k seed_models
```

Expected: 第一张命令输出 `CSV 校验通过：13 款型号`；13 项真实名称全部 `matched`，且来源表没有任何个人累计里程字段。

- [ ] **Step 5: 分文件提交**

```bash
git add product/server/boxgrid/data/shoe_catalog/shoe_models.csv
git commit -m "feat(catalog): seed thirteen shoe models" -m "数据：迁移十三款跑鞋主档案"
git add product/server/boxgrid/data/shoe_catalog/shoe_aliases.csv
git commit -m "feat(catalog): add seed model aliases" -m "数据：新增种子鞋款别名"
git add product/server/boxgrid/data/shoe_catalog/shoe_measurements.csv
git commit -m "feat(catalog): add size measurements" -m "数据：按尺码保存测量口径"
git add product/server/boxgrid/data/shoe_catalog/shoe_sources.csv
git commit -m "feat(catalog): record field sources" -m "数据：记录字段级来源与置信度"
git add product/server/boxgrid/cli.py
git commit -m "feat(cli): validate and import shoe catalog" -m "功能：新增型号库维护命令"
git add product/server/tests/test_shoe_catalog.py
git commit -m "test(catalog): verify all seed models" -m "测试：验证十三款种子鞋完整匹配"
```

### Task 5: 关联用户鞋柜且保留个人里程

**Files:**
- Modify: `product/server/boxgrid/shoes.py`
- Modify: `product/server/boxgrid/db.py`
- Test: `product/server/tests/test_shoes.py`

**Interfaces:**
- Consumes: `match_model`、`models_by_id`、`user_shoes.model_id`。
- Produces: `backfill_model_links(conn, user_id=None)`、`create_shoe(...)`、带 `model` 的 `list_shoes` 输出。

- [ ] **Step 1: 写关联与里程不变性失败测试**

```python
from boxgrid import shoes


def test_list_shoes_combines_model_and_personal_mileage(conn, seeded_gear):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog
    import_catalog(conn, DEFAULT_CATALOG_DIR)
    shoes.import_gear(conn, "u_local")
    row = next(item for item in shoes.list_shoes(conn, "u_local") if item["nickname"] == "飞影 PB 4.0")
    assert row["model_id"] == "qiaodan.pb4"
    assert row["model"]["spec"]["foam"]["tech"] == "GOPRO SP"
    assert row["provider_km"] == 178.6
    assert row["display_km"] == 178.6


def test_unmatched_shoe_has_no_model(conn):
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_unknown", "u_local", "未知鞋 99 代", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    row = next(item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_unknown")
    assert row["model_id"] is None
    assert row["model"] is None


def test_create_shoe_requires_real_model(conn):
    created = shoes.create_shoe(conn, "u_local", "qiaodan.pb4", nickname="比赛鞋", size="43")
    assert created["model_id"] == "qiaodan.pb4"
    assert created["model_id_manual"] == 1
    assert created["size"] == "43"
```

- [ ] **Step 2: 运行并确认 `model/create_shoe` 尚不存在**

Run: `cd product/server && uv run pytest -q tests/test_shoes.py -k 'model or create_shoe'`
Expected: FAIL，缺字段或缺函数。

- [ ] **Step 3: 实现关联、回填和创建**

实现约束：

```python
def backfill_model_links(conn, user_id: str | None = None) -> int:
    sql = "SELECT id, nickname FROM user_shoes WHERE model_id IS NULL AND model_id_manual = 0"
    params: list[str] = []
    if user_id is not None:
        sql += " AND user_id = ?"
        params.append(user_id)
    linked = 0
    for row in conn.execute(sql, params).fetchall():
        result = match_model(conn, brand="", name=row["nickname"])
        if result["status"] == "matched" and result["confidence"] in {"exact", "alias"}:
            conn.execute(
                "UPDATE user_shoes SET model_id = ?, updated_at = ? WHERE id = ?",
                (result["model"]["id"], _now(), row["id"]),
            )
            linked += 1
    return linked
```

正式实现需要让 `match_model` 支持品牌未知的全库别名搜索；只有唯一结果才可链接。若昵称包含可识别品牌，先用它缩小范围。`import_gear` 完成后仅回填当前用户；`db.init_db` 在导入后回填所有既有用户，使用函数内延迟导入避免循环依赖。

`list_shoes` 通过 `models_by_id` 一次性取回所有关联型号，避免 N+1 查询；`_to_dict` 保留原 `provider_km/computed_km/display_km` 计算。签名固定为 `create_shoe(conn, user_id, model_id, *, nickname=None, size=None, initial_km=0, purchase_date=None) -> dict`；实现使用 `uuid4().hex` 生成 `shoe_manual_<hex>`，`provider_km=NULL`、`computed_km=initial_km`、`model_id_manual=1`，型号不存在抛 `KeyError(model_id)`。`update_shoe` 允许修改 `model_id`，必须先验证型号存在并设置 `model_id_manual=1`。

- [ ] **Step 4: 验证既有 Garmin 测试不回归并提交**

Run: `cd product/server && uv run pytest -q tests/test_shoes.py tests/test_schema_auth.py`
Expected: 全部 PASS；PB4 的 `provider_km` 保持 178.6，未知鞋 `model=null`，手工关联不会被后续同步覆盖。

```bash
git add product/server/boxgrid/shoes.py
git commit -m "feat(shoes): link user shoes to catalog models" -m "功能：用户鞋柜关联正式型号"
git add product/server/boxgrid/db.py
git commit -m "feat(db): backfill high confidence model links" -m "功能：启动时回填高置信度型号关联"
git add product/server/tests/test_shoes.py
git commit -m "test(shoes): preserve mileage when linking models" -m "测试：型号关联不改变个人里程"
```

### Task 6: 提供匹配查询与创建鞋柜 API

**Files:**
- Modify: `product/server/boxgrid/api.py`
- Test: `product/server/tests/test_shoe_catalog_api.py`

**Interfaces:**
- Consumes: `match_model`、`create_shoe`、`update_shoe`。
- Produces: `GET /api/shoe-models/match`、`POST /api/shoes`、`PATCH /api/shoes/{shoe_id}` 的 `model_id`。

- [ ] **Step 1: 写 API 失败测试**

```python
def test_match_endpoint_returns_full_model(client):
    response = client.get(
        "/api/shoe-models/match",
        params={"brand": "Qiaodan", "name": "飞影PB4", "generation": "4.0"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "matched"
    assert body["model"]["spec"]["paceSweet"] == {"fast": 240, "slow": 330}
    assert body["model"]["measurements"]
    assert body["model"]["sources"]


def test_ambiguous_and_not_found_are_explicit(client):
    conn = client.app.state.db
    conn.execute(
        "INSERT INTO shoe_models (id,brand_id,brand_name,series,series_key,generation,variant,release_year,surface,category,spec_json,confidence,reviewed_at,schema_version) "
        "SELECT 'anta.c202v6pro',brand_id,brand_name,series,series_key,generation,'pro',release_year,surface,category,spec_json,confidence,reviewed_at,schema_version "
        "FROM shoe_models WHERE id = 'anta.c202v6'"
    )
    conn.commit()
    ambiguous = client.get("/api/shoe-models/match", params={"brand": "Anta", "name": "C202", "generation": "6"})
    assert ambiguous.status_code == 200
    assert ambiguous.json()["status"] == "ambiguous"
    assert len(ambiguous.json()["candidates"]) == 2
    missing = client.get("/api/shoe-models/match", params={"brand": "Nike", "name": "不存在的鞋"})
    assert missing.status_code == 200
    assert missing.json()["status"] == "not_found"
    assert missing.json()["model"] is None


def test_create_user_shoe_from_matched_model(client):
    response = client.post("/api/shoes", json={"model_id": "qiaodan.pb4", "nickname": "比赛鞋", "size": "43"})
    assert response.status_code == 201
    assert response.json()["shoe"]["model_id"] == "qiaodan.pb4"
    assert client.get("/api/bootstrap").json()["shoes"][0]["model"] is not None


def test_create_rejects_unknown_model(client):
    response = client.post("/api/shoes", json={"model_id": "not.real"})
    assert response.status_code == 404
```

测试通过 SQL 夹具插入 `anta.c202v6pro`，覆盖同系列同代际存在两个版本时的 `ambiguous`。

- [ ] **Step 2: 运行并确认 404/405**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog_api.py`
Expected: 匹配路由 404，创建路由 404/405。

- [ ] **Step 3: 实现请求模型与路由**

```python
class ShoeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str = Field(min_length=1, max_length=100)
    nickname: str | None = Field(default=None, max_length=160)
    size: str | None = Field(default=None, max_length=30)
    initial_km: float = Field(default=0, ge=0, le=10000)
    purchase_date: str | None = Field(default=None, max_length=10)


@router.get("/shoe-models/match")
def match_shoe_model(
    brand: str = "",
    name: str = "",
    generation: str | None = None,
    variant: str | None = None,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    if not name.strip():
        raise HTTPException(status_code=422, detail="请输入鞋款名称")
    return match_model(conn, brand=brand.strip(), name=name.strip(), generation=generation, variant=variant)


@router.post("/shoes", status_code=201)
def create_user_shoe(body: ShoeCreate, user: dict = Depends(current_user), conn=Depends(get_conn)) -> dict:
    try:
        shoe = shoes_service.create_shoe(
            conn, user["id"], body.model_id, nickname=body.nickname,
            size=body.size, initial_km=body.initial_km, purchase_date=body.purchase_date,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="鞋款型号不存在") from exc
    return {"shoe": shoe}
```

`ShoePatch` 增加 `model_id: str | None`，使用 `ConfigDict(extra="forbid")`；所有接口继续依赖 `current_user`，不能接收用户传入的 `user_id`。匹配 GET 只读，创建 POST 才写库。

- [ ] **Step 4: 验证 API 与权限并提交**

Run: `cd product/server && uv run pytest -q tests/test_shoe_catalog_api.py tests/test_schema_auth.py`
Expected: 全部 PASS；未登录请求 401，未知型号 404，其他用户不能修改关联。

```bash
git add product/server/boxgrid/api.py
git commit -m "feat(api): match and create catalog shoes" -m "功能：新增型号匹配与鞋柜创建接口"
git add product/server/tests/test_shoe_catalog_api.py
git commit -m "test(api): cover shoe matching endpoints" -m "测试：覆盖型号匹配接口与权限"
```

### Task 7: 接入前端正式参数与完整添加流程

**Files:**
- Modify: `product/web/shoe-adapter.js`
- Modify: `product/web/api.js`
- Modify: `product/web/shoes.html`
- Modify: `product/web/shoes.js`
- Modify: `product/web/view.js`
- Modify: `product/web/styles.css`
- Test: `product/web/test/shoe-adapter.test.js`
- Test: `product/web/test/view.test.js`
- Test: `product/web/test/shoes.test.js`

**Interfaces:**
- Consumes: Task 6 的 JSON API、`apiShoe.model.spec`。
- Produces: `BoxGridAPI.matchShoeModel(params)`、`BoxGridAPI.createShoe(fields)`、`View.renderShoeMatch(result)`、可键盘操作的添加鞋流程。

- [ ] **Step 1: 写前端失败测试**

```javascript
test('adapter prefers authoritative backend model over fuzzy catalog', () => {
  const shoe = Adapter.toEngineShoe(apiShoe({
    nickname: '用户自定义昵称',
    life_km_manual: 1,
    model: {
      spec: {
        id: 'qiaodan.pb4', name: '飞影 PB 4.0', brand: 'Qiaodan', category: 'A', surface: 'road',
        lifeKm: 800, paceSweet: { fast: 240, slow: 330 }, paceUsable: { fast: 235, slow: 340 },
        maxDistanceKm: 42, traits: { cushion: 4, stability: 3, propulsion: 3, responsiveness: 3, durability: 4, weight: 5 },
      },
    },
  }), []);
  assert.equal(shoe.name, '用户自定义昵称');
  assert.equal(shoe.brand, 'Qiaodan');
  assert.equal(shoe.lifeKm, 650, '用户手工寿命仍优先');
  assert.equal(shoe.paceSweet.fast, 240);
  assert.equal(shoe.matchStatus, 'matched');
});


test('match result escapes model text and exposes matched model id', () => {
  const html = View.renderShoeMatch({
    status: 'matched', model: { id: 'qiaodan.pb4', spec: { name: '<img src=x>', foam: { tech: 'GOPRO SP' } }, measurements: [], sources: [] }, candidates: [],
  });
  assert.ok(!html.includes('<img src=x>'));
  assert.ok(html.includes('data-model="qiaodan.pb4"'));
  assert.ok(html.includes('role="status"'));
});
```

再为 `ambiguous`、`not_found` 各写一个视图测试；候选必须使用原生 radio/label，`not_found` 必须出现“未找到精确型号，请检查代际或版本”，不得出现“已自动匹配”。

- [ ] **Step 2: 运行前端测试并确认失败**

Run: `node --test product/web/test/shoe-adapter.test.js product/web/test/view.test.js product/web/test/shoes.test.js`
Expected: FAIL，正式 `model.spec` 未优先、`renderShoeMatch` 未导出。

- [ ] **Step 3: 后端 model 优先接入 adapter 与 API**

`toEngineShoe` 先取 `apiShoe.model.spec`；存在时不再运行 `findSpec`，用户昵称只影响展示，`life_km_manual` 仍优先于型号寿命。设置 `matchStatus='matched'`。没有正式型号时沿用现有保守推荐降级，但设置 `matchStatus='unmatched'` 且不得把降级值展示成官方参数。

在 `api.js` 增加：

```javascript
matchShoeModel: function (params) {
  const query = new URLSearchParams();
  ['brand', 'name', 'generation', 'variant'].forEach(function (key) {
    if (params[key]) query.set(key, params[key]);
  });
  return request('/api/shoe-models/match?' + query.toString());
},
createShoe: function (fields) {
  return request('/api/shoes', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(fields),
  });
},
```

- [ ] **Step 4: 添加原生表单、候选确认与规格展示**

`shoes.html` 在鞋柜面板前加入：

```html
<search class="panel" aria-labelledby="shoe-match-title">
  <h2 id="shoe-match-title">从鞋款库添加</h2>
  <form id="shoe-match-form" action="/api/shoe-models/match" method="get">
    <fieldset>
      <legend>品牌、名称与代际</legend>
      <label for="shoe-brand">品牌</label>
      <input id="shoe-brand" name="brand" type="text" required autocomplete="off">
      <label for="shoe-name">系列名称</label>
      <input id="shoe-name" name="name" type="search" required autocomplete="off">
      <label for="shoe-generation">代际</label>
      <input id="shoe-generation" name="generation" type="text" inputmode="decimal" autocomplete="off">
      <label for="shoe-variant">版本（可选）</label>
      <input id="shoe-variant" name="variant" type="text" autocomplete="off" aria-describedby="shoe-variant-hint">
      <span id="shoe-variant-hint">如 PRO、TR、SE；正代可留空。</span>
      <button type="submit">查找鞋款</button>
    </fieldset>
  </form>
  <div id="shoe-match-result"></div>
</search>
```

不添加自定义 Enter `keydown`，让浏览器原生表单处理中文 IME；JS 只监听 `submit` 并 `preventDefault()`，成功后通过 `role="status"` 宣布。`View.renderShoeMatch` 所有文本必须经 `esc()`；匹配卡包含 `data-model="<model_id>"`、参数、泡棉、场景、寿命、测量口径、来源及“添加到鞋柜”按钮。候选为 radio 组，用户确认后才允许添加。创建按钮在有效提交后暂时禁用，避免双击重复创建。

CSS 保持单列阅读顺序，输入控件 `font-size: max(1rem, 1em)`、最小高度 48px；移动粗指针最小高度 52px；保留 `:focus-visible`，不使用颜色作为唯一状态提示。

- [ ] **Step 5: 验证前端并提交**

Run:

```bash
node --test product/web/test/shoe-adapter.test.js product/web/test/view.test.js product/web/test/shoes.test.js
node --check product/web/api.js
node --check product/web/shoes.js
node --check product/web/view.js
```

Expected: 全部 PASS；HTML 表单保留 `action/method/label/name`，文本注入测试通过。

```bash
git add product/web/shoe-adapter.js
git commit -m "feat(web): prefer authoritative shoe models" -m "功能：前端优先采用后端正式鞋款"
git add product/web/api.js
git commit -m "feat(web): add shoe catalog requests" -m "功能：新增型号查询与鞋柜请求"
git add product/web/shoes.html
git commit -m "feat(web): add shoe lookup form" -m "功能：新增鞋款查找表单"
git add product/web/view.js
git commit -m "feat(web): render shoe matches and specifications" -m "功能：展示匹配结果与完整参数"
git add product/web/shoes.js
git commit -m "feat(web): add matched shoes to user collection" -m "功能：完成候选确认与鞋柜添加"
git add product/web/styles.css
git commit -m "style(web): layout shoe lookup controls" -m "样式：适配鞋款表单与移动布局"
git add product/web/test/shoe-adapter.test.js
git commit -m "test(web): cover authoritative model adapter" -m "测试：验证正式型号适配"
git add product/web/test/view.test.js
git commit -m "test(web): cover safe match rendering" -m "测试：验证匹配视图转义与状态"
git add product/web/test/shoes.test.js
git commit -m "test(web): cover shoe lookup interactions" -m "测试：覆盖鞋款查找交互"
```

### Task 8: 文档、完整质量门禁与真实浏览器验收

**Files:**
- Modify: `product/README.md`
- Modify: `README.md`
- Create: `HANDOFF.md`
- Create: `TASKS.md`

**Interfaces:**
- Consumes: Task 1–7 的全部功能。
- Produces: 维护人员可执行的 CSV 更新流程、测试证据和下一棒状态。

- [ ] **Step 1: 写维护说明**

文档必须包含：四张表职责、稳定 `model_id`、代际与版本区别、空值与单位、添加新鞋流程、字段级来源、参考寿命与个人里程区别，以及：

```bash
cd product/server
uv run boxgrid catalog validate --data boxgrid/data/shoe_catalog
uv run boxgrid catalog import --data boxgrid/data/shoe_catalog
```

注明修改 CSV 后先校验、再用临时库验证导入；真实数据库升级先备份。不得写“模糊匹配会自动绑定”。

- [ ] **Step 2: 运行后端与前端专项门禁**

```bash
cd product/server
uv run ruff check boxgrid tests
uv run pytest -q
cd ../..
node --test product/web/test/*.test.js
node test/engine.test.js
node mp/test/store.test.js
```

Expected: ruff 0 errors；后端、Web、引擎、小程序测试全部 0 failures；覆盖率由下一步统一检查且不得低于 85%。

- [ ] **Step 3: 运行项目标准质量命令**

Run: `bash scripts/quality.sh`
Expected: 命令退出码 0，`pytest` 与 `coverage report` 通过 85% 硬门禁，依赖审计无已知漏洞。若出现基线已有失败，保留原始输出并与本功能失败分开报告，不用 `|| true` 掩盖。

- [ ] **Step 4: 用隔离数据库做真实浏览器端到端验收**

在 worktree 内使用 `product/var/shoe-catalog-test.db`，不读取生产 `.env`。启动仅用于测试的服务后，完成：

1. `Qiaodan + 飞影 PB + 4.0` → `matched`，显示泡棉、厚度、甜区、参考寿命和来源；添加到鞋柜后昵称可编辑，里程从 0 开始。
2. `Anta + C202 + 6` 正代精确匹配；加入 PRO 夹具后，同输入返回候选，未选择版本时不自动添加。
3. `Qiandan + 强风 3.0 TR` → 强风 3 TR，不能匹配强风 3 PRO/SE。
4. 未知品牌型号 → `not_found`，页面无正式参数，也不创建默认型号。
5. 飞影 PB 4.0 在 41/42 码测量间能看到尺码与来源差异；个人累计里程仍取 Garmin/provider。
6. 刷新后型号关联、尺码和个人里程不变；另一账号看不到该用户鞋。
7. 键盘 Tab、中文 IME 候选确认、表单提交、radio 选择、移动端约 390×844 均可用；控制台 0 errors，动态结果有状态播报。

验收后停止测试服务并删除测试数据库及测试 outbox，不把这些文件提交。

- [ ] **Step 5: 记录交接并最终提交**

按 `relay-baton` 在 `HANDOFF.md`（≤150 行）记录当前分支、完成范围、验证证据、生产迁移前备份要求；`TASKS.md` 只保留后续 60–100 款扩容、个人偏好迁移和真实用户验收等待项。

```bash
git add product/README.md
git commit -m "docs(product): document shoe catalog workflow" -m "文档：说明产品型号库维护流程"
git add README.md
git commit -m "docs: introduce shared shoe catalog" -m "文档：介绍共享跑鞋型号库"
git add HANDOFF.md
git commit -m "docs: hand off shoe catalog state" -m "文档：交接型号库当前状态"
git add TASKS.md
git commit -m "docs: track remaining shoe catalog work" -m "文档：记录型号库后续工作"
```

最终返回：全部文件与提交、专项/完整门禁输出、13 款匹配证据、浏览器验收结果、`git status --short`、`git worktree list`、未执行的生产操作清单。

## Self-Review

- **Spec coverage：** 四表维护源、字段级来源、配速/六维/场景/泡棉/寿命、唯一与歧义匹配、用户鞋关联、个人里程、前端输入、13 款种子、校验命令与完整门禁分别落在 Task 1–8。
- **Placeholder scan：** 所有接口、表头、路由、测试名称和命令均给出具体值；实施时不得用“同上”补数据，也不得虚构其余 12 款字段或来源。
- **Type consistency：** `Catalog` 使用蛇形 CSV 字段；`spec_json` 使用现有引擎的驼峰字段；`match_model` 的公开 `model` 同时含 `id/spec/measurements/sources`，供 Task 5–7 统一消费。
