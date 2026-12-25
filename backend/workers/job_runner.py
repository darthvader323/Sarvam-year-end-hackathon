from __future__ import annotations

import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from core.config import Settings
from core.errors import AppError
from core.logging import get_logger
from models.enums import JobStatus, JobType
from repositories.base import DataRepository

logger = get_logger(__name__)

JobHandler = Callable[[dict[str, Any]], dict[str, Any]]
CancelReconciler = Callable[[dict[str, Any]], None]

_UNIQUE_VIOLATION_MARKERS = ("duplicate key", "unique constraint", "23505", "already exists")
_TRANSIENT_INFRA_EXCEPTIONS = (
    httpx.TimeoutException,
    httpx.NetworkError,
    ConnectionError,
    TimeoutError,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_unique_violation(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(marker in msg for marker in _UNIQUE_VIOLATION_MARKERS)


def _backoff_seconds(attempt: int, base: float, cap: float) -> float:
    if base <= 0:
        return 0.0
    delay = min(cap, base * (2 ** max(0, attempt - 1)))
    return delay * random.uniform(0.8, 1.2)


class _LeaseHeartbeat:
    """Renews a claimed job's lease and marks lease_lost if renewal cannot be confirmed before expiry."""

    def __init__(
        self,
        *,
        repo: DataRepository,
        job_id: str,
        lease_token: str,
        lease_seconds: float,
        interval_seconds: float | None = None,
    ) -> None:
        self.repo = repo
        self.job_id = job_id
        self.lease_token = lease_token
        self.lease_seconds = lease_seconds
        self.interval_seconds = (
            interval_seconds
            if interval_seconds is not None and interval_seconds > 0
            else max(1.0, lease_seconds / 3.0)
        )
        # Track last confirmed lease expiry using monotonic clock (immune to wall-clock jumps)
        self._confirmed_deadline = time.monotonic() + lease_seconds
        self._stop_event = threading.Event()
        self.lease_lost = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name=f"lease-{self.job_id[:8]}",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        next_wait = self.interval_seconds
        while not self._stop_event.wait(next_wait):
            remaining = self._confirmed_deadline - time.monotonic()
            if remaining <= 0:
                self.lease_lost.set()
                logger.warning(
                    "Job lease expired without confirmed renewal",
                    extra={"structured": {"job_id": self.job_id}},
                )
                return

            attempt_started = time.monotonic()
            try:
                renewed = self.repo.renew_job_lease(
                    self.job_id,
                    lease_token=self.lease_token,
                    lease_seconds=self.lease_seconds,
                )
            except Exception as exc:
                remaining_after = self._confirmed_deadline - time.monotonic()
                logger.warning(
                    "Lease renewal attempt failed",
                    extra={
                        "structured": {
                            "job_id": self.job_id,
                            "remaining_seconds": round(max(0.0, remaining_after), 2),
                            "exception_type": type(exc).__name__,
                        }
                    },
                )
                if remaining_after <= 0:
                    self.lease_lost.set()
                    logger.warning(
                        "Job lease marked lost after renewal errors exceeded expiry",
                        extra={"structured": {"job_id": self.job_id}},
                    )
                    return
                # Retry promptly before the last confirmed expiry elapses
                next_wait = min(self.interval_seconds, max(0.01, remaining_after / 2.0))
                continue

            if not renewed:
                self.lease_lost.set()
                logger.warning(
                    "Execution lost job lease token during execution",
                    extra={"structured": {"job_id": self.job_id}},
                )
                return

            # Advance deadline conservatively from BEFORE the round-trip started
            self._confirmed_deadline = attempt_started + self.lease_seconds
            next_wait = self.interval_seconds


def serialize_job(job: dict[str, Any]) -> dict[str, Any]:
    error_obj = None
    if job.get("error_code") or job.get("error_message"):
        error_obj = {
            "code": job.get("error_code") or "JOB_FAILED",
            "message": job.get("error_message") or "Background job failed.",
        }
    return {
        "job_id": job["job_id"],
        "job_type": job["job_type"],
        "status": job["status"],
        "progress": job.get("progress", 0),
        "result": job.get("result"),
        "error": error_obj,
        "retry_count": job.get("retry_count", 0),
        "created_at": job["created_at"],
        "completed_at": job.get("completed_at"),
    }


class JobRunner:
    """Bounded worker-pool job orchestrator with per-claim UUID fencing tokens."""

    def __init__(
        self,
        repo: DataRepository,
        settings: Settings,
        *,
        worker_id: str | None = None,
        lease_heartbeat_interval: float | None = None,
    ) -> None:
        self.repo = repo
        self.settings = settings
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self._lease_heartbeat_interval = lease_heartbeat_interval
        self._handlers: dict[str, JobHandler] = {}
        self._cancel_reconciler: CancelReconciler | None = None
        self._run_inline = False
        self._executor: ThreadPoolExecutor | None = None

    def _get_executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self.settings.job_worker_concurrency,
                thread_name_prefix="tlh-worker",
            )
        return self._executor

    def shutdown(self, wait: bool = True) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=wait, cancel_futures=False)
            self._executor = None

    def register(self, job_type: JobType | str, handler: JobHandler) -> None:
        key = job_type.value if isinstance(job_type, JobType) else job_type
        self._handlers[key] = handler

    def set_cancel_reconciler(self, reconciler: CancelReconciler) -> None:
        self._cancel_reconciler = reconciler

    def reconcile_cancelled(self, job: dict[str, Any]) -> None:
        if self._cancel_reconciler is None:
            return
        try:
            self._cancel_reconciler(job)
        except Exception as exc:
            logger.warning(
                "Failed to reconcile cancelled job resource",
                extra={
                    "structured": {
                        "job_id": job.get("job_id"),
                        "job_type": job.get("job_type"),
                        "exception_type": type(exc).__name__,
                    }
                },
            )

    def set_inline_mode(self, inline: bool) -> None:
        self._run_inline = inline

    def recover_stale_jobs(self) -> int:
        """Re-submit queued or lease-expired processing jobs after a process restart."""
        try:
            recoverable = self.repo.list_recoverable_jobs()
        except Exception as exc:
            logger.warning(
                "Could not list recoverable background jobs",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            return 0

        count = 0
        for job in recoverable:
            jid = job["job_id"]
            if self._run_inline:
                self.execute_job(jid)
            else:
                self._get_executor().submit(self.execute_job, jid)
            count += 1
        if count:
            logger.info(
                "Recovered abandoned background jobs",
                extra={"structured": {"recovered_count": count}},
            )
        return count

    def enqueue(
        self,
        *,
        profile_id: str,
        job_type: JobType,
        payload: dict[str, Any],
        created_by: str,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Returns (job_record, was_existing_idempotent_hit)."""
        jt = job_type.value
        if idempotency_key:
            existing = self.repo.find_job_by_idempotency_key(
                profile_id, jt, idempotency_key
            )
            if existing:
                return existing, True

        try:
            job = self.repo.create_job(
                {
                    "profile_id": profile_id,
                    "job_type": jt,
                    "status": JobStatus.QUEUED.value,
                    "progress": 0,
                    "idempotency_key": idempotency_key,
                    "payload": payload,
                    "result": None,
                    "error_code": None,
                    "error_message": None,
                    "retry_count": 0,
                    "max_retries": self.settings.job_max_retries,
                    "cancel_requested": False,
                    "lease_owner": None,
                    "lease_token": None,
                    "lease_expires_at": None,
                    "created_by": created_by,
                }
            )
        except Exception as exc:
            if idempotency_key and _is_unique_violation(exc):
                existing = self.repo.find_job_by_idempotency_key(
                    profile_id, jt, idempotency_key
                )
                if existing:
                    return existing, True
            raise

        if self._run_inline:
            self.execute_job(job["job_id"])
            refreshed = self.repo.get_job(job["job_id"]) or job
            return refreshed, False

        self._get_executor().submit(self.execute_job, job["job_id"])
        return job, False

    def _fenced_update(
        self, job_id: str, lease_token: str, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Update job state ONLY if this execution still holds the exact per-claim lease_token."""
        updated = self.repo.update_job_if_lease_owner(job_id, lease_token, updates)
        if updated is None:
            logger.warning(
                "Skipped job state update because execution no longer owns lease token",
                extra={"structured": {"job_id": job_id, "worker_id": self.worker_id}},
            )
        return updated

    def execute_job(self, job_id: str) -> None:
        job: dict[str, Any] | None = None
        lease_token: str | None = None
        heartbeat: _LeaseHeartbeat | None = None
        retries = 0
        try:
            job = self.repo.get_job(job_id)
            if not job:
                return
            if job.get("cancel_requested") or job.get("status") == JobStatus.CANCELLED.value:
                if job.get("status") == JobStatus.QUEUED.value and not job.get("lease_token"):
                    self.repo.update_job(
                        job_id,
                        {
                            "status": JobStatus.CANCELLED.value,
                            "lease_owner": None,
                            "lease_token": None,
                            "lease_expires_at": None,
                            "completed_at": _utc_now(),
                        },
                    )
                    self.reconcile_cancelled(job)
                return

            handler = self._handlers.get(job["job_type"])
            if not handler:
                self.repo.update_job(
                    job_id,
                    {
                        "status": JobStatus.FAILED.value,
                        "error_code": "MISSING_JOB_HANDLER",
                        "error_message": "No worker handler registered for this job type.",
                        "lease_owner": None,
                        "lease_token": None,
                        "lease_expires_at": None,
                        "completed_at": _utc_now(),
                    },
                )
                return

            # Atomic claim returns a unique per-claim UUID lease_token (even for same worker_id)
            claimed = self.repo.claim_job(
                job_id,
                worker_id=self.worker_id,
                lease_seconds=self.settings.job_lease_seconds,
            )
            if not claimed or not claimed.get("lease_token"):
                return
            lease_token = str(claimed["lease_token"])
            job = claimed

            heartbeat = _LeaseHeartbeat(
                repo=self.repo,
                job_id=job_id,
                lease_token=lease_token,
                lease_seconds=self.settings.job_lease_seconds,
                interval_seconds=self._lease_heartbeat_interval,
            )
            heartbeat.start()

            max_retries = int(job.get("max_retries", self.settings.job_max_retries))
            retries = int(job.get("retry_count", 0))

            while True:
                if heartbeat.lease_lost.is_set():
                    return

                current = self.repo.get_job(job_id)
                if not current or current.get("lease_token") != lease_token:
                    return
                if current.get("cancel_requested"):
                    cancelled = self._fenced_update(
                        job_id,
                        lease_token,
                        {
                            "status": JobStatus.CANCELLED.value,
                            "lease_owner": None,
                            "lease_token": None,
                            "lease_expires_at": None,
                            "completed_at": _utc_now(),
                        },
                    )
                    if cancelled is not None:
                        self.reconcile_cancelled(cancelled)
                    return

                try:
                    result = handler(job["payload"])

                    if heartbeat.lease_lost.is_set():
                        return

                    # Re-check cancellation & exact lease_token AFTER handler returns
                    post = self.repo.get_job(job_id)
                    if not post or post.get("lease_token") != lease_token:
                        return
                    if post.get("cancel_requested"):
                        cancelled = self._fenced_update(
                            job_id,
                            lease_token,
                            {
                                "status": JobStatus.CANCELLED.value,
                                "lease_owner": None,
                                "lease_token": None,
                                "lease_expires_at": None,
                                "completed_at": _utc_now(),
                            },
                        )
                        if cancelled is not None:
                            self.reconcile_cancelled(cancelled)
                        return

                    self._fenced_update(
                        job_id,
                        lease_token,
                        {
                            "status": JobStatus.COMPLETED.value,
                            "progress": 100,
                            "result": result,
                            "error_code": None,
                            "error_message": None,
                            "lease_owner": None,
                            "lease_token": None,
                            "lease_expires_at": None,
                            "completed_at": _utc_now(),
                        },
                    )
                    return
                except AppError as exc:
                    is_transient = exc.status_code in (429, 502, 503, 504)
                    if is_transient and retries < max_retries:
                        retries += 1
                        if self._fenced_update(job_id, lease_token, {"retry_count": retries}) is None:
                            return
                        delay = _backoff_seconds(
                            retries,
                            self.settings.job_retry_base_delay_seconds,
                            self.settings.job_retry_max_delay_seconds,
                        )
                        if delay > 0 and heartbeat.lease_lost.wait(delay):
                            return
                        if not self.repo.renew_job_lease(
                            job_id,
                            lease_token=lease_token,
                            lease_seconds=self.settings.job_lease_seconds,
                        ):
                            return
                        continue

                    self._fenced_update(
                        job_id,
                        lease_token,
                        {
                            "status": JobStatus.FAILED.value,
                            "error_code": exc.code,
                            "error_message": exc.message,
                            "retry_count": retries,
                            "lease_owner": None,
                            "lease_token": None,
                            "lease_expires_at": None,
                            "completed_at": _utc_now(),
                        },
                    )
                    logger.warning(
                        "Background job failed",
                        extra={
                            "structured": {
                                "job_id": job_id,
                                "job_type": job["job_type"],
                                "error_code": exc.code,
                                "retries": retries,
                            }
                        },
                    )
                    return
                except _TRANSIENT_INFRA_EXCEPTIONS as exc:
                    if retries < max_retries:
                        retries += 1
                        if self._fenced_update(job_id, lease_token, {"retry_count": retries}) is None:
                            return
                        delay = _backoff_seconds(
                            retries,
                            self.settings.job_retry_base_delay_seconds,
                            self.settings.job_retry_max_delay_seconds,
                        )
                        if delay > 0 and heartbeat.lease_lost.wait(delay):
                            return
                        if not self.repo.renew_job_lease(
                            job_id,
                            lease_token=lease_token,
                            lease_seconds=self.settings.job_lease_seconds,
                        ):
                            return
                        continue

                    self._fenced_update(
                        job_id,
                        lease_token,
                        {
                            "status": JobStatus.FAILED.value,
                            "error_code": "JOB_TRANSIENT_EXHAUSTED",
                            "error_message": "Processing failed after multiple retries.",
                            "retry_count": retries,
                            "lease_owner": None,
                            "lease_token": None,
                            "lease_expires_at": None,
                            "completed_at": _utc_now(),
                        },
                    )
                    logger.error(
                        "Background job exhausted transient retries",
                        extra={
                            "structured": {
                                "job_id": job_id,
                                "job_type": job["job_type"],
                                "exception_type": type(exc).__name__,
                                "retries": retries,
                            }
                        },
                    )
                    return
        except Exception as exc:
            logger.error(
                "Background job crashed unexpectedly",
                extra={
                    "structured": {
                        "job_id": job_id,
                        "job_type": job.get("job_type") if job else "unknown",
                        "exception_type": type(exc).__name__,
                    }
                },
            )
            if lease_token is not None:
                try:
                    self._fenced_update(
                        job_id,
                        lease_token,
                        {
                            "status": JobStatus.FAILED.value,
                            "error_code": "JOB_INTERNAL_ERROR",
                            "error_message": "An unexpected error occurred during processing.",
                            "retry_count": retries,
                            "lease_owner": None,
                            "lease_token": None,
                            "lease_expires_at": None,
                            "completed_at": _utc_now(),
                        },
                    )
                except Exception:
                    pass
            return
        finally:
            if heartbeat is not None:
                heartbeat.stop()
