"""Conservative annual compensation statistics."""

from datetime import UTC, date, datetime
from typing import Any

from ..config import get_settings
from ..models.job_posting import JobPosting
from ..schemas.analysis import (
    CompensationAnalysis,
    ExcludedSalary,
    SalaryObservation,
)
from .batching import posting_identifier
from .currency_converter import (
    CurrencyConverter,
    CurrencyRateProvider,
)
from .demand_analyzer import unique_postings
from .salary_parser import annualize_salary, parse_salary


def default_currency_for_location(location: str | None) -> str | None:
    if not location:
        return None
    place = location.casefold()
    if any(
        token in place
        for token in (
            "india",
            "bangalore",
            "bengaluru",
            "mumbai",
            "delhi",
            "pune",
            "hyderabad",
        )
    ):
        return "INR"
    if any(
        token in place
        for token in (
            "united states",
            "usa",
            "texas",
            "austin",
            "new york",
            "california",
            "seattle",
        )
    ):
        return "USD"
    if any(token in place for token in ("united kingdom", "uk", "london", "england")):
        return "GBP"
    return None


def _percentile(values: list[float], percentile: float) -> float | None:
    """Inclusive linear interpolation (the common Type 7 percentile method)."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def analyze_compensation(
    postings: list[JobPosting | dict[str, Any]],
    *,
    requested_currency: str | None = None,
    location: str | None = None,
    rate_provider: CurrencyRateProvider | None = None,
    annual_hours: int | None = None,
    as_of: date | None = None,
) -> CompensationAnalysis:
    settings = get_settings()
    if settings.analysis_target_period.casefold() != "annual":
        raise ValueError("ANALYSIS_TARGET_PERIOD currently supports only 'annual'.")
    annual_hours = annual_hours or settings.annual_working_hours
    if annual_hours < 1:
        raise ValueError("annual_hours must be positive")
    unique = unique_postings(postings)
    target = (
        requested_currency
        or settings.analysis_default_currency
        or default_currency_for_location(location)
    )
    target = target.upper() if target else None
    converter = CurrencyConverter(rate_provider)
    analysis_date = as_of or date.today()
    observations: list[SalaryObservation] = []
    exclusions: list[ExcludedSalary] = []
    disclosed = 0
    parseable = 0
    predicted_count = 0
    rates_used: set[str] = set()
    assumptions: list[str] = [
        f"Annualized hourly compensation assumes {annual_hours:,} working hours per year."
    ]
    if target and not (requested_currency or settings.analysis_default_currency):
        assumptions.append(
            f"{target} selected as the documented default currency for {location or 'the market location'}."
        )

    for posting in unique:
        posting_id = posting_identifier(posting)
        raw_salary = getattr(posting, "salary_raw", None)
        disclosed_here = bool(raw_salary and raw_salary.strip()) or any(
            getattr(posting, field, None) is not None
            for field in ("salary_min", "salary_max")
        )
        if disclosed_here:
            disclosed += 1
        parsed = parse_salary(posting, posting_id=posting_id)
        assumptions.extend(f"{posting_id}: {warning}" for warning in parsed.warnings)
        if parsed.predicted:
            predicted_count += 1
        if not parsed.parsed:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="No parseable compensation was disclosed.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        parseable += 1
        if not parsed.currency:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="Salary currency is missing or ambiguous.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        period = parsed.original_period
        if period not in {"annual", "monthly", "weekly", "hourly"}:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="Salary period is unknown; it was not annualized.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        if not target:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="No target currency could be determined for this market.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        minimum = parsed.original_min
        maximum = parsed.original_max
        if minimum is None or maximum is None:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="Salary amounts could not be parsed.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        try:
            annual_min = annualize_salary(minimum, period, annual_hours)
            annual_max = annualize_salary(maximum, period, annual_hours)
        except ValueError:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="Salary period could not be normalized.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        posting_date = posting.created_at
        assumed_rate_date = False
        if isinstance(posting_date, datetime):
            posting_day = (
                posting_date.date()
                if posting_date.tzinfo
                else posting_date.replace(tzinfo=UTC).date()
            )
        elif isinstance(posting_date, str):
            try:
                posting_day = datetime.fromisoformat(
                    posting_date.replace("Z", "+00:00")
                ).date()
            except ValueError:
                posting_day = analysis_date
                assumed_rate_date = True
        else:
            posting_day = analysis_date
            assumed_rate_date = True
        converted_min = converter.convert(
            annual_min, parsed.currency, target, posting_day
        )
        converted_max = converter.convert(
            annual_max, parsed.currency, target, posting_day
        )
        if converted_min is None or converted_max is None:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason=f"No verified {parsed.currency}-to-{target} exchange rate was available.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        low_value, low_quote = converted_min
        high_value, high_quote = converted_max
        representative = (low_value + high_value) / 2
        if representative <= 0:
            exclusions.append(
                ExcludedSalary(
                    posting_id=posting_id,
                    reason="Salary range must have a positive midpoint.",
                    original_string=parsed.original_salary_string,
                )
            )
            continue
        assumptions_for_posting: list[str] = []
        if assumed_rate_date:
            assumptions_for_posting.append(
                "Analysis date used for exchange-rate date because posting date is unknown."
            )
        observations.append(
            SalaryObservation(
                posting_id=posting_id,
                representative_annual_salary=representative,
                currency=target,
                original_min=minimum,
                original_max=maximum,
                original_currency=parsed.currency,
                original_period=period,
                predicted=parsed.predicted,
                exchange_rate=low_quote.rate,
                exchange_rate_date=low_quote.rate_date,
                exchange_rate_source=low_quote.source,
                assumptions=assumptions_for_posting,
            )
        )
        rates_used.add(low_quote.source)

    values = [item.representative_annual_salary for item in observations]
    p25 = _percentile(values, 0.25)
    p50 = _percentile(values, 0.5)
    p75 = _percentile(values, 0.75)
    disclosure_percentage = (disclosed / len(unique) * 100) if unique else 0.0
    return CompensationAnalysis(
        relevant_postings=len(unique),
        disclosed_postings=disclosed,
        parseable_postings=parseable,
        normalized_postings=len(observations),
        predicted_postings=predicted_count,
        excluded_postings=len(exclusions),
        disclosure_percentage=disclosure_percentage,
        target_currency=target,
        p25=p25,
        p50=p50,
        p75=p75,
        iqr=(p75 - p25) if p25 is not None and p75 is not None else None,
        observations=observations,
        exclusions=exclusions,
        assumptions=assumptions,
        exchange_rate_sources=sorted(rates_used),
    )
