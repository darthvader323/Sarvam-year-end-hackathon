from unittest.mock import patch

import pytest

from schemas.common import ExtractedPersonSchema, ExtractedPlaceSchema, TimePeriodSchema
from services.memory_extraction import verify_source_evidence
from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording


def test_evidence_verification_drops_fabricated_excerpts_and_timestamps():
    verbatim = "पहले मैं स्कूल जाता था। फिर मैं कॉलेज के लिए दिल्ली गया।"
    segments = [
        {"segment_id": "s1", "start_seconds": 0.0, "end_seconds": 4.0, "text": "पहले मैं स्कूल जाता था।"},
        {"segment_id": "s2", "start_seconds": 4.0, "end_seconds": 9.5, "text": "फिर मैं कॉलेज के लिए दिल्ली गया।"},
    ]
    verified, matched = verify_source_evidence(
        raw_evidence=[
            # Fabricated excerpt & fake timestamps -> dropped!
            {"excerpt": "मैं मुंबई में रहता था", "start_seconds": 99.0, "end_seconds": 120.0},
            # Real excerpt with wrong LLM timestamps -> timestamps overridden with real segment s2!
            {"excerpt": "कॉलेज के लिए दिल्ली गया", "start_seconds": 55.0, "end_seconds": 77.0},
        ],
        quotes=[],
        verbatim_transcript=verbatim,
        segments=segments,
        transcript_id="tx-1",
    )
    assert len(verified) == 1
    assert verified[0]["excerpt"] == "कॉलेज के लिए दिल्ली गया"
    assert verified[0]["start_seconds"] == 4.0
    assert verified[0]["end_seconds"] == 9.5
    assert [s["segment_id"] for s in matched] == ["s2"]

    # When LLM omits evidence and quotes do not match, NO blind segment-0 fallback is attached
    empty_verified, empty_matched = verify_source_evidence(
        raw_evidence=[],
        quotes=["completely fabricated quote"],
        verbatim_transcript=verbatim,
        segments=segments,
        transcript_id="tx-1",
    )
    assert empty_verified == []
    assert empty_matched == []


def test_unverified_quotes_discarded_and_summary_chunk_has_no_timestamps(test_env):
    import json

    from services.memory_extraction import build_chunks_for_memory, verify_quotes
    from services.sarvam_llm import LLMCompletionResult

    verbatim = "बचपन में हम आम तोड़ते थे। दादी हमें कहानियाँ सुनाती थीं।"
    verified_q, dropped_q = verify_quotes(
        [
            "बचपन में हम आम तोड़ते थे।",
            "मैंने ताजमहल बनाया था।",  # fabricated
        ],
        verbatim,
    )
    assert verified_q == ["बचपन में हम आम तोड़ते थे।"]
    assert dropped_q == ["मैंने ताजमहल बनाया था।"]

    # End-to-end persistence check via API
    client = test_env["client"]
    repo = test_env["repo"]
    pid = create_profile_with_consent(client, "user-1")
    rec_id = upload_test_recording(test_env, pid, "user-1")
    tr = repo.create_transcript(
        {
            "recording_id": rec_id,
            "profile_id": pid,
            "language": "hi-IN",
            "mode": "verbatim",
            "verbatim_transcript": verbatim,
            "cleaned_transcript": None,
            "segments": [
                {"segment_id": "s1", "start_seconds": 0.0, "end_seconds": 5.0, "text": "बचपन में हम आम तोड़ते थे।"},
                {"segment_id": "s2", "start_seconds": 5.0, "end_seconds": 10.0, "text": "दादी हमें कहानियाँ सुनाती थीं।"},
            ],
            "provider_metadata": {},
            "status": "completed",
        }
    )
    payload = {
        "memories": [
            {
                "title": "Childhood with Dadi",
                "summary": "Picked mangoes and listened to Dadi's stories.",
                "category": "childhood",
                "language": "hi-IN",
                "quotes": [
                    "बचपन में हम आम तोड़ते थे।",
                    "मैंने ताजमहल बनाया था।",
                ],
                "source_evidence": [
                    {"excerpt": "बचपन में हम आम तोड़ते थे।"},
                    {"excerpt": "दादी हमें कहानियाँ सुनाती थीं।"},
                ],
            }
        ]
    }
    with patch.object(
        test_env["llm"],
        "complete_json",
        return_value=(payload, LLMCompletionResult(content=json.dumps(payload), model="sarvam-105b")),
    ):
        resp = client.post(
            f"/api/v1/recordings/{rec_id}/extract-memories",
            headers=auth_headers("user-1"),
            json={"transcript_id": tr["transcript_id"]},
        )
        assert resp.status_code == 202

    mems = client.get(f"/api/v1/memories?profile_id={pid}", headers=auth_headers("user-1")).json()["data"]
    detail = client.get(f"/api/v1/memories/{mems[0]['memory_id']}", headers=auth_headers("user-1")).json()["data"]
    assert detail["quotes"] == ["बचपन में हम आम तोड़ते थे।"]
    assert any("unverified quote(s) discarded" in u for u in detail["uncertainties"])

    chunks = build_chunks_for_memory(detail)
    summary_chunk = next(c for c in chunks if "Picked mangoes" in c["text"])
    evidence_chunk_1 = next(c for c in chunks if "आम तोड़ते" in c["text"])
    assert summary_chunk["start_seconds"] is None
    assert summary_chunk["end_seconds"] is None
    assert evidence_chunk_1["start_seconds"] == 0.0
    assert evidence_chunk_1["end_seconds"] == 5.0


