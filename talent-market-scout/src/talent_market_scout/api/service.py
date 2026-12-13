"""Background execution adapter around the existing LangGraph workflow."""

import json
import logging
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from langgraph.types import Command

from ..graph.builder import build_talent_scout_graph
from ..graph.state import create_initial_state
from ..models.job_posting import JobPosting
from .schemas import SearchRequest
from .store import SQLiteStore

LOGGER = logging.getLogger(__name__)

STAGE_LABELS = {
    "intake_node": "Intake",
    "clarification_node": "Human clarification",
    "build_search_plan": "Search initialization",
    "search_agent": "Job discovery",
    "guard_search_tool_calls": "Search validation",
    "execute_search_tool": "Adzuna retrieval",
    "collect_search_results": "Deduplication and collection",
    "evaluate_postings": "Search evaluation",
    "broaden_search": "Search broadening",
    "search_complete": "Discovery complete",
    "prepare_analysis": "Analysis preparation",
    "split_analysis_batches": "Batch preparation",
    "analyse_batch": "Skill analysis",
    "merge_batch_results": "Batch aggregation",
    "calculate_market_statistics": "Market statistics",
    "generate_market_brief": "Report composition",
    "export_reports": "Report generation",
}


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _extract_interrupt(value: Any) -> dict[str, Any]:
    if isinstance(value, (tuple, list)) and value:
        value = value[0]
    if hasattr(value, "value"):
        value = value.value
    return value if isinstance(value, dict) else {"message": "Input required."}


