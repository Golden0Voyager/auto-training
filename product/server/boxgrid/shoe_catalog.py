from __future__ import annotations

import csv
import json
import math
import re
import sqlite3
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

DEFAULT_CATALOG_DIR = Path(__file__).parent / "data" / "shoe_catalog"

MODEL_FIELDS = [
    "model_id",
    "brand_id",
    "brand_name",
    "display_name",
    "series",
    "generation",
    "variant",
    "release_year",
    "gender",
    "surface",
    "category",
    "weight_g",
    "weight_size",
    "stack_heel_mm",
    "stack_forefoot_mm",
    "drop_mm",
    "plate_type",
    "plate_name",
    "foam_tech",
    "foam_material",
    "foam_process",
    "upper_tech",
    "outsole_tech",
    "energy_return_pct",
    "pace_sweet_fast_s",
    "pace_sweet_slow_s",
    "pace_usable_fast_s",
    "pace_usable_slow_s",
    "max_distance_km",
    "min_cadence",
    "cushion",
    "stability",
    "propulsion",
    "responsiveness",
    "durability",
    "weight_score",
    "life_km_min",
    "life_km_max",
    "effective_life_km",
    "life_basis",
    "preferred_for",
    "not_for",
    "usage_tags",
    "note",
    "confidence",
    "reviewed_at",
    "schema_version",
]

ALIAS_FIELDS = ["model_id", "brand_id", "alias", "alias_type", "source_id"]
MEASUREMENT_FIELDS = [
    "model_id",
    "size_system",
    "size_value",
    "weight_g",
    "stack_heel_mm",
    "stack_forefoot_mm",
    "drop_mm",
    "measurement_type",
    "is_reference",
    "source_id",
    "note",
]
SOURCE_FIELDS = [
    "model_id",
    "source_id",
    "field_name",
    "source_type",
    "citation",
    "url",
    "accessed_at",
    "confidence",
    "note",
]

TABLE_FILES = {
    "models": ("shoe_models.csv", MODEL_FIELDS),
    "aliases": ("shoe_aliases.csv", ALIAS_FIELDS),
    "measurements": ("shoe_measurements.csv", MEASUREMENT_FIELDS),
    "sources": ("shoe_sources.csv", SOURCE_FIELDS),
}

NUMERIC_MODEL_FIELDS = {
    "release_year",
    "weight_g",
    "stack_heel_mm",
    "stack_forefoot_mm",
    "drop_mm",
    "energy_return_pct",
    "pace_sweet_fast_s",
    "pace_sweet_slow_s",
    "pace_usable_fast_s",
    "pace_usable_slow_s",
    "max_distance_km",
    "min_cadence",
    "cushion",
    "stability",
    "propulsion",
    "responsiveness",
    "durability",
    "weight_score",
    "life_km_min",
    "life_km_max",
    "effective_life_km",
    "schema_version",
}

NUMERIC_MEASUREMENT_FIELDS = {
    "weight_g",
    "stack_heel_mm",
    "stack_forefoot_mm",
    "drop_mm",
    "is_reference",
}

LIST_MODEL_FIELDS = {"preferred_for", "not_for", "usage_tags"}

