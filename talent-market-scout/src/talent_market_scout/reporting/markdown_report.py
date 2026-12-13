"""Markdown report rendering from the validated brief object."""

from pathlib import Path

from ..schemas.analysis import MarketStatistics
from ..schemas.brief import MarketBrief


def render_markdown(
    brief: MarketBrief,
    statistics: MarketStatistics | dict | None = None,
) -> str:
    brief = MarketBrief.model_validate(brief)
    if statistics is not None:
        supplied = MarketStatistics.model_validate(statistics)
        if supplied.model_dump(mode="json") != brief.statistics.model_dump(mode="json"):
            raise ValueError("Markdown statistics must match the validated brief.")
    stats = brief.statistics
    lines = [
        f"# Talent Market Brief: {brief.role} in {brief.location}",
        "",
        brief.summary,
        "",
        "## Demand and volume",
        "",
    ]
    if stats:
        demand = stats.demand
        lines.extend(
            [
                f"- Relevant unique postings: **{demand.total_relevant_postings}**",
                f"- Last 7 days: {demand.last_7_days}",
                f"- Days 8–30: {demand.days_8_to_30}",
                f"- Days 31–90: {demand.days_31_to_90}",
                f"- Older than 90 days: {demand.older_than_90_days}",
                f"- Unknown dates: {demand.unknown_date_count}",
                "",
                "### Top employers",
                "",
                "| Employer | Postings | Evidence IDs |",
                "|---|---:|---|",
            ]
        )
        for employer in demand.employer_counts[:10]:
            ids = ", ".join(employer.supporting_posting_ids)
            lines.append(f"| {employer.employer} | {employer.posting_count} | {ids} |")
    else:
        lines.append("Demand details are not available.")
    lines.extend(["", "## Compensation", ""])
    if stats:
        comp = stats.compensation
        lines.append(
            f"- Salary disclosure: {comp.disclosure_percentage:.1f}% "
            f"({comp.disclosed_postings}/{comp.relevant_postings})"
        )
        lines.append(f"- Successfully normalized: {comp.normalized_postings}")
        if comp.p25 is not None and comp.p50 is not None and comp.p75 is not None:
            currency = comp.target_currency or ""
            lines.extend(
                [
                    f"- P25: {comp.p25:,.2f} {currency} annual",
                    f"- P50 (median): {comp.p50:,.2f} {currency} annual",
                    f"- P75: {comp.p75:,.2f} {currency} annual",
                    f"- Middle 50% (IQR): {comp.p25:,.2f}–{comp.p75:,.2f} {currency} annual",
                    f"- IQR width: {comp.iqr:,.2f} {currency} annual",
                ]
            )
        else:
            lines.append("No valid normalized compensation range is available.")
        lines.append(f"- Predicted salary observations: {comp.predicted_postings}")
        if comp.exclusions:
            lines.append(f"- Excluded salary records: {len(comp.exclusions)}")
    else:
        lines.append("Compensation details are not available.")
    lines.extend(["", "## Most requested skills", ""])
    if stats and stats.skills.skills:
        lines.extend(
            [
                "| Skill | Postings | Share | Evidence IDs |",
                "|---|---:|---:|---|",
            ]
        )
        for skill in stats.skills.skills[:20]:
            ids = ", ".join(skill.supporting_posting_ids)
            lines.append(
                f"| {skill.skill} | {skill.posting_count} | "
                f"{skill.percentage:.1f}% | {ids} |"
            )
    else:
        lines.append("No evidence-supported skills were extracted.")
    lines.extend(["", "## Evidence-backed insights", ""])
    for insight in brief.insights:
        lines.append(
            f"- **{insight.confidence}** — {insight.finding} "
            f"({insight.supporting_posting_count} supporting postings)"
        )
        lines.append(f"  - {insight.justification}")
        if insight.supporting_posting_ids:
            lines.append(f"  - Evidence: {', '.join(insight.supporting_posting_ids)}")
    lines.extend(
        [
            "",
            "## Hiring outlook",
            "",
            f"**{brief.hiring_outlook.label}.** {brief.hiring_outlook.reason}",
            "",
            "## Recommendations",
            "",
            f"- Suggested job title: {brief.recommendations.suggested_job_title}",
        ]
    )
    band = brief.recommendations.salary_band
    if band.available:
        lines.append(
            f"- Recommended salary band: {band.p25:,.2f}–{band.p75:,.2f} "
            f"{band.currency} annual"
        )
    else:
        lines.append(
            f"- Recommended salary band unavailable: {band.unavailable_reason}"
        )
    lines.append(
        "- Lead with skills: "
        + (
            ", ".join(brief.recommendations.top_skills)
            or "No verified skills available"
        )
    )
    notes = brief.run_notes
    lines.extend(
        [
            "",
            "## Run notes and limitations",
            "",
            f"- Original request: {notes.original_request}",
            f"- Unique postings analysed: {notes.unique_postings_analysed}",
            f"- Relevant postings: {notes.relevant_postings}",
            f"- Successfully analysed postings: {notes.analysed_postings}",
            f"- Failed skill analyses: {notes.failed_postings}",
            f"- Search-broadening retries: {notes.search_retries_used}",
            f"- Target currency and period: {notes.target_currency or 'Unavailable'} / {notes.salary_period}",
            f"- Analysis date: {notes.analysis_date}",
        ]
    )
    for label, values in (
        ("Assumptions", notes.assumptions),
        ("Exclusions", notes.exclusions),
        ("Warnings", notes.analysis_warnings),
        ("Limitations", notes.data_limitations),
    ):
        if values:
            lines.extend(["", f"### {label}"])
            lines.extend(f"- {value}" for value in values)
    return "\n".join(lines).rstrip() + "\n"


def write_markdown_report(
    brief: MarketBrief,
    path: str | Path,
    statistics: MarketStatistics | dict | None = None,
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        render_markdown(brief, statistics=statistics),
        encoding="utf-8",
    )
    return destination
