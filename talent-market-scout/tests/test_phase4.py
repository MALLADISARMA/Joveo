"""Phase 4 CLI and production-hardening tests."""

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import talent_market_scout.cli as cli
from talent_market_scout.analysis.batch_analyzer import analyze_batches
from talent_market_scout.analysis.batching import AnalysisBatch
from talent_market_scout.graph.search_nodes import (
    _safe_llm_error,
    search_agent_node,
)
from talent_market_scout.graph.state import create_initial_state
from talent_market_scout.providers.adzuna import AdzunaJobsClient
from talent_market_scout.providers.base import JobsSearchParams, ProviderError


def test_adzuna_retries_timeout_then_reports_limit():
    def timeout(_request):
        raise httpx.TimeoutException("timed out")

    client = AdzunaJobsClient(
        app_id="test-id",
        app_key="test-key",
        max_transport_retries=1,
        client=httpx.Client(transport=httpx.MockTransport(timeout)),
    )
    with pytest.raises(ProviderError, match="timed out") as exc:
        client.search(
            JobsSearchParams(
                country_code="in",
                what="Software Engineer",
                where="India",
            )
        )
    assert exc.value.api_calls == 2


def test_adzuna_429_honors_retry_limit():
    client = AdzunaJobsClient(
        app_id="test-id",
        app_key="test-key",
        max_transport_retries=1,
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _request: httpx.Response(
                    429, headers={"Retry-After": "0.01"}
                )
            )
        ),
    )
    with pytest.raises(ProviderError, match="rate limit"):
        client.search(
            JobsSearchParams(
                country_code="in",
                what="Software Engineer",
                where="India",
            )
        )


def test_adzuna_skips_malformed_postings_and_preserves_valid_results():
    def handler(_request):
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": [
                    {"id": "missing-fields"},
                    {
                        "id": "42",
                        "title": "Software Engineer",
                        "redirect_url": "https://example.test/42",
                        "description": None,
                        "location": {"display_name": "India"},
                    },
                ],
            },
        )

    client = AdzunaJobsClient(
        app_id="test-id",
        app_key="test-key",
        max_pages=1,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    response = client.search(
        JobsSearchParams(
            country_code="in",
            what="Software Engineer",
            where="India",
        )
    )
    assert len(response.postings) == 1
    assert response.postings[0].provider_job_id == "42"
    assert response.postings[0].description is None


def test_partial_batch_failure_is_retained():
    batch = AnalysisBatch(
        batch_id="batch-0001",
        index=0,
        posting_ids=["fixture:1", "fixture:2"],
        postings=[],
    )

    class BrokenAnalyzer:
        def analyze_batch(self, _batch):
            raise ValueError("invalid model envelope")

    results = analyze_batches([batch], analyzer=BrokenAnalyzer())
    assert results[0].failed_posting_ids == ["fixture:1", "fixture:2"]
    assert results[0].successfully_analysed_count == 0
    assert "Batch analysis failed" in results[0].analysis_notes[0]


def test_cli_max_results_validation():
    args = cli._build_parser().parse_args(
        [
            "run",
            "--role",
            "Software Engineer",
            "--location",
            "India",
            "--max-results",
            "50",
        ]
    )
    args.output = cli.Path("reports")
    assert cli._validate_run_arguments(args) is None
    args.max_results = 0
    assert "between 1 and 500" in cli._validate_run_arguments(args)


def test_cli_blank_role_rejected_by_parser():
    parser = cli._build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(
            ["run", "--role", " ", "--location", "India"]
        )


def test_cli_success_result_displays_reports(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_validate_live_configuration", lambda: None)

    class FakeGraph:
        def invoke(self, state, config):
            assert state["target_postings"] == 50
            assert state["minimum_postings"] == 50
            assert state["report_formats"] == ["json"]
            return {
                "relevant_posting_count": 12,
                "search_status": "complete",
                "report_json_path": str(tmp_path / "market_brief.json"),
                "report_markdown_path": None,
                "run_notes": ["Enough relevant postings found."],
                "last_search_error": None,
            }

    monkeypatch.setattr(cli, "build_talent_scout_graph", lambda **_kwargs: FakeGraph())
    args = cli._build_parser().parse_args(
        [
            "run",
            "--role",
            "Software Engineer",
            "--location",
            "India",
            "--format",
            "json",
            "--output",
            str(tmp_path),
        ]
    )
    assert cli.run_command(args) == 0


def test_cli_provider_failure_with_no_postings_returns_error(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_validate_live_configuration", lambda: None)

    class FailingGraph:
        def invoke(self, state, config):
            return {
                "relevant_posting_count": 0,
                "search_status": "retrieval_failed",
                "last_search_error": "Adzuna server failure.",
                "run_notes": ["Search provider error: Adzuna server failure."],
            }

    monkeypatch.setattr(cli, "build_talent_scout_graph", lambda **_kwargs: FailingGraph())
    args = cli._build_parser().parse_args(
        [
            "run",
            "--role",
            "Software Engineer",
            "--location",
            "India",
            "--output",
            str(tmp_path),
        ]
    )
    assert cli.run_command(args) == 1


def test_initial_state_has_phase4_defaults():
    state = create_initial_state("Software Engineer, India")
    assert state["report_formats"] == ["json", "markdown"]
    assert state["target_postings"] is None
    assert state["minimum_postings"] is None


def test_gemini_model_not_found_error_is_actionable():
    class GoogleModelNotFoundError(Exception):
        pass

    message = _safe_llm_error(GoogleModelNotFoundError(), "gemini-retired")
    assert "gemini-retired" in message
    assert "Google AI Studio" in message


def test_gemini_invalid_request_detail_is_kept_but_credentials_are_redacted():
    class GoogleInvalidRequestError(Exception):
        pass

    message = _safe_llm_error(
        GoogleInvalidRequestError(
            "400 INVALID_ARGUMENT: rejected model request; "
            "api_key=AQ.secret-value-that-must-not-leak"
        ),
        "gemini-3.8-flash",
    )
    assert "INVALID_ARGUMENT" in message
    assert "gemini-3.8-flash" in message
    assert "secret-value-that-must-not-leak" not in message


def test_search_agent_preserves_user_turns_around_tool_responses():
    class OrderedModel:
        def bind_tools(self, _tools):
            return self

        def invoke(self, messages):
            conversation = messages[1:]
            assert isinstance(conversation[0], HumanMessage)
            assert isinstance(conversation[1], AIMessage)
            assert conversation[1].tool_calls
            assert isinstance(conversation[2], ToolMessage)
            assert isinstance(conversation[3], HumanMessage)
            return AIMessage(content="Search complete.")

    state = create_initial_state("Software Engineer, India")
    state["search_plan"] = {
        "role": "Software Engineer",
        "location": "India",
        "country_code": "in",
        "title_variants": ["Software Engineer"],
        "date_range_days": 30,
        "results_per_page": 20,
        "maximum_pages": 2,
    }
    state["messages"] = [
        HumanMessage(content="Initial search prompt."),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_jobs",
                    "args": {},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        ),
        ToolMessage(content="{}", tool_call_id="call-1"),
    ]

    result = search_agent_node(state, model=OrderedModel(), tool=object())
    assert isinstance(result["messages"][0], HumanMessage)
    assert isinstance(result["messages"][1], AIMessage)
