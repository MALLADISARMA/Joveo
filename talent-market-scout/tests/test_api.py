"""Offline tests for the HTTP adapter and persistent API execution data."""

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from talent_market_scout.analysis.batching import AnalysisBatch
from talent_market_scout.api.main import create_app
from talent_market_scout.graph.builder import build_talent_scout_graph
from talent_market_scout.models.job_posting import JobPosting
from talent_market_scout.providers.base import ProviderResponse
from talent_market_scout.schemas.analysis import BatchAnalysis


def _posting(index: int, *, location: str = "Bangalore") -> dict:
    posting = JobPosting(
        provider="fixture",
        provider_job_id=f"job-{index}",
        title="Software Engineer",
        employer="Example Labs" if index % 2 else "Demo Systems",
        location=location,
        description="Build Python and SQL services.",
        snippet="Python and SQL",
        posting_url=f"https://example.test/jobs/{index}",
        salary_min=100000 + index * 1000,
        salary_max=150000 + index * 1000,
        salary_currency="INR",
        salary_period="annual",
        original_search_query="Software Engineer",
        deduplication_key=f"job-{index}",
    )
    return posting.model_dump(mode="json")


class FixtureGraph:
    def __init__(self, report_directory: Path, *, pause_for_input: bool = False):
        self.report_directory = report_directory
        self.pause_for_input = pause_for_input
        self.resumed = False
        self.state = {
            "search_status": "complete",
            "analysis_status": "complete",
            "relevant_posting_count": 2,
            "unique_posting_count": 2,
            "duplicate_posting_count": 1,
            "total_api_calls": 2,
            "retry_count": 1,
            "current_batch_index": 1,
            "analysis_batches": [{"batch_id": "batch-0001"}],
            "relevant_postings": [_posting(1), _posting(2)],
            "skills_analysis": {
                "posting_skills": {
                    "fixture:job-1": ["Python", "SQL"],
                    "fixture:job-2": ["Python"],
                }
            },
            "market_statistics": {
                "demand": {"total_relevant_postings": 2},
                "compensation": {
                    "observations": [
                        {
                            "currency": "INR",
                            "representative_annual_salary": 125000,
                        }
                    ]
                },
                "skills": {
                    "skills": [
                        {"skill": "Python", "posting_count": 2},
                        {"skill": "SQL", "posting_count": 1},
                    ]
                },
            },
            "final_brief": {
                "run_notes": {
                    "relevant_postings": 2,
                    "analysis_warnings": [],
                }
            },
            "run_notes": [],
            "analysis_errors": [],
        }

    def stream(self, graph_input, *, config, stream_mode):
        assert stream_mode == "updates"
        if isinstance(graph_input, Command):
            self.resumed = True
        if self.pause_for_input and not self.resumed:
            question = SimpleNamespace(
                value={
                    "questions": [
                        {"field": "specialization", "question": "Which engineer type?"}
                    ]
                }
            )
            yield {"__interrupt__": (question,)}
            return
        self.resumed = True
        self.report_directory.mkdir(parents=True, exist_ok=True)
        (self.report_directory / "market_brief.json").write_text(
            json.dumps(self.state["final_brief"]),
            encoding="utf-8",
        )
        (self.report_directory / "market_brief.md").write_text(
            "# Fixture market report\n",
            encoding="utf-8",
        )
        yield {"build_search_plan": {"search_status": "planned"}}
        yield {"collect_search_results": {"relevant_posting_count": 2}}
        yield {"analyse_batch": {"current_batch_index": 1}}
        yield {"export_reports": {"analysis_status": "complete"}}

    def get_state(self, _config):
        return SimpleNamespace(values=self.state)


@pytest.fixture
def api_client(tmp_path):
    instances: list[FixtureGraph] = []

    def graph_factory(*, report_directory):
        graph = FixtureGraph(Path(report_directory))
        instances.append(graph)
        return graph

    app = create_app(
        database_path=tmp_path / "test.sqlite3",
        reports_directory=tmp_path / "reports",
        graph_factory=graph_factory,
    )
    with TestClient(app) as client:
        yield client, instances


