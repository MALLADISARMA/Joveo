"""Deterministic text validation helpers."""

from collections.abc import Mapping
from typing import Any

UNCLEAR_ANSWER_WORDS = {
    "not sure",
    "any",
    "doesn't matter",
    "does not matter",
    "unknown",
    "no preference",
}


def normalize_text(value: Any) -> str:
    """Normalize a text value and return an empty string for missing values."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()


def is_unclear_answer(value: Any) -> bool:
    """Return whether a human answer should be treated as vague."""
    text = normalize_text(value)
    if not text:
        return True
    return text.casefold() in UNCLEAR_ANSWER_WORDS


def answer_is_available(answers: Mapping[str, Any] | None, key: str) -> bool:
    """Return whether an answer exists and is sufficiently specific."""
    if not isinstance(answers, Mapping):
        return False
    return not is_unclear_answer(answers.get(key))
