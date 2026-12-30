from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)


class SyncAuthError(RuntimeError):
    """Garmin session is missing or expired; the user needs to log in again."""


def normalize_gear_id(value: Any) -> str:
    """Garmin gear IDs appear with and without dashes across endpoints."""
    return re.sub(r"[^0-9a-zA-Z]", "", str(value or "")).lower()


def load_garmin_client(token_dir: Path, is_cn: bool) -> Garmin:
    token_file = token_dir / "garmin_tokens.json"
    if not token_file.exists():
        raise SyncAuthError(
            f"Garmin token not found at {token_file}. Run garmin-mcp-lite-login first."
        )

    client = Garmin(is_cn=is_cn)
    try:
        client.login(str(token_dir))
    except GarminConnectAuthenticationError as exc:
        raise SyncAuthError(
            f"Garmin token expired or authentication failed ({exc}). Run garmin-mcp-lite-login again."
        ) from exc
    except GarminConnectTooManyRequestsError as exc:
        raise SyncAuthError("Garmin rate-limited the request. Try again later.") from exc
    except GarminConnectConnectionError as exc:
        raise SyncAuthError(f"Garmin connection error: {exc}") from exc
    return client


def load_garmin_client_from_token(token_json: str, is_cn: bool) -> tuple[Garmin, str]:
    with tempfile.TemporaryDirectory() as tmp:
        token_file = Path(tmp) / "garmin_tokens.json"
        token_file.write_text(token_json, encoding="utf-8")
        client = Garmin(is_cn=is_cn)
        try:
            client.login(tmp)
        except GarminConnectAuthenticationError as exc:
            raise SyncAuthError(
                f"Garmin token expired or authentication failed ({exc}). "
                "请检查账号区域（中国大陆 / 国际区）后重新粘贴 garmin_tokens.json 内容。"
            ) from exc
        except GarminConnectTooManyRequestsError as exc:
            raise SyncAuthError("Garmin rate-limited the request. Try again later.") from exc
        except GarminConnectConnectionError as exc:
            raise SyncAuthError(f"Garmin connection error: {exc}") from exc
        refreshed = token_file.read_text(encoding="utf-8")
    return client, refreshed


def load_garmin_client_from_ticket(
    ticket: str, service_url: str, is_cn: bool
) -> Garmin:
    client = Garmin(is_cn=is_cn)
    client.client._exchange_service_ticket(ticket, service_url=service_url)
    return client


class GarminSource:
    def __init__(self, client: Garmin) -> None:
        self.client = client

    def fetch_activities(self, start_date: str, end_date: str) -> list[dict]:
        return self.client.get_activities_by_date(start_date, end_date) or []

    def fetch_active_plans(self, cdate: str) -> dict:
        try:
            payload = self.client.get_active_training_plans(cdate)
        except (
            GarminConnectAuthenticationError,
            GarminConnectTooManyRequestsError,
            GarminConnectConnectionError,
        ) as exc:
            raise SyncAuthError(f"Garmin active plans unavailable: {exc}") from exc
        if isinstance(payload, dict):
            return payload
        return {"trainingPlanList": payload or []}

    def fetch_training_plan_tasks(self, plan_id: str | int) -> list[dict]:
        try:
            payload = self.client.get_training_plan_tasks(str(plan_id))
        except (
            GarminConnectAuthenticationError,
            GarminConnectTooManyRequestsError,
            GarminConnectConnectionError,
        ) as exc:
            raise SyncAuthError(f"Garmin training plan tasks unavailable: {exc}") from exc
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("taskList", "trainingPlanTaskList"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
        return []

    def fetch_scheduled_workouts(self, start: str, end: str) -> list[dict]:
        try:
            payload = self.client.get_scheduled_workouts_by_period(start, end)
        except (
            GarminConnectAuthenticationError,
            GarminConnectTooManyRequestsError,
            GarminConnectConnectionError,
        ) as exc:
            raise SyncAuthError(f"Garmin scheduled workouts unavailable: {exc}") from exc
        return payload if isinstance(payload, list) else []

    def fetch_scheduled_workout_detail(self, scheduled_id: str) -> dict | None:
        """Best-effort detail lookup; only auth/rate-limit failures abort the sync."""

        try:
            detail = self.client.get_scheduled_workout_by_id(str(scheduled_id))
        except GarminConnectAuthenticationError as exc:
            raise SyncAuthError(
                f"Garmin token expired or authentication failed ({exc}). "
                "Run garmin-mcp-lite-login again."
            ) from exc
        except GarminConnectTooManyRequestsError as exc:
            raise SyncAuthError("Garmin rate-limited the request. Try again later.") from exc
        except Exception:
            return None
        return detail if isinstance(detail, dict) else None

    def fetch_activity_detail(self, activity_id: str) -> dict:
        raw = self.client.get_activity(str(activity_id))
        summary = dict(raw.get("summaryDTO") or {})
        summary["activityName"] = raw.get("activityName")
        summary["activityType"] = raw.get("activityTypeDTO")
        summary["startTimeLocal"] = summary.get("startTimeLocal") or (
            (raw.get("metadataDTO") or {}).get("startTimeLocal")
        )
        try:
            splits = self.client.get_activity_splits(str(activity_id))
        except Exception:
            splits = None
        return {"summary": summary, "splits": splits}

    def fetch_activity_gear(self, activity_id: str) -> list[dict]:
        return self.client.get_activity_gear_v2(str(activity_id)) or []

    def fetch_gear(self) -> list[dict]:
        profile = self.client.get_user_profile()
        user_profile_number = profile.get("id")
        gear = self.client.get_gear(str(user_profile_number)) or []

        items: list[dict[str, Any]] = []
        for item in gear:
            uuid = item.get("uuid")
            distance_m = None
            if uuid:
                try:
                    stats = self.client.get_gear_stats(uuid)
                    total_m = (stats or {}).get("totalDistance")
                    if total_m is not None:
                        distance_m = float(total_m)
                except Exception:
                    distance_m = None
            items.append({
                "uuid": uuid,
                "name": item.get("customMakeModel") or item.get("gearMakeName") or "未知",
                "type": item.get("gearTypeName"),
                "distance_km": (
                    round(distance_m / 1000, 1) if distance_m is not None else None
                ),
                "max_distance_km": (
                    round(item.get("maximumMeters", 0) / 1000, 1)
                    if item.get("maximumMeters")
                    else None
                ),
                "retired": (
                    bool(item.get("retired"))
                    or item.get("gearStatusName") == "retired"
                ),
                "default": bool(item.get("defaultGear", False)),
                "raw": item,
            })
        return items