class ExecutionService:
    """Runs isolated graph instances in a bounded thread pool."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        reports_directory: str | Path,
        graph_factory: Callable[..., Any] = build_talent_scout_graph,
        max_workers: int = 4,
    ) -> None:
        self.store = store
        self.reports_directory = Path(reports_directory).resolve()
        self.graph_factory = graph_factory
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="talent-scout",
        )
        self._lock = threading.RLock()
        self._graphs: dict[str, Any] = {}
        self._configs: dict[str, dict[str, Any]] = {}
        self._requests: dict[str, SearchRequest] = {}

    def start(self, request: SearchRequest) -> str:
        execution_id = str(uuid.uuid4())
        self.store.create_execution(
            execution_id=execution_id,
            role=request.role,
            location=request.location,
            target_postings=request.max_results,
        )
        with self._lock:
            self._requests[execution_id] = request
        self._executor.submit(self._run, execution_id, None)
        return execution_id

    def resume(self, execution_id: str, answers: dict[str, str]) -> None:
        with self._lock:
            graph = self._graphs.get(execution_id)
        execution = self.store.get_execution(execution_id)
        if not graph or not execution or execution["status"] != "awaiting_input":
            raise ValueError("This execution has no resumable clarification.")
        self.store.queue_resume(execution_id)
        self._executor.submit(
            self._run,
            execution_id,
            graph,
            Command(resume=answers),
        )

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _run(
        self,
        execution_id: str,
        graph: Any | None,
        graph_input: Any | None = None,
    ) -> None:
        execution = self.store.get_execution(execution_id)
        if execution is None:
            return
        request = self._requests.get(execution_id)
        if request is None:
            self._fail(execution_id, "Search request is unavailable.")
            return

        report_directory = self.reports_directory / execution_id
        report_directory.mkdir(parents=True, exist_ok=True)
        config = {"configurable": {"thread_id": execution_id}}
        try:
            if graph is None:
                graph = self.graph_factory(report_directory=report_directory)
                state = create_initial_state(
                    f"{request.role}, {request.location}",
                    role=request.role,
                    location=request.location,
                    currency=request.currency,
                )
                state["target_postings"] = request.max_results
                state["minimum_postings"] = request.max_results
                state["report_formats"] = ["json", "markdown"]
                state["thread_id"] = execution_id
                graph_input = state
                with self._lock:
                    self._graphs[execution_id] = graph
                    self._configs[execution_id] = config
            self.store.record_progress(
                execution_id,
                stage="workflow",
                message="LangGraph execution started.",
                counts={},
            )
            interrupt_data: dict[str, Any] | None = None
            latest_snapshot: dict[str, Any] = {}
            for update in graph.stream(
                graph_input,
                config=config,
                stream_mode="updates",
            ):
                if not isinstance(update, dict):
                    continue
                if "__interrupt__" in update:
                    interrupt_data = _extract_interrupt(update["__interrupt__"])
                    continue
                for node_name, _node_update in update.items():
                    stage = STAGE_LABELS.get(node_name, node_name.replace("_", " ").title())
                    try:
                        latest_snapshot = graph.get_state(config).values
                    except (AttributeError, KeyError, RuntimeError):
                        latest_snapshot = latest_snapshot or {}
                    self.store.record_progress(
                        execution_id,
                        stage=stage,
                        message=f"LangGraph completed stage: {stage}.",
                        counts=self._counts(latest_snapshot),
                    )

            try:
                latest_snapshot = graph.get_state(config).values
            except (AttributeError, KeyError, RuntimeError):
                latest_snapshot = latest_snapshot or {}

            if interrupt_data:
                questions = interrupt_data.get("questions", [])
                if not isinstance(questions, list):
                    questions = []
                safe_questions = [
                    {
                        "field": str(item.get("field", "")),
                        "question": str(item.get("question", "")),
                    }
                    for item in questions
                    if isinstance(item, dict)
                ]
                self.store.complete_execution(
                    execution_id,
                    status="awaiting_input",
                    stage="Human clarification",
                    message="Workflow paused for human clarification.",
                    result=self._result_payload(latest_snapshot),
                    counts=self._counts(latest_snapshot),
                    warnings=self._warnings(latest_snapshot),
                    clarification_questions=safe_questions,
                )
                return

            self._persist_result(execution_id, latest_snapshot, report_directory)
            self.store.complete_execution(
                execution_id,
                status="completed",
                stage="Complete",
                message="Workflow completed.",
                result=self._result_payload(latest_snapshot),
                counts=self._counts(latest_snapshot),
                errors=self._errors(latest_snapshot),
                warnings=self._warnings(latest_snapshot),
            )
            with self._lock:
                self._graphs.pop(execution_id, None)
                self._configs.pop(execution_id, None)
                self._requests.pop(execution_id, None)
        except Exception as exc:
            LOGGER.error(
                "Talent Market Scout execution failed "
                "(execution_id=%s, error_type=%s).",
                execution_id,
                type(exc).__name__,
            )
            try:
                self._persist_result(execution_id, latest_snapshot, report_directory)
            except Exception as persistence_error:
                LOGGER.error(
                    "Could not persist partial execution data "
                    "(execution_id=%s, error_type=%s).",
                    execution_id,
                    type(persistence_error).__name__,
                )
            self._fail(
                execution_id,
                f"Workflow failed safely ({type(exc).__name__}).",
                latest_snapshot=latest_snapshot,
            )

    def _persist_result(
        self,
        execution_id: str,
        state: dict[str, Any],
        report_directory: Path,
    ) -> None:
        execution = self.store.get_execution(execution_id)
        if execution is None:
            return
        brief = state.get("final_brief") or {}
        run_notes = brief.get("run_notes") or {}
        analyzed = int(run_notes.get("relevant_postings", 0))
        for report_format, filename in (
            ("json", "market_brief.json"),
            ("markdown", "market_brief.md"),
        ):
            path = report_directory / filename
            if not path.is_file():
                continue
            content = path.read_text(encoding="utf-8")
            self.store.add_report(
                report_id=str(uuid.uuid4()),
                execution_id=execution_id,
                report_format=report_format,
                role=execution["role"],
                location=execution["location"],
                analyzed_postings=analyzed,
                content=content,
            )

        skills_by_posting = (
            (state.get("skills_analysis") or {}).get("posting_skills") or {}
        )
        unique_postings: dict[str, dict[str, Any]] = {}
        for raw in state.get("relevant_postings", []):
            try:
                posting = JobPosting.model_validate(raw)
            except Exception:
                continue
            posting_id = f"{posting.provider}:{posting.provider_job_id}"
            unique_postings[posting_id] = {
                "posting_id": posting_id,
                "title": posting.title,
                "employer": posting.employer,
                "location": posting.location,
                "description": posting.description,
                "snippet": posting.snippet,
                "salary_min": posting.salary_min,
                "salary_max": posting.salary_max,
                "salary_currency": posting.salary_currency,
                "salary_period": posting.salary_period,
                "skills": skills_by_posting.get(posting_id, []),
                "job_type": posting.job_type,
                "category": posting.category,
                "created_at": (
                    posting.created_at.isoformat()
                    if hasattr(posting.created_at, "isoformat")
                    else str(posting.created_at)
                    if posting.created_at is not None
                    else None
                ),
                "source": posting.provider,
                "posting_url": posting.posting_url,
            }
        self.store.save_jobs(execution_id, list(unique_postings.values()))

    def _fail(
        self,
        execution_id: str,
        message: str,
        *,
        latest_snapshot: dict[str, Any] | None = None,
    ) -> None:
        state = latest_snapshot or {}
        try:
            self.store.complete_execution(
                execution_id,
                status="failed",
                stage="Failed",
                message=message,
                result=self._result_payload(state),
                counts=self._counts(state),
                errors=[message],
                warnings=self._warnings(state),
            )
        except KeyError:
            LOGGER.error("Failed execution record was not found.")
        with self._lock:
            self._graphs.pop(execution_id, None)
            self._configs.pop(execution_id, None)
            self._requests.pop(execution_id, None)

    @staticmethod
    def _counts(state: dict[str, Any]) -> dict[str, int]:
        return {
            "unique_postings": int(state.get("relevant_posting_count", 0)),
            "duplicates_removed": int(state.get("duplicate_posting_count", 0)),
            "api_calls": int(state.get("total_api_calls", 0)),
            "retry_count": int(state.get("retry_count", 0)),
            "current_batch": int(state.get("current_batch_index", 0)),
            "total_batches": len(state.get("analysis_batches", [])),
        }

    @staticmethod
    def _errors(state: dict[str, Any]) -> list[str]:
        errors = [str(item) for item in state.get("analysis_errors", [])]
        if state.get("last_search_error"):
            errors.append(str(state["last_search_error"]))
        return list(dict.fromkeys(errors))

    @staticmethod
    def _warnings(state: dict[str, Any]) -> list[str]:
        warnings = [str(item) for item in state.get("run_notes", [])]
        brief_notes = (state.get("final_brief") or {}).get("run_notes") or {}
        warnings.extend(
            str(item) for item in brief_notes.get("analysis_warnings", [])
        )
        return list(dict.fromkeys(warnings))

    @classmethod
    def _result_payload(cls, state: dict[str, Any]) -> dict[str, Any]:
        return _jsonable(
            {
                "search_status": state.get("search_status"),
                "analysis_status": state.get("analysis_status"),
                "relevant_posting_count": state.get("relevant_posting_count", 0),
                "unique_posting_count": state.get("unique_posting_count", 0),
                "duplicate_posting_count": state.get("duplicate_posting_count", 0),
                "total_api_calls": state.get("total_api_calls", 0),
                "retry_count": state.get("retry_count", 0),
                "relevant_postings": state.get("relevant_postings", []),
                "market_statistics": state.get("market_statistics"),
                "final_brief": state.get("final_brief"),
                "run_notes": cls._warnings(state),
            }
        )
