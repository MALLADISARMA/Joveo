"""Runnable Phase 1 and offline Phase 2 demonstrations."""

import uuid

from langgraph.types import Command

from .graph.builder import build_talent_scout_graph
from .graph.state import create_initial_state
from .models.job_posting import JobPosting
from .providers.base import ProviderResponse


class OfflineJobsClient:
    """Clearly labeled synthetic provider for offline demonstration."""

    def __init__(self) -> None:
        self.calls = 0

    def search(self, params):
        self.calls += 1
        posting = JobPosting(
            provider="offline-fixture",
            provider_job_id=f"fixture-{self.calls}",
            title=params.what,
            employer="Synthetic Example Ltd",
            location=params.where,
            description="Synthetic posting used only for offline demonstration.",
            posting_url=f"https://example.invalid/jobs/{self.calls}",
            original_search_query=params.what,
            deduplication_key=f"fixture-{self.calls}",
        )
        return ProviderResponse(postings=[posting], count=1)


def main() -> None:
    """Run clear and ambiguous intake demonstrations."""
    graph = build_talent_scout_graph(provider=OfflineJobsClient())

    print("\n=== SCENARIO 1: CLEAR REQUEST ===")
    clear_state = create_initial_state("Data Analyst, Bangalore")
    clear_result = graph.invoke(
        clear_state,
        config={"configurable": {"thread_id": f"demo-clear-{uuid.uuid4()}"}},
    )
    print(clear_result)

    print("\n=== SCENARIO 2: AMBIGUOUS REQUEST ===")
    ambiguous_thread_id = f"demo-ambiguous-{uuid.uuid4()}"
    ambiguous_config = {"configurable": {"thread_id": ambiguous_thread_id}}
    ambiguous_state = create_initial_state("Engineer, Texas")
    interrupted_result = graph.invoke(ambiguous_state, config=ambiguous_config)
    print("Interrupt payload:")
    print(interrupted_result.get("__interrupt__"))

    human_answers = {
        "specialization": "Software",
        "target_area": "Austin",
        "seniority": "Entry-level",
        "work_mode": "Hybrid",
    }
    print("Simulated human answers:")
    print(human_answers)

    resumed_result = graph.invoke(
        Command(resume=human_answers),
        config=ambiguous_config,
    )
    print("Resumed state:")
    print(resumed_result)


if __name__ == "__main__":
    main()
