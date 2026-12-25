from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import threading
import wave
from typing import Any, Protocol

from core.config import Settings
from core.errors import BadRequestError, UpstreamProviderError
from core.logging import get_logger

logger = get_logger(__name__)

# Supabase's create_signed_upload_url API does not accept a custom expires_in;
# it enforces a server-side 2-hour (7200s) TTL.
SUPABASE_UPLOAD_URL_DEFAULT_EXPIRES_SECONDS = 7200

_MIME_TO_EXT: dict[str, str] = {
    "audio/webm": "webm",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/ogg": "ogg",
    "audio/flac": "flac",
    "audio/aac": "aac",
}

_CANONICAL_MIME: dict[str, str] = {
    "audio/webm": "audio/webm",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "audio/mp4": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/ogg": "audio/ogg",
    "audio/flac": "audio/flac",
    "audio/aac": "audio/aac",
}


def extension_for_mime(mime_type: str) -> str:
    return _MIME_TO_EXT.get(mime_type.lower().strip(), "bin")


def canonical_mime(mime_type: str | None) -> str:
    if not mime_type:
        return ""
    base = mime_type.split(";", 1)[0].lower().strip()
    return _CANONICAL_MIME.get(base, base)


def verify_audio_magic_bytes(data: bytes, expected_mime: str) -> bool:
    """Verify the first bytes of an uploaded file match its declared audio format."""
    if len(data) < 12:
        return False
    canon = canonical_mime(expected_mime)
    if canon == "audio/wav":
        return data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    if canon == "audio/webm":
        return data[:4] == b"\x1a\x45\xdf\xa3"
    if canon == "audio/ogg":
        return data[:4] == b"OggS"
    if canon == "audio/flac":
        return data[:4] == b"fLaC"
    if canon == "audio/mpeg":
        return data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)
    if canon == "audio/mp4":
        return data[4:8] == b"ftyp"
    if canon == "audio/aac":
        return (data[0] == 0xFF and (data[1] & 0xF0) == 0xF0) or data[4:8] == b"ftyp"
    return False


def probe_audio_duration_seconds(data: bytes, mime_type: str) -> float | None:
    """Independently measure audio duration server-side (stdlib for WAV; ffprobe if available)."""
    canon = canonical_mime(mime_type)
    if canon == "audio/wav":
        try:
            with wave.open(io.BytesIO(data), "rb") as wf:
                rate = wf.getframerate()
                frames = wf.getnframes()
                if rate > 0:
                    return round(frames / float(rate), 2)
        except wave.Error:
            return None

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    ext = extension_for_mime(mime_type)
    try:
        with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=True) as tmp:
            tmp.write(data)
            tmp.flush()
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    tmp.name,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return round(float(proc.stdout.strip()), 2)
    except Exception:
        return None
    return None


class StorageService(Protocol):
    def create_signed_upload_url(
        self, bucket: str, path: str, expires_in: int
    ) -> dict[str, Any]: ...
    def create_signed_download_url(
        self, bucket: str, path: str, expires_in: int
    ) -> str: ...
    def object_exists(self, bucket: str, path: str) -> dict[str, Any] | None: ...
    def upload_bytes(self, bucket: str, path: str, data: bytes, content_type: str) -> None: ...
    def download_bytes(self, bucket: str, path: str) -> bytes: ...
    def delete_object(self, bucket: str, path: str) -> bool: ...


