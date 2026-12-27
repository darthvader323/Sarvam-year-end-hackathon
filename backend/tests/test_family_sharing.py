from tests.conftest import auth_headers, create_profile_with_consent, make_token


def signed_in(user_id: str, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user_id, email=email)}"}


def test_invite_needs_accepting_and_roles_are_enforced(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "owner-1")
    owner = auth_headers("owner-1")
    base = f"/api/v1/profiles/{pid}/members"
    cousin = signed_in("cousin-1", "Cousin@Example.com")

    assert client.get("/api/v1/profiles", headers=cousin).json()["data"] == []
    assert client.post(base, headers=owner, json={"email": "not-an-email", "role": "viewer"}).status_code in (400, 422)
    sent = client.post(base, headers=owner, json={"email": "cousin@example.com", "role": "viewer"})
    assert sent.status_code == 201
    # No mail server is set up in tests, so the owner is told to pass the link on.
    assert sent.json()["data"]["email_sent"] is False and sent.json()["data"]["link"].endswith("/family")
    listed = client.get(base, headers=owner).json()["data"]["members"]
    assert [m["status"] for m in listed] == ["joined", "invited"]

    # Signing in shows the invitation, but shares nothing until it is accepted.
    assert client.get("/api/v1/profiles", headers=cousin).json()["data"] == []
    assert client.get(f"/api/v1/profiles/{pid}", headers=cousin).status_code == 403
    waiting = client.get("/api/v1/invites", headers=cousin).json()["data"]
    assert [(i["profile_id"], i["role"]) for i in waiting] == [(pid, "viewer")]
    accept = f"/api/v1/invites/{waiting[0]['invite_id']}/accept"
    assert client.post(accept, headers=signed_in("stranger", "other@example.com")).status_code == 404
    assert client.post(accept, headers=cousin).status_code == 200
    assert client.post(accept, headers=cousin).status_code == 404
    assert [p["profile_id"] for p in client.get("/api/v1/profiles", headers=cousin).json()["data"]] == [pid]
    assert client.get(f"/api/v1/profiles/{pid}", headers=cousin).json()["data"]["role"] == "viewer"
    assert client.patch(f"/api/v1/profiles/{pid}", headers=cousin, json={"description": "x"}).status_code == 403
    assert client.post(base, headers=cousin, json={"email": "friend@example.com"}).status_code == 403
    assert len(client.get(base, headers=cousin).json()["data"]["members"]) == 1

    assert client.patch(f"{base}/cousin-1", headers=owner, json={"role": "editor"}).status_code == 200
    assert client.patch(f"/api/v1/profiles/{pid}", headers=cousin, json={"description": "Uncle"}).status_code == 200
    assert client.delete(f"{base}/owner-1", headers=cousin).status_code == 403

    # The only owner can neither step down nor leave.
    assert client.patch(f"{base}/owner-1", headers=owner, json={"role": "viewer"}).status_code == 409
    assert client.delete(f"{base}/owner-1", headers=owner).status_code == 409

    assert client.delete(f"{base}/cousin-1", headers=cousin).status_code == 204
    assert client.get(f"/api/v1/profiles/{pid}", headers=cousin).status_code == 403


def test_each_person_sees_only_their_own_conversations(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "owner-1")
    test_env["repo"].add_family_member(pid, "cousin-1", "viewer")
    owner, cousin = auth_headers("owner-1"), auth_headers("cousin-1")
    made = client.post(f"/api/v1/chat/{pid}/conversations", headers=owner, json={"title": "private", "response_language": "en-IN"})
    cid = made.json()["data"]["conversation_id"]

    assert client.get(f"/api/v1/chat/{pid}/conversations", headers=cousin).json()["data"] == []
    assert client.get(f"/api/v1/chat/conversations/{cid}", headers=cousin).status_code == 403
    assert client.get(f"/api/v1/chat/conversations/{cid}", headers=owner).status_code == 200


def test_profile_details_cannot_be_blanked(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "owner-1")
    url, owner = f"/api/v1/profiles/{pid}", auth_headers("owner-1")
    for bad in ({"display_name": "   "}, {"display_name": None}, {"preferred_language": None}):
        assert client.patch(url, headers=owner, json=bad).status_code in (400, 422), bad
    assert client.patch(url, headers=owner, json={"display_name": " Nani ", "description": None}).json()["data"]["display_name"] == "Nani"


def test_a_declined_invite_disappears_for_both(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "owner-1")
    owner, cousin = auth_headers("owner-1"), signed_in("cousin-1", "cousin@example.com")
    base = f"/api/v1/profiles/{pid}/members"
    client.post(base, headers=owner, json={"email": "cousin@example.com", "role": "editor"})
    invite = client.get("/api/v1/invites", headers=cousin).json()["data"][0]["invite_id"]

    assert client.post(f"/api/v1/invites/{invite}/decline", headers=cousin).status_code == 204
    assert client.get("/api/v1/invites", headers=cousin).json()["data"] == []
    assert len(client.get(base, headers=owner).json()["data"]["members"]) == 1
    assert client.get(f"/api/v1/profiles/{pid}", headers=cousin).status_code == 403


def test_invitation_email_is_built_and_handed_to_the_mail_server(test_env, monkeypatch):
    import smtplib

    from core.config import Settings
    from services.mailer import invitation_text, send_mail

    seen = {}

    class FakeServer:
        def __init__(self, host, port, **_):
            seen["server"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, **_):
            seen["tls"] = True

        def login(self, user, password):
            seen["user"] = user

        def send_message(self, message):
            seen["message"] = message

    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    settings = Settings(smtp_host="mail.test", smtp_user="u", smtp_password="p", smtp_from="archive@example.com")
    # A name with a line break must not be able to add email headers.
    subject, body = invitation_text(inviter="a@example.com", person="Dadi\nBcc: x@example.com", role="viewer", email="b@example.com", link="https://site/family")

    assert send_mail(settings, "b@example.com", subject, body) is True
    assert seen["tls"] and seen["user"] == "u" and seen["message"]["Bcc"] is None
    assert "https://site/family" in seen["message"].get_content()
    assert send_mail(Settings(smtp_host="", smtp_from=""), "b@example.com", subject, body) is False
