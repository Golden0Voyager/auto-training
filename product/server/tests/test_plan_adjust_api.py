from __future__ import annotations

from datetime import date, timedelta

from boxgrid import db
from boxgrid.profile_service import load_profile
from boxgrid.today import local_today

NOW = "2026-12-20T00:00:00+00:00"


def _user_today(client) -> date:
    conn = db.connect(client.app.state.settings.db_path)
    try:
        profile = load_profile(conn, "u_local")
        return local_today(profile)
    finally:
        conn.close()


def _seed_plan(client, plan_id: str, read_only: bool = False, user_id: str = "u_local", status: str = "active", with_sessions: bool = True) -> None:
    today = _user_today(client)
    conn = db.connect(client.app.state.settings.db_path)
    try:
        if user_id != "u_local":
            conn.execute(
                "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
                (user_id, f"{user_id}@example.com", NOW),
            )
        conn.execute(
            "INSERT INTO training_plans (id, user_id, source, name, start_date, end_date,"
            " current_week, status, read_only, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (plan_id, user_id, "garmin_scheduled" if read_only else "generated_race",
             "接口测试计划", (today - timedelta(days=10)).isoformat(),
             (today + timedelta(days=60)).isoformat(), 1, status, 1 if read_only else 0, NOW, NOW),
        )
        if with_sessions:
            items = [
                (-4, "easy", 10.0, "easy"), (-3, "easy", 10.0, "easy"),
                (1, "easy", 10.0, "easy"), (2, "easy", 10.0, "easy"),
            ]
            for idx, (off, stype, km, inten) in enumerate(items, start=1):
                d = today + timedelta(days=off)
                conn.execute(
                    "INSERT INTO plan_sessions (id, plan_id, user_id, week_index, day_of_week,"
                    " date, session_type, distance_km, intensity, source, confirmed,"
                    " completed_activity_id, created_at, updated_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f"{plan_id}:s{idx}", plan_id, user_id, 1, d.isoweekday(),
                     d.isoformat(), stype, km, inten, "manual", 1, None, NOW, NOW),
                )
        conn.commit()
    finally:
        conn.close()


def _add_activity(client, external_id: str, days_ago: int, km: float) -> None:
    today = _user_today(client)
    local_day = today - timedelta(days=days_ago)
    started = f"{local_day.isoformat()}T08:00:00+08:00"
    conn = db.connect(client.app.state.settings.db_path)
    try:
        conn.execute(
            "INSERT INTO activities (user_id, source, external_id, started_at, sport,"
            " distance_m, created_at, updated_at) VALUES ('u_local', 'test', ?, ?, 'run', ?, ?, ?)",
            (external_id, started, km * 1000.0, NOW, NOW),
        )
        conn.commit()
    finally:
        conn.close()


def _get_km(client, session_id: str) -> float:
    conn = db.connect(client.app.state.settings.db_path)
    try:
        row = conn.execute("SELECT distance_km FROM plan_sessions WHERE id = ?", (session_id,)).fetchone()
        return row["distance_km"]
    finally:
        conn.close()


def test_adjust_requires_login(client) -> None:
    _seed_plan(client, "p1")
    client.cookies.clear()
    r = client.post("/api/plans/p1/adjust/preview", json={"strategy": "conservative"})
    assert r.status_code == 401
    r2 = client.post("/api/plans/p1/adjust/apply", json={"strategy": "conservative", "base_fingerprint": "0" * 64})
    assert r2.status_code == 401


def test_adjust_cross_user_plan_404(client) -> None:
    _seed_plan(client, "other_p", user_id="u_other")
    assert client.post("/api/plans/other_p/adjust/preview", json={}).status_code == 404
    assert client.post("/api/plans/other_p/adjust/apply", json={"strategy": "conservative", "base_fingerprint": "0" * 64}).status_code == 404
    assert client.post("/api/plans/missing_plan/adjust/preview", json={}).status_code == 404


def test_adjust_validation_errors(client) -> None:
    _seed_plan(client, "draft_p", status="draft")
    r = client.post("/api/plans/draft_p/adjust/preview", json={})
    assert r.status_code == 422

    _seed_plan(client, "empty_p", with_sessions=False)
    r2 = client.post("/api/plans/empty_p/adjust/preview", json={})
    assert r2.status_code == 422

    _seed_plan(client, "p_bad")
    assert client.post("/api/plans/p_bad/adjust/preview", json={"strategy": "hack"}).status_code == 422
    assert client.post("/api/plans/p_bad/adjust/apply", json={"strategy": "conservative"}).status_code == 422
    assert client.post("/api/plans/p_bad/adjust/apply", json={"strategy": "hack", "base_fingerprint": "0" * 64}).status_code == 422


def test_adjust_preview_and_apply_end_to_end(client) -> None:
    _seed_plan(client, "p_ok")
    _add_activity(client, "a1", 4, 10.0)
    _add_activity(client, "a2", 3, 2.0)  # 共 12km / 计划 20km = 0.6 → 0.7

    r_prev = client.post("/api/plans/p_ok/adjust/preview", json={})
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["strategy"] == "conservative"
    assert prev["requires_copy"] is False
    assert len(prev["base_fingerprint"]) == 64
    assert len(prev["changes"]) == 2
    assert _get_km(client, "p_ok:s3") == 10.0  # preview 未写库

    r_apply = client.post("/api/plans/p_ok/adjust/apply", json={
        "strategy": prev["strategy"], "base_fingerprint": prev["base_fingerprint"],
    })
    assert r_apply.status_code == 200, r_apply.text
    applied = r_apply.json()
    assert applied["applied_count"] == 2
    assert applied["plan_id"] == "p_ok"
    assert applied["plan"]["id"] == "p_ok"
    assert _get_km(client, "p_ok:s3") == 7.0
    assert _get_km(client, "p_ok:s4") == 7.0


def test_adjust_stale_fingerprint_returns_409(client) -> None:
    _seed_plan(client, "p_stale")
    _add_activity(client, "a1", 4, 6.0)
    prev = client.post("/api/plans/p_stale/adjust/preview", json={"strategy": "conservative"}).json()

    _add_activity(client, "a_new", 2, 12.0)
    r = client.post("/api/plans/p_stale/adjust/apply", json={
        "strategy": "conservative", "base_fingerprint": prev["base_fingerprint"],
    })
    assert r.status_code == 409
    assert "重新生成微调预览" in r.json()["detail"]
    assert _get_km(client, "p_stale:s3") == 10.0
