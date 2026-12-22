import json
import pathlib
from dataclasses import replace

import pytest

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


def test_missing_start_time_is_rejected():
    with pytest.raises(ValueError):
        normalize_garmin_activity({"activityId": 999, "distance": 1000})


def test_upsert_preserves_splits_and_gear_when_fetch_failed(conn):
    summary = json.loads((FIX / "garmin_activities.json").read_text())[0]
    detail = json.loads((FIX / "garmin_activity_detail.json").read_text())
    rec = normalize_garmin_activity(summary, detail)
    upsert_activities(conn, "u_local", [rec])

    splits_before = conn.execute("SELECT COUNT(*) FROM activity_splits").fetchone()[0]
    gear_before = conn.execute("SELECT COUNT(*) FROM activity_gear").fetchone()[0]
    assert splits_before > 0
    assert gear_before > 0

    failed = replace(rec, splits_fetched=False, gear_fetched=False, splits=[], gear_external_ids=[])
    upsert_activities(conn, "u_local", [failed])

    assert conn.execute("SELECT COUNT(*) FROM activity_splits").fetchone()[0] == splits_before
    assert conn.execute("SELECT COUNT(*) FROM activity_gear").fetchone()[0] == gear_before


def test_upsert_is_idempotent(conn):
    items = json.loads((FIX / "garmin_activities.json").read_text())
    recs = [normalize_garmin_activity(x) for x in items]
    first = upsert_activities(conn, "u_local", recs)
    second = upsert_activities(conn, "u_local", recs)
    assert first == {"inserted": 2, "updated": 0}
    assert second == {"inserted": 0, "updated": 2}
    n = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    assert n == 2
