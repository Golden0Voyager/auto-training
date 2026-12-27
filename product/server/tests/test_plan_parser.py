import copy
from dataclasses import replace

import httpx
import pytest

from boxgrid import config, vision
from boxgrid.documents import (
    MAX_RENDER_EDGE,
    MAX_RENDER_PIXELS,
    MAX_TEXT_CHARS,
    check_image_budget,
    check_text_budget,
    extract_document,
    render_pixel_size,
)
from boxgrid.plan_parser import parse_plan_document, validate_plan_draft
from boxgrid.vision import (
    OpenAICompatibleVision,
    build_vision_client,
)
from tests.fakes import make_blank_pdf, make_text_pdf


PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"
JPEG = b"\xff\xd8\xff\xe0" + b"pixels"
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"pixels"


def sample_draft():
    return {
        "plan_name": "10K",
        "start_date": "2026-01-05",
        "race_date": None,
        "weeks": [
            {
                "week_index": 1,
                "focus": "base",
                "sessions": [
                    {
                        "day_of_week": 1,
                        "date": "2026-01-05",
                        "type": "easy",
                        "distance_km": 8,
                        "duration_min": None,
                        "target_pace": None,
                        "intensity": "easy",
                        "notes": None,
                    }
                ],
            }
        ],
    }


def _response(content, status_code=200):
    request = httpx.Request("POST", "https://vision.test/v1/chat/completions")
    payload = {"choices": [{"message": {"content": content}}]}
    return httpx.Response(status_code, request=request, json=payload)


def _vision_client(timeout=30.0):
    return OpenAICompatibleVision(
        "https://vision.test/v1/",
        "secret-key",
        "vision-model",
        timeout,
    )


class CapturingVision:
    def __init__(self, result=None, error=None):
        self.result = result if result is not None else sample_draft()
        self.error = error
        self.calls = []

    def parse(self, images, text):
        self.calls.append((images, text))
        if self.error is not None:
            raise self.error
        return self.result


# --- validate_plan_draft -------------------------------------------------


def test_validate_plan_draft_accepts_and_normalizes():
    draft = sample_draft()
    draft["extra"] = "dropped"

    normalized = validate_plan_draft(draft)

    assert normalized["plan_name"] == "10K"
    assert normalized["start_date"] == "2026-01-05"
    assert normalized["race_date"] is None
    assert "extra" not in normalized
    week = normalized["weeks"][0]
    assert week["week_index"] == 1
    assert week["focus"] == "base"
    session = week["sessions"][0]
    assert session == {
        "day_of_week": 1,
        "date": "2026-01-05",
        "type": "easy",
        "distance_km": 8,
        "duration_min": None,
        "target_pace": None,
        "intensity": "easy",
        "notes": None,
    }


def test_validate_plan_draft_fills_missing_optional_fields_with_null():
    normalized = validate_plan_draft(
        {
            "weeks": [
                {
                    "week_index": 2,
                    "sessions": [{"type": "rest"}],
                }
            ]
        }
    )

    assert normalized["plan_name"] is None
    assert normalized["start_date"] is None
    assert normalized["race_date"] is None
    assert normalized["weeks"][0]["focus"] is None
    assert normalized["weeks"][0]["sessions"][0] == {
        "day_of_week": None,
        "date": None,
        "type": "rest",
        "distance_km": None,
        "duration_min": None,
        "target_pace": None,
        "intensity": None,
        "notes": None,
    }


def test_validate_plan_draft_allows_empty_sessions():
    normalized = validate_plan_draft(
        {"weeks": [{"week_index": 1, "sessions": []}]}
    )
    assert normalized["weeks"][0]["sessions"] == []


def _mutate(path, value):
    def apply(draft):
        target = draft
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return apply


