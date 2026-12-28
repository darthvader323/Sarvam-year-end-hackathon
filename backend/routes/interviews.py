from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status

from core.deps import AppContainer, get_container, require_profile_access
from core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import ConsentType, FamilyRole, InterviewStatus
from schemas.interviews import InterviewNextQuestionRequest, InterviewStartRequest
from services.interview import get_categories

router = APIRouter(prefix="/interviews", tags=["Interviews"])


@router.get("/categories")
def list_interview_categories(
    language: str | None = Query(default=None, min_length=2, max_length=20),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return ok(get_categories(language=language, mayura=container.mayura))


@router.post("", status_code=status.HTTP_201_CREATED)
def start_interview(
    body: InterviewStartRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, body.profile_id, user, FamilyRole.EDITOR)
    if not container.repo.has_active_consent(body.profile_id, ConsentType.STORY_STORAGE.value):
        raise ForbiddenError(
            "Explicit story_storage consent is required before starting an interview.",
            code="STORY_CONSENT_REQUIRED",
        )
    interview, starter_msg = container.interview.start_interview(
        profile_id=body.profile_id,
        category=body.category,
        language=body.language,
        created_by=user.user_id,
        question=body.question,
    )
    return ok(
        {
            "interview_id": interview["interview_id"],
            "profile_id": interview["profile_id"],
            "category": interview["category"],
            "status": interview["status"],
            "current_question": {
                "question_id": starter_msg["message_id"],
                "text": starter_msg["content"],
            },
        }
    )


@router.get("/{interview_id}")
def get_interview(
    interview_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    interview = container.repo.get_interview(interview_id)
    if not interview:
        raise NotFoundError("INTERVIEW_NOT_FOUND", "The requested interview could not be found.")
    require_profile_access(container, interview["profile_id"], user, FamilyRole.VIEWER)
    messages = container.repo.list_interview_messages(interview_id)
    return ok(
        {
            "interview_id": interview["interview_id"],
            "profile_id": interview["profile_id"],
            "category": interview["category"],
            "language": interview["language"],
            "status": interview["status"],
            "messages": messages,
            "completed_at": interview.get("completed_at"),
            "created_at": interview["created_at"],
        }
    )


@router.post("/{interview_id}/next-question")
def next_interview_question(
    interview_id: str,
    body: InterviewNextQuestionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    interview = container.repo.get_interview(interview_id)
    if not interview:
        raise NotFoundError("INTERVIEW_NOT_FOUND", "The requested interview could not be found.")
    require_profile_access(container, interview["profile_id"], user, FamilyRole.EDITOR)
    if interview["status"] != InterviewStatus.ACTIVE.value:
        raise ConflictError("INTERVIEW_COMPLETED", "This interview has already been completed.")
    if not container.repo.has_active_consent(interview["profile_id"], ConsentType.STORY_STORAGE.value):
        raise ForbiddenError(
            "Explicit story_storage consent is required to continue this interview.",
            code="STORY_CONSENT_REQUIRED",
        )
    if body.recording_id is not None:
        rec = container.repo.get_recording(body.recording_id)
        if not rec or rec["profile_id"] != interview["profile_id"]:
            raise BadRequestError(
                "INVALID_RECORDING",
                "Referenced recording does not belong to this profile.",
            )
    follow_up = container.interview.generate_next_question(
        interview=interview,
        latest_response=body.latest_response,
        language=body.language,
        recording_id=body.recording_id,
    )
    return ok(follow_up)


@router.post("/{interview_id}/complete")
def complete_interview(
    interview_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    interview = container.repo.get_interview(interview_id)
    if not interview:
        raise NotFoundError("INTERVIEW_NOT_FOUND", "The requested interview could not be found.")
    require_profile_access(container, interview["profile_id"], user, FamilyRole.EDITOR)
    now_iso = datetime.now(timezone.utc).isoformat()
    updated = container.repo.update_interview(
        interview_id,
        {"status": InterviewStatus.COMPLETED.value, "completed_at": now_iso},
    )
    return ok(updated)
