def test_v2_tables_exist(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"training_plans", "plan_sessions", "plan_uploads",
            "activity_classifications", "today_choices"} <= names


def test_init_db_v2_idempotent(conn):
    from boxgrid import db
    db.init_db(conn)
    db.init_db(conn)