@pytest.mark.parametrize(
    "mutate",
    [
        lambda draft: draft.clear(),
        _mutate(["weeks"], None),
        _mutate(["weeks"], []),
        _mutate(["weeks"], [{"week_index": 1}] * 31),
        _mutate(["weeks", 0, "week_index"], 0),
        _mutate(["weeks", 0, "week_index"], 31),
        _mutate(["weeks", 0, "week_index"], "1"),
        _mutate(["weeks", 0, "week_index"], None),
        _mutate(["weeks", 0, "focus"], 3),
        _mutate(["weeks", 0, "sessions"], [{"type": "easy"}] * 15),
        _mutate(["weeks", 0, "sessions", 0, "type"], "yoga"),
        _mutate(["weeks", 0, "sessions", 0, "type"], None),
        _mutate(["weeks", 0, "sessions", 0, "intensity"], "extreme"),
        _mutate(["weeks", 0, "sessions", 0, "distance_km"], "8"),
        _mutate(["weeks", 0, "sessions", 0, "distance_km"], -1),
        _mutate(["weeks", 0, "sessions", 0, "distance_km"], True),
        _mutate(["weeks", 0, "sessions", 0, "duration_min"], -5),
        _mutate(["weeks", 0, "sessions", 0, "date"], "01/05/2026"),
        _mutate(["weeks", 0, "sessions", 0, "day_of_week"], 8),
        _mutate(["weeks", 0, "sessions", 0, "notes"], {"a": 1}),
        _mutate(["plan_name"], 123),
        _mutate(["start_date"], "not-a-date"),
        _mutate(["weeks", 0], "week"),
        _mutate(["weeks", 0, "sessions", 0], "easy"),
    ],
)
def test_validate_plan_draft_rejects_invalid(mutate):
    draft = sample_draft()
    mutate(draft)
    with pytest.raises(ValueError):
        validate_plan_draft(draft)


def test_validate_plan_draft_rejects_duplicate_week_index():
    draft = sample_draft()
    draft["weeks"].append(copy.deepcopy(draft["weeks"][0]))
    with pytest.raises(ValueError):
        validate_plan_draft(draft)


def test_validate_plan_draft_rejects_non_dict():
    with pytest.raises(ValueError):
        validate_plan_draft([])


# --- documents -----------------------------------------------------------


@pytest.mark.parametrize("mime", ["image/png", "image/jpeg", "image/webp"])
def test_extract_document_returns_images_unchanged(mime):
    images, text = extract_document(PNG, mime)
    assert images == [PNG]
    assert text is None


def test_extract_document_rejects_unsupported_mime():
    with pytest.raises(ValueError):
        extract_document(b"hello", "text/plain")


def test_extract_document_uses_text_for_text_pdf():
    pdf = make_text_pdf(["Week 1 easy 8 km " * 20, "Week 2 long 20 km"])

    images, text = extract_document(pdf, "application/pdf")

    assert images == []
    assert text is not None
    assert "Week 1 easy 8 km" in text
    assert len(text) >= 200


def test_extract_document_renders_low_text_pdf_to_png():
    pdf = make_blank_pdf(2)

    images, text = extract_document(pdf, "application/pdf")

    assert text is None
    assert len(images) == 2
    assert all(image.startswith(b"\x89PNG\r\n\x1a\n") for image in images)
    assert all(len(image) > 100 for image in images)


def test_extract_document_renders_short_text_pdf_to_png():
    pdf = make_text_pdf(["Week 1"])

    images, text = extract_document(pdf, "application/pdf")

    assert text is None
    assert len(images) == 1
    assert images[0].startswith(b"\x89PNG\r\n\x1a\n")


def test_extract_document_rejects_pdf_over_five_pages():
    with pytest.raises(ValueError, match="5"):
        extract_document(make_blank_pdf(6), "application/pdf")


def test_extract_document_rejects_broken_pdf():
    with pytest.raises(ValueError):
        extract_document(b"not a pdf", "application/pdf")


def test_check_text_budget_accepts_limit_and_rejects_excess():
    text = "x" * MAX_TEXT_CHARS
    assert check_text_budget(text) == text
    with pytest.raises(ValueError, match="文本"):
        check_text_budget(text + "x")


def test_render_pixel_size_accepts_a4_page():
    width, height = render_pixel_size(595, 842)
    assert width == 1653
    assert height == 2339
    assert width * height < MAX_RENDER_PIXELS


