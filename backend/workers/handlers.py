from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from core.cache import TTLCache, profile_stats_key, timeline_prefix
from core.config import Settings
from core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from models.enums import (
    ConsentType,
    JobType,
    NarrationStatus,
    RecordingStatus,
    SpeakerType,
    VoiceProfileStatus,
)
from prompts.transcript_clean import TRANSCRIPT_CLEAN_SYSTEM_PROMPT
from repositories.base import DataRepository
from services.bulbul_pro import BulbulProService
from services.deletion import DeletionService
from services.document_ai import DocumentAIService
from services.documents import MAX_TEXT, is_document
from services.redaction import hide_numbers
from services.memory_extraction import MemoryExtractionService
from services.saaras import SaarasService
from services.sarvam_llm import SarvamLLMService
from services.storage import StorageService, extension_for_mime
from services.voice_cloning import VoiceCloningService
from workers.job_runner import JobRunner


def register_job_handlers(
    *,
    runner: JobRunner,
    repo: DataRepository,
    storage: StorageService,
    saaras: SaarasService,
    document_ai: DocumentAIService,
    llm: SarvamLLMService,
    extraction: MemoryExtractionService,
    voice_cloning: VoiceCloningService,
    bulbul: BulbulProService,
    deletion: DeletionService,
    settings: Settings,
    cache: TTLCache,
) -> None:
    def story_changed(profile_id: str) -> None:
        """Memories were added or removed: the cached Life Graph and counts are out of date."""
        cache.delete(profile_stats_key(profile_id))
        cache.invalidate_prefix(timeline_prefix(profile_id))

    def handle_transcription(payload: dict[str, Any]) -> dict[str, Any]:
        recording_id = payload["recording_id"]
        recording = repo.get_recording(recording_id)
        if not recording:
            raise NotFoundError("RECORDING_NOT_FOUND", "Recording could not be found.")
        if not repo.has_active_consent(recording["profile_id"], ConsentType.STORY_STORAGE.value):
            raise ForbiddenError(
                "Story storage consent has been revoked.",
                code="STORY_CONSENT_REQUIRED",
            )

        repo.update_recording(recording_id, {"status": RecordingStatus.TRANSCRIBING.value})
        try:
            audio_bytes = storage.download_bytes(
                settings.supabase_storage_bucket_recordings,
                recording["storage_path"],
            )
            ext = extension_for_mime(recording.get("mime_type") or "audio/webm")
            res = saaras.transcribe(
                audio_bytes,
                filename=f"{recording_id}.{ext}",
                mime_type=recording.get("mime_type") or "audio/webm",
                mode=payload.get("mode", "transcribe"),
                language_code=payload.get("language_code", "unknown"),
                keyterms=payload.get("keyterms") or None,
            )

            cleaned_text: str | None = None
            if payload.get("clean_transcript", True) and res.verbatim_transcript:
                try:
                    clean_res = llm.complete(
                        system_prompt=TRANSCRIPT_CLEAN_SYSTEM_PROMPT,
                        user_prompt=res.verbatim_transcript,
                        temperature=0.0,
                        max_tokens=1500,
                    )
                    cleaned_text = clean_res.content.strip() or None
                except Exception:
                    cleaned_text = None

            transcript = repo.create_transcript(
                {
                    "recording_id": recording_id,
                    "profile_id": recording["profile_id"],
                    "language": res.language,
                    "mode": res.mode,
                    "verbatim_transcript": res.verbatim_transcript,
                    "cleaned_transcript": cleaned_text,
                    "segments": res.segments,
                    "provider_metadata": {
                        "provider": "sarvam",
                        "model": res.model,
                        "request_id": res.request_id,
                        "warnings": res.warnings,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    },
                    "status": "completed",
                }
            )
            repo.update_recording(recording_id, {"status": RecordingStatus.TRANSCRIBED.value})
            return {
                "recording_id": recording_id,
                "transcript_id": transcript["transcript_id"],
                "language": res.language,
            }
        except Exception:
            repo.update_recording(recording_id, {"status": RecordingStatus.FAILED.value})
            raise

    def handle_document_reading(payload: dict[str, Any]) -> dict[str, Any]:
        recording_id = payload["recording_id"]
        source = repo.get_recording(recording_id)
        if not source or not is_document(source):
            raise NotFoundError("DOCUMENT_NOT_FOUND", "Document could not be found.")
        if not repo.has_active_consent(source["profile_id"], ConsentType.STORY_STORAGE.value):
            raise ForbiddenError("Story storage consent has been revoked.", code="STORY_CONSENT_REQUIRED")

        repo.update_recording(recording_id, {"status": RecordingStatus.TRANSCRIBING.value})
        try:
            meta = source.get("document_meta") or {}
            extension = source["storage_path"].rsplit(".", 1)[-1]
            result = document_ai.read(
                storage.download_bytes(settings.supabase_storage_bucket_recordings, source["storage_path"]),
                filename=f"document.{extension}",
                mime_type=source["mime_type"],
                language=source.get("language_hint") or "hi-IN",
                content_type=meta.get("writing") or "mixed",
                request_key=f"doc-{recording_id}-{payload.get('attempt', 1)}",
            )
            text, hidden = hide_numbers(result.text.strip())
            if not text:
                raise BadRequestError("DOCUMENT_HAS_NO_TEXT", "No writing was found in this file.")
            transcript = repo.create_transcript(
                {
                    "recording_id": recording_id,
                    "profile_id": source["profile_id"],
                    "language": source.get("language_hint") or "hi-IN",
                    "mode": "document",
                    "verbatim_transcript": text[:MAX_TEXT],
                    "cleaned_transcript": None,
                    "segments": [],
                    "provider_metadata": {"provider": "sarvam", "service": "document-ai"},
                    "status": "completed",
                }
            )
            repo.update_recording(recording_id, {
                "status": RecordingStatus.TRANSCRIBED.value,
                "document_meta": {**meta, "pages": result.pages, "partial": result.partial or len(text) > MAX_TEXT, "hidden_numbers": hidden},
            })
            return {"recording_id": recording_id, "transcript_id": transcript["transcript_id"]}
        except Exception:
            repo.update_recording(recording_id, {"status": RecordingStatus.FAILED.value})
            raise

    def handle_memory_extraction(payload: dict[str, Any]) -> dict[str, Any]:
        recording_id = payload["recording_id"]
        transcript_id = payload.get("transcript_id")
        recording = repo.get_recording(recording_id)
        if not recording:
            raise NotFoundError("RECORDING_NOT_FOUND", "Recording could not be found.")
        if not repo.has_active_consent(recording["profile_id"], ConsentType.STORY_STORAGE.value):
            raise ForbiddenError(
                "Story storage consent has been revoked.",
                code="STORY_CONSENT_REQUIRED",
            )

        transcript = (
            repo.get_transcript(transcript_id)
            if transcript_id
            else repo.get_latest_transcript_for_recording(recording_id)
        )
        if not transcript or transcript["recording_id"] != recording_id:
            raise NotFoundError("TRANSCRIPT_NOT_FOUND", "Transcript not found for this recording.")

        repo.update_recording(recording_id, {"status": RecordingStatus.EXTRACTING.value})
        try:
            memories = extraction.extract_and_persist(
                recording=recording,
                transcript=transcript,
                extraction_version=payload.get("extraction_version", "v1"),
            )
            repo.update_recording(recording_id, {"status": RecordingStatus.PROCESSED.value})
            story_changed(recording["profile_id"])
            return {
                "recording_id": recording_id,
                "transcript_id": transcript["transcript_id"],
                "memory_ids": [m["memory_id"] for m in memories],
                "memory_count": len(memories),
            }
        except Exception:
            repo.update_recording(recording_id, {"status": RecordingStatus.FAILED.value})
            raise

    def handle_voice_cloning(payload: dict[str, Any]) -> dict[str, Any]:
        vid = payload["voice_profile_id"]
        vp = repo.get_voice_profile(vid)
        if not vp:
            raise NotFoundError("VOICE_PROFILE_NOT_FOUND", "Voice profile not found.")
        # Idempotent guard: if an earlier attempt already created this voice profile, reuse it
        if vp.get("sarvam_voice_id") and vp.get("status") in (
            VoiceProfileStatus.READY.value,
            VoiceProfileStatus.APPROVED.value,
        ):
            return {"voice_profile_id": vid, "status": vp["status"]}
        if vp.get("status") != VoiceProfileStatus.PROCESSING.value:
            raise ForbiddenError(
                "Voice profile is no longer in processing state.",
                code="VOICE_PROFILE_NOT_READY",
            )
        if not repo.has_active_consent(vp["profile_id"], ConsentType.VOICE_CLONING.value):
            repo.update_voice_profile(
                vid,
                {
                    "status": VoiceProfileStatus.FAILED.value,
                    "operation_id": None,
                    "error_message": "Voice cloning consent is not active.",
                },
            )
            raise ForbiddenError("Voice cloning consent is required.", code="VOICE_CONSENT_REQUIRED")

        rec = repo.get_recording(payload["recording_id"])
        if not rec or rec["profile_id"] != vp["profile_id"]:
            raise NotFoundError("RECORDING_NOT_FOUND", "Voice sample recording not found.")

        # Atomically claim exclusive ownership (or safely reclaim an expired claim)
        operation_id = str(uuid.uuid4())
        claim_result = repo.claim_voice_profile_operation(
            vid, operation_id, lease_seconds=settings.job_lease_seconds
        )
        if not claim_result:
            latest_vp = repo.get_voice_profile(vid)
            if latest_vp and latest_vp.get("sarvam_voice_id") and latest_vp.get("status") in (
                VoiceProfileStatus.READY.value,
                VoiceProfileStatus.APPROVED.value,
            ):
                return {"voice_profile_id": vid, "status": latest_vp["status"]}
            raise ConflictError(
                "VOICE_OPERATION_IN_PROGRESS",
                "Voice profile creation is already owned by another active execution.",
            )
        claimed_vp, was_reclaimed = claim_result
        stable_idem_key = (
            claimed_vp.get("provider_idempotency_key") or f"voice-create:{vid}"
        )

        try:
            created_voice_id: str | None = None
            # On reclaim, reconcile whether the crashed execution already created the voice remotely
            if was_reclaimed and hasattr(voice_cloning, "find_voice_by_name"):
                created_voice_id = voice_cloning.find_voice_by_name(
                    name=f"tlh-{vid}",
                    language=vp.get("language") or "hi-IN",
                )

            if not created_voice_id:
                audio_bytes = storage.download_bytes(
                    settings.supabase_storage_bucket_recordings,
                    rec["storage_path"],
                )
                ext = extension_for_mime(rec.get("mime_type") or "audio/wav")
                created = voice_cloning.create_voice(
                    audio_bytes,
                    # Unique per profile, so crash recovery can never match someone else's voice.
                    name=f"tlh-{vid}",
                    language=vp.get("language") or "hi-IN",
                    filename=f"{rec['recording_id']}.{ext}",
                    mime_type=rec.get("mime_type") or "audio/wav",
                    idempotency_key=stable_idem_key,
                )
                created_voice_id = created.voice_id

            # Re-check consent, profile status, AND operation ownership AFTER external provider call
            refreshed_vp = repo.get_voice_profile(vid)
            refreshed_profile = repo.get_profile(vp["profile_id"])
            still_allowed = (
                refreshed_vp is not None
                and refreshed_vp.get("status") == VoiceProfileStatus.PROCESSING.value
                and refreshed_vp.get("operation_id") == operation_id
                and refreshed_profile is not None
                and refreshed_profile.get("status") == "active"
                and repo.has_active_consent(vp["profile_id"], ConsentType.VOICE_CLONING.value)
            )
            if not still_allowed:
                provider_status = voice_cloning.delete_voice(created_voice_id)
                now_iso = datetime.now(timezone.utc).isoformat()
                can_clear = provider_status in ("deleted", "not_found", "provider_not_configured")
                repo.update_voice_profile_if_operation(
                    vid,
                    operation_id,
                    {
                        "status": VoiceProfileStatus.REVOKED.value,
                        "approved": False,
                        "revoked_at": now_iso,
                        "sarvam_voice_id": None if can_clear else created_voice_id,
                        "provider_deleted_at": now_iso if can_clear else None,
                        "provider_deletion_status": provider_status,
                        "operation_id": None,
                        "operation_expires_at": None,
                        "error_message": "Consent was revoked while voice creation was in progress.",
                    },
                )
                return {
                    "voice_profile_id": vid,
                    "status": VoiceProfileStatus.REVOKED.value,
                    "provider_deletion_status": provider_status,
                }
            updated_vp = repo.update_voice_profile_if_operation(
                vid,
                operation_id,
                {
                    "sarvam_voice_id": created_voice_id,
                    "status": VoiceProfileStatus.READY.value,
                    "operation_id": None,
                    "operation_expires_at": None,
                    "error_message": None,
                },
            )
            if updated_vp is None:
                # Lost operation ownership while provider call was in flight -> revoke orphan remote voice
                voice_cloning.delete_voice(created_voice_id)
                return {"voice_profile_id": vid, "status": "superseded"}
            return {"voice_profile_id": vid, "status": VoiceProfileStatus.READY.value}
        except Exception as exc:
            # Release operation_id ONLY if we still own it so a stale worker never overwrites state
            repo.update_voice_profile_if_operation(
                vid,
                operation_id,
                {
                    "status": VoiceProfileStatus.FAILED.value,
                    "operation_id": None,
                    "operation_expires_at": None,
                    "error_message": getattr(exc, "message", "Voice cloning failed."),
                },
            )
            raise

    def handle_voice_test(payload: dict[str, Any]) -> dict[str, Any]:
        vid = payload["voice_profile_id"]
        vp = repo.get_voice_profile(vid)
        if not vp:
            raise NotFoundError("VOICE_PROFILE_NOT_FOUND", "Voice profile not found.")
        if vp.get("status") not in (
            VoiceProfileStatus.READY.value,
            VoiceProfileStatus.APPROVED.value,
        ):
            raise ForbiddenError(
                "Voice profile is revoked, deleted, or not ready.",
                code="VOICE_PROFILE_NOT_READY",
            )
        if not repo.has_active_consent(vp["profile_id"], ConsentType.VOICE_CLONING.value):
            raise ForbiddenError("Voice cloning consent is not active.", code="VOICE_CONSENT_REQUIRED")
        if not vp.get("sarvam_voice_id"):
            raise BadRequestError("VOICE_PROFILE_NOT_READY", "Voice profile is not ready for synthesis.")

        synth = voice_cloning.synthesize(
            voice_id=vp["sarvam_voice_id"],
            text=payload["text"],
            language=payload.get("language", "en-IN"),
        )
        path = f"profiles/{vp['profile_id']}/voices/{vid}/test.wav"
        storage.upload_bytes(
            settings.supabase_storage_bucket_audio,
            path,
            synth.audio_bytes,
            synth.content_type,
        )
        repo.update_voice_profile(vid, {"test_audio_storage_path": path})
        return {"voice_profile_id": vid, "test_audio_ready": True}

    def handle_narration(payload: dict[str, Any]) -> dict[str, Any]:
        nid = payload["narration_id"]
        nar = repo.get_narration(nid)
        if not nar:
            raise NotFoundError("NARRATION_NOT_FOUND", "Narration not found.")
        # Idempotent guard: avoid regenerating audio if an earlier attempt already completed
        if nar.get("status") == NarrationStatus.COMPLETED.value and nar.get("storage_path"):
            return {"narration_id": nid, "status": NarrationStatus.COMPLETED.value}

        # Atomically claim exclusive ownership (or safely reclaim an expired claim)
        operation_id = str(uuid.uuid4())
        claim_result = repo.claim_narration_operation(
            nid, operation_id, lease_seconds=settings.job_lease_seconds
        )
        if not claim_result:
            latest_nar = repo.get_narration(nid)
            if (
                latest_nar
                and latest_nar.get("status") == NarrationStatus.COMPLETED.value
                and latest_nar.get("storage_path")
            ):
                return {"narration_id": nid, "status": NarrationStatus.COMPLETED.value}
            raise ConflictError(
                "NARRATION_OPERATION_IN_PROGRESS",
                "Narration synthesis is already owned by another active execution.",
            )
        claimed_nar, was_reclaimed = claim_result
        stable_idem_key = (
            claimed_nar.get("provider_idempotency_key") or f"narration:{nid}"
        )
        path = f"profiles/{nar['profile_id']}/narrations/{nid}.wav"

        try:
            # On reclaim, reconcile whether the crashed attempt already uploaded audio to storage
            if was_reclaimed:
                existing_obj = storage.object_exists(
                    settings.supabase_storage_bucket_audio, path
                )
                if existing_obj is not None:
                    repo.update_narration_if_operation(
                        nid,
                        operation_id,
                        {
                            "storage_path": path,
                            "status": NarrationStatus.COMPLETED.value,
                            "operation_id": None,
                            "operation_expires_at": None,
                            "error_message": None,
                        },
                    )
                    return {
                        "narration_id": nid,
                        "status": NarrationStatus.COMPLETED.value,
                        "reconciled": True,
                    }

            if nar.get("speaker_type") == SpeakerType.CLONED.value:
                if not repo.has_active_consent(nar["profile_id"], ConsentType.VOICE_CLONING.value):
                    raise ForbiddenError(
                        "Voice cloning consent is required.",
                        code="VOICE_CONSENT_REQUIRED",
                    )
                vp = repo.get_voice_profile(nar["voice_profile_id"])
                if not vp or vp.get("profile_id") != nar["profile_id"]:
                    raise NotFoundError(
                        "VOICE_PROFILE_NOT_FOUND", "Cloned voice profile is not available."
                    )
                if vp.get("status") != VoiceProfileStatus.APPROVED.value or not vp.get("approved"):
                    raise ForbiddenError(
                        "Voice profile is not approved or has been revoked.",
                        code="VOICE_PROFILE_NOT_APPROVED",
                    )
                if not vp.get("sarvam_voice_id"):
                    raise BadRequestError(
                        "VOICE_PROFILE_NOT_READY", "Cloned voice profile is not available."
                    )
                res_clone = voice_cloning.synthesize(
                    voice_id=vp["sarvam_voice_id"],
                    text=nar["text"],
                    language=nar["language"],
                    idempotency_key=stable_idem_key,
                )
                audio_bytes = res_clone.audio_bytes
                content_type = res_clone.content_type
                segments_meta: list[dict[str, Any]] = []
                provider_meta = {
                    "provider": "sarvam",
                    "interface": "instant_voice_cloning",
                    "request_id": res_clone.request_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            else:
                res_pro = bulbul.synthesize(
                    nar["text"],
                    language_code=nar["language"],
                    speaker=nar.get("speaker"),
                    style=nar.get("style"),
                    idempotency_key=stable_idem_key,
                )
                audio_bytes = res_pro.audio_bytes
                content_type = res_pro.content_type
                segments_meta = res_pro.segments_metadata
                provider_meta = {
                    "provider": "sarvam",
                    "model": res_pro.model,
                    "speaker": res_pro.speaker,
                    "request_ids": res_pro.request_ids,
                    "warnings": res_pro.warnings,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }

            # Verify we still own operation_id before uploading/committing result
            latest = repo.get_narration(nid)
            if not latest or latest.get("operation_id") != operation_id:
                return {"narration_id": nid, "status": "superseded"}

            storage.upload_bytes(
                settings.supabase_storage_bucket_audio,
                path,
                audio_bytes,
                content_type,
            )
            updated_nar = repo.update_narration_if_operation(
                nid,
                operation_id,
                {
                    "storage_path": path,
                    "status": NarrationStatus.COMPLETED.value,
                    "segments_metadata": segments_meta,
                    "provider_metadata": provider_meta,
                    "operation_id": None,
                    "operation_expires_at": None,
                    "error_message": None,
                },
            )
            if updated_nar is None:
                return {"narration_id": nid, "status": "superseded"}
            return {"narration_id": nid, "status": NarrationStatus.COMPLETED.value}
        except Exception as exc:
            # Fenced failure update: only clear operation_id if this execution still owns it
            repo.update_narration_if_operation(
                nid,
                operation_id,
                {
                    "status": NarrationStatus.FAILED.value,
                    "operation_id": None,
                    "operation_expires_at": None,
                    "error_message": getattr(exc, "message", "Narration generation failed."),
                },
            )
            raise

    def handle_profile_deletion(payload: dict[str, Any]) -> dict[str, Any]:
        return deletion.delete_profile_cascade(
            profile_id=payload["profile_id"],
            actor_user_id=payload["actor_user_id"],
        )

    def handle_recording_deletion(payload: dict[str, Any]) -> dict[str, Any]:
        result = deletion.delete_recording_cascade(
            recording_id=payload["recording_id"],
            profile_id=payload["profile_id"],
            actor_user_id=payload["actor_user_id"],
        )
        story_changed(payload["profile_id"])
        return result

    def reconcile_cancelled_job(job: dict[str, Any]) -> None:
        jtype = job.get("job_type")
        payload = job.get("payload") or {}
        if jtype == JobType.VOICE_CLONING.value:
            vid = payload.get("voice_profile_id")
            if vid:
                vp = repo.get_voice_profile(vid)
                if vp and vp.get("status") == VoiceProfileStatus.PROCESSING.value:
                    repo.update_voice_profile(
                        vid,
                        {
                            "status": VoiceProfileStatus.REVOKED.value,
                            "approved": False,
                            "operation_id": None,
                            "operation_expires_at": None,
                            "error_message": "Voice creation job was cancelled.",
                        },
                    )
        elif jtype == JobType.NARRATION.value:
            nid = payload.get("narration_id")
            if nid:
                nar = repo.get_narration(nid)
                if nar and nar.get("status") in (
                    NarrationStatus.QUEUED.value,
                    NarrationStatus.PROCESSING.value,
                ):
                    repo.update_narration(
                        nid,
                        {
                            "status": NarrationStatus.FAILED.value,
                            "operation_id": None,
                            "operation_expires_at": None,
                            "error_message": "Narration job was cancelled.",
                        },
                    )
        elif jtype == JobType.PROFILE_DELETION.value:
            pid = payload.get("profile_id")
            if pid:
                prof = repo.get_profile(pid)
                if prof and prof.get("status") == "deleting":
                    repo.update_profile(pid, {"status": "active"})
        elif jtype == JobType.RECORDING_DELETION.value:
            rid = payload.get("recording_id")
            if rid:
                rec = repo.get_recording(rid)
                if rec and rec.get("status") == RecordingStatus.DELETING.value:
                    restored = (
                        RecordingStatus.UPLOADED.value
                        if rec.get("uploaded_at")
                        else RecordingStatus.CREATED.value
                    )
                    repo.update_recording(rid, {"status": restored})
        elif jtype == JobType.TRANSCRIPTION.value:
            rid = payload.get("recording_id")
            if rid:
                rec = repo.get_recording(rid)
                if rec and rec.get("status") == RecordingStatus.TRANSCRIBING.value:
                    repo.update_recording(rid, {"status": RecordingStatus.UPLOADED.value})
        elif jtype == JobType.MEMORY_EXTRACTION.value:
            rid = payload.get("recording_id")
            if rid:
                rec = repo.get_recording(rid)
                if rec and rec.get("status") == RecordingStatus.EXTRACTING.value:
                    repo.update_recording(rid, {"status": RecordingStatus.TRANSCRIBED.value})

    runner.set_cancel_reconciler(reconcile_cancelled_job)
    runner.register(JobType.TRANSCRIPTION, handle_transcription)
    runner.register(JobType.MEMORY_EXTRACTION, handle_memory_extraction)
    runner.register(JobType.DOCUMENT_READING, handle_document_reading)
    runner.register(JobType.VOICE_CLONING, handle_voice_cloning)
    runner.register(JobType.VOICE_TEST, handle_voice_test)
    runner.register(JobType.NARRATION, handle_narration)
    runner.register(JobType.PROFILE_DELETION, handle_profile_deletion)
    runner.register(JobType.RECORDING_DELETION, handle_recording_deletion)
