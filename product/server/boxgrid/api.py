from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from . import assignments, auth, config, db
from . import shoes as shoes_service
from .activities import list_activities
from .garmin_source import GarminSource, SyncAuthError, load_garmin_client
from .sync import sync_garmin


router = APIRouter(prefix="/api")
auth_router = APIRouter()


DEFAULT_PROFILE: dict[str, Any] = {
    "name": "跑者",
    "paces": {
        "E": {"fast": 300, "slow": 330},
        "M": {"fast": 260, "slow": 275},
        "T": {"fast": 250, "slow": 260},
        "I": {"fast": 225, "slow": 238},
    },
    "cadence": 180,
    "overpronation": False,
}


class AssignBody(BaseModel):
    shoe_id: str


class AuthRequest(BaseModel):
    email: str
    invite_code: str | None = None


class ShoePatch(BaseModel):
    life_km: float | None = None
    status: str | None = None
    nickname: str | None = None


def get_conn(request: Request):
    settings = request.app.state.settings
    conn = db.connect(settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_source(request: Request) -> GarminSource:
    settings = request.app.state.settings
    is_cn = os.environ.get("GARMIN_IS_CN", "").lower() in ("1", "true", "yes")
    try:
        client = load_garmin_client(settings.garmin_token_dir, is_cn)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return GarminSource(client)


def load_profile() -> dict[str, Any]:
    path = config.PRODUCT_ROOT / "config" / "profile.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return dict(DEFAULT_PROFILE)


def _last_sync(conn, user_id: str) -> str | None:
    row = conn.execute(
        "SELECT last_sync_at FROM connections WHERE user_id = ? AND provider = 'garmin'",
        (user_id,),
    ).fetchone()
    return row["last_sync_at"] if row else None


@router.post("/auth/request", status_code=202)
def auth_request(
    body: AuthRequest, request: Request, conn=Depends(get_conn)
) -> dict:
    auth.request_magic_link(
        conn,
        body.email,
        body.invite_code,
        request.app.state.email_sender,
        request.app.state.settings.base_url,
    )
    return {"status": "sent"}


@router.post("/auth/logout")
def auth_logout(request: Request, conn=Depends(get_conn)) -> JSONResponse:
    auth.logout(conn, request.cookies.get(auth.SESSION_COOKIE))
    response = JSONResponse({"status": "ok"})
    auth.clear_session_cookie(response)
    return response


@router.get("/me")
def me(request: Request, conn=Depends(get_conn)) -> dict:
    user = auth.session_user(conn, request.cookies.get(auth.SESSION_COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="login required")
    return {"user": user}


@auth_router.get("/auth/verify")
def verify_magic_link_route(
    token: str, request: Request, conn=Depends(get_conn)
):
    user_id = auth.verify_magic_link(conn, token)
    if not user_id:
        return RedirectResponse("/login?error=invalid", status_code=302)
    raw = auth.create_session(conn, user_id)
    response = RedirectResponse("/", status_code=302)
    auth.set_session_cookie(response, raw, request.app.state.settings.base_url)
    return response


@router.get("/bootstrap")
def bootstrap(request: Request, conn=Depends(get_conn)) -> dict:
    user_id = request.app.state.settings.default_user_id
    return {
        "profile": load_profile(),
        "shoes": shoes_service.list_shoes(conn, user_id),
        "activities": list_activities(conn, user_id, limit=50),
        "unassigned": assignments.list_unassigned(conn, user_id),
        "last_sync": _last_sync(conn, user_id),
    }


@router.post("/sync/garmin")
def sync_garmin_endpoint(
    request: Request,
    source: GarminSource = Depends(get_source),
    conn=Depends(get_conn),
) -> dict:
    user_id = request.app.state.settings.default_user_id
    until = date.today().isoformat()
    since = (date.today() - timedelta(days=90)).isoformat()

    try:
        result = sync_garmin(conn, user_id, source, since, until)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    shoes_service.import_gear(conn, user_id)
    assignments.assign_from_garmin_gear(conn, user_id)
    shoes_service.recompute_mileage(conn, user_id)
    return result


@router.get("/activities")
def get_activities(request: Request, limit: int = 50, conn=Depends(get_conn)) -> dict:
    user_id = request.app.state.settings.default_user_id
    return {"activities": list_activities(conn, user_id, limit=limit)}


@router.get("/shoes")
def get_shoes(request: Request, conn=Depends(get_conn)) -> dict:
    user_id = request.app.state.settings.default_user_id
    return {"shoes": shoes_service.list_shoes(conn, user_id)}


@router.patch("/shoes/{shoe_id}")
def patch_shoe(
    shoe_id: str, body: ShoePatch, request: Request, conn=Depends(get_conn)
) -> dict:
    user_id = request.app.state.settings.default_user_id
    try:
        shoe = shoes_service.update_shoe(
            conn, user_id, shoe_id, body.model_dump(exclude_none=True)
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="shoe not found") from exc
    return {"shoe": shoe}


@router.post("/activities/{activity_id}/assign")
def assign_activity(
    activity_id: int, body: AssignBody, request: Request, conn=Depends(get_conn)
) -> dict:
    user_id = request.app.state.settings.default_user_id
    try:
        assignment = assignments.assign_manual(conn, user_id, activity_id, body.shoe_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="activity or shoe not found") from exc

    shoe = next(
        (item for item in shoes_service.list_shoes(conn, user_id) if item["id"] == body.shoe_id),
        None,
    )
    return {"assignment": assignment, "shoe": shoe}
