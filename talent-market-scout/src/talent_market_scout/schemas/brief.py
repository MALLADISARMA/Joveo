"""Validated final market-brief contract."""

import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .analysis import MarketStatistics, StrictModel


class BriefInsight(StrictModel):
    finding: str = Field(min_length=1)
    confidence: Literal["High", "Medium", "Low"]
    justification: str = Field(min_length=1)
    supporting_posting_count: int = Field(ge=0)
    supporting_posting_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def evidence_count_is_traceable(self):
        if self.supporting_posting_ids and len(set(self.supporting_posting_ids)) != len(
            self.supporting_posting_ids
        ):
            raise ValueError("Supporting posting IDs must be unique.")
        if len(self.supporting_posting_ids) > self.supporting_posting_count:
            raise ValueError("Supporting IDs cannot exceed the supporting count.")
        return self


class BriefNarrative(StrictModel):
    summary: str
    hiring_outlook_reason: str

    @field_validator("summary")
    @classmethod
    def summary_has_two_or_three_sentences(cls, value: str) -> str:
        if not 2 <= sentence_count(value) <= 3:
            raise ValueError("Market summary must contain 2 or 3 sentences.")
        return value.strip()


class SalaryBandRecommendation(StrictModel):
    available: bool
    currency: str | None = None
    period: Literal["annual"] = "annual"
    p25: float | None = Field(default=None, ge=0)
    p75: float | None = Field(default=None, ge=0)
    unavailable_reason: str | None = None

    @model_validator(mode="after")
    def validate_availability(self):
        if self.available and (
            self.currency is None or self.p25 is None or self.p75 is None
        ):
            raise ValueError("An available salary band requires currency, P25 and P75.")
        if not self.available and not self.unavailable_reason:
            raise ValueError("An unavailable salary band requires a reason.")
        return self


class Recommendations(StrictModel):
    suggested_job_title: str
    salary_band: SalaryBandRecommendation
    top_skills: list[str] = Field(default_factory=list)


class HiringOutlook(StrictModel):
    label: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str = Field(min_length=1)


class BriefRunNotes(StrictModel):
    original_request: str
    clarification_questions: list[str] = Field(default_factory=list)
    human_answers: dict[str, str] = Field(default_factory=dict)
    unique_postings_analysed: int = Field(ge=0)
    relevant_postings: int = Field(ge=0)
    analysed_postings: int = Field(ge=0)
    failed_postings: int = Field(ge=0)
    search_retries_used: int = Field(ge=0)
    target_currency: str | None = None
    salary_period: str = "annual"
    assumptions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    analysis_warnings: list[str] = Field(default_factory=list)
    data_limitations: list[str] = Field(default_factory=list)
    analysis_date: str


class MarketBrief(StrictModel):
    role: str
    location: str
    summary: str
    insights: list[BriefInsight] = Field(default_factory=list)
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    run_notes: BriefRunNotes
    statistics: MarketStatistics

    @field_validator("summary")
    @classmethod
    def summary_has_two_or_three_sentences(cls, value: str) -> str:
        if not 2 <= sentence_count(value) <= 3:
            raise ValueError("Market summary must contain 2 or 3 sentences.")
        return value.strip()


def sentence_count(value: str) -> int:
    return len(re.findall(r"[.!?](?=\s|$)", value.strip()))
