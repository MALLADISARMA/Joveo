"""Search plan construction."""

from pydantic import BaseModel, Field

from ..config import get_settings
from .title_variants import generate_title_variants


class SearchPlan(BaseModel):
    role: str
    location: str
    country_code: str
    seniority: str | None = None
    work_mode: str | None = None
    currency: str | None = None
    title_variants: list[str] = Field(default_factory=list)
    date_range_days: int = 30
    target_postings: int = 50
    minimum_postings: int = 20
    results_per_page: int = 20
    maximum_pages: int = 2
    search_level: int = 0
    radius_km: int | None = None
    assumptions: list[str] = Field(default_factory=list)


def infer_country(location: str, configured_country: str) -> tuple[str, list[str]]:
    text = location.casefold()
    assumptions: list[str] = []
    if any(
        word in text
        for word in (
            "india",
            "bangalore",
            "bengaluru",
            "mumbai",
            "delhi",
            "pune",
            "hyderabad",
        )
    ):
        return "in", assumptions
    if any(
        word in text
        for word in (
            " united states",
            " usa",
            " texas",
            " california",
            " new york",
            " florida",
            "austin",
            "seattle",
            "boston",
            "chicago",
        )
    ):
        return "us", assumptions
    if any(word in text for word in ("london", "england", " united kingdom", "uk")):
        return "gb", assumptions
    if "," in location or location.strip():
        assumptions.append(
            f"Country was not explicit; used configured country '{configured_country.lower()}'."
        )
    return configured_country.lower(), assumptions


def build_search_plan(
    role: str,
    location: str,
    seniority: str | None = None,
    work_mode: str | None = None,
    currency: str | None = None,
) -> SearchPlan:
    settings = get_settings()
    country, assumptions = infer_country(location, settings.adzuna_default_country)
    return SearchPlan(
        role=role,
        location=location,
        country_code=country,
        seniority=seniority,
        work_mode=work_mode,
        currency=currency,
        title_variants=generate_title_variants(role, seniority),
        date_range_days=30,
        target_postings=settings.target_postings,
        minimum_postings=settings.minimum_postings,
        results_per_page=settings.adzuna_results_per_page,
        maximum_pages=settings.adzuna_max_pages_per_query,
        assumptions=assumptions,
    )
