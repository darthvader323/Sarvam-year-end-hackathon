from __future__ import annotations

import io
import wave
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient

from core.config import Settings
from core.deps import build_container
from main import create_app
from repositories.memory_repo import InMemoryRepository
from services.bulbul_pro import BulbulNarrationResult
from services.mayura import TranslationResult
from services.saaras import TranscriptionResult
from services.sarvam_llm import LLMCompletionResult, parse_json_object
from services.storage import InMemoryStorageService
from services.voice_cloning import VoiceCreateResult, VoiceSynthesisResult

TEST_JWT_SECRET = "test-super-secret-jwt-key-32-chars-min!"
TEST_ISSUER = "https://test-project.supabase.co/auth/v1"
TEST_AUDIENCE = "authenticated"


def make_dummy_wav(duration_seconds: float = 0.2, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    frame_count = max(1, int(sample_rate * duration_seconds))
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frame_count)
    return buf.getvalue()


def make_token(user_id: str, email: str | None = None, expired: bool = False) -> str:
    now = datetime.now(timezone.utc)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(hours=1)
    payload: dict[str, Any] = {
        "sub": user_id,
        "aud": TEST_AUDIENCE,
        "iss": TEST_ISSUER,
        "role": "authenticated",
        "exp": int(exp.timestamp()),
    }
    if email:
        payload["email"] = email
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def auth_headers(user_id: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {make_token(user_id)}"}
    if extra:
        headers.update(extra)
    return headers


class FakeSaaras:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def transcribe(self, audio_bytes: bytes, **kwargs) -> TranscriptionResult:
        self.calls.append({"size": len(audio_bytes), **kwargs})
        return TranscriptionResult(
            language="hi-IN",
            verbatim_transcript="जब मैं छोटा था तब जयपुर आया था और मेरे दोस्त रमेश ने मेरी मदद की।",
            mode=kwargs.get("mode", "transcribe"),
            segments=[
                {
                    "segment_id": "seg-1",
                    "start_seconds": 0.0,
                    "end_seconds": 6.5,
                    "text": "जब मैं छोटा था तब जयपुर आया था और मेरे दोस्त रमेश ने मेरी मदद की।",
                    "speaker_id": None,
                }
            ],
            request_id="req-saaras-001",
            model="saaras:v4",
        )


class FakeLLM:
    def __init__(self) -> None:
        self.next_chat_response: dict[str, Any] | None = None
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, system_prompt: str, user_prompt: str, **kwargs) -> LLMCompletionResult:
        self.calls.append({"system": system_prompt, "user": user_prompt})
        if "punctuation" in system_prompt.lower():
            return LLMCompletionResult(
                content="जब मैं छोटा था, तब जयपुर आया था और मेरे दोस्त रमेश ने मेरी मदद की।",
                model="sarvam-105b-conversations",
                request_id="req-clean-001",
            )
        if "oral-history interviewer" in system_prompt.lower():
            return LLMCompletionResult(
                content='{"question": "जयपुर पहुँचकर सबसे पहली चीज़ आपने क्या देखी?", "language": "hi-IN"}',
                model="sarvam-105b-conversations",
                request_id="req-int-001",
            )
        if "personal memory archivist" in system_prompt.lower():
            import json

            payload = {
                "memories": [
                    {
                        "title": "Moving to Jaipur",
                        "summary": "Moved to Jaipur when young with help from friend Ramesh.",
                        "category": "career",
                        "language": "hi-IN",
                        "time_period": {
                            "label": "Young adulthood",
                            "start_year": None,
                            "end_year": None,
                            "certainty": "approximate",
                        },
                        "people": [
                            {"name": "Ramesh", "relationship": "friend", "certainty": "explicit"}
                        ],
                        "places": [{"name": "Jaipur", "certainty": "explicit"}],
                        "events": [
                            {
                                "description": "Moved to Jaipur for the first time",
                                "date": None,
                                "date_certainty": "unknown",
                            }
                        ],
                        "quotes": ["जब मैं छोटा था तब जयपुर आया था"],
                        "cultural_references": [],
                        "uncertainties": ["Exact year of moving to Jaipur was not mentioned."],
                        "source_evidence": [
                            {
                                "transcript_id": "placeholder",
                                "start_seconds": 0.0,
                                "end_seconds": 6.5,
                                "excerpt": "जब मैं छोटा था तब जयपुर आया था",
                            }
                        ],
                        "fact_status": "explicit",
                    }
                ]
            }
            return LLMCompletionResult(
                content=json.dumps(payload, ensure_ascii=False),
                model="sarvam-105b-conversations",
                request_id="req-ext-001",
            )
        if "digital memory companion" in system_prompt.lower():
            import json

            if self.next_chat_response is not None:
                resp = self.next_chat_response
                self.next_chat_response = None
                return LLMCompletionResult(
                    content=json.dumps(resp, ensure_ascii=False),
                    model="sarvam-105b-conversations",
                    request_id="req-chat-001",
                )
            # Extract first supplied memory_id from prompt
            import re

            m = re.search(r"\[memory_id=([^\]]+)\]", user_prompt)
            mids = [m.group(1)] if m else []
            resp = {
                "answer": "Based on the recorded story, he moved to Jaipur when he was young and his friend Ramesh helped him.",
                "language": "en-IN",
                "evidence_ids": mids,
                "answer_status": "answered",
                "confidence": "high",
                "unknown_information": ["Exact year"],
            }
            return LLMCompletionResult(
                content=json.dumps(resp, ensure_ascii=False),
                model="sarvam-105b-conversations",
                request_id="req-chat-001",
            )
        return LLMCompletionResult(content="{}", model="sarvam-105b-conversations")

    def complete_json(self, *, system_prompt: str, user_prompt: str, **kwargs):
        res = self.complete(system_prompt=system_prompt, user_prompt=user_prompt, **kwargs)
        return parse_json_object(res.content), res


