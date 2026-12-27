from boxgrid import db
from tests.fakes import make_blank_pdf, make_text_pdf


def valid_draft():
    return {
        "plan_name": "10K",
        "start_date": None,
        "race_date": None,
        "weeks": [
            {
                "week_index": 1,
                "focus": None,
                "sessions": [
                    {
                        "day_of_week": 1,
                        "date": None,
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


class FakeVision:
    def __init__(self, draft=None, error=None):
        self.draft = valid_draft() if draft is None else draft
        self.error = error
        self.calls = []

    def parse(self, images, text):
        self.calls.append((images, text))
        if self.error is not None:
            raise self.error
        return self.draft


def uploads(client):
    conn = db.connect(client.app.state.settings.db_path)
    try:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM plan_uploads ORDER BY created_at, id"
            ).fetchall()
        ]
    finally:
        conn.close()


def test_upload_parses_draft(client, monkeypatch):
    class FakeVision:
        def parse(self, images, text):
            return {"plan_name": "10K", "start_date": None, "race_date": None,
                    "weeks": [{"week_index": 1, "focus": None, "sessions": [
                        {"day_of_week": 1, "date": None, "type": "easy",
                         "distance_km": 8, "duration_min": None,
                         "target_pace": None, "intensity": "easy", "notes": None}]}]}
    client.app.state.vision_client = FakeVision()
    r = client.post("/api/plans/upload",
                    files={"file": ("plan.png", b"fake", "image/png")})
    assert r.status_code == 200
    assert r.json()["draft"]["weeks"][0]["sessions"][0]["distance_km"] == 8


def test_upload_without_vision_requires_manual(client):
    client.app.state.vision_client = None
    r = client.post("/api/plans/upload",
                    files={"file": ("plan.png", b"fake", "image/png")})
    assert r.status_code == 503
    assert r.json()["manual_entry_required"] is True


def test_upload_success_response_and_parsed_row(client):
    fake = FakeVision()
    client.app.state.vision_client = fake

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.png", b"fake", "image/png")},
    )

    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "parsed"
    assert body["error"] is None
    assert body["manual_entry_required"] is False
    assert body["draft"]["plan_name"] == "10K"

    rows = uploads(client)
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == body["upload_id"]
    assert row["user_id"] == "u_local"
    assert row["filename"] == "plan.png"
    assert row["mime"] == "image/png"
    assert row["status"] == "parsed"
    assert row["error"] is None
    assert '"distance_km": 8' in row["parsed_json"]
    assert "fake" not in row["parsed_json"]


def test_upload_invalid_draft_requires_manual_and_records_failure(client):
    client.app.state.vision_client = FakeVision(draft={"weeks": []})

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.png", b"fake", "image/png")},
    )

    assert r.status_code == 422
    body = r.json()
    assert body["status"] == "failed"
    assert body["draft"] is None
    assert body["manual_entry_required"] is True
    assert body["error"]

    rows = uploads(client)
    assert len(rows) == 1
    assert rows[0]["status"] == "failed"
    assert rows[0]["parsed_json"] is None
    assert rows[0]["error"] == body["error"]
    assert rows[0]["id"] == body["upload_id"]


def test_upload_vision_failure_returns_422(client):
    client.app.state.vision_client = FakeVision(
        error=ValueError("模型返回的不是 JSON")
    )

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.png", b"fake", "image/png")},
    )

    assert r.status_code == 422
    assert r.json()["manual_entry_required"] is True
    assert "JSON" in r.json()["error"]
    assert uploads(client)[0]["status"] == "failed"


def test_upload_oversize_file_returns_413_without_calling_vision(client):
    fake = FakeVision()
    client.app.state.vision_client = fake
    data = b"x" * (10 * 1024 * 1024 + 1)

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.png", data, "image/png")},
    )

    assert r.status_code == 413
    assert r.json()["manual_entry_required"] is True
    assert fake.calls == []


def test_upload_unsupported_type_returns_415(client):
    fake = FakeVision()
    client.app.state.vision_client = fake

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.txt", b"hello", "text/plain")},
    )

    assert r.status_code == 415
    assert r.json()["manual_entry_required"] is True
    assert fake.calls == []
    assert uploads(client)[0]["status"] == "failed"


def test_upload_infers_mime_from_filename_when_generic(client):
    fake = FakeVision()
    client.app.state.vision_client = fake

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.jpg", b"\xff\xd8\xff\xe0fake", "application/octet-stream")},
    )

    assert r.status_code == 200
    assert uploads(client)[0]["mime"] == "image/jpeg"


def test_upload_empty_file_returns_422(client):
    fake = FakeVision()
    client.app.state.vision_client = fake

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.png", b"", "image/png")},
    )

    assert r.status_code == 422
    assert r.json()["manual_entry_required"] is True
    assert fake.calls == []


def test_upload_text_pdf_sends_text_to_vision(client):
    fake = FakeVision()
    client.app.state.vision_client = fake
    pdf = make_text_pdf(["Week 1 easy 8 km " * 20])

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.pdf", pdf, "application/pdf")},
    )

    assert r.status_code == 200
    images, text = fake.calls[0]
    assert images == []
    assert text and "Week 1" in text
    assert uploads(client)[0]["mime"] == "application/pdf"


def test_upload_broken_pdf_returns_422(client):
    fake = FakeVision()
    client.app.state.vision_client = fake

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.pdf", b"not a pdf", "application/pdf")},
    )

    assert r.status_code == 422
    assert r.json()["manual_entry_required"] is True
    assert fake.calls == []


def test_upload_oversized_pdf_page_returns_422(client):
    fake = FakeVision()
    client.app.state.vision_client = fake
    pdf = make_blank_pdf(1, width=100_000, height=100_000)

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.pdf", pdf, "application/pdf")},
    )

    assert r.status_code == 422
    assert r.json()["manual_entry_required"] is True
    assert "尺寸" in r.json()["error"]
    assert fake.calls == []
    assert uploads(client)[0]["status"] == "failed"


def test_upload_truncates_stored_mime(client):
    fake = FakeVision()
    client.app.state.vision_client = fake
    long_mime = "application/" + "x" * 200

    r = client.post(
        "/api/plans/upload",
        files={"file": ("plan.bin", b"fake", long_mime)},
    )

    assert r.status_code == 415
    stored = uploads(client)[0]["mime"]
    assert len(stored) == 100
    assert stored == long_mime[:100]
