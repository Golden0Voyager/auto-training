from datetime import datetime, timedelta, timezone

import pytest

from boxgrid.activity_classifier import (
    Classification,
    classify_activity,
    classify_user_activities,
    set_manual_classification,
)


def _act(**kw):
    base = {
        "distance_m": 10000,
        "duration_s": 3600,
        "training_load": 40,
        "avg_pace_s_per_km": 360,
        "started_at": "2026-12-20T07:00:00",
    }
    base.update(kw)
    return base


def _paces():
    return {
        "E": {"fast": 300, "slow": 330},
        "M": {"fast": 260, "slow": 275},
        "T": {"fast": 250, "slow": 260},
        "I": {"fast": 225, "slow": 238},
    }


def _insert_activity(
    conn,
    external_id,
    started_at="2026-12-20T07:00:00",
    sport="run",
    distance_m=10000,
    duration_s=3600,
    pace=360,
    load=40,
):
    cur = conn.execute(
        "INSERT INTO activities (user_id, source, external_id, started_at, sport, "
        "distance_m, duration_s, avg_pace_s_per_km, training_load, created_at, updated_at) "
        "VALUES ('u_local', 'garmin', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            external_id,
            started_at,
            sport,
            distance_m,
            duration_s,
            pace,
            load,
            started_at,
            started_at,
        ),
    )
    conn.commit()
    return cur.lastrowid


def test_long_by_duration():
    c = classify_activity(_act(distance_m=24000, duration_s=9000), [])
    assert isinstance(c, Classification)
    assert c.run_type == "long"
    assert c.intensity == "moderate"
    assert c.source == "heuristic"


def test_long_by_distance_uses_history_median():
    history = [_act(distance_m=8000)] * 3
    assert (
        classify_activity(_act(distance_m=15000, duration_s=4000), history).run_type
        == "long"
    )
    assert (
        classify_activity(_act(distance_m=14999, duration_s=4000), history).run_type
        != "long"
    )


def test_long_distance_defaults_to_18km_with_short_history():
    short_history = [_act(), _act()]
    assert (
        classify_activity(
            _act(distance_m=18000, duration_s=5000), short_history
        ).run_type
        == "long"
    )
    assert (
        classify_activity(
            _act(distance_m=17999, duration_s=5000), short_history
        ).run_type
        == "easy"
    )


def test_hard_by_training_load():
    c = classify_activity(_act(training_load=150), [_act(training_load=80)] * 6)
    assert c.run_type == "hard" and c.intensity == "hard"


def test_hard_needs_three_history_loads():
    c = classify_activity(_act(training_load=150), [_act(training_load=80)] * 2)
    assert c.run_type == "easy"


def test_hard_by_calibrated_pace():
    c = classify_activity(
        _act(avg_pace_s_per_km=240, duration_s=1500, training_load=None),
        [],
        _paces(),
    )
    assert c.run_type == "hard"


def test_fast_but_short_run_is_not_hard():
    c = classify_activity(
        _act(avg_pace_s_per_km=240, duration_s=1000, training_load=None),
        [],
        _paces(),
    )
    assert c.run_type == "easy"


def test_easy_and_unclassified():
    assert (
        classify_activity(_act(training_load=40), [_act(training_load=40)] * 6).run_type
        == "easy"
    )
    unclassified = classify_activity(
        _act(training_load=None, avg_pace_s_per_km=None), []
    )
    assert unclassified.run_type == "unclassified"
    assert unclassified.intensity == "easy"
    assert unclassified.confidence == "low"


def test_both_signals_raise_confidence_to_medium():
    c = classify_activity(
        _act(training_load=40, avg_pace_s_per_km=360),
        [_act(training_load=40)] * 6,
        _paces(),
    )
    assert c.run_type == "easy"
    assert c.confidence == "medium"


def test_set_manual_classification_persists(conn):
    activity_id = _insert_activity(conn, "manual-1")
    out = set_manual_classification(conn, "u_local", activity_id, "interval")
    assert out["activity_id"] == activity_id
    assert out["run_type"] == "interval"
    assert out["intensity"] == "hard"
    assert out["confidence"] == "high"
    assert out["source"] == "manual"

    row = conn.execute(
        "SELECT run_type, source FROM activity_classifications WHERE activity_id = ?",
        (activity_id,),
    ).fetchone()
    assert row["run_type"] == "interval"
    assert row["source"] == "manual"


