"""Evidence-bound market brief composition and bounded structured narration."""

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ..config import get_settings
from ..models.job_posting import JobPosting
from ..schemas.analysis import MarketStatistics, MergedAnalysis
from ..schemas.brief import (
    BriefInsight,
    BriefNarrative,
    BriefRunNotes,
    HiringOutlook,
    MarketBrief,
    Recommendations,
    SalaryBandRecommendation,
    sentence_count,
)
from .batching import posting_identifier


def _fallback_summary(
    role: str, location: str, total: int, recent: int, date_text: str
) -> str:
    return (
        f"The {role} market in {location} included {total} relevant unique job postings "
        f"as of {date_text}. {recent} postings were dated within the last 30 days; "
        "job-posting data does not establish available candidate supply."
    )


def _compose_insights(
    statistics: MarketStatistics,
    postings: list[JobPosting],
) -> list[BriefInsight]:
    demand = statistics.demand
    all_ids = [posting_identifier(posting) for posting in postings]
    insights = [
        BriefInsight(
            finding=f"{demand.total_relevant_postings} relevant unique postings were analysed.",
            confidence=statistics.confidence_notes["posting_volume"].level,
            justification=statistics.confidence_notes["posting_volume"].justification,
            supporting_posting_count=demand.total_relevant_postings,
            supporting_posting_ids=all_ids,
        )
    ]
    recent_ids = demand.recency_supporting_ids.get(
        "7", []
    ) + demand.recency_supporting_ids.get("8_30", [])
    recent_count = demand.last_7_days + demand.days_8_to_30
    insights.append(
        BriefInsight(
            finding=f"{recent_count} postings were dated within the last 30 days.",
            confidence=statistics.confidence_notes["recent_demand"].level,
            justification=statistics.confidence_notes["recent_demand"].justification,
            supporting_posting_count=recent_count,
            supporting_posting_ids=recent_ids,
        )
    )
    for employer in demand.employer_counts[:3]:
        level = statistics.confidence_notes["employer_concentration"].level
        insights.append(
            BriefInsight(
                finding=f"{employer.employer} had {employer.posting_count} postings.",
                confidence=level,
                justification=statistics.confidence_notes[
                    "employer_concentration"
                ].justification,
                supporting_posting_count=employer.posting_count,
                supporting_posting_ids=employer.supporting_posting_ids,
            )
        )
    compensation = statistics.compensation
    salary_ids = [item.posting_id for item in compensation.observations]
    if compensation.target_currency and compensation.p50 is not None:
        finding = (
            f"Annual compensation P25-P50-P75 was "
            f"{compensation.p25:,.0f}-{compensation.p50:,.0f}-"
            f"{compensation.p75:,.0f} {compensation.target_currency}; "
            f"salary disclosure was {compensation.disclosure_percentage:.1f}%."
        )
    else:
        finding = (
            f"Compensation was disclosed by {compensation.disclosed_postings} of "
            f"{compensation.relevant_postings} relevant postings "
            f"({compensation.disclosure_percentage:.1f}%); no valid market range "
            "could be calculated."
        )
    insights.append(
        BriefInsight(
            finding=finding,
            confidence=statistics.confidence_notes["compensation"].level,
            justification=statistics.confidence_notes["compensation"].justification,
            supporting_posting_count=len(salary_ids),
            supporting_posting_ids=salary_ids,
        )
    )
    for skill in statistics.skills.skills[:5]:
        insights.append(
            BriefInsight(
                finding=(
                    f"{skill.skill} appeared in {skill.posting_count} postings "
                    f"({skill.percentage:.1f}%)."
                ),
                confidence=statistics.confidence_notes["skills"].level,
                justification=statistics.confidence_notes["skills"].justification,
                supporting_posting_count=skill.posting_count,
                supporting_posting_ids=skill.supporting_posting_ids,
            )
        )
    return insights


