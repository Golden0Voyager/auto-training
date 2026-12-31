from pathlib import Path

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
