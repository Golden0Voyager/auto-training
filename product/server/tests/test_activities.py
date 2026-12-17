import json
import pathlib

from boxgrid.activities import normalize_garmin_activity, upsert_activities


FIX = pathlib.Path(__file__).parent / "fixtures"


def test_normalize_preserves_local_time_and_nulls():
    summary = json.loads((FIX / "garmin_activities.json").read_text())[0]
    rec = normalize_garmin_activity(summary)
    assert rec.external_id == "123456789"
    assert rec.started_at == "2026-12-16T06:30:00"
    assert rec.distance_m == 10000.0
    assert rec.avg_hr == 142


def test_normalize_missing_fields_does_not_raise():
    summary = json.loads((FIX / "garmin_activities.json").read_text())[1]
    rec = normalize_garmin_activity(summary)
    assert rec.avg_hr is None
    assert rec.distance_m == 0.0


def test_start_time_is_not_shifted_across_month_boundary():
    rec = normalize_garmin_activity({
        "activityId": 999,
        "startTimeLocal": "2026-12-31 23:59:59",
        "activityType": {"typeKey": "running"},
        "distance": 1000,
        "duration": 300,
    })
    assert rec.started_at == "2026-12-31T23:59:59"


def test_upsert_is_idempotent(conn):
    items = json.loads((FIX / "garmin_activities.json").read_text())
    recs = [normalize_garmin_activity(x) for x in items]
    first = upsert_activities(conn, "u_local", recs)
    second = upsert_activities(conn, "u_local", recs)
    assert first == {"inserted": 2, "updated": 0}
    assert second == {"inserted": 0, "updated": 2}
    n = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    assert n == 2
