"""Focused Phase 2 unit and graph integration tests."""

import httpx

from talent_market_scout.graph.builder import build_talent_scout_graph
from talent_market_scout.graph.state import create_initial_state
from talent_market_scout.models.job_posting import JobPosting
from talent_market_scout.providers.adzuna import AdzunaJobsClient
from talent_market_scout.providers.base import (
    JobsSearchParams,
    ProviderError,
    ProviderResponse,
)
from talent_market_scout.search.deduplication import deduplicate_postings
from talent_market_scout.search.planner import build_search_plan
from talent_market_scout.search.retry_strategy import broaden_search_plan


class FakeJobsClient:
    def __init__(self, responses=None):
        self.responses = responses or []
        self.calls = 0

    def search(self, params):
        self.calls += 1
        if self.responses:
            postings = self.responses.pop(0)
        else:
            postings = []
        return ProviderResponse(postings=postings, count=len(postings))


def posting(posting_id, title="Data Analyst", location="Bangalore"):
    return JobPosting(
        provider="adzuna",
        provider_job_id=posting_id,
        title=title,
        employer="Example Co",
        location=location,
        posting_url=f"https://example.com/jobs/{posting_id}",
        original_search_query="Data Analyst",
        deduplication_key=posting_id,
    )


def test_search_plan_infers_india_and_preserves_role():
    plan = build_search_plan("Data Analyst", "Bangalore")
    assert plan.country_code == "in"
    assert plan.role == "Data Analyst"
    assert "Data Analyst" in plan.title_variants
    assert plan.date_range_days == 30


def test_search_plan_infers_us_for_texas():
    plan = build_search_plan("Software Engineer", "Austin, Texas")
    assert plan.country_code == "us"


def test_retry_strategy_has_exactly_two_levels():
    plan = build_search_plan("Data Analyst", "Bangalore")
    first = broaden_search_plan(plan, 1)
    second = broaden_search_plan(plan, 2)
    assert first.date_range_days == 60
    assert first.search_level == 1
    assert second.date_range_days == 90
    assert second.search_level == 2
    assert broaden_search_plan(second, 3).search_level == 2


def test_deduplication_removes_provider_duplicate():
    first = posting("123")
    duplicate = posting("123")
    result = deduplicate_postings([first, duplicate])
    assert len(result) == 1


def test_adzuna_mock_transport_normalizes_response():
    def handler(request):
        assert request.url.params["app_id"] == "test-id"
        assert request.url.params["what"] == "Data Analyst"
        return httpx.Response(
            200,
            json={
                "count": 1,
                "results": [
                    {
                        "id": "10",
                        "title": "Data Analyst",
                        "company": {"display_name": "Example Co"},
                        "location": {"display_name": "Bangalore"},
                        "description": "Analyze data",
                        "redirect_url": "https://adzuna.test/10",
                        "created": "2026-01-01T10:00:00Z",
                        "salary_min": 500000,
                        "salary_max": 800000,
                        "salary_is_predicted": True,
                    }
                ],
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = AdzunaJobsClient(
        app_id="test-id",
        app_key="test-key",
        max_pages=1,
        client=http_client,
    )
    response = client.search(
        JobsSearchParams(
            country_code="in",
            what="Data Analyst",
            where="Bangalore",
            max_days_old=30,
        )
    )
    assert len(response.postings) == 1
    assert response.postings[0].provider_job_id == "10"
    assert response.postings[0].salary_min == 500000


def test_adzuna_missing_credentials_reports_zero_requests():
    client = AdzunaJobsClient(app_id=None, app_key=None, max_transport_retries=0)
    try:
        client.search(
            JobsSearchParams(
                country_code="in",
                what="Data Analyst",
                where="Bangalore",
            )
        )
    except ProviderError as exc:
        assert exc.api_calls == 0
    else:
        raise AssertionError("Expected missing-credentials error.")


def test_adzuna_malformed_response_counts_completed_request():
    http_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, text="not-json")
        )
    )
    client = AdzunaJobsClient(
        app_id="test-id",
        app_key="test-key",
        max_transport_retries=0,
        client=http_client,
    )
    try:
        client.search(
            JobsSearchParams(
                country_code="in",
                what="Data Analyst",
                where="Bangalore",
            )
        )
    except ProviderError as exc:
        assert exc.api_calls == 1
    else:
        raise AssertionError("Expected malformed-response error.")


def test_offline_graph_preserves_phase1_intake():
    graph = build_talent_scout_graph(
        provider=FakeJobsClient(),
        report_directory=None,
    )
    result = graph.invoke(
        create_initial_state("Data Analyst, Bangalore"),
        config={"configurable": {"thread_id": "phase2-offline"}},
    )
    assert result["role"] == "Data Analyst"
    assert result["location"] == "Bangalore"
    assert result["intake_complete"] is True
