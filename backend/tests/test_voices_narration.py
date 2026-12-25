from services.bulbul_pro import split_text_for_bulbul, validate_emotion_tags
from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording


def test_interviews_adaptive_flow(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")

    cats = client.get("/api/v1/interviews/categories", headers=auth_headers("user-1"))
    assert cats.status_code == 200
    assert len(cats.json()["data"]) == 10

    start = client.post(
        "/api/v1/interviews",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "category": "childhood", "language": "hi-IN"},
    )
    assert start.status_code == 201
    iid = start.json()["data"]["interview_id"]

    nxt = client.post(
        f"/api/v1/interviews/{iid}/next-question",
        headers=auth_headers("user-1"),
        json={"latest_response": "मैं जयपुर में बड़ा हुआ।", "language": "hi-IN"},
    )
    assert nxt.status_code == 200
    assert nxt.json()["data"]["is_follow_up"] is True

    detail = client.get(f"/api/v1/interviews/{iid}", headers=auth_headers("user-1"))
    assert detail.status_code == 200
    assert len(detail.json()["data"]["messages"]) == 3  # starter + answer + follow-up

    comp = client.post(f"/api/v1/interviews/{iid}/complete", headers=auth_headers("user-1"))
    assert comp.status_code == 200
    assert comp.json()["data"]["status"] == "completed"


def test_voice_cloning_consent_lifecycle_and_secret_hiding(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=False)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=12.0)

    # Blocked without voice_cloning consent
    blocked = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": rec_id, "display_name": "Dadaji Voice"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "VOICE_CONSENT_REQUIRED"

    # Grant explicit voice_cloning consent
    assert client.post(
        f"/api/v1/profiles/{pid}/consent",
        headers=auth_headers("user-1"),
        json={"consent_type": "voice_cloning", "granted": True},
    ).status_code == 201

    created = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": rec_id, "display_name": "Dadaji Voice"},
    )
    assert created.status_code == 202
    vid = created.json()["data"]["voice_profile_id"]

    # Raw provider voice ID must NEVER leak in API response
    vp_get = client.get(f"/api/v1/voices/{vid}", headers=auth_headers("user-1"))
    assert vp_get.status_code == 200
    assert "sarvam-voice-secret-123" not in vp_get.text
    assert vp_get.json()["data"]["status"] == "ready"

    # Generate test audio & approve
    t_resp = client.post(
        f"/api/v1/voices/{vid}/test",
        headers=auth_headers("user-1"),
        json={"text": "Namaste beta", "language": "hi-IN"},
    )
    assert t_resp.status_code == 202

    approve = client.post(
        f"/api/v1/voices/{vid}/approve",
        headers=auth_headers("user-1"),
        json={"approved": True},
    )
    assert approve.status_code == 200
    assert approve.json()["data"]["approved"] is True

    # Delete revokes provider voice
    deleted = client.delete(f"/api/v1/voices/{vid}", headers=auth_headers("user-1"))
    assert deleted.status_code == 204
    assert "sarvam-voice-secret-123" in test_env["vc"].deleted_ids


def test_bulbul_narration_chunking_and_emotion_validation(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")

    # Unsupported emotion tag rejected with 400
    bad = client.post(
        "/api/v1/narration",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "text": "<invalidtag>Hello world", "language": "en-IN"},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "UNSUPPORTED_EMOTION_TAG"

    # Long narration splits cleanly <= 500 chars at sentence boundaries
    long_text = " ".join(
        [f"<happy>यह मेरे जीवन की बहुत सुंदर याद संख्या {i} है।" for i in range(25)]
    )
    assert len(long_text) > 500
    chunks = split_text_for_bulbul(long_text, max_chars=500)
    assert len(chunks) >= 2
    assert all(len(c) <= 500 for c in chunks)

    ok_resp = client.post(
        "/api/v1/narration",
        headers=auth_headers("user-1"),
        json={
            "profile_id": pid,
            "text": long_text,
            "language": "hi-IN",
            "speaker": "shubh_hi_stories_mixed",
            "style": "warm",
        },
    )
    assert ok_resp.status_code == 202
    nid = ok_resp.json()["data"]["narration_id"]

    nar = client.get(f"/api/v1/narration/{nid}", headers=auth_headers("user-1"))
    assert nar.status_code == 200
    assert nar.json()["data"]["status"] == "completed"
    assert nar.json()["data"]["is_ai_generated"] is True
    assert nar.json()["data"]["audio_available"] is True

    audio_url = client.get(f"/api/v1/narration/{nid}/audio-url", headers=auth_headers("user-1"))
    assert audio_url.status_code == 200
    assert audio_url.json()["data"]["is_ai_generated"] is True

    assert client.delete(f"/api/v1/narration/{nid}", headers=auth_headers("user-1")).status_code == 204
    assert client.get(f"/api/v1/narration/{nid}", headers=auth_headers("user-1")).status_code == 404
