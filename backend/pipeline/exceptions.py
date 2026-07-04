"""
Exception hierarchy for the scanner pipeline.

All pipeline errors inherit from ScannerError.  FastAPI exception
handlers map these to the correct HTTP status codes and error_code
values defined in the design's error table.

Used by: APIClient, FilterEngine, RiskCalculator, Scanner pipeline.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.models.schemas import Candidate


class ScannerError(Exception):
    """Base class for all scanner pipeline errors."""


class UpstreamError(ScannerError):
    """
    Raised by APIClient when all retries are exhausted.

    `error_code` maps to the HTTP 502 error table:
      UPSTREAM_RATE_LIMIT  — all retries consumed due to HTTP 429
      UPSTREAM_TIMEOUT     — all retries consumed due to timeout
      UPSTREAM_ERROR       — other non-transient upstream failure
    """

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class PartialUniverseError(ScannerError):
    """
    Raised when more than 20% of universe tickers fail to fetch.

    Carries the partial results already computed so the API layer can
    return HTTP 502 with partial_results_available=true.
    """

    def __init__(
        self,
        failed_count: int,
        universe_size: int,
        partial_results: list[Candidate],
    ) -> None:
        super().__init__(
            f"{failed_count}/{universe_size} tickers failed (>{20}% threshold)"
        )
        self.failed_count = failed_count
        self.universe_size = universe_size
        self.partial_results = partial_results


class MissingEarningsDataError(ScannerError):
    """
    Raised by FilterEngine when both H5 data sources are unavailable.

    Maps to HTTP 502 with error_code MISSING_EARNINGS_DATA.
    """


class InvalidStopGeometryError(ScannerError):
    """Raised by RiskCalculator when stop >= entry_midpoint × 0.99."""


class RiskTooWideError(ScannerError):
    """Raised by RiskCalculator when risk_pct > 7%."""


class SymbolNotFoundError(ScannerError):
    """Raised when a requested ticker is not found in the Massive API."""

    def __init__(self, symbol: str) -> None:
        super().__init__(f"Symbol {symbol!r} not found in Massive API")
        self.symbol = symbol


class SpyFetchFailedError(ScannerError):
    """Raised when SPY bars cannot be fetched after all retries."""
