"""Small thread-safe bounded TTL cache for cross-region read acceleration.

Every caller MUST run authorization checks before reading from this cache.
Keys for tenant-scoped data must include profile_id (and filter params).
"""

from __future__ import annotations

import threading
import time
from typing import Any


class TTLCache:
    """In-memory bounded TTL cache using monotonic timestamps."""

    def __init__(self, max_entries: int = 1024) -> None:
        self._max_entries = max(1, max_entries)
        self._lock = threading.RLock()
        self._entries: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                return None
            expires_at, value = item
            if expires_at <= now:
                self._entries.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        expires_at = time.monotonic() + ttl_seconds
        with self._lock:
            if len(self._entries) >= self._max_entries and key not in self._entries:
                self._evict_expired_or_oldest(time.monotonic())
            self._entries[key] = (expires_at, value)

    def delete(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def invalidate_prefix(self, prefix: str) -> int:
        with self._lock:
            victims = [k for k in self._entries if k.startswith(prefix)]
            for k in victims:
                self._entries.pop(k, None)
            return len(victims)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def _evict_expired_or_oldest(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._entries.items() if exp <= now]
        for k in expired:
            self._entries.pop(k, None)
        if len(self._entries) >= self._max_entries:
            oldest_key = min(self._entries, key=lambda k: self._entries[k][0])
            self._entries.pop(oldest_key, None)


# Standard TTLs (seconds)
PROFILE_STATS_TTL_SECONDS = 60.0
TIMELINE_TTL_SECONDS = 45.0
VOICE_METADATA_TTL_SECONDS = 300.0
MAX_SIGNED_URL_CACHE_SECONDS = 240.0


def profile_stats_key(profile_id: str) -> str:
    return f"profile_stats:{profile_id}"


def timeline_prefix(profile_id: str) -> str:
    return f"timeline:{profile_id}:"


def timeline_key(
    profile_id: str,
    category: str | None,
    period: str | None,
    verification_status: str | None,
) -> str:
    return f"timeline:{profile_id}:{category or ''}:{period or ''}:{verification_status or ''}"


def voices_key(profile_id: str) -> str:
    return f"voices:{profile_id}"


def signed_url_prefix(profile_id: str) -> str:
    return f"signed_url:{profile_id}:"


def signed_url_key(profile_id: str, bucket: str, path: str) -> str:
    return f"signed_url:{profile_id}:{bucket}:{path}"
