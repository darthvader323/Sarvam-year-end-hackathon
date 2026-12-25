from typing import Any

from core.logging import request_id_ctx


def ok(data: Any, *, meta_extra: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {"request_id": request_id_ctx.get()}
    if meta_extra:
        meta.update(meta_extra)
    return {"data": data, "meta": meta}


def paginated(
    items: list[Any],
    *,
    page: int,
    limit: int,
    total: int,
) -> dict[str, Any]:
    has_next = (page * limit) < total
    return {
        "data": items,
        "meta": {
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "has_next": has_next,
            },
            "request_id": request_id_ctx.get(),
        },
    }
