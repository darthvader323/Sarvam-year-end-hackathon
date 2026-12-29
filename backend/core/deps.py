from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from fastapi import Depends, Request

from core.cache import TTLCache
from core.config import Settings
from core.database import create_supabase_client
from core.errors import ConflictError, NotFoundError
from core.security import AuthenticatedUser, ensure_role, get_current_user
from models.enums import FamilyRole, ProfileStatus
from repositories.base import DataRepository
from repositories.memory_repo import InMemoryRepository
from repositories.supabase_repo import SupabaseRepository
from services.embeddings import EmbeddingService
from services.bulbul_pro import BulbulProService
from services.chat import GroundedChatService
from services.deletion import DeletionService
from services.document_ai import DocumentAIService
from services.interview import InterviewService
from services.mayura import MayuraService
from services.memory_extraction import MemoryExtractionService
from services.retrieval import RetrievalService
from services.saaras import SaarasService
from services.sarvam_llm import SarvamLLMService
from services.storage import InMemoryStorageService, StorageService, SupabaseStorageService
from services.voice_cloning import VoiceCloningService
from workers.handlers import register_job_handlers
from workers.job_runner import JobRunner


@dataclass
class AppContainer:
    settings: Settings
    repo: DataRepository
    storage: StorageService
    saaras: SaarasService
    llm: SarvamLLMService
    mayura: MayuraService
    voice_cloning: VoiceCloningService
    bulbul: BulbulProService
    extraction: MemoryExtractionService
    retrieval: RetrievalService
    interview: InterviewService
    chat: GroundedChatService
    deletion: DeletionService
    job_runner: JobRunner
    cache: TTLCache = field(default_factory=TTLCache)
    db_pool: ThreadPoolExecutor = field(
        default_factory=lambda: ThreadPoolExecutor(max_workers=16, thread_name_prefix="db-io")
    )


def build_container(
    settings: Settings,
    *,
    repo: DataRepository | None = None,
    storage: StorageService | None = None,
    saaras: SaarasService | None = None,
    document_ai: DocumentAIService | None = None,
    llm: SarvamLLMService | None = None,
    mayura: MayuraService | None = None,
    voice_cloning: VoiceCloningService | None = None,
    bulbul: BulbulProService | None = None,
    embeddings: EmbeddingService | None = None,
    inline_jobs: bool | None = None,
) -> AppContainer:
    if repo is None or storage is None:
        if settings.effective_storage_backend == "supabase":
            sb = create_supabase_client(settings)
            repo = repo or SupabaseRepository(sb)
            storage = storage or SupabaseStorageService(sb, settings)
        else:
            repo = repo or InMemoryRepository()
            storage = storage or InMemoryStorageService()

    saaras_svc = saaras or SaarasService(settings)
    llm_svc = llm or SarvamLLMService(settings)
    mayura_svc = mayura or MayuraService(settings)
    vc_svc = voice_cloning or VoiceCloningService(settings)
    bulbul_svc = bulbul or BulbulProService(settings)

    extraction_svc = MemoryExtractionService(repo, llm_svc)
    retrieval_svc = RetrievalService(repo, mayura_svc, settings, embeddings or EmbeddingService(settings))
    interview_svc = InterviewService(repo, llm_svc, mayura_svc)
    chat_svc = GroundedChatService(
        repo=repo,
        retrieval=retrieval_svc,
        llm=llm_svc,
        storage=storage,
        voice_cloning=vc_svc,
        bulbul=bulbul_svc,
        settings=settings,
    )
    deletion_svc = DeletionService(repo, storage, vc_svc, settings)

    runner = JobRunner(repo, settings)
    if inline_jobs is not None:
        runner.set_inline_mode(inline_jobs)
    cache = TTLCache()
    register_job_handlers(
        runner=runner,
        repo=repo,
        storage=storage,
        saaras=saaras_svc,
        document_ai=document_ai or DocumentAIService(settings),
        llm=llm_svc,
        extraction=extraction_svc,
        voice_cloning=vc_svc,
        bulbul=bulbul_svc,
        deletion=deletion_svc,
        settings=settings,
        cache=cache,
    )

    return AppContainer(
        settings=settings,
        repo=repo,
        storage=storage,
        saaras=saaras_svc,
        llm=llm_svc,
        mayura=mayura_svc,
        voice_cloning=vc_svc,
        bulbul=bulbul_svc,
        extraction=extraction_svc,
        retrieval=retrieval_svc,
        interview=interview_svc,
        chat=chat_svc,
        deletion=deletion_svc,
        job_runner=runner,
        cache=cache,
        db_pool=ThreadPoolExecutor(max_workers=16, thread_name_prefix="db-io"),
    )


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def require_profile_access_with_role(
    container: AppContainer,
    profile_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> tuple[dict[str, Any], str]:
    """Fetch profile and member role concurrently to save one cross-region round trip."""
    profile_fut = container.db_pool.submit(container.repo.get_profile, profile_id)
    role_fut = container.db_pool.submit(container.repo.get_member_role, profile_id, user.user_id)
    profile = profile_fut.result()
    role = role_fut.result()
    if not profile:
        raise NotFoundError("PROFILE_NOT_FOUND", "The requested profile could not be found.")
    ensure_role(role, minimum_role)
    if profile.get("status") != ProfileStatus.ACTIVE.value:
        raise ConflictError(
            "PROFILE_DELETING",
            "This profile is currently being deleted and cannot accept new requests.",
        )
    return profile, role


def require_profile_access(
    container: AppContainer,
    profile_id: str,
    user: AuthenticatedUser,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> dict[str, Any]:
    profile, _ = require_profile_access_with_role(container, profile_id, user, minimum_role)
    return profile
