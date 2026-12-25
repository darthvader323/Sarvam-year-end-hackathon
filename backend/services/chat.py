from __future__ import annotations

from typing import Any

from core.config import Settings
from core.errors import BadRequestError, ForbiddenError, ServiceUnavailableError, UpstreamProviderError
from core.logging import get_logger
from models.enums import AnswerStatus, ConsentType, SpeakerType, VoiceProfileStatus
from prompts.grounded_chat import (
    GROUNDED_CHAT_PROMPT_VERSION,
    GROUNDED_CHAT_SYSTEM_PROMPT,
    build_grounded_chat_prompt,
)
from repositories.base import DataRepository
from schemas.chat import GroundedLLMOutput
from services.bulbul_pro import BulbulProService
from services.retrieval import RetrievalService
from services.sarvam_llm import SarvamLLMService
from services.storage import StorageService
from services.voice_cloning import VoiceCloningService

logger = get_logger(__name__)

_INSUFFICIENT_MESSAGES = {
    "hi": "मुझे अभी तक इस सवाल से जुड़ी कोई रिकॉर्ड की गई याद नहीं मिली। क्या आप इसे अगले इंटरव्यू में रिकॉर्ड करना चाहेंगे?",
    "en": "I don't have a recorded memory that answers this question yet. Would you like to record it during your next interview?",
}


def _insufficient_reply(language: str) -> str:
    return _INSUFFICIENT_MESSAGES["hi"] if language.lower().startswith("hi") else _INSUFFICIENT_MESSAGES["en"]


