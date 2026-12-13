"""Evidence-preserving batch result merger."""

from ..schemas.analysis import BatchAnalysis, MergedAnalysis


def merge_batch_results(
    batch_results: list[BatchAnalysis | dict],
) -> MergedAnalysis:
    batches = [BatchAnalysis.model_validate(result) for result in batch_results]
    seen_batch_ids: set[str] = set()
    seen_posting_ids: set[str] = set()
    merged_postings = []
    failed_ids: set[str] = set()
    failed_batches: list[str] = []
    notes: list[str] = []
    accepted_batches: list[BatchAnalysis] = []
    for batch in batches:
        if batch.batch_id in seen_batch_ids:
            notes.append(f"Duplicate batch {batch.batch_id} was ignored.")
            continue
        seen_batch_ids.add(batch.batch_id)
        accepted_batches.append(batch)
        failed_ids.update(batch.failed_posting_ids)
        if batch.failed_posting_ids and not batch.postings:
            failed_batches.append(batch.batch_id)
        notes.extend(batch.analysis_notes)
        for posting_result in batch.postings:
            if posting_result.posting_id in seen_posting_ids:
                notes.append(
                    f"Duplicate analysis for posting {posting_result.posting_id} was ignored."
                )
                continue
            seen_posting_ids.add(posting_result.posting_id)
            merged_postings.append(posting_result)
            failed_ids.discard(posting_result.posting_id)
    return MergedAnalysis(
        batches=accepted_batches,
        postings=merged_postings,
        failed_posting_ids=sorted(failed_ids),
        failed_batch_ids=sorted(set(failed_batches)),
        notes=list(dict.fromkeys(notes)),
    )
