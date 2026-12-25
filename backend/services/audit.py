from __future__ import annotations

from typing import Any

from core.logging import request_id_ctx
from repositories.base import DataRepository


def record_audit_event(
    repo: DataRepository,
    *,
    actor_user_id: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    profile_id: str | None = None,
    outcome: str = "success",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist a sanitized audit record without secrets, tokens, or raw audio."""
    return repo.create_audit_log(
        {
            "profile_id": profile_id,
            "actor_user_id": actor_user_id,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "outcome": outcome,
            "request_id": request_id_ctx.get(),
            "metadata": metadata or {},
        }
    )
