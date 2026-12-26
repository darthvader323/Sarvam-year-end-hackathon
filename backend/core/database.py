from typing import Any

from core.config import Settings
from core.logging import get_logger

logger = get_logger(__name__)


def create_supabase_client(settings: Settings) -> Any:
    """Create a Supabase client using the backend-only service role key."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required when STORAGE_BACKEND=supabase."
        )
    import httpx
    from supabase import ClientOptions, create_client

    # HTTP/1.1: background jobs and requests share this client across threads, and a
    # shared HTTP/2 connection drops with RemoteProtocolError under that load.
    client = create_client(
        settings.supabase_url,
        settings.supabase_service_role_key,
        options=ClientOptions(
            httpx_client=httpx.Client(http2=False, timeout=60.0, follow_redirects=True)
        ),
    )
    logger.info("Supabase client initialized")
    return client
