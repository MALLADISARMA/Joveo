"""Pydantic contracts for auditable market analysis."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SkillEvidence(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    evidence: str = Field(min_length=1, max_length=500)


class PostingAnalysis(StrictModel):
    posting_id: str
    extracted_skills: list[SkillEvidence] = Field(default_factory=list)
    normalized_skills: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SkillExtractionResult(StrictModel):
    """Structured model output before deterministic alias normalization."""

    postings: list[PostingAnalysis] = Field(default_factory=list)


class SkillCount(StrictModel):
    skill: str
    posting_count: int = Field(ge=0)
    percentage: float = Field(ge=0, le=100)
    supporting_posting_ids: list[str] = Field(default_factory=list)


class BatchAnalysis(StrictModel):
    batch_id: str
    posting_count: int = Field(ge=0)
    successfully_analysed_count: int = Field(ge=0)
    failed_posting_ids: list[str] = Field(default_factory=list)
    postings: list[PostingAnalysis] = Field(default_factory=list)
    skills_summary: list[SkillCount] = Field(default_factory=list)
    analysis_notes: list[str] = Field(default_factory=list)


class MergedAnalysis(StrictModel):
    batches: list[BatchAnalysis] = Field(default_factory=list)
    postings: list[PostingAnalysis] = Field(default_factory=list)
    failed_posting_ids: list[str] = Field(default_factory=list)
    failed_batch_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class EmployerCount(StrictModel):
    employer: str
    posting_count: int = Field(ge=0)
    supporting_posting_ids: list[str] = Field(default_factory=list)


class DemandAnalysis(StrictModel):
    as_of: datetime
    total_relevant_postings: int = Field(ge=0)
    last_7_days: int = Field(ge=0)
    days_8_to_30: int = Field(ge=0)
    days_31_to_90: int = Field(ge=0)
    older_than_90_days: int = Field(ge=0)
    unknown_date_count: int = Field(ge=0)
    future_date_count: int = Field(ge=0)
    recency_supporting_ids: dict[str, list[str]] = Field(default_factory=dict)
    employer_counts: list[EmployerCount] = Field(default_factory=list)
    top_employers: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SalaryObservation(StrictModel):
    posting_id: str
    representative_annual_salary: float = Field(gt=0)
    currency: str
    original_min: float
    original_max: float
    original_currency: str
    original_period: str
    predicted: bool = False
    exchange_rate: float = Field(gt=0)
    exchange_rate_date: date
    exchange_rate_source: str
    assumptions: list[str] = Field(default_factory=list)


class SalaryParseResult(StrictModel):
    posting_id: str
    original_salary_string: str | None = None
    original_min: float | None = Field(default=None, ge=0)
    original_max: float | None = Field(default=None, ge=0)
    currency: str | None = None
    original_period: str | None = None
    parsed: bool = False
    predicted: bool = False
    warnings: list[str] = Field(default_factory=list)


class ExcludedSalary(StrictModel):
    posting_id: str
    reason: str
    original_string: str | None = None


class CompensationAnalysis(StrictModel):
    relevant_postings: int = Field(ge=0)
    disclosed_postings: int = Field(ge=0)
    parseable_postings: int = Field(ge=0)
    normalized_postings: int = Field(ge=0)
    predicted_postings: int = Field(ge=0)
    excluded_postings: int = Field(ge=0)
    disclosure_percentage: float = Field(ge=0, le=100)
    target_currency: str | None
    salary_period: Literal["annual"] = "annual"
    p25: float | None = Field(default=None, ge=0)
    p50: float | None = Field(default=None, ge=0)
    p75: float | None = Field(default=None, ge=0)
    iqr: float | None = Field(default=None, ge=0)
    observations: list[SalaryObservation] = Field(default_factory=list)
    exclusions: list[ExcludedSalary] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    exchange_rate_sources: list[str] = Field(default_factory=list)


class SkillsAnalysis(StrictModel):
    relevant_postings: int = Field(ge=0)
    skills: list[SkillCount] = Field(default_factory=list)
    posting_skills: dict[str, list[str]] = Field(default_factory=dict)
    failed_posting_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ConfidenceLevel(StrictModel):
    level: Literal["High", "Medium", "Low"]
    supporting_posting_count: int = Field(ge=0)
    justification: str


class MarketStatistics(StrictModel):
    analysis_date: datetime
    demand: DemandAnalysis
    compensation: CompensationAnalysis
    skills: SkillsAnalysis
    confidence_notes: dict[str, ConfidenceLevel] = Field(default_factory=dict)
    hiring_outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    hiring_outlook_reason: str
    assumptions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