def test_entity_and_time_period_certainty_normalization():
    assert ExtractedPersonSchema(name="Ramesh", certainty="EXACT").certainty == "explicit"
    assert ExtractedPersonSchema(name="Ramesh", certainty="garbage_value").certainty == "unknown"
    assert ExtractedPlaceSchema(name="Jaipur", certainty="roughly").certainty == "approximate"
    assert TimePeriodSchema(label="1980s", certainty="unclear").certainty == "unknown"
    assert TimePeriodSchema(label="1980", certainty="confirmed").certainty == "confirmed"


def test_multi_memory_chunks_are_scoped_and_edited_memories_reindex(test_env):
    import json

    from services.sarvam_llm import LLMCompletionResult

    client = test_env["client"]
    repo = test_env["repo"]
    pid = create_profile_with_consent(client, "user-1")
    rec_id = upload_test_recording(test_env, pid, "user-1")

    tr = repo.create_transcript(
        {
            "recording_id": rec_id,
            "profile_id": pid,
            "language": "hi-IN",
            "mode": "verbatim",
            "verbatim_transcript": "बचपन में हम आम तोड़ते थे। बाद में मैंने बैंक में नौकरी की।",
            "cleaned_transcript": None,
            "segments": [
                {"segment_id": "s1", "start_seconds": 0.0, "end_seconds": 5.0, "text": "बचपन में हम आम तोड़ते थे।"},
                {"segment_id": "s2", "start_seconds": 5.0, "end_seconds": 10.0, "text": "बाद में मैंने बैंक में नौकरी की।"},
            ],
            "provider_metadata": {},
            "status": "completed",
        }
    )

    multi_payload = {
        "memories": [
            {
                "title": "Mango orchards",
                "summary": "Picked mangoes in childhood.",
                "category": "childhood",
                "language": "hi-IN",
                "source_evidence": [{"excerpt": "बचपन में हम आम तोड़ते थे।"}],
            },
            {
                "title": "Bank career",
                "summary": "Later worked at a bank.",
                "category": "career",
                "language": "hi-IN",
                "source_evidence": [{"excerpt": "बाद में मैंने बैंक में नौकरी की।"}],
            },
        ]
    }
    with patch.object(
        test_env["llm"],
        "complete_json",
        return_value=(multi_payload, LLMCompletionResult(content=json.dumps(multi_payload), model="sarvam-105b")),
    ):
        resp = client.post(
            f"/api/v1/recordings/{rec_id}/extract-memories",
            headers=auth_headers("user-1"),
            json={"transcript_id": tr["transcript_id"], "extraction_version": "v1"},
        )
        assert resp.status_code == 202
        # Retry same (transcript_id, extraction_version) must NOT create duplicates!
        resp2 = client.post(
            f"/api/v1/recordings/{rec_id}/extract-memories",
            headers=auth_headers("user-1"),
            json={"transcript_id": tr["transcript_id"], "extraction_version": "v1"},
        )
        assert resp2.status_code == 202

    mems = client.get(f"/api/v1/memories?profile_id={pid}", headers=auth_headers("user-1")).json()["data"]
    assert len(mems) == 2

    mango = next(m for m in mems if m["title"] == "Mango orchards")
    bank = next(m for m in mems if m["title"] == "Bank career")
    mango_chunks = [c["text"] for c in repo.memory_chunks if c["memory_id"] == mango["memory_id"]]
    bank_chunks = [c["text"] for c in repo.memory_chunks if c["memory_id"] == bank["memory_id"]]
    # Issue #1: chunks strictly scoped to each memory's own verified evidence!
    assert all("बैंक" not in t for t in mango_chunks)
    assert all("आम" not in t for t in bank_chunks)

    # Issue #4: unreviewed memory excluded from verified-only chat
    conv = client.post(
        f"/api/v1/chat/{pid}/conversations",
        headers=auth_headers("user-1"),
        json={"title": "Test", "response_language": "en-IN"},
    ).json()["data"]["conversation_id"]
    unverified_chat = client.post(
        f"/api/v1/chat/conversations/{conv}/messages",
        headers=auth_headers("user-1"),
        json={"message": "Mango orchards", "response_language": "en-IN"},
    )
    assert unverified_chat.json()["data"]["answer_status"] == "insufficient_evidence"

    # Issue #5: editing title/summary reindexes memory_chunks
    client.post(
        f"/api/v1/memories/{mango['memory_id']}/verify",
        headers=auth_headers("user-1"),
        json={"reviewed": True},
    )
    client.patch(
        f"/api/v1/memories/{mango['memory_id']}",
        headers=auth_headers("user-1"),
        json={"title": "Summer Guava Harvest", "summary": "Picked guavas in childhood."},
    )
    assert len(client.get(f"/api/v1/memories/search?profile_id={pid}&q=Guava", headers=auth_headers("user-1")).json()["data"]) == 1
    assert len(client.get(f"/api/v1/memories/search?profile_id={pid}&q=Mango", headers=auth_headers("user-1")).json()["data"]) == 0


