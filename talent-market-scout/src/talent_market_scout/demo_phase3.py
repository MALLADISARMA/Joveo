"""Offline Phase 3 demonstration with clearly synthetic market postings."""

from datetime import UTC, date, datetime, timedelta
from tempfile import TemporaryDirectory

from .analysis.batch_analyzer import analyze_batches
from .analysis.batching import AnalysisBatch, split_postings_into_batches
from .analysis.brief_generator import generate_market_brief
from .analysis.currency_converter import StaticCurrencyRateProvider
from .analysis.merger import merge_batch_results
from .analysis.statistics import calculate_market_statistics
from .models.job_posting import JobPosting
from .reporting.json_report import write_json_report
from .reporting.markdown_report import write_markdown_report
from .schemas.analysis import BatchAnalysis, PostingAnalysis, SkillEvidence

SKILL_SET = (
    "Python",
    "SQL",
    "PostgreSQL",
    "JavaScript",
    "Kubernetes",
    "Docker",
    "AWS",
)
EMPLOYERS = ("Synthetic Labs", "Example Analytics", "Demo Systems", "Market Fixtures")


def create_synthetic_postings(count: int) -> list[JobPosting]:
    if count < 0:
        raise ValueError("count cannot be negative")
    now = datetime.now(UTC)
    postings: list[JobPosting] = []
    for index in range(count):
        skills = [SKILL_SET[index % len(SKILL_SET)]]
        skills.append(SKILL_SET[(index + 1) % len(SKILL_SET)])
        description = (
            "SYNTHETIC FIXTURE ONLY. Required skills: "
            + ", ".join(skills)
            + ". This is not a real employer advertisement."
        )
        salary_min = salary_max = None
        currency = period = None
        if index % 4:
            currency = "USD" if index % 10 == 0 else "INR"
            period = "annual"
            salary_min = 750000 + (index % 25) * 10000
            salary_max = salary_min + 200000
            if currency == "USD":
                salary_min = 90000 + (index % 10) * 1000
                salary_max = salary_min + 15000
        postings.append(
            JobPosting(
                provider="synthetic-fixture",
                provider_job_id=f"synthetic-{index + 1:04d}",
                title="Data Analyst" if index % 5 else "Business Data Analyst",
                employer=EMPLOYERS[index % len(EMPLOYERS)],
                location="Bangalore",
                description=description,
                posting_url=f"https://example.invalid/synthetic/{index + 1}",
                created_at=now - timedelta(days=(index * 7) % 140),
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency=currency,
                salary_period=period,
                salary_is_predicted=index % 13 == 0,
                original_search_query="synthetic fixture",
                deduplication_key=f"synthetic-{index + 1:04d}",
            )
        )
    return postings


class ScriptedSyntheticAnalyzer:
    """Uses the explicitly labelled fixture skills without calling a model."""

    def analyze_batch(self, batch: AnalysisBatch) -> BatchAnalysis:
        analyses = []
        for raw in batch.postings:
            text = raw.get("description") or ""
            posting_id = f"{raw['provider']}:{raw['provider_job_id']}"
            skills = [
                SkillEvidence(name=skill, evidence=skill)
                for skill in SKILL_SET
                if skill.casefold() in text.casefold()
            ]
            analyses.append(
                PostingAnalysis(
                    posting_id=posting_id,
                    extracted_skills=skills,
                    normalized_skills=[skill.name for skill in skills],
                )
            )
        return BatchAnalysis(
            batch_id=batch.batch_id,
            posting_count=len(batch.posting_ids),
            successfully_analysed_count=len(analyses),
            postings=analyses,
        )


def run_scenario(count: int, output_directory) -> None:
    postings = create_synthetic_postings(count)
    batches = split_postings_into_batches(postings, batch_size=50)
    analyses = analyze_batches(batches, analyzer=ScriptedSyntheticAnalyzer())
    merged = merge_batch_results(analyses)
    rates = StaticCurrencyRateProvider(
        {("USD", "INR"): 83.0},
        source="synthetic demo rate (not live FX)",
        rate_date=date.today(),
    )
    statistics = calculate_market_statistics(
        postings,
        merged,
        location="Bangalore",
        rate_provider=rates,
    )
    brief = generate_market_brief(
        statistics=statistics,
        postings=postings,
        merged_analysis=merged,
        state={
            "role": "Data Analyst",
            "location": "Bangalore",
            "request_text": "Data Analyst, Bangalore (synthetic demonstration)",
        },
    )
    directory = output_directory / f"synthetic-{count}"
    json_path = write_json_report(brief, directory / "market_brief.json")
    markdown_path = write_markdown_report(
        brief, directory / "market_brief.md", statistics
    )
    print(
        f"{count} synthetic postings -> {len(batches)} batches; "
        f"{statistics.demand.total_relevant_postings} analysed; "
        f"{statistics.compensation.normalized_postings} salary observations."
    )
    print(f"Generated {json_path.name} and {markdown_path.name} (synthetic only).")


def main() -> None:
    print("OFFLINE ONLY: all records and currency rates below are synthetic fixtures.")
    with TemporaryDirectory(prefix="talent-market-scout-phase3-") as directory:
        from pathlib import Path

        output_directory = Path(directory)
        run_scenario(25, output_directory)
        run_scenario(250, output_directory)
    print("No Adzuna or Gemini requests were made.")


if __name__ == "__main__":
    main()
