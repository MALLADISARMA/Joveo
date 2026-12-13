"""Small sequential graph nodes for Phase 3 analysis and reporting."""

from pathlib import Path
from typing import Any, Literal

from ..analysis.batch_analyzer import BatchAnalyzer, analyze_batches
from ..analysis.batching import AnalysisBatch, split_postings_into_batches
from ..analysis.brief_generator import generate_market_brief
from ..analysis.currency_converter import CurrencyRateProvider
from ..analysis.demand_analyzer import unique_postings
from ..analysis.merger import merge_batch_results
from ..analysis.statistics import calculate_market_statistics
from ..config import get_settings
from ..reporting.json_report import render_json, write_json_report
from ..reporting.markdown_report import render_markdown, write_markdown_report
from ..schemas.analysis import BatchAnalysis, MarketStatistics
from ..schemas.brief import MarketBrief
from .state import TalentScoutState


def prepare_analysis_node(state: TalentScoutState) -> dict:
    """Select the relevant retrieval output and establish an immutable analysis set."""
    candidates = state.get("relevant_postings", [])
    if not candidates and state.get("search_status") == "not_started":
        candidates = state.get("postings", [])
    unique = unique_postings(candidates)
    batch_size = get_settings().analysis_batch_size
    if batch_size < 1:
        raise ValueError("ANALYSIS_BATCH_SIZE must be at least one.")
    errors = list(state.get("analysis_errors", []))
    if not unique:
        errors.append("No relevant postings were available for Phase 3 analysis.")
    return {
        "analysis_started": True,
        "analysis_batch_size": batch_size,
        "analysis_postings": [item.model_dump(mode="json") for item in unique],
        "analysis_batches": [],
        "current_batch_index": 0,
        "batch_analyses": [],
        "failed_analysis_batches": [],
        "analysis_status": "prepared",
        "analysis_errors": list(dict.fromkeys(errors)),
    }


def split_postings_into_batches_node(state: TalentScoutState) -> dict:
    batches = split_postings_into_batches(
        state.get("analysis_postings", []),
        batch_size=int(state.get("analysis_batch_size", 50)),
    )
    return {
        "analysis_batches": [batch.model_dump(mode="json") for batch in batches],
        "current_batch_index": 0,
        "analysis_status": "batches_ready",
    }


def analysis_batch_decision(
    state: TalentScoutState,
) -> Literal["analyse", "merge"]:
    if int(state.get("current_batch_index", 0)) < len(
        state.get("analysis_batches", [])
    ):
        return "analyse"
    return "merge"


def analyse_batch_node(
    state: TalentScoutState,
    *,
    analyzer: BatchAnalyzer | None = None,
    model: Any = None,
) -> dict:
    index = int(state.get("current_batch_index", 0))
    batches = state.get("analysis_batches", [])
    if index >= len(batches):
        return {"analysis_status": "batches_complete"}
    batch = AnalysisBatch.model_validate(batches[index])
    results = analyze_batches([batch], analyzer=analyzer, model=model)
    result = results[0]
    analyses = [
        BatchAnalysis.model_validate(item)
        for item in state.get("batch_analyses", [])
        if item.get("batch_id") != batch.batch_id
    ]
    analyses.append(result)
    failures = set(state.get("failed_analysis_batches", []))
    if result.failed_posting_ids:
        failures.add(result.batch_id)
    else:
        failures.discard(result.batch_id)
    return {
        "batch_analyses": [item.model_dump(mode="json") for item in analyses],
        "current_batch_index": index + 1,
        "failed_analysis_batches": sorted(failures),
        "analysis_status": "analysing",
    }


def merge_batch_results_node(state: TalentScoutState) -> dict:
    merged = merge_batch_results(state.get("batch_analyses", []))
    return {
        "merged_analysis": merged.model_dump(mode="json"),
        "failed_analysis_batches": merged.failed_batch_ids,
        "analysis_status": "merged",
    }


def calculate_market_statistics_node(
    state: TalentScoutState,
    *,
    rate_provider: CurrencyRateProvider | None = None,
) -> dict:
    statistics = calculate_market_statistics(
        state.get("analysis_postings", []),
        state.get("merged_analysis"),
        location=state.get("location"),
        requested_currency=state.get("currency"),
        rate_provider=rate_provider,
    )
    return {
        "demand_analysis": statistics.demand.model_dump(mode="json"),
        "compensation_analysis": statistics.compensation.model_dump(mode="json"),
        "skills_analysis": statistics.skills.model_dump(mode="json"),
        "confidence_notes": {
            key: value.model_dump(mode="json")
            for key, value in statistics.confidence_notes.items()
        },
        "market_statistics": statistics.model_dump(mode="json"),
        "analysis_status": "statistics_calculated",
    }


def generate_market_brief_node(
    state: TalentScoutState,
    *,
    model: Any = None,
) -> dict:
    brief = generate_market_brief(
        statistics=state["market_statistics"],
        postings=state.get("analysis_postings", []),
        merged_analysis=state.get("merged_analysis"),
        state=state,
        model=model,
    )
    return {
        "final_brief": brief.model_dump(mode="json"),
        "analysis_status": "brief_generated",
    }


def export_reports_node(
    state: TalentScoutState,
    *,
    report_directory: str | Path | None = "reports",
) -> dict:
    brief = state.get("final_brief")
    statistics = state.get("market_statistics")
    if not brief or not statistics:
        raise ValueError("Cannot export reports before the validated brief exists.")
    validated_brief = MarketBrief.model_validate(brief)
    validated_statistics = MarketStatistics.model_validate(statistics)
    json_text = render_json(validated_brief)
    markdown_text = render_markdown(validated_brief, validated_statistics)
    formats = set(state.get("report_formats") or ["json", "markdown"])
    if report_directory is None:
        return {
            "report_json": json_text,
            "report_markdown": markdown_text,
            "analysis_status": "complete",
        }
    directory = Path(report_directory)
    json_path = None
    markdown_path = None
    if "json" in formats:
        json_path = write_json_report(validated_brief, directory / "market_brief.json")
    else:
        (directory / "market_brief.json").unlink(missing_ok=True)
    if "markdown" in formats:
        markdown_path = write_markdown_report(
            validated_brief,
            directory / "market_brief.md",
            validated_statistics,
        )
    else:
        (directory / "market_brief.md").unlink(missing_ok=True)
    return {
        "report_json_path": str(json_path.resolve()) if json_path else None,
        "report_markdown_path": (
            str(markdown_path.resolve()) if markdown_path else None
        ),
        "report_json": json_text,
        "report_markdown": markdown_text,
        "analysis_status": "complete",
    }
