from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import httpx
import pytest

from core.config import Settings
from core.errors import UpstreamProviderError
from models.enums import JobStatus, JobType
from services.storage import (
    SUPABASE_UPLOAD_URL_DEFAULT_EXPIRES_SECONDS,
    SupabaseStorageService,
    probe_audio_duration_seconds,
    verify_audio_magic_bytes,
)
from tests.conftest import auth_headers, create_profile_with_consent, make_dummy_wav, upload_test_recording
from workers.job_runner import JobRunner


def test_job_runner_recovery_cancellation_and_transient_retries(test_env):
    repo = test_env["repo"]
    settings = test_env["settings"].model_copy(update={"job_retry_base_delay_seconds": 0.0, "job_max_retries": 2})
    runner = JobRunner(repo, settings)
    runner.set_inline_mode(True)

    # Issue #25: transient httpx.TimeoutException is retried and succeeds
    attempts = {"n": 0}

    def flaky_handler(payload):
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise httpx.TimeoutException("temporary network blip")
        return {"ok": True}

    runner.register(JobType.TRANSCRIPTION, flaky_handler)
    pid = create_profile_with_consent(test_env["client"], "user-1")
    job, hit = runner.enqueue(
        profile_id=pid,
        job_type=JobType.TRANSCRIPTION,
        payload={},
        created_by="user-1",
        idempotency_key="idem-retry-1",
    )
    assert hit is False
    assert job["status"] == JobStatus.COMPLETED.value
    assert job["retry_count"] == 1
    assert attempts["n"] == 2

    # Issue #28: duplicate idempotency key returns existing job gracefully
    dup_job, dup_hit = runner.enqueue(
        profile_id=pid,
        job_type=JobType.TRANSCRIPTION,
        payload={},
        created_by="user-1",
        idempotency_key="idem-retry-1",
    )
    assert dup_hit is True
    assert dup_job["job_id"] == job["job_id"]

    # Issue #22 & #30: recover stale lease-expired processing job
    stale_exp = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    stale = repo.create_job(
        {
            "profile_id": pid,
            "job_type": JobType.TRANSCRIPTION.value,
            "status": JobStatus.PROCESSING.value,
            "progress": 10,
            "idempotency_key": None,
            "payload": {},
            "result": None,
            "error_code": None,
            "error_message": None,
            "retry_count": 0,
            "max_retries": 2,
            "cancel_requested": False,
            "lease_owner": "dead-worker",
            "lease_expires_at": stale_exp,
            "created_by": "user-1",
        }
    )
    recovered_count = runner.recover_stale_jobs()
    assert recovered_count == 1
    assert repo.get_job(stale["job_id"])["status"] == JobStatus.COMPLETED.value

    # Issue #26: cancellation requested DURING handler execution wins over COMPLETED
    def cancel_mid_run(payload):
        repo.update_job(payload["jid"], {"cancel_requested": True})
        return {"would_have_completed": True}

    runner.register(JobType.MEMORY_EXTRACTION, cancel_mid_run)
    mid_job = repo.create_job(
        {
            "profile_id": pid,
            "job_type": JobType.MEMORY_EXTRACTION.value,
            "status": JobStatus.QUEUED.value,
            "progress": 0,
            "idempotency_key": None,
            "payload": {},
            "result": None,
            "error_code": None,
            "error_message": None,
            "retry_count": 0,
            "max_retries": 1,
            "cancel_requested": False,
            "created_by": "user-1",
        }
    )
    repo.update_job(mid_job["job_id"], {"payload": {"jid": mid_job["job_id"]}})
    runner.execute_job(mid_job["job_id"])
    assert repo.get_job(mid_job["job_id"])["status"] == JobStatus.CANCELLED.value