def test_render_pixel_size_rejects_multi_gigapixel_page():
    with pytest.raises(ValueError, match="尺寸"):
        render_pixel_size(100_000, 100_000)


def test_render_pixel_size_rejects_invalid_page_size():
    with pytest.raises(ValueError, match="尺寸"):
        render_pixel_size(0, 842)


def test_check_image_budget_rejects_absurd_edge():
    with pytest.raises(ValueError, match="尺寸"):
        check_image_budget(MAX_RENDER_EDGE + 1, 10)
    with pytest.raises(ValueError, match="尺寸"):
        check_image_budget(10, MAX_RENDER_EDGE + 1)


def test_extract_document_rejects_oversized_page_without_rendering():
    pdf = make_blank_pdf(1, width=100_000, height=100_000)

    with pytest.raises(ValueError, match="尺寸"):
        extract_document(pdf, "application/pdf")


def test_extract_document_rejects_oversized_text():
    pdf = make_text_pdf(["x" * (MAX_TEXT_CHARS + 1)])

    with pytest.raises(ValueError, match="文本"):
        extract_document(pdf, "application/pdf")


# --- vision client -------------------------------------------------------


def test_build_vision_client_returns_none_when_any_setting_is_missing(monkeypatch):
    for name in (
        "VISION_BASE_URL",
        "VISION_API_KEY",
        "VISION_MODEL",
        "VISION_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = config.get_settings()
    assert build_vision_client(settings) is None
    assert build_vision_client(
        replace(settings, vision_base_url="https://vision.test/v1")
    ) is None
    assert build_vision_client(
        replace(settings, vision_api_key="secret")
    ) is None
    assert build_vision_client(
        replace(settings, vision_model="vision-model")
    ) is None


def test_build_vision_client_returns_client_when_configured(monkeypatch):
    for name in (
        "VISION_BASE_URL",
        "VISION_API_KEY",
        "VISION_MODEL",
        "VISION_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = replace(
        config.get_settings(),
        vision_base_url="https://vision.test/v1",
        vision_api_key="secret",
        vision_model="vision-model",
        vision_timeout_seconds=45.0,
    )
    client = build_vision_client(settings)

    assert isinstance(client, OpenAICompatibleVision)
    assert client.base_url == "https://vision.test/v1"
    assert client.api_key == "secret"
    assert client.model == "vision-model"
    assert client.timeout == 45.0


def test_vision_parse_sends_openai_payload_and_strips_fences(monkeypatch):
    calls = []

    def fake_post(url, *, json, headers, timeout):
        calls.append(
            {"url": url, "json": json, "headers": headers, "timeout": timeout}
        )
        return _response('```json\n{"plan_name": "10K", "weeks": []}\n```')

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    result = _vision_client().parse([PNG], None)

    assert result == {"plan_name": "10K", "weeks": []}
    call = calls[0]
    assert call["url"] == "https://vision.test/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer secret-key"
    assert call["timeout"] == 30.0
    assert call["json"]["model"] == "vision-model"
    assert call["json"]["temperature"] == 0
    system, user = call["json"]["messages"]
    assert system["role"] == "system"
    assert "JSON" in system["content"]
    assert "training plan" in system["content"]
    assert "running training plan" not in system["content"]
    assert user["role"] == "user"
    assert user["content"][0]["type"] == "image_url"
    assert user["content"][0]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )


@pytest.mark.parametrize(
    ("payload", "expected_mime"),
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp")],
)
def test_vision_parse_sniffs_image_mime(monkeypatch, payload, expected_mime):
    calls = []

    def fake_post(url, *, json, headers, timeout):
        calls.append(json)
        return _response('{"weeks": []}')

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    _vision_client().parse([payload], None)

    data_url = calls[0]["messages"][1]["content"][0]["image_url"]["url"]
    assert data_url.startswith(f"data:{expected_mime};base64,")


def test_vision_parse_sends_text_only_content_as_string(monkeypatch):
    calls = []

    def fake_post(url, *, json, headers, timeout):
        calls.append(json)
        return _response('{"weeks": []}')

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    _vision_client().parse([], "Week 1 easy 8 km")

    content = calls[0]["messages"][1]["content"]
    assert content == "Week 1 easy 8 km"