class FakeMayura:
    def translate(self, text: str, *, source_language_code="auto", target_language_code="hi-IN"):
        translated = text.lower().replace("jaipur", "जयपुर") if "jaipur" in text.lower() else text
        return TranslationResult(
            translated_text=translated,
            source_language_code=source_language_code,
            target_language_code=target_language_code,
            model="mayura:v1",
            request_id="req-mayura-001",
        )


class FakeVoiceCloning:
    def __init__(self) -> None:
        self.deleted_ids: list[str] = []

    def create_voice(self, audio_bytes: bytes, **kwargs) -> VoiceCreateResult:
        return VoiceCreateResult(voice_id="sarvam-voice-secret-123", request_id="req-vc-1")

    def synthesize(self, *, voice_id: str, text: str, language: str = "hi-IN") -> VoiceSynthesisResult:
        return VoiceSynthesisResult(audio_bytes=make_dummy_wav(), request_id="req-vc-synth-1")

    def stream(self, **_):
        yield b"\x01\x00" * 100

    def delete_voice(self, voice_id: str) -> str:
        self.deleted_ids.append(voice_id)
        return "deleted"


class FakeBulbul:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def stream(self, text: str, *, language_code="hi-IN"):
        yield b"\x02\x00" * 100

    def synthesize(self, text: str, *, language_code="hi-IN", speaker=None, style=None, idempotency_key=None) -> BulbulNarrationResult:
        from services.bulbul_pro import split_text_for_bulbul, validate_emotion_tags

        validate_emotion_tags(text)
        chunks = split_text_for_bulbul(text, max_chars=500)
        self.calls.append({"text": text, "chunks": chunks, "speaker": speaker})
        return BulbulNarrationResult(
            audio_bytes=make_dummy_wav(),
            model="bulbul:v4-pro",
            speaker=speaker or "shubh_hi_stories_mixed",
            language=language_code,
            segments_metadata=[{"index": i, "char_count": len(c)} for i, c in enumerate(chunks)],
            warnings=[],
            request_ids=["req-bulbul-001"],
        )


class FakeEmbeddings:
    """Off unless a test sets ``vectors``: word matching is then what runs."""

    vectors = None

    def embed(self, texts, *, query=False):
        if self.vectors is None:
            raise RuntimeError("no embeddings in this test")
        return [self.vectors(t) for t in texts]


