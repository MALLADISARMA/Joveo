"""Deterministic relevance evaluation."""

from ..models.job_posting import JobPosting


def normalize_words(value: str | None) -> set[str]:
    if not value:
        return set()
    return {
        word
        for word in "".join(
            char if char.isalnum() else " " for char in value.casefold()
        ).split()
        if len(word) > 2
    }


def evaluate_postings(
    postings: list[JobPosting],
    role: str,
    title_variants: list[str],
    location: str,
) -> tuple[list[JobPosting], list[dict]]:
    relevant: list[JobPosting] = []
    rejected: list[dict] = []
    role_words = normalize_words(role)
    variant_words = set().union(*(normalize_words(v) for v in title_variants))
    location_words = normalize_words(location)

    for posting in postings:
        title_words = normalize_words(posting.title)
        identifier = bool(posting.provider_job_id and posting.posting_url)
        title_match = bool(title_words.intersection(role_words | variant_words))
        location_text = normalize_words(posting.location)
        location_match = (
            not location_words
            or not location_text
            or bool(location_words.intersection(location_text))
        )
        if identifier and title_match and location_match:
            relevant.append(posting)
        else:
            reasons = []
            if not identifier:
                reasons.append("Missing provider ID or posting URL")
            if not title_match:
                reasons.append(
                    "Title is not sufficiently related to the requested role"
                )
            if not location_match:
                reasons.append("Location does not match the requested area")
            rejected.append(
                {"posting": posting.model_dump(mode="json"), "reasons": reasons}
            )
    return relevant, rejected
