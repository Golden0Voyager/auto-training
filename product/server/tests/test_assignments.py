from boxgrid.assignments import (
    assign_from_garmin_gear,
    assign_manual,
    list_unassigned,
)
from boxgrid.shoes import import_gear, list_shoes


def test_auto_assign_from_activity_gear(conn, seeded_activity, seeded_gear):
    import_gear(conn, "u_local")
    n = assign_from_garmin_gear(conn, "u_local")
    assert n == 1
    row = conn.execute(
        "SELECT method FROM shoe_assignments WHERE activity_id = ?", (seeded_activity,)
    ).fetchone()
    assert row["method"] == "garmin_gear"


def test_manual_assign_overrides(conn, seeded_activity, seeded_gear):
    import_gear(conn, "u_local")
    assign_from_garmin_gear(conn, "u_local")
    shoes = list_shoes(conn, "u_local")
    target = next(shoe for shoe in shoes if shoe["nickname"] == "赤兔 7")

    result = assign_manual(conn, "u_local", seeded_activity, target["id"])

    assert result["method"] == "manual"
    row = conn.execute(
        "SELECT user_shoe_id, method FROM shoe_assignments WHERE activity_id = ?",
        (seeded_activity,),
    ).fetchone()
    assert row["user_shoe_id"] == target["id"]
    assert row["method"] == "manual"
    assert conn.execute("SELECT COUNT(*) FROM shoe_assignments").fetchone()[0] == 1


def test_unassigned_lists_activities_without_assignment(conn, seeded_activity):
    items = list_unassigned(conn, "u_local")
    assert [item["id"] for item in items] == [seeded_activity]