def _start_and_wait(client: TestClient) -> tuple[str, dict]:
    response = client.post(
        "/api/search",
        json={
            "role": "Software Engineer",
            "location": "India",
            "max_results": 10,
        },
    )
    assert response.status_code == 202
    execution_id = response.json()["execution_id"]
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        run = client.get(f"/api/search/{execution_id}").json()
        if run["status"] in {"completed", "failed", "awaiting_input"}:
            return execution_id, run
        time.sleep(0.01)
    raise AssertionError("Background execution did not reach a terminal state.")


def test_health_and_settings_do_not_expose_credentials(api_client):
    client, _instances = api_client
    assert client.get("/api/health").json() == {"status": "ok", "database": "ok"}
    settings = client.get("/api/settings")
    assert settings.status_code == 200
    assert "api_key" not in settings.text.casefold()
    assert "adzuna_app_key" not in settings.text.casefold()


def test_search_validation_returns_structured_error(api_client):
    client, _instances = api_client
    response = client.post(
        "/api/search",
        json={"role": "x", "location": "", "max_results": 101},
    )
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"
    assert "role" in response.json()["detail"]


def test_search_runs_in_background_and_persists_real_graph_state(api_client):
    client, _instances = api_client
    execution_id, status = _start_and_wait(client)
    assert status["status"] == "completed"
    assert status["unique_postings"] == 2
    assert status["duplicates_removed"] == 1
    assert status["api_calls"] == 2
    assert status["current_batch"] == 1
    assert status["events"]

    jobs = client.get(f"/api/search/{execution_id}/jobs?page_size=1")
    assert jobs.status_code == 200
    assert jobs.json()["total"] == 2
    assert len(jobs.json()["jobs"]) == 1
    assert jobs.json()["jobs"][0]["skills"] == ["Python", "SQL"]