@pytest.mark.parametrize(
    "run_type,intensity",
    [
        ("easy", "easy"),
        ("long", "moderate"),
        ("tempo", "hard"),
        ("interval", "hard"),
        ("race", "hard"),
        ("other", "easy"),
    ],
)
def test_manual_intensity_mapping(conn, run_type, intensity):
    activity_id = _insert_activity(conn, f"manual-{run_type}")
    out = set_manual_classification(conn, "u_local", activity_id, run_type)
    assert out["intensity"] == intensity


def test_manual_rejects_unknown_type(conn):
    activity_id = _insert_activity(conn, "manual-bad")
    with pytest.raises(ValueError):
        set_manual_classification(conn, "u_local", activity_id, "strength")


def test_manual_requires_owned_activity(conn):
    activity_id = _insert_activity(conn, "manual-owned")
    with pytest.raises(KeyError):
        set_manual_classification(conn, "u_other", activity_id, "easy")


def test_classify_user_activities_upserts_recent_runs(conn):
    loads = [40, 40, 40, 150]
    ids = [
        _insert_activity(conn, f"run-{i}", started_at=f"2026-12-2{i}T07:00:00", load=load)
        for i, load in enumerate(loads)
    ]
    assert classify_user_activities(conn, "u_local") == 4

    rows = conn.execute(
        "SELECT activity_id, run_type, source FROM activity_classifications "
        "ORDER BY activity_id"
    ).fetchall()
    assert len(rows) == 4
    types = {row["activity_id"]: row["run_type"] for row in rows}
    assert types[ids[3]] == "hard"
    assert types[ids[0]] == "easy"
    assert all(row["source"] == "heuristic" for row in rows)

    assert classify_user_activities(conn, "u_local") == 4
    assert (
        conn.execute("SELECT COUNT(*) FROM activity_classifications").fetchone()[0] == 4
    )


def test_classify_skips_non_runs_and_manual_rows(conn):
    run_id = _insert_activity(conn, "run-only")
    _insert_activity(conn, "walk-only", sport="other")
    set_manual_classification(conn, "u_local", run_id, "tempo")

    assert classify_user_activities(conn, "u_local") == 1
    row = conn.execute(
        "SELECT run_type, source FROM activity_classifications WHERE activity_id = ?",
        (run_id,),
    ).fetchone()
    assert row["run_type"] == "tempo"
    assert row["source"] == "manual"
    assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 2


def test_classify_ignores_runs_older_than_90_days(conn):
    old = (datetime.now(timezone.utc) - timedelta(days=120)).date().isoformat()
    _insert_activity(conn, "old-run", started_at=f"{old}T07:00:00")
    _insert_activity(conn, "new-run", started_at="2026-12-20T07:00:00")

    assert classify_user_activities(conn, "u_local") == 1


def test_activities_api_adds_classification_and_accepts_manual(client):
    from boxgrid.api import get_source
    from tests.fakes import FakeGarminSource

    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    assert client.post("/api/sync/garmin").status_code == 200

    activities = client.get("/api/activities").json()["activities"]
    assert len(activities) == 2
    for item in activities:
        assert {"run_type", "intensity", "confidence", "source"} <= set(
            item["classification"]
        )

    target = next(item for item in activities if item["training_load"] is not None)
    r = client.patch(
        f"/api/activities/{target['id']}/classification", json={"run_type": "tempo"}
    )
    assert r.status_code == 200
    assert r.json()["classification"]["source"] == "manual"
    assert r.json()["classification"]["intensity"] == "hard"

    refreshed = client.get("/api/activities").json()["activities"]
    updated = next(item for item in refreshed if item["id"] == target["id"])
    assert updated["classification"]["run_type"] == "tempo"
    assert updated["classification"]["confidence"] == "high"


def test_patch_classification_rejects_unknown_type(client):
    from boxgrid.api import get_source
    from tests.fakes import FakeGarminSource

    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    client.post("/api/sync/garmin")
    activity_id = client.get("/api/activities").json()["activities"][0]["id"]

    r = client.patch(
        f"/api/activities/{activity_id}/classification", json={"run_type": "strength"}
    )
    assert r.status_code == 422


def test_patch_classification_missing_activity_returns_404(client):
    r = client.patch(
        "/api/activities/999999/classification", json={"run_type": "easy"}
    )
    assert r.status_code == 404
