"""Deterministic Phase 4 sample executions; all provider results are simulated."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

from talent_market_scout.analysis.batching import AnalysisBatch
from talent_market_scout.graph.builder import build_talent_scout_graph
from talent_market_scout.graph.state import create_initial_state
from talent_market_scout.models.job_posting import JobPosting
from talent_market_scout.providers.base import ProviderError, ProviderResponse
from talent_market_scout.schemas.analysis import (
    BatchAnalysis,
    PostingAnalysis,
    SkillEvidence,
)

EXAMPLES = Path(__file__).resolve().parent
SKILLS = ("Python", "SQL", "PostgreSQL", "JavaScript", "Docker", "AWS")


class ScriptedSearchModel:
    def __init__(self) -> None:
        self.attempt = 0

    def bind_tools(self, _tools):
        return self

    def invoke(self, messages):
        if any(isinstance(message, ToolMessage) for message in messages):
            return AIMessage(content="Search complete.")
        self.attempt += 1
        retry = self.attempt - 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_jobs",
                    "args": {
                        "what": "Software Engineer",
                        "where": "India",
                        "country_code": "in",
                        "max_days_old": (30, 60, 90)[min(retry, 2)],
                        "distance_km": None,
                        "results_per_page": 20,
                        "max_pages": 2,
                    },
                    "id": f"sample-call-{self.attempt}",
                    "type": "tool_call",
                }
            ],
        )


class ScriptedBatchAnalyzer:
    def analyze_batch(self, batch: AnalysisBatch) -> BatchAnalysis:
        postings = []
        for raw in batch.postings:
            text = str(raw.get("description") or "")
            posting_id = f"{raw['provider']}:{raw['provider_job_id']}"
            evidence = [
                SkillEvidence(name=skill, evidence=skill)
                for skill in SKILLS
                if skill.casefold() in text.casefold()
            ]
            postings.append(
                PostingAnalysis(
                    posting_id=posting_id,
                    extracted_skills=evidence,
                    normalized_skills=[item.name for item in evidence],
                )
            )
        return BatchAnalysis(
            batch_id=batch.batch_id,
            posting_count=len(batch.posting_ids),
            successfully_analysed_count=len(postings),
            postings=postings,
        )


def make_posting(index: int, *, salary: bool = True) -> JobPosting:
    skills = [SKILLS[index % len(SKILLS)], SKILLS[(index + 1) % len(SKILLS)]]
    now = datetime.now(UTC)
    return JobPosting(
        provider="simulated-adzuna",
        provider_job_id=f"software-{index + 1:03d}",
        title="Software Engineer",
        employer=("Example Labs", "India Tech", "Sample Systems")[index % 3],
        location="India",
        description=(
            "SIMULATED RESPONSE ONLY. Required skills: " + ", ".join(skills) + "."
        ),
        posting_url=f"https://example.invalid/jobs/software-{index + 1:03d}",
        created_at=now - timedelta(days=index % 45),
        salary_min=900000 + (index % 10) * 50000 if salary else None,
        salary_max=1200000 + (index % 10) * 50000 if salary else None,
        salary_currency="INR" if salary else None,
        salary_period="annual" if salary else None,
        original_search_query="Software Engineer",
        deduplication_key=f"software-{index + 1:03d}",
    )


class SuccessProvider:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, _params):
        self.calls += 1
        postings = [make_posting(index, salary=index % 4 != 0) for index in range(20)]
        postings.append(postings[0].model_copy(deep=True))
        return ProviderResponse(postings=postings, count=21, api_calls=1)


class RecoveryProvider:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, _params):
        self.calls += 1
        if self.calls == 1:
            raise ProviderError(
                "Simulated Adzuna server failure.",
                api_calls=1,
            )
        start = 20 if self.calls == 2 else 30
        postings = [
            make_posting(index, salary=index % 3 != 0)
            for index in range(start, start + 10)
        ]
        return ProviderResponse(postings=postings, count=10, api_calls=1)


def run_sample(name: str, provider, output_directory: Path) -> dict:
    graph = build_talent_scout_graph(
        provider=provider,
        model=ScriptedSearchModel(),
        batch_analyzer=ScriptedBatchAnalyzer(),
        report_directory=output_directory,
    )
    state = create_initial_state("Software Engineer, India")
    state["target_postings"] = 20
    state["minimum_postings"] = 20
    state["report_formats"] = ["json", "markdown"]
    result = graph.invoke(
        state,
        config={"configurable": {"thread_id": f"phase4-{name}-{uuid.uuid4()}"}},
    )
    return result


def main() -> None:
    print("SIMULATED DATA ONLY - no live Adzuna or Gemini calls.")

    success_directory = EXAMPLES / "sample-success"
    success_directory.mkdir(parents=True, exist_ok=True)
    success = run_sample("success", SuccessProvider(), success_directory)
    print(
        "Success: "
        f"{success['relevant_posting_count']} unique postings, "
        f"{success['total_api_calls']} simulated API calls."
    )

    recovery_directory = EXAMPLES / "sample-failure-recovery"
    recovery_directory.mkdir(parents=True, exist_ok=True)
    recovery = run_sample("recovery", RecoveryProvider(), recovery_directory)
    print(
        "Recovery: "
        f"{recovery['relevant_posting_count']} retained postings after "
        "the simulated provider failure."
    )
    print("Generated JSON and Markdown reports under examples/.")


if __name__ == "__main__":
    main()
