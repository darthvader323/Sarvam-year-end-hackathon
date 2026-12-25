from fastapi import APIRouter, Depends, Query

from core.deps import AppContainer, get_container, require_profile_access
from core.errors import NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import FamilyRole

router = APIRouter(tags=["Life Graph & Timeline"])


@router.get("/timeline/{profile_id}")
def get_timeline(
    profile_id: str,
    category: str | None = Query(default=None),
    period: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    events = container.repo.list_events_for_profile(
        profile_id,
        category=category,
        period=period,
        verification_status=verification_status,
    )
    enriched = []
    for ev in events:
        entities = container.repo.list_entities_for_memory(ev["memory_id"])
        enriched.append(
            {
                "event_id": ev["event_id"],
                "profile_id": ev["profile_id"],
                "title": ev["title"],
                "description": ev.get("description"),
                "event_date": ev.get("event_date"),
                "time_period": ev.get("time_period"),
                "start_year": ev.get("start_year"),
                "end_year": ev.get("end_year"),
                "date_certainty": ev.get("date_certainty", "unknown"),
                "category": ev.get("category"),
                "people": [e for e in entities if e.get("entity_type") == "person"],
                "places": [e for e in entities if e.get("entity_type") == "place"],
                "memory_id": ev["memory_id"],
                "verification_status": ev.get("verification_status", "needs_review"),
            }
        )
    return ok({"profile_id": profile_id, "events": enriched})


@router.get("/entities/{profile_id}")
def get_entities(
    profile_id: str,
    entity_type: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    entities = container.repo.list_entities_for_profile(profile_id, entity_type=entity_type)
    return ok({"profile_id": profile_id, "entities": entities})


@router.get("/memories/{memory_id}/events")
def get_memory_events(
    memory_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    mem = container.repo.get_memory(memory_id)
    if not mem:
        raise NotFoundError("MEMORY_NOT_FOUND", "The requested memory could not be found.")
    require_profile_access(container, mem["profile_id"], user, FamilyRole.VIEWER)
    events = container.repo.list_events_for_memory(memory_id)
    return ok(
        {
            "memory_id": memory_id,
            "events": events,
            "source_evidence": mem.get("source_evidence") or [],
        }
    )