SURFACES = {"road", "trail"}
CATEGORIES = {"A", "B", "C", "D", "E", "T"}
GENDERS = {"men", "women", "unisex"}
CONFIDENCES = {"high", "medium", "low"}
SOURCE_TYPES = {"official", "review", "community", "personal", "measurement"}
SCENARIO_TYPES = {
    "E",
    "R",
    "T",
    "I",
    "REP",
    "MP",
    "LONG",
    "MP_LONG",
    "RACE",
    "STRIDES",
}
TRAIT_FIELDS = (
    "cushion",
    "stability",
    "propulsion",
    "responsiveness",
    "durability",
    "weight_score",
)
PACE_FIELDS = (
    "pace_sweet_fast_s",
    "pace_sweet_slow_s",
    "pace_usable_fast_s",
    "pace_usable_slow_s",
)
REQUIRED_MODEL_FIELDS = (
    "model_id",
    "brand_id",
    "brand_name",
    "display_name",
    "series",
    "generation",
    "variant",
    "gender",
    "surface",
    "category",
    "confidence",
    "reviewed_at",
    "schema_version",
)
REQUIRED_ALIAS_FIELDS = ("model_id", "brand_id", "alias", "alias_type", "source_id")
REQUIRED_MEASUREMENT_FIELDS = (
    "model_id",
    "size_system",
    "size_value",
    "measurement_type",
    "source_id",
)
REQUIRED_SOURCE_FIELDS = (
    "model_id",
    "source_id",
    "field_name",
    "source_type",
    "citation",
    "accessed_at",
    "confidence",
)
TRAIT_LABELS = {
    "cushion": "缓震",
    "stability": "稳定",
    "propulsion": "推进",
    "responsiveness": "响应",
    "durability": "耐久",
    "weight": "轻量",
}
RECOMMENDATION_REQUIRED_FIELDS = (
    ("weightG", "重量"),
    ("stackR", "后跟厚度"),
    ("stackF", "前掌厚度"),
    ("drop", "落差"),
    ("paceSweet", "配速甜区"),
    ("paceUsable", "可用配速"),
    ("maxDistanceKm", "单次上限"),
    ("lifeKm", "参考寿命"),
)


@dataclass(frozen=True)
class Catalog:
    models: list[dict[str, Any]]
    aliases: list[dict[str, Any]]
    measurements: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    header_errors: tuple[str, ...] = ()
    load_errors: tuple[str, ...] = ()


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"缺少表头：{path}")
        return [dict(row) for row in reader]


def _read_table(
    path: Path, expected: list[str], errors: list[str]
) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames
        if header is None:
            errors.append(f"表头缺失：{path.name}")
            return []
        if list(header) != expected:
            errors.append(f"表头与契约不一致：{path.name}")
            return []
        rows: list[dict[str, str]] = []
        for row in reader:
            if None in row:
                errors.append(f"列数超出表头：{path.name} 第 {reader.line_num} 行")
                continue
            rows.append(dict(row))
        return rows


def _number(value: Any) -> int | float | None:
    text = str(value if value is not None else "").strip()
    if not text:
        return None
    number = float(text)
    return int(number) if number.is_integer() else number


def _list(value: Any) -> list[str]:
    text = str(value if value is not None else "").strip()
    return [part.strip() for part in text.split("|") if part.strip()]


def _convert_model(row: dict[str, str], errors: list[str]) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for key, value in row.items():
        text = (value or "").strip()
        if key in NUMERIC_MODEL_FIELDS:
            try:
                converted[key] = _number(text)
            except ValueError:
                errors.append(f"数值无效：{row.get('model_id')}.{key}={text}")
                converted[key] = None
        elif key in LIST_MODEL_FIELDS:
            converted[key] = _list(text)
        else:
            converted[key] = text or None
    return converted


def _convert_measurement(row: dict[str, str], errors: list[str]) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for key, value in row.items():
        text = (value or "").strip()
        if key in NUMERIC_MEASUREMENT_FIELDS:
            try:
                converted[key] = _number(text)
            except ValueError:
                errors.append(f"数值无效：{row.get('model_id')}.{key}={text}")
                converted[key] = None
        else:
            converted[key] = text or None
    return converted


def _convert_plain(row: dict[str, str]) -> dict[str, Any]:
    return {key: ((value or "").strip() or None) for key, value in row.items()}


def _key(value: Any) -> str:
    text = str(value if value is not None else "").lower().replace("km", "公里")
    text = re.sub(r"v(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\.0(?!\d)", "", text)
    text = re.sub(r"(?<=\d)\.(?=\d)", "\x00", text)
    text = re.sub(r"[^0-9a-z\u4e00-\u9fa5\x00]", "", text)
    return text.replace("\x00", ".")


