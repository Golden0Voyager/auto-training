def test_auth_tables_exist(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"invites", "auth_tokens", "sessions", "user_profiles"} <= names
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    assert {"email_verified_at", "status"} <= cols


def test_init_db_is_idempotent(conn):
    from boxgrid import db

    db.init_db(conn)
    db.init_db(conn)


def test_init_db_adds_garmin_region_column_to_existing_connections(tmp_path):
    import sqlite3

    from boxgrid import db

    path = tmp_path / "old.db"
    raw = sqlite3.connect(str(path))
    raw.execute(
        "CREATE TABLE connections ("
        "id TEXT PRIMARY KEY, user_id TEXT NOT NULL, provider TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'active', token_dir TEXT, last_sync_at TEXT, "
        "UNIQUE(user_id, provider))"
    )
    raw.commit()
    raw.close()

    conn = db.connect(path)
    db.init_db(conn)
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(connections)")}
    conn.close()
    assert "garmin_is_cn" in cols
