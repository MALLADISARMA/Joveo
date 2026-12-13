"""Generate the assessment's clear and clarification sample runs."""

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from examples.phase4_samples import ScriptedBatchAnalyzer
from talent_market_scout.graph.builder import build_talent_scout_graph
from talent_market_scout.graph.state import create_initial_state
from talent_market_scout.models.job_posting import JobPosting
from talent_market_scout.providers.base import ProviderResponse
from talent_market_scout.reporting.json_report import write_json_report
from talent_market_scout.reporting.markdown_report import write_markdown_report
from talent_market_scout.schemas.brief import BriefNarrative, MarketBrief

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIRECTORY = PROJECT_ROOT / "samples"
SYNTHETIC_DATA_NOTICE = (
    "SYNTHETIC SAMPLE DATA ONLY. These fixture postings are not live job-market "
    "evidence and must not be used for hiring or compensation decisions."
)
SAMPLE_DESCRIPTIONS = (
    "Responsibilities include Python, SQL, and dashboard reporting.",
    "Work with SQL, PostgreSQL, and cross-functional product teams.",
    "Build data pipelines with Python, Docker, and AWS.",
    "Use JavaScript, SQL, and analytics to support business decisions.",
    "Develop Python services and maintain PostgreSQL databases.",
    "Create reporting workflows with SQL, Docker, and cloud services.",
)


class SyntheticJobsProvider:
    """Return explicitly synthetic fixtures without contacting an external API."""

    def search(self, params):
        currency = "INR" if params.country_code == "in" else "USD"
        today = datetime.now(UTC)
        postings = [
            JobPosting(
                provider="synthetic-assessment-fixture",
                provider_job_id=f"{params.country_code}-{index + 1:03d}",
                title=params.what,
                employer=("Example Analytics", "Sample Systems", "Demo Works")[
                    index % 3
                ],
                location=params.where,
                description=SAMPLE_DESCRIPTIONS[index % len(SAMPLE_DESCRIPTIONS)],
                snippet="Synthetic fixture for an offline assessment example.",
                posting_url=(
                    "https://example.invalid/synthetic/"
                    f"{params.country_code}-{index + 1:03d}"
                ),
                created_at=today - timedelta(days=index),
                salary_min=(900_000 + index * 50_000)
                if currency == "INR"
                else (80_000 + index * 5_000),
                salary_max=(1_200_000 + index * 50_000)
                if currency == "INR"
                else (110_000 + index * 5_000),
                salary_currency=currency,
                salary_period="annual",
                salary_is_predicted=False,
                original_search_query=params.what,
                deduplication_key=f"{params.country_code}-{index + 1:03d}",
            )
            for index in range(6)
        ]
        return ProviderResponse(postings=postings, count=len(postings), api_calls=1)


class AssessmentModel:
    """Script tool calls deterministically from the graph's search plan."""

    def __init__(self) -> None:
        self.call_number = 0

    def bind_tools(self, _tools):
        return self

    def invoke(self, messages):
        if any(isinstance(message, ToolMessage) for message in messages):
            return AIMessage(content="Search results received.")

        prompt = next(
            message.content
            for message in reversed(messages)
            if isinstance(message, HumanMessage)
        )
        plan_match = re.search(r"Search plan: (\{.*\})\nSearch attempt:", prompt)
        if plan_match is None:
            raise ValueError("The search prompt did not contain a valid search plan.")
        plan = json.loads(plan_match.group(1))
        self.call_number += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_jobs",
                    "args": {
                        "what": plan["role"],
                        "where": plan["location"],
                        "country_code": plan["country_code"],
                        "max_days_old": 30,
                        "results_per_page": 20,
                        "max_pages": 1,
                    },
                    "id": f"assessment-sample-{self.call_number}",
                    "type": "tool_call",
                }
            ],
        )

    def with_structured_output(self, schema):
        if schema is not BriefNarrative:
            raise ValueError(f"Unsupported structured output schema: {schema!r}")
        return AssessmentNarrativeModel()


class AssessmentNarrativeModel:
    """Return a validated, explicitly synthetic two-sentence narrative."""

    def invoke(self, messages):
        evidence = json.loads(messages[-1].content)
        role = evidence["role"]
        location = evidence["location"]
        return BriefNarrative(
            summary=(
                f"This synthetic sample illustrates the {role} market in {location}. "
                "Its fixture postings do not represent real hiring demand."
            ),
            hiring_outlook_reason=(
                "No hiring outlook can be inferred from synthetic demonstration data."
            ),
        )


def _interrupt_payload(result: dict[str, Any]) -> dict[str, Any]:
    interrupts = result.get("__interrupt__", [])
    if not interrupts:
        raise RuntimeError("The ambiguous sample did not pause for clarification.")
    payload = getattr(interrupts[0], "value", None)
    if not isinstance(payload, dict) or not payload.get("questions"):
        raise RuntimeError("The ambiguous sample paused without clarification questions.")
    return payload


def _run_sample(
    *,
    name: str,
    request_text: str,
    human_answers: dict[str, str] | None = None,
) -> None:
    output_directory = SAMPLES_DIRECTORY / name
    thread_id = f"assessment-{name}-{uuid.uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}
    graph = build_talent_scout_graph(
        provider=SyntheticJobsProvider(),
        model=AssessmentModel(),
        analysis_model=AssessmentModel(),
        batch_analyzer=ScriptedBatchAnalyzer(),
        report_directory=output_directory,
    )
    state = create_initial_state(request_text)
    state["target_postings"] = 5
    state["minimum_postings"] = 5
    state["report_formats"] = ["json", "markdown"]

    asked_questions: list[dict[str, str]] = []
    answers = human_answers or {}
    if human_answers is not None:
        paused_state = graph.invoke(state, config=config)
        interrupt_data = _interrupt_payload(paused_state)
        asked_questions = interrupt_data["questions"]
        result = graph.invoke(Command(resume=human_answers), config=config)
    else:
        result = graph.invoke(state, config=config)

    brief_data = result.get("final_brief")
    if not isinstance(brief_data, dict):
        raise RuntimeError(f"The {name} sample completed without a final brief.")
    brief = MarketBrief.model_validate(brief_data)
    if SYNTHETIC_DATA_NOTICE not in brief.run_notes.analysis_warnings:
        brief.run_notes.analysis_warnings.append(SYNTHETIC_DATA_NOTICE)

    output_directory.mkdir(parents=True, exist_ok=True)
    write_json_report(brief, output_directory / "market_brief.json")
    write_markdown_report(brief, output_directory / "market_brief.md")
    questions_record = {
        "original_request": request_text,
        "questions": asked_questions,
        "human_answers": answers,
        "resumed_same_thread": human_answers is not None,
        "thread_id": thread_id,
        "data_notice": SYNTHETIC_DATA_NOTICE,
    }
    (output_directory / "questions.json").write_text(
        json.dumps(questions_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"{name}: {brief.run_notes.relevant_postings} synthetic postings; "
        f"{len(asked_questions)} clarification question(s)."
    )


def main() -> None:
    """Write the two assessment scenarios without live API calls."""
    _run_sample(
        name="clear-request",
        request_text="Data Analyst, Bangalore",
    )
    _run_sample(
        name="ambiguous-request",
        request_text="Engineer, Texas",
        human_answers={
            "specialization": "Software",
            "target_area": "Austin",
        },
    )
    print(f"Sample artifacts written to {SAMPLES_DIRECTORY}")


if __name__ == "__main__":
    main()
