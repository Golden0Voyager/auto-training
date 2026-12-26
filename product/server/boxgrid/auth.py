from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Response

from . import security
from .invites import consume_invite


SESSION_COOKIE = "boxgrid_session"
SESSION_DAYS = 30
MAGIC_LINK_MINUTES = 15


def _now() -> datetime:
    return datetime.now(timezone.utc)


def request_magic_link(conn, email: str, invite_code: str | None, sender, base_url: str) -> str | None:
    email = email.strip().lower()
    row = conn.execute(
        "SELECT id, email_verified_at FROM users WHERE email = ?", (email,)
    ).fetchone()

    if row and row["email_verified_at"]:
        user_id = row["id"]
    else:
        if not invite_code or not consume_invite(conn, invite_code, email):
            return None
        if row:
            user_id = row["id"]
        else:
            user_id = f"user_{uuid.uuid4().hex}"
            conn.execute(
                "INSERT INTO users (id, email, created_at, status) VALUES (?, ?, ?, 'active')",
                (user_id, email, _now().isoformat()),
            )

    raw = security.new_raw_token(32)
    now = _now()
    conn.execute(
        "INSERT INTO auth_tokens (user_id, kind, token_hash, expires_at, created_at) "
        "VALUES (?, 'magic_link', ?, ?, ?)",
        (
            user_id,
            security.hash_token(raw),
            (now + timedelta(minutes=MAGIC_LINK_MINUTES)).isoformat(),
            now.isoformat(),
        ),
    )
    conn.commit()

    link = f"{base_url.rstrip('/')}/auth/verify?token={raw}"
    try:
        sender.send(email, "登录盒练", f"点击登录：{link}\n15 分钟内有效。")
    except Exception:
        conn.execute("UPDATE invites SET used_at = NULL WHERE code = ?", (invite_code,))
        conn.commit()
        raise
    return user_id


def verify_magic_link(conn, raw: str) -> str | None:
    now = _now().isoformat()
    row = conn.execute(
        "SELECT id, user_id FROM auth_tokens "
        "WHERE token_hash = ? AND kind = 'magic_link' AND used_at IS NULL AND expires_at > ?",
        (security.hash_token(raw), now),
    ).fetchone()
    if not row:
        return None

    conn.execute("UPDATE auth_tokens SET used_at = ? WHERE id = ?", (now, row["id"]))
    conn.execute(
        "UPDATE users SET email_verified_at = ?, status = 'active' WHERE id = ?",
        (now, row["user_id"]),
    )
    conn.commit()
    return row["user_id"]


def create_session(conn, user_id: str, days: int = SESSION_DAYS) -> str:
    raw = security.new_raw_token(32)
    now = _now()
    conn.execute(
        "INSERT INTO sessions (id, user_id, token_hash, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            uuid.uuid4().hex,
            user_id,
            security.hash_token(raw),
            now.isoformat(),
            (now + timedelta(days=days)).isoformat(),
        ),
    )
    conn.commit()
    return raw


def session_user(conn, raw: str | None) -> dict | None:
    if not raw:
        return None
    now = _now().isoformat()
    row = conn.execute(
        "SELECT s.id AS session_id, u.id AS user_id, u.email "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ? AND u.status = 'active'",
        (security.hash_token(raw), now),
    ).fetchone()
    if not row:
        return None
    conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (now, row["session_id"]))
    conn.commit()
    return {"id": row["user_id"], "email": row["email"]}


def logout(conn, raw: str | None) -> None:
    if not raw:
        return
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (security.hash_token(raw),))
    conn.commit()


def set_session_cookie(response: Response, raw: str, base_url: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        raw,
        max_age=SESSION_DAYS * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=base_url.startswith("https://"),
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
