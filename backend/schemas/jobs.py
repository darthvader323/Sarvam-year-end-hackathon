from typing import Any

from pydantic import BaseModel


class JobResponse(BaseModel):
    job_id: str
    job_type: str
    status: str
    progress: int = 0
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    retry_count: int = 0
    created_at: str
    completed_at: str | None = None
