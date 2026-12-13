"""Reusable posting deduplication."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..models.job_posting import JobPosting


def normalize_text(value: str | None) -> str:
    return " ".join((value or "").split()).casefold()


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    tracking = {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "ref",
    }
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.casefold() not in tracking
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), "")
    ).rstrip("/")


def deduplication_key(posting: JobPosting) -> str:
    if posting.provider and posting.provider_job_id:
        return (
            f"provider:{posting.provider.casefold()}:{posting.provider_job_id.strip()}"
        )
    if posting.posting_url:
        return f"url:{normalize_url(posting.posting_url)}"
    title = re.sub(r"\W+", " ", normalize_text(posting.title)).strip()
    employer = re.sub(r"\W+", " ", normalize_text(posting.employer)).strip()
    location = re.sub(r"\W+", " ", normalize_text(posting.location)).strip()
    return f"fields:{title}|{employer}|{location}"


def deduplicate_postings(postings: list[JobPosting]) -> list[JobPosting]:
    result: list[JobPosting] = []
    seen: set[str] = set()
    for posting in postings:
        url_key = (
            f"url:{normalize_url(posting.posting_url)}" if posting.posting_url else ""
        )
        fields_key = deduplication_key(posting)
        if posting.provider_job_id:
            provider_key = f"provider:{posting.provider.casefold()}:{posting.provider_job_id.strip()}"
        else:
            provider_key = ""
        keys = {key for key in (provider_key, url_key, fields_key) if key}
        if seen.intersection(keys):
            continue
        seen.update(keys)
        posting.deduplication_key = provider_key or url_key or fields_key
        result.append(posting)
    return result
