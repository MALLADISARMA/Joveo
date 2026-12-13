"""Jobs provider interfaces."""

from typing import Protocol

from pydantic import BaseModel

from ..models.job_posting import JobPosting


class JobsSearchParams(BaseModel):
    country_code: str
    page: int = 1
    results_per_page: int = 20
    what: str
    where: str
    max_days_old: int = 30
    distance_km: int | None = None
    max_pages: int = 1


class ProviderResponse(BaseModel):
    postings: list[JobPosting]
    count: int = 0
    api_calls: int = 1


class ProviderError(RuntimeError):
    """A safe provider error with no credential data."""

    def __init__(self, message: str, *, api_calls: int = 0) -> None:
        super().__init__(message)
        self.api_calls = api_calls


class JobsProvider(Protocol):
    def search(self, params: JobsSearchParams) -> ProviderResponse:
        """Search and return normalized postings."""
