from boxgrid.shoes import import_gear, list_shoes, recompute_mileage


def test_import_gear_creates_user_shoes(conn, seeded_gear):
    n = import_gear(conn, "u_local")
    assert n == 2
    shoes = list_shoes(conn, "u_local")
    assert {s["nickname"] for s in shoes} == {"飞影 PB 4.0", "赤兔 7"}


def test_mileage_reconciliation_flags_mismatch(conn, seeded_activity, seeded_gear):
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
    assert pb["mileage_conflict"] is True
    assert round(pb["mileage_delta_km"], 1) == -168.6
