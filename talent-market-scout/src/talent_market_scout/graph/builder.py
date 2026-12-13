"""Explicit LangGraph StateGraph construction."""

from functools import partial
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from ..config import get_settings
from ..providers.adzuna import AdzunaJobsClient
from ..tools.jobs_search_tool import create_jobs_search_tool
from .analysis_nodes import (
    analyse_batch_node,
    analysis_batch_decision,
    calculate_market_statistics_node,
    export_reports_node,
    generate_market_brief_node,
    merge_batch_results_node,
    prepare_analysis_node,
    split_postings_into_batches_node,
)
from .intake import (
    clarification_decision,
    clarification_node,
    intake_complete_node,
    intake_node,
)
from .routing import enough_postings_decision
from .search_nodes import (
    broaden_search_plan_node,
    build_search_plan_node,
    collect_search_results_node,
    evaluate_postings_node,
    guard_search_tool_calls_node,
    search_agent_node,
    search_complete_node,
    search_tool_routing,
)
from .state import TalentScoutState


def build_talent_scout_graph(
    provider=None,
    model=None,
    *,
    analysis_model=None,
    batch_analyzer=None,
    rate_provider=None,
    report_directory: str | Path | None = "reports",
):
    """Build the complete graph; live LLM access is opt-in via settings or injection."""
    settings = get_settings()
    if provider is None:
        provider = AdzunaJobsClient(
            app_id=settings.adzuna_app_id,
            app_key=settings.adzuna_app_key,
            timeout=settings.adzuna_timeout_seconds,
            max_transport_retries=settings.adzuna_max_transport_retries,
            max_pages=settings.adzuna_max_pages_per_query,
        )
    if model is None and settings.live_llm_enabled:
        try:
            from ..config import create_google_model

            model = create_google_model()
        except RuntimeError:
            model = None
    if analysis_model is None:
        analysis_model = model
    search_tool = create_jobs_search_tool(None, provider)

    graph_builder = StateGraph(TalentScoutState)
    graph_builder.add_node("intake_node", intake_node)
    graph_builder.add_node("clarification_node", clarification_node)
    graph_builder.add_node("intake_complete_node", intake_complete_node)
    graph_builder.add_node(
        "build_search_plan",
        build_search_plan_node,
    )
    graph_builder.add_node(
        "search_agent",
        partial(search_agent_node, model=model, tool=search_tool),
    )
    graph_builder.add_node("execute_search_tool", ToolNode([search_tool]))
    graph_builder.add_node("guard_search_tool_calls", guard_search_tool_calls_node)
    graph_builder.add_node("collect_search_results", collect_search_results_node)
    graph_builder.add_node("evaluate_postings", evaluate_postings_node)
    graph_builder.add_node("broaden_search", broaden_search_plan_node)
    graph_builder.add_node("search_complete", search_complete_node)
    graph_builder.add_node("prepare_analysis", prepare_analysis_node)
    graph_builder.add_node("split_analysis_batches", split_postings_into_batches_node)
    graph_builder.add_node(
        "analyse_batch",
        partial(analyse_batch_node, analyzer=batch_analyzer, model=analysis_model),
    )
    graph_builder.add_node("merge_batch_results", merge_batch_results_node)
    graph_builder.add_node(
        "calculate_market_statistics",
        partial(calculate_market_statistics_node, rate_provider=rate_provider),
    )
    graph_builder.add_node(
        "generate_market_brief",
        partial(generate_market_brief_node, model=analysis_model),
    )
    graph_builder.add_node(
        "export_reports",
        partial(export_reports_node, report_directory=report_directory),
    )

    graph_builder.add_edge(START, "intake_node")
    graph_builder.add_conditional_edges(
        "intake_node",
        clarification_decision,
        {"clear": "build_search_plan", "ambiguous": "clarification_node"},
    )
    graph_builder.add_edge("clarification_node", "build_search_plan")
    graph_builder.add_edge("intake_complete_node", "build_search_plan")
    graph_builder.add_edge("build_search_plan", "search_agent")
    graph_builder.add_edge("search_agent", "guard_search_tool_calls")
    graph_builder.add_conditional_edges(
        "guard_search_tool_calls",
        search_tool_routing,
        {"tools": "execute_search_tool", "evaluate": "evaluate_postings"},
    )
    graph_builder.add_edge("execute_search_tool", "collect_search_results")
    graph_builder.add_edge("collect_search_results", "search_agent")
    graph_builder.add_conditional_edges(
        "evaluate_postings",
        enough_postings_decision,
        {"finish": "search_complete", "broaden": "broaden_search"},
    )
    graph_builder.add_edge("broaden_search", "search_agent")
    graph_builder.add_edge("search_complete", "prepare_analysis")
    graph_builder.add_edge("prepare_analysis", "split_analysis_batches")
    graph_builder.add_conditional_edges(
        "split_analysis_batches",
        analysis_batch_decision,
        {"analyse": "analyse_batch", "merge": "merge_batch_results"},
    )
    graph_builder.add_conditional_edges(
        "analyse_batch",
        analysis_batch_decision,
        {"analyse": "analyse_batch", "merge": "merge_batch_results"},
    )
    graph_builder.add_edge("merge_batch_results", "calculate_market_statistics")
    graph_builder.add_edge("calculate_market_statistics", "generate_market_brief")
    graph_builder.add_edge("generate_market_brief", "export_reports")
    graph_builder.add_edge("export_reports", END)

    checkpointer = InMemorySaver()
    return graph_builder.compile(checkpointer=checkpointer)
