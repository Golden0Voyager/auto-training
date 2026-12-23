from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from . import auth, db


def get_conn(request: Request):
    settings = request.app.state.settings
    conn = db.connect(settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def current_user(request: Request, conn=Depends(get_conn)) -> dict:
    user = auth.session_user(conn, request.cookies.get(auth.SESSION_COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="login required")
    return user
