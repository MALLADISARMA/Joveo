"""Normalized job posting model."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class JobPosting(BaseModel):
    """A provider-neutral job advertisement."""

    provider: str
    provider_job_id: str
    title: str
    employer: str | None = None
    location: str | None = None
    description: str | None = None
    snippet: str | None = None
    posting_url: str
    created_at: datetime | str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_raw: str | None = None
    salary_is_predicted: bool | None = None
    job_type: str | None = None
    work_mode: str | None = None
    category: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    original_search_query: str
    deduplication_key: str
