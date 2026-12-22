import sqlite3
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    _ensure_columns(conn)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
        ("u_local", "local@boxgrid", now),
    )
    conn.execute(
        "INSERT OR IGNORE INTO connections (id, user_id, provider, status) VALUES (?, ?, ?, ?)",
        ("conn_local_garmin", "u_local", "garmin", "active"),
    )
    conn.commit()


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """M0 has no migration framework; add columns that older local DBs miss."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(user_shoes)")}
    additions = {
        "nickname_manual": "nickname_manual INTEGER NOT NULL DEFAULT 0",
        "life_km_manual": "life_km_manual INTEGER NOT NULL DEFAULT 0",
        "status_manual": "status_manual INTEGER NOT NULL DEFAULT 0",
    }
    for name, ddl in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE user_shoes ADD COLUMN {ddl}")
