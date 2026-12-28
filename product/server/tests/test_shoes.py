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