def test_cancelling_queued_jobs_reconciles_resource_states(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)

    # Voice cloning job cancelled -> voice profile moved out of processing to revoked
    vp = repo.create_voice_profile(
        {
            "profile_id": pid,
            "source_recording_id": None,
            "display_name": "Queued Voice",
            "provider": "sarvam",
            "sarvam_voice_id": None,
            "language": "hi-IN",
            "status": "processing",
            "approved": False,
            "created_by": "user-1",
        }
    )
    v_job = repo.create_job(
        {
            "profile_id": pid,
            "job_type": JobType.VOICE_CLONING.value,
            "status": JobStatus.QUEUED.value,
            "progress": 0,
            "payload": {"voice_profile_id": vp["voice_profile_id"]},
            "retry_count": 0,
            "max_retries": 3,
            "cancel_requested": False,
            "created_by": "user-1",
        }
    )
    resp = client.post(f"/api/v1/jobs/{v_job['job_id']}/cancel", headers=auth_headers("user-1"))
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "cancelled"
    assert repo.get_voice_profile(vp["voice_profile_id"])["status"] == "revoked"

    # Profile deletion job cancelled -> profile restored to active
    repo.update_profile(pid, {"status": "deleting"})
    d_job = repo.create_job(
        {
            "profile_id": pid,
            "job_type": JobType.PROFILE_DELETION.value,
            "status": JobStatus.QUEUED.value,
            "progress": 0,
            "payload": {"profile_id": pid},
            "retry_count": 0,
            "max_retries": 3,
            "cancel_requested": False,
            "created_by": "user-1",
        }
    )
    # Directly call reconciler (since DELETE guard blocks routes on deleting profile)
    test_env["client"].app.state.container.job_runner.reconcile_cancelled(
        {**d_job, "status": "cancelled"}
    )
    assert repo.get_profile(pid)["status"] == "active"


def test_voice_and_narration_idempotency_create_no_orphans(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=4.0)

    # Issue #31: duplicate voice create with Idempotency-Key creates only 1 voice profile
    r1 = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1", {"Idempotency-Key": "vc-idem-1"}),
        json={"profile_id": pid, "recording_id": rec_id, "display_name": "Dadaji"},
    )
    r2 = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1", {"Idempotency-Key": "vc-idem-1"}),
        json={"profile_id": pid, "recording_id": rec_id, "display_name": "Dadaji"},
    )
    assert r1.status_code == 202 and r2.status_code == 202
    assert r1.json()["data"]["voice_profile_id"] == r2.json()["data"]["voice_profile_id"]
    assert len(repo.list_voice_profiles_for_profile(pid)) == 1

    # Issue #32: duplicate narration create with Idempotency-Key creates only 1 narration row
    n1 = client.post(
        "/api/v1/narration",
        headers=auth_headers("user-1", {"Idempotency-Key": "nar-idem-1"}),
        json={"profile_id": pid, "text": "<happy>Hello!", "language": "en-IN"},
    )
    n2 = client.post(
        "/api/v1/narration",
        headers=auth_headers("user-1", {"Idempotency-Key": "nar-idem-1"}),
        json={"profile_id": pid, "text": "<happy>Hello!", "language": "en-IN"},
    )
    assert n1.status_code == 202 and n2.status_code == 202
    assert n1.json()["data"]["narration_id"] == n2.json()["data"]["narration_id"]
    assert len(repo.list_narrations_for_profile(pid)) == 1


