"""Adzuna jobs API provider."""

import json
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from ..models.job_posting import JobPosting
from .base import JobsSearchParams, ProviderError, ProviderResponse

SUPPORTED_COUNTRIES = {
    "in",
    "us",
    "gb",
    "au",
    "ca",
    "de",
    "fr",
    "nl",
    "nz",
    "sg",
    "za",
    "br",
}


class AdzunaJobsClient:
    """HTTPX-based Adzuna jobs client."""

    BASE_URL = "https://api.adzuna.com/v1/api"

    def __init__(
        self,
        app_id: str | None,
        app_key: str | None,
        timeout: float = 15,
        max_transport_retries: int = 2,
        max_pages: int = 2,
        client: httpx.Client | None = None,
    ) -> None:
        self.app_id = app_id
        self.app_key = app_key
        self.timeout = timeout
        self.max_transport_retries = max(0, max_transport_retries)
        self.max_pages = max(1, max_pages)
        self.client = client or httpx.Client(timeout=timeout)

    def search(self, params: JobsSearchParams) -> ProviderResponse:
        if not self.app_id or not self.app_key:
            raise ProviderError("Adzuna credentials are missing.")
        if params.country_code not in SUPPORTED_COUNTRIES:
            raise ProviderError(
                f"Unsupported Adzuna country code: {params.country_code}"
            )
        all_postings: list[JobPosting] = []
        reported_count = 0
        api_calls = 0
        pages = min(params.max_pages, self.max_pages)
        for page in range(params.page, params.page + pages):
            try:
                response, page_calls = self._request(params, page)
                api_calls += page_calls
            except ProviderError as exc:
                raise ProviderError(
                    str(exc), api_calls=api_calls + exc.api_calls
                ) from exc
            try:
                payload = self._parse_payload(response)
            except ProviderError as exc:
                raise ProviderError(str(exc), api_calls=api_calls) from exc
            reported_count += int(payload.get("count", 0) or 0)
            results = payload.get("results")
            if not isinstance(results, list):
                raise ProviderError(
                    "Unexpected Adzuna response: 'results' is missing.",
                    api_calls=api_calls,
                )
            for item in results:
                if not isinstance(item, dict):
                    continue
                try:
                    posting = self._normalize_item(item, params.what)
                except ProviderError as exc:
                    raise ProviderError(str(exc), api_calls=api_calls) from exc
                if posting is not None:
                    all_postings.append(posting)
            if len(results) < params.results_per_page:
                break
        return ProviderResponse(
            postings=all_postings,
            count=reported_count,
            api_calls=api_calls,
        )

    def _request(
        self, params: JobsSearchParams, page: int
    ) -> tuple[httpx.Response, int]:
        url = f"{self.BASE_URL}/jobs/{params.country_code}/search/{page}"
        query = {
            "app_id": self.app_id,
            "app_key": self.app_key,
            "results_per_page": params.results_per_page,
            "what": params.what,
            "where": params.where,
            "max_days_old": params.max_days_old,
            "content-type": "application/json",
        }
        if params.distance_km:
            query["distance"] = params.distance_km

        requests_made = 0
        for attempt in range(self.max_transport_retries + 1):
            try:
                response = self.client.get(url, params=query)
            except httpx.TimeoutException as exc:
                requests_made += 1
                if attempt >= self.max_transport_retries:
                    raise ProviderError(
                        "Adzuna request timed out.", api_calls=requests_made
                    ) from exc
                time.sleep(min(2**attempt, 2))
                continue
            except httpx.HTTPError as exc:
                requests_made += 1
                if attempt >= self.max_transport_retries:
                    raise ProviderError(
                        "Adzuna connection failed.", api_calls=requests_made
                    ) from exc
                time.sleep(min(2**attempt, 2))
                continue

            requests_made += 1
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                if attempt >= self.max_transport_retries:
                    raise ProviderError(
                        "Adzuna rate limit exceeded.", api_calls=requests_made
                    )
                try:
                    delay = min(float(retry_after), 5) if retry_after else 2**attempt
                except (TypeError, ValueError):
                    delay = 2**attempt
                time.sleep(delay)
                continue
            if response.status_code == 401:
                raise ProviderError(
                    "Adzuna rejected the supplied credentials.",
                    api_calls=requests_made,
                )
            if response.status_code == 403:
                raise ProviderError(
                    "Adzuna access was denied.", api_calls=requests_made
                )
            if response.status_code == 400:
                raise ProviderError(
                    "Adzuna rejected invalid search parameters.",
                    api_calls=requests_made,
                )
            if response.status_code == 404:
                raise ProviderError(
                    "Adzuna endpoint or country is unsupported.",
                    api_calls=requests_made,
                )
            if 500 <= response.status_code < 600:
                if attempt >= self.max_transport_retries:
                    raise ProviderError(
                        "Adzuna server failure.", api_calls=requests_made
                    )
                time.sleep(min(2**attempt, 2))
                continue
            if response.status_code >= 400:
                raise ProviderError(
                    f"Adzuna returned HTTP status {response.status_code}.",
                    api_calls=requests_made,
                )
            return response, requests_made
        raise ProviderError(
            "Adzuna request exhausted transport retries.",
            api_calls=requests_made,
        )

    @staticmethod
    def _parse_payload(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise ProviderError("Adzuna returned invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise ProviderError("Unexpected Adzuna JSON response.")
        return payload

    @staticmethod
    def _normalize_item(
        item: dict[str, Any], query: str
    ) -> JobPosting | None:
        provider_job_id = str(item.get("id", "")).strip()
        title = str(item.get("title", "")).strip()
        posting_url = str(item.get("redirect_url", "")).strip()
        if not provider_job_id or not title or not posting_url:
            return None
        company = item.get("company")
        location = item.get("location")
        description = item.get("description")
        created = item.get("created")
        try:
            created_at = (
                datetime.fromisoformat(created.replace("Z", "+00:00"))
                if isinstance(created, str)
                else None
            )
        except ValueError:
            created_at = None
        return JobPosting(
            provider="adzuna",
            provider_job_id=provider_job_id,
            title=title,
            employer=(
                company.get("display_name") if isinstance(company, dict) else None
            ),
            location=(
                location.get("display_name") if isinstance(location, dict) else None
            ),
            description=description if isinstance(description, str) else None,
            snippet=(description[:500] if isinstance(description, str) else None),
            posting_url=posting_url,
            created_at=created_at,
            salary_min=_optional_float(item.get("salary_min")),
            salary_max=_optional_float(item.get("salary_max")),
            salary_currency=item.get("salary_currency")
            if isinstance(item.get("salary_currency"), str)
            else None,
            salary_period=item.get("salary_period")
            if isinstance(item.get("salary_period"), str)
            else None,
            salary_is_predicted=item.get("salary_is_predicted")
            if isinstance(item.get("salary_is_predicted"), bool)
            else None,
            job_type=item.get("contract_time")
            if isinstance(item.get("contract_time"), str)
            else None,
            category=(
                item.get("category", {}).get("label")
                if isinstance(item.get("category"), dict)
                else None
            ),
            fetched_at=datetime.now(UTC),
            original_search_query=query,
            deduplication_key=provider_job_id,
        )


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
