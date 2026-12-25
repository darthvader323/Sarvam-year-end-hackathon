from tests.conftest import auth_headers, create_profile_with_consent, make_token, upload_test_recording


def test_expired_and_invalid_jwt_rejected(test_env):
    client = test_env["client"]
    expired = make_token("user-1", expired=True)
    resp = client.get("/api/v1/profiles", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "TOKEN_EXPIRED"

    bad = client.get("/api/v1/profiles", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401


def test_cross_user_access_prevented_on_all_resources(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-owner", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-owner")

    # Attacker knows valid UUIDs — must STILL receive 403
    attacker = auth_headers("user-attacker")
    assert client.get(f"/api/v1/profiles/{pid}", headers=attacker).status_code == 403
    assert client.get(f"/api/v1/profiles/{pid}/consent", headers=attacker).status_code == 403
    assert client.get(f"/api/v1/recordings/{rec_id}", headers=attacker).status_code == 403
    assert client.get(f"/api/v1/recordings/{rec_id}/audio-url", headers=attacker).status_code == 403
    assert client.get(f"/api/v1/timeline/{pid}", headers=attacker).status_code == 403
    assert client.get(f"/api/v1/entities/{pid}", headers=attacker).status_code == 403
    assert client.get(f"/api/v1/memories?profile_id={pid}", headers=attacker).status_code == 403
    assert client.delete(f"/api/v1/profiles/{pid}", headers=attacker).status_code == 403


def test_viewer_cannot_mutate_resources(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-owner")
    test_env["repo"].add_family_member(pid, "user-viewer", "viewer")

    viewer = auth_headers("user-viewer")
    assert client.get(f"/api/v1/profiles/{pid}", headers=viewer).status_code == 200
    assert client.patch(f"/api/v1/profiles/{pid}", headers=viewer, json={"display_name": "Hacked"}).status_code == 403
    assert client.post(
        "/api/v1/recordings",
        headers=viewer,
        json={"profile_id": pid, "title": "Nope", "mime_type": "audio/wav"},
    ).status_code == 403
    assert client.delete(f"/api/v1/profiles/{pid}", headers=viewer).status_code == 403


def test_job_cancellation_and_cross_user_isolation(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-owner")
    job = test_env["repo"].create_job(
        {
            "profile_id": pid,
            "job_type": "transcription",
            "status": "queued",
            "progress": 0,
            "idempotency_key": None,
            "payload": {},
            "result": None,
            "error_code": None,
            "error_message": None,
            "retry_count": 0,
            "max_retries": 3,
            "cancel_requested": False,
            "created_by": "user-owner",
        }
    )
    jid = job["job_id"]
    assert client.get(f"/api/v1/jobs/{jid}", headers=auth_headers("user-other")).status_code == 403

    cancel = client.post(f"/api/v1/jobs/{jid}/cancel", headers=auth_headers("user-owner"))
    assert cancel.status_code == 200
    assert cancel.json()["data"]["status"] == "cancelled"
