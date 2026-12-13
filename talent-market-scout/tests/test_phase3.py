"""Offline tests for Phase 3 calculations, schemas, reports and graph wiring."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from talent_market_scout.analysis.batch_analyzer import analyze_batches
from talent_market_scout.analysis.batching import split_postings_into_batches
from talent_market_scout.analysis.compensation import analyze_compensation
from talent_market_scout.analysis.confidence import confidence_for_insight
from talent_market_scout.analysis.currency_converter import StaticCurrencyRateProvider
from talent_market_scout.analysis.demand_analyzer import analyze_demand
from talent_market_scout.analysis.merger import merge_batch_results
from talent_market_scout.analysis.salary_parser import annualize_salary, parse_salary
from talent_market_scout.analysis.skill_normalizer import normalize_skill
from talent_market_scout.analysis.skills_analyzer import analyze_skills
from talent_market_scout.graph.builder import build_talent_scout_graph
from talent_market_scout.graph.search_nodes import guard_search_tool_calls_node
from talent_market_scout.graph.state import create_initial_state
from talent_market_scout.models.job_posting import JobPosting
from talent_market_scout.providers.base import ProviderResponse
from talent_market_scout.reporting.json_report import render_json
from talent_market_scout.reporting.markdown_report import render_markdown
from talent_market_scout.schemas.analysis import (
    BatchAnalysis,
    PostingAnalysis,
    SkillEvidence,
)
from talent_market_scout.schemas.brief import MarketBrief


def make_posting(
    posting_id: str,
    *,
    title: str = "Data Analyst",
    employer: str | None = "Example Co",
    location: str | None = "Bangalore",
    created_at: datetime | str | None = None,
    salary_min: float | None = None,
    salary_max: float | None = None,
    currency: str | None = None,
    period: str | None = None,
    salary_raw: str | None = None,
    predicted: bool | None = None,
    description: str = "Required skills: Python, SQL, PostgreSQL.",
) -> JobPosting:
    return JobPosting(
        provider="fixture",
        provider_job_id=posting_id,
        title=title,
        employer=employer,
        location=location,
        description=description,
        posting_url=f"https://example.test/jobs/{posting_id}",
        created_at=created_at,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=currency,
        salary_period=period,
        salary_raw=salary_raw,
        salary_is_predicted=predicted,
        original_search_query="fixture",
        deduplication_key=posting_id,
    )


@pytest.mark.parametrize(
    ("raw", "location", "currency", "period", "minimum", "maximum"),
    [
        (
            "INR 600000 - INR 1000000 per year",
            "Bangalore",
            "INR",
            "annual",
            600000,
            1000000,
        ),
        ("₹8 LPA - ₹12 LPA", "Bangalore", "INR", "annual", 800000, 1200000),
        (
            "$80,000 - $110,000 annually",
            "Austin, Texas",
            "USD",
            "annual",
            80000,
            110000,
        ),
        ("$40 per hour", "Austin, Texas", "USD", "hourly", 40, 40),
        ("₹70,000 monthly", "Bangalore", "INR", "monthly", 70000, 70000),
        ("INR 2,000 weekly", "Bangalore", "INR", "weekly", 2000, 2000),
    ],
)
def test_salary_parser_handles_units_and_ranges(
    raw, location, currency, period, minimum, maximum
):
    result = parse_salary(raw, location=location, posting_id="fixture:salary")
    assert result.parsed is True
    assert result.currency == currency
    assert result.original_period == period
    assert result.original_min == minimum
    assert result.original_max == maximum


def test_salary_parser_keeps_ambiguous_currency_and_unknown_period_unresolved():
    result = parse_salary("$80,000 - $110,000", location="Bangalore")
    assert result.parsed is True
    assert result.currency is None
    assert result.original_period is None
    assert result.warnings


def test_salary_period_can_be_read_from_raw_value_when_provider_fields_exist():
    result = parse_salary(
        {
            "salary_min": 60000,
            "salary_max": 80000,
            "salary_currency": "USD",
            "salary_raw": "$60,000 - $80,000 per year",
            "posting_id": "fixture:period",
        }
    )
    assert result.original_period == "annual"


def test_salary_parser_handles_missing_and_invalid_values():
    assert parse_salary("").parsed is False
    invalid = parse_salary("compensation discussed during interview")
    assert invalid.parsed is False
    assert "could not be parsed" in " ".join(invalid.warnings)


@pytest.mark.parametrize(
    ("amount", "period", "expected"),
    [
        (100, "annual", 100),
        (100, "monthly", 1200),
        (100, "weekly", 5200),
        (10, "hourly", 20800),
    ],
)
def test_salary_period_normalization(amount, period, expected):
    assert annualize_salary(amount, period) == expected


def test_batching_is_lossless_for_250_postings_and_empty_input():
    postings = [make_posting(str(i)) for i in range(250)]
    batches = split_postings_into_batches(postings, 50)
    assert len(batches) == 5
    assert [len(batch.postings) for batch in batches] == [50] * 5
    assert len({pid for batch in batches for pid in batch.posting_ids}) == 250
    assert sum(len(batch.postings) for batch in batches) == 250
    assert split_postings_into_batches([], 50) == []
    assert len(split_postings_into_batches(postings[:1], 50)) == 1
    assert len(split_postings_into_batches(postings[:200], 50)) == 4


def test_batching_rejects_invalid_size():
    with pytest.raises(ValueError, match="at least 1"):
        split_postings_into_batches([], 0)


def test_demand_analysis_handles_recency_unknown_dates_future_and_employers():
    now = datetime(2026, 12, 13, tzinfo=UTC)
    postings = [
        make_posting("7d", created_at=now - timedelta(days=5), employer="Acme"),
        make_posting("30d", created_at=now - timedelta(days=20), employer="Acme"),
        make_posting("90d", created_at=now - timedelta(days=50), employer="Beta"),
        make_posting("old", created_at=now - timedelta(days=120)),
        make_posting("unknown", created_at="not a date", employer=None),
        make_posting("future", created_at=now + timedelta(days=1)),
        make_posting("7d", created_at=now - timedelta(days=5), employer="Duplicate"),
    ]
    result = analyze_demand(postings, as_of=now)
    assert result.total_relevant_postings == 6
    assert result.last_7_days == 1
    assert result.days_8_to_30 == 1
    assert result.days_31_to_90 == 1
    assert result.older_than_90_days == 1
    assert result.unknown_date_count == 1
    assert result.future_date_count == 1
    assert result.employer_counts[0].employer == "Acme"
    assert "Unknown employer" in {item.employer for item in result.employer_counts}


def test_compensation_disclosure_global_percentiles_and_range_midpoint():
    postings = [
        make_posting(
            "1", salary_min=10000, salary_max=10000, currency="INR", period="annual"
        ),
        make_posting(
            "2", salary_min=20000, salary_max=20000, currency="INR", period="annual"
        ),
        make_posting(
            "3", salary_min=30000, salary_max=30000, currency="INR", period="annual"
        ),
        make_posting(
            "4", salary_min=30000, salary_max=50000, currency="INR", period="annual"
        ),
        make_posting("5"),
    ]
    result = analyze_compensation(
        postings, location="Bangalore", as_of=date(2026, 1, 1)
    )
    assert result.disclosure_percentage == 80
    assert result.normalized_postings == 4
    assert result.p50 == 25000
    assert result.p25 == 17500
    assert result.p75 == 32500
    assert result.iqr == 15000
    assert result.observations[-1].representative_annual_salary == 40000


def test_compensation_converts_mixed_currency_only_with_verified_rates():
    postings = [
        make_posting(
            "inr",
            salary_min=100000,
            salary_max=100000,
            currency="INR",
            period="annual",
        ),
        make_posting(
            "usd",
            salary_min=1000,
            salary_max=1000,
            currency="USD",
            period="annual",
        ),
    ]
    fx = StaticCurrencyRateProvider(
        {("USD", "INR"): 80},
        source="synthetic test rate",
        rate_date=date(2026, 1, 1),
    )
    result = analyze_compensation(
        postings, location="Bangalore", rate_provider=fx, as_of=date(2026, 1, 1)
    )
    assert result.normalized_postings == 2
    assert result.p50 == 90000
    assert result.exchange_rate_sources == ["identity", "synthetic test rate"]


def test_compensation_excludes_unknown_period_or_missing_fx_without_invention():
    postings = [
        make_posting("unknown-period", salary_min=100, salary_max=200, currency="USD"),
        make_posting(
            "unavailable-fx",
            salary_min=100,
            salary_max=200,
            currency="EUR",
            period="annual",
        ),
    ]
    result = analyze_compensation(postings, location="Bangalore")
    assert result.normalized_postings == 0
    assert result.p25 is result.p50 is result.p75 is None
    assert len(result.exclusions) == 2


def test_skill_aliases_and_per_posting_deduplication():
    assert normalize_skill("Postgres") == normalize_skill("PostgreSQL")
    assert normalize_skill("JS") == normalize_skill("Java Script") == "JavaScript"
    assert normalize_skill("K8s") == "Kubernetes"
    assert normalize_skill("Node") == "Node"

    postings = [make_posting("1"), make_posting("2")]
    batch = BatchAnalysis(
        batch_id="batch-0001",
        posting_count=2,
        successfully_analysed_count=2,
        postings=[
            PostingAnalysis(
                posting_id="fixture:1",
                extracted_skills=[
                    SkillEvidence(name="Postgres", evidence="PostgreSQL"),
                    SkillEvidence(name="PostgreSQL", evidence="PostgreSQL"),
                ],
                normalized_skills=["PostgreSQL", "Postgres"],
            ),
            PostingAnalysis(
                posting_id="fixture:2",
                extracted_skills=[
                    SkillEvidence(name="JS", evidence="JavaScript"),
                    SkillEvidence(name="JavaScript", evidence="JavaScript"),
                ],
            ),
        ],
    )
    result = analyze_skills(postings, [batch])
    assert [(item.skill, item.posting_count) for item in result.skills] == [
        ("JavaScript", 1),
        ("PostgreSQL", 1),
    ]


def test_batch_merger_avoids_duplicate_postings_and_preserves_failures():
    posting_analysis = PostingAnalysis(
        posting_id="fixture:1",
        extracted_skills=[],
        normalized_skills=[],
    )
    merged = merge_batch_results(
        [
            BatchAnalysis(
                batch_id="b1",
                posting_count=1,
                successfully_analysed_count=1,
                postings=[posting_analysis],
            ),
            BatchAnalysis(
                batch_id="b2",
                posting_count=2,
                successfully_analysed_count=1,
                failed_posting_ids=["fixture:2"],
                postings=[posting_analysis],
            ),
        ]
    )
    assert len(merged.postings) == 1
    assert merged.failed_posting_ids == ["fixture:2"]
    assert any("Duplicate analysis" in note for note in merged.notes)


def test_confidence_uses_supporting_sample_and_quality():
    assert confidence_for_insight(30).level == "High"
    assert confidence_for_insight(10).level == "Medium"
    assert confidence_for_insight(4).level == "Low"
    assert confidence_for_insight(100, data_quality=0.4).level == "Low"


class FixtureBatchAnalyzer:
    def analyze_batch(self, batch):
        results = []
        for raw in batch.postings:
            posting_id = f"{raw['provider']}:{raw['provider_job_id']}"
            description = raw.get("description") or ""
            skills = []
            for name in ("Python", "SQL", "PostgreSQL", "JavaScript", "Kubernetes"):
                if name.casefold() in description.casefold():
                    skills.append(SkillEvidence(name=name, evidence=name))
            results.append(
                PostingAnalysis(
                    posting_id=posting_id,
                    extracted_skills=skills,
                    normalized_skills=[item.name for item in skills],
                )
            )
        return BatchAnalysis(
            batch_id=batch.batch_id,
            posting_count=len(batch.posting_ids),
            successfully_analysed_count=len(results),
            postings=results,
        )


class ScriptedModel:
    def __init__(self):
        self.search_attempts = 0

    def bind_tools(self, _tools):
        return self

    def invoke(self, messages):
        if any(isinstance(message, ToolMessage) for message in messages):
            return AIMessage(content="Search complete.")
        self.search_attempts += 1
        retry = self.search_attempts - 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_jobs",
                    "args": {
                        "what": "Data Analyst",
                        "where": "Bangalore",
                        "country_code": "in",
                        "max_days_old": (30, 60, 90)[min(retry, 2)],
                        "distance_km": (None, 25, 50)[min(retry, 2)],
                        "results_per_page": 20,
                        "max_pages": 2,
                    },
                    "id": "call-search-1",
                    "type": "tool_call",
                }
            ],
        )

    def with_structured_output(self, schema):
        class StructuredRunner:
            def invoke(self, messages):
                import json

                data = json.loads(messages[-1].content)
                return schema(
                    summary=(
                        f"The market for {data['role']} in {data['location']} shows "
                        "observed hiring activity. The available evidence is limited "
                        "to the supplied job postings."
                    ),
                    hiring_outlook_reason=data["outlook_reason"],
                )

        return StructuredRunner()


class FixtureJobsProvider:
    def __init__(self):
        self.calls = 0

    def search(self, params):
        self.calls += 1
        postings = [
            make_posting(
                str(index),
                created_at=datetime.now(UTC) - timedelta(days=index),
                salary_min=700000 + index * 1000,
                salary_max=900000 + index * 1000,
                currency="INR",
                period="annual",
            )
            for index in range(20)
        ]
        return ProviderResponse(postings=postings, count=len(postings), api_calls=1)


def test_search_tool_guard_caps_parallel_calls_before_toolnode():
    plan = {
        "role": "Data Analyst",
        "location": "Bangalore",
        "country_code": "in",
        "title_variants": [
            "Data Analyst",
            "Business Data Analyst",
            "Reporting Analyst",
        ],
        "date_range_days": 30,
        "results_per_page": 20,
        "maximum_pages": 2,
        "search_level": 0,
    }
    calls = [
        {
            "name": "search_jobs",
            "args": {
                "what": title,
                "where": "Bangalore",
                "country_code": "in",
                "max_days_old": 30,
                "results_per_page": 20,
                "max_pages": 1,
            },
            "id": f"call-{index}",
            "type": "tool_call",
        }
        for index, title in enumerate(plan["title_variants"])
    ]
    state = create_initial_state("Data Analyst, Bangalore")
    state["search_plan"] = plan
    state["messages"] = [AIMessage(content="", tool_calls=calls)]

    guarded = guard_search_tool_calls_node(state)
    assert len(guarded["messages"][0].tool_calls) == 2
    assert any("tool-call budget" in note for note in guarded["run_notes"])


def test_search_tool_guard_rejects_repeated_query():
    from talent_market_scout.tools.jobs_search_tool import search_query_key

    args = {
        "what": "Data Analyst",
        "where": "Bangalore",
        "country_code": "in",
        "max_days_old": 30,
        "results_per_page": 20,
        "max_pages": 1,
    }
    state = create_initial_state("Data Analyst, Bangalore")
    state["search_plan"] = {
        "role": "Data Analyst",
        "location": "Bangalore",
        "country_code": "in",
        "title_variants": ["Data Analyst"],
        "date_range_days": 30,
        "results_per_page": 20,
        "maximum_pages": 2,
    }
    state["executed_queries"] = [search_query_key(args)]
    state["messages"] = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_jobs",
                    "args": args,
                    "id": "already-searched",
                    "type": "tool_call",
                }
            ],
        )
    ]
    guarded = guard_search_tool_calls_node(state)
    assert guarded["messages"][0].tool_calls == []
    assert any("duplicate query" in note for note in guarded["run_notes"])


class EmptyJobsProvider:
    def __init__(self):
        self.calls = 0

    def search(self, _params):
        self.calls += 1
        return ProviderResponse(postings=[], count=0, api_calls=1)


def test_graph_stops_after_two_search_broadening_retries(tmp_path):
    provider = EmptyJobsProvider()
    graph = build_talent_scout_graph(
        provider=provider,
        model=ScriptedModel(),
        batch_analyzer=FixtureBatchAnalyzer(),
        report_directory=tmp_path,
    )
    result = graph.invoke(
        create_initial_state("Data Analyst, Bangalore"),
        config={"configurable": {"thread_id": "phase2-bounded-retries"}},
    )
    assert provider.calls == 3
    assert result["retry_count"] == 2
    assert result["search_attempts"] == 3
    assert result["search_status"] == "partial_results"
    assert result["analysis_status"] == "complete"


def test_graph_executes_actual_toolnode_and_phase3_offline(tmp_path):
    provider = FixtureJobsProvider()
    graph = build_talent_scout_graph(
        provider=provider,
        model=ScriptedModel(),
        batch_analyzer=FixtureBatchAnalyzer(),
        report_directory=tmp_path,
    )
    result = graph.invoke(
        create_initial_state("Data Analyst, Bangalore"),
        config={"configurable": {"thread_id": "phase3-integration-offline"}},
    )
    assert provider.calls == 1
    assert result["total_api_calls"] == 1
    assert result["relevant_posting_count"] == 20
    assert result["analysis_status"] == "complete"
    assert MarketBrief.model_validate(result["final_brief"])
    assert (tmp_path / "market_brief.json").exists()
    assert (tmp_path / "market_brief.md").exists()
    json_report = json.loads(
        (tmp_path / "market_brief.json").read_text(encoding="utf-8")
    )
    assert json_report["statistics"]["demand"]["total_relevant_postings"] == 20
    assert "# Talent Market Brief" in (tmp_path / "market_brief.md").read_text(
        encoding="utf-8"
    )


def test_reports_are_valid_and_share_the_same_brief_statistics():
    postings = [make_posting("one")]
    from talent_market_scout.analysis.statistics import calculate_market_statistics

    stats = calculate_market_statistics(postings, None, location="Bangalore")
    from talent_market_scout.analysis.brief_generator import generate_market_brief

    brief = generate_market_brief(
        statistics=stats,
        postings=postings,
        merged_analysis=None,
        state={
            "role": "Data Analyst",
            "location": "Bangalore",
            "request_text": "Data Analyst, Bangalore",
        },
    )
    assert (
        json.loads(render_json(brief))["statistics"]["demand"][
            "total_relevant_postings"
        ]
        == 1
    )
    assert "1 relevant unique postings" in render_markdown(brief)


def test_scripted_analyzer_handles_batches_without_network():
    batch = split_postings_into_batches([make_posting("batch")], 50)
    results = analyze_batches(batch, analyzer=FixtureBatchAnalyzer())
    assert len(results) == 1
    assert results[0].successfully_analysed_count == 1