class GroundedChatService:
    """Evidence-first conversational Q&A with strict citation validation and optional narration."""

    def __init__(
        self,
        repo: DataRepository,
        retrieval: RetrievalService,
        llm: SarvamLLMService,
        storage: StorageService,
        voice_cloning: VoiceCloningService,
        bulbul: BulbulProService,
        settings: Settings,
    ) -> None:
        self.repo = repo
        self.retrieval = retrieval
        self.llm = llm
        self.storage = storage
        self.voice_cloning = voice_cloning
        self.bulbul = bulbul
        self.settings = settings

    def answer_question(
        self,
        *,
        conversation: dict[str, Any],
        profile: dict[str, Any],
        question: str,
        response_language: str,
        generate_audio: bool,
        actor_user_id: str,
        voice_mode: str | None = None,
        voice_profile_id: str | None = None,
        speaker: str | None = None,
    ) -> dict[str, Any]:
        profile_id = profile["profile_id"]
        conversation_id = conversation["conversation_id"]

        # Persist user message first
        self.repo.create_message(
            {
                "conversation_id": conversation_id,
                "profile_id": profile_id,
                "role": "user",
                "content": question.strip(),
                "language": response_language,
                "answer_status": None,
                "is_ai_generated": False,
                "narration_id": None,
                "metadata": {},
            }
        )

        # Retrieve relevant memory evidence BEFORE generation
        retrieval_res = self.retrieval.retrieve(
            profile_id=profile_id,
            query=question,
            profile_language=profile.get("preferred_language") or "hi-IN",
        )

        if not retrieval_res.candidates:
            answer_text = _insufficient_reply(response_language)
            assistant_msg = self.repo.create_message(
                {
                    "conversation_id": conversation_id,
                    "profile_id": profile_id,
                    "role": "assistant",
                    "content": answer_text,
                    "language": response_language,
                    "answer_status": AnswerStatus.INSUFFICIENT_EVIDENCE.value,
                    "is_ai_generated": True,
                    "narration_id": None,
                    "metadata": {
                        "query_language": retrieval_res.query_language,
                        "translated_query": retrieval_res.translated_query,
                        "evidence_count": 0,
                    },
                }
            )
            return {
                "message_id": assistant_msg["message_id"],
                "conversation_id": conversation_id,
                "answer": answer_text,
                "language": response_language,
                "answer_status": AnswerStatus.INSUFFICIENT_EVIDENCE.value,
                "is_ai_generated": True,
                "sources": [],
                "audio": None,
            }

        # Build retrieved memory block and authoritative allowed-ID set
        allowed_map = {c.memory_id: c for c in retrieval_res.candidates}
        memories_block = "\n\n".join(
            f"[memory_id={c.memory_id}]\n"
            f"title: {c.title}\n"
            f"language: {c.language}\n"
            f"summary: {c.summary}\n"
            f"excerpt: {c.excerpt}"
            for c in retrieval_res.candidates
        )
        history = self.repo.list_messages_for_conversation(conversation_id)[-7:-1]
        history_block = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history)

        user_prompt = build_grounded_chat_prompt(
            memories_block=memories_block,
            question=question.strip(),
            response_language=response_language,
            history_block=history_block,
        )
        raw_json, llm_meta = self.llm.complete_json(
            system_prompt=GROUNDED_CHAT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
            max_tokens=900,
        )
        parsed = GroundedLLMOutput.model_validate(raw_json)

        # CRITICAL: Validate every cited memory_id belongs to the backend-retrieved set!
        valid_evidence_ids = [
            mid for mid in dict.fromkeys(parsed.evidence_ids) if mid in allowed_map
        ]

        valid_statuses = {s.value for s in AnswerStatus}
        answer_status = (
            parsed.answer_status
            if parsed.answer_status in valid_statuses
            else AnswerStatus.ANSWERED.value
        )
        answer_text = parsed.answer.strip()

        if answer_status == AnswerStatus.ANSWERED.value and not valid_evidence_ids:
            # Never return an "answered" state without verified retrieved evidence.
            answer_status = AnswerStatus.INSUFFICIENT_EVIDENCE.value
            answer_text = _insufficient_reply(response_language)

        audio_ref: dict[str, Any] | None = None
        narration_id: str | None = None
        if generate_audio and answer_text:
            try:
                audio_ref, narration_id = self._maybe_generate_audio(
                    profile_id=profile_id,
                    text=answer_text,
                    language=response_language,
                    actor_user_id=actor_user_id,
                    voice_mode=voice_mode,
                    voice_profile_id=voice_profile_id,
                    speaker=speaker,
                )
            except (UpstreamProviderError, ServiceUnavailableError) as exc:
                # Speech is optional: still return the written answer if it fails.
                logger.warning(
                    "Answer audio generation failed",
                    extra={"structured": {"exception_type": type(exc).__name__}},
                )

        assistant_msg = self.repo.create_message(
            {
                "conversation_id": conversation_id,
                "profile_id": profile_id,
                "role": "assistant",
                "content": answer_text,
                "language": response_language,
                "answer_status": answer_status,
                "is_ai_generated": True,
                "narration_id": narration_id,
                "metadata": {
                    "provider": "sarvam",
                    "model": llm_meta.model,
                    "prompt_version": GROUNDED_CHAT_PROMPT_VERSION,
                    "request_id": llm_meta.request_id,
                    "confidence": parsed.confidence,
                    "unknown_information": parsed.unknown_information,
                    "query_language": retrieval_res.query_language,
                    "translated_query": retrieval_res.translated_query,
                },
            }
        )

        sources_payload: list[dict[str, Any]] = []
        if valid_evidence_ids:
            to_store = []
            for mid in valid_evidence_ids:
                cand = allowed_map[mid]
                to_store.append(
                    {
                        "message_id": assistant_msg["message_id"],
                        "memory_id": cand.memory_id,
                        "recording_id": cand.recording_id,
                        "transcript_id": cand.transcript_id,
                        "excerpt": cand.excerpt,
                        "start_seconds": cand.start_seconds,
                        "end_seconds": cand.end_seconds,
                        "relevance_score": cand.score,
                    }
                )
            self.repo.create_message_sources(to_store)
            for item in to_store:
                sources_payload.append(
                    {
                        "memory_id": item["memory_id"],
                        "recording_id": item["recording_id"],
                        "excerpt": item["excerpt"],
                        "start_seconds": item["start_seconds"],
                        "end_seconds": item["end_seconds"],
                    }
                )

        return {
            "message_id": assistant_msg["message_id"],
            "conversation_id": conversation_id,
            "answer": answer_text,
            "language": response_language,
            "answer_status": answer_status,
            "is_ai_generated": True,
            "sources": sources_payload,
            "audio": audio_ref,
        }

    def _maybe_generate_audio(
        self,
        *,
        profile_id: str,
        text: str,
        language: str,
        actor_user_id: str,
        voice_mode: str | None,
        voice_profile_id: str | None,
        speaker: str | None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        mode = voice_mode or ("cloned" if voice_profile_id else "preset")
        if mode == "cloned":
            if not self.repo.has_active_consent(profile_id, ConsentType.VOICE_CLONING.value):
                raise ForbiddenError(
                    "Voice cloning consent is required to generate cloned voice audio.",
                    code="VOICE_CONSENT_REQUIRED",
                )
            if not voice_profile_id:
                raise BadRequestError(
                    "VOICE_PROFILE_REQUIRED",
                    "voice_profile_id is required when voice_mode is 'cloned'.",
                )
            vp = self.repo.get_voice_profile(voice_profile_id)
            if not vp or vp["profile_id"] != profile_id:
                raise BadRequestError("VOICE_PROFILE_INVALID", "Invalid voice profile for this person.")
            if vp.get("status") != VoiceProfileStatus.APPROVED.value or not vp.get("approved"):
                raise BadRequestError(
                    "VOICE_PROFILE_NOT_APPROVED",
                    "Voice profile must be reviewed and approved before generating speech.",
                )
            synth = self.voice_cloning.synthesize(
                voice_id=vp["sarvam_voice_id"],
                text=text,
                language=language,
            )
            audio_bytes = synth.audio_bytes
            speaker_type = SpeakerType.CLONED.value
            effective_speaker = vp["display_name"]
        else:
            synth_pro = self.bulbul.synthesize(
                text,
                language_code=language,
                speaker=speaker,
            )
            audio_bytes = synth_pro.audio_bytes
            speaker_type = SpeakerType.PRESET.value
            effective_speaker = synth_pro.speaker

        narration = self.repo.create_narration(
            {
                "profile_id": profile_id,
                "memory_id": None,
                "voice_profile_id": voice_profile_id if speaker_type == "cloned" else None,
                "text": text,
                "segments_metadata": [],
                "language": language,
                "speaker": effective_speaker,
                "speaker_type": speaker_type,
                "style": "conversational",
                "storage_path": None,
                "duration_seconds": None,
                "status": "completed",
                "is_ai_generated": True,
                "provider_metadata": {"provider": "sarvam"},
                "error_message": None,
                "created_by": actor_user_id,
            }
        )
        storage_path = f"profiles/{profile_id}/narrations/{narration['narration_id']}.wav"
        self.storage.upload_bytes(
            self.settings.supabase_storage_bucket_audio,
            storage_path,
            audio_bytes,
            "audio/wav",
        )
        self.repo.update_narration(narration["narration_id"], {"storage_path": storage_path})
        signed_url = self.storage.create_signed_download_url(
            self.settings.supabase_storage_bucket_audio,
            storage_path,
            self.settings.signed_url_expires_seconds,
        )
        return (
            {
                "narration_id": narration["narration_id"],
                "audio_url": signed_url,
                "speaker_type": speaker_type,
                "is_ai_generated": True,
                "expires_in": self.settings.signed_url_expires_seconds,
            },
            narration["narration_id"],
        )
