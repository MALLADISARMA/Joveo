"""Keep automated tests offline even when a developer enables live services."""

import pytest


@pytest.fixture(autouse=True)
def disable_live_llm_for_tests(monkeypatch):
    monkeypatch.setenv("LIVE_LLM_ENABLED", "false")
