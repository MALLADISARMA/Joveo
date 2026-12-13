"""Deterministic search-broadening strategy."""

from copy import deepcopy

from .planner import SearchPlan


def broaden_search_plan(plan: SearchPlan, retry_count: int) -> SearchPlan:
    """Create retry 1 or retry 2; never broadens a retry beyond level 2."""
    if retry_count > 2:
        return deepcopy(plan)
    broadened = deepcopy(plan)
    broadened.search_level = retry_count
    if retry_count == 1:
        broadened.date_range_days = 60
        broadened.radius_km = 25
        broad_terms = [
            f"{plan.role} {term}".strip() for term in ("specialist", "analyst")
        ]
        broadened.title_variants = _deduplicate(plan.title_variants + broad_terms)
    elif retry_count == 2:
        broadened.date_range_days = 90
        broadened.radius_km = 50
        broadened.title_variants = _deduplicate(
            plan.title_variants + [plan.role.split()[0], plan.role]
        )
    return broadened


def _deduplicate(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.casefold().strip()
        if key and key not in seen:
            seen.add(key)
            result.append(value.strip())
    return result