def _generate_narrative(
    statistics: MarketStatistics,
    role: str,
    location: str,
    model: Any,
) -> tuple[BriefNarrative | None, str | None]:
    if model is None:
        return None, None
    evidence = {
        "role": role,
        "location": location,
        "total_postings": statistics.demand.total_relevant_postings,
        "last_30_days": statistics.demand.last_7_days + statistics.demand.days_8_to_30,
        "top_employers": [
            item.model_dump() for item in statistics.demand.employer_counts[:5]
        ],
        "compensation": statistics.compensation.model_dump(mode="json"),
        "top_skills": [item.model_dump() for item in statistics.skills.skills[:10]],
        "outlook": statistics.hiring_outlook,
        "outlook_reason": statistics.hiring_outlook_reason,
    }
    prompt = [
        SystemMessage(
            content=(
                "Write a concise market summary in 2 or 3 sentences and one outlook "
                "reason. Mention the supplied role and location. Do not invent data, "
                "numbers, salaries, employers, skills, or candidate supply. Do not put "
                "digits or percentages in the summary; Python supplies all exact "
                "numerical findings separately."
            )
        ),
        HumanMessage(content=json.dumps(evidence, ensure_ascii=False)),
    ]
    settings = get_settings()
    last_error = "invalid structured narrative"
    for _attempt in range(settings.analysis_model_retries + 1):
        try:
            result = model.with_structured_output(BriefNarrative).invoke(prompt)
            narrative = BriefNarrative.model_validate(result)
            summary_lower = narrative.summary.casefold()
            if (
                role.casefold() not in summary_lower
                or location.casefold() not in summary_lower
            ):
                last_error = "narrative omitted the requested role or location"
                continue
            if re.search(r"\d|%", narrative.summary):
                last_error = "narrative included unsupported numeric claims"
                continue
            return narrative, None
        except Exception as exc:
            last_error = type(exc).__name__
    return None, (
        f"Structured market narrative failed after "
        f"{settings.analysis_model_retries + 1} attempt(s): {last_error}."
    )


def generate_market_brief(
    *,
    statistics: MarketStatistics | dict[str, Any],
    postings: list[JobPosting | dict[str, Any]],
    merged_analysis: MergedAnalysis | dict[str, Any] | None,
    state: dict[str, Any],
    model: Any = None,
) -> MarketBrief:
    stats = MarketStatistics.model_validate(statistics)
    normalized_postings = [JobPosting.model_validate(item) for item in postings]
    merged = MergedAnalysis.model_validate(merged_analysis) if merged_analysis else None
    role = state.get("role") or "Unspecified role"
    location = state.get("location") or "Unspecified location"
    date_text = stats.analysis_date.date().isoformat()
    recent = stats.demand.last_7_days + stats.demand.days_8_to_30
    narrative, narrative_error = _generate_narrative(stats, role, location, model)
    warnings = list(stats.warnings)
    if narrative_error:
        warnings.append(narrative_error + " Deterministic summary used.")
    summary = (
        narrative.summary
        if narrative
        else _fallback_summary(
            role, location, stats.demand.total_relevant_postings, recent, date_text
        )
    )
    outlook_reason = (
        narrative.hiring_outlook_reason if narrative else stats.hiring_outlook_reason
    )
    if not 2 <= sentence_count(summary) <= 3:
        summary = _fallback_summary(
            role, location, stats.demand.total_relevant_postings, recent, date_text
        )
    salary = stats.compensation
    enough_salary_evidence = (
        salary.normalized_postings >= get_settings().recommendation_min_salary_postings
    )
    salary_band = SalaryBandRecommendation(
        available=salary.p25 is not None
        and salary.p75 is not None
        and bool(salary.target_currency)
        and enough_salary_evidence,
        currency=salary.target_currency,
        p25=salary.p25,
        p75=salary.p75,
        unavailable_reason=(
            None
            if salary.p25 is not None
            and salary.p75 is not None
            and salary.target_currency
            and enough_salary_evidence
            else "Insufficient valid, period-known and currency-normalized salary evidence."
        ),
    )
    failed_posting_ids = merged.failed_posting_ids if merged else []
    successful_count = len(merged.postings) if merged else 0
    clarifications = [
        question.get("question", "")
        for question in state.get("clarifications", [])
        if question.get("question")
    ]
    assumptions = list(stats.assumptions)
    if state.get("clarification_answers"):
        assumptions.append("Intake fields reflect the supplied human clarifications.")
    run_notes = BriefRunNotes(
        original_request=state.get("request_text", ""),
        clarification_questions=clarifications,
        human_answers=dict(state.get("clarification_answers", {})),
        unique_postings_analysed=len(normalized_postings),
        relevant_postings=stats.demand.total_relevant_postings,
        analysed_postings=successful_count,
        failed_postings=len(failed_posting_ids),
        search_retries_used=int(state.get("retry_count", 0)),
        target_currency=salary.target_currency,
        salary_period="annual",
        assumptions=assumptions,
        exclusions=stats.exclusions,
        analysis_warnings=warnings,
        data_limitations=[
            "Job postings are a proxy for observed hiring demand, not actual candidate supply.",
            "Salary statistics include only parsed salaries with known periods and verified currency conversion.",
        ],
        analysis_date=date_text,
    )
    return MarketBrief(
        role=role,
        location=location,
        summary=summary,
        insights=_compose_insights(stats, normalized_postings),
        recommendations=Recommendations(
            suggested_job_title=role,
            salary_band=salary_band,
            top_skills=[item.skill for item in stats.skills.skills[:5]],
        ),
        hiring_outlook=HiringOutlook(
            label=stats.hiring_outlook,
            reason=outlook_reason,
        ),
        run_notes=run_notes,
        statistics=stats,
    )