def test_storage_validation_magic_bytes_duration_and_outage(test_env):
    # Issue #35 & #36: magic bytes & server-measured WAV duration
    wav = make_dummy_wav(duration_seconds=3.5, sample_rate=8000)
    assert verify_audio_magic_bytes(wav, "audio/wav") is True
    assert verify_audio_magic_bytes(b"<html>fake executable</html>", "audio/wav") is False
    assert probe_audio_duration_seconds(wav, "audio/wav") == 3.5

    client = test_env["client"]
    storage = test_env["storage"]
    settings = test_env["settings"]
    pid = create_profile_with_consent(client, "user-1")

    rec_id = client.post(
        "/api/v1/recordings",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "title": "Fake WAV", "mime_type": "audio/wav"},
    ).json()["data"]["recording_id"]
    path = client.post(
        f"/api/v1/recordings/{rec_id}/upload-url",
        headers=auth_headers("user-1"),
        json={"mime_type": "audio/wav", "file_size_bytes": 100},
    ).json()["data"]["storage_path"]

    # Upload disguised HTML bytes with audio/wav content type -> rejected with 415
    storage.upload_bytes(settings.supabase_storage_bucket_recordings, path, b"<html>not audio at all</html>", "audio/wav")
    bad = client.post(
        f"/api/v1/recordings/{rec_id}/complete-upload",
        headers=auth_headers("user-1"),
        json={"storage_path": path, "file_size_bytes": 29},
    )
    assert bad.status_code == 415

    # Upload real 3.5s WAV while client lies claiming 999s -> server stores measured 3.5s!
    storage.upload_bytes(settings.supabase_storage_bucket_recordings, path, wav, "audio/wav")
    ok_res = client.post(
        f"/api/v1/recordings/{rec_id}/complete-upload",
        headers=auth_headers("user-1"),
        json={"storage_path": path, "file_size_bytes": len(wav), "duration_seconds": 999.0},
    )
    assert ok_res.status_code == 200
    assert test_env["repo"].get_recording(rec_id)["duration_seconds"] == 3.5

    # Issue #37 & #38: Supabase upload TTL honest value & outages raise 502 instead of None
    mock_sb = MagicMock()
    mock_sb.storage.from_.return_value.create_signed_upload_url.return_value = {"signed_url": "https://sb/up"}
    mock_sb.storage.from_.return_value.list.side_effect = RuntimeError("storage outage")
    sb_storage = SupabaseStorageService(mock_sb, Settings(app_env="test"))
    signed = sb_storage.create_signed_upload_url("original-recordings", "a/b.wav", 300)
    assert signed["expires_in"] == SUPABASE_UPLOAD_URL_DEFAULT_EXPIRES_SECONDS
    with pytest.raises(UpstreamProviderError) as exc_info:
        sb_storage.object_exists("original-recordings", "a/b.wav")
    assert exc_info.value.code == "STORAGE_CHECK_FAILED"


def test_deletion_revokes_derived_voice_and_aborts_on_storage_failure(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    storage = test_env["storage"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=4.0)

    vp_resp = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": rec_id, "display_name": "Derived Voice"},
    )
    vid = vp_resp.json()["data"]["voice_profile_id"]

    # Issue #39 & #41: storage deletion failure aborts DB row removal so retry stays possible
    with patch.object(storage, "delete_object", return_value=False):
        del_fail = client.delete(f"/api/v1/recordings/{rec_id}", headers=auth_headers("user-1"))
        assert del_fail.status_code == 202
        job = repo.get_job(del_fail.json()["data"]["job_id"])
        assert job["status"] == JobStatus.FAILED.value
        assert job["error_code"] == "DELETION_INCOMPLETE"
        assert repo.get_recording(rec_id) is not None

    # Issue #40: once storage succeeds, recording delete revokes derived voice profile too!
    del_ok = client.delete(f"/api/v1/recordings/{rec_id}", headers=auth_headers("user-1"))
    assert del_ok.status_code == 202
    assert repo.get_recording(rec_id) is None
    assert repo.get_voice_profile(vid)["status"] == "deleted"
    assert "sarvam-voice-secret-123" in test_env["vc"].deleted_ids


