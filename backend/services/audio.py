"""Small audio helpers shared by the Sarvam adapters (WAV via stdlib, other formats via ffmpeg)."""

from __future__ import annotations

import array
import io
import shutil
import subprocess
import tempfile
import threading
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from core.errors import UpstreamProviderError


def to_wav(data: bytes, *, sample_rate: int = 16000) -> bytes | None:
    """Convert any audio ffmpeg understands to 16-bit mono WAV. Returns None if it cannot."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp, "input"), Path(tmp, "output.wav")
        source.write_bytes(data)
        try:
            proc = subprocess.run(
                [ffmpeg, "-v", "error", "-y", "-i", str(source), "-ac", "1",
                 "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(target)],
                capture_output=True,
                timeout=120,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None
        if proc.returncode != 0 or not target.exists():
            return None
        return target.read_bytes()


def wav_duration_seconds(data: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            return wf.getnframes() / float(wf.getframerate())
    except (wave.Error, EOFError, ZeroDivisionError):
        return None


def _write_wav(params: wave._wave_params, frames: bytes) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wf:
        wf.setparams(params)
        wf.writeframes(frames)
    return output.getvalue()


def split_wav(data: bytes, *, max_seconds: float = 29.0) -> list[tuple[float, bytes]]:
    """Split 16-bit PCM WAV into (offset_seconds, wav) pieces no longer than max_seconds.

    Each cut is made at the quietest 100 ms in the last third of the window,
    so that words are not sliced in half where a pause is available.
    """
    with wave.open(io.BytesIO(data), "rb") as wf:
        params = wf.getparams()
        frames = wf.readframes(wf.getnframes())

    frame_size = params.nchannels * params.sampwidth
    total = len(frames) // frame_size
    limit = int(max_seconds * params.framerate)
    step = max(1, params.framerate // 10)

    pieces: list[tuple[float, bytes]] = []
    start = 0
    while total - start > limit:
        cut = start + limit
        if params.sampwidth == 2:
            quietest = None
            for pos in range(start + limit * 2 // 3, start + limit - step + 1, step):
                samples = array.array("h", frames[pos * frame_size : (pos + step) * frame_size])
                energy = sum(abs(s) for s in samples)
                if quietest is None or energy <= quietest:  # ties: cut as late as possible
                    quietest, cut = energy, pos + step // 2
        pieces.append(
            (start / params.framerate, _write_wav(params, frames[start * frame_size : cut * frame_size]))
        )
        start = cut
    pieces.append((start / params.framerate, _write_wav(params, frames[start * frame_size :])))
    return pieces


def concat_wav(segments: list[bytes]) -> bytes:
    """Join WAV segments, failing loudly rather than silently dropping any of them."""
    if len(segments) == 1:
        return segments[0]
    params = None
    frames: list[bytes] = []
    try:
        for raw in segments:
            with wave.open(io.BytesIO(raw), "rb") as wf:
                current = wf.getparams()
                if params is None:
                    params = current
                elif current[:3] != params[:3]:
                    raise UpstreamProviderError(
                        code="AUDIO_SEGMENT_MISMATCH",
                        message="Generated audio segments use different formats.",
                    )
                frames.append(wf.readframes(wf.getnframes()))
    except (wave.Error, EOFError) as exc:
        raise UpstreamProviderError(
            code="AUDIO_SEGMENT_INVALID",
            message="Generated audio could not be combined.",
        ) from exc
    return _write_wav(params, b"".join(frames))


# Sample rate asked of every streaming speech endpoint.
PCM_RATE = 24000


def pcm_to_wav(pcm: bytes, *, sample_rate: int = PCM_RATE) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return output.getvalue()


_clients_lock = threading.Lock()
_clients: dict[tuple[Any, float], httpx.Client] = {}


def pooled_client(timeout: float) -> httpx.Client:
    """One kept-alive connection pool per timeout, guarded for safe concurrent creation."""
    key = (httpx.Client, timeout)
    client = _clients.get(key)
    if client is not None:
        return client
    with _clients_lock:
        client = _clients.get(key)
        if client is None:
            client = httpx.Client(
                timeout=timeout,
                limits=httpx.Limits(
                    max_connections=100,
                    max_keepalive_connections=20,
                    keepalive_expiry=60,
                ),
            )
            _clients[key] = client
        return client


def close_pooled_clients() -> None:
    """Close shared outbound HTTP clients cleanly during shutdown."""
    with _clients_lock:
        clients = list(_clients.values())
        _clients.clear()
    for client in clients:
        try:
            client.close()
        except Exception:
            pass


def stream_audio(url: str, *, timeout: float, error_code: str, message: str, **request: Any) -> Iterator[bytes]:
    """POST to a speech endpoint and yield the audio bytes as they arrive."""
    try:
        with pooled_client(timeout).stream("POST", url, **request) as resp:
            if resp.status_code >= 400:
                raise UpstreamProviderError(code=error_code, message=message)
            yield from resp.iter_bytes()
    except httpx.HTTPError as exc:
        raise UpstreamProviderError(code=error_code, message=message) from exc
