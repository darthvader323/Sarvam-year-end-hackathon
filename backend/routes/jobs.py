from fastapi import APIRouter, Depends

from core.deps import AppContainer, get_container, require_profile_access
from core.errors import ConflictError, NotFoundError
from core.responses import ok
from core.security import AuthenticatedUser, get_current_user
from models.enums import FamilyRole, JobStatus
from workers.job_runner import serialize_job

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


@router.get("/{job_id}")
def get_job(
    job_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    job = container.repo.get_job(job_id)
    if not job:
        raise NotFoundError("JOB_NOT_FOUND", "The requested background job could not be found.")
    require_profile_access(container, job["profile_id"], user, FamilyRole.VIEWER)
    return ok(serialize_job(job))


@router.post("/{job_id}/cancel")
def cancel_job(
    job_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    job = container.repo.get_job(job_id)
    if not job:
        raise NotFoundError("JOB_NOT_FOUND", "The requested background job could not be found.")
    require_profile_access(container, job["profile_id"], user, FamilyRole.EDITOR)
    if job["status"] in (
        JobStatus.COMPLETED.value,
        JobStatus.FAILED.value,
        JobStatus.CANCELLED.value,
    ):
        raise ConflictError(
            "JOB_NOT_CANCELLABLE",
            f"Job in status '{job['status']}' can no longer be cancelled.",
        )
    new_status = (
        JobStatus.CANCELLED.value
        if job["status"] == JobStatus.QUEUED.value
        else job["status"]
    )
    updated = container.repo.update_job(
        job_id,
        {"cancel_requested": True, "status": new_status},
    )
    if new_status == JobStatus.CANCELLED.value and updated:
        container.job_runner.reconcile_cancelled(updated)
    return ok(serialize_job(updated))
