from tests.conftest import auth_headers


def test_health_and_ready_are_public(test_env):
    client = test_env["client"]
    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["data"]["status"] == "ok"
    assert "request_id" in body["meta"]
    assert h.headers.get("X-Request-ID")

    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "ready"
    assert r.json()["data"]["database"] == "ok"


def test_protected_routes_require_auth(test_env):
    client = test_env["client"]
    resp = client.get("/api/v1/profiles")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"


def test_openapi_schema_loads(test_env):
    client = test_env["client"]
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    paths = resp.json()["paths"]
    assert "/api/v1/profiles" in paths
    assert "/api/v1/recordings/{recording_id}/transcribe" in paths
    assert "/api/v1/memories/search" in paths
    assert "/api/v1/chat/conversations/{conversation_id}/messages" in paths
    assert "/api/v1/voices/create" in paths
    assert "/api/v1/narration" in paths
    assert "/api/v1/jobs/{job_id}" in paths
