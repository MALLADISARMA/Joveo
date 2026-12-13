"""Deterministic posting volume, recency and employer analysis."""

from datetime import UTC, datetime, timedelta
from typing import Any

from ..models.job_posting import JobPosting
from ..schemas.analysis import DemandAnalysis, EmployerCount
from .batching import posting_identifier


def _posting_date(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def unique_postings(postings: list[JobPosting | dict[str, Any]]) -> list[JobPosting]:
    """Deduplicate by strongest available identity without merging distinct IDs."""
    seen: set[str] = set()
    result: list[JobPosting] = []
    for raw in postings:
        posting = JobPosting.model_validate(raw)
        key = posting_identifier(posting)
        if key not in seen:
            seen.add(key)
            result.append(posting)
    return result


def analyze_demand(
    postings: list[JobPosting | dict[str, Any]],
    as_of: datetime | None = None,
) -> DemandAnalysis:
    unique = unique_postings(postings)
    reference = as_of or datetime.now(UTC)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=UTC)
    reference = reference.astimezone(UTC)
    cutoff_7 = reference - timedelta(days=7)
    cutoff_30 = reference - timedelta(days=30)
    cutoff_90 = reference - timedelta(days=90)

    buckets = {"7": 0, "8_30": 0, "31_90": 0, "older": 0, "unknown": 0, "future": 0}
    bucket_ids: dict[str, list[str]] = {key: [] for key in buckets}
    employers: dict[str, tuple[str, list[str]]] = {}
    for posting in unique:
        posting_id = posting_identifier(posting)
        created = _posting_date(posting.created_at)
        if created is None:
            buckets["unknown"] += 1
            bucket_ids["unknown"].append(posting_id)
        elif created > reference:
            buckets["future"] += 1
            bucket_ids["future"].append(posting_id)
        elif created >= cutoff_7:
            buckets["7"] += 1
            bucket_ids["7"].append(posting_id)
        elif created >= cutoff_30:
            buckets["8_30"] += 1
            bucket_ids["8_30"].append(posting_id)
        elif created >= cutoff_90:
            buckets["31_90"] += 1
            bucket_ids["31_90"].append(posting_id)
        else:
            buckets["older"] += 1
            bucket_ids["older"].append(posting_id)

        raw_employer = " ".join((posting.employer or "").split())
        display = raw_employer or "Unknown employer"
        key = display.casefold()
        if key not in employers:
            employers[key] = (display, [])
        employers[key][1].append(posting_id)

    employer_counts = [
        EmployerCount(
            employer=name,
            posting_count=len(ids),
            supporting_posting_ids=sorted(set(ids)),
        )
        for name, ids in employers.values()
    ]
    employer_counts.sort(
        key=lambda item: (-item.posting_count, item.employer.casefold())
    )
    notes: list[str] = []
    if buckets["unknown"]:
        notes.append(f"{buckets['unknown']} postings had missing or invalid dates.")
    if buckets["future"]:
        notes.append(
            f"{buckets['future']} postings had future dates and were excluded from recency buckets."
        )
    if any(item.employer == "Unknown employer" for item in employer_counts):
        notes.append("Missing employer names are grouped as Unknown employer.")
    return DemandAnalysis(
        as_of=reference,
        total_relevant_postings=len(unique),
        last_7_days=buckets["7"],
        days_8_to_30=buckets["8_30"],
        days_31_to_90=buckets["31_90"],
        older_than_90_days=buckets["older"],
        unknown_date_count=buckets["unknown"],
        future_date_count=buckets["future"],
        recency_supporting_ids=bucket_ids,
        employer_counts=employer_counts,
        top_employers=[item.employer for item in employer_counts[:10]],
        notes=notes,
    )
