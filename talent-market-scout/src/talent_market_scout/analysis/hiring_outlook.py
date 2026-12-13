"""Transparent directional hiring-outlook heuristic."""

from ..schemas.analysis import DemandAnalysis, SkillsAnalysis

ALLOWED_OUTLOOKS = ("Favourable", "Competitive", "Hard to fill")


def assess_hiring_outlook(
    demand: DemandAnalysis,
    skills: SkillsAnalysis,
) -> tuple[str, str]:
    total = demand.total_relevant_postings
    recent = demand.last_7_days + demand.days_8_to_30
    recent_share = recent / total if total else 0.0
    top_employer_share = (
        demand.employer_counts[0].posting_count / total
        if total and demand.employer_counts
        else 0.0
    )
    if total < 10:
        return (
            "Competitive",
            "Evidence is sparse; this is a cautious directional assessment, not a measure of candidate supply.",
        )
    if recent_share >= 0.5 and len(skills.skills) >= 5 and top_employer_share < 0.5:
        return (
            "Hard to fill",
            "Recent postings and broad skill demand indicate active competition; postings do not measure available candidate supply.",
        )
    if recent_share < 0.2 and total < 50:
        return (
            "Favourable",
            "Observed posting volume and recent activity are comparatively limited; this does not establish candidate availability.",
        )
    return (
        "Competitive",
        "Observed posting volume and recency suggest a competitive market; job postings alone cannot establish candidate supply.",
    )
