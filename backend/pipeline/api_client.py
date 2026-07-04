"""
APIClient — all outbound calls to Yahoo Finance API.

Endpoint base: https://query1.finance.yahoo.com/v8/finance/chart/{symbol}

Design contract:
  - Auth:        None required
  - Timeout:     10 s per request (configurable via APIConfig)
  - Retry:       up to 3 attempts, backoff 1 s / 2 s / 4 s, respects HTTP 429
  - Concurrency: asyncio.Semaphore(config.api.max_concurrent) — default 5
  - On failure:  raises UpstreamError after exhausted retries

Supports NSE/BSE Indian tickers (e.g. RELIANCE.NS, INFY.BO) and global tickers.

Tasks 3.1 and 3.2 — Requirements: 5.1–5.6, 6.1, 7.1, 7.2
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from backend.config.settings import AppConfig
from backend.models.domain import Bar
from backend.pipeline.exceptions import UpstreamError

log = logging.getLogger(__name__)

_YAHOO_BASE = "https://query1.finance.yahoo.com/v8/finance/chart"

# ---------------------------------------------------------------------------
# Lightweight reference types
# ---------------------------------------------------------------------------


@dataclass
class TickerRef:
    """Minimal ticker metadata (derived from Yahoo Finance chart response)."""

    ticker: str
    name: str
    primary_exchange: str   # e.g. "NSI", "NMS", "NYQ"
    market: str             # "stocks"
    type: str               # "EQUITY"


@dataclass
class GroupedBar:
    """One OHLCV snapshot for a ticker on a given date."""

    ticker: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    vwap: float | None


@dataclass
class EarningsEvent:
    """One earnings calendar entry."""

    ticker: str
    report_date: date
    fiscal_period: str


# ---------------------------------------------------------------------------
# Error code constants
# ---------------------------------------------------------------------------

_EC_RATE_LIMIT = "UPSTREAM_RATE_LIMIT"
_EC_TIMEOUT = "UPSTREAM_TIMEOUT"
_EC_ERROR = "UPSTREAM_ERROR"


# ---------------------------------------------------------------------------
# APIClient
# ---------------------------------------------------------------------------


class APIClient:
    """
    Async HTTP client for the Yahoo Finance chart API.

    Instantiate once and share across the lifetime of a scan.  The
    client owns an httpx.AsyncClient and an asyncio.Semaphore; both are
    created on first use via the async context manager.

    Usage::

        async with APIClient(config) as client:
            bars = await client.get_ticker_bars("RELIANCE.NS", from_date, to_date)
    """

    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._timeout = config.api.timeout_s
        self._backoff = config.api.retry_backoff          # [1.0, 2.0, 4.0]
        self._semaphore: asyncio.Semaphore | None = None
        self._http: httpx.AsyncClient | None = None
        # Counter incremented on every successful outbound request
        self.calls_made: int = 0

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "APIClient":
        self._semaphore = asyncio.Semaphore(self._config.api.max_concurrent)
        self._http = httpx.AsyncClient(
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
            },
            timeout=self._timeout,
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._http is not None:
            await self._http.aclose()

    # ------------------------------------------------------------------
    # Public API methods
    # ------------------------------------------------------------------

    async def get_ticker_bars(
        self, ticker: str, from_date: date, to_date: date
    ) -> list[Bar]:
        """
        Fetch adjusted daily OHLCV bars for *ticker* in [from_date, to_date].

        Uses Yahoo Finance /v8/finance/chart/{ticker}?interval=1d&range=...
        Requirement 7.1
        """
        period1 = int(datetime(from_date.year, from_date.month, from_date.day,
                               tzinfo=timezone.utc).timestamp())
        period2 = int(datetime(to_date.year, to_date.month, to_date.day,
                               23, 59, 59, tzinfo=timezone.utc).timestamp())

        params = {
            "interval": "1d",
            "period1": str(period1),
            "period2": str(period2),
            "events": "div,splits",
            "includeAdjustedClose": "true",
        }
        data = await self._get_yahoo(ticker, params)
        return self._parse_chart_bars(ticker, data)

    async def get_spy_bars(self, from_date: date, to_date: date) -> list[Bar]:
        """
        Fetch adjusted daily SPY bars covering at least 1 year of history.

        Requirement 7.2
        """
        return await self.get_ticker_bars("SPY", from_date, to_date)

    async def get_universe_tickers(self) -> list[TickerRef]:
        """
        Yahoo Finance does not provide a bulk ticker list endpoint.

        Returns an empty list — callers supply their own ticker list via
        ScanRequest.tickers, or use a pre-defined watchlist.  Universe
        construction is handled by the scanner directly from the request.

        Requirement 6.1 (degraded: list comes from request, not API)
        """
        log.debug("get_universe_tickers: Yahoo Finance has no bulk list — returning []")
        return []

    async def get_grouped_daily(self, as_of: date) -> list[GroupedBar]:
        """
        Yahoo Finance has no grouped-daily endpoint.

        Returns empty list — liquidity gate uses per-ticker bar data
        fetched individually, applied in UniverseBuilder.

        Degraded mode: liquidity gate is applied per-ticker in the pipeline.
        """
        log.debug("get_grouped_daily: not available via Yahoo Finance — returning []")
        return []

    async def get_earnings_calendar(
        self, ticker: str, as_of: date
    ) -> list[EarningsEvent]:
        """
        Yahoo Finance earnings calendar via the chart API events.

        Returns an empty list when no earnings events are found.
        Requirement 9.5
        """
        try:
            to_date = as_of + timedelta(days=15)
            period1 = int(datetime(as_of.year, as_of.month, as_of.day,
                                   tzinfo=timezone.utc).timestamp())
            period2 = int(datetime(to_date.year, to_date.month, to_date.day,
                                   23, 59, 59, tzinfo=timezone.utc).timestamp())
            params = {
                "interval": "1d",
                "period1": str(period1),
                "period2": str(period2),
                "events": "earnings",
            }
            data = await self._get_yahoo(ticker, params)
            return self._parse_earnings_events(ticker, data)
        except UpstreamError:
            return []

    async def get_halt_list(self, as_of: date) -> list[str]:
        """
        Not available via Yahoo Finance. Returns empty list (best-effort).
        """
        log.debug("get_halt_list: not available via Yahoo Finance — skipping")
        return []

    async def get_reg_sho_list(self, as_of: date) -> list[str]:
        """
        Not available via Yahoo Finance. Returns empty list (best-effort).
        """
        log.debug("get_reg_sho_list: not available via Yahoo Finance — skipping")
        return []

    # ------------------------------------------------------------------
    # Internal HTTP helpers
    # ------------------------------------------------------------------

    async def _get_yahoo(
        self, ticker: str, params: dict[str, str]
    ) -> dict[str, Any]:
        """
        Execute a GET request to Yahoo Finance chart API for *ticker*.

        URL: https://query1.finance.yahoo.com/v8/finance/chart/{ticker}

        Retries up to len(self._backoff) times on transient errors.
        Raises UpstreamError after exhausting all retries.
        """
        assert self._http is not None, "APIClient must be used as async context manager"
        assert self._semaphore is not None

        url = f"{_YAHOO_BASE}/{ticker}"
        last_exc: Exception | None = None

        async with self._semaphore:
            for attempt, wait in enumerate([0.0] + list(self._backoff)):
                if wait > 0:
                    log.debug(
                        "Retry %d for %s — waiting %.1f s", attempt, ticker, wait
                    )
                    await asyncio.sleep(wait)

                try:
                    response = await self._http.get(url, params=params)
                    self.calls_made += 1

                    # Rate limit
                    if response.status_code == 429:
                        log.warning(
                            "HTTP 429 from Yahoo Finance for %s (attempt %d)",
                            ticker, attempt + 1,
                        )
                        last_exc = UpstreamError(
                            _EC_RATE_LIMIT,
                            f"Rate limited for {ticker} (attempt {attempt + 1})",
                        )
                        continue

                    # Symbol not found
                    if response.status_code == 404:
                        raise UpstreamError(
                            _EC_ERROR,
                            f"Symbol not found: {ticker}",
                        )

                    # Non-transient client error
                    if 400 <= response.status_code < 500:
                        raise UpstreamError(
                            _EC_ERROR,
                            f"Yahoo Finance returned {response.status_code} for {ticker}",
                        )

                    # Server error — retry
                    if response.status_code >= 500:
                        log.warning(
                            "HTTP %d from Yahoo Finance for %s (attempt %d)",
                            response.status_code, ticker, attempt + 1,
                        )
                        last_exc = UpstreamError(
                            _EC_ERROR,
                            f"Yahoo Finance server error {response.status_code} for {ticker}",
                        )
                        continue

                    payload = response.json()

                    # Yahoo Finance wraps errors in a 200 response
                    chart = payload.get("chart", {})
                    error = chart.get("error")
                    if error:
                        code = error.get("code", "")
                        desc = error.get("description", "")
                        if code in ("Not Found", "No fundamentals data found for any of the summaryTypes=financialsTemplate"):
                            raise UpstreamError(_EC_ERROR, f"Symbol not found: {ticker}")
                        raise UpstreamError(_EC_ERROR, f"Yahoo Finance error for {ticker}: {code} — {desc}")

                    return payload

                except UpstreamError:
                    raise  # don't retry non-transient errors

                except httpx.TimeoutException as exc:
                    log.warning(
                        "Timeout for %s (attempt %d): %s", ticker, attempt + 1, exc
                    )
                    last_exc = UpstreamError(
                        _EC_TIMEOUT,
                        f"Timeout for {ticker} (attempt {attempt + 1})",
                    )

                except httpx.RequestError as exc:
                    log.warning(
                        "Network error for %s (attempt %d): %s",
                        ticker, attempt + 1, exc,
                    )
                    last_exc = UpstreamError(
                        _EC_ERROR,
                        f"Network error for {ticker}: {exc}",
                    )

        log.error("All retries exhausted for %s", ticker)
        raise last_exc or UpstreamError(_EC_ERROR, f"Unknown error for {ticker}")

    # ------------------------------------------------------------------
    # Parsing helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_chart_bars(ticker: str, payload: dict[str, Any]) -> list[Bar]:
        """
        Parse Yahoo Finance chart response into a list of Bar objects.

        Yahoo Finance chart response structure:
        {
          "chart": {
            "result": [{
              "timestamp": [...],
              "indicators": {
                "adjclose": [{"adjclose": [...]}],
                "quote": [{"open": [...], "high": [...], "low": [...],
                           "close": [...], "volume": [...]}]
              }
            }]
          }
        }
        """
        try:
            result = payload["chart"]["result"]
            if not result:
                return []
            r = result[0]

            timestamps: list[int] = r.get("timestamp") or []
            quote = r.get("indicators", {}).get("quote", [{}])[0]
            opens: list[float | None] = quote.get("open") or []
            highs: list[float | None] = quote.get("high") or []
            lows: list[float | None] = quote.get("low") or []
            closes: list[float | None] = quote.get("close") or []
            volumes: list[int | None] = quote.get("volume") or []

            # Prefer adjusted close if available
            adj_closes_list = r.get("indicators", {}).get("adjclose", [])
            adj_closes: list[float | None] = (
                adj_closes_list[0].get("adjclose") or []
                if adj_closes_list else []
            )

            bars: list[Bar] = []
            for i, ts in enumerate(timestamps):
                # Skip nulls (market holiday / missing data)
                c = closes[i] if i < len(closes) else None
                if c is None:
                    continue

                o = opens[i] if i < len(opens) else c
                h = highs[i] if i < len(highs) else c
                lo = lows[i] if i < len(lows) else c
                vol = volumes[i] if i < len(volumes) else 0
                adj = adj_closes[i] if i < len(adj_closes) else None

                # Use adjusted close when available
                effective_close = adj if adj is not None else c

                # Scale open/high/low by the adjustment ratio
                if adj is not None and c != 0:
                    ratio = adj / c
                    o = (o or c) * ratio
                    h = (h or c) * ratio
                    lo = (lo or c) * ratio

                bar_date = datetime.fromtimestamp(ts, tz=timezone.utc).date()

                bars.append(Bar(
                    ticker=ticker,
                    date=bar_date,
                    open=round(float(o or effective_close), 4),
                    high=round(float(h or effective_close), 4),
                    low=round(float(lo or effective_close), 4),
                    close=round(float(effective_close), 4),
                    volume=int(vol or 0),
                    vwap=None,
                ))

            return bars

        except (KeyError, IndexError, TypeError) as exc:
            log.warning("Failed to parse Yahoo chart bars for %s: %s", ticker, exc)
            return []

    @staticmethod
    def _parse_earnings_events(ticker: str, payload: dict[str, Any]) -> list[EarningsEvent]:
        """Parse earnings events from Yahoo Finance chart response."""
        try:
            result = payload.get("chart", {}).get("result", [])
            if not result:
                return []
            events = result[0].get("events", {}).get("earnings", {})
            if not events:
                return []

            out: list[EarningsEvent] = []
            for ts_str, ev in events.items():
                ts = int(ts_str)
                ev_date = datetime.fromtimestamp(ts, tz=timezone.utc).date()
                out.append(EarningsEvent(
                    ticker=ticker,
                    report_date=ev_date,
                    fiscal_period=ev.get("fiscalQuarterEnding", ""),
                ))
            return out
        except (KeyError, TypeError, ValueError):
            return []
