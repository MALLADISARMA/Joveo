"""Evidence-validated skill extraction and deterministic skill counts."""

import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ..models.job_posting import JobPosting
from ..schemas.analysis import (
    BatchAnalysis,
    PostingAnalysis,
    SkillCount,
    SkillExtractionResult,
    SkillsAnalysis,
)
from .batching import AnalysisBatch, posting_identifier
from .skill_normalizer import evidence_names_skill, normalize_skill

MAX_DESCRIPTION_CHARS = 6000


def _compact(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def extract_batch_skills(
    batch: AnalysisBatch,
    model: Any,
    *,
    max_retries: int = 1,
) -> BatchAnalysis:
    """Use structured model output, retaining only source-supported evidence."""
    posting_data: dict[str, dict[str, Any]] = {}
    for raw in batch.postings:
        posting = JobPosting.model_validate(raw)
        posting_id = posting_identifier(posting)
        posting_data[posting_id] = {
            "title": posting.title,
            "description": (posting.description or posting.snippet or "")[
                :MAX_DESCRIPTION_CHARS
            ],
        }
    valid_ids = set(batch.posting_ids)
    payload = [
        {"posting_id": posting_id, **data} for posting_id, data in posting_data.items()
    ]
    system = SystemMessage(
        content=(
            "Extract only skills explicitly supported by the supplied job postings. "
            "Associate each skill with its posting_id and include a short exact evidence "
            "quote from that posting. Do not invent requirements or infer technologies "
            "without evidence. Preserve source wording in the skill name."
        )
    )
    human = HumanMessage(content=str(payload))
    last_error: Exception | None = None
    for _attempt in range(max_retries + 1):
        try:
            structured_model = model.with_structured_output(SkillExtractionResult)
            raw_result = structured_model.invoke([system, human])
            result = SkillExtractionResult.model_validate(raw_result)
            accepted: list[PostingAnalysis] = []
            seen_ids: set[str] = set()
            warnings_by_id: dict[str, list[str]] = {}
            for item in result.postings:
                if item.posting_id not in valid_ids:
                    continue
                if item.posting_id in seen_ids:
                    warnings_by_id.setdefault(item.posting_id, []).append(
                        "Duplicate posting analysis returned by the model."
                    )
                    continue
                seen_ids.add(item.posting_id)
                source = _compact(posting_data[item.posting_id]["description"])
                supported = []
                local_warnings = list(item.warnings)
                for skill in item.extracted_skills:
                    evidence = _compact(skill.evidence)
                    if evidence not in source or not evidence_names_skill(
                        skill.name, skill.evidence
                    ):
                        local_warnings.append(
                            f"Discarded unsupported evidence for skill '{skill.name}'."
                        )
                        continue
                    supported.append(skill)
                normalized = sorted(
                    {
                        normalize_skill(skill.name)
                        for skill in supported
                        if normalize_skill(skill.name)
                    },
                    key=str.casefold,
                )
                accepted.append(
                    PostingAnalysis(
                        posting_id=item.posting_id,
                        extracted_skills=supported,
                        normalized_skills=normalized,
                        warnings=local_warnings
                        + warnings_by_id.get(item.posting_id, []),
                    )
                )
            accepted_ids = {item.posting_id for item in accepted}
            failed = sorted(valid_ids - accepted_ids)
            return BatchAnalysis(
                batch_id=batch.batch_id,
                posting_count=len(batch.posting_ids),
                successfully_analysed_count=len(accepted),
                failed_posting_ids=failed,
                postings=accepted,
                analysis_notes=(
                    ["Some model-returned evidence was rejected as unsupported."]
                    if any(item.warnings for item in accepted)
                    else []
                ),
            )
        except Exception as exc:
            last_error = exc
    failed_ids = sorted(valid_ids)
    return BatchAnalysis(
        batch_id=batch.batch_id,
        posting_count=len(batch.posting_ids),
        successfully_analysed_count=0,
        failed_posting_ids=failed_ids,
        analysis_notes=[
            f"Structured skill extraction failed: {type(last_error).__name__}."
        ],
    )


def analyze_skills(
    postings: list[JobPosting | dict[str, Any]],
    batch_analyses: list[BatchAnalysis | dict[str, Any]],
    *,
    failed_posting_ids: list[str] | None = None,
) -> SkillsAnalysis:
    normalized_postings = [JobPosting.model_validate(item) for item in postings]
    total = len(normalized_postings)
    mapping: dict[str, set[str]] = {}
    failures = set(failed_posting_ids or [])
    valid_ids = {posting_identifier(posting) for posting in normalized_postings}
    for raw_batch in batch_analyses:
        batch = BatchAnalysis.model_validate(raw_batch)
        failures.update(batch.failed_posting_ids)
        for result in batch.postings:
            if result.posting_id not in valid_ids:
                continue
            skill_set = mapping.setdefault(result.posting_id, set())
            for name in result.normalized_skills:
                canonical = normalize_skill(name)
                if canonical:
                    skill_set.add(canonical)
            for skill in result.extracted_skills:
                canonical = normalize_skill(skill.name)
                if canonical:
                    skill_set.add(canonical)
    inverse: dict[str, set[str]] = {}
    for posting_id, names in mapping.items():
        for name in names:
            inverse.setdefault(name, set()).add(posting_id)
    skills = [
        SkillCount(
            skill=name,
            posting_count=len(ids),
            percentage=(len(ids) / total * 100) if total else 0,
            supporting_posting_ids=sorted(ids),
        )
        for name, ids in inverse.items()
    ]
    skills.sort(key=lambda item: (-item.posting_count, item.skill.casefold()))
    return SkillsAnalysis(
        relevant_postings=total,
        skills=skills,
        posting_skills={
            posting_id: sorted(names, key=str.casefold)
            for posting_id, names in mapping.items()
        },
        failed_posting_ids=sorted(failures),
    )
