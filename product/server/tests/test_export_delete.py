import json
from datetime import date, datetime, timezone

from boxgrid import db
from boxgrid.api import get_source
from tests.fakes import FakeGarminSource


def test_export_contains_data_but_not_token(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    assert client.post("/api/sync/garmin").status_code == 200
    assert client.post(
        "/api/connections/garmin/token", json={"token": "secret-token"}
    ).status_code == 200

    r = client.get("/api/export")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["id"] == "u_local"
    assert body["shoes"]
    assert body["profile"]["name"]
    assert "secret-token" not in r.text


def test_export_includes_v2_data_without_raw_payloads(client):
    today = date.today().isoformat()
    draft = {
        "plan_name": "10K 计划",
        "start_date": today,
        "race_date": None,
        "weeks": [{
            "week_index": 1,
            "focus": None,
            "sessions": [{
                "day_of_week": date.today().isoweekday(),
                "date": today,
                "type": "easy",
                "distance_km": 8,
                "duration_min": None,
                "target_pace": None,
                "intensity": "easy",
                "notes": None,
            }],
        }],
    }
    created = client.post("/api/plans", json={"draft": draft})
    assert created.status_code == 200
    plan = created.json()["plan"]
    session_id = plan["sessions"][0]["id"]
    now = datetime.now(timezone.utc).isoformat()

    conn = db.connect(client.app.state.settings.db_path)
    try:
        conn.execute(
            "UPDATE training_plans SET raw_json = '{\"raw\": \"payload\"}' "
            "WHERE id = ?",
            (plan["id"],),
        )
        conn.execute(
            "INSERT INTO plan_uploads "
            "(id, user_id, filename, mime, status, parsed_json, error, "
            "created_at, updated_at) VALUES ('upload_export', 'u_local', "
            "'plan.png', 'image/png', 'parsed', ?, NULL, ?, ?)",
            (json.dumps(draft, ensure_ascii=False), now, now),
        )
        cursor = conn.execute(
            "INSERT INTO activities "
            "(user_id, source, external_id, started_at, sport, distance_m, "
            "duration_s, created_at, updated_at) "
            "VALUES ('u_local', 'garmin', 'export-run', ?, 'run', 8000, 3000, ?, ?)",
            (f"{today}T07:00:00", now, now),
        )
        activity_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO activity_classifications "
            "(activity_id, run_type, intensity, confidence, source, updated_at) "
            "VALUES (?, 'easy', 'easy', 'high', 'planned_match', ?)",
            (activity_id, now),
        )
        conn.execute(
            "INSERT INTO today_choices "
            "(id, user_id, date, plan_session_id, choice, shoe_id, created_at) "
            "VALUES ('choice_export', 'u_local', ?, ?, 'easy', NULL, ?)",
            (today, session_id, now),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.get("/api/export")
    assert r.status_code == 200
    body = r.json()
    assert [p["id"] for p in body["training_plans"]] == [plan["id"]]
    assert all("raw_json" not in item for item in body["training_plans"])
    assert [s["id"] for s in body["plan_sessions"]] == [session_id]
    uploads = body["plan_uploads"]
    assert len(uploads) == 1
    assert uploads[0]["id"] == "upload_export"
    assert uploads[0]["status"] == "parsed"
    assert isinstance(uploads[0]["parsed_json"], dict)
    assert uploads[0]["parsed_json"]["plan_name"] == "10K 计划"
    assert [c["activity_id"] for c in body["activity_classifications"]] == [
        activity_id
    ]
    assert body["activity_classifications"][0]["source"] == "planned_match"
    assert [c["id"] for c in body["today_choices"]] == ["choice_export"]
    assert body["today_choices"][0]["choice"] == "easy"
    assert '"raw_json"' not in r.text
    assert "payload" not in r.text
    assert "secret-token" not in r.text


def test_delete_account_removes_data_and_session(client):
    client.app.dependency_overrides[get_source] = lambda: FakeGarminSource()
    assert client.post("/api/sync/garmin").status_code == 200

    assert client.delete("/api/account").status_code == 200
    assert client.get("/api/bootstrap").status_code == 401
