from __future__ import annotations

import base64
import json
import re
from typing import Protocol

import httpx

from .config import Settings


SYSTEM_PROMPT = (
    "You extract a running training plan from the supplied images or text.\n"
    "Return ONLY one JSON object, with no markdown fences and no explanation.\n"
    "Schema:\n"
    '{"plan_name": string|null, "start_date": "YYYY-MM-DD"|null, '
    '"race_date": "YYYY-MM-DD"|null, "weeks": [{"week_index": int, '
    '"focus": string|null, "sessions": [{"day_of_week": int|null, '
    '"date": "YYYY-MM-DD"|null, "type": "easy"|"long"|"tempo"|"interval"|'
    '"race"|"strength"|"rest"|"cross", "distance_km": number|null, '
    '"duration_min": number|null, "target_pace": string|null, '
    '"intensity": "easy"|"moderate"|"hard"|null, "notes": string|null}]}]}\n'
    "Rules: extract the whole plan only; copy what is present; use null for "
    "unknown fields; do not invent sessions, dates, distances, paces or "
    "weeks; weeks are numbered from 1; day_of_week uses 1=Monday through "
    "7=Sunday."
)

FENCE_RE = re.compile(
    r"\A\s*```(?:json)?\s*(.*?)\s*```\s*\Z", re.DOTALL | re.IGNORECASE
)
RETRYABLE_STATUS = {408, 409, 429}
MAX_ATTEMPTS = 2


class VisionClient(Protocol):
    def parse(self, images: list[bytes], text: str | None) -> dict: ...


class OpenAICompatibleVision:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 60.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = float(timeout)

    @property
    def url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def parse(self, images: list[bytes], text: str | None) -> dict:
        content = self._user_content(images, text)
        if content is None:
            raise ValueError("没有可解析的计划内容")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
            "temperature": 0,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        message = "vision provider request failed"
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = httpx.post(
                    self.url,
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                )
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                message = f"vision provider request failed (HTTP {status})"
                retryable = status in RETRYABLE_STATUS or status >= 500
                if retryable and attempt + 1 < MAX_ATTEMPTS:
                    continue
                raise ValueError(message) from exc
            except httpx.HTTPError as exc:
                message = (
                    "vision provider request failed "
                    f"({type(exc).__name__})"
                )
                if attempt + 1 < MAX_ATTEMPTS:
                    continue
                raise ValueError(message) from exc
            return self._parse_response(response)
        raise ValueError(message)

    def _user_content(self, images: list[bytes], text: str | None):
        clean_text = text.strip() if isinstance(text, str) else ""
        if not images:
            return clean_text or None
        parts: list[dict] = []
        if clean_text:
            parts.append({"type": "text", "text": clean_text})
        for image in images:
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _data_url(image)},
                }
            )
        return parts

    def _parse_response(self, response: httpx.Response) -> dict:
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError(
                "vision provider returned invalid JSON"
            ) from exc
        content = _message_content(payload)
        if not content:
            raise ValueError("vision provider returned empty content")
        cleaned = _strip_fence(content)
        try:
            draft = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError(
                "vision provider returned invalid JSON"
            ) from exc
        if not isinstance(draft, dict):
            raise ValueError(
                "vision provider returned a non-object JSON value"
            )
        return draft


def build_vision_client(settings: Settings) -> VisionClient | None:
    if not (
        settings.vision_base_url
        and settings.vision_api_key
        and settings.vision_model
    ):
        return None
    return OpenAICompatibleVision(
        settings.vision_base_url,
        settings.vision_api_key,
        settings.vision_model,
        settings.vision_timeout_seconds,
    )


def _message_content(payload) -> str | None:
    if not isinstance(payload, dict):
        return None
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            part["text"]
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        return "".join(parts) or None
    return None


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    match = FENCE_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _data_url(image: bytes) -> str:
    mime = _sniff_image_mime(image)
    encoded = base64.b64encode(image).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _sniff_image_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"
