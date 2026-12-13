"""Phase 2 search graph nodes."""

import json
import re
from typing import Literal

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from ..config import get_settings
from ..models.job_posting import JobPosting
from ..search.deduplication import deduplicate_postings
from ..search.planner import build_search_plan
from ..search.relevance import evaluate_postings
from ..search.retry_strategy import broaden_search_plan
from ..tools.jobs_search_tool import JobsSearchInput, search_query_key
from .state import TalentScoutState


def _safe_llm_error(exc: Exception, model_name: str) -> str:
    error_type = type(exc).__name__
    if error_type == "GoogleModelNotFoundError":
        return (
            f"Gemini model '{model_name}' was not found or is unavailable to this "
            "API key. Verify the exact model ID and key access in Google AI Studio."
        )

    if error_type == "GoogleInvalidRequestError":
        detail = " ".join(str(exc).split())
        detail = re.sub(
            r"(?i)(AIza[0-9A-Za-z_-]{20,}|AQ\.[A-Za-z0-9._-]{16,})",
            "[redacted]",
            detail,
        )
        detail = re.sub(
            r"(?i)(api[_-]?key|x-goog-api-key|authorization)(\s*[:=]\s*)"
            r"([^\s,;]+)",
            r"\1\2[redacted]",
            detail,
        )
        detail = detail[:400]
        return (
            f"Gemini rejected the request for model '{model_name}'"
            + (f": {detail}" if detail else ".")
        )

    return f"LLM invocation failed: {error_type}"


def build_search_plan_node(state: TalentScoutState) -> dict:
    plan = build_search_plan(
        role=state.get("role") or "General",
        location=state.get("location") or "",
        seniority=state.get("seniority"),
        work_mode=state.get("work_mode"),
        currency=state.get("currency"),
    )
    target_postings = state.get("target_postings")
    minimum_postings = state.get("minimum_postings")
    if target_postings is not None:
        plan.target_postings = max(1, int(target_postings))
    if minimum_postings is not None:
        plan.minimum_postings = max(1, int(minimum_postings))
    notes = list(state.get("run_notes", []))
    notes.extend(f"Search assumption: {item}" for item in plan.assumptions)
    return {
        "search_plan": plan.model_dump(),
        "search_attempts": 1,
        "tool_calls_this_attempt": 0,
        "search_status": "planned",
        "intake_complete": True,
        "run_notes": list(dict.fromkeys(notes)),
    }


def search_agent_node(state: TalentScoutState, model=None, tool=None) -> dict:
    plan_data = state.get("search_plan") or {}
    if not plan_data:
        return {"messages": [AIMessage(content="No search plan is available.")]}
    settings = get_settings()
    if (
        int(state.get("tool_calls_this_attempt", 0))
        >= settings.search_max_tool_calls_per_attempt
        or int(state.get("total_tool_calls", 0)) >= settings.search_max_tool_calls_total
    ):
        return {
            "messages": [AIMessage(content="Search-tool call budget reached.")],
            "run_notes": list(state.get("run_notes", []))
            + ["Search-tool call budget reached; retrieval stopped safely."],
        }

    plan_text = json.dumps(plan_data, ensure_ascii=False, sort_keys=True)
    system = SystemMessage(
        content=(
            "You are a job-market research agent. Use the available search_jobs tool "
            "to retrieve actual job postings according to the supplied search plan. "
            "Choose relevant title queries and search parameters. Do not fabricate "
            "jobs, employers, dates, salary values or URLs. Respect the requested "
            "location and configured limits. Python will decide whether enough postings "
            "exist and whether search retry limits have been reached."
        )
    )
    human = HumanMessage(
        content=(
            f"Original request: {state.get('request_text')}\n"
            f"Search plan: {plan_text}\n"
            f"Search attempt: {state.get('search_attempts', 1)}\n"
            f"Retry count: {state.get('retry_count', 0)}\n"
            f"Unique postings already collected: {state.get('unique_posting_count', 0)}"
            f"\nAlready executed searches: {state.get('executed_queries', [])}"
            f"\nTool-call budget remaining: "
            f"{settings.search_max_tool_calls_total - state.get('total_tool_calls', 0)}"
        )
    )
    if model is None:
        return {
            "messages": [
                AIMessage(content="Live LLM is not configured; no tool call was made.")
            ],
            "last_search_error": "LLM is not configured.",
            "search_status": "retrieval_failed",
        }
    try:
        bound_model = (
            model.bind_tools([tool]) if hasattr(model, "bind_tools") else model
        )
        response = bound_model.invoke([system, *state.get("messages", []), human])
    except Exception as exc:
        error = _safe_llm_error(exc, settings.google_model)
        return {
            "messages": [AIMessage(content="LLM invocation failed.")],
            "last_search_error": error,
            "search_status": "retrieval_failed",
        }
    return {"messages": [human, response]}


