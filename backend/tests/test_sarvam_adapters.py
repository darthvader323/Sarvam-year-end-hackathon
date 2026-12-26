from unittest.mock import MagicMock, patch

import pytest

from core.config import Settings
from core.errors import BadRequestError, ServiceUnavailableError
from services.bulbul_pro import BulbulProService, split_text_for_bulbul, validate_emotion_tags
from services.mayura import MayuraService, detect_language_simple
from services.saaras import SaarasService
from services.sarvam_llm import SarvamLLMService, parse_json_object
from services.voice_cloning import VoiceCloningService


def _settings(api_key: str = "test-sarvam-key") -> Settings:
    return Settings(app_env="test", sarvam_api_key=api_key, sarvam_max_retries=0)


def _mock_response(status_code: int, json_body: dict, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_body
    resp.headers = headers or {}
    return resp


def test_parse_json_object_handles_fences():
    parsed = parse_json_object('Here is the result:\n```json\n{"a": 1, "b": "hi"}\n```')
    assert parsed == {"a": 1, "b": "hi"}


def test_detect_language_simple():
    assert detect_language_simple("मैं जयपुर गया था") == "hi-IN"
    assert detect_language_simple("When did you move to Jaipur?") == "en-IN"
    assert detect_language_simple("আমি কলকাতায় থাকতাম") == "bn-IN"


def test_bulbul_split_and_tag_validation():
    assert validate_emotion_tags("<happy>Hello! [LAUGH]") == ["<happy>", "[LAUGH]"]
    with pytest.raises(BadRequestError):
        validate_emotion_tags("<unknown>Hello")

    long_story = " ".join(["This is sentence number one about Jaipur." for _ in range(30)])
    chunks = split_text_for_bulbul(long_story, max_chars=500)
    assert len(chunks) >= 2
    assert all(len(c) <= 500 for c in chunks)


def test_saaras_maps_real_timestamps_only():
    svc = SaarasService(_settings())
    mock_resp = _mock_response(
        200,
        {
            "transcript": "मैं जयपुर गया था।",
            "language_code": "hi-IN",
            "request_id": "req-1",
            "timestamps": {
                "words": ["मैं", "जयपुर", "गया", "था।"],
                "start_time_seconds": [0.0, 0.4, 0.9, 1.3],
                "end_time_seconds": [0.4, 0.9, 1.3, 1.7],
            },
        },
    )
    with patch("services.saaras.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_resp
        res = svc.transcribe(b"RIFF...", mode="verbatim", language_code="hi-IN")
    assert res.language == "hi-IN"
    assert res.verbatim_transcript == "मैं जयपुर गया था।"
    assert len(res.segments) == 1
    assert res.segments[0]["start_seconds"] == 0.0
    assert res.segments[0]["end_seconds"] == 1.7


def test_saaras_without_key_raises_503():
    svc = SaarasService(_settings(api_key=""))
    with pytest.raises(ServiceUnavailableError):
        svc.transcribe(b"abc")


def test_mayura_skips_same_language_and_calls_api_when_different():
    svc = MayuraService(_settings())
    same = svc.translate("Hello", source_language_code="en-IN", target_language_code="en-IN")
    assert same.translated_text == "Hello"

    mock_resp = _mock_response(
        200,
        {"translated_text": "जयपुर कहाँ है?", "source_language_code": "en-IN"},
    )
    with patch("services.mayura.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_resp
        diff = svc.translate("Where is Jaipur?", source_language_code="en-IN", target_language_code="hi-IN")
    assert diff.translated_text == "जयपुर कहाँ है?"


def test_llm_complete_json():
    svc = SarvamLLMService(_settings())
    mock_resp = _mock_response(
        200,
        {
            "id": "chat-1",
            "choices": [{"message": {"content": '{"question": "What happened next?", "language": "en-IN"}'}}],
        },
    )
    with patch("services.sarvam_llm.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.post.return_value = mock_resp
        data, meta = svc.complete_json(system_prompt="sys", user_prompt="usr")
    assert data["question"] == "What happened next?"
    assert meta.request_id == "chat-1"


def test_voice_cloning_and_bulbul_http_adapters():
    import base64

    from tests.conftest import make_dummy_wav

    b64_wav = base64.b64encode(make_dummy_wav()).decode("ascii")

    vc = VoiceCloningService(_settings())
    with patch("services.voice_cloning.httpx.Client") as mock_client_cls:
        client = mock_client_cls.return_value.__enter__.return_value
        client.post.return_value = _mock_response(200, {"data": {"voice_id": "v-123"}})
        created = vc.create_voice(b"wav", name="Dadaji")
        assert created.voice_id == "v-123"

        with patch("services.audio.httpx.Client") as audio_cls:
            stream = audio_cls.return_value.stream
            stream.return_value.__enter__.return_value = MagicMock(status_code=200, iter_bytes=lambda: iter([b"\0\0" * 100]))
            synth = vc.synthesize(voice_id="v-123", text="Namaste")
        assert len(synth.audio_bytes) > 0

        client.delete.return_value = _mock_response(204, {})
        assert vc.delete_voice("v-123") == "deleted"

    bulbul = BulbulProService(_settings())
    with patch("services.bulbul_pro.httpx.Client") as mock_client_cls:
        client = mock_client_cls.return_value.__enter__.return_value
        client.post.return_value = _mock_response(
            200,
            {"audios": [b64_wav], "request_id": "b-1", "warnings": []},
        )
        nar = bulbul.synthesize("<happy>नमस्ते! [LAUGH]", language_code="hi-IN", speaker="shubh_hi_stories_mixed")
        assert nar.model == "bulbul:v4-pro"
        assert nar.request_ids == ["b-1"]
        assert len(nar.audio_bytes) > 0
