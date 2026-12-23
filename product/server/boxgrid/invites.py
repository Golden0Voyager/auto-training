from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_invite(conn, email: str | None, days: int = 7) -> dict:
    code = secrets.token_urlsafe(9)
    created = _now()
    expires = created + timedelta(days=days)
    conn.execute(
        "INSERT INTO invites (code, email, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (code, email, created.isoformat(), expires.isoformat()),
    )
    conn.commit()
    return {"code": code, "email": email, "expires_at": expires.isoformat()}


def consume_invite(conn, code: str, email: str) -> bool:
    now = _now().isoformat()
    cursor = conn.execute(
        "UPDATE invites SET used_at = ? "
        "WHERE code = ? AND used_at IS NULL AND expires_at > ? AND (email IS NULL OR email = ?)",
        (now, code, now, email),
    )
    conn.commit()
    return cursor.rowcount == 1