def load_catalog(directory: Path) -> Catalog:
    header_errors: list[str] = []
    load_errors: list[str] = []
    rows: dict[str, list[dict[str, Any]]] = {}
    for table, (filename, header) in TABLE_FILES.items():
        raw = _read_table(directory / filename, header, header_errors)
        if table == "models":
            rows[table] = [_convert_model(row, load_errors) for row in raw]
        elif table == "measurements":
            rows[table] = [_convert_measurement(row, load_errors) for row in raw]
        else:
            rows[table] = [_convert_plain(row) for row in raw]
    return Catalog(
        models=rows["models"],
        aliases=rows["aliases"],
        measurements=rows["measurements"],
        sources=rows["sources"],
        header_errors=tuple(header_errors),
        load_errors=tuple(load_errors),
    )


def _missing_fields(table: str, row: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    return [
        f"{table} 缺少必填字段：{field}（{row.get('model_id')}）"
        for field in required
        if row.get(field) in (None, "")
    ]


def validate_catalog(catalog: Catalog) -> list[str]:
    errors: list[str] = list(catalog.header_errors) + list(catalog.load_errors)

    ids = [row["model_id"] for row in catalog.models]
    for model_id in sorted({value for value in ids if value and ids.count(value) > 1}):
        errors.append(f"model_id 重复：{model_id}")

    identities = [_identity_tuple(row) for row in catalog.models]
    for identity in sorted({value for value in identities if identities.count(value) > 1}):
        errors.append(
            "品牌/系列/代际/版本组合重复："
            f"{identity[0]}/{identity[1]}/{identity[2]}/{identity[3]}"
        )

    known = set(ids)
    for table_name, rows, required in (
        ("alias", catalog.aliases, REQUIRED_ALIAS_FIELDS),
        ("measurement", catalog.measurements, REQUIRED_MEASUREMENT_FIELDS),
        ("source", catalog.sources, REQUIRED_SOURCE_FIELDS),
    ):
        for row in rows:
            errors.extend(_missing_fields(table_name, row, required))
            if row["model_id"] not in known:
                errors.append(f"{table_name} 引用未知型号：{row['model_id']}")

    for row in catalog.models:
        errors.extend(_missing_fields("model", row, REQUIRED_MODEL_FIELDS))
        if row["schema_version"] != 1:
            errors.append(f"schema_version 必须为 1：{row['model_id']}")
        if row["surface"] not in SURFACES:
            errors.append(f"surface 无效：{row['model_id']}={row['surface']}")
        if row["category"] not in CATEGORIES:
            errors.append(f"category 无效：{row['model_id']}={row['category']}")
        if row["gender"] not in GENDERS:
            errors.append(f"gender 无效：{row['model_id']}={row['gender']}")
        if row["confidence"] not in CONFIDENCES:
            errors.append(f"置信度无效：{row['model_id']}")
        for key in PACE_FIELDS:
            value = row[key]
            if value is not None and not 120 <= value <= 900:
                errors.append(f"配速越界：{row['model_id']}.{key}={value}")
        for fast_key, slow_key in (
            ("pace_sweet_fast_s", "pace_sweet_slow_s"),
            ("pace_usable_fast_s", "pace_usable_slow_s"),
        ):
            if (row[fast_key] is None) != (row[slow_key] is None):
                errors.append(
                    f"配速区间不完整：{row['model_id']}.{fast_key}/{slow_key}"
                )
        for key in ("preferred_for", "not_for"):
            for scenario in row[key]:
                if scenario not in SCENARIO_TYPES:
                    errors.append(
                        f"场景无效：{row['model_id']}.{key}={scenario}"
                    )
        for key in TRAIT_FIELDS:
            value = row[key]
            if value is not None and not 1 <= value <= 5:
                errors.append(f"六维评分越界：{row['model_id']}.{key}={value}")
        if (
            row["life_km_min"] is not None
            and row["life_km_max"] is not None
            and row["life_km_min"] > row["life_km_max"]
        ):
            errors.append(f"寿命区间颠倒：{row['model_id']}")

    for row in catalog.sources:
        if row["source_type"] not in SOURCE_TYPES:
            errors.append(f"来源类型无效：{row['model_id']}/{row['source_id']}")
        if row["confidence"] not in CONFIDENCES:
            errors.append(f"来源置信度无效：{row['model_id']}/{row['source_id']}")
        if row["url"] and not str(row["url"]).lower().startswith(("http://", "https://")):
            errors.append(f"来源 URL 无效：{row['model_id']}/{row['source_id']}")
        if not row["citation"]:
            errors.append(f"来源缺少引用：{row['model_id']}/{row['source_id']}")

    alias_keys: set[tuple[Any, ...]] = set()
    for row in catalog.aliases:
        key = (row["model_id"], _key(row["alias"]), row["alias_type"])
        if key in alias_keys:
            errors.append(f"别名重复：{row['model_id']}/{row['alias']}")
        alias_keys.add(key)

    measurement_keys: set[tuple[Any, ...]] = set()
    for row in catalog.measurements:
        key = (
            row["model_id"],
            row["size_system"],
            row["size_value"],
            row["measurement_type"],
            row["source_id"],
        )
        if key in measurement_keys:
            errors.append(
                f"测量重复：{row['model_id']}/{row['size_system']} {row['size_value']}"
            )
        measurement_keys.add(key)

    source_keys = {(row["model_id"], row["source_id"]) for row in catalog.sources}
    for row in catalog.aliases + catalog.measurements:
        if (row["model_id"], row["source_id"]) not in source_keys:
            errors.append(f"来源引用不存在：{row['model_id']}/{row['source_id']}")
    return errors


def model_to_spec(row: dict[str, Any]) -> dict[str, Any]:
    life_km = row["effective_life_km"] or row["life_km_max"]
    traits = {
        key: row[key]
        for key in ("cushion", "stability", "propulsion", "responsiveness", "durability")
        if row[key] is not None
    }
    if row["weight_score"] is not None:
        traits["weight"] = row["weight_score"]
    sweet = None
    if row["pace_sweet_fast_s"] is not None and row["pace_sweet_slow_s"] is not None:
        sweet = {"fast": row["pace_sweet_fast_s"], "slow": row["pace_sweet_slow_s"]}
    usable = None
    if row["pace_usable_fast_s"] is not None and row["pace_usable_slow_s"] is not None:
        usable = {"fast": row["pace_usable_fast_s"], "slow": row["pace_usable_slow_s"]}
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
        "paceSweet": sweet,
        "paceUsable": usable,
        "maxDistanceKm": row["max_distance_km"],
        "minCadence": row["min_cadence"],
        "traits": traits or None,
        "notFor": row["not_for"],
        "preferredFor": row["preferred_for"],
        "usageTags": row["usage_tags"],
        "foam": {
            "tech": row["foam_tech"],
            "material": row["foam_material"],
            "process": row["foam_process"],
        },
        "lifeRangeKm": {"min": row["life_km_min"], "max": row["life_km_max"]},
        "lifeBasis": row["life_basis"],
        "energyReturnPct": row["energy_return_pct"],
        "note": row["note"],
    }