def test_extraction_rolls_back_on_partial_failure(test_env):
    import json

    from services.sarvam_llm import LLMCompletionResult

    repo = test_env["repo"]
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    rec_id = upload_test_recording(test_env, pid, "user-1")
    tr = repo.create_transcript(
        {
            "recording_id": rec_id,
            "profile_id": pid,
            "language": "hi-IN",
            "mode": "verbatim",
            "verbatim_transcript": "एक याद।",
            "cleaned_transcript": None,
            "segments": [],
            "provider_metadata": {},
            "status": "completed",
        }
    )
    payload = {"memories": [{"title": "Will fail", "summary": "Rollback test", "language": "hi-IN"}]}
    with patch.object(
        test_env["llm"],
        "complete_json",
        return_value=(payload, LLMCompletionResult(content=json.dumps(payload), model="sarvam-105b")),
    ), patch.object(repo, "create_event", side_effect=RuntimeError("db boom")):
        client.post(
            f"/api/v1/recordings/{rec_id}/extract-memories",
            headers=auth_headers("user-1"),
            json={"transcript_id": tr["transcript_id"]},
        )
    # No orphaned memory or chunk should remain after rollback
    assert repo.count_profile_memories(pid) == 0
    assert repo.memory_chunks == []


def test_voice_validation_approval_revocation_and_deletion_failure(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)

    # Issue #14: reject non-voice_sample recording
    story_rec = upload_test_recording(test_env, pid, "user-1", recording_type="story", duration=12.0)
    bad_type = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": story_rec, "display_name": "Wrong Type"},
    )
    assert bad_type.status_code == 400
    assert bad_type.json()["error"]["code"] == "INVALID_VOICE_SAMPLE_TYPE"

    # Issue #13: reject voice sample missing duration_seconds
    no_dur_rec = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=12.0)
    repo.update_recording(no_dur_rec, {"duration_seconds": None})
    bad_dur = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": no_dur_rec, "display_name": "No Dur"},
    )
    assert bad_dur.status_code == 400
    assert bad_dur.json()["error"]["code"] == "INVALID_VOICE_SAMPLE_DURATION"

    # Issue #16: cannot approve a processing voice profile
    proc_vp = repo.create_voice_profile(
        {
            "profile_id": pid,
            "source_recording_id": None,
            "display_name": "Still Processing",
            "provider": "sarvam",
            "sarvam_voice_id": None,
            "language": "hi-IN",
            "status": "processing",
            "approved": False,
            "approved_by": None,
            "approved_at": None,
            "revoked_at": None,
            "provider_deleted_at": None,
            "provider_deletion_status": None,
            "test_audio_storage_path": None,
            "error_message": None,
            "created_by": "user-1",
        }
    )
    assert client.post(
        f"/api/v1/voices/{proc_vp['voice_profile_id']}/approve",
        headers=auth_headers("user-1"),
        json={"approved": True},
    ).status_code == 409

    # Create real READY voice profile + test audio
    good_rec = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=12.0)
    created = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": good_rec, "display_name": "Dadaji Voice"},
    )
    vid = created.json()["data"]["voice_profile_id"]
    client.post(
        f"/api/v1/voices/{vid}/test",
        headers=auth_headers("user-1"),
        json={"text": "Hello beta", "language": "en-IN"},
    )

    # Issue #15: READY (unapproved) voice MUST be rejected for narration
    unapproved_nar = client.post(
        "/api/v1/narration",
        headers=auth_headers("user-1"),
        json={
            "profile_id": pid,
            "text": "Hello world",
            "language": "en-IN",
            "speaker_type": "cloned",
            "voice_profile_id": vid,
        },
    )
    assert unapproved_nar.status_code == 409
    assert unapproved_nar.json()["error"]["code"] == "VOICE_PROFILE_NOT_APPROVED"

    # Issue #10 & #12: consent revocation calls provider deletion; if provider fails, voice_id is retained for retry
    with patch.object(test_env["vc"], "delete_voice", return_value="provider_delete_error"):
        rev = client.delete(f"/api/v1/profiles/{pid}/consent/voice_cloning", headers=auth_headers("user-1"))
        assert rev.status_code == 204

    raw_vp = repo.get_voice_profile(vid)
    assert raw_vp["status"] == "deleted"
    assert raw_vp["provider_deletion_status"] == "provider_delete_error"
    assert raw_vp["sarvam_voice_id"] == "sarvam-voice-secret-123"  # kept for retry!
    assert raw_vp["test_audio_storage_path"] is None

    # Issue #11: revoked/deleted profile never exposes test_audio_url
    vp_get = client.get(f"/api/v1/voices/{vid}", headers=auth_headers("user-1"))
    assert vp_get.status_code == 200
    assert vp_get.json()["data"]["test_audio_url"] is None


