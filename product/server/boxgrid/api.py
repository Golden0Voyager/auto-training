from __future__ import annotations

import contextlib
import json
import os
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import assignments, auth, documents, plan_adjust
from . import shoes as shoes_service
from . import today as today_service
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
from .plan_generate import generate_race_draft, generate_week_draft
from .plan_match import match_plan_activities
from .plan_parser import parse_plan_document
from .plan_sync import sync_garmin_plans
from .plans import (
    PLAN_FIELDS,
    SESSION_FIELDS,
    activate_plan,
    copy_plan,
    create_plan,
    get_active_plan,
    list_plans,
    update_session,
)
from .profile_analysis import analyze_profile, set_analysis_override
from .profile_service import (
    DEFAULT_PROFILE,
    calibrate_paces,
    load_profile,
    needs_onboarding,
    save_profile,
    validate_onboarding,
    validate_training_method,
)
from .security import decrypt_secret, encrypt_secret
from .shoe_catalog import match_model
from .sync import sync_garmin

router = APIRouter(prefix="/api")
auth_router = APIRouter()


class AssignBody(BaseModel):
    shoe_id: str


class AuthRequest(BaseModel):
    email: str
    invite_code: str | None = None


class ShoePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    life_km: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    status: str | None = None
    nickname: str | None = None
    model_id: str | None = None

    @field_validator("life_km", mode="before")
    @classmethod
    def validate_life_km(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("寿命必须为大于 0 的有限数值")
        return value


class ShoeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(min_length=1, max_length=100)
    nickname: str | None = Field(default=None, max_length=160)
    size: str | None = Field(default=None, max_length=30)
    initial_km: float = Field(default=0, ge=0, le=10000)
    purchase_date: str | None = Field(default=None, max_length=10)


class ClassificationPatch(BaseModel):
    run_type: Literal["easy", "long", "tempo", "interval", "race", "other"]


class ProfileBody(BaseModel):
    profile: dict[str, Any]


class AnalysisOverrideBody(BaseModel):
    key: Literal[
        "endurance", "speed", "consistency", "load", "race_readiness"
    ]
    accepted: bool


class PlanCreateBody(BaseModel):
    draft: dict[str, Any]
    upload_id: str | None = None
    source: Literal["upload", "manual", "generated_week", "generated_race"] | None = None


class PlanAdjustPreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal["conservative", "catch_up"] = "conservative"


class PlanAdjustApplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal["conservative", "catch_up"]
    base_fingerprint: str = Field(min_length=64, max_length=64)


class SessionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_index: int | None = Field(default=None, ge=1, le=30)
    day_of_week: int | None = Field(default=None, ge=1, le=7)
    date: str | None = Field(default=None, max_length=10)
    session_type: Literal[
        "easy",
        "long",
        "tempo",
        "interval",
        "race",
        "strength",
        "rest",
        "cross",
    ] | None = None
    distance_km: float | None = Field(default=None, ge=0)
    duration_min: float | None = Field(default=None, ge=0)
    target_pace: str | None = Field(default=None, max_length=50)
    intensity: Literal["easy", "moderate", "hard"] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    confirmed: bool | None = None


class TodayChoiceBody(BaseModel):
    plan_session_id: str | None = None
    choice: Literal["planned", "easy", "rest"]
    shoe_id: str | None = None


class GarminTokenBody(BaseModel):
    token: str
    is_cn: bool | None = None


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
        "SELECT encrypted_token, status, garmin_is_cn FROM connections "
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

    is_cn = (
        _env_garmin_is_cn()
        if row["garmin_is_cn"] is None
        else bool(row["garmin_is_cn"])
    )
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


def _env_garmin_is_cn() -> bool:
    return os.environ.get("GARMIN_IS_CN", "").lower() in ("1", "true", "yes")


def _save_garmin_token(
    conn, user_id: str, token_json: str, is_cn: bool | None
) -> None:
    stored_region = None if is_cn is None else int(bool(is_cn))
    conn.execute(
        "INSERT INTO connections (id, user_id, provider, status, encrypted_token, garmin_is_cn) "
        "VALUES (?, ?, 'garmin', 'active', ?, ?) "
        "ON CONFLICT(user_id, provider) DO UPDATE SET "
        "encrypted_token = excluded.encrypted_token, status = 'active', "
        "garmin_is_cn = excluded.garmin_is_cn",
        (f"conn_{user_id}_garmin", user_id, encrypt_secret(token_json), stored_region),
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
    is_cn = body.is_cn if body.is_cn is not None else _env_garmin_is_cn()
    _save_garmin_token(conn, user["id"], body.token, is_cn)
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

    is_cn = "garmin.cn" in service_url or _env_garmin_is_cn()
    try:
        client = load_garmin_client_from_ticket(body.ticket, service_url, is_cn)
        profile = client.get_user_profile()
        token_json = client.client.dumps()
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail="Garmin ticket 无效或已过期，请重新登录"
        ) from exc

    _save_garmin_token(conn, user["id"], token_json, is_cn)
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


def _rows_as_dicts(conn, sql: str, params: list | tuple) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _export_plans(conn, user_id: str) -> list[dict]:
    columns = ", ".join(PLAN_FIELDS)
    plans = _rows_as_dicts(
        conn,
        f"SELECT {columns} FROM training_plans WHERE user_id = ? "
        "ORDER BY created_at, id",
        (user_id,),
    )
    for plan in plans:
        plan["read_only"] = bool(plan["read_only"])
    return plans


def _export_plan_sessions(conn, user_id: str) -> list[dict]:
    columns = ", ".join(SESSION_FIELDS)
    rows = _rows_as_dicts(
        conn,
        f"SELECT {columns} FROM plan_sessions WHERE user_id = ? "
        "ORDER BY plan_id, date IS NULL, date, week_index, day_of_week, id",
        (user_id,),
    )
    for row in rows:
        row["confirmed"] = bool(row["confirmed"])
    return rows


def _export_plan_uploads(conn, user_id: str) -> list[dict]:
    rows = _rows_as_dicts(
        conn,
        "SELECT id, user_id, filename, mime, status, parsed_json, error, "
        "created_at, updated_at FROM plan_uploads WHERE user_id = ? "
        "ORDER BY created_at, id",
        (user_id,),
    )
    for row in rows:
        if row["parsed_json"]:
            with contextlib.suppress(TypeError, ValueError):
                row["parsed_json"] = json.loads(row["parsed_json"])
    return rows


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
        "training_plans": _export_plans(conn, user_id),
        "plan_sessions": _export_plan_sessions(conn, user_id),
        "plan_uploads": _export_plan_uploads(conn, user_id),
        "activity_classifications": _rows_as_dicts(
            conn,
            "SELECT c.activity_id, c.run_type, c.intensity, c.confidence, "
            "c.source, c.updated_at FROM activity_classifications c "
            "JOIN activities a ON a.id = c.activity_id "
            "WHERE a.user_id = ? ORDER BY c.activity_id",
            (user_id,),
        ),
        "today_choices": _rows_as_dicts(
            conn,
            "SELECT id, user_id, date, plan_session_id, choice, shoe_id, "
            "created_at FROM today_choices WHERE user_id = ? "
            "ORDER BY date, created_at, id",
            (user_id,),
        ),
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
    conn.execute("DELETE FROM today_choices WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM plan_sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM training_plans WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM plan_uploads WHERE user_id = ?", (user_id,))
    conn.execute(
        "DELETE FROM activity_classifications WHERE activity_id IN "
        "(SELECT id FROM activities WHERE user_id = ?)",
        (user_id,),
    )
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
    patch = dict(body.profile)
    if "training_method" in patch:
        try:
            patch["training_method"] = validate_training_method(
                patch["training_method"]
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    profile = save_profile(conn, user["id"], patch)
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
    patch["onboarding_completed_at"] = datetime.now(UTC).isoformat()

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
    match_plan_activities(conn, user_id)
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
    match_plan_activities(conn, user["id"])
    return asdict(result)


@router.get("/plans")
def list_plans_endpoint(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    match_plan_activities(conn, user["id"])
    return {"plans": list_plans(conn, user["id"])}


@router.get("/plans/active")
def get_active_plan_endpoint(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    match_plan_activities(conn, user["id"])
    return {"plan": get_active_plan(conn, user["id"])}


@router.get("/plans/{plan_id}/check")
def plan_check_endpoint(
    plan_id: str,
    date: date | None = None,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    profile = load_profile(conn, user["id"])
    day = date or today_service.local_today(profile)
    match_plan_activities(conn, user["id"], plan_id)
    try:
        check = today_service.check_plan_week(
            conn, user["id"], plan_id, day
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"check": check}


@router.post("/plans")
def create_plan_endpoint(
    body: PlanCreateBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        plan = create_plan(
            conn,
            user["id"],
            body.draft,
            source=body.source or "upload",
            upload_id=body.upload_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="上传记录不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"plan": plan}


@router.post("/plans/generate/week")
def generate_week_plan_endpoint(
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    profile = load_profile(conn, user["id"])
    day = today_service.local_today(profile)
    try:
        return generate_week_draft(conn, user["id"], day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/plans/generate/race")
def generate_race_plan_endpoint(
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    profile = load_profile(conn, user["id"])
    day = today_service.local_today(profile)
    try:
        return generate_race_draft(conn, user["id"], day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/adjust/preview")
def preview_plan_adjust_endpoint(
    plan_id: str,
    body: PlanAdjustPreviewBody | None = None,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    strategy = body.strategy if body is not None else "conservative"
    try:
        return plan_adjust.preview_plan_adjustment(conn, user["id"], plan_id, strategy)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/adjust/apply")
def apply_plan_adjust_endpoint(
    plan_id: str,
    body: PlanAdjustApplyBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        return plan_adjust.apply_plan_adjustment(
            conn, user["id"], plan_id, body.strategy, body.base_fingerprint
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    except plan_adjust.FingerprintMismatchError as exc:
        raise HTTPException(
            status_code=409,
            detail="计划课表或完成情况已变化，请重新生成微调预览",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/activate")
def activate_plan_endpoint(
    plan_id: str,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        plan = activate_plan(conn, user["id"], plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    return {"plan": plan}


@router.post("/plans/{plan_id}/copy")
def copy_plan_endpoint(
    plan_id: str,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        plan = copy_plan(conn, user["id"], plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划不存在") from exc
    return {"plan": plan}


@router.patch("/plans/{plan_id}/sessions/{session_id}")
def update_plan_session_endpoint(
    plan_id: str,
    session_id: str,
    body: SessionPatch,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    try:
        session = update_session(
            conn,
            user["id"],
            plan_id,
            session_id,
            body.model_dump(exclude_unset=True),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="计划或课程不存在") from exc
    except PermissionError as exc:
        raise HTTPException(
            status_code=409, detail="只读计划不能编辑，请复制后再编辑"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"session": session}


@router.get("/today")
def get_today_endpoint(
    date: date | None = None,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    profile = load_profile(conn, user["id"])
    day = date or today_service.local_today(profile)
    match_plan_activities(conn, user["id"])
    return today_service.get_today(conn, user["id"], day)


@router.post("/today/generate")
def generate_today_endpoint(
    user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    profile = load_profile(conn, user["id"])
    return today_service.generate_today(
        conn, user["id"], today_service.local_today(profile)
    )


@router.post("/today/choice")
def today_choice_endpoint(
    body: TodayChoiceBody,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    profile = load_profile(conn, user["id"])
    try:
        return today_service.record_choice(
            conn,
            user["id"],
            today_service.local_today(profile),
            body.plan_session_id,
            body.choice,
            body.shoe_id,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404, detail="课程或鞋不存在"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


PLAN_UPLOAD_MIME_ERROR = "仅支持 PNG / JPEG / WebP / PDF 文件"
PLAN_UPLOAD_SIZE_ERROR = "文件超过 10 MB，请压缩或拆分上传"
PLAN_UPLOAD_PARSE_ERROR = "计划解析失败，请手动录入"
PLAN_UPLOAD_MAX_ERROR = 500
PLAN_UPLOAD_MAX_MIME = 100


def _clean_filename(filename: str | None) -> str:
    name = (filename or "plan").replace("\\", "/").split("/")[-1].strip()
    return name[:255] or "plan"


def _record_plan_upload(
    conn,
    user_id: str,
    filename: str,
    mime: str,
    status: str,
    draft: dict | None = None,
    error: str | None = None,
) -> str:
    upload_id = f"upload_{uuid4().hex}"
    now = datetime.now(UTC).isoformat()
    mime = (mime or "application/octet-stream")[:PLAN_UPLOAD_MAX_MIME]
    conn.execute(
        "INSERT INTO plan_uploads "
        "(id, user_id, filename, mime, status, parsed_json, error, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            upload_id,
            user_id,
            filename,
            mime,
            status,
            json.dumps(draft, ensure_ascii=False) if draft is not None else None,
            error,
            now,
            now,
        ),
    )
    conn.commit()
    return upload_id


def _plan_upload_failure(
    conn,
    user_id: str,
    filename: str,
    mime: str,
    status_code: int,
    message: str,
) -> JSONResponse:
    error = (message or PLAN_UPLOAD_PARSE_ERROR)[:PLAN_UPLOAD_MAX_ERROR]
    upload_id = _record_plan_upload(
        conn, user_id, filename, mime, "failed", error=error
    )
    return JSONResponse(
        status_code=status_code,
        content={
            "upload_id": upload_id,
            "status": "failed",
            "draft": None,
            "error": error,
            "manual_entry_required": True,
        },
    )


@router.post("/plans/upload")
def upload_plan(
    request: Request,
    file: UploadFile = File(...),
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
):
    vision_client = getattr(request.app.state, "vision_client", None)
    if vision_client is None:
        return JSONResponse(
            status_code=503,
            content={
                "upload_id": None,
                "status": "failed",
                "draft": None,
                "error": "视觉解析未配置，请手动录入计划",
                "manual_entry_required": True,
            },
        )

    user_id = user["id"]
    filename = _clean_filename(file.filename)
    mime = documents.normalize_mime(file.content_type, filename)
    if mime not in documents.SUPPORTED_MIMES:
        return _plan_upload_failure(
            conn,
            user_id,
            filename,
            mime or "application/octet-stream",
            415,
            PLAN_UPLOAD_MIME_ERROR,
        )

    data = file.file.read(documents.MAX_FILE_BYTES + 1)
    if len(data) > documents.MAX_FILE_BYTES:
        return _plan_upload_failure(
            conn, user_id, filename, mime, 413, PLAN_UPLOAD_SIZE_ERROR
        )
    if not data:
        return _plan_upload_failure(
            conn, user_id, filename, mime, 422, "文件为空"
        )

    try:
        draft = parse_plan_document(vision_client, filename, mime, data)
    except ValueError as exc:
        return _plan_upload_failure(
            conn,
            user_id,
            filename,
            mime,
            422,
            str(exc) or PLAN_UPLOAD_PARSE_ERROR,
        )

    upload_id = _record_plan_upload(
        conn, user_id, filename, mime, "parsed", draft=draft
    )
    return {
        "upload_id": upload_id,
        "status": "parsed",
        "draft": draft,
        "error": None,
        "manual_entry_required": False,
    }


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


@router.get("/shoe-models/match")
def match_shoe_model(
    brand: str = "",
    name: str = "",
    generation: str | None = None,
    variant: str | None = None,
    user: dict = Depends(current_user),
    conn=Depends(get_conn),
) -> dict:
    if not name.strip():
        raise HTTPException(status_code=422, detail="请输入鞋款名称")
    return match_model(
        conn, brand=brand.strip(), name=name.strip(), generation=generation, variant=variant
    )


@router.post("/shoes", status_code=201)
def create_user_shoe(
    body: ShoeCreate, user: dict = Depends(current_user), conn=Depends(get_conn)
) -> dict:
    try:
        shoe = shoes_service.create_shoe(
            conn,
            user["id"],
            body.model_id,
            nickname=body.nickname,
            size=body.size,
            initial_km=body.initial_km,
            purchase_date=body.purchase_date,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="鞋款型号不存在") from exc
    return {"shoe": shoe}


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
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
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
