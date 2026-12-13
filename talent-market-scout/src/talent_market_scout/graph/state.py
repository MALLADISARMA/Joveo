"""Typed state definitions for the Talent Market Scout graph."""

from typing import Annotated, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

WorkMode = Literal["Remote", "Hybrid", "On-site"]


class ClarificationQuestion(TypedDict):
    """One targeted question presented during human-in-the-loop intake."""

    field: str
    question: str


class JobPosting(TypedDict, total=False):
    """A normalized job posting placeholder for later phases."""

    id: str
    title: str
    location: str
    company: str
    salary_min: float | None
    salary_max: float | None
    currency: str | None
    skills: list[str]
    source_url: str


class SearchPlan(TypedDict, total=False):
    """Serialized jobs-search plan used in graph state."""

    role: str
    location: str
    country_code: str
    seniority: str | None
    work_mode: WorkMode | str | None
    currency: str | None
    title_variants: list[str]
    date_range_days: int
    target_postings: int
    minimum_postings: int
    results_per_page: int
    maximum_pages: int
    search_level: int
    radius_km: int | None


class TalentScoutState(TypedDict):
    """Complete graph state; later phases will fill the search and analysis fields."""

    request_text: str
    role: str | None
    location: str | None
    seniority: str | None
    work_mode: WorkMode | str | None
    currency: str | None
    clarifications: list[ClarificationQuestion]
    clarification_answers: dict[str, str]
    needs_clarification: bool
    intake_complete: bool
    search_plan: SearchPlan | None
    postings: list[dict]
    retry_count: int
    messages: Annotated[list[BaseMessage], add_messages]
    search_attempts: int
    tool_calls_this_attempt: int
    total_api_calls: int
    total_tool_calls: int
    total_api_reported_results: int
    duplicate_posting_count: int
    unique_posting_count: int
    relevant_posting_count: int
    search_status: str
    search_complete: bool
    last_search_error: str | None
    executed_queries: list[str]
    rejected_postings: list[dict]
    relevant_postings: list[dict]
    batch_analyses: list[dict]
    final_brief: dict | None
    analysis_started: bool
    analysis_batch_size: int
    analysis_postings: list[dict]
    analysis_batches: list[dict]
    current_batch_index: int
    failed_analysis_batches: list[str]
    demand_analysis: dict | None
    compensation_analysis: dict | None
    skills_analysis: dict | None
    market_statistics: dict | None
    merged_analysis: dict | None
    confidence_notes: dict
    analysis_status: str
    analysis_errors: list[str]
    report_json_path: str | None
    report_markdown_path: str | None
    report_json: str | None
    report_markdown: str | None
    report_formats: list[Literal["json", "markdown"]]
    target_postings: int | None
    minimum_postings: int | None
    thread_id: str | None
    run_notes: list[str]


def create_initial_state(
    request_text: str,
    role: str | None = None,
    location: str | None = None,
    seniority: str | None = None,
    work_mode: WorkMode | str | None = None,
    currency: str | None = None,
) -> TalentScoutState:
    """Create a complete state with predictable defaults."""
    return {
        "request_text": request_text,
        "role": role,
        "location": location,
        "seniority": seniority,
        "work_mode": work_mode,
        "currency": currency,
        "clarifications": [],
        "clarification_answers": {},
        "needs_clarification": False,
        "intake_complete": False,
        "search_plan": None,
        "postings": [],
        "retry_count": 0,
        "messages": [],
        "search_attempts": 0,
        "tool_calls_this_attempt": 0,
        "total_api_calls": 0,
        "total_tool_calls": 0,
        "total_api_reported_results": 0,
        "duplicate_posting_count": 0,
        "unique_posting_count": 0,
        "relevant_posting_count": 0,
        "search_status": "not_started",
        "search_complete": False,
        "last_search_error": None,
        "executed_queries": [],
        "rejected_postings": [],
        "relevant_postings": [],
        "batch_analyses": [],
        "final_brief": None,
        "analysis_started": False,
        "analysis_batch_size": 50,
        "analysis_postings": [],
        "analysis_batches": [],
        "current_batch_index": 0,
        "failed_analysis_batches": [],
        "demand_analysis": None,
        "compensation_analysis": None,
        "skills_analysis": None,
        "market_statistics": None,
        "merged_analysis": None,
        "confidence_notes": {},
        "analysis_status": "not_started",
        "analysis_errors": [],
        "report_json_path": None,
        "report_markdown_path": None,
        "report_json": None,
        "report_markdown": None,
        "report_formats": ["json", "markdown"],
        "target_postings": None,
        "minimum_postings": None,
        "thread_id": None,
        "run_notes": [],
    }
