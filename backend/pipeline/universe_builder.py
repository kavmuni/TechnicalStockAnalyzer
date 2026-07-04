"""
UniverseBuilder — constructs the filtered list of eligible tickers.

Steps (Yahoo Finance mode):
  1. Use caller-supplied ticker list (Yahoo Finance has no bulk list endpoint)
  2. Normalise ticker symbols to uppercase
  3. IPO-age filter applied later per-ticker in pipeline (< 150 bars → skip)
  4. Cache result in UniverseCache

Task 11.1 — Requirements: 6.1–6.8
"""

from __future__ import annotations

import logging
from datetime import date

from backend.cache.universe_cache import UniverseCache
from backend.config.settings import AppConfig
from backend.pipeline.api_client import APIClient

log = logging.getLogger(__name__)


class UniverseBuilder:
    """
    Builds and caches the eligible ticker universe for a given as_of date.

    With Yahoo Finance as the data source, the ticker universe is supplied
    by the caller (via ScanRequest.tickers) rather than fetched from an API.
    Liquidity and IPO-age filters are applied per-ticker inside the pipeline
    after bar data is fetched.
    """

    def __init__(
        self,
        client: APIClient,
        universe_cache: UniverseCache,
        config: AppConfig,
    ) -> None:
        self._client = client
        self._cache = universe_cache
        self._config = config

    async def build(
        self,
        as_of: date,
        mode: str = "live",
        tickers: list[str] | None = None,
    ) -> list[str]:
        """
        Return the list of qualifying ticker symbols for as_of.

        Checks the cache first; on miss, uses the supplied *tickers* list.
        If *tickers* is empty or None, returns an empty list (scan will
        produce no results).

        Requirements 6.1–6.8
        """
        # Cache hit — reuse snapshot for this date
        cached = await self._cache.get(as_of)
        if cached is not None:
            log.info("UniverseBuilder: cache hit for %s (%d tickers)", as_of, len(cached))
            return cached

        log.info("UniverseBuilder: building universe for %s (mode=%s)", as_of, mode)

        if not tickers:
            log.warning(
                "UniverseBuilder: no tickers supplied — universe will be empty. "
                "Pass tickers in ScanRequest.tickers."
            )
            return []

        # Normalise: uppercase, strip whitespace, deduplicate, preserve order
        seen: set[str] = set()
        qualified: list[str] = []
        for t in tickers:
            symbol = t.strip().upper()
            if symbol and symbol not in seen:
                seen.add(symbol)
                qualified.append(symbol)

        log.info("UniverseBuilder: %d qualifying tickers for %s", len(qualified), as_of)

        # Cache and return
        await self._cache.put(as_of, qualified)
        return qualified