def test_vision_parse_rejects_missing_content_without_calling_provider(
    monkeypatch,
):
    def fake_post(*args, **kwargs):
        raise AssertionError("provider should not be called")

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    with pytest.raises(ValueError):
        _vision_client().parse([], None)


def test_vision_parse_retries_once_on_transport_error(monkeypatch):
    calls = []

    def fake_post(url, *, json, headers, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("boom")
        return _response('{"weeks": []}')

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    assert _vision_client().parse([], "plan") == {"weeks": []}
    assert len(calls) == 2


def test_vision_parse_raises_value_error_after_two_transport_failures(
    monkeypatch,
):
    calls = []

    def fake_post(url, *, json, headers, timeout):
        calls.append(1)
        raise httpx.ConnectTimeout("timeout")

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    with pytest.raises(ValueError) as excinfo:
        _vision_client().parse([], "plan")
    assert len(calls) == 2
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__suppress_context__ is True


def test_vision_parse_does_not_retry_client_errors(monkeypatch):
    calls = []

    def fake_post(url, *, json, headers, timeout):
        calls.append(1)
        return _response({"error": "denied"}, status_code=401)

    monkeypatch.setattr(vision.httpx, "post", fake_post)

    with pytest.raises(ValueError) as excinfo:
        _vision_client().parse([], "plan")
    assert len(calls) == 1
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__suppress_context__ is True


def test_vision_parse_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr(
        vision.httpx, "post", lambda *args, **kwargs: _response("not json")
    )

    with pytest.raises(ValueError, match="JSON"):
        _vision_client().parse([], "plan")


def test_vision_parse_rejects_empty_content(monkeypatch):
    monkeypatch.setattr(
        vision.httpx, "post", lambda *args, **kwargs: _response("")
    )

    with pytest.raises(ValueError):
        _vision_client().parse([], "plan")


def test_vision_parse_errors_do_not_leak_secret_or_response_body(monkeypatch):
    secret_body = {"error": "super-secret provider detail"}
    request = httpx.Request("POST", "https://vision.test/v1/chat/completions")
    response = httpx.Response(500, request=request, json=secret_body)

    monkeypatch.setattr(vision.httpx, "post", lambda *args, **kwargs: response)

    with pytest.raises(ValueError) as excinfo:
        _vision_client().parse([], "plan")

    message = str(excinfo.value)
    assert "secret-key" not in message
    assert "super-secret provider detail" not in message
    assert "500" in message


# --- plan parser ---------------------------------------------------------


def test_parse_plan_document_sends_text_pdf_as_text():
    pdf = make_text_pdf(["Week 1 easy 8 km " * 20])
    client = CapturingVision()

    draft = parse_plan_document(client, "plan.pdf", "application/pdf", pdf)

    assert draft["weeks"][0]["sessions"][0]["distance_km"] == 8
    images, text = client.calls[0]
    assert images == []
    assert text and "Week 1" in text


def test_parse_plan_document_sends_images_for_png():
    client = CapturingVision()

    parse_plan_document(client, "plan.png", "image/png", PNG)

    images, text = client.calls[0]
    assert images == [PNG]
    assert text is None


def test_parse_plan_document_rejects_invalid_draft():
    client = CapturingVision(result={"weeks": []})

    with pytest.raises(ValueError):
        parse_plan_document(client, "plan.png", "image/png", PNG)


def test_parse_plan_document_wraps_client_errors():
    client = CapturingVision(error=RuntimeError("provider exploded"))

    with pytest.raises(ValueError) as excinfo:
        parse_plan_document(client, "plan.png", "image/png", PNG)

    assert "provider exploded" not in str(excinfo.value)


def test_parse_plan_document_keeps_value_error_message():
    client = CapturingVision(error=ValueError("bad provider json"))

    with pytest.raises(ValueError, match="bad provider json"):
        parse_plan_document(client, "plan.png", "image/png", PNG)
