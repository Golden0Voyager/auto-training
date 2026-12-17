from boxgrid.sync import sync_garmin
from tests.fakes import FakeGarminSource


def test_sync_writes_activities_and_gear(conn):
    out = sync_garmin(conn, "u_local", FakeGarminSource(), "2026-12-01", "2026-12-17")
    assert out["activities"] == 2
    assert out["gear"] == 2
    assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM gear_items").fetchone()[0] == 2


def test_second_sync_is_idempotent(conn):
    sync_garmin(conn, "u_local", FakeGarminSource(), "2026-12-01", "2026-12-17")
    out = sync_garmin(conn, "u_local", FakeGarminSource(), "2026-12-01", "2026-12-17")
    assert out["activities"] == 2
    assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM gear_items").fetchone()[0] == 2