def guard_search_tool_calls_node(state: TalentScoutState) -> dict:
    """Validate, deduplicate and cap model tool calls before ToolNode executes them."""
    messages = state.get("messages", [])
    if not messages or not isinstance(messages[-1], AIMessage):
        return {}
    response = messages[-1]
    if not response.tool_calls:
        return {}
    plan = state.get("search_plan") or {}
    settings = get_settings()
    remaining = min(
        settings.search_max_tool_calls_per_attempt
        - int(state.get("tool_calls_this_attempt", 0)),
        settings.search_max_tool_calls_total - int(state.get("total_tool_calls", 0)),
    )
    already_executed = set(state.get("executed_queries", []))
    allowed = []
    skipped: list[str] = []
    seen_this_message: set[str] = set()
    for call in response.tool_calls:
        if len(allowed) >= max(remaining, 0):
            skipped.append("tool-call budget")
            continue
        args = call.get("args", {})
        try:
            validated = JobsSearchInput.model_validate(args)
        except Exception:
            skipped.append("invalid tool arguments")
            continue
        if call.get("name") != "search_jobs":
            skipped.append("unsupported tool")
            continue
        query = validated.what.casefold().strip()
        allowed_titles = {
            str(item).casefold().strip() for item in plan.get("title_variants", [])
        }
        if (
            query not in allowed_titles
            and query != str(plan.get("role", "")).casefold().strip()
        ):
            skipped.append("title outside search plan")
            continue
        if (
            validated.where.casefold().strip()
            != str(plan.get("location", "")).casefold().strip()
        ):
            skipped.append("location outside search plan")
            continue
        if (
            validated.country_code.casefold()
            != str(plan.get("country_code", "")).casefold()
        ):
            skipped.append("country outside search plan")
            continue
        if validated.max_days_old > int(plan.get("date_range_days", 30)):
            skipped.append("date range outside search plan")
            continue
        if validated.results_per_page > int(plan.get("results_per_page", 20)):
            skipped.append("page size outside search plan")
            continue
        if validated.max_pages > int(plan.get("maximum_pages", 2)):
            skipped.append("page count outside search plan")
            continue
        radius = plan.get("radius_km")
        if validated.distance_km is not None and (
            radius is None or validated.distance_km > int(radius)
        ):
            skipped.append("radius outside search plan")
            continue
        key = search_query_key(validated.model_dump())
        if key in already_executed or key in seen_this_message:
            skipped.append("duplicate query")
            continue
        seen_this_message.add(key)
        allowed.append(call)

    notes = list(state.get("run_notes", []))
    if skipped:
        notes.append(
            "Search tool calls skipped: " + ", ".join(sorted(set(skipped))) + "."
        )
    if not allowed:
        replacement = response.model_copy(
            update={"tool_calls": [], "invalid_tool_calls": []}
        )
        return {
            "messages": [replacement],
            "run_notes": list(dict.fromkeys(notes)),
        }
    if len(allowed) != len(response.tool_calls):
        replacement = response.model_copy(
            update={"tool_calls": allowed, "invalid_tool_calls": []}
        )
        return {
            "messages": [replacement],
            "run_notes": list(dict.fromkeys(notes)),
        }
    return {"run_notes": list(dict.fromkeys(notes))} if skipped else {}


def search_tool_routing(state: TalentScoutState) -> Literal["tools", "evaluate"]:
    messages = state.get("messages", [])
    if messages and isinstance(messages[-1], AIMessage) and messages[-1].tool_calls:
        return "tools"
    return "evaluate"