def test_voice_cloning_consent_race_window_revokes_created_voice(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=12.0)

    def create_and_revoke(*args, **kwargs):
        # Simulate user revoking consent while Sarvam API call is in flight
        repo.record_consent(
            {
                "profile_id": pid,
                "consent_type": "voice_cloning",
                "granted": False,
                "granted_by": "user-1",
            }
        )
        from services.voice_cloning import VoiceCreateResult

        return VoiceCreateResult(voice_id="race-voice-999", request_id="r-1")

    with patch.object(test_env["vc"], "create_voice", side_effect=create_and_revoke):
        resp = client.post(
            "/api/v1/voices/create",
            headers=auth_headers("user-1"),
            json={"profile_id": pid, "recording_id": rec_id, "display_name": "Race Voice"},
        )
    vid = resp.json()["data"]["voice_profile_id"]
    vp = repo.get_voice_profile(vid)
    assert vp["status"] == "revoked"
    assert vp["sarvam_voice_id"] is None
    assert "race-voice-999" in test_env["vc"].deleted_ids


def test_interview_cross_profile_recording_consent_and_deleting_profile_guard(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    pid_a = create_profile_with_consent(client, "user-1")
    pid_b = create_profile_with_consent(client, "user-2")
    rec_b = upload_test_recording(test_env, pid_b, "user-2")

    iid = client.post(
        "/api/v1/interviews",
        headers=auth_headers("user-1"),
        json={"profile_id": pid_a, "category": "childhood", "language": "hi-IN"},
    ).json()["data"]["interview_id"]

    # Issue #18: cross-profile recording_id rejected
    cross = client.post(
        f"/api/v1/interviews/{iid}/next-question",
        headers=auth_headers("user-1"),
        json={"latest_response": "My answer", "language": "en-IN", "recording_id": rec_b},
    )
    assert cross.status_code == 400
    assert cross.json()["error"]["code"] == "INVALID_RECORDING"

    # Issue #19: revoking story_storage blocks further interview answers
    assert client.delete(f"/api/v1/profiles/{pid_a}/consent/story_storage", headers=auth_headers("user-1")).status_code == 204
    revoked_ans = client.post(
        f"/api/v1/interviews/{iid}/next-question",
        headers=auth_headers("user-1"),
        json={"latest_response": "Should be blocked", "language": "en-IN"},
    )
    assert revoked_ans.status_code == 403
    assert revoked_ans.json()["error"]["code"] == "STORY_CONSENT_REQUIRED"

    # Issue #20: profile marked deleting immediately rejects new operations
    repo.update_profile(pid_b, {"status": "deleting"})
    blocked_rec = client.post(
        "/api/v1/recordings",
        headers=auth_headers("user-2"),
        json={"profile_id": pid_b, "title": "After delete started", "mime_type": "audio/wav"},
    )
    assert blocked_rec.status_code == 409
    assert blocked_rec.json()["error"]["code"] == "PROFILE_DELETING"
