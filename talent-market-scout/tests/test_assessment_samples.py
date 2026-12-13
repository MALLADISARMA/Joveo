import json

from examples import assessment_samples


def test_assessment_samples_include_clear_and_resumed_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(assessment_samples, "SAMPLES_DIRECTORY", tmp_path)

    assessment_samples.main()

    clear_directory = tmp_path / "clear-request"
    ambiguous_directory = tmp_path / "ambiguous-request"
    for directory in (clear_directory, ambiguous_directory):
        assert (directory / "market_brief.json").is_file()
        assert (directory / "market_brief.md").is_file()
        assert (directory / "questions.json").is_file()
        brief = json.loads((directory / "market_brief.json").read_text(encoding="utf-8"))
        assert brief["run_notes"]["relevant_postings"] == 6
        assert any(
            "SYNTHETIC SAMPLE DATA ONLY" in warning
            for warning in brief["run_notes"]["analysis_warnings"]
        )

    clear_questions = json.loads(
        (clear_directory / "questions.json").read_text(encoding="utf-8")
    )
    assert clear_questions["original_request"] == "Data Analyst, Bangalore"
    assert clear_questions["questions"] == []
    assert clear_questions["resumed_same_thread"] is False

    ambiguous_questions = json.loads(
        (ambiguous_directory / "questions.json").read_text(encoding="utf-8")
    )
    assert ambiguous_questions["original_request"] == "Engineer, Texas"
    assert [item["field"] for item in ambiguous_questions["questions"]] == [
        "specialization",
        "target_area",
    ]
    assert ambiguous_questions["human_answers"] == {
        "specialization": "Software",
        "target_area": "Austin",
    }
    assert ambiguous_questions["resumed_same_thread"] is True
    assert ambiguous_questions["thread_id"].startswith("assessment-ambiguous-request-")
