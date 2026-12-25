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
    from supabase import create_client

    client = create_client(settings.supabase_url, settings.supabase_service_role_key)
    logger.info("Supabase client initialized")
    return client
