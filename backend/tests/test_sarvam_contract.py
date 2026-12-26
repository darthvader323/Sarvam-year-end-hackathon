"""Request shapes that must match Sarvam's documented API, plus long-audio handling."""

import base64
import json
from unittest.mock import MagicMock, patch

import pytest

from core.config import Settings
from core.errors import UpstreamProviderError
from services.audio import concat_wav, split_wav, wav_duration_seconds
from services.bulbul_pro import BulbulProService, split_text_for_bulbul
from services.saaras import SaarasService
from services.voice_cloning import VoiceCloningService
from tests.conftest import make_dummy_wav


def _settings() -> Settings:
    return Settings(app_env="test", sarvam_api_key="test-key", sarvam_max_retries=0)


def _response(body: dict) -> MagicMock:
    resp = MagicMock(status_code=200, headers={})
    resp.json.return_value = body
    return resp


def test_long_recording_is_split_and_timestamps_are_offset():
    reply = _response({"transcript": "नमस्ते।", "language_code": "hi-IN",
                       "words": [{"text": "नमस्ते।", "start": 1.0, "end": 2.0}]})
    with patch("services.saaras.httpx.Client") as cls:
        post = cls.return_value.__enter__.return_value.post
        post.return_value = reply
        res = SaarasService(_settings()).transcribe(
            make_dummy_wav(duration_seconds=70), mime_type="audio/wav", keyterms=["New Delhi"]
        )
    assert post.call_count == 3
    data = post.call_args.kwargs["data"]
    assert data["timestamp_granularity"] == "word"
    assert json.loads(data["keyterms"]) == ["New Delhi"]
    starts = [s["start_seconds"] for s in res.segments]
    assert starts == sorted(starts) and starts[1] > 19


def test_split_wav_keeps_every_frame():
    pieces = split_wav(make_dummy_wav(duration_seconds=70))
    lengths = [wav_duration_seconds(p) for _, p in pieces]
    assert max(lengths) <= 29 and sum(lengths) == pytest.approx(70)


def test_clone_streams_multipart_and_speaks_the_whole_text():
    text = " ".join(["This is one sentence about Jaipur."] * 60)
    with patch("services.audio.httpx.Client") as cls:
        stream = cls.return_value.stream
        stream.return_value.__enter__.return_value = MagicMock(status_code=200, iter_bytes=lambda: iter([b"\0\0" * 100]))
        audio = VoiceCloningService(_settings()).synthesize(voice_id="v1", text=text).audio_bytes
    assert audio[:4] == b"RIFF"
    assert stream.call_args.args[1].endswith("/voices/clone/stream")
    sent = [c.kwargs["files"]["text"][1] for c in stream.call_args_list]
    assert len(sent) > 1 and all(len(t) <= 1000 for t in sent)
    assert " ".join(sent) == text
    assert all("json" not in c.kwargs for c in stream.call_args_list)


def test_voice_delete_uses_documented_path():
    with patch("services.voice_cloning.httpx.Client") as cls:
        delete = cls.return_value.__enter__.return_value.delete
        delete.return_value = MagicMock(status_code=200)
        VoiceCloningService(_settings()).delete_voice("v1")
    assert delete.call_args.args[0].endswith("/voices/delete/v1")


def test_bulbul_sends_language_code():
    with patch("services.bulbul_pro.httpx.Client") as cls:
        post = cls.return_value.__enter__.return_value.post
        post.return_value = _response({"audios": [base64.b64encode(make_dummy_wav()).decode()]})
        BulbulProService(_settings()).synthesize("नमस्ते", language_code="hi-IN")
    assert post.call_args.kwargs["json"]["language_code"] == "hi-IN"


def test_long_words_and_bad_audio_are_not_silently_dropped():
    assert "".join(split_text_for_bulbul("क" * 1200, max_chars=500)) == "क" * 1200
    with pytest.raises(UpstreamProviderError):
        concat_wav([make_dummy_wav(), b"not audio"])
