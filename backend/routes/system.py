from fastapi import APIRouter, Depends

from core.deps import AppContainer, get_container
from core.errors import ServiceUnavailableError
from core.responses import ok

router = APIRouter(tags=["System"])


@router.get("/health")
def health_check(container: AppContainer = Depends(get_container)):
    """Unauthenticated liveness probe."""
    return ok(
        {
            "status": "ok",
            "service": container.settings.app_name,
            "version": container.settings.app_version,
            "environment": container.settings.app_env,
        }
    )


@router.get("/ready")
def readiness_check(container: AppContainer = Depends(get_container)):
    """Unauthenticated dependency readiness probe."""
    db_ok = container.repo.ping()
    if not db_ok:
        raise ServiceUnavailableError(
            code="DATABASE_UNAVAILABLE",
            message="Primary database dependency is not ready.",
            details={"database": "down"},
        )
    return ok(
        {
            "status": "ready",
            "database": "ok",
            "storage_backend": container.settings.effective_storage_backend,
            "sarvam_configured": container.settings.sarvam_configured,
        }
    )
