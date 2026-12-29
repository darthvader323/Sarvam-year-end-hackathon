from __future__ import annotations

import concurrent.futures
import time
from unittest.mock import patch

from starlette.requests import Request

from core.cache import TTLCache, profile_stats_key, timeline_key, voices_key
from core.middleware import RateLimitMiddleware
from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording


def test_ttl_cache_expiry_eviction_and_thread_safety():
    cache = TTLCache(max_entries=3)
    cache.set("a", 1, ttl_seconds=0.05)
    assert cache.get("a") == 1
    time.sleep(0.07)
    assert cache.get("a") is None

    cache.set("p:1", "v1", ttl_seconds=10)
    cache.set("p:2", "v2", ttl_seconds=10)
    cache.set("q:1", "v3", ttl_seconds=10)
    cache.set("q:2", "v4", ttl_seconds=10)  # evicts oldest
    assert cache.invalidate_prefix("p:") >= 1
    assert cache.get("p:1") is None
    assert cache.get("p:2") is None

    def writer(i: int):
        cache.set(f"t:{i % 3}", i, ttl_seconds=5)
        return cache.get(f"t:{i % 3}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(writer, range(100)))
    assert len(results) == 100


def test_timeline_batches_entities_caches_and_enforces_auth(test_env):
    client, repo, container = test_env["client"], test_env["repo"], test_env["container"]
    pid = create_profile_with_consent(client, "user-1")
    rid = upload_test_recording(test_env, pid, "user-1")
    owner = auth_headers("user-1")
    client.post(f"/api/v1/recordings/{rid}/transcribe", headers=owner, json={})
    client.post(f"/api/v1/recordings/{rid}/extract-memories", headers=owner, json={})

    # Add a 2nd memory and event to confirm batch lookup runs once for multiple events
    tr = repo.get_latest_transcript_for_recording(rid)
    m2 = repo.create_memory(
        {
            "profile_id": pid,
            "source_recording_id": rid,
            "source_transcript_id": tr["transcript_id"],
            "title": "Second Story",
            "summary": "Another story",
            "category": "family",
            "language": "hi-IN",
            "verification_status": "verified",
            "source_evidence": [],
        }
    )
    repo.create_event(
        {
            "profile_id": pid,
            "memory_id": m2["memory_id"],
            "title": "Family dinner",
            "description": "Dinner together",
            "time_period": "1980s",
            "start_year": 1982,
            "end_year": None,
            "date_certainty": "approximate",
            "category": "family",
            "verification_status": "verified",
        }
    )

    with patch.object(repo, "list_entities_for_memories", wraps=repo.list_entities_for_memories) as batch_spy:
        r1 = client.get(f"/api/v1/timeline/{pid}", headers=owner)
        assert r1.status_code == 200
        assert len(r1.json()["data"]["events"]) >= 2
        assert batch_spy.call_count == 1

        # Second call hits timeline cache (0 extra entity batch lookups)
        r2 = client.get(f"/api/v1/timeline/{pid}", headers=owner)
        assert r2.status_code == 200
        assert r2.json()["data"] == r1.json()["data"]
        assert batch_spy.call_count == 1

    # Unauthorized user STILL gets 403 even when cache is warm!
    denied = client.get(f"/api/v1/timeline/{pid}", headers=auth_headers("stranger"))
    assert denied.status_code == 403

    # Updating/verifying/deleting a memory invalidates the timeline cache
    assert container.cache.get(timeline_key(pid, None, None, None)) is not None
    client.patch(f"/api/v1/memories/{m2['memory_id']}", headers=owner, json={"title": "Updated Story"})
    assert container.cache.get(timeline_key(pid, None, None, None)) is None


def test_profile_detail_avoids_duplicate_role_lookup_and_caches_stats(test_env):
    client, repo, container = test_env["client"], test_env["repo"], test_env["container"]
    pid = create_profile_with_consent(client, "user-1")
    owner = auth_headers("user-1")

    with patch.object(repo, "get_member_role", wraps=repo.get_member_role) as role_spy, \
         patch.object(repo, "count_profile_memories", wraps=repo.count_profile_memories) as mem_cnt_spy:
        r1 = client.get(f"/api/v1/profiles/{pid}", headers=owner)
        assert r1.status_code == 200
        assert r1.json()["data"]["role"] == "owner"
        assert role_spy.call_count == 1
        assert mem_cnt_spy.call_count == 1

        r2 = client.get(f"/api/v1/profiles/{pid}", headers=owner)
        assert r2.status_code == 200
        assert mem_cnt_spy.call_count == 1  # served from profile_stats cache
        assert container.cache.get(profile_stats_key(pid)) is not None


def test_voices_list_checks_consent_once_caches_and_invalidates_on_revoke(test_env):
    client, repo, container = test_env["client"], test_env["repo"], test_env["container"]
    pid = create_profile_with_consent(client, "user-1", voice_consent=True)
    owner = auth_headers("user-1")

    for i in range(2):
        repo.create_voice_profile(
            {
                "profile_id": pid,
                "source_recording_id": None,
                "display_name": f"Voice {i}",
                "provider": "sarvam",
                "sarvam_voice_id": f"sv-{i}",
                "language": "hi-IN",
                "status": "approved",
                "approved": True,
                "test_audio_storage_path": f"profiles/{pid}/voices/{i}/test.wav",
                "created_by": "user-1",
            }
        )

    with patch.object(repo, "has_active_consent", wraps=repo.has_active_consent) as consent_spy, \
         patch.object(container.storage, "create_signed_download_url", wraps=container.storage.create_signed_download_url) as sign_spy:
        r1 = client.get(f"/api/v1/voices?profile_id={pid}", headers=owner)
        assert r1.status_code == 200
        assert len(r1.json()["data"]) == 2
        assert consent_spy.call_count == 1
        assert sign_spy.call_count == 2

        # Second call reuses cached voice metadata AND signed URLs
        r2 = client.get(f"/api/v1/voices?profile_id={pid}", headers=owner)
        assert r2.status_code == 200
        assert sign_spy.call_count == 2
        assert container.cache.get(voices_key(pid)) is not None

    # Revoking voice consent clears both voice metadata and signed URL caches immediately
    assert client.delete(f"/api/v1/profiles/{pid}/consent/voice_cloning", headers=owner).status_code == 204
    assert container.cache.get(voices_key(pid)) is None


def test_rate_limiter_trusted_proxy_and_spoofed_bearer_protection():
    # Chain model: [spoofed_by_client, real_client_ip, apigw_egress_ip]
    # Direct TCP peer (request.client.host) is the ALB private IP (10.0.0.2).
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/profiles",
        "headers": [(b"x-forwarded-for", b"9.9.9.9, 203.0.113.5, 10.0.0.1")],
        "client": ("10.0.0.2", 12345),
    }
    req = Request(scope)
    # 0 trusted proxies -> ignore XFF completely, use socket peer
    assert RateLimitMiddleware._resolve_client_ip(req, trusted_proxy_hops=0) == "10.0.0.2"
    # 1 trusted proxy (ALB only) -> rightmost entry appended by ALB
    assert RateLimitMiddleware._resolve_client_ip(req, trusted_proxy_hops=1) == "10.0.0.1"
    # 2 trusted proxies (API Gateway -> ALB) -> real client IP, ignores spoofed 9.9.9.9
    assert RateLimitMiddleware._resolve_client_ip(req, trusted_proxy_hops=2) == "203.0.113.5"
    # 3 trusted proxies -> leftmost entry
    assert RateLimitMiddleware._resolve_client_ip(req, trusted_proxy_hops=3) == "9.9.9.9"
    # Fewer hops than trusted_proxy_hops -> fall back to socket peer (never trust spoofed value)
    assert RateLimitMiddleware._resolve_client_ip(req, trusted_proxy_hops=4) == "10.0.0.2"


def test_shutdown_drains_executors_before_closing_http_clients(test_env):
    from main import create_app
    from fastapi.testclient import TestClient

    order: list[str] = []
    container = test_env["container"]
    orig_job_shutdown = container.job_runner.shutdown
    orig_db_shutdown = container.db_pool.shutdown

    def track_job(wait: bool = True):
        order.append(f"job_runner:{wait}")
        return orig_job_shutdown(wait=wait)

    def track_db(wait: bool = True):
        order.append(f"db_pool:{wait}")
        return orig_db_shutdown(wait=wait)

    def track_close():
        order.append("close_pooled_clients")

    app = create_app(test_env["settings"], container=container)
    with patch.object(container.job_runner, "shutdown", side_effect=track_job), \
         patch.object(container.db_pool, "shutdown", side_effect=track_db), \
         patch("main.close_pooled_clients", side_effect=track_close):
        with TestClient(app):
            pass

    assert order == ["job_runner:True", "db_pool:True", "close_pooled_clients"]
