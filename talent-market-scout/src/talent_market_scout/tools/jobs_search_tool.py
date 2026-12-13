"""LangChain tool for real or injected jobs-provider retrieval."""

from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..providers.base import JobsProvider, JobsSearchParams, ProviderError
from ..search.planner import SearchPlan


class JobsSearchInput(BaseModel):
    what: str = Field(min_length=2, max_length=120)
    where: str = Field(min_length=2, max_length=120)
    country_code: str = Field(min_length=2, max_length=2)
    max_days_old: int = Field(default=30, ge=1, le=90)
    results_per_page: int = Field(default=20, ge=1, le=50)
    max_pages: int = Field(default=1, ge=1, le=2)
    distance_km: int | None = Field(default=None, ge=1, le=50)


def search_query_key(arguments: dict[str, Any]) -> str:
    """Canonical identity for a materially identical provider query."""
    return "|".join(
        str(value or "").strip().casefold()
        for value in (
            arguments.get("what"),
            arguments.get("where"),
            arguments.get("country_code"),
            arguments.get("max_days_old", 30),
            arguments.get("distance_km"),
            arguments.get("results_per_page", 20),
            arguments.get("max_pages", 1),
        )
    )


def create_jobs_search_tool(
    plan: SearchPlan | None,
    provider: JobsProvider,
):
    """Create a bound ``search_jobs`` LangChain tool for this search plan."""

    @tool("search_jobs", args_schema=JobsSearchInput)
    def search_jobs(
        what: str,
        where: str,
        country_code: str,
        max_days_old: int = 30,
        results_per_page: int = 20,
        max_pages: int = 1,
        distance_km: int | None = None,
    ) -> dict[str, Any]:
        """Retrieve real job advertisements for a validated title and location."""
        query_key = search_query_key(
            {
                "what": what,
                "where": where,
                "country_code": country_code,
                "max_days_old": max_days_old,
                "distance_km": distance_km,
                "results_per_page": results_per_page,
                "max_pages": max_pages,
            }
        )
        if plan is not None:
            if (
                what.casefold().strip()
                not in {variant.casefold().strip() for variant in plan.title_variants}
                and what.casefold().strip() != plan.role.casefold().strip()
            ):
                return {
                    "error": "Invalid title query for the current search plan.",
                    "postings": [],
                    "api_call_made": False,
                }
            if where.casefold().strip() != plan.location.casefold().strip():
                return {
                    "error": "Location must match the current search plan.",
                    "postings": [],
                    "api_call_made": False,
                }
            if country_code.lower() != plan.country_code.lower():
                return {
                    "error": "Country code must match the current search plan.",
                    "postings": [],
                    "api_call_made": False,
                }
            if max_days_old > plan.date_range_days:
                return {
                    "error": "Date range exceeds the current search plan.",
                    "postings": [],
                    "api_call_made": False,
                }
            if (
                results_per_page > plan.results_per_page
                or max_pages > plan.maximum_pages
            ):
                return {
                    "error": "Requested search limits exceed the plan.",
                    "postings": [],
                    "api_call_made": False,
                }
            if distance_km is not None and (
                plan.radius_km is None or distance_km > plan.radius_km
            ):
                return {
                    "error": "Requested radius exceeds the plan.",
                    "postings": [],
                    "api_call_made": False,
                }

        params = JobsSearchParams(
            country_code=country_code.lower(),
            page=1,
            results_per_page=results_per_page,
            what=what,
            where=where,
            max_days_old=max_days_old,
            distance_km=distance_km,
            max_pages=max_pages,
        )
        try:
            response = provider.search(params)
        except ProviderError as exc:
            return {
                "error": str(exc),
                "postings": [],
                "search_key": query_key,
                "api_call_made": exc.api_calls > 0,
                "api_call_count": exc.api_calls,
            }
        except Exception:
            return {
                "error": "Adzuna provider encountered an unexpected failure.",
                "postings": [],
                "search_key": query_key,
                "api_call_made": False,
                "api_call_count": 0,
            }
        postings = [posting.model_dump(mode="json") for posting in response.postings]
        return {
            "postings": postings,
            "count": response.count,
            "query": what,
            "search_key": query_key,
            "api_call_made": response.api_calls > 0,
            "api_call_count": response.api_calls,
        }

    return search_jobs
