import pytest
from fastapi.testclient import TestClient

from boxgrid import auth, db
from boxgrid.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOXGRID_DB", str(tmp_path / "test.db"))
    app = create_app()
    with TestClient(app) as c:
        conn = db.connect(app.state.settings.db_path)
        conn.execute(
            "INSERT OR IGNORE INTO users (id, email, created_at, email_verified_at) "
            "VALUES ('u_local', 'local@example.com', '2026-12-22T00:00:00+00:00', '2026-12-22T00:00:00+00:00')"
        )
        raw = auth.create_session(conn, "u_local")
        conn.close()
        c.cookies.set(auth.SESSION_COOKIE, raw)
        yield c


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "unit.db")
    db.init_db(c, load_default_catalog=False)
    yield c
    c.close()


@pytest.fixture()
def seeded_gear(conn):
    now = "2026-12-17T08:00:00"
    rows = [
        ("garmin:shoe-uuid-1", "u_local", "garmin", "shoe-uuid-1", "飞影 PB 4.0", "Shoes", 178.6, 650, 0, 0, now),
        ("garmin:shoe-uuid-2", "u_local", "garmin", "shoe-uuid-2", "赤兔 7", "Shoes", 100.0, 800, 0, 0, now),
    ]
    conn.executemany(
        "INSERT INTO gear_items (id,user_id,source,external_id,name,type,distance_km,max_distance_km,retired,is_default,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.commit()


@pytest.fixture()
def seeded_activity(conn):
    now = "2026-12-16T06:30:00"
    cur = conn.execute(
        "INSERT INTO activities (user_id,source,external_id,started_at,sport,name,distance_m,duration_s,created_at,updated_at) "
        "VALUES ('u_local','garmin','123456789',?,'run','E 10 km',10000,3120,?,?)",
        (now, now, now),
    )
    activity_id = cur.lastrowid
    conn.execute(
        "INSERT INTO activity_gear (activity_id,gear_external_id,is_primary) VALUES (?,?,1)",
        (activity_id, "shoe-uuid-1"),
    )
    conn.commit()
    return activity_id
