"""Recalculate whole-market statistics from source postings and merged evidence."""

from datetime import UTC, datetime
from typing import Any

from ..models.job_posting import JobPosting
from ..schemas.analysis import MarketStatistics, MergedAnalysis
from .compensation import analyze_compensation
from .confidence import confidence_for_insight
from .currency_converter import CurrencyRateProvider
from .demand_analyzer import analyze_demand, unique_postings
from .hiring_outlook import assess_hiring_outlook
from .skills_analyzer import analyze_skills


def calculate_market_statistics(
    postings: list[JobPosting | dict[str, Any]],
    merged: MergedAnalysis | dict[str, Any] | None,
    *,
    location: str | None,
    requested_currency: str | None = None,
    rate_provider: CurrencyRateProvider | None = None,
    as_of: datetime | None = None,
) -> MarketStatistics:
    unique = unique_postings(postings)
    reference = as_of or datetime.now(UTC)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=UTC)
    reference = reference.astimezone(UTC)
    merged_result = (
        MergedAnalysis.model_validate(merged) if merged else MergedAnalysis()
    )
    batch_results = merged_result.batches
    demand = analyze_demand(unique, as_of=reference)
    compensation = analyze_compensation(
        unique,
        requested_currency=requested_currency,
        location=location,
        rate_provider=rate_provider,
        as_of=reference.date(),
    )
    skills = analyze_skills(
        unique,
        batch_results,
        failed_posting_ids=merged_result.failed_posting_ids,
    )
    quality = len(merged_result.postings) / len(unique) if unique else 0.0
    confidence = {
        "posting_volume": confidence_for_insight(
            demand.total_relevant_postings,
            data_quality=1.0 if unique else 0.0,
            limitation="Counts are based on retrieved unique postings only.",
        ),
        "recent_demand": confidence_for_insight(
            demand.last_7_days + demand.days_8_to_30,
            data_quality=max(0.0, 1 - (demand.unknown_date_count / len(unique)))
            if unique
            else 0,
            limitation="Posting dates are not a measure of candidate availability.",
        ),
        "employer_concentration": confidence_for_insight(
            demand.employer_counts[0].posting_count if demand.employer_counts else 0,
            data_quality=1.0 if demand.employer_counts else 0,
        ),
        "compensation": confidence_for_insight(
            compensation.normalized_postings,
            data_quality=(
                compensation.normalized_postings / compensation.relevant_postings
                if compensation.relevant_postings
                else 0
            ),
            limitation="Only parseable, period-known, convertible salaries are included.",
        ),
        "skills": confidence_for_insight(
            len(merged_result.postings),
            data_quality=quality,
            limitation="Skills are included only when supported by quoted source evidence.",
        ),
    }
    assumptions = list(compensation.assumptions)
    if demand.unknown_date_count:
        assumptions.append(
            "Unknown posting dates are excluded from dated recency intervals."
        )
    if compensation.exchange_rate_sources:
        assumptions.extend(
            f"Exchange rates sourced from {source}."
            for source in compensation.exchange_rate_sources
        )
    warnings = list(demand.notes) + list(skills.notes) + merged_result.notes
    if merged_result.failed_posting_ids:
        warnings.append(
            f"Skill analysis failed for {len(merged_result.failed_posting_ids)} postings."
        )
    exclusions = [
        f"{item.posting_id}: {item.reason}" for item in compensation.exclusions
    ]
    outlook, outlook_reason = assess_hiring_outlook(demand, skills)
    return MarketStatistics(
        analysis_date=reference,
        demand=demand,
        compensation=compensation,
        skills=skills,
        confidence_notes=confidence,
        hiring_outlook=outlook,
        hiring_outlook_reason=outlook_reason,
        assumptions=list(dict.fromkeys(assumptions)),
        exclusions=exclusions,
        warnings=list(dict.fromkeys(warnings)),
    )