def test_job_lease_heartbeat_renews_and_fences_stale_worker(test_env):
    import time

    repo = test_env["repo"]
    settings = test_env["settings"].model_copy(
        update={"job_lease_seconds": 60, "job_retry_base_delay_seconds": 0.0}
    )
    pid = create_profile_with_consent(test_env["client"], "user-1")

    # 1. Heartbeat renews lease_expires_at while a slow handler runs
    initial_expires: list[str] = []
    seen_renewed: list[str] = []
    job_id_holder: list[str] = []

    def slow_handler(payload):
        jid = job_id_holder[0]
        initial_expires.append(repo.get_job(jid)["lease_expires_at"])
        time.sleep(0.18)
        seen_renewed.append(repo.get_job(jid)["lease_expires_at"])
        return {"slow": "done"}

    runner_a = JobRunner(repo, settings, worker_id="worker-A", lease_heartbeat_interval=0.05)
    runner_a.set_inline_mode(True)
    runner_a.register(JobType.TRANSCRIPTION, slow_handler)

    job = repo.create_job(
        {
            "profile_id": pid,
            "job_type": JobType.TRANSCRIPTION.value,
            "status": JobStatus.QUEUED.value,
            "progress": 0,
            "idempotency_key": None,
            "payload": {},
            "retry_count": 0,
            "max_retries": 1,
            "cancel_requested": False,
            "created_by": "user-1",
        }
    )
    job_id_holder.append(job["job_id"])
    runner_a.execute_job(job["job_id"])
    assert repo.get_job(job["job_id"])["status"] == JobStatus.COMPLETED.value
    assert seen_renewed[0] > initial_expires[0]

    # 2. Even when the SAME worker_id reclaims the job, the fresh lease_token blocks the stale execution
    stolen_job = repo.create_job(
        {
            "profile_id": pid,
            "job_type": JobType.TRANSCRIPTION.value,
            "status": JobStatus.QUEUED.value,
            "progress": 0,
            "idempotency_key": None,
            "payload": {},
            "retry_count": 0,
            "max_retries": 1,
            "cancel_requested": False,
            "created_by": "user-1",
        }
    )
    sjid = stolen_job["job_id"]
    tokens_seen: dict[str, str] = {}

    def handler_loses_lease_same_worker(payload):
        old_token = repo.get_job(sjid)["lease_token"]
        tokens_seen["old"] = old_token
        # Simulate lease expiring and the SAME worker_id reclaiming the job
        expired_iso = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        repo.update_job(sjid, {"lease_expires_at": expired_iso})
        reclaimed = repo.claim_job(sjid, worker_id="worker-A", lease_seconds=300)
        assert reclaimed is not None
        assert reclaimed["lease_owner"] == "worker-A"
        assert reclaimed["lease_token"] != old_token
        tokens_seen["new"] = reclaimed["lease_token"]
        return {"stale_result": "must_not_overwrite"}

    runner_stale = JobRunner(repo, settings, worker_id="worker-A", lease_heartbeat_interval=10.0)
    runner_stale.register(JobType.TRANSCRIPTION, handler_loses_lease_same_worker)
    runner_stale.execute_job(sjid)

    after = repo.get_job(sjid)
    assert after["status"] == JobStatus.PROCESSING.value
    assert after["lease_owner"] == "worker-A"
    assert after["lease_token"] == tokens_seen["new"]
    assert after.get("result") is None

    # Old token CANNOT update or renew even though worker_id is identical
    assert repo.update_job_if_lease_owner(sjid, tokens_seen["old"], {"status": "failed"}) is None
    assert repo.get_job(sjid)["status"] == JobStatus.PROCESSING.value
    assert repo.renew_job_lease(sjid, tokens_seen["old"], 60) is False
    assert repo.renew_job_lease(sjid, tokens_seen["new"], 60) is True


