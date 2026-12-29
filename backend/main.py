from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config import Settings, get_settings
from core.deps import AppContainer, build_container
from core.errors import register_exception_handlers
from core.logging import configure_logging
from core.middleware import RateLimitMiddleware, RequestContextMiddleware
from core.security import SupabaseJWTVerifier
from services.audio import close_pooled_clients
from routes import (
    chat,
    consent,
    documents,
    interviews,
    invites,
    members,
    jobs,
    memories,
    narration,
    profiles,
    recordings,
    system,
    timeline,
    voices,
)


def create_app(
    settings: Settings | None = None,
    *,
    container: AppContainer | None = None,
    jwt_verifier: SupabaseJWTVerifier | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    shared_container = container or build_container(cfg)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # Recover any queued or lease-expired processing jobs after restart
        shared_container.job_runner.recover_stale_jobs()
        yield
        # Drain in-flight background jobs and DB pool tasks before closing shared HTTP clients
        # so active requests cannot hit closed-client errors during shutdown.
        shared_container.job_runner.shutdown(wait=True)
        shared_container.db_pool.shutdown(wait=True)
        close_pooled_clients()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description=(
            "Modular monolith backend for THE LAST HUMAN — a multilingual, "
            "evidence-grounded personal legacy platform powered by Sarvam AI."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # Middleware (outermost runs first)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID", "Idempotency-Key"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RateLimitMiddleware, settings=cfg)
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    # Attach shared state
    app.state.container = shared_container
    app.state.jwt_verifier = jwt_verifier or SupabaseJWTVerifier(cfg)

    # Unauthenticated system routes at root (section 5.3 of API contract)
    app.include_router(system.router)

    # Versioned API routes (/api/v1)
    v1 = APIRouter(prefix=cfg.api_v1_prefix)
    v1.include_router(profiles.router)
    v1.include_router(consent.router)
    v1.include_router(recordings.router)
    v1.include_router(documents.router)
    v1.include_router(interviews.router)
    v1.include_router(members.router)
    v1.include_router(invites.router)
    v1.include_router(memories.router)
    v1.include_router(timeline.router)
    v1.include_router(chat.router)
    v1.include_router(voices.router)
    v1.include_router(narration.router)
    v1.include_router(jobs.router)
    app.include_router(v1)

    return app


app = create_app()
