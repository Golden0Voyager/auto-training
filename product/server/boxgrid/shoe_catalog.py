from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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


@dataclass(frozen=True)
class Catalog:
    models: list[dict[str, Any]]
    aliases: list[dict[str, Any]]
    measurements: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    header_errors: tuple[str, ...] = ()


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
        return [dict(row) for row in reader]


def _number(value: Any) -> int | float | None:
    text = str(value if value is not None else "").strip()
    if not text:
        return None
    number = float(text)
    return int(number) if number.is_integer() else number


def _list(value: Any) -> list[str]:
    text = str(value if value is not None else "").strip()
    return [part.strip() for part in text.split("|") if part.strip()]


def _convert_model(row: dict[str, str]) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for key, value in row.items():
        text = (value or "").strip()
        if key in NUMERIC_MODEL_FIELDS:
            converted[key] = _number(text)
        elif key in LIST_MODEL_FIELDS:
            converted[key] = _list(text)
        else:
            converted[key] = text or None
    return converted


def _convert_measurement(row: dict[str, str]) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for key, value in row.items():
        text = (value or "").strip()
        if key in NUMERIC_MEASUREMENT_FIELDS:
            converted[key] = _number(text)
        else:
            converted[key] = text or None
    return converted


def _convert_plain(row: dict[str, str]) -> dict[str, Any]:
    return {key: ((value or "").strip() or None) for key, value in row.items()}


def _key(value: Any) -> str:
    text = str(value if value is not None else "").lower().replace("km", "公里")
    text = re.sub(r"v(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\.0(?!\d)", "", text)
    return re.sub(r"[^0-9a-z\u4e00-\u9fa5]", "", text)


def load_catalog(directory: Path) -> Catalog:
    errors: list[str] = []
    rows: dict[str, list[dict[str, Any]]] = {}
    for table, (filename, header) in TABLE_FILES.items():
        raw = _read_table(directory / filename, header, errors)
        if table == "models":
            rows[table] = [_convert_model(row) for row in raw]
        elif table == "measurements":
            rows[table] = [_convert_measurement(row) for row in raw]
        else:
            rows[table] = [_convert_plain(row) for row in raw]
    return Catalog(
        models=rows["models"],
        aliases=rows["aliases"],
        measurements=rows["measurements"],
        sources=rows["sources"],
        header_errors=tuple(errors),
    )


def _missing_fields(table: str, row: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    return [
        f"{table} 缺少必填字段：{field}（{row.get('model_id')}）"
        for field in required
        if row.get(field) in (None, "")
    ]


def validate_catalog(catalog: Catalog) -> list[str]:
    errors: list[str] = list(catalog.header_errors)

    ids = [row["model_id"] for row in catalog.models]
    for model_id in sorted({value for value in ids if value and ids.count(value) > 1}):
        errors.append(f"model_id 重复：{model_id}")

    identities = [
        (
            row["brand_id"],
            _key(row["series"]),
            str(row["generation"]),
            str(row["variant"]),
        )
        for row in catalog.models
    ]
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
        for key in TRAIT_FIELDS:
            value = row[key]
            if value is None or not 1 <= value <= 5:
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
        if not row["citation"]:
            errors.append(f"来源缺少引用：{row['model_id']}/{row['source_id']}")

    source_keys = {(row["model_id"], row["source_id"]) for row in catalog.sources}
    for row in catalog.aliases + catalog.measurements:
        if (row["model_id"], row["source_id"]) not in source_keys:
            errors.append(f"来源引用不存在：{row['model_id']}/{row['source_id']}")
    return errors
