"""Environment configuration and model factory."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


class ConfigurationError(RuntimeError):
    """Raised when environment configuration cannot be used safely."""


@dataclass(frozen=True)
class Settings:
    google_api_key: str | None
    google_model: str
    llm_provider: str
    adzuna_app_id: str | None
    adzuna_app_key: str | None
    adzuna_default_country: str
    adzuna_timeout_seconds: float
    adzuna_max_transport_retries: int
    adzuna_results_per_page: int
    adzuna_max_pages_per_query: int
    target_postings: int
    minimum_postings: int
    max_search_retries: int
    search_max_tool_calls_per_attempt: int
    search_max_tool_calls_total: int
    live_llm_enabled: bool
    analysis_batch_size: int
    analysis_target_period: str
    analysis_default_currency: str | None
    annual_working_hours: int
    confidence_high_min_postings: int
    confidence_medium_min_postings: int
    recommendation_min_salary_postings: int
    analysis_model_retries: int


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer.") from exc
    if value < minimum:
        raise ConfigurationError(f"{name} must be at least {minimum}.")
    return value


def _env_float(name: str, default: float, *, minimum: float = 0) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number.") from exc
    if value < minimum:
        raise ConfigurationError(f"{name} must be at least {minimum}.")
    return value


def get_settings() -> Settings:
    live_value = os.getenv("LIVE_LLM_ENABLED", "false").strip().casefold()
    if live_value not in {"true", "false", "1", "0", "yes", "no"}:
        raise ConfigurationError(
            "LIVE_LLM_ENABLED must be true or false."
        )
    return Settings(
        google_api_key=os.getenv("GOOGLE_API_KEY") or None,
        google_model=os.getenv("GOOGLE_MODEL", "gemini-3.8-flash"),
        llm_provider=os.getenv("LLM_PROVIDER", "google").lower(),
        adzuna_app_id=os.getenv("ADZUNA_APP_ID") or None,
        adzuna_app_key=os.getenv("ADZUNA_APP_KEY") or None,
        adzuna_default_country=os.getenv("ADZUNA_DEFAULT_COUNTRY", "in").lower(),
        adzuna_timeout_seconds=_env_float(
            "ADZUNA_TIMEOUT_SECONDS", 15.0, minimum=0.1
        ),
        adzuna_max_transport_retries=_env_int(
            "ADZUNA_MAX_TRANSPORT_RETRIES", 2, minimum=0
        ),
        adzuna_results_per_page=_env_int(
            "ADZUNA_RESULTS_PER_PAGE", 20, minimum=1
        ),
        adzuna_max_pages_per_query=_env_int(
            "ADZUNA_MAX_PAGES_PER_QUERY", 2, minimum=1
        ),
        target_postings=_env_int("TARGET_POSTINGS", 50, minimum=1),
        minimum_postings=_env_int("MIN_RELEVANT_POSTINGS", 20, minimum=1),
        max_search_retries=_env_int(
            "MAX_SEARCH_BROADENING_RETRIES", 2, minimum=0
        ),
        search_max_tool_calls_per_attempt=_env_int(
            "SEARCH_MAX_TOOL_CALLS_PER_ATTEMPT", 2, minimum=1
        ),
        search_max_tool_calls_total=_env_int(
            "SEARCH_MAX_TOOL_CALLS_TOTAL", 6, minimum=1
        ),
        live_llm_enabled=live_value in {"true", "1", "yes"},
        analysis_batch_size=_env_int("ANALYSIS_BATCH_SIZE", 50, minimum=1),
        analysis_target_period=os.getenv("ANALYSIS_TARGET_PERIOD", "annual").lower(),
        analysis_default_currency=os.getenv("ANALYSIS_DEFAULT_CURRENCY") or None,
        annual_working_hours=_env_int("ANNUAL_WORKING_HOURS", 2080, minimum=1),
        confidence_high_min_postings=_env_int(
            "CONFIDENCE_HIGH_MIN_POSTINGS", 30, minimum=1
        ),
        confidence_medium_min_postings=_env_int(
            "CONFIDENCE_MEDIUM_MIN_POSTINGS", 10, minimum=1
        ),
        recommendation_min_salary_postings=_env_int(
            "RECOMMENDATION_MIN_SALARY_POSTINGS", 3, minimum=1
        ),
        analysis_model_retries=_env_int("ANALYSIS_MODEL_RETRIES", 1, minimum=0),
    )


def create_google_model(model_name: str | None = None):
    """Create Gemini when the Google integration and key are available."""
    settings = get_settings()
    if not settings.google_api_key:
        raise RuntimeError(
            "GOOGLE_API_KEY is not configured. Live LLM tool calling is unavailable."
        )
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:
        raise RuntimeError("langchain-google-genai is not installed.") from exc
    return ChatGoogleGenerativeAI(
        model=model_name or settings.google_model,
        google_api_key=settings.google_api_key,
    )
