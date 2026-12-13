"""Deterministic intake and clarification nodes."""

from typing import Literal

from langgraph.types import interrupt

from ..utils.validators import (
    answer_is_available,
    is_unclear_answer,
    normalize_text,
)
from .state import ClarificationQuestion, TalentScoutState

GENERIC_ENGINEER_TOKENS = {"engineer", "engineering"}
GENERALIZED_LOCATION_TOKENS = {"texas", "california", "florida", "new york"}


def _parse_request(request_text: str) -> tuple[str | None, str | None]:
    parts = [normalize_text(part) for part in request_text.split(",", 1)]
    role = parts[0] if parts and parts[0] else None
    location = parts[1] if len(parts) == 2 and parts[1] else None
    return role, location


def _role_needs_specialization(role: str | None) -> bool:
    if not role:
        return True
    normalized = normalize_text(role).casefold()
    return normalized in GENERIC_ENGINEER_TOKENS


def _location_needs_specificity(location: str | None) -> bool:
    if not location:
        return True
    normalized = location.casefold()
    return normalized in GENERALIZED_LOCATION_TOKENS


def intake_node(state: TalentScoutState) -> dict:
    """Normalize input and detect missing or ambiguous required information."""
    request_text = normalize_text(state.get("request_text", ""))
    parsed_role, parsed_location = _parse_request(request_text)

    role = normalize_text(state.get("role")) or parsed_role
    location = normalize_text(state.get("location")) or parsed_location
    seniority = normalize_text(state.get("seniority")) or None
    work_mode = normalize_text(state.get("work_mode")) or None
    currency = normalize_text(state.get("currency")) or None

    clarifications: list[ClarificationQuestion] = []
    notes = list(state.get("run_notes", []))

    if not role:
        clarifications.append(
            {
                "field": "role",
                "question": "What job role or position are you hiring for?",
            }
        )
    elif _role_needs_specialization(role):
        clarifications.append(
            {
                "field": "specialization",
                "question": (
                    "Which type of engineer are you hiring: Software, Civil, "
                    "Mechanical or another specialization?"
                ),
            }
        )

    if not location:
        clarifications.append(
            {
                "field": "location",
                "question": "What city or area should the hiring search cover?",
            }
        )
    elif _location_needs_specificity(location):
        clarifications.append(
            {
                "field": "target_area",
                "question": (
                    f"Are you targeting a specific city in {location} "
                    "or the entire state?"
                ),
            }
        )

    needs_clarification = bool(clarifications)
    return {
        "request_text": request_text,
        "role": role,
        "location": location,
        "seniority": seniority,
        "work_mode": work_mode,
        "currency": currency,
        "clarifications": clarifications,
        "needs_clarification": needs_clarification,
        "intake_complete": False,
        "run_notes": notes,
    }


def clarification_decision(
    state: TalentScoutState,
) -> Literal["clear", "ambiguous"]:
    """Route clear intake directly to completion and ambiguous intake to interrupt."""
    return "clear" if not state["needs_clarification"] else "ambiguous"


def clarification_node(state: TalentScoutState) -> dict:
    """Interrupt for targeted clarification, then merge validated human answers."""
    questions = list(state.get("clarifications", []))

    payload = {
        "original_request": state["request_text"],
        "questions": questions,
    }
    answers = interrupt(payload)

    if not isinstance(answers, dict):
        answers = {}

    notes = list(state.get("run_notes", []))
    preserved_answers = dict(state.get("clarification_answers", {}))
    preserved_answers.update({key: str(value) for key, value in answers.items()})

    role = state.get("role")
    location = state.get("location")
    seniority = state.get("seniority")
    work_mode = state.get("work_mode")

    if answer_is_available(answers, "specialization"):
        specialization = normalize_text(answers["specialization"])
        if _role_needs_specialization(role):
            role = f"{specialization} Engineer"
    else:
        specialization = answers.get("specialization")
        if is_unclear_answer(specialization):
            notes.append(
                "Engineering specialization was unclear; "
                "the general engineering role was preserved."
            )

    if answer_is_available(answers, "target_area"):
        city = normalize_text(answers["target_area"])
        if location and location.casefold() in GENERALIZED_LOCATION_TOKENS:
            location = f"{city}, {location.title()}"
    else:
        target_area = answers.get("target_area")
        if is_unclear_answer(target_area):
            notes.append(
                "Target area was unclear; the broader location value was preserved."
            )

    if answer_is_available(answers, "seniority"):
        seniority = normalize_text(answers["seniority"])
    elif is_unclear_answer(answers.get("seniority")):
        notes.append("Senior level was unclear; no seniority assumption was made.")

    if answer_is_available(answers, "work_mode"):
        work_mode = normalize_text(answers["work_mode"])
    elif is_unclear_answer(answers.get("work_mode")):
        notes.append("Work arrangement was unclear; no work-mode assumption was made.")

    if not role:
        if answer_is_available(answers, "role"):
            role = normalize_text(answers["role"])
        elif is_unclear_answer(answers.get("role")):
            notes.append("Role was unclear; a specific role could not be determined.")

    if not location:
        if answer_is_available(answers, "location"):
            location = normalize_text(answers["location"])
        elif is_unclear_answer(answers.get("location")):
            notes.append(
                "Location was unclear; a specific location could not be determined."
            )

    return {
        "role": role,
        "location": location,
        "seniority": seniority,
        "work_mode": work_mode,
        "clarification_answers": preserved_answers,
        "needs_clarification": False,
        "run_notes": list(dict.fromkeys(notes)),
    }


def intake_complete_node(state: TalentScoutState) -> dict:
    """Mark successful Phase 1 intake completion."""
    return {
        "intake_complete": True,
        "needs_clarification": False,
        "run_notes": list(state.get("run_notes", [])),
    }
