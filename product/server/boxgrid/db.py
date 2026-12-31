import sqlite3
from datetime import UTC, datetime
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


def init_db(conn: sqlite3.Connection, *, load_default_catalog: bool = True) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    _ensure_columns(conn)
    now = datetime.now(UTC).isoformat()
    conn.execute(
        "INSERT OR IGNORE INTO users (id, email, created_at) VALUES (?, ?, ?)",
        ("u_local", "local@boxgrid", now),
    )
    conn.execute(
        "INSERT OR IGNORE INTO connections (id, user_id, provider, status) VALUES (?, ?, ?, ?)",
        ("conn_local_garmin", "u_local", "garmin", "active"),
    )
    conn.commit()
    if load_default_catalog:
        _load_default_catalog(conn)
    from .shoes import backfill_model_links

    backfill_model_links(conn)


def _load_default_catalog(conn: sqlite3.Connection) -> None:
    from .shoe_catalog import DEFAULT_CATALOG_DIR, TABLE_FILES, import_catalog

    if not all((DEFAULT_CATALOG_DIR / name).exists() for name, _ in TABLE_FILES.values()):
        return
    import_catalog(conn, DEFAULT_CATALOG_DIR)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """M0/M1a have no migration framework; add columns that older local DBs miss."""
    additions = {
        "users": {
            "email_verified_at": "email_verified_at TEXT",
            "status": "status TEXT NOT NULL DEFAULT 'active'",
        },
        "user_shoes": {
            "nickname_manual": "nickname_manual INTEGER NOT NULL DEFAULT 0",
            "life_km_manual": "life_km_manual INTEGER NOT NULL DEFAULT 0",
            "status_manual": "status_manual INTEGER NOT NULL DEFAULT 0",
            "model_id": "model_id TEXT",
            "model_id_manual": "model_id_manual INTEGER NOT NULL DEFAULT 0",
            "size": "size TEXT",
        },
        "connections": {
            "encrypted_token": "encrypted_token TEXT",
            "garmin_is_cn": "garmin_is_cn INTEGER",
        },
        "shoe_models": {
            "retired": "retired INTEGER NOT NULL DEFAULT 0",
        },
    }
    for table, columns in additions.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")
