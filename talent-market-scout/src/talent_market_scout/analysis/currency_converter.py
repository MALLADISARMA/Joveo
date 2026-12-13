"""Injectable, run-cached currency conversion with no implicit network calls."""

from datetime import date
from typing import Protocol

from pydantic import BaseModel, Field


class CurrencyRate(BaseModel):
    source_currency: str
    target_currency: str
    rate: float = Field(gt=0)
    rate_date: date
    source: str


class CurrencyRateProvider(Protocol):
    def get_rate(
        self, source_currency: str, target_currency: str, on_date: date
    ) -> CurrencyRate | None:
        """Return a dated, attributable FX quote or None when unavailable."""


class NoCurrencyRateProvider:
    """Safe default that never fetches or invents exchange rates."""

    def get_rate(
        self, source_currency: str, target_currency: str, on_date: date
    ) -> CurrencyRate | None:
        return None


class StaticCurrencyRateProvider:
    """Deterministic provider for offline analysis and tests."""

    def __init__(
        self,
        rates: dict[tuple[str, str], float],
        *,
        source: str = "injected test rate",
        rate_date: date | None = None,
    ) -> None:
        self.rates = {
            (source_code.upper(), target_code.upper()): float(rate)
            for (source_code, target_code), rate in rates.items()
        }
        self.source = source
        self.rate_date = rate_date or date.today()

    def get_rate(
        self, source_currency: str, target_currency: str, on_date: date
    ) -> CurrencyRate | None:
        key = (source_currency.upper(), target_currency.upper())
        rate = self.rates.get(key)
        if rate is None:
            return None
        return CurrencyRate(
            source_currency=key[0],
            target_currency=key[1],
            rate=rate,
            rate_date=self.rate_date,
            source=self.source,
        )


class CurrencyConverter:
    def __init__(self, provider: CurrencyRateProvider | None = None) -> None:
        self.provider = provider or NoCurrencyRateProvider()
        self._cache: dict[tuple[str, str, date], CurrencyRate | None] = {}

    def quote(
        self, source_currency: str, target_currency: str, on_date: date
    ) -> CurrencyRate | None:
        source = source_currency.upper()
        target = target_currency.upper()
        key = (source, target, on_date)
        if key not in self._cache:
            if source == target:
                self._cache[key] = CurrencyRate(
                    source_currency=source,
                    target_currency=target,
                    rate=1.0,
                    rate_date=on_date,
                    source="identity",
                )
            else:
                self._cache[key] = self.provider.get_rate(source, target, on_date)
        return self._cache[key]

    def convert(
        self,
        amount: float,
        source_currency: str,
        target_currency: str,
        on_date: date,
    ) -> tuple[float, CurrencyRate] | None:
        quote = self.quote(source_currency, target_currency, on_date)
        if quote is None:
            return None
        return amount * quote.rate, quote