@pytest.fixture()
def test_env():
    settings = Settings(
        app_env="test",
        storage_backend="memory",
        supabase_jwt_secret=TEST_JWT_SECRET,
        jwt_issuer=TEST_ISSUER,
        jwt_audience=TEST_AUDIENCE,
        sarvam_api_key="dummy-key-for-test",
        job_retry_base_delay_seconds=0.0,
        rate_limit_requests_per_minute=500,
        expensive_rate_limit_per_minute=200,
    )
    repo = InMemoryRepository()
    storage = InMemoryStorageService()
    saaras = FakeSaaras()
    llm = FakeLLM()
    mayura = FakeMayura()
    vc = FakeVoiceCloning()
    bulbul = FakeBulbul()
    embeddings = FakeEmbeddings()

    container = build_container(
        settings,
        repo=repo,
        storage=storage,
        saaras=saaras,
        llm=llm,
        embeddings=embeddings,
        mayura=mayura,
        voice_cloning=vc,
        bulbul=bulbul,
        inline_jobs=True,
    )
    app = create_app(settings=settings, container=container)
    client = TestClient(app)
    return {
        "client": client,
        "repo": repo,
        "storage": storage,
        "saaras": saaras,
        "llm": llm,
        "vc": vc,
        "bulbul": bulbul,
        "embeddings": embeddings,
        "container": container,
        "settings": settings,
    }


def create_profile_with_consent(client: TestClient, user_id: str = "user-owner", voice_consent: bool = False) -> str:
    resp = client.post(
        "/api/v1/profiles",
        headers=auth_headers(user_id),
        json={
            "display_name": "Dadaji",
            "full_name": "Ramesh Kumar",
            "preferred_language": "hi-IN",
            "description": "Retired teacher",
        },
    )
    assert resp.status_code == 201
    profile_id = resp.json()["data"]["profile_id"]

    c_resp = client.post(
        f"/api/v1/profiles/{profile_id}/consent",
        headers=auth_headers(user_id),
        json={"consent_type": "story_storage", "granted": True, "consent_version": "1.0"},
    )
    assert c_resp.status_code == 201

    if voice_consent:
        v_resp = client.post(
            f"/api/v1/profiles/{profile_id}/consent",
            headers=auth_headers(user_id),
            json={"consent_type": "voice_cloning", "granted": True, "consent_version": "1.0"},
        )
        assert v_resp.status_code == 201
    return profile_id


def upload_test_recording(env, profile_id: str, user_id: str = "user-owner", recording_type: str = "story", duration: float = 12.0) -> str:
    client = env["client"]
    storage = env["storage"]
    settings = env["settings"]

    rec_resp = client.post(
        "/api/v1/recordings",
        headers=auth_headers(user_id),
        json={
            "profile_id": profile_id,
            "title": "Moving to Jaipur",
            "recording_type": recording_type,
            "language_hint": "hi-IN",
            "mime_type": "audio/wav",
            "duration_seconds": duration,
            "category": "career",
        },
    )
    assert rec_resp.status_code == 201
    recording_id = rec_resp.json()["data"]["recording_id"]

    url_resp = client.post(
        f"/api/v1/recordings/{recording_id}/upload-url",
        headers=auth_headers(user_id),
        json={"mime_type": "audio/wav", "file_size_bytes": 3244},
    )
    assert url_resp.status_code == 200
    storage_path = url_resp.json()["data"]["storage_path"]

    # Simulate direct client upload to private Supabase Storage
    wav = make_dummy_wav(duration_seconds=max(0.2, duration if recording_type == "voice_sample" else 0.2))
    storage.upload_bytes(settings.supabase_storage_bucket_recordings, storage_path, wav, "audio/wav")

    complete_resp = client.post(
        f"/api/v1/recordings/{recording_id}/complete-upload",
        headers=auth_headers(user_id),
        json={"storage_path": storage_path, "file_size_bytes": len(wav)},
    )
    assert complete_resp.status_code == 200
    assert complete_resp.json()["data"]["status"] == "uploaded"
    return recording_id
