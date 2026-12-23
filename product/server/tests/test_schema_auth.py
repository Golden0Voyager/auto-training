def test_auth_tables_exist(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"invites", "auth_tokens", "sessions", "user_profiles"} <= names
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    assert {"email_verified_at", "status"} <= cols


def test_init_db_is_idempotent(conn):
    from boxgrid import db

    db.init_db(conn)
    db.init_db(conn)
