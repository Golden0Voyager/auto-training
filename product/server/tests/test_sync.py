from boxgrid.assignments import assign_from_garmin_gear, assign_manual
from boxgrid.shoes import import_gear, list_shoes, recompute_mileage
from boxgrid.sync import sync_garmin
from tests.fakes import FakeGarminSource


class FailingDetailSource(FakeGarminSource):
    def fetch_activity_detail(self, activity_id):
        raise RuntimeError("detail unavailable")

    def fetch_activity_gear(self, activity_id):
        raise RuntimeError("gear unavailable")


class MalformedSource(FakeGarminSource):
    def fetch_activities(self, start_date, end_date):
        return [
            {
                "activityId": 123456789,
                "startTimeLocal": "2026-12-16 06:30:00",
                "activityType": {"typeKey": "running"},
                "distance": 10000,
                "duration": 3120,
            },
            {"activityId": 999, "activityType": {"typeKey": "running"}, "distance": 1000},
        ]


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


def test_sync_imports_gear_and_assigns_without_double_counting(conn):
    source = FakeGarminSource()
    sync_garmin(conn, "u_local", source, "2026-12-01", "2026-12-17")
    assert import_gear(conn, "u_local") == 2
    assert assign_from_garmin_gear(conn, "u_local") == 2
    recompute_mileage(conn, "u_local")

    pb = next(s for s in list_shoes(conn, "u_local") if s["nickname"] == "飞影 PB 4.0")
    assert pb["computed_km"] == 10.0
    assert pb["provider_km"] == 178.6

    sync_garmin(conn, "u_local", source, "2026-12-01", "2026-12-17")
    recompute_mileage(conn, "u_local")
    pb = next(s for s in list_shoes(conn, "u_local") if s["nickname"] == "飞影 PB 4.0")
    assert pb["computed_km"] == 10.0


def test_detail_failure_preserves_stored_splits_and_gear(conn):
    sync_garmin(conn, "u_local", FakeGarminSource(), "2026-12-01", "2026-12-17")
    splits_before = conn.execute("SELECT COUNT(*) FROM activity_splits").fetchone()[0]
    gear_before = conn.execute("SELECT COUNT(*) FROM activity_gear").fetchone()[0]
    assert splits_before > 0
    assert gear_before > 0

    out = sync_garmin(conn, "u_local", FailingDetailSource(), "2026-12-01", "2026-12-17")
    assert out["activities"] == 2
    assert out["errors"]
    assert conn.execute("SELECT COUNT(*) FROM activity_splits").fetchone()[0] == splits_before
    assert conn.execute("SELECT COUNT(*) FROM activity_gear").fetchone()[0] == gear_before


def test_malformed_activity_is_skipped_not_fatal(conn):
    out = sync_garmin(conn, "u_local", MalformedSource(), "2026-12-01", "2026-12-17")
    assert out["activities"] == 1
    assert out["errors"]
    assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 1


def test_sync_gear_with_missing_distance_keeps_previous_provider_km(conn):
    source = FakeGarminSource()
    sync_garmin(conn, "u_local", source, "2026-12-01", "2026-12-17")
    import_gear(conn, "u_local")
    before = {s["id"]: s["provider_km"] for s in list_shoes(conn, "u_local")}
    assert all(km is not None and km > 0 for km in before.values())

    class MissingDistanceSource(FakeGarminSource):
        def fetch_gear(self):
            items = super().fetch_gear()
            for item in items:
                item["distance_km"] = None
            return items

    sync_garmin(conn, "u_local", MissingDistanceSource(), "2026-12-01", "2026-12-17")
    import_gear(conn, "u_local")
    after = {s["id"]: s["provider_km"] for s in list_shoes(conn, "u_local")}
    assert after == before
    row = conn.execute("SELECT MIN(distance_km) AS min_km FROM gear_items").fetchone()
    assert row["min_km"] is not None
