"""Stable, lossless sequential analysis batching."""

import hashlib
from typing import Any

from pydantic import BaseModel, Field

from ..models.job_posting import JobPosting


class AnalysisBatch(BaseModel):
    batch_id: str
    index: int = Field(ge=0)
    posting_ids: list[str]
    postings: list[dict[str, Any]]


def posting_identifier(posting: JobPosting) -> str:
    if posting.provider_job_id:
        return f"{posting.provider}:{posting.provider_job_id}"
    if posting.posting_url:
        return f"url:{posting.posting_url.rstrip('/').casefold()}"
    identity = "|".join(
        (
            posting.title.casefold(),
            (posting.employer or "").casefold(),
            (posting.location or "").casefold(),
        )
    )
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return f"fallback:{digest}"


def split_postings_into_batches(
    postings: list[JobPosting | dict[str, Any]],
    batch_size: int = 50,
) -> list[AnalysisBatch]:
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    normalized = [JobPosting.model_validate(posting) for posting in postings]
    batches: list[AnalysisBatch] = []
    for start in range(0, len(normalized), batch_size):
        chunk = normalized[start : start + batch_size]
        index = len(batches)
        ids = [posting_identifier(posting) for posting in chunk]
        if len(set(ids)) != len(ids):
            raise ValueError("Each analysis batch must contain unique posting IDs.")
        batches.append(
            AnalysisBatch(
                batch_id=f"batch-{index + 1:04d}",
                index=index,
                posting_ids=ids,
                postings=[posting.model_dump(mode="json") for posting in chunk],
            )
        )
    return batches