def import_catalog(conn: sqlite3.Connection, directory: Path) -> dict[str, int]:
    catalog = load_catalog(directory)
    errors = validate_catalog(catalog)
    if errors:
        raise ValueError("；".join(errors))

    with conn:
        for row in catalog.models:
            _, _, generation, variant = _identity_tuple(row)
            conn.execute(
                "INSERT INTO shoe_models ("
                "id, brand_id, brand_name, series, series_key, generation, variant, "
                "release_year, surface, category, spec_json, confidence, reviewed_at, "
                "schema_version, retired"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0) "
                "ON CONFLICT(id) DO UPDATE SET "
                "brand_id = excluded.brand_id, brand_name = excluded.brand_name, "
                "series = excluded.series, series_key = excluded.series_key, "
                "generation = excluded.generation, variant = excluded.variant, "
                "release_year = excluded.release_year, surface = excluded.surface, "
                "category = excluded.category, spec_json = excluded.spec_json, "
                "confidence = excluded.confidence, reviewed_at = excluded.reviewed_at, "
                "schema_version = excluded.schema_version, retired = 0",
                (
                    row["model_id"],
                    row["brand_id"],
                    row["brand_name"],
                    row["series"],
                    _key(row["series"]),
                    generation,
                    variant,
                    row["release_year"],
                    row["surface"],
                    row["category"],
                    json.dumps(model_to_spec(row), ensure_ascii=False),
                    row["confidence"],
                    row["reviewed_at"],
                    row["schema_version"],
                ),
            )

        model_ids = [row["model_id"] for row in catalog.models]
        if model_ids:
            placeholders = ", ".join("?" for _ in model_ids)
            for table in ("shoe_aliases", "shoe_measurements", "shoe_sources"):
                conn.execute(
                    f"DELETE FROM {table} WHERE model_id IN ({placeholders})",
                    model_ids,
                )
            conn.execute(
                f"UPDATE shoe_models SET retired = 1 WHERE id NOT IN ({placeholders})",
                model_ids,
            )
        else:
            conn.execute("UPDATE shoe_models SET retired = 1")

        for row in catalog.aliases:
            conn.execute(
                "INSERT INTO shoe_aliases ("
                "model_id, brand_id, alias, normalized_alias, alias_type, source_id"
                ") VALUES (?, ?, ?, ?, ?, ?)",
                (
                    row["model_id"],
                    row["brand_id"],
                    row["alias"],
                    _key(row["alias"]),
                    row["alias_type"],
                    row["source_id"],
                ),
            )

        for row in catalog.measurements:
            conn.execute(
                "INSERT INTO shoe_measurements ("
                "model_id, size_system, size_value, weight_g, stack_heel_mm, "
                "stack_forefoot_mm, drop_mm, measurement_type, is_reference, source_id, note"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["model_id"],
                    row["size_system"],
                    row["size_value"],
                    row["weight_g"],
                    row["stack_heel_mm"],
                    row["stack_forefoot_mm"],
                    row["drop_mm"],
                    row["measurement_type"],
                    int(row["is_reference"] or 0),
                    row["source_id"],
                    row["note"],
                ),
            )

        for row in catalog.sources:
            conn.execute(
                "INSERT INTO shoe_sources ("
                "model_id, source_id, field_name, source_type, citation, url, "
                "accessed_at, confidence, note"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(model_id, source_id, field_name) DO UPDATE SET "
                "source_type = excluded.source_type, citation = excluded.citation, "
                "url = excluded.url, accessed_at = excluded.accessed_at, "
                "confidence = excluded.confidence, note = excluded.note",
                (
                    row["model_id"],
                    row["source_id"],
                    row["field_name"],
                    row["source_type"],
                    row["citation"],
                    row["url"],
                    row["accessed_at"],
                    row["confidence"],
                    row["note"],
                ),
            )

    return {
        "models": len(catalog.models),
        "aliases": len(catalog.aliases),
        "measurements": len(catalog.measurements),
        "sources": len(catalog.sources),
    }


