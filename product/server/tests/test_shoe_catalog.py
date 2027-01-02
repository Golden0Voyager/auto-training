from pathlib import Path
from typing import Any

import pytest

from boxgrid.shoe_catalog import Catalog, load_catalog, validate_catalog


def write_minimal_catalog(root: Path) -> None:
    root.mkdir(exist_ok=True)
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
    write_minimal_catalog(tmp_path)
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


def test_duplicate_model_id_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    duplicate = models.splitlines()[1]
    (tmp_path / "shoe_models.csv").write_text(
        models + duplicate + "\n", encoding="utf-8"
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("重复" in error and "qiaodan.pb4" in error for error in errors)


def test_out_of_range_pace_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",240,330,235,340,", ",60,330,235,340,"), encoding="utf-8"
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("配速越界" in error and "pace_sweet_fast_s" in error for error in errors)


def test_alias_with_unknown_source_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    (tmp_path / "shoe_aliases.csv").write_text(
        "model_id,brand_id,alias,alias_type,source_id\n"
        "qiaodan.pb4,qiaodan,飞影PB4,abbreviation,missing-source\n",
        encoding="utf-8",
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("来源引用不存在" in error and "missing-source" in error for error in errors)


def test_wrong_table_header_is_reported(tmp_path):
    write_minimal_catalog(tmp_path)
    (tmp_path / "shoe_sources.csv").write_text(
        "model_id,source_id,citation\nqiaodan.pb4,official,缺字段\n",
        encoding="utf-8",
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("表头" in error and "shoe_sources.csv" in error for error in errors)


def test_import_is_idempotent(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog

    write_minimal_catalog(tmp_path)
    first = import_catalog(conn, tmp_path)
    second = import_catalog(conn, tmp_path)
    assert first == {"models": 1, "aliases": 1, "measurements": 1, "sources": 2}
    assert second == first
    assert conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM shoe_aliases").fetchone()[0] == 1


def test_old_user_shoes_gain_model_columns(tmp_path):
    import sqlite3

    from boxgrid import db

    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE user_shoes (id TEXT PRIMARY KEY, nickname TEXT)")
    raw.close()
    migrated = db.connect(path)
    db.init_db(migrated, load_default_catalog=False)
    columns = {row["name"] for row in migrated.execute("PRAGMA table_info(user_shoes)")}
    assert {"model_id", "model_id_manual", "size"} <= columns
    migrated.close()


@pytest.mark.parametrize("value", ["2", "2.0", "v2", "V2.0", "2代", "第二代"])
def test_integer_generation_forms(value):
    from boxgrid.shoe_catalog import normalize_generation

    assert normalize_generation(value) == "2"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("乔丹", "qiaodan"), ("Qiaodan", "qiaodan"), ("李宁", "li-ning"), ("361°", "361")],
)
def test_brand_aliases_normalize(value, expected):
    from boxgrid.shoe_catalog import normalize_brand

    assert normalize_brand(value) == expected


def test_name_normalization_drops_punctuation_and_version_noise():
    from boxgrid.shoe_catalog import normalize_name

    assert normalize_name("飞影PB4.0") == "飞影pb4"
    assert normalize_name("Qiaodan 飞影 PB v4") == "qiaodan飞影pb4"


def test_unique_alias_matches(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="乔丹", name="飞影PB4", generation="4.0")
    assert result["status"] == "matched"
    assert result["model"]["spec"]["id"] == "qiaodan.pb4"
    assert result["confidence"] in {"exact", "alias"}


def test_unknown_never_autobinds_fuzzy_candidate(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="Qiaodan", name="飞影 PB 5")
    assert result["status"] == "not_found"
    assert result["model"] is None


def test_same_name_two_variants_is_ambiguous(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog, match_model

    write_minimal_catalog(tmp_path)
    rows = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    pro = rows.splitlines()[1].replace("qiaodan.pb4", "qiaodan.pb4pro").replace(
        ",4,standard,", ",4,pro,"
    )
    (tmp_path / "shoe_models.csv").write_text(rows + pro + "\n", encoding="utf-8")
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="Qiaodan", name="飞影 PB", generation="4")
    assert result["status"] == "ambiguous"
    assert len(result["candidates"]) == 2
    assert result["model"] is None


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
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    assert conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0] == 79
    for brand, name, generation, variant, model_id in EXPECTED:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_cli_catalog_validate_reports_seed(capsys):
    from boxgrid.cli import main
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR

    assert main(["catalog", "validate", "--data", str(DEFAULT_CATALOG_DIR)]) == 0
    assert "CSV 校验通过：79 款型号" in capsys.readouterr().out


def test_cli_catalog_validate_exits_nonzero_on_errors(tmp_path, capsys):
    from boxgrid.cli import main

    write_minimal_catalog(tmp_path)
    (tmp_path / "shoe_aliases.csv").write_text(
        "model_id,brand_id,alias,alias_type,source_id\n"
        "qiaodan.pb4,qiaodan,飞影PB4,abbreviation,missing-source\n",
        encoding="utf-8",
    )
    assert main(["catalog", "validate", "--data", str(tmp_path)]) == 1
    assert "来源引用不存在" in capsys.readouterr().out


def test_generation_is_canonicalized_on_import(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog, match_model

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",飞影 PB,4,standard,", ",飞影 PB,4.0,standard,"), encoding="utf-8"
    )
    import_catalog(conn, tmp_path)
    result = match_model(conn, brand="Qiaodan", name="飞影 PB 4.0", generation="4")
    assert result["status"] == "matched"
    assert result["model"]["id"] == "qiaodan.pb4"


def test_malformed_numeric_is_a_validation_error(tmp_path):
    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",A,196,42,", ",A,abc,42,"), encoding="utf-8"
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("数值无效" in error and "weight_g" in error for error in errors)


def test_duplicate_alias_row_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    aliases = (tmp_path / "shoe_aliases.csv").read_text(encoding="utf-8")
    duplicate = aliases.splitlines()[1]
    (tmp_path / "shoe_aliases.csv").write_text(
        aliases + duplicate + "\n", encoding="utf-8"
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("别名重复" in error for error in errors)


def test_unknown_scenario_value_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",知识库综合建议,LONG,", ",知识库综合建议,DAILY,"), encoding="utf-8"
    )
    errors = validate_catalog(load_catalog(tmp_path))
    assert any("场景无效" in error and "DAILY" in error for error in errors)


def test_import_writes_nothing_when_catalog_invalid(conn, tmp_path):
    import pytest

    from boxgrid.shoe_catalog import import_catalog

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    duplicate = models.splitlines()[1]
    (tmp_path / "shoe_models.csv").write_text(models + duplicate + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        import_catalog(conn, tmp_path)
    assert conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0] == 0


