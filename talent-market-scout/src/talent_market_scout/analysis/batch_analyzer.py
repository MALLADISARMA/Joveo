"""Sequential batch runner with injected offline or live analyzers."""

from typing import Any, Protocol

from ..config import get_settings
from ..schemas.analysis import BatchAnalysis
from .batching import AnalysisBatch
from .skills_analyzer import extract_batch_skills


class BatchAnalyzer(Protocol):
    def analyze_batch(self, batch: AnalysisBatch) -> BatchAnalysis:
        """Analyze a single batch."""


def analyze_batches(
    batches: list[AnalysisBatch],
    *,
    analyzer: BatchAnalyzer | None = None,
    model: Any = None,
) -> list[BatchAnalysis]:
    """Run batches in order and retain a failure record for every failed batch."""
    outputs: list[BatchAnalysis] = []
    for batch in batches:
        try:
            if analyzer is not None:
                result = analyzer.analyze_batch(batch)
                result = BatchAnalysis.model_validate(result)
            elif model is not None:
                settings = get_settings()
                result = extract_batch_skills(
                    batch, model, max_retries=settings.analysis_model_retries
                )
            else:
                result = BatchAnalysis(
                    batch_id=batch.batch_id,
                    posting_count=len(batch.posting_ids),
                    successfully_analysed_count=0,
                    failed_posting_ids=list(batch.posting_ids),
                    analysis_notes=["LLM skill extraction is disabled."],
                )
            if result.batch_id != batch.batch_id:
                raise ValueError("Analyzer returned a result for a different batch.")
            outputs.append(result)
        except Exception as exc:
            outputs.append(
                BatchAnalysis(
                    batch_id=batch.batch_id,
                    posting_count=len(batch.posting_ids),
                    successfully_analysed_count=0,
                    failed_posting_ids=list(batch.posting_ids),
                    analysis_notes=[f"Batch analysis failed: {type(exc).__name__}."],
                )
            )
    return outputs
