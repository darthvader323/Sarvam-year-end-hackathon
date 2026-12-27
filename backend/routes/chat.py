from fastapi import APIRouter, Body, Depends, Query, Response, status
from fastapi.responses import StreamingResponse

from core.deps import AppContainer, get_container, require_profile_access
from core.errors import ForbiddenError, BadRequestError, NotFoundError, PayloadTooLargeError
from core.responses import ok, paginated
from core.security import AuthenticatedUser, get_current_user
from models.enums import FamilyRole
from schemas.chat import ChatMessageRequest, CompanionRequest, ConversationCreateRequest
from services.storage import verify_audio_magic_bytes

router = APIRouter(prefix="/chat", tags=["Conversations"])

# A spoken question is at most half a minute of 24 kHz mono WAV.
_MAX_QUESTION_BYTES = 3 * 1024 * 1024


def _get_authorized_conversation(
    container: AppContainer,
    conversation_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> tuple[dict, dict]:
    conv = container.repo.get_conversation(conversation_id)
    if not conv:
        raise NotFoundError(
            "CONVERSATION_NOT_FOUND",
            "The requested conversation could not be found.",
        )
    profile = require_profile_access(container, conv["profile_id"], user, minimum_role)
    # A shared profile is not a shared chat: each person's questions stay their own.
    if conv.get("created_by") != user.user_id:
        raise ForbiddenError("This conversation belongs to someone else.")
    return conv, profile


@router.post("/{profile_id}/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    profile_id: str,
    body: ConversationCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    conv = container.repo.create_conversation(
        {
            "profile_id": profile_id,
            "title": body.title,
            "response_language": body.response_language,
            "created_by": user.user_id,
        }
    )
    return ok(
        {
            "conversation_id": conv["conversation_id"],
            "profile_id": conv["profile_id"],
            "title": conv.get("title"),
            "response_language": conv["response_language"],
            "created_at": conv["created_at"],
        }
    )


@router.post("/{profile_id}/transcribe")
def transcribe_question(
    profile_id: str,
    audio: bytes = Body(..., media_type="audio/wav"),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Turn a spoken question into text. The audio is not stored in the archive."""
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    if len(audio) > _MAX_QUESTION_BYTES:
        raise PayloadTooLargeError("QUESTION_TOO_LONG", "Please ask a shorter question.")
    if not verify_audio_magic_bytes(audio, "audio/wav"):
        raise BadRequestError("INVALID_AUDIO", "The question must be WAV audio.")
    result = container.saaras.transcribe(audio, filename="question.wav", mime_type="audio/wav")
    return ok({"text": result.verbatim_transcript, "language": result.language})


@router.post("/{profile_id}/companion")
def talk_with_companion(
    profile_id: str,
    body: CompanionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    profile = require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    return ok(
        container.chat.companion_reply(
            profile=profile,
            message=body.message,
            history=[line.model_dump() for line in body.history],
            response_language=body.response_language,
            generate_audio=body.generate_audio,
            voice_profile_id=body.voice_profile_id,
            actor_user_id=user.user_id,
        )
    )


@router.get("/{profile_id}/speech/{speech_id}")
def stream_speech(
    profile_id: str,
    speech_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Frames of 16-bit mono PCM at 24 kHz, one per sentence, sent as each is ready."""
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    audio = container.chat.speech(profile_id=profile_id, user_id=user.user_id, speech_id=speech_id)
    # Headers go at once (refusals were raised above), so the listener can skip while waiting.
    return StreamingResponse(audio, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.get("/{profile_id}/conversations")
def list_conversations(
    profile_id: str,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    require_profile_access(container, profile_id, user, FamilyRole.VIEWER)
    items, total = container.repo.list_conversations_for_profile(
        profile_id, page=page, limit=limit, created_by=user.user_id
    )
    return paginated(items, page=page, limit=limit, total=total)


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    conv, _ = _get_authorized_conversation(container, conversation_id, user, FamilyRole.VIEWER)
    messages = container.repo.list_messages_for_conversation(conversation_id)
    enriched = []
    for m in messages:
        sources = (
            container.repo.list_sources_for_message(m["message_id"])
            if m["role"] == "assistant"
            else []
        )
        enriched.append({**m, "sources": sources})
    return ok({**conv, "messages": enriched})


@router.post("/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: str,
    body: ChatMessageRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    conv, profile = _get_authorized_conversation(
        container, conversation_id, user, FamilyRole.VIEWER
    )
    result = container.chat.answer_question(
        conversation=conv,
        profile=profile,
        question=body.message,
        response_language=body.response_language,
        generate_audio=body.generate_audio,
        actor_user_id=user.user_id,
        voice_mode=body.voice_mode,
        voice_profile_id=body.voice_profile_id,
        speaker=body.speaker,
        stream_audio=body.stream_audio,
    )
    return ok(result)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    _get_authorized_conversation(container, conversation_id, user, FamilyRole.EDITOR)
    container.repo.delete_conversation(conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
