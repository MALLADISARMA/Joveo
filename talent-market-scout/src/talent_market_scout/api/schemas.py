"""Validated HTTP request and response contracts."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchRequest(APIModel):
    role: str = Field(min_length=2, max_length=120)
    location: str = Field(min_length=2, max_length=120)
    max_results: int = Field(default=50, ge=1, le=100)
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("role", "location")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 2:
            raise ValueError("must contain at least two non-whitespace characters")
        return normalized

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else None


class ResumeRequest(APIModel):
    answers: dict[str, str] = Field(min_length=1, max_length=10)

    @field_validator("answers")
    @classmethod
    def validate_answers(cls, answers: dict[str, str]) -> dict[str, str]:
        normalized: dict[str, str] = {}
        for key, value in answers.items():
            field_name = key.strip()
            answer = " ".join(value.split())
            if not field_name or len(field_name) > 40 or len(answer) > 240:
                raise ValueError("clarification answer has an invalid field or length")
            normalized[field_name] = answer
        return normalized


class ExecutionAccepted(APIModel):
    execution_id: str
    status: Literal["queued"]
    status_url: str


class ExecutionEvent(APIModel):
    event_id: int
    stage: str
    status: str
    message: str
    created_at: datetime


class ClarificationQuestion(APIModel):
    field: str
    question: str


class ExecutionStatus(APIModel):
    execution_id: str
    status: Literal["queued", "running", "awaiting_input", "completed", "failed"]
    stage: str
    role: str
    location: str
    target_postings: int
    unique_postings: int
    duplicates_removed: int
    api_calls: int
    retry_count: int
    current_batch: int
    total_batches: int
    created_at: datetime
    updated_at: datetime
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    clarification_questions: list[ClarificationQuestion] = Field(default_factory=list)
    events: list[ExecutionEvent] = Field(default_factory=list)


class JobRecord(APIModel):
    posting_id: str
    title: str
    employer: str | None = None
    location: str | None = None
    description: str | None = None
    snippet: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    skills: list[str] = Field(default_factory=list)
    job_type: str | None = None
    category: str | None = None
    created_at: str | None = None
    source: str
    posting_url: str


class JobPage(APIModel):
    execution_id: str
    page: int
    page_size: int
    total: int
    jobs: list[JobRecord]


class ReportSummary(APIModel):
    report_id: str
    execution_id: str
    format: Literal["json", "markdown"]
    role: str
    location: str
    generated_at: datetime
    analyzed_postings: int


class ReportContent(ReportSummary):
    content: str


class ActivitySummary(APIModel):
    execution_id: str
    role: str
    location: str
    status: str
    stage: str
    unique_postings: int
    created_at: datetime


class DashboardSummary(APIModel):
    total_executions: int
    completed_executions: int
    total_unique_postings: int
    average_salary_by_currency: dict[str, float] = Field(default_factory=dict)
    top_locations: list[dict[str, Any]] = Field(default_factory=list)
    role_distribution: list[dict[str, Any]] = Field(default_factory=list)
    top_skills: list[dict[str, Any]] = Field(default_factory=list)
    recent_activity: list[ActivitySummary] = Field(default_factory=list)
    latest_reports: list[ReportSummary] = Field(default_factory=list)


class SettingsResponse(APIModel):
    app_name: str
    version: str
    api_status: Literal["ok"]
    adzuna_configured: bool
    llm_configured: bool
    live_llm_enabled: bool
    llm_model: str | None = None
    default_country: str
    persistence: Literal["sqlite"]
    checkpointing: Literal["in-memory"]


class APIError(APIModel):
    error: str
    detail: str


class InsightsResponse(APIModel):
    execution_id: str
    market_statistics: dict[str, Any] | None = None
    brief: dict[str, Any] | None = None


class EventsResponse(APIModel):
    execution_id: str
    events: list[ExecutionEvent]


class HealthResponse(APIModel):
    status: Literal["ok"]
    database: Literal["ok"]


class SearchFilters(APIModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    location: str | None = Field(default=None, max_length=120)
    company: str | None = Field(default=None, max_length=120)
    skill: str | None = Field(default=None, max_length=100)
    keyword: str | None = Field(default=None, max_length=120)
    minimum_salary: float | None = Field(default=None, ge=0)
    maximum_salary: float | None = Field(default=None, ge=0)
    sort: Literal["newest", "salary_high", "salary_low", "title"] = "newest"

    @model_validator(mode="after")
    def validate_salary_range(self):
        if (
            self.minimum_salary is not None
            and self.maximum_salary is not None
            and self.minimum_salary > self.maximum_salary
        ):
            raise ValueError("minimum_salary cannot exceed maximum_salary")
        return self