def test_extra_csv_columns_are_reported_before_conversion(tmp_path):
    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    lines = models.splitlines()
    lines[1] += ",extra"
    (tmp_path / "shoe_models.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    errors = validate_catalog(load_catalog(tmp_path))
    assert any(
        "列数超出表头" in error and "shoe_models.csv" in error and "第 2 行" in error
        for error in errors
    )


def test_generation_identity_collision_is_rejected(tmp_path):
    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    row = (
        models.splitlines()[1]
        .replace("qiaodan.pb4", "qiaodan.pb4b", 1)
        .replace(",飞影 PB,4,standard,", ",飞影 PB,4.0,standard,", 1)
    )
    (tmp_path / "shoe_models.csv").write_text(models + row + "\n", encoding="utf-8")
    errors = validate_catalog(load_catalog(tmp_path))
    assert any(
        "品牌/系列/代际/版本组合重复" in error and "qiaodan/飞影pb/4/standard" in error
        for error in errors
    )


def test_partial_pace_band_is_rejected_and_not_emitted(tmp_path):
    from boxgrid.shoe_catalog import model_to_spec

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",240,330,235,340,", ",240,,235,340,"), encoding="utf-8"
    )
    catalog = load_catalog(tmp_path)
    errors = validate_catalog(catalog)
    assert any("配速区间不完整" in error and "pace_sweet_fast_s" in error for error in errors)
    spec = model_to_spec(catalog.models[0])
    assert spec["paceSweet"] is None
    assert spec["paceUsable"] == {"fast": 235, "slow": 340}


def test_removed_model_is_retired_and_keeps_existing_user_links(conn, tmp_path):
    import pytest

    from boxgrid import shoes
    from boxgrid.shoe_catalog import import_catalog, match_model, models_by_id

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    shoe = shoes.create_shoe(conn, "u_local", "qiaodan.pb4", nickname="比赛鞋")
    for filename in (
        "shoe_models.csv",
        "shoe_aliases.csv",
        "shoe_measurements.csv",
        "shoe_sources.csv",
    ):
        path = tmp_path / filename
        header = path.read_text(encoding="utf-8").splitlines()[0]
        path.write_text(header + "\n", encoding="utf-8")
    import_catalog(conn, tmp_path)

    result = match_model(conn, brand="Qiaodan", name="飞影 PB 4.0")
    assert result["status"] == "not_found"
    assert result["model"] is None
    assert result["candidates"] == []
    model = models_by_id(conn, ["qiaodan.pb4"])["qiaodan.pb4"]
    assert model["retired"] is True
    linked = next(item for item in shoes.list_shoes(conn, "u_local") if item["id"] == shoe["id"])
    assert linked["model"]["spec"]["id"] == "qiaodan.pb4"
    with pytest.raises(KeyError):
        shoes.create_shoe(conn, "u_local", "qiaodan.pb4")


