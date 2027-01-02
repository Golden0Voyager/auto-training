from boxgrid.shoes import import_gear, list_shoes, recompute_mileage, update_shoe


def test_import_gear_creates_user_shoes(conn, seeded_gear):
    n = import_gear(conn, "u_local")
    assert n == 2
    shoes = list_shoes(conn, "u_local")
    assert {s["nickname"] for s in shoes} == {"飞影 PB 4.0", "赤兔 7"}


def test_import_gear_skips_non_running_shoes(conn, seeded_gear):
    conn.execute(
        "INSERT INTO gear_items (id,user_id,source,external_id,name,type,distance_km,max_distance_km,retired,is_default,updated_at) "
        "VALUES ('garmin:badminton','u_local','garmin','badminton','亚瑟士蓝红色羽毛球鞋','Shoes',17.3,999,0,0,'2026-12-17T08:00:00')"
    )
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,status,created_at,updated_at) "
        "VALUES ('shoe_badminton','u_local','亚瑟士蓝红色羽毛球鞋','active','2026-12-17T08:00:00','2026-12-17T08:00:00')"
    )
    conn.commit()

    assert import_gear(conn, "u_local") == 2
    assert {s["nickname"] for s in list_shoes(conn, "u_local") if s["status"] == "active"} == {
        "飞影 PB 4.0",
        "赤兔 7",
    }
    old = next(s for s in list_shoes(conn, "u_local") if s["id"] == "shoe_badminton")
    assert old["status"] == "retired"


def test_mileage_uses_garmin_provider_km_over_partial_window(conn, seeded_activity, seeded_gear):
    import_gear(conn, "u_local")
    pb = next(s for s in list_shoes(conn, "u_local") if s["nickname"] == "飞影 PB 4.0")

    now = "2026-12-16T06:30:00"
    conn.execute(
        "INSERT INTO shoe_assignments (activity_id,user_shoe_id,method,created_at,updated_at) "
        "VALUES (?,?,?,?,?)",
        (seeded_activity, pb["id"], "manual", now, now),
    )
    conn.commit()
    recompute_mileage(conn, "u_local")

    pb = next(s for s in list_shoes(conn, "u_local") if s["id"] == pb["id"])
    assert pb["computed_km"] == 10.0
    assert pb["provider_km"] == 178.6
    assert pb["display_km"] == 178.6
    assert pb["mileage_conflict"] is False
    assert round(pb["mileage_delta_km"], 1) == -168.6


def test_resync_preserves_manual_edits(conn, seeded_gear):
    import_gear(conn, "u_local")
    shoe = next(s for s in list_shoes(conn, "u_local") if s["nickname"] == "飞影 PB 4.0")
    update_shoe(
        conn,
        "u_local",
        shoe["id"],
        {"nickname": "我的比赛鞋", "life_km": 500, "status": "retired"},
    )

    import_gear(conn, "u_local")

    after = next(s for s in list_shoes(conn, "u_local") if s["id"] == shoe["id"])
    assert after["nickname"] == "我的比赛鞋"
    assert after["life_km"] == 500
    assert after["status"] == "retired"
    assert after["provider_km"] == 178.6


def test_list_shoes_combines_model_and_personal_mileage(conn, seeded_gear):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    shoes.import_gear(conn, "u_local")
    row = next(
        item for item in shoes.list_shoes(conn, "u_local") if item["nickname"] == "飞影 PB 4.0"
    )
    assert row["model_id"] == "qiaodan.pb4"
    assert row["model"]["spec"]["foam"]["tech"] == "GOPRO SP"
    assert row["provider_km"] == 178.6
    assert row["display_km"] == 178.6


