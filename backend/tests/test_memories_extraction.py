from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording


def test_full_recording_transcription_extraction_timeline_and_chat_flow(test_env):
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)

    # 1. Record & upload audio
    recording_id = upload_test_recording(test_env, pid, "user-1")

    # Reject bad storage path tampering
    rec2 = client.post(
        "/api/v1/recordings",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "title": "Tamper test", "mime_type": "audio/wav"},
    ).json()["data"]["recording_id"]
    tamper = client.post(
        f"/api/v1/recordings/{rec2}/complete-upload",
        headers=auth_headers("user-1"),
        json={"storage_path": "profiles/other-user/secret.wav", "file_size_bytes": 100},
    )
    assert tamper.status_code == 400
    assert tamper.json()["error"]["code"] == "INVALID_STORAGE_PATH"

    # Playback signed URL works
    audio_url = client.get(f"/api/v1/recordings/{recording_id}/audio-url", headers=auth_headers("user-1"))
    assert audio_url.status_code == 200
    assert audio_url.json()["data"]["audio_url"].startswith("memory://download/")

    # 2. Transcribe with idempotency key
    tr_resp = client.post(
        f"/api/v1/recordings/{recording_id}/transcribe",
        headers=auth_headers("user-1", {"Idempotency-Key": "tx-idem-1"}),
        json={"mode": "verbatim", "language_code": "hi-IN"},
    )
    assert tr_resp.status_code == 202
    job_id_1 = tr_resp.json()["data"]["job_id"]

    tr_resp_dup = client.post(
        f"/api/v1/recordings/{recording_id}/transcribe",
        headers=auth_headers("user-1", {"Idempotency-Key": "tx-idem-1"}),
        json={"mode": "verbatim", "language_code": "hi-IN"},
    )
    assert tr_resp_dup.status_code == 202
    assert tr_resp_dup.json()["data"]["job_id"] == job_id_1

    transcript = client.get(f"/api/v1/recordings/{recording_id}/transcript", headers=auth_headers("user-1"))
    assert transcript.status_code == 200
    tr_data = transcript.json()["data"]
    assert "जयपुर" in tr_data["verbatim_transcript"]
    assert tr_data["cleaned_transcript"] is not None
    assert tr_data["verbatim_transcript"] != tr_data["cleaned_transcript"]

    # 3. Extract structured memories
    ext_resp = client.post(
        f"/api/v1/recordings/{recording_id}/extract-memories",
        headers=auth_headers("user-1"),
        json={"transcript_id": tr_data["transcript_id"], "extraction_version": "v1"},
    )
    assert ext_resp.status_code == 202

    mems = client.get(f"/api/v1/memories?profile_id={pid}", headers=auth_headers("user-1"))
    assert mems.status_code == 200
    assert mems.json()["meta"]["pagination"]["total"] == 1
    memory_id = mems.json()["data"][0]["memory_id"]
    assert mems.json()["data"][0]["verification_status"] == "needs_review"

    # Default search excludes unreviewed memories; include_unverified=true shows them
    default_search = client.get(
        f"/api/v1/memories/search?profile_id={pid}&q=Jaipur",
        headers=auth_headers("user-1"),
    )
    assert default_search.status_code == 200
    assert len(default_search.json()["data"]) == 0

    search_resp = client.get(
        f"/api/v1/memories/search?profile_id={pid}&q=Jaipur&include_unverified=true",
        headers=auth_headers("user-1"),
    )
    assert search_resp.status_code == 200
    assert len(search_resp.json()["data"]) == 1

    # Edit memory does NOT overwrite verbatim transcript
    patch_mem = client.patch(
        f"/api/v1/memories/{memory_id}",
        headers=auth_headers("user-1"),
        json={"title": "My first move to Jaipur"},
    )
    assert patch_mem.status_code == 200
    detail = client.get(f"/api/v1/memories/{memory_id}", headers=auth_headers("user-1")).json()["data"]
    assert detail["title"] == "My first move to Jaipur"
    assert detail["original_text"] == tr_data["verbatim_transcript"]

    # Verify memory by human reviewer
    ver = client.post(
        f"/api/v1/memories/{memory_id}/verify",
        headers=auth_headers("user-1"),
        json={"reviewed": True, "review_note": "Confirmed with Dadaji."},
    )
    assert ver.status_code == 200
    assert ver.json()["data"]["verification_status"] == "verified"

    # 4. Timeline & Entities
    tl = client.get(f"/api/v1/timeline/{pid}", headers=auth_headers("user-1"))
    assert tl.status_code == 200
    ev = tl.json()["data"]["events"][0]
    assert ev["event_date"] is None  # never invented!
    assert ev["date_certainty"] == "unknown"
    assert ev["verification_status"] == "verified"

    ents = client.get(f"/api/v1/entities/{pid}", headers=auth_headers("user-1"))
    assert ents.status_code == 200
    names = {e["name"] for e in ents.json()["data"]["entities"]}
    assert {"Ramesh", "Jaipur"}.issubset(names)

    # 5. Grounded conversation (English question over Hindi recording!)
    conv = client.post(
        f"/api/v1/chat/{pid}/conversations",
        headers=auth_headers("user-1"),
        json={"title": "About Jaipur", "response_language": "en-IN"},
    )
    assert conv.status_code == 201
    cid = conv.json()["data"]["conversation_id"]

    msg = client.post(
        f"/api/v1/chat/conversations/{cid}/messages",
        headers=auth_headers("user-1"),
        json={"message": "What happened when you moved to Jaipur?", "response_language": "en-IN"},
    )
    assert msg.status_code == 200
    ans = msg.json()["data"]
    assert ans["answer_status"] == "answered"
    assert ans["is_ai_generated"] is True
    assert len(ans["sources"]) == 1
    assert ans["sources"][0]["memory_id"] == memory_id

    # Hallucinated evidence ID must be rejected -> insufficient_evidence
    test_env["llm"].next_chat_response = {
        "answer": "I invented this story.",
        "language": "en-IN",
        "evidence_ids": ["fake-hallucinated-id"],
        "answer_status": "answered",
        "confidence": "high",
        "unknown_information": [],
    }
    hallucinated = client.post(
        f"/api/v1/chat/conversations/{cid}/messages",
        headers=auth_headers("user-1"),
        json={"message": "Tell me about Jaipur again", "response_language": "en-IN"},
    )
    assert hallucinated.status_code == 200
    assert hallucinated.json()["data"]["answer_status"] == "insufficient_evidence"
    assert hallucinated.json()["data"]["sources"] == []

    # Unrelated question: no words match, so the model reads their story and says it is not in there.
    test_env["llm"].next_chat_response = {
        "answer": "That story has not been recorded.",
        "language": "en-IN",
        "evidence_ids": [],
        "answer_status": "insufficient_evidence",
        "confidence": "low",
        "unknown_information": [],
    }
    unmatched = client.post(
        f"/api/v1/chat/conversations/{cid}/messages",
        headers=auth_headers("user-1"),
        json={"message": "zzzz qqqq mars spaceship", "response_language": "en-IN"},
    )
    assert unmatched.status_code == 200
    assert unmatched.json()["data"]["answer_status"] == "insufficient_evidence"
