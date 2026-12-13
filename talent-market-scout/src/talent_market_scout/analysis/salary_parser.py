"""Conservative salary parsing without guessing missing units or currencies."""

import math
import re
from typing import Any

from ..models.job_posting import JobPosting
from ..schemas.analysis import SalaryParseResult

_NUMBER = re.compile(
    r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(lpa|lakhs?|k)?",
    re.IGNORECASE,
)
_CURRENCY_CODES = ("INR", "USD", "GBP", "EUR", "AUD", "CAD", "SGD", "JPY", "ZAR")


def _period(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.casefold().replace("-", " ").strip()
    if normalized in {"year", "years", "annual", "annum"} or any(
        token in normalized
        for token in (
            "lpa",
            "per year",
            "per annum",
            "yearly",
            "annual",
            "annually",
            "/year",
        )
    ):
        return "annual"
    if normalized in {"month", "monthly"} or any(
        token in normalized for token in ("monthly", "per month", "/month")
    ):
        return "monthly"
    if normalized in {"week", "weekly"} or any(
        token in normalized for token in ("weekly", "per week", "/week")
    ):
        return "weekly"
    if normalized in {"hour", "hourly"} or any(
        token in normalized for token in ("per hour", "/hour", "/hr", "an hour")
    ):
        return "hourly"
    return None


def _currency(
    raw: str, explicit: str | None, location: str | None
) -> tuple[str | None, list[str]]:
    warnings: list[str] = []
    if explicit and explicit.strip().upper() in _CURRENCY_CODES:
        return explicit.strip().upper(), warnings
    upper = raw.upper()
    for code in _CURRENCY_CODES:
        if re.search(rf"\b{code}\b", upper):
            return code, warnings
    if "₹" in raw:
        return "INR", warnings
    if "€" in raw:
        return "EUR", warnings
    if "£" in raw:
        return "GBP", warnings
    if "$" in raw:
        place = (location or "").casefold()
        if any(
            part in place
            for part in (
                "united states",
                "usa",
                "texas",
                "austin",
                "new york",
                "california",
            )
        ):
            return "USD", [
                "USD inferred from US market location because only '$' was supplied."
            ]
        warnings.append("Currency symbol '$' is ambiguous; no currency was assumed.")
        return None, warnings
    return None, warnings


def parse_salary(
    value: JobPosting | dict[str, Any] | str,
    *,
    location: str | None = None,
    posting_id: str | None = None,
    predicted: bool = False,
) -> SalaryParseResult:
    """Parse provider fields or a salary string and preserve every source value."""
    data: dict[str, Any]
    if isinstance(value, JobPosting):
        data = value.model_dump(mode="python")
    elif isinstance(value, dict):
        data = value
    elif isinstance(value, str):
        data = {"salary_raw": value}
    else:
        raise TypeError("salary input must be a JobPosting, dict, or string")

    raw = data.get("salary_raw") or data.get("salary_string") or data.get("salary")
    raw_string = str(raw).strip() if raw is not None else None
    job_location = location or data.get("location")
    job_id = posting_id or data.get("posting_id")
    if not job_id:
        provider_id = data.get("provider_job_id")
        provider_name = data.get("provider")
        posting_url = data.get("posting_url")
        if provider_id and provider_name:
            job_id = f"{provider_name}:{provider_id}"
        elif posting_url:
            job_id = f"url:{posting_url}"
        else:
            job_id = "unknown"
    is_predicted = bool(data.get("salary_is_predicted", predicted))
    warnings: list[str] = []

    low = _finite_nonnegative(data.get("salary_min"))
    high = _finite_nonnegative(data.get("salary_max"))
    explicit_currency = data.get("salary_currency") or data.get("currency")
    period_raw = data.get("salary_period") or data.get("period")

    if low is not None or high is not None:
        if low is None:
            low = high
        if high is None:
            high = low
        currency, currency_warnings = _currency(
            raw_string or str(explicit_currency or ""), explicit_currency, job_location
        )
        warnings.extend(currency_warnings)
        normalized_period = (_period(str(period_raw)) if period_raw else None) or (
            _period(raw_string) if raw_string else None
        )
        if not normalized_period:
            warnings.append("Salary period is missing or unrecognized.")
        if not currency:
            warnings.append("Salary currency is missing or unrecognized.")
        if low > high:
            low, high = high, low
            warnings.append(
                "Salary range endpoints were reversed and have been ordered."
            )
        return SalaryParseResult(
            posting_id=str(job_id),
            original_salary_string=raw_string,
            original_min=low,
            original_max=high,
            currency=currency,
            original_period=normalized_period
            or (str(period_raw) if period_raw else None),
            parsed=True,
            predicted=is_predicted,
            warnings=warnings,
        )

    if not raw_string:
        return SalaryParseResult(
            posting_id=str(job_id),
            parsed=False,
            predicted=is_predicted,
            warnings=["No compensation was disclosed."],
        )

    currency, currency_warnings = _currency(raw_string, explicit_currency, job_location)
    warnings.extend(currency_warnings)
    numbers = _NUMBER.findall(raw_string)
    amounts: list[float] = []
    for number_text, multiplier in numbers:
        amount = float(number_text.replace(",", ""))
        suffix = multiplier.casefold()
        if suffix in {"lpa", "lakh", "lakhs"}:
            amount *= 100_000
        elif suffix == "k":
            amount *= 1_000
        amounts.append(amount)
    detected_period = _period(raw_string) or (
        _period(str(period_raw)) if period_raw else None
    )
    if not detected_period:
        warnings.append("Salary period is missing or unrecognized.")
    if not currency:
        warnings.append("Salary currency is missing or unrecognized.")
    if not amounts:
        warnings.append("Salary format could not be parsed.")
        return SalaryParseResult(
            posting_id=str(job_id),
            original_salary_string=raw_string,
            currency=currency,
            original_period=detected_period
            or (str(period_raw) if period_raw else None),
            parsed=False,
            predicted=is_predicted,
            warnings=warnings,
        )
    if len(amounts) > 2:
        warnings.append("More than two salary amounts were found; using the first two.")
    low = amounts[0]
    high = amounts[1] if len(amounts) > 1 else low
    if low > high:
        low, high = high, low
        warnings.append("Salary range endpoints were reversed and have been ordered.")
    return SalaryParseResult(
        posting_id=str(job_id),
        original_salary_string=raw_string,
        original_min=low,
        original_max=high,
        currency=currency,
        original_period=detected_period or (str(period_raw) if period_raw else None),
        parsed=True,
        predicted=is_predicted,
        warnings=warnings,
    )


def _finite_nonnegative(value: Any) -> float | None:
    if value is None:
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    return amount if math.isfinite(amount) and amount >= 0 else None


def annualize_salary(amount: float, period: str, annual_hours: int = 2080) -> float:
    if annual_hours <= 0:
        raise ValueError("annual_hours must be greater than zero")
    if period == "annual":
        return amount
    if period == "monthly":
        return amount * 12
    if period == "weekly":
        return amount * 52
    if period == "hourly":
        return amount * annual_hours
    raise ValueError(f"Unknown salary period: {period}")
