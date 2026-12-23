from boxgrid.invites import consume_invite, create_invite


def test_invite_is_single_use(conn):
    invite = create_invite(conn, "a@example.com")
    assert consume_invite(conn, invite["code"], "a@example.com") is True
    assert consume_invite(conn, invite["code"], "a@example.com") is False


def test_invite_rejects_wrong_email(conn):
    invite = create_invite(conn, "a@example.com")
    assert consume_invite(conn, invite["code"], "b@example.com") is False