def collect_search_results_node(state: TalentScoutState) -> dict:
    new_postings: list[dict] = []
    api_calls = int(state.get("total_api_calls", 0))
    tool_calls = int(state.get("tool_calls_this_attempt", 0))
    total_tool_calls = int(state.get("total_tool_calls", 0))
    reported = int(state.get("total_api_reported_results", 0))
    error: str | None = None
    notes = list(state.get("run_notes", []))
    malformed_postings = 0

    messages = state.get("messages", [])
    latest_call_index = next(
        (
            index
            for index in range(len(messages) - 1, -1, -1)
            if isinstance(messages[index], AIMessage) and messages[index].tool_calls
        ),
        -1,
    )
    executed = list(state.get("executed_queries", []))
    if latest_call_index >= 0:
        call_ids = {
            call.get("id")
            for call in messages[latest_call_index].tool_calls
            if call.get("id")
        }
        for message in messages[latest_call_index + 1 :]:
            if (
                not isinstance(message, ToolMessage)
                or message.tool_call_id not in call_ids
            ):
                continue
            tool_calls += 1
            total_tool_calls += 1
            content = message.content
            try:
                if isinstance(content, str):
                    payload = json.loads(content)
                elif isinstance(content, dict):
                    payload = content
                else:
                    payload = {}
                if not isinstance(payload, dict):
                    raise ValueError("Tool response must be a JSON object.")
                if payload.get("error"):
                    error = str(payload["error"])
                if payload.get("api_call_made"):
                    api_calls += int(payload.get("api_call_count", 1))
                reported += int(payload.get("count", 0) or 0)
                posting_items = payload.get("postings", []) or []
                if not isinstance(posting_items, list):
                    raise ValueError("Tool postings must be a list.")
                for posting_item in posting_items:
                    try:
                        JobPosting.model_validate(posting_item)
                        new_postings.append(posting_item)
                    except Exception:
                        malformed_postings += 1
                search_key = payload.get("search_key")
                if search_key and search_key not in executed:
                    executed.append(search_key)
            except (TypeError, ValueError, json.JSONDecodeError):
                error = "Tool response was not valid structured data."

    existing: list[JobPosting] = []
    for item in [*state.get("postings", []), *new_postings]:
        try:
            existing.append(JobPosting.model_validate(item))
        except Exception:
            malformed_postings += 1
    if malformed_postings:
        notes.append(
            f"Skipped {malformed_postings} malformed job posting record(s); "
            "valid postings were preserved."
        )
    duplicate_count = max(0, len(existing) - len(deduplicate_postings(existing)))
    unique = deduplicate_postings(existing)
    plan = state.get("search_plan") or {}
    relevant, rejected = evaluate_postings(
        unique,
        plan.get("role", ""),
        plan.get("title_variants", []),
        plan.get("location", ""),
    )
    if error:
        notes.append(f"Search provider error: {error}")
        status = "retrieval_failed"
    else:
        status = "results_collected"

    return {
        "postings": [item.model_dump(mode="json") for item in unique],
        "relevant_postings": [item.model_dump(mode="json") for item in relevant],
        "rejected_postings": rejected,
        "unique_posting_count": len(unique),
        "relevant_posting_count": len(relevant),
        "total_api_calls": api_calls,
        "tool_calls_this_attempt": tool_calls,
        "total_api_reported_results": reported,
        "duplicate_posting_count": (
            int(state.get("duplicate_posting_count", 0)) + duplicate_count
        ),
        "last_search_error": error,
        "search_status": status,
        "run_notes": list(dict.fromkeys(notes)),
        "executed_queries": executed,
        "total_tool_calls": total_tool_calls,
    }


def evaluate_postings_node(state: TalentScoutState) -> dict:
    plan = state.get("search_plan") or {}
    count = int(state.get("relevant_posting_count", 0))
    minimum = int(plan.get("minimum_postings", 20))
    if count >= minimum:
        return {
            "search_status": "complete",
            "search_complete": True,
            "run_notes": list(state.get("run_notes", []))
            + [f"Enough relevant postings found: {count}/{minimum} minimum."],
        }
    if int(state.get("retry_count", 0)) >= min(get_settings().max_search_retries, 2):
        return {
            "search_status": "partial_results",
            "search_complete": True,
            "run_notes": list(state.get("run_notes", []))
            + [
                f"Two search-broadening retries exhausted; "
                f"retained {count} relevant unique postings."
            ],
        }
    return {"search_status": "needs_broadening"}


def broaden_search_plan_node(state: TalentScoutState) -> dict:
    current_retry = int(state.get("retry_count", 0))
    if current_retry >= min(get_settings().max_search_retries, 2):
        return {"search_complete": True, "search_status": "partial_results"}
    old_plan = state.get("search_plan")
    if not old_plan:
        return {}
    from ..search.planner import SearchPlan

    plan = SearchPlan.model_validate(old_plan)
    broadened = broaden_search_plan(plan, current_retry + 1)
    new_retry = current_retry + 1
    notes = list(state.get("run_notes", []))
    notes.append(
        f"Retry {new_retry}: broadened to {broadened.date_range_days} days "
        f"and search level {broadened.search_level}"
        + (f" with a {broadened.radius_km} km radius." if broadened.radius_km else ".")
    )
    return {
        "retry_count": new_retry,
        "search_attempts": int(state.get("search_attempts", 1)) + 1,
        "tool_calls_this_attempt": 0,
        "search_plan": broadened.model_dump(),
        "search_status": "broadened",
        "last_search_error": None,
        "run_notes": list(dict.fromkeys(notes)),
        "messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)],
    }


def search_complete_node(state: TalentScoutState) -> dict:
    return {
        "search_complete": True,
        "intake_complete": True,
        "run_notes": list(state.get("run_notes", [])),
    }