def test_unmatched_shoe_has_no_model(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_unknown", "u_local", "飞影 PB 9", "now", "now"),
    )
    candidate = match_model(conn, brand="", name="飞影 PB 9")
    assert candidate["status"] == "not_found"
    assert candidate["candidates"]
    shoes.backfill_model_links(conn, "u_local")
    row = next(item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_unknown")
    assert row["model_id"] is None
    assert row["model"] is None
    assert row.get("rejected_match") is None


def test_backfill_keeps_manual_model_choice_committed_after_read(conn, monkeypatch):
    from boxgrid import shoes

    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_race", "u_local", "待匹配鞋", "now", "now"),
    )
    conn.commit()

    def fake_match_model(connection, brand, name):
        connection.execute(
            "UPDATE user_shoes SET model_id = ?, model_id_manual = 1 WHERE id = ?",
            ("qiaodan.pb4", "shoe_race"),
        )
        return {
            "status": "matched",
            "confidence": "exact",
            "model": {"id": "qiaodan.plaid2", "confidence": "high"},
        }

    monkeypatch.setattr(shoes, "match_model", fake_match_model)
    assert shoes.backfill_model_links(conn, "u_local") == 0
    row = conn.execute(
        "SELECT model_id, model_id_manual FROM user_shoes WHERE id = 'shoe_race'"
    ).fetchone()
    assert row["model_id"] == "qiaodan.pb4"
    assert row["model_id_manual"] == 1