class InMemoryStorageService:
    """Private in-memory object store for tests and offline development."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._objects: dict[tuple[str, str], tuple[bytes, str]] = {}

    def create_signed_upload_url(
        self, bucket: str, path: str, expires_in: int
    ) -> dict[str, Any]:
        return {
            "upload_url": f"memory://upload/{bucket}/{path}?expires_in={expires_in}",
            "storage_path": path,
            "expires_in": expires_in,
            "upload_method": "PUT",
        }

    def create_signed_download_url(self, bucket: str, path: str, expires_in: int) -> str:
        return f"memory://download/{bucket}/{path}?expires_in={expires_in}"

    def object_exists(self, bucket: str, path: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._objects.get((bucket, path))
            if not entry:
                return None
            data, content_type = entry
            return {"size": len(data), "content_type": content_type, "path": path}

    def upload_bytes(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        with self._lock:
            self._objects[(bucket, path)] = (bytes(data), content_type)

    def download_bytes(self, bucket: str, path: str) -> bytes:
        with self._lock:
            entry = self._objects.get((bucket, path))
            if not entry:
                raise BadRequestError("STORAGE_OBJECT_NOT_FOUND", "Audio object was not found.")
            return entry[0]

    def delete_object(self, bucket: str, path: str) -> bool:
        with self._lock:
            self._objects.pop((bucket, path), None)
            # Treat already-absent objects as successfully deleted (idempotent retry).
            return True


class SupabaseStorageService:
    """Supabase private Storage adapter using signed URLs only."""

    def __init__(self, client: Any, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def create_signed_upload_url(
        self, bucket: str, path: str, expires_in: int
    ) -> dict[str, Any]:
        try:
            # Supabase storage3 create_signed_upload_url only accepts upsert (no custom expires_in).
            # Report the real server-side TTL (7200s) instead of a misleading configured value.
            res = self.client.storage.from_(bucket).create_signed_upload_url(path)
            upload_url = res.get("signed_url") or res.get("signedURL") or res.get("url")
            if not upload_url:
                raise UpstreamProviderError(
                    code="STORAGE_SIGN_FAILED",
                    message="Could not generate signed upload URL.",
                )
            return {
                "upload_url": upload_url,
                "storage_path": path,
                "expires_in": SUPABASE_UPLOAD_URL_DEFAULT_EXPIRES_SECONDS,
                "upload_method": "PUT",
            }
        except UpstreamProviderError:
            raise
        except Exception as exc:
            logger.error(
                "Failed to create signed upload URL",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UpstreamProviderError(
                code="STORAGE_SIGN_FAILED",
                message="Could not generate signed upload URL.",
            ) from exc

    def create_signed_download_url(self, bucket: str, path: str, expires_in: int) -> str:
        try:
            res = self.client.storage.from_(bucket).create_signed_url(path, expires_in)
            signed = res.get("signedURL") or res.get("signed_url")
            if not signed:
                raise UpstreamProviderError(
                    code="STORAGE_SIGN_FAILED",
                    message="Could not generate signed playback URL.",
                )
            return signed
        except UpstreamProviderError:
            raise
        except Exception as exc:
            logger.error(
                "Failed to create signed playback URL",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UpstreamProviderError(
                code="STORAGE_SIGN_FAILED",
                message="Could not generate signed playback URL.",
            ) from exc

    def object_exists(self, bucket: str, path: str) -> dict[str, Any] | None:
        folder, _, filename = path.rpartition("/")
        try:
            items = self.client.storage.from_(bucket).list(path=folder, options={"search": filename})
            for item in items or []:
                if item.get("name") == filename:
                    meta = item.get("metadata") or {}
                    return {
                        "size": meta.get("size"),
                        "content_type": meta.get("mimetype"),
                        "path": path,
                    }
            return None
        except Exception as exc:
            logger.error(
                "Storage existence check failed",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            # Never disguise a storage outage as a missing file (return 502 instead of 400).
            raise UpstreamProviderError(
                code="STORAGE_CHECK_FAILED",
                message="Could not verify uploaded file with private storage.",
            ) from exc

    def upload_bytes(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        try:
            self.client.storage.from_(bucket).upload(
                path,
                data,
                file_options={"content-type": content_type, "upsert": "true"},
            )
        except Exception as exc:
            logger.error(
                "Failed to upload generated audio to storage",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UpstreamProviderError(
                code="STORAGE_UPLOAD_FAILED",
                message="Could not store generated audio.",
            ) from exc

    def download_bytes(self, bucket: str, path: str) -> bytes:
        try:
            return self.client.storage.from_(bucket).download(path)
        except Exception as exc:
            logger.error(
                "Failed to download object from storage",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UpstreamProviderError(
                code="STORAGE_DOWNLOAD_FAILED",
                message="Could not retrieve audio file from storage.",
            ) from exc

    def delete_object(self, bucket: str, path: str) -> bool:
        try:
            self.client.storage.from_(bucket).remove([path])
            return True
        except Exception as exc:
            msg = str(exc).lower()
            if "not found" in msg or "404" in msg:
                return True
            logger.warning(
                "Failed to delete storage object",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            return False