def test_lease_heartbeat_marks_lost_when_renewal_errors_exceed_expiry(test_env):
    import time

    from workers.job_runner import _LeaseHeartbeat

    repo = test_env["repo"]
    with patch.object(repo, "renew_job_lease", side_effect=RuntimeError("db down")):
        hb = _LeaseHeartbeat(
            repo=repo,
            job_id="job-outage-1",
            lease_token="tok-1",
            lease_seconds=0.12,
            interval_seconds=0.04,
        )
        hb.start()
        assert hb.lease_lost.wait(timeout=1.0) is True
        hb.stop()

    # Also verify idempotent voice cloning handler skips duplicate provider call
    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=4.0)
    vp = client.post(
        "/api/v1/voices/create",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "recording_id": rec_id, "display_name": "Idem Voice"},
    ).json()["data"]
    with patch.object(test_env["vc"], "create_voice") as mock_create:
        runner = client.app.state.container.job_runner
        runner._handlers[JobType.VOICE_CLONING.value](
            {"voice_profile_id": vp["voice_profile_id"], "recording_id": rec_id}
        )
        mock_create.assert_not_called()

    # And narration handler skips duplicate synthesis when already completed
    nar = client.post(
        "/api/v1/narration",
        headers=auth_headers("user-1"),
        json={"profile_id": pid, "text": "<happy>Hello!", "language": "en-IN"},
    ).json()["data"]
    with patch.object(test_env["bulbul"], "synthesize") as mock_synth:
        runner = client.app.state.container.job_runner
        runner._handlers[JobType.NARRATION.value]({"narration_id": nar["narration_id"]})
        mock_synth.assert_not_called()


def test_in_flight_voice_and_narration_operations_are_exclusively_claimed_and_fenced(test_env):
    from core.errors import ConflictError

    client = test_env["client"]
    repo = test_env["repo"]
    runner = client.app.state.container.job_runner
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=4.0)

    # 1. Voice cloning: while op-A holds operation_id, a second concurrent worker CANNOT call create_voice
    vp = repo.create_voice_profile(
        {
            "profile_id": pid,
            "source_recording_id": rec_id,
            "display_name": "InFlight Voice",
            "provider": "sarvam",
            "sarvam_voice_id": None,
            "language": "hi-IN",
            "status": "processing",
            "approved": False,
            "created_by": "user-1",
        }
    )
    vid = vp["voice_profile_id"]
    claimed_vp = repo.claim_voice_profile_operation(vid, "op-A")
    assert claimed_vp is not None
    assert repo.claim_voice_profile_operation(vid, "op-B") is None
    assert repo.update_voice_profile_if_operation(vid, "op-B", {"status": "ready"}) is None

    with patch.object(test_env["vc"], "create_voice") as mock_create:
        with pytest.raises(ConflictError) as exc_v:
            runner._handlers[JobType.VOICE_CLONING.value](
                {"voice_profile_id": vid, "recording_id": rec_id}
            )
        assert exc_v.value.code == "VOICE_OPERATION_IN_PROGRESS"
        mock_create.assert_not_called()

    # 2. Narration: while op-1 holds operation_id, a second concurrent worker CANNOT call synthesize
    nar = repo.create_narration(
        {
            "profile_id": pid,
            "memory_id": None,
            "voice_profile_id": None,
            "text": "<happy>Test",
            "segments_metadata": [],
            "language": "en-IN",
            "speaker": "shubh_hi_stories_mixed",
            "speaker_type": "preset",
            "style": "warm",
            "storage_path": None,
            "duration_seconds": None,
            "status": "queued",
            "is_ai_generated": True,
            "provider_metadata": {},
            "error_message": None,
            "created_by": "user-1",
        }
    )
    nid = nar["narration_id"]
    assert repo.claim_narration_operation(nid, "op-1") is not None
    assert repo.claim_narration_operation(nid, "op-2") is None
    assert repo.update_narration_if_operation(nid, "op-2", {"status": "completed"}) is None

    with patch.object(test_env["bulbul"], "synthesize") as mock_synth:
        with pytest.raises(ConflictError) as exc_n:
            runner._handlers[JobType.NARRATION.value]({"narration_id": nid})
        assert exc_n.value.code == "NARRATION_OPERATION_IN_PROGRESS"
        mock_synth.assert_not_called()


