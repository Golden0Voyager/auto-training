from __future__ import annotations

import os
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from cryptography.fernet import InvalidToken

from . import assignments, auth
from . import shoes as shoes_service
from .activities import list_activities
from .activity_classifier import (
    backfill_missing_classifications,
    classify_user_activities,
    load_classifications,
    set_manual_classification,
)
from .deps import current_user, get_conn
from .garmin_source import (
    GarminSource,
    SyncAuthError,
    load_garmin_client_from_ticket,
    load_garmin_client_from_token,
)
from .plan_sync import get_active_plan, sync_garmin_plans
from .profile_analysis import analyze_profile, set_analysis_override
from .profile_service import (
    DEFAULT_PROFILE,
    calibrate_paces,
    load_profile,
    needs_onboarding,
    save_profile,
    validate_onboarding,
)
from .security import decrypt_secret, encrypt_secret
from .sync import sync_garmin


router = APIRouter(prefix="/api")
auth_router = APIRouter()


class AssignBody(BaseModel):
    shoe_id: str


class AuthRequest(BaseModel):
    email: str
    invite_code: str | None = None


class ShoePatch(BaseModel):
    life_km: float | None = None
    status: str | None = None
    nickname: str | None = None


class ClassificationPatch(BaseModel):
    run_type: Literal["easy", "long", "tempo", "interval", "race", "other"]


class ProfileBody(BaseModel):
    profile: dict[str, Any]


class AnalysisOverrideBody(BaseModel):
    key: Literal[
        "endurance", "speed", "consistency", "load", "race_readiness"
    ]
    accepted: bool


class GarminTokenBody(BaseModel):
    token: str


class GarminTicketBody(BaseModel):
    ticket: str
    service_url: str = "https://sso.garmin.com/sso/embed"


ALLOWED_GARMIN_SERVICE_URLS = {
    "https://sso.garmin.com/sso/embed",
    "https://sso.garmin.cn/sso/embed",
    "https://connect.garmin.com/app",
    "https://connect.garmin.cn/app",
    "https://connect.garmin.com/modern/",
    "https://connect.garmin.cn/modern/",
}