def recommendation_status(
    spec: dict[str, Any], confidence: str
) -> dict[str, Any]:
    missing: list[str] = []
    reasons: list[str] = []
    for field, label in RECOMMENDATION_REQUIRED_FIELDS:
        value = spec.get(field)
        if field == "lifeKm":
            if value is None:
                missing.append(field)
                reasons.append("参考寿命未知")
            elif (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                missing.append(field)
                reasons.append("参考寿命无效")
            continue
        if value is None:
            missing.append(field)
            reasons.append(f"缺少{label}")
    traits = spec.get("traits") or {}
    missing_traits = [key for key in TRAIT_LABELS if traits.get(key) is None]
    if missing_traits:
        missing.extend(f"traits.{key}" for key in missing_traits)
        reasons.append("六维评分不完整")
    if confidence == "low":
        reasons.append("型号置信度低")
    return {
        "recommendable": not missing and confidence != "low",
        "missing_fields": missing,
        "exclusion_reasons": reasons,
    }


def models_by_id(
    conn: sqlite3.Connection, model_ids: list[str] | set[str]
) -> dict[str, dict[str, Any]]:
    ids = sorted({str(model_id) for model_id in model_ids if model_id})
    if not ids:
        return {}
    placeholders = ", ".join("?" for _ in ids)
    models = {
        row["id"]: row
        for row in conn.execute(
            f"SELECT * FROM shoe_models WHERE id IN ({placeholders})", ids
        ).fetchall()
    }
    measurements: dict[str, list[dict[str, Any]]] = {model_id: [] for model_id in ids}
    for row in conn.execute(
        "SELECT * FROM shoe_measurements "
        f"WHERE model_id IN ({placeholders}) ORDER BY model_id, is_reference DESC, size_value",
        ids,
    ).fetchall():
        measurements[row["model_id"]].append(dict(row))
    sources: dict[str, list[dict[str, Any]]] = {model_id: [] for model_id in ids}
    for row in conn.execute(
        "SELECT * FROM shoe_sources "
        f"WHERE model_id IN ({placeholders}) ORDER BY model_id, source_id, field_name",
        ids,
    ).fetchall():
        sources[row["model_id"]].append(dict(row))
    result: dict[str, dict[str, Any]] = {}
    for model_id in ids:
        row = models.get(model_id)
        if row is None:
            continue
        spec = json.loads(row["spec_json"])
        status = recommendation_status(spec, row["confidence"])
        result[model_id] = {
            "id": row["id"],
            "series": row["series"],
            "generation": row["generation"],
            "variant": row["variant"],
            "spec": spec,
            "measurements": measurements[model_id],
            "sources": sources[model_id],
            "confidence": row["confidence"],
            "retired": bool(row["retired"]),
            **status,
        }
    return result


BRAND_ALIASES = {
    "qiaodan": "qiaodan",
    "qiandan": "qiaodan",
    "乔丹": "qiaodan",
    "中乔": "qiaodan",
    "li-ning": "li-ning",
    "lining": "li-ning",
    "李宁": "li-ning",
    "anta": "anta",
    "安踏": "anta",
    "do-win": "do-win",
    "dowin": "do-win",
    "多威": "do-win",
    "xtep": "xtep",
    "特步": "xtep",
    "361": "361",
    "361°": "361",
    "361º": "361",
}


def normalize_brand(value: str) -> str:
    text = str(value or "").strip().lower()
    if text in BRAND_ALIASES:
        return BRAND_ALIASES[text]
    return re.sub(r"[^0-9a-z\u4e00-\u9fa5]+", "-", text).strip("-")


def normalize_generation(value: str | None) -> str | None:
    text = str(value or "").strip().lower().replace("第二代", "2").replace("第一代", "1")
    text = re.sub(r"^(?:v|ver\.?|version)\s*", "", text)
    text = re.sub(r"\s*代$", "", text)
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text or None


def normalize_name(value: str) -> str:
    return _key(value)


def _identity_tuple(row: dict[str, Any]) -> tuple[str, str, str, str]:
    generation = normalize_generation(str(row["generation"])) or str(
        row["generation"]
    ).strip()
    variant = str(row["variant"]).strip().lower()
    return (row["brand_id"], _key(row["series"]), generation, variant)


def _brand_tokens(row: sqlite3.Row | dict[str, Any]) -> set[str]:
    brand_id = row["brand_id"] or ""
    brand_name = row["brand_name"] or ""
    tokens = {_key(brand_id), _key(brand_name)}
    tokens.update(
        _key(alias) for alias, target in BRAND_ALIASES.items() if target == brand_id
    )
    return {token for token in tokens if token}


def _strip_brand(value: str, row: sqlite3.Row | dict[str, Any]) -> str:
    text = value
    tokens = sorted(_brand_tokens(row), key=len, reverse=True)
    stripped = True
    while stripped:
        stripped = False
        for token in tokens:
            if text.startswith(token) and len(text) > len(token):
                text = text[len(token):]
                stripped = True
                break
    return text


def _query_variants(name: str, row: sqlite3.Row | dict[str, Any]) -> set[str]:
    variants = {name}
    stripped = _strip_brand(name, row)
    variants.add(stripped)
    generation = row["generation"] or ""
    variant = row["variant"] or ""
    suffixes = (
        generation + variant,
        generation + "代" + variant,
        generation + "代",
        generation,
        variant,
    )
    generation_suffixes = (
        {
            generation,
            generation + "代",
            generation + variant,
            generation + "代" + variant,
        }
        if generation.isdigit()
        else set()
    )
    for base in (name, stripped):
        for suffix in suffixes:
            if suffix and base.endswith(suffix) and len(base) > len(suffix):
                prefix = base[: -len(suffix)]
                # A trailing digit after a numeric generation suffix is usually a
                # size (e.g. "飞影PB4 42" ending in ...442) or part of a multi-digit
                # generation (e.g. "风行11代" matching generation 1), not a marker.
                if suffix in generation_suffixes and prefix[-1:].isdigit():
                    continue
                variants.add(prefix)
    return {value for value in variants if value}


def _identity_keys(row: sqlite3.Row | dict[str, Any]) -> set[str]:
    spec = json.loads(row["spec_json"])
    series = row["series_key"] or _key(row["series"])
    display = _key(spec.get("name"))
    generation = row["generation"] or ""
    variant = row["variant"] or ""
    keys: set[str] = set()
    for base in (series, display):
        if not base:
            continue
        keys.add(base)
        keys.add(_strip_brand(base, row))
        for suffix in (generation, variant, generation + variant):
            keys.add(base + suffix)
            keys.add(_strip_brand(base, row) + suffix)
    return {value for value in keys if value}


# `_key` preserves decimal points between digits, so 42.5 stays 42.5 (and 40.5).
SIZE_SUFFIX = re.compile(r"^(?:3[5-9]|4[0-9]|50)(?:\.?5)?$")
CHINESE_GENERATION_SUFFIX = re.compile(r"(?:第)?[0-9一二三四五六七八九十]+代")
VARIANT_TOKENS = ("pro", "se", "tr", "pb", "gt")


def _prefix_identity_match(variants: set[str], row: sqlite3.Row) -> bool:
    variant = (row["variant"] or "").lower()
    for key in sorted(_identity_keys(row), key=len, reverse=True):
        if len(key) < 4:
            continue
        for value in variants:
            if not value.startswith(key) or len(value) <= len(key):
                continue
            rest = value[len(key):]
            if SIZE_SUFFIX.match(rest):
                return True
            if re.search(r"[a-z]", rest):
                if variant and variant in rest:
                    remaining = rest.replace(variant, "", 1)
                    if not re.search(r"[a-z]", remaining) and remaining[:1] and not remaining[:1].isdigit():
                        return True
                continue
            if re.match(r"^[\u4e00-\u9fa5]", rest):
                return not CHINESE_GENERATION_SUFFIX.search(rest)
    return False


def _row_generation_matches(row: sqlite3.Row, generation: str | None) -> bool:
    return generation is None or (row["generation"] or "") == generation


def _row_variant_matches(row: sqlite3.Row, variant: str | None) -> bool:
    return variant is None or (row["variant"] or "").lower() == variant


def _matched_result(
    conn: sqlite3.Connection, model_id: str, confidence: str
) -> dict[str, Any]:
    model = models_by_id(conn, [model_id]).get(model_id)
    return {
        "status": "matched",
        "model": model,
        "candidates": [],
        "confidence": confidence,
        "missing_fields": model["missing_fields"] if model else [],
        "recommendable": model["recommendable"] if model else False,
        "exclusion_reasons": model["exclusion_reasons"] if model else [],
    }


def _candidate_payload(
    conn: sqlite3.Connection, model_ids: list[str]
) -> list[dict[str, Any]]:
    models = models_by_id(conn, model_ids)
    return [models[model_id] for model_id in model_ids if model_id in models]


def match_model(
    conn: sqlite3.Connection,
    brand: str,
    name: str,
    generation: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    name_norm = normalize_name(name)
    if not name_norm:
        return {
            "status": "not_found",
            "model": None,
            "candidates": [],
            "confidence": None,
            "missing_fields": ["name"],
            "recommendable": False,
            "exclusion_reasons": ["缺少鞋款名称"],
        }

    brand_id = normalize_brand(brand) if str(brand or "").strip() else ""
    generation_norm = normalize_generation(generation)
    variant_norm = str(variant or "").strip().lower() or None

    sql = "SELECT * FROM shoe_models WHERE retired = 0"
    params: list[str] = []
    if brand_id:
        sql += " AND brand_id = ?"
        params.append(brand_id)
    rows = conn.execute(sql, params).fetchall()
    by_id = {row["id"]: row for row in rows}

    identity_matches: list[sqlite3.Row] = []
    for row in rows:
        if not _row_generation_matches(row, generation_norm):
            continue
        if not _row_variant_matches(row, variant_norm):
            continue
        variants = _query_variants(name_norm, row)
        if _identity_keys(row) & variants or _prefix_identity_match(variants, row):
            identity_matches.append(row)
    if len(identity_matches) == 1:
        return _matched_result(conn, identity_matches[0]["id"], "exact")
    if len(identity_matches) > 1:
        ids = [row["id"] for row in identity_matches][:5]
        return {
            "status": "ambiguous",
            "model": None,
            "candidates": _candidate_payload(conn, ids),
            "confidence": None,
            "missing_fields": [] if variant_norm else ["variant"],
            "recommendable": None,
            "exclusion_reasons": [],
        }

    alias_sql = "SELECT model_id, brand_id, normalized_alias FROM shoe_aliases"
    alias_params: list[str] = []
    if brand_id:
        alias_sql += " WHERE brand_id = ?"
        alias_params.append(brand_id)
    alias_models: list[str] = []
    for alias_row in conn.execute(alias_sql, alias_params).fetchall():
        row = by_id.get(alias_row["model_id"])
        if row is None:
            continue
        if not _row_generation_matches(row, generation_norm):
            continue
        if not _row_variant_matches(row, variant_norm):
            continue
        if (
            alias_row["normalized_alias"] in _query_variants(name_norm, row)
            and row["id"] not in alias_models
        ):
            alias_models.append(row["id"])
    if len(alias_models) == 1:
        return _matched_result(conn, alias_models[0], "alias")
    if len(alias_models) > 1:
        return {
            "status": "ambiguous",
            "model": None,
            "candidates": _candidate_payload(conn, alias_models[:5]),
            "confidence": None,
            "missing_fields": [] if variant_norm else ["variant"],
            "recommendable": None,
            "exclusion_reasons": [],
        }

    alias_texts: dict[str, list[str]] = {}
    alias_rows = conn.execute(
        "SELECT model_id, normalized_alias FROM shoe_aliases"
    ).fetchall()
    for alias_row in alias_rows:
        alias_texts.setdefault(alias_row["model_id"], []).append(
            alias_row["normalized_alias"]
        )
    scored: list[tuple[float, str]] = []
    for row in rows:
        if not _row_generation_matches(row, generation_norm):
            continue
        if variant_norm and not _row_variant_matches(row, variant_norm):
            continue
        texts = set(_identity_keys(row)) | set(alias_texts.get(row["id"], []))
        score = max(
            (SequenceMatcher(None, name_norm, text).ratio() for text in texts),
            default=0.0,
        )
        if score >= 0.5:
            scored.append((score, row["id"]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    suggestion_ids = [model_id for _, model_id in scored[:5]]
    return {
        "status": "not_found",
        "model": None,
        "candidates": _candidate_payload(conn, suggestion_ids),
        "confidence": None,
        "missing_fields": [],
        "recommendable": None,
        "exclusion_reasons": [],
    }
