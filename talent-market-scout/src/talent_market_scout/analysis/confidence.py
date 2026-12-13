"""Evidence-count and data-quality confidence policy."""

from ..config import get_settings
from ..schemas.analysis import ConfidenceLevel


def confidence_for_insight(
    supporting_posting_count: int,
    *,
    data_quality: float = 1.0,
    limitation: str | None = None,
) -> ConfidenceLevel:
    if supporting_posting_count < 0:
        raise ValueError("supporting_posting_count cannot be negative")
    if not 0 <= data_quality <= 1:
        raise ValueError("data_quality must be between 0 and 1")
    settings = get_settings()
    if (
        supporting_posting_count >= settings.confidence_high_min_postings
        and data_quality >= 0.9
    ):
        level = "High"
    elif (
        supporting_posting_count >= settings.confidence_medium_min_postings
        and data_quality >= 0.6
    ):
        level = "Medium"
    else:
        level = "Low"
    reason = (
        f"Based on {supporting_posting_count} supporting postings and "
        f"{data_quality:.0%} evidence quality."
    )
    if limitation:
        reason = f"{reason} {limitation}"
        if level == "High":
            level = "Medium"
        elif level == "Medium" and data_quality < 0.6:
            level = "Low"
    return ConfidenceLevel(
        level=level,
        supporting_posting_count=supporting_posting_count,
        justification=reason,
    )
