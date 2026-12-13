"""Tests for the real Phase 1 LangGraph intake workflow."""

import uuid

import pytest
from langgraph.types import Command

from talent_market_scout.graph.builder import build_talent_scout_graph
from talent_market_scout.graph.state import create_initial_state


@pytest.fixture
def graph(tmp_path):
    return build_talent_scout_graph(report_directory=tmp_path)


def new_config() -> dict:
    return {"configurable": {"thread_id": str(uuid.uuid4())}}


def interrupt_payload(result: dict) -> dict:
    interrupts = result.get("__interrupt__", [])
    assert interrupts, "The graph did not pause with an interrupt"
    return interrupts[0].value


def test_clear_request_skips_clarification(graph):
    result = graph.invoke(
        create_initial_state("Data Analyst, Bangalore"),
        config=new_config(),
    )

    assert result["role"] == "Data Analyst"
    assert result["location"] == "Bangalore"
    assert result["needs_clarification"] is False
    assert result["intake_complete"] is True
    assert "__interrupt__" not in result


def test_engineer_texas_triggers_interrupt(graph):
    result = graph.invoke(
        create_initial_state("Engineer, Texas"),
        config=new_config(),
    )

    assert "__interrupt__" in result
    assert result["needs_clarification"] is True


def test_interrupt_payload_contains_targeted_questions(graph):
    result = graph.invoke(
        create_initial_state("Engineer, Texas"),
        config=new_config(),
    )
    payload = interrupt_payload(result)

    assert payload["original_request"] == "Engineer, Texas"
    questions = " ".join(question["question"] for question in payload["questions"])
    assert "specialization" in questions.lower() or "engineer" in questions.lower()
    assert "Texas" in questions


def test_same_thread_resumes_and_merges_valid_answers(graph):
    config = new_config()
    graph.invoke(create_initial_state("Engineer, Texas"), config=config)

    result = graph.invoke(
        Command(
            resume={
                "specialization": "Software",
                "target_area": "Austin",
                "seniority": "Entry-level",
                "work_mode": "Hybrid",
            }
        ),
        config=config,
    )

    assert result["role"] == "Software Engineer"
    assert result["location"] == "Austin, Texas"
    assert result["seniority"] == "Entry-level"
    assert result["work_mode"] == "Hybrid"
    assert result["intake_complete"] is True


@pytest.mark.parametrize(
    ("answer", "expected_role", "expected_location"),
    [
        ("Not sure", "Engineer", "Texas"),
        ("Any", "Engineer", "Texas"),
        ("", "Engineer", "Texas"),
    ],
)
def test_vague_answers_preserve_original_values(
    graph, answer, expected_role, expected_location
):
    config = new_config()
    graph.invoke(create_initial_state("Engineer, Texas"), config=config)

    result = graph.invoke(
        Command(
            resume={
                "specialization": answer,
                "target_area": answer,
                "seniority": answer,
                "work_mode": answer,
            }
        ),
        config=config,
    )

    assert result["role"] == expected_role
    assert result["location"] == expected_location
    assert result["intake_complete"] is True


def test_vague_answers_create_run_notes(graph):
    config = new_config()
    graph.invoke(create_initial_state("Engineer, Texas"), config=config)

    result = graph.invoke(
        Command(
            resume={
                "specialization": "Not sure",
                "target_area": "Any",
                "seniority": "",
                "work_mode": "Doesn't matter",
            }
        ),
        config=config,
    )

    notes = " ".join(result["run_notes"]).lower()
    assert "specialization" in notes
    assert "target area" in notes
    assert "senior" in notes
    assert "work" in notes