def get_source(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> GarminSource:
    row = conn.execute(
        "SELECT encrypted_token, status FROM connections "
        "WHERE user_id = ? AND provider = 'garmin'",
        (user["id"],),
    ).fetchone()
    if not row or not row["encrypted_token"] or row["status"] != "active":
        raise HTTPException(status_code=400, detail="先连接 Garmin")

    try:
        token_json = decrypt_secret(row["encrypted_token"])
    except InvalidToken as exc:
        raise HTTPException(
            status_code=400, detail="Garmin 连接已失效，请重新粘贴 token"
        ) from exc

    is_cn = os.environ.get("GARMIN_IS_CN", "").lower() in ("1", "true", "yes")
    try:
        client, refreshed = load_garmin_client_from_token(token_json, is_cn)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if refreshed != token_json:
        conn.execute(
            "UPDATE connections SET encrypted_token = ? WHERE user_id = ? AND provider = 'garmin'",
            (encrypt_secret(refreshed), user["id"]),
        )
        conn.commit()
    return GarminSource(client)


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
def me(user: dict = Depends(current_user)) -> dict:
    return {"user": user}


@router.get("/connections")
def list_connections(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    rows = conn.execute(
        "SELECT provider, status, last_sync_at FROM connections WHERE user_id = ? ORDER BY provider",
        (user["id"],),
    ).fetchall()
    return {
        "connections": [
            {
                "provider": row["provider"],
                "status": row["status"],
                "last_sync_at": row["last_sync_at"],
            }
            for row in rows
        ]
    }


def _save_garmin_token(conn, user_id: str, token_json: str) -> None:
    conn.execute(
        "INSERT INTO connections (id, user_id, provider, status, encrypted_token) "
        "VALUES (?, ?, 'garmin', 'active', ?) "
        "ON CONFLICT(user_id, provider) DO UPDATE SET "
        "encrypted_token = excluded.encrypted_token, status = 'active'",
        (f"conn_{user_id}_garmin", user_id, encrypt_secret(token_json)),
    )
    conn.commit()


@router.post("/connections/garmin/token")
def save_garmin_token(
    body: GarminTokenBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    if not body.token.strip():
        raise HTTPException(status_code=400, detail="token 不能为空")
    _save_garmin_token(conn, user["id"], body.token)
    return {"provider": "garmin", "status": "active"}


@router.post("/connections/garmin/ticket")
def save_garmin_ticket(
    body: GarminTicketBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    if not body.ticket.strip():
        raise HTTPException(status_code=400, detail="ticket 不能为空")
    service_url = body.service_url.strip()
    if service_url not in ALLOWED_GARMIN_SERVICE_URLS:
        raise HTTPException(status_code=400, detail="不支持的 Garmin 登录来源")

    is_cn = "garmin.cn" in service_url or os.environ.get(
        "GARMIN_IS_CN", ""
    ).lower() in ("1", "true", "yes")
    try:
        client = load_garmin_client_from_ticket(body.ticket, service_url, is_cn)
        profile = client.get_user_profile()
        token_json = client.client.dumps()
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail="Garmin ticket 无效或已过期，请重新登录"
        ) from exc

    _save_garmin_token(conn, user["id"], token_json)
    return {
        "provider": "garmin",
        "status": "active",
        "profile_id": profile.get("id") if profile else None,
    }


@router.delete("/connections/garmin")
def delete_garmin_connection(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    conn.execute(
        "UPDATE connections SET encrypted_token = NULL, status = 'disconnected' "
        "WHERE user_id = ? AND provider = 'garmin'",
        (user["id"],),
    )
    conn.commit()
    return {"provider": "garmin", "status": "disconnected"}


@router.get("/export")
def export_data(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    user_id = user["id"]
    return {
        "user": user,
        "profile": load_profile(conn, user_id),
        "shoes": shoes_service.list_shoes(conn, user_id),
        "activities": list_activities(conn, user_id, limit=100000),
        "unassigned": assignments.list_unassigned(conn, user_id),
        "connections": [
            {
                "provider": row["provider"],
                "status": row["status"],
                "last_sync_at": row["last_sync_at"],
            }
            for row in conn.execute(
                "SELECT provider, status, last_sync_at FROM connections WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        ],
    }


@router.delete("/account")
def delete_account(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> JSONResponse:
    user_id = user["id"]
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM auth_tokens WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_profiles WHERE user_id = ?", (user_id,))
    conn.execute(
        "DELETE FROM shoe_assignments WHERE activity_id IN "
        "(SELECT id FROM activities WHERE user_id = ?) OR user_shoe_id IN "
        "(SELECT id FROM user_shoes WHERE user_id = ?)",
        (user_id, user_id),
    )
    conn.execute("DELETE FROM activities WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_shoes WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM gear_items WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM connections WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()

    response = JSONResponse({"status": "deleted"})
    auth.clear_session_cookie(response)
    return response


@router.get("/profile")
def get_profile(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    profile = load_profile(conn, user["id"])
    return {"profile": profile, "needs_onboarding": needs_onboarding(profile)}


@router.put("/profile")
def put_profile(
    body: ProfileBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    profile = save_profile(conn, user["id"], body.profile)
    return {"profile": profile, "needs_onboarding": needs_onboarding(profile)}


@router.get("/profile/analysis")
def get_profile_analysis(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    return analyze_profile(conn, user["id"])


@router.patch("/profile/analysis")
def patch_profile_analysis(
    body: AnalysisOverrideBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        return set_analysis_override(conn, user["id"], body.key, body.accepted)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _has_pb(level: dict[str, Any]) -> bool:
    def _positive(value: Any) -> bool:
        return (
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and value > 0
        )

    return _positive(level.get("pb_distance_km")) and _positive(
        level.get("pb_time_s")
    )


@router.post("/onboarding")
def onboarding(
    body: ProfileBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        submitted = validate_onboarding(body.profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    level = submitted["level"]
    patch = dict(submitted)
    if _has_pb(level):
        patch["paces"] = calibrate_paces(
            level["pb_distance_km"], level["pb_time_s"]
        )
        patch["paces_calibrated"] = True
    else:
        patch["paces_calibrated"] = False
    if not patch.get("timezone"):
        patch["timezone"] = DEFAULT_PROFILE["timezone"]
    patch["onboarding_completed_at"] = datetime.now(timezone.utc).isoformat()

    profile = save_profile(conn, user["id"], patch)
    return {"profile": profile, "needs_onboarding": False}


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
def bootstrap(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    user_id = user["id"]
    profile = load_profile(conn, user_id)
    return {
        "profile": profile,
        "needs_onboarding": needs_onboarding(profile),
        "shoes": shoes_service.list_shoes(conn, user_id),
        "activities": list_activities(conn, user_id, limit=50),
        "unassigned": assignments.list_unassigned(conn, user_id),
        "last_sync": _last_sync(conn, user_id),
    }


@router.post("/sync/garmin")
def sync_garmin_endpoint(
    source: GarminSource = Depends(get_source),
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    user_id = user["id"]
    until = date.today().isoformat()
    since = (date.today() - timedelta(days=90)).isoformat()

    try:
        result = sync_garmin(conn, user_id, source, since, until)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    shoes_service.import_gear(conn, user_id)
    assignments.assign_from_garmin_gear(conn, user_id)
    shoes_service.recompute_mileage(conn, user_id)
    classify_user_activities(conn, user_id)
    return result


@router.post("/plans/sync-garmin")
def sync_garmin_plans_endpoint(
    source: GarminSource = Depends(get_source),
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        result = sync_garmin_plans(conn, user["id"], source)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return asdict(result)


@router.get("/plans/active")
def get_active_plan_endpoint(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    return {"plan": get_active_plan(conn, user["id"])}


@router.get("/activities")
def get_activities(
    limit: int = 50,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    user_id = user["id"]
    backfill_missing_classifications(conn, user_id)
    activities = list_activities(conn, user_id, limit=limit)
    classifications = load_classifications(conn, [item["id"] for item in activities])
    for item in activities:
        item["classification"] = classifications.get(item["id"])
    return {"activities": activities}


@router.get("/shoes")
def get_shoes(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    return {"shoes": shoes_service.list_shoes(conn, user["id"])}


@router.patch("/shoes/{shoe_id}")
def patch_shoe(
    shoe_id: str,
    body: ShoePatch,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        shoe = shoes_service.update_shoe(
            conn, user["id"], shoe_id, body.model_dump(exclude_none=True)
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="shoe not found") from exc
    return {"shoe": shoe}


@router.post("/activities/{activity_id}/assign")
def assign_activity(
    activity_id: int,
    body: AssignBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    user_id = user["id"]
    try:
        assignment = assignments.assign_manual(conn, user_id, activity_id, body.shoe_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="activity or shoe not found") from exc

    shoe = next(
        (item for item in shoes_service.list_shoes(conn, user_id) if item["id"] == body.shoe_id),
        None,
    )
    return {"assignment": assignment, "shoe": shoe}


@router.patch("/activities/{activity_id}/classification")
def patch_activity_classification(
    activity_id: int,
    body: ClassificationPatch,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        classification = set_manual_classification(
            conn, user["id"], activity_id, body.run_type
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="activity not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"classification": classification}