def test_create_shoe_requires_real_model(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    created = shoes.create_shoe(conn, "u_local", "qiaodan.pb4", nickname="比赛鞋", size="43")
    assert created["model_id"] == "qiaodan.pb4"
    assert created["model_id_manual"] == 1
    assert created["size"] == "43"


def test_create_shoe_rejects_unknown_model(conn):
    import pytest

    from boxgrid import shoes

    with pytest.raises(KeyError):
        shoes.create_shoe(conn, "u_local", "not.real")


REAL_GARMIN_GEAR = [
    ("Qiandan  飞影 PB 4.0 落日橙 43", "qiaodan.pb4"),
    ("Qiaodan 飞影 Plaid 2.0 耀火红/冰蓝 43", "qiaodan.plaid2"),
    ("Anta C 202 V6 涅槃色 43", "anta.c202v6"),
    ("Do-win 多威  PB 跑吧 3.0", "do-win.paoba3"),
    ("Qiandan   强风 2.0 PRO 白/荧光亮黄 42.5", "qiaodan.qf2pro"),
    ("Xtep 特步 一体成型 V3 势如破竹 42", "xtep.yttc3"),
    ("Li-Ning 赤兔 v7.0", "li-ning.ct7"),
    ("Qiandan 强风 3.0 TR 樱花粉 42.5", "qiaodan.qf3tr"),
    ("Anta 柏油路霸 V2 荧光黄 43", "anta.bylb2"),
    ("Do-win 多威  六边形 V1 亮绿/深蓝 42", "do-win.dw6"),
    ("Xtep  特步 2000km V2 亮蓝 42", "xtep.xk2000"),
]


def test_backfill_links_real_garmin_names(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    rows = [
        (f"garmin:shoe-real-{index}", "u_local", "garmin", f"shoe-real-{index}", name,
         "Shoes", 10.0, 650, 0, 0, "now")
        for index, (name, _) in enumerate(REAL_GARMIN_GEAR)
    ]
    conn.executemany(
        "INSERT INTO gear_items (id,user_id,source,external_id,name,type,distance_km,max_distance_km,retired,is_default,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.commit()
    shoes.import_gear(conn, "u_local")
    mapped = {item["nickname"]: item["model_id"] for item in shoes.list_shoes(conn, "u_local")}
    for name, model_id in REAL_GARMIN_GEAR:
        assert mapped.get(name) == model_id, name


def test_rename_only_keeps_life_manual_off(conn, seeded_gear):
    from boxgrid import shoes

    shoes.import_gear(conn, "u_local")
    shoe = next(item for item in shoes.list_shoes(conn, "u_local") if item["nickname"] == "飞影 PB 4.0")
    updated = shoes.update_shoe(conn, "u_local", shoe["id"], {"nickname": "比赛鞋"})
    assert updated["nickname"] == "比赛鞋"
    assert updated["life_km"] == shoe["life_km"]
    assert updated["life_km_manual"] == 0
    assert updated["nickname_manual"] == 1


def test_life_edit_only_keeps_nickname_manual_off(conn, seeded_gear):
    from boxgrid import shoes

    shoes.import_gear(conn, "u_local")
    shoe = next(item for item in shoes.list_shoes(conn, "u_local") if item["nickname"] == "飞影 PB 4.0")
    updated = shoes.update_shoe(conn, "u_local", shoe["id"], {"life_km": 900})
    assert updated["life_km"] == 900
    assert updated["life_km_manual"] == 1
    assert updated["nickname_manual"] == 0


def test_update_shoe_rejects_invalid_manual_life(conn, seeded_gear):
    import pytest

    from boxgrid import shoes

    shoes.import_gear(conn, "u_local")
    before = next(item for item in shoes.list_shoes(conn, "u_local") if item["nickname"] == "飞影 PB 4.0")
    for value in (0, -1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            shoes.update_shoe(conn, "u_local", before["id"], {"life_km": value})
    after = next(item for item in shoes.list_shoes(conn, "u_local") if item["id"] == before["id"])
    assert after["life_km"] == before["life_km"]
    assert after["life_km_manual"] == before["life_km_manual"]


def test_low_confidence_model_is_not_auto_backfilled(conn, tmp_path):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import import_catalog
    from tests.test_shoe_catalog import write_minimal_catalog

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",high,2026-12-31,1", ",low,2026-12-31,1"), encoding="utf-8"
    )
    import_catalog(conn, tmp_path)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_low", "u_local", "飞影 PB 4.0", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    row = next(item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_low")
    assert row["model_id"] is None
    assert row["rejected_match"]["model_id"] == "qiaodan.pb4"
    assert row["rejected_match"]["recommendable"] is False
    assert row["rejected_match"]["exclusion_reasons"] == ["型号置信度低"]


def test_real_low_confidence_model_is_rejected_without_auto_linking(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_fypro2", "u_local", "飞影 PRO 2.0", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    row = next(
        item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_fypro2"
    )
    assert row["model_id"] is None
    assert row["model"] is None
    assert row["rejected_match"]["model_id"] == "qiaodan.fypro2"
    assert row["rejected_match"]["recommendable"] is False
    assert "型号置信度低" in row["rejected_match"]["exclusion_reasons"]


def test_medium_confidence_pb5_and_qf3_auto_backfill(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_pb5", "u_local", "飞影 PB 5.0", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    row = next(
        item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_pb5"
    )
    assert row["model_id"] == "qiaodan.pb5"
    assert row["rejected_match"] is None
    assert row["model"]["recommendable"] is True


def test_ambiguous_legacy_name_has_no_rejected_match(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, match_model

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_ambiguous", "u_local", "强风3", "now", "now"),
    )
    assert match_model(conn, brand="", name="强风3")["status"] == "ambiguous"
    shoes.backfill_model_links(conn, "u_local")
    row = next(
        item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_ambiguous"
    )
    assert row["model_id"] is None
    assert row["model"] is None
    assert row["rejected_match"] is None


def test_low_confidence_model_can_still_be_linked_manually(conn, tmp_path):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import import_catalog
    from tests.test_shoe_catalog import write_minimal_catalog

    write_minimal_catalog(tmp_path)
    models = (tmp_path / "shoe_models.csv").read_text(encoding="utf-8")
    (tmp_path / "shoe_models.csv").write_text(
        models.replace(",high,2026-12-31,1", ",low,2026-12-31,1"), encoding="utf-8"
    )
    import_catalog(conn, tmp_path)
    conn.execute(
        "INSERT INTO user_shoes (id,user_id,nickname,created_at,updated_at) VALUES (?,?,?,?,?)",
        ("shoe_low_manual", "u_local", "飞影 PB 4.0", "now", "now"),
    )
    shoes.backfill_model_links(conn, "u_local")
    updated = shoes.update_shoe(
        conn, "u_local", "shoe_low_manual", {"model_id": "qiaodan.pb4"}
    )
    assert updated["model_id"] == "qiaodan.pb4"
    assert updated["model_id_manual"] == 1
    assert updated["model"]["confidence"] == "low"
    assert updated["model"]["recommendable"] is False
    listed = next(
        item for item in shoes.list_shoes(conn, "u_local") if item["id"] == "shoe_low_manual"
    )
    assert listed["rejected_match"] is None


def test_create_shoe_with_unknown_life_keeps_life_unknown(conn):
    from boxgrid import shoes
    from boxgrid.shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog

    import_catalog(conn, DEFAULT_CATALOG_DIR)
    created = shoes.create_shoe(conn, "u_local", "qiaodan.fy5", nickname="未知寿命鞋")
    assert created["life_km"] is None
    assert created["remaining_km"] is None
