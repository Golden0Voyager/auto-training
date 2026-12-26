from boxgrid.auth import (
    create_session,
    logout,
    request_magic_link,
    session_user,
    verify_magic_link,
)
from boxgrid.email import LogEmailSender
from boxgrid.invites import create_invite


def test_magic_link_creates_user_and_verifies_once(conn, tmp_path):
    invite = create_invite(conn, "runner@example.com")
    outbox = tmp_path / "outbox.log"
    request_magic_link(
        conn,
        "runner@example.com",
        invite["code"],
        LogEmailSender(outbox),
        "http://test",
    )
    text = outbox.read_text(encoding="utf-8")
    raw = text.split("token=")[1].split()[0]
    user_id = verify_magic_link(conn, raw)
    assert user_id
    assert verify_magic_link(conn, raw) is None
    row = conn.execute("SELECT email_verified_at FROM users WHERE id = ?", (user_id,)).fetchone()
    assert row["email_verified_at"]


def test_session_roundtrip_and_logout(conn):
    conn.execute(
        "INSERT INTO users (id, email, created_at) VALUES ('u1', 'a@b.c', 'now')"
    )
    raw = create_session(conn, "u1")
    assert session_user(conn, raw)["id"] == "u1"
    logout(conn, raw)
    assert session_user(conn, raw) is None


def test_invalid_invite_still_returns_202(client):
    r = client.post(
        "/api/auth/request",
        json={"email": "none@example.com", "invite_code": "bad"},
    )
    assert r.status_code == 202


def test_end_to_end_invite_login_and_logout(client):
    from pathlib import Path

    from fastapi.testclient import TestClient

    from boxgrid import auth, db
    from boxgrid.invites import create_invite

    conn = db.connect(client.app.state.settings.db_path)
    invite = create_invite(conn, "new@example.com")
    conn.close()

    anonymous = TestClient(client.app)
    r = anonymous.post(
        "/api/auth/request",
        json={"email": "new@example.com", "invite_code": invite["code"]},
    )
    assert r.status_code == 202

    outbox = Path(client.app.state.settings.db_path).parent / "outbox.log"
    token = outbox.read_text(encoding="utf-8").split("token=")[1].split()[0]
    verify = anonymous.get("/auth/verify?token=" + token, follow_redirects=False)
    assert verify.status_code == 302
    assert anonymous.cookies.get(auth.SESSION_COOKIE)

    assert anonymous.get("/api/bootstrap").status_code == 200
    assert anonymous.get("/api/me").json()["user"]["email"] == "new@example.com"

    assert anonymous.post("/api/auth/logout").status_code == 200
    assert anonymous.get("/api/bootstrap").status_code == 401


def test_send_failure_releases_invite(conn):
    import pytest

    from boxgrid.invites import consume_invite

    class BoomSender:
        def send(self, to, subject, body):
            raise RuntimeError("smtp down")

    invite = create_invite(conn, "A@Example.com")
    with pytest.raises(RuntimeError):
        request_magic_link(
            conn, "a@example.com", invite["code"], BoomSender(), "http://test"
        )
    assert consume_invite(conn, invite["code"], "A@EXAMPLE.COM") is True


def test_verified_user_can_login_without_invite(conn, tmp_path):
    from boxgrid.email import LogEmailSender
    from boxgrid.security import hash_token

    email = "returning@example.com"
    conn.execute(
        "INSERT INTO users (id, email, created_at, email_verified_at) "
        "VALUES ('u_returning', ?, 'now', 'now')",
        (email,),
    )
    conn.commit()
    outbox = tmp_path / "outbox.log"
    user_id = request_magic_link(conn, email, None, LogEmailSender(outbox), "http://test")
    assert user_id == "u_returning"
    raw = outbox.read_text(encoding="utf-8").split("token=")[1].split()[0]
    assert verify_magic_link(conn, raw) == "u_returning"


def test_new_user_still_needs_invite(conn, tmp_path):
    from boxgrid.email import LogEmailSender

    outbox = tmp_path / "outbox.log"
    assert request_magic_link(
        conn, "new@example.com", None, LogEmailSender(outbox), "http://test"
    ) is None
    assert not outbox.exists()
