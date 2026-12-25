from tests.conftest import auth_headers, create_profile_with_consent


def test_profile_crud_and_pagination(test_env):
    client = test_env["client"]
    headers = auth_headers("user-1")

    create_resp = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "Nani",
            "full_name": "Savitri Devi",
            "preferred_language": "hi-IN",
            "description": "Loved storytelling",
        },
    )
    assert create_resp.status_code == 201
    pid = create_resp.json()["data"]["profile_id"]

    list_resp = client.get("/api/v1/profiles?page=1&limit=10", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["meta"]["pagination"]["total"] == 1
    assert list_resp.json()["data"][0]["profile_id"] == pid

    get_resp = client.get(f"/api/v1/profiles/{pid}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["data"]["display_name"] == "Nani"

    patch_resp = client.patch(
        f"/api/v1/profiles/{pid}",
        headers=headers,
        json={"display_name": "Nani Ji"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["display_name"] == "Nani Ji"

    del_resp = client.delete(f"/api/v1/profiles/{pid}", headers=headers)
    assert del_resp.status_code == 202
    assert del_resp.json()["data"]["job_type"] == "profile_deletion"

    # Profile should now be gone
    assert client.get(f"/api/v1/profiles/{pid}", headers=headers).status_code == 404


def test_independent_consent_and_revocation(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=False)

    consent_resp = client.get(f"/api/v1/profiles/{pid}/consent", headers=auth_headers("user-1"))
    assert consent_resp.status_code == 200
    consents = {c["consent_type"]: c["granted"] for c in consent_resp.json()["data"]["consents"]}
    assert consents == {"story_storage": True, "voice_cloning": False}

    # Recording without voice consent still works because story_storage is true
    rec = client.post(
        "/api/v1/recordings",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "title": "Childhood", "mime_type": "audio/wav"},
    )
    assert rec.status_code == 201

    # Revoke story_storage -> new recordings rejected
    rev = client.delete(f"/api/v1/profiles/{pid}/consent/story_storage", headers=auth_headers("user-1"))
    assert rev.status_code == 204
    blocked = client.post(
        "/api/v1/recordings",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "title": "Blocked", "mime_type": "audio/wav"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "STORY_CONSENT_REQUIRED"
