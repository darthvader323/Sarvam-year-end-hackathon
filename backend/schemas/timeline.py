from pydantic import BaseModel


class TimelineEventItem(BaseModel):
    event_id: str
    title: str
    description: str | None = None
    event_date: str | None = None
    time_period: str | None = None
    start_year: int | None = None
    end_year: int | None = None
    date_certainty: str = "unknown"
    category: str | None = None
    people: list[dict] = []
    places: list[dict] = []
    memory_id: str
    verification_status: str = "needs_review"