def test_job_filters_sorting_dashboard_and_report_download(api_client):
    client, _instances = api_client
    execution_id, status = _start_and_wait(client)
    assert status["status"] == "completed"

    filtered = client.get(
        f"/api/search/{execution_id}/jobs",
        params={"company": "example", "skill": "SQL", "sort": "salary_high"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["jobs"][0]["employer"] == "Example Labs"

    insights = client.get(f"/api/search/{execution_id}/insights").json()
    assert insights["market_statistics"]["demand"]["total_relevant_postings"] == 2

    report_list = client.get(f"/api/search/{execution_id}/reports").json()
    assert {item["format"] for item in report_list} == {"json", "markdown"}
    report_id = next(item["report_id"] for item in report_list if item["format"] == "json")
    markdown_report_id = next(
        item["report_id"] for item in report_list if item["format"] == "markdown"
    )
    report = client.get(f"/api/reports/{report_id}")
    assert report.status_code == 200
    assert report.json()["content"].startswith("{")
    download = client.get(f"/api/reports/{report_id}/download")
    assert download.status_code == 200
    assert "attachment" in download.headers["content-disposition"]
    pdf_download = client.get(f"/api/reports/{report_id}/pdf")
    assert pdf_download.status_code == 200
    assert pdf_download.headers["content-type"] == "application/pdf"
    assert pdf_download.headers["content-disposition"].endswith(".pdf\"")
    assert pdf_download.content.startswith(b"%PDF-")
    markdown_pdf_download = client.get(f"/api/reports/{markdown_report_id}/pdf")
    assert markdown_pdf_download.status_code == 200
    assert markdown_pdf_download.content.startswith(b"%PDF-")
    assert client.get("/api/reports/not-a-uuid").status_code == 404

    dashboard = client.get("/api/dashboard/summary").json()
    assert dashboard["total_unique_postings"] == 2
    assert dashboard["average_salary_by_currency"]["INR"] == 125000
    assert dashboard["top_skills"][0] == {"skill": "Python", "postings": 2}


def test_independent_searches_do_not_overwrite_results(api_client):
    client, _instances = api_client
    first_id, first = _start_and_wait(client)
    second_id, second = _start_and_wait(client)
    assert first_id != second_id
    assert first["execution_id"] == first_id
    assert second["execution_id"] == second_id
    assert client.get(f"/api/search/{first_id}/jobs").json()["total"] == 2
    assert client.get(f"/api/search/{second_id}/jobs").json()["total"] == 2


def test_human_clarification_is_exposed_and_resumable(tmp_path):
    instances: list[FixtureGraph] = []

    def graph_factory(*, report_directory):
        graph = FixtureGraph(Path(report_directory), pause_for_input=True)
        instances.append(graph)
        return graph

    app = create_app(
        database_path=tmp_path / "hitl.sqlite3",
        reports_directory=tmp_path / "reports",
        graph_factory=graph_factory,
    )
    with TestClient(app) as client:
        execution_id, run = _start_and_wait(client)
        assert run["status"] == "awaiting_input"
        assert run["clarification_questions"][0]["field"] == "specialization"
        resumed = client.post(
            f"/api/search/{execution_id}/resume",
            json={"answers": {"specialization": "Software"}},
        )
        assert resumed.status_code == 202
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            final = client.get(f"/api/search/{execution_id}").json()
            if final["status"] == "completed":
                break
            time.sleep(0.01)
        assert final["status"] == "completed"
        assert instances[0].resumed is True


def test_api_executes_existing_langgraph_with_mocked_services(tmp_path):
    class FixtureProvider:
        def search(self, _params):
            posting = JobPosting.model_validate(
                _posting(10, location="Bangalore")
            ).model_copy(update={"title": "Data Analyst"})
            return ProviderResponse(postings=[posting], count=1, api_calls=1)

    class SearchModel:
        def bind_tools(self, _tools):
            return self

        def invoke(self, messages):
            if any(isinstance(message, ToolMessage) for message in messages):
                return AIMessage(content="Search complete.")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_jobs",
                        "args": {
                            "what": "Data Analyst",
                            "where": "Bangalore",
                            "country_code": "in",
                            "max_days_old": 30,
                            "results_per_page": 20,
                            "max_pages": 2,
                        },
                        "id": "api-integration-search",
                        "type": "tool_call",
                    }
                ],
            )

    class AnalysisModel:
        def with_structured_output(self, schema):
            class StructuredRunner:
                def invoke(self, _messages):
                    return schema(
                        summary=(
                            "The Data Analyst market in Bangalore has active "
                            "advertised roles. This finding reflects the supplied "
                            "postings only."
                        ),
                        hiring_outlook_reason=(
                            "This direction is based on the observed posting sample."
                        ),
                    )

            return StructuredRunner()

    class BatchAnalyzer:
        def analyze_batch(self, batch: AnalysisBatch) -> BatchAnalysis:
            return BatchAnalysis(
                batch_id=batch.batch_id,
                posting_count=len(batch.posting_ids),
                successfully_analysed_count=len(batch.posting_ids),
            )

    def graph_factory(*, report_directory):
        return build_talent_scout_graph(
            provider=FixtureProvider(),
            model=SearchModel(),
            analysis_model=AnalysisModel(),
            batch_analyzer=BatchAnalyzer(),
            report_directory=report_directory,
        )

    app = create_app(
        database_path=tmp_path / "actual-graph.sqlite3",
        reports_directory=tmp_path / "actual-reports",
        graph_factory=graph_factory,
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/search",
            json={
                "role": "Data Analyst",
                "location": "Bangalore",
                "max_results": 1,
            },
        )
        assert response.status_code == 202
        execution_id = response.json()["execution_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get(f"/api/search/{execution_id}").json()
            if status["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        assert status["status"] == "completed", status
        assert status["unique_postings"] == 1, status
        assert client.get(f"/api/search/{execution_id}/jobs").json()["total"] == 1
        assert client.get(f"/api/search/{execution_id}/insights").json()[
            "market_statistics"
        ]["demand"]["total_relevant_postings"] == 1
