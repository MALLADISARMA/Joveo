"""Deterministic search-broadening routing."""

from typing import Literal

from ..config import get_settings
from .state import TalentScoutState


def enough_postings_decision(state: TalentScoutState) -> Literal["finish", "broaden"]:
    """Return one of the two allowed search-broadening outcomes."""
    relevant_count = int(state.get("relevant_posting_count", 0))
    minimum = int(
        state.get("search_plan", {}).get("minimum_postings", 20)
        if state.get("search_plan")
        else 20
    )
    retry_count = int(state.get("retry_count", 0))
    settings = get_settings()
    if (
        relevant_count >= minimum
        or retry_count >= min(settings.max_search_retries, 2)
        or int(state.get("total_tool_calls", 0)) >= settings.search_max_tool_calls_total
    ):
        return "finish"
    return "broaden"