def test_expired_resource_operations_reclaim_reconcile_and_reuse_stable_key(test_env):
    client = test_env["client"]
    repo = test_env["repo"]
    storage = test_env["storage"]
    settings = test_env["settings"]
    runner = client.app.state.container.job_runner
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    rec_id = upload_test_recording(test_env, pid, "user-1", recording_type="voice_sample", duration=4.0)
    expired_iso = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()

    # 1. Expired voice operation reclaims, reconciles existing remote voice, and fences old op-A
    vp = repo.create_voice_profile(
        {
            "profile_id": pid,
            "source_recording_id": rec_id,
            "display_name": "Recovered Voice",
            "provider": "sarvam",
            "sarvam_voice_id": None,
            "language": "hi-IN",
            "status": "processing",
            "approved": False,
            "provider_idempotency_key": "voice-create:stable-1",
            "operation_id": "op-stale-voice",
            "operation_expires_at": expired_iso,
            "created_by": "user-1",
        }
    )
    vid = vp["voice_profile_id"]
    with patch.object(
        test_env["vc"], "find_voice_by_name", create=True, return_value="reconciled-voice-id"
    ) as mock_find, patch.object(test_env["vc"], "create_voice") as mock_create:
        res_v = runner._handlers[JobType.VOICE_CLONING.value](
            {"voice_profile_id": vid, "recording_id": rec_id}
        )
        assert res_v["status"] == "ready"
        mock_find.assert_called_once()
        mock_create.assert_not_called()

    saved_vp = repo.get_voice_profile(vid)
    assert saved_vp["sarvam_voice_id"] == "reconciled-voice-id"
    assert saved_vp["provider_idempotency_key"] == "voice-create:stable-1"
    assert repo.update_voice_profile_if_operation(vid, "op-stale-voice", {"status": "failed"}) is None

    # 2. Expired voice operation when remote lookup returns None reuses the SAME stable idempotency key
    vp2 = repo.create_voice_profile(
        {
            "profile_id": pid,
            "source_recording_id": rec_id,
            "display_name": "Retry Voice",
            "provider": "sarvam",
            "sarvam_voice_id": None,
            "language": "hi-IN",
            "status": "processing",
            "approved": False,
            "provider_idempotency_key": "voice-create:stable-2",
            "operation_id": "op-stale-2",
            "operation_expires_at": expired_iso,
            "created_by": "user-1",
        }
    )
    from services.voice_cloning import VoiceCreateResult

    with patch.object(test_env["vc"], "find_voice_by_name", create=True, return_value=None), patch.object(
        test_env["vc"], "create_voice", return_value=VoiceCreateResult(voice_id="new-v-2")
    ) as mock_create2:
        runner._handlers[JobType.VOICE_CLONING.value](
            {"voice_profile_id": vp2["voice_profile_id"], "recording_id": rec_id}
        )
        assert mock_create2.call_args.kwargs["idempotency_key"] == "voice-create:stable-2"

    # 3. Expired narration operation reconciles already-uploaded audio without calling Bulbul again
    nar = repo.create_narration(
        {
            "profile_id": pid,
            "memory_id": None,
            "voice_profile_id": None,
            "text": "<happy>Recovered",
            "segments_metadata": [],
            "language": "en-IN",
            "speaker": "shubh_hi_stories_mixed",
            "speaker_type": "preset",
            "style": "warm",
            "storage_path": None,
            "duration_seconds": None,
            "status": "processing",
            "is_ai_generated": True,
            "provider_metadata": {},
            "provider_idempotency_key": "narration:stable-1",
            "operation_id": "op-stale-nar",
            "operation_expires_at": expired_iso,
            "error_message": None,
            "created_by": "user-1",
        }
    )
    nid = nar["narration_id"]
    path = f"profiles/{pid}/narrations/{nid}.wav"
    storage.upload_bytes(settings.supabase_storage_bucket_audio, path, make_dummy_wav(), "audio/wav")

    with patch.object(test_env["bulbul"], "synthesize") as mock_synth:
        res_n = runner._handlers[JobType.NARRATION.value]({"narration_id": nid})
        assert res_n["status"] == "completed"
        assert res_n.get("reconciled") is True
        mock_synth.assert_not_called()

    assert repo.get_narration(nid)["status"] == "completed"
    assert repo.update_narration_if_operation(nid, "op-stale-nar", {"status": "failed"}) is None