def test_reimport_drops_removed_sources(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog, models_by_id

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    sources = (tmp_path / "shoe_sources.csv").read_text(encoding="utf-8").splitlines()
    (tmp_path / "shoe_sources.csv").write_text(
        "\n".join(sources[:2]) + "\n", encoding="utf-8"
    )
    measurements = (tmp_path / "shoe_measurements.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_measurements.csv").write_text(
        measurements.replace(",1,review-1,", ",1,official,"), encoding="utf-8"
    )
    import_catalog(conn, tmp_path)
    model = models_by_id(conn, ["qiaodan.pb4"])["qiaodan.pb4"]
    assert [(row["source_id"], row["field_name"]) for row in model["sources"]] == [
        ("official", "foam_tech")
    ]


def test_half_size_suffix_matches_like_whole_size(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for name in ("飞影PB4 42", "飞影PB4 42.5"):
        result = match_model(conn, brand="", name=name)
        assert result["status"] == "matched", name
        assert result["model"]["id"] == "qiaodan.pb4", name


def test_chinese_generation_suffix_never_binds_wrong_generation(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for name in ("C202第七代", "飞影 PB 五代"):
        result = match_model(conn, brand="", name=name)
        assert result["status"] == "not_found", name
        assert result["model"] is None, name
        assert result["candidates"], name



def test_blank_traits_are_allowed(tmp_path):
    from boxgrid.shoe_catalog import model_to_spec

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",42,,4,3,3,3,4,5,400,800,", ",42,,,,,,,,400,800,"),
        encoding="utf-8",
    )
    catalog = load_catalog(tmp_path)
    assert validate_catalog(catalog) == []
    assert model_to_spec(catalog.models[0])["traits"] is None


QIAODAN_2025 = [
    ("qiaodan", "飞影 PB 5.0", "5", "standard", "qiaodan.pb5"),
    ("qiaodan", "飞影 PRO 2.0", "2", "pro", "qiaodan.fypro2"),
    ("qiaodan", "飞影 5.0", "5", "standard", "qiaodan.fy5"),
    ("qiaodan", "强风 3 PRO", "3", "pro", "qiaodan.qf3pro"),
    ("qiaodan", "强风 3.0", "3", "standard", "qiaodan.qf3"),
    ("qiaodan", "飞腾 2 PRO", "2", "pro", "qiaodan.ft2pro"),
    ("qiaodan", "飞腾 2.0", "2", "standard", "qiaodan.ft2"),
]


def test_qiaodan_2025_models_match(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_2025:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


QIAODAN_2021_2023 = [
    ("qiaodan", "风行10代", "10", "standard", "qiaodan.fx10"),
    ("qiaodan", "飞影 1.0", "1", "standard", "qiaodan.fy1"),
    ("qiaodan", "飞影 PB 2.0", "2", "standard", "qiaodan.pb2"),
    ("qiaodan", "飞影 2.0", "2", "standard", "qiaodan.fy2"),
    ("qiaodan", "风行11代", "11", "standard", "qiaodan.fx11"),
    ("qiaodan", "强风", "1", "standard", "qiaodan.qf1"),
    ("qiaodan", "飞影 PB 3.0", "3", "standard", "qiaodan.pb3"),
    ("qiaodan", "飞影 Plaid 1.0", "1", "standard", "qiaodan.plaid1"),
    ("qiaodan", "飞影 3.0", "3", "standard", "qiaodan.fy3"),
    ("qiaodan", "风行12代", "12", "standard", "qiaodan.fx12"),
    ("qiaodan", "强风SE", "1", "se", "qiaodan.qf1se"),
    ("qiaodan", "风行PRO", "1", "pro", "qiaodan.fxpro"),
]


def test_chinese_generation_suffix_does_not_match_shorter_generation(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for name, model_id in (
        ("风行10代", "qiaodan.fx10"),
        ("风行11代", "qiaodan.fx11"),
        ("风行12代", "qiaodan.fx12"),
    ):
        result = match_model(conn, brand="Qiaodan", name=name)
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_historical_models_match_by_identity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_2021_2023:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_historical_model_is_not_found_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import (
        DEFAULT_CATALOG_DIR,
        import_catalog,
        match_model,
    )

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="飞影 1.0", generation="1", variant="standard"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="飞影 1.0", generation="1", variant="standard"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.fy1"


def test_qiaodan_historical_models_are_not_recommendable(conn):
    from boxgrid.shoe_catalog import (
        DEFAULT_CATALOG_DIR,
        import_catalog,
        models_by_id,
    )

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [model_id for *_, model_id in QIAODAN_2021_2023]
    models = models_by_id(conn, ids)
    for model_id in ids:
        assert models[model_id]["recommendable"] is False, model_id
        assert models[model_id]["missing_fields"], model_id


def test_qiaodan_historical_low_model_does_not_auto_backfill(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_fx11", "u_local", "风行11", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    row = next(item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_fx11")
    assert row["model_id"] is None
    assert row["rejected_match"]["model_id"] == "qiaodan.fx11"


def test_pb4_with_size_suffix_does_not_match_pb2(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for size in ("42", "42.5"):
        result = match_model(conn, brand="Qiaodan", name=f"飞影PB4 {size}")
        assert result["status"] == "matched"
        assert result["model"]["id"] == "qiaodan.pb4"


def test_qiaodan_batch_a_source_types_do_not_overclaim(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    category_sources = conn.execute(
        "SELECT source_type FROM shoe_sources WHERE source_id = 'editorial'"
    ).fetchall()
    assert category_sources
    assert all(row[0] == "community" for row in category_sources)
    list_url = "https://www.qiaodan.com/NewsList.aspx?TypeId=10086&current=3"
    overclaimed = conn.execute(
        "SELECT count(*) FROM shoe_sources WHERE source_type = 'official' "
        "AND field_name IN ('foam_tech', 'plate_type') AND url = ?",
        (list_url,),
    ).fetchone()[0]
    assert overclaimed == 0
    fxpro = conn.execute(
        "SELECT release_year FROM shoe_models WHERE id = 'qiaodan.fxpro'"
    ).fetchone()[0]
    assert fxpro == 2023


def test_pb4_and_pb5_are_distinct(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    pb4 = match_model(conn, brand="Qiaodan", name="飞影 PB 4.0", generation="4")
    pb5 = match_model(conn, brand="Qiaodan", name="飞影 PB 5.0", generation="5")
    assert pb4["model"]["id"] == "qiaodan.pb4"
    assert pb5["model"]["id"] == "qiaodan.pb5"


def test_qiangfeng3_is_ambiguous_without_variant(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    result = match_model(conn, brand="Qiaodan", name="强风 3", generation="3")
    assert result["status"] == "ambiguous"
    variants = {candidate["variant"] for candidate in result["candidates"]}
    assert variants == {"standard", "pro", "tr"}


def test_plaid_15_name_rejects_integer_15(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for name in ("飞影 Plaid 15", "飞影 Plaid 15.0"):
        result = match_model(conn, brand="Qiaodan", name=name)
        assert result["status"] == "not_found", name
        assert result["model"] is None, name
    assert (
        match_model(conn, brand="Qiaodan", name="飞影 Plaid 1.5")["model"]["id"]
        == "qiaodan.plaid1_5"
    )
    assert (
        match_model(conn, brand="Qiaodan", name="飞影Plaid1.5 42")["model"]["id"]
        == "qiaodan.plaid1_5"
    )


def test_plaid_15_matches_plaid_15_not_plaid_20(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    old = match_model(conn, brand="Qiaodan", name="飞影 Plaid 1.5")
    new = match_model(conn, brand="Qiaodan", name="飞影 Plaid 2.0")
    assert old["status"] == "matched"
    assert old["model"]["id"] == "qiaodan.plaid1_5"
    assert new["model"]["id"] == "qiaodan.plaid2"


QIAODAN_2024_CORE = [
    ("qiaodan", "飞影 Plaid 1.5", "1.5", "standard", "qiaodan.plaid1_5"),
    ("qiaodan", "强风2.0", "2", "standard", "qiaodan.qf2"),
    ("qiaodan", "飞影 PRO", "1", "pro", "qiaodan.fypro"),
    ("qiaodan", "飞影 4.0", "4", "standard", "qiaodan.fy4"),
    ("qiaodan", "飞影 4 LITE", "4", "lite", "qiaodan.fy4lite"),
    ("qiaodan", "飞速 2.0", "2", "standard", "qiaodan.fs2"),
    ("qiaodan", "飞腾 PRO", "1", "pro", "qiaodan.ftpro"),
]


def test_qiaodan_2024_core_models_match_by_identity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_2024_CORE:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_2024_models_absent_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="飞影 PRO", generation="1", variant="pro"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="飞影 PRO", generation="1", variant="pro"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.fypro"


def test_qiaodan_2024_variants_are_ambiguous_without_generation_or_variant(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    qf2 = match_model(conn, brand="Qiaodan", name="强风2.0")
    assert qf2["status"] == "ambiguous"
    assert {candidate["id"] for candidate in qf2["candidates"]} == {
        "qiaodan.qf2",
        "qiaodan.qf2pro",
    }
    fy4 = match_model(conn, brand="Qiaodan", name="飞影 4.0")
    assert fy4["status"] == "ambiguous"
    assert {candidate["id"] for candidate in fy4["candidates"]} == {
        "qiaodan.fy4",
        "qiaodan.fy4lite",
    }
    fypro = match_model(conn, brand="Qiaodan", name="飞影 PRO")
    assert fypro["status"] == "ambiguous"
    assert {candidate["id"] for candidate in fypro["candidates"]} == {
        "qiaodan.fypro",
        "qiaodan.fypro2",
    }
    assert (
        match_model(conn, brand="Qiaodan", name="飞影 4 LITE")["model"]["id"]
        == "qiaodan.fy4lite"
    )
    assert (
        match_model(conn, brand="Qiaodan", name="飞影 PRO 2.0")["model"]["id"]
        == "qiaodan.fypro2"
    )


def test_qiaodan_2024_qf2pro_year_and_alias(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    row = conn.execute(
        "SELECT release_year FROM shoe_models WHERE id = 'qiaodan.qf2pro'"
    ).fetchone()
    assert row[0] == 2024
    result = match_model(conn, brand="Qiaodan", name="强风PRO", generation="2")
    assert result["status"] == "matched"
    assert result["model"]["id"] == "qiaodan.qf2pro"


def test_qiaodan_2024_low_models_are_not_recommendable_or_backfilled(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import (
        DEFAULT_CATALOG_DIR,
        import_catalog,
        models_by_id,
    )

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [item[4] for item in QIAODAN_2024_CORE]
    models = models_by_id(conn, ids)
    for model_id in ids:
        assert models[model_id]["confidence"] == "low", model_id
        assert models[model_id]["recommendable"] is False, model_id
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_fy4lite", "u_local", "飞影 4 LITE", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    row = next(
        item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_fy4lite"
    )
    assert row["model_id"] is None
    assert row["rejected_match"]["model_id"] == "qiaodan.fy4lite"


QIAODAN_2025_GAPS = [
    ("qiaodan", "飞影TEAM 3.0", "3", "standard", "qiaodan.fyteam3"),
    ("qiaodan", "风行14", "14", "standard", "qiaodan.fx14"),
    ("qiaodan", "风行 PRO 2.0", "2", "pro", "qiaodan.fxpro2"),
    ("qiaodan", "飞影 PB 6.0", "6", "standard", "qiaodan.pb6"),
]


def test_qiaodan_2025_gap_models_match_by_identity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_2025_GAPS:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_2025_gap_models_absent_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="飞影 PB 6.0", generation="6", variant="standard"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="飞影 PB 6.0", generation="6", variant="standard"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.pb6"


def test_qiaodan_2025_existing_years_are_fixed(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    rows = dict(
        conn.execute(
            "SELECT id, release_year FROM shoe_models "
            "WHERE id IN ('qiaodan.plaid2', 'qiaodan.qf3tr')"
        ).fetchall()
    )
    assert rows == {"qiaodan.plaid2": 2025, "qiaodan.qf3tr": 2025}


def test_qiaodan_2025_gaps_are_low_and_editorial_community(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [item[4] for item in QIAODAN_2025_GAPS]
    models = models_by_id(conn, ids)
    for model_id in ids:
        assert models[model_id]["confidence"] == "low", model_id
        assert models[model_id]["recommendable"] is False, model_id
    rows = conn.execute(
        "SELECT model_id, source_type FROM shoe_sources WHERE source_id = 'editorial' "
        "AND model_id IN ('qiaodan.fyteam3', 'qiaodan.fx14', 'qiaodan.fxpro2', 'qiaodan.pb6')"
    ).fetchall()
    assert {row[0] for row in rows} == set(ids)
    assert all(row[1] == "community" for row in rows)


QIAODAN_2026_CORE = [
    ("qiaodan", "飞影 Plaid 3.0", "3", "standard", "qiaodan.plaid3"),
    ("qiaodan", "飞影 PB 6.5", "6.5", "standard", "qiaodan.pb6_5"),
    ("qiaodan", "飞影 GT", "1", "gt", "qiaodan.fygt"),
    ("qiaodan", "飞影 GT 2.0", "2", "gt", "qiaodan.fygt2"),
    ("qiaodan", "飞影 Plaid 3.5", "3.5", "standard", "qiaodan.plaid3_5"),
    ("qiaodan", "飞影 PB 7.0", "7", "standard", "qiaodan.pb7"),
    ("qiaodan", "强风4", "4", "standard", "qiaodan.qf4"),
    ("qiaodan", "强风4 PRO", "4", "pro", "qiaodan.qf4pro"),
    ("qiaodan", "强风4 TR", "4", "tr", "qiaodan.qf4tr"),
    ("qiaodan", "飞腾3", "3", "standard", "qiaodan.ft3"),
    ("qiaodan", "飞速4", "4", "standard", "qiaodan.fs4"),
]


def test_qiaodan_2026_core_models_match_by_identity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_2026_CORE:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_2026_models_absent_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="飞影 PB 6.5", generation="6.5", variant="standard"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="飞影 PB 6.5", generation="6.5", variant="standard"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.pb6_5"


def test_qiaodan_2026_half_and_variant_ambiguity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    assert (
        match_model(conn, brand="Qiaodan", name="飞影 PB 6.5")["model"]["id"]
        == "qiaodan.pb6_5"
    )
    assert (
        match_model(conn, brand="Qiaodan", name="飞影 Plaid 3.5")["model"]["id"]
        == "qiaodan.plaid3_5"
    )
    gt = match_model(conn, brand="Qiaodan", name="飞影 GT")
    assert gt["status"] == "ambiguous"
    assert {candidate["id"] for candidate in gt["candidates"]} == {
        "qiaodan.fygt",
        "qiaodan.fygt2",
    }
    qf4 = match_model(conn, brand="Qiaodan", name="强风4")
    assert qf4["status"] == "ambiguous"
    assert {candidate["id"] for candidate in qf4["candidates"]} == {
        "qiaodan.qf4",
        "qiaodan.qf4pro",
        "qiaodan.qf4tr",
    }


def test_qiaodan_2026_core_low_and_editorial_community(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [item[4] for item in QIAODAN_2026_CORE]
    models = models_by_id(conn, ids)
    for model_id in ids:
        if model_id in {"qiaodan.pb6_5", "qiaodan.fs4"}:
            continue
        assert models[model_id]["confidence"] == "low", model_id
        assert models[model_id]["recommendable"] is False, model_id
    rows = conn.execute(
        "SELECT model_id, source_type FROM shoe_sources WHERE source_id = 'editorial' "
        "AND model_id IN ('qiaodan.plaid3', 'qiaodan.pb6_5', 'qiaodan.fygt', "
        "'qiaodan.fygt2', 'qiaodan.plaid3_5', 'qiaodan.pb7', 'qiaodan.qf4', "
        "'qiaodan.qf4pro', 'qiaodan.qf4tr', 'qiaodan.ft3', 'qiaodan.fs4')"
    ).fetchall()
    assert {row[0] for row in rows} == set(ids)
    assert all(row[1] == "community" for row in rows)


QIAODAN_DAILY_C2 = [
    ("qiaodan", "飞影TEAM 2.0", "2", "standard", "qiaodan.fyteam2"),
    ("qiaodan", "风行13", "13", "standard", "qiaodan.fx13"),
    ("qiaodan", "无境PRO", "1", "pro", "qiaodan.wjpro"),
    ("qiaodan", "幻影2.0", "2", "standard", "qiaodan.hy2"),
    ("qiaodan", "飞速3.0", "3", "standard", "qiaodan.fs3"),
    ("qiaodan", "雷雳2.0", "2", "standard", "qiaodan.ll2"),
    ("qiaodan", "雷雳2 GT", "2", "gt", "qiaodan.ll2gt"),
    ("qiaodan", "轻鸿 Free", "1", "standard", "qiaodan.qhfree"),
    ("qiaodan", "飞速4 Lite", "4", "lite", "qiaodan.fs4lite"),
    ("qiaodan", "幻影3.0", "3", "standard", "qiaodan.hy3"),
]


def test_qiaodan_daily_c2_models_match_by_identity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_DAILY_C2:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_daily_c2_models_absent_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="飞影TEAM 2.0", generation="2", variant="standard"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="飞影TEAM 2.0", generation="2", variant="standard"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.fyteam2"


def test_qiaodan_daily_c2_variant_ambiguity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    fs4 = match_model(conn, brand="Qiaodan", name="飞速4", generation="4")
    assert fs4["status"] == "ambiguous"
    assert {candidate["id"] for candidate in fs4["candidates"]} == {
        "qiaodan.fs4",
        "qiaodan.fs4lite",
    }
    ll2 = match_model(conn, brand="Qiaodan", name="雷雳2", generation="2")
    assert ll2["status"] == "ambiguous"
    assert {candidate["id"] for candidate in ll2["candidates"]} == {
        "qiaodan.ll2",
        "qiaodan.ll2gt",
        "qiaodan.ll2max",
    }
    assert (
        match_model(conn, brand="Qiaodan", name="飞速4 Lite")["model"]["id"]
        == "qiaodan.fs4lite"
    )
    assert (
        match_model(conn, brand="Qiaodan", name="雷雳2 GT")["model"]["id"]
        == "qiaodan.ll2gt"
    )


def test_qiaodan_daily_c2_confidence_and_sources(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [item[4] for item in QIAODAN_DAILY_C2]
    models = models_by_id(conn, ids)
    for model_id in ids:
        expected = "medium" if model_id == "qiaodan.ll2gt" else "low"
        assert models[model_id]["confidence"] == expected, model_id
        assert models[model_id]["recommendable"] is False, model_id
        identity_sources = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT source_id FROM shoe_sources "
                "WHERE model_id = ? AND field_name = 'identity'",
                (model_id,),
            )
        }
        assert len(identity_sources) >= 2, model_id
    official = conn.execute(
        "SELECT count(*) FROM shoe_sources WHERE model_id = 'qiaodan.ll2gt' "
        "AND source_type = 'official' AND field_name IN ('identity', 'release_year')"
    ).fetchone()[0]
    assert official >= 2
    rows = conn.execute(
        "SELECT model_id, source_type FROM shoe_sources WHERE source_id = 'editorial' "
        "AND model_id IN ('qiaodan.fyteam2', 'qiaodan.fx13', 'qiaodan.wjpro', "
        "'qiaodan.hy2', 'qiaodan.fs3', 'qiaodan.ll2', 'qiaodan.ll2gt', "
        "'qiaodan.qhfree', 'qiaodan.fs4lite', 'qiaodan.hy3')"
    ).fetchall()
    assert {row[0] for row in rows} == set(ids)
    assert all(row[1] == "community" for row in rows)


def test_qiaodan_wjpro_release_year_is_unknown(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    row = conn.execute(
        "SELECT release_year FROM shoe_models WHERE id = 'qiaodan.wjpro'"
    ).fetchone()
    assert row[0] is None


QIAODAN_C3 = [
    ("qiaodan", "风行13 PRO", "13", "pro", "qiaodan.fx13pro"),
    ("qiaodan", "雨燕2.0", "2", "standard", "qiaodan.yy2"),
    ("qiaodan", "雨燕3.0", "3", "standard", "qiaodan.yy3"),
    ("qiaodan", "氢速2.0", "2", "standard", "qiaodan.qs2"),
    ("qiaodan", "氢速2.0 PLUS", "2", "plus", "qiaodan.qs2plus"),
    ("qiaodan", "雷雳", "1", "standard", "qiaodan.ll1"),
    ("qiaodan", "雷雳 Plaid", "1", "standard", "qiaodan.llplaid"),
    ("qiaodan", "雷雳2 MAX", "2", "max", "qiaodan.ll2max"),
    ("qiaodan", "领航600", "1", "standard", "qiaodan.lh600"),
    ("qiaodan", "领航600 2.0", "2", "standard", "qiaodan.lh600_2"),
    ("qiaodan", "领航MAX", "1", "max", "qiaodan.lhmax"),
]


def test_qiaodan_c3_models_match_by_identity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id in QIAODAN_C3:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name


def test_qiaodan_c3_models_absent_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="风行13 PRO", generation="13", variant="pro"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="风行13 PRO", generation="13", variant="pro"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.fx13pro"


def test_qiaodan_c3_variant_ambiguity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    fx13 = match_model(conn, brand="Qiaodan", name="风行13", generation="13")
    assert fx13["status"] == "ambiguous"
    assert {candidate["id"] for candidate in fx13["candidates"]} == {
        "qiaodan.fx13",
        "qiaodan.fx13pro",
    }
    qs2 = match_model(conn, brand="Qiaodan", name="氢速2.0")
    assert qs2["status"] == "ambiguous"
    assert {candidate["id"] for candidate in qs2["candidates"]} == {
        "qiaodan.qs2",
        "qiaodan.qs2plus",
    }
    assert (
        match_model(conn, brand="Qiaodan", name="雷雳 Plaid")["model"]["id"]
        == "qiaodan.llplaid"
    )
    assert (
        match_model(conn, brand="Qiaodan", name="雷雳2 MAX")["model"]["id"]
        == "qiaodan.ll2max"
    )
    assert (
        match_model(conn, brand="Qiaodan", name="领航MAX")["model"]["id"]
        == "qiaodan.lhmax"
    )


def test_qiaodan_c3_low_and_sources(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [item[4] for item in QIAODAN_C3]
    models = models_by_id(conn, ids)
    for model_id in ids:
        assert models[model_id]["confidence"] == "low", model_id
        assert models[model_id]["recommendable"] is False, model_id
        identity_sources = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT source_id FROM shoe_sources "
                "WHERE model_id = ? AND field_name = 'identity'",
                (model_id,),
            )
        }
        assert len(identity_sources) >= 2, model_id
    rows = conn.execute(
        "SELECT model_id, source_type FROM shoe_sources WHERE source_id = 'editorial' "
        "AND model_id IN ('qiaodan.fx13pro', 'qiaodan.yy2', 'qiaodan.yy3', "
        "'qiaodan.qs2', 'qiaodan.qs2plus', 'qiaodan.ll1', 'qiaodan.llplaid', "
        "'qiaodan.ll2max', 'qiaodan.lh600', 'qiaodan.lh600_2', 'qiaodan.lhmax')"
    ).fetchall()
    assert {row[0] for row in rows} == set(ids)
    assert all(row[1] == "community" for row in rows)


def test_qiaodan_fxpro_release_year_sources(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    count = conn.execute(
        "SELECT count(*) FROM shoe_sources WHERE model_id = 'qiaodan.fxpro' "
        "AND field_name = 'release_year'"
    ).fetchone()[0]
    assert count >= 2


QIAODAN_TRAIL = [
    ("qiaodan", "山神 1.0", "1", "standard", "qiaodan.ss1", "2022"),
    ("qiaodan", "山神2.0", "2", "standard", "qiaodan.ss2", "2024"),
    ("qiaodan", "山神2.0 Lite", "2", "lite", "qiaodan.ss2lite", "2024"),
    ("qiaodan", "山神3.0", "3", "standard", "qiaodan.ss3", "2026"),
]


def test_qiaodan_trail_models_match_and_tagged(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    for brand, name, generation, variant, model_id, year in QIAODAN_TRAIL:
        result = match_model(
            conn, brand=brand, name=name, generation=generation, variant=variant
        )
        assert result["status"] == "matched", name
        assert result["model"]["id"] == model_id, name
        row = conn.execute(
            "SELECT surface, category, release_year FROM shoe_models WHERE id = ?",
            (model_id,),
        ).fetchone()
        assert tuple(row) == ("trail", "T", int(year)), model_id


def test_qiaodan_trail_ss2_lite_ambiguity(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    result = match_model(conn, brand="Qiaodan", name="山神2.0", generation="2")
    assert result["status"] == "ambiguous"
    assert {candidate["id"] for candidate in result["candidates"]} == {
        "qiaodan.ss2",
        "qiaodan.ss2lite",
    }
    assert (
        match_model(conn, brand="Qiaodan", name="山神2.0 Lite")["model"]["id"]
        == "qiaodan.ss2lite"
    )


def test_qiaodan_trail_models_absent_before_import(conn, tmp_path):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    write_minimal_catalog(tmp_path)
    import_catalog(conn, tmp_path)
    before = match_model(
        conn, brand="Qiaodan", name="山神3.0", generation="3", variant="standard"
    )
    assert before["status"] == "not_found"
    assert before["model"] is None

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    after = match_model(
        conn, brand="Qiaodan", name="山神3.0", generation="3", variant="standard"
    )
    assert after["status"] == "matched"
    assert after["model"]["id"] == "qiaodan.ss3"


def test_qiaodan_trail_models_low_and_sources(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = [item[4] for item in QIAODAN_TRAIL]
    models = models_by_id(conn, ids)
    for model_id in ids:
        assert models[model_id]["confidence"] == "low", model_id
        assert models[model_id]["recommendable"] is False, model_id
        identity_sources = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT source_id FROM shoe_sources "
                "WHERE model_id = ? AND field_name = 'identity'",
                (model_id,),
            )
        }
        assert len(identity_sources) >= 2, model_id
    rows = conn.execute(
        "SELECT model_id, source_type FROM shoe_sources WHERE source_id = 'editorial' "
        "AND model_id IN ('qiaodan.ss1', 'qiaodan.ss2', 'qiaodan.ss2lite', 'qiaodan.ss3')"
    ).fetchall()
    assert {row[0] for row in rows} == set(ids)
    assert all(row[1] == "community" for row in rows)


def test_qiaodan_2024_editorial_sources_are_community(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    rows = conn.execute(
        "SELECT model_id, source_type FROM shoe_sources WHERE source_id = 'editorial' "
        "AND model_id IN ('qiaodan.plaid1_5', 'qiaodan.qf2', 'qiaodan.fypro', "
        "'qiaodan.fy4', 'qiaodan.fy4lite', 'qiaodan.fs2', 'qiaodan.ftpro')"
    ).fetchall()
    assert {row[0] for row in rows} == {item[4] for item in QIAODAN_2024_CORE}
    assert all(row[1] == "community" for row in rows)


def test_colorway_and_size_suffix_do_not_create_new_models(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    before = conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0]
    result = match_model(
        conn, brand="Qiandan", name="强风 3.0 PRO 落日橙 43", generation="3"
    )
    after = conn.execute("SELECT count(*) FROM shoe_models").fetchone()[0]
    assert result["status"] == "matched"
    assert result["model"]["id"] == "qiaodan.qf3pro"
    assert after == before


def test_unknown_qiaodan_generation_is_not_found(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    result = match_model(conn, brand="Qiaodan", name="飞影 PB 9")
    assert result["status"] == "not_found"
    assert result["model"] is None


def test_new_models_keep_blank_traits(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    models = models_by_id(conn, ["qiaodan.pb5", "qiaodan.pb4"])
    assert models["qiaodan.pb5"]["spec"]["traits"] is None
    assert models["qiaodan.pb4"]["spec"]["traits"] is not None


def test_qiaodan_2025_key_specs_present(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    models = models_by_id(
        conn,
        ["qiaodan.pb5", "qiaodan.qf3pro", "qiaodan.ft2", "qiaodan.ft2pro", "qiaodan.fypro2"],
    )
    pb5 = models["qiaodan.pb5"]["spec"]
    assert (pb5["weightG"], pb5["stackF"], pb5["stackR"], pb5["drop"]) == (198, 27, 34, 7)
    qf3pro = models["qiaodan.qf3pro"]["spec"]
    assert (qf3pro["weightG"], qf3pro["stackF"], qf3pro["stackR"], qf3pro["drop"]) == (214, 24, 32, 8)
    ft2 = models["qiaodan.ft2"]["spec"]
    assert (ft2["weightG"], ft2["stackF"], ft2["stackR"], ft2["drop"]) == (195, 18, 23, 5)
    assert models["qiaodan.ft2pro"]["spec"]["drop"] == 5
    assert models["qiaodan.fypro2"]["spec"]["weightG"] == 241


def test_pb5_release_year_is_2024(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    row = conn.execute(
        "SELECT release_year FROM shoe_models WHERE id = 'qiaodan.pb5'"
    ).fetchone()
    assert row["release_year"] == 2024
    sources = conn.execute(
        "SELECT source_id, source_type, citation, url, accessed_at, confidence "
        "FROM shoe_sources WHERE model_id = 'qiaodan.pb5' AND field_name = 'release_year' "
        "ORDER BY source_id"
    ).fetchall()
    assert {source["url"] for source in sources} == {
        "https://post.smzdm.com/p/a0xkw0g8/",
        "https://www.chinaz.com/2024/1227/1660809.shtml",
    }
    assert len(sources) == 2
    for source in sources:
        assert source["source_type"] == "review"
        assert source["citation"]
        assert source["accessed_at"] == "2027-01-01"
        assert source["confidence"] == "medium"
    citations = " ".join(source["citation"] for source in sources)
    assert "2024-12-04" in citations
    assert "2024-12-27" in citations


def test_qf3pro_measurement_does_not_mix_stack_source(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    model = models_by_id(conn, ["qiaodan.qf3pro"])["qiaodan.qf3pro"]
    assert model["spec"]["stackR"] == 32
    assert model["spec"]["stackF"] == 24
    row = next(
        item
        for item in model["measurements"]
        if item["size_system"] == "EU" and item["size_value"] == "42"
    )
    assert row["weight_g"] == 214
    assert row["stack_heel_mm"] is None
    assert row["stack_forefoot_mm"] is None


def test_unofficial_sources_are_not_labelled_official(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    rows = conn.execute(
        "SELECT source_type FROM shoe_sources WHERE source_id = 'jdwiki'"
    ).fetchall()
    assert rows
    assert all(row["source_type"] == "community" for row in rows)


def test_recommendation_eligibility_and_missing_fields(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    models = models_by_id(conn, ["qiaodan.pb4", "qiaodan.pb5", "qiaodan.qf3pro"])
    assert models["qiaodan.pb4"]["recommendable"] is True
    assert models["qiaodan.pb4"]["missing_fields"] == []
    pb5 = models["qiaodan.pb5"]
    assert pb5["recommendable"] is False
    assert "lifeKm" in pb5["missing_fields"]
    assert "maxDistanceKm" in pb5["missing_fields"]
    assert "traits.cushion" in pb5["missing_fields"]
    assert "参考寿命未知" in pb5["exclusion_reasons"]
    qf3pro = models["qiaodan.qf3pro"]
    assert qf3pro["recommendable"] is False
    assert "型号置信度低" in qf3pro["exclusion_reasons"]


def test_match_result_exposes_recommendation_status(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    pb5 = match_model(conn, brand="Qiaodan", name="飞影 PB 5.0", generation="5")
    assert pb5["status"] == "matched"
    assert pb5["recommendable"] is False
    assert pb5["missing_fields"]
    assert pb5["exclusion_reasons"]
    pb4 = match_model(conn, brand="Qiaodan", name="飞影 PB 4.0", generation="4")
    assert pb4["recommendable"] is True
    assert pb4["missing_fields"] == []


def recommendation_spec(**overrides: Any) -> dict[str, Any]:
    spec = {
        "weightG": 196,
        "stackR": 34,
        "stackF": 27,
        "drop": 7,
        "paceSweet": {"fast": 240, "slow": 330},
        "paceUsable": {"fast": 235, "slow": 340},
        "maxDistanceKm": 42,
        "lifeKm": 650,
        "traits": dict.fromkeys(
            (
                "cushion",
                "stability",
                "propulsion",
                "responsiveness",
                "durability",
                "weight",
            ),
            3,
        ),
    }
    spec.update(overrides)
    return spec


def test_high_model_missing_pace_usable_is_not_recommendable(conn, tmp_path):
    from boxgrid.shoe_catalog import import_catalog, models_by_id

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace("240,330,235,340,42", "240,330,,,42"), encoding="utf-8"
    )
    import_catalog(conn, tmp_path)
    result = models_by_id(conn, ["qiaodan.pb4"])["qiaodan.pb4"]
    assert result["recommendable"] is False
    assert "paceUsable" in result["missing_fields"]
    assert "paceSweet" not in result["missing_fields"]
    assert "可用配速" in "、".join(result["exclusion_reasons"])


@pytest.mark.parametrize("life_km", [0, -1, -650, float("nan"), float("inf"), float("-inf")])
def test_recommendation_rejects_invalid_life_km(life_km):
    from boxgrid.shoe_catalog import recommendation_status

    status = recommendation_status(recommendation_spec(lifeKm=life_km), "high")
    assert status["recommendable"] is False
    assert "lifeKm" in status["missing_fields"]
    assert any("参考寿命" in reason for reason in status["exclusion_reasons"])


def test_recommendation_keeps_blank_life_unknown_and_allows_zero_drop():
    from boxgrid.shoe_catalog import recommendation_status

    blank = recommendation_status(recommendation_spec(lifeKm=None), "high")
    assert blank["recommendable"] is False
    assert "lifeKm" in blank["missing_fields"]
    assert "参考寿命未知" in blank["exclusion_reasons"]
    zero_drop = recommendation_status(recommendation_spec(drop=0), "high")
    assert zero_drop["recommendable"] is True
    assert zero_drop["missing_fields"] == []


def test_new_models_have_field_level_sources(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    expected = {
        "qiaodan.pb5": {
            "release_year", "weight_g", "stack_heel_mm", "drop_mm",
            "foam_tech", "plate_type", "outsole_tech",
        },
        "qiaodan.fypro2": {"weight_g", "foam_tech", "plate_type", "outsole_tech"},
        "qiaodan.fy5": {"foam_tech", "plate_type"},
        "qiaodan.qf3pro": {
            "weight_g", "stack_heel_mm", "drop_mm", "foam_tech",
            "plate_type", "upper_tech", "outsole_tech",
        },
        "qiaodan.qf3": {"stack_heel_mm", "drop_mm", "foam_tech", "plate_type"},
        "qiaodan.ft2pro": {
            "weight_g", "drop_mm", "foam_tech", "plate_type", "outsole_tech",
        },
        "qiaodan.ft2": {
            "weight_g", "stack_heel_mm", "drop_mm", "foam_tech",
            "plate_type", "upper_tech", "outsole_tech",
        },
    }
    for model_id, fields in expected.items():
        names = {
            row["field_name"]
            for row in conn.execute(
                "SELECT field_name FROM shoe_sources WHERE model_id = ?", (model_id,)
            ).fetchall()
        }
        assert fields <= names, (model_id, fields - names)


PHASE5_RECOMMENDABLE = {
    "qiaodan.fs4": {
        "weightG": 234, "weightSize": "41", "stackF": 22.5, "stackR": 28.5, "drop": 6,
        "size": "41", "plate": None, "pace_sweet": (270, 360), "pace_usable": (240, 390),
        "max_distance_km": 21, "life_km": 800,
    },
    "qiaodan.pb6_5": {
        "weightG": 180, "weightSize": "40", "stackF": 30, "stackR": 36, "drop": 6,
        "size": "40", "plate": "carbon", "pace_sweet": (210, 300), "pace_usable": (195, 330),
        "max_distance_km": 42, "life_km": 800,
    },
}

PHASE5_OFFICIAL_IDENTITY_ONLY = {
    "qiaodan.qf4tr": {"stackR": 29, "stackF": 21.5, "drop": 7.5},
    "qiaodan.fygt": {"weightG": 198, "weightSize": "41", "drop": 8},
    "qiaodan.fygt2": {"weightG": 156, "weightSize": "41", "drop": 7},
    "qiaodan.plaid1_5": {},
    "qiaodan.qf1se": {},
    "qiaodan.fs4lite": {},
    "qiaodan.fxpro2": {},
}


def test_phase5_fs4_and_pb6_5_recommendable_and_cite_sources(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = list(PHASE5_RECOMMENDABLE)
    models = models_by_id(conn, ids)
    for model_id, exp in PHASE5_RECOMMENDABLE.items():
        m = models[model_id]
        spec = m["spec"]
        assert m["confidence"] == "medium", model_id
        assert m["recommendable"] is True, model_id
        assert m["missing_fields"] == [], model_id
        assert m["exclusion_reasons"] == [], model_id
        assert (spec["weightG"], spec["weightSize"]) == (exp["weightG"], exp["weightSize"])
        assert (spec["stackF"], spec["stackR"], spec["drop"]) == (
            exp["stackF"], exp["stackR"], exp["drop"]
        )
        assert spec["stackR"] - spec["stackF"] == spec["drop"]
        assert spec["plate"]["type"] == exp["plate"]
        assert spec["paceSweet"] == {
            "fast": exp["pace_sweet"][0], "slow": exp["pace_sweet"][1],
        }
        assert spec["paceUsable"] == {
            "fast": exp["pace_usable"][0], "slow": exp["pace_usable"][1],
        }
        assert spec["maxDistanceKm"] == exp["max_distance_km"]
        assert spec["lifeKm"] == exp["life_km"]
        assert spec["lifeBasis"] and "编辑" in spec["lifeBasis"]
        assert spec["preferredFor"] and spec["notFor"]
        assert set(spec["traits"]) == {
            "cushion", "stability", "propulsion",
            "responsiveness", "durability", "weight",
        }
        assert all(1 <= v <= 5 for v in spec["traits"].values())

        refs = [r for r in m["measurements"] if r["is_reference"] == 1]
        assert len(refs) == 1, model_id
        ref = refs[0]
        assert (ref["size_value"], ref["weight_g"]) == (exp["size"], exp["weightG"])
        assert (ref["stack_heel_mm"], ref["stack_forefoot_mm"], ref["drop_mm"]) == (
            exp["stackR"], exp["stackF"], exp["drop"]
        )
        assert ref["source_id"].startswith("tmall_") and "42k" not in ref["source_id"]

        sources = m["sources"]
        official_ids = {s["source_id"] for s in sources if s["source_type"] == "official"}
        assert ref["source_id"] in official_ids
        assert any(
            s["source_type"] == "official"
            and s["field_name"] == "identity"
            and "detail.tmall.com" in (s["url"] or "")
            for s in sources
        ), model_id
        for field in (
            "weight_g", "stack_heel_mm", "stack_forefoot_mm", "drop_mm",
            "foam_tech", "upper_tech", "outsole_tech",
        ):
            assert any(
                s["field_name"] == field and s["source_type"] == "official"
                for s in sources
            ), (model_id, field)
        assert not any(
            s["source_id"].startswith("42k")
            and s["field_name"] in ("weight_g", "stack_heel_mm", "stack_forefoot_mm", "drop_mm")
            for s in sources
        ), model_id
        ed = [s for s in sources if s["source_id"] == "editorial"]
        assert ed, model_id
        assert all(s["source_type"] == "community" for s in ed)
        assert all("编辑判断，不是官方数据" in s["note"] for s in ed)

    # medium confidence allows automatic backfill when unambiguous
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_fs4_p5", "u_local", "飞速4", "now", "now"),
    )
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_pb65_p5", "u_local", "飞影 PB 6.5", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    linked = {
        row["id"]: row["model_id"]
        for row in shoes.list_shoes(conn, "u_local")
        if row["id"] in ("shoe_fs4_p5", "shoe_pb65_p5")
    }
    assert linked["shoe_pb65_p5"] == "qiaodan.pb6_5"
    assert linked["shoe_fs4_p5"] is None  # 飞速4/飞速4 Lite 名称歧义，保守不自动关联


def test_phase5_official_identity_only_stay_low_and_not_recommendable(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    ids = list(PHASE5_OFFICIAL_IDENTITY_ONLY)
    models = models_by_id(conn, ids)
    for model_id, extra in PHASE5_OFFICIAL_IDENTITY_ONLY.items():
        m = models[model_id]
        spec = m["spec"]
        assert m["confidence"] == "low", model_id
        assert m["recommendable"] is False, model_id
        assert m["missing_fields"], model_id
        assert "型号置信度低" in m["exclusion_reasons"], model_id
        # fields not officially published with size stay blank
        if "weightG" not in extra:
            assert spec["weightG"] is None and spec["weightSize"] is None, model_id
            assert "weightG" in m["missing_fields"], model_id
        for k, v in extra.items():
            assert spec[k] == v, (model_id, k, spec[k], v)
        # official identity from Tmall Qiaodan Official Flagship Store
        official_identity = [
            s for s in m["sources"]
            if s["source_type"] == "official"
            and s["field_name"] == "identity"
            and "detail.tmall.com" in (s["url"] or "")
        ]
        assert official_identity, model_id
        # NO 42k physical sources
        assert not any(
            s["source_id"].startswith("42k")
            and s["field_name"] in ("weight_g", "stack_heel_mm", "stack_forefoot_mm", "drop_mm")
            for s in m["sources"]
        ), model_id
        # No fake reference measurements invented without weight/stack
        assert all(r["is_reference"] == 0 for r in m["measurements"]), model_id

    qf4tr = models["qiaodan.qf4tr"]["spec"]
    assert qf4tr["stackR"] - qf4tr["stackF"] == qf4tr["drop"]
    # fygt / fygt2 have weight+size from posters but NO absolute stack; keep drop only if explicitly stated
    assert models["qiaodan.fygt"]["spec"]["stackF"] is None
    assert models["qiaodan.fygt2"]["spec"]["stackF"] is None
    assert models["qiaodan.fygt"]["spec"]["stackR"] is None
    assert models["qiaodan.fygt2"]["spec"]["stackR"] is None


def test_phase5_six_unverified_models_stay_low_without_stack(conn):
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, models_by_id

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    unverified6 = {
        "qiaodan.fx12", "qiaodan.fy1", "qiaodan.fy2",
        "qiaodan.fy3", "qiaodan.plaid1", "qiaodan.ftpro",
    }
    models = models_by_id(conn, sorted(unverified6))
    for mid in unverified6:
        assert models[mid]["recommendable"] is False, mid
        assert models[mid]["spec"]["stackF"] is None, mid
        assert models[mid]["spec"]["stackR"] is None, mid
        assert models[mid]["spec"]["drop"] is None, mid
        assert not any(
            s["source_type"] == "official" and s["field_name"].startswith("stack")
            for s in models[mid]["sources"]
        ), mid
    # Phase 5 Tmall source ids belong to Phase 5 models only
    p5_source_ids = {
        "tmall_fs4_official", "tmall_pb65_official", "tmall_qf4tr_official",
        "tmall_fygt_official", "tmall_fygt2_official", "tmall_plaid15_official",
        "tmall_qf1se_official", "tmall_fs4lite_official", "tmall_fxpro2_official",
    }
    for mid in unverified6:
        for s in models[mid]["sources"]:
            assert s["source_id"] not in p5_source_ids, (mid, s["source_id"])
