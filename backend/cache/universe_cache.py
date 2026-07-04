"""
UniverseCache — SQLite-backed daily universe snapshots.

One row per as_of date storing the qualifying ticker list as a JSON
array.  Historical snapshots never expire; the cache is reused for all
scans on the same as_of date (both live and backtest modes).

Task 2.3 — Requirements: 6.7
"""

from __future__ import annotations

import json
from datetime import date

import aiosqlite


class UniverseCache:
    """
    Async SQLite cache keyed by as_of date.

    Stores the list of qualifying ticker symbols produced by
    UniverseBuilder after applying exchange, liquidity, IPO-age, and
    halt/Reg-SHO filters.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def get(self, as_of: date) -> list[str] | None:
        """
        Return the cached ticker list for as_of, or None on miss.
        """
        async with aiosqlite.connect(self._db_path) as conn:
            cur = await conn.execute(
                "SELECT tickers FROM universe_cache WHERE as_of = ?",
                (as_of.isoformat(),),
            )
            row = await cur.fetchone()

        if row is None:
            return None
        return json.loads(row[0])

    async def put(self, as_of: date, tickers: list[str]) -> None:
        """
        Persist the ticker list for as_of.  Overwrites any existing entry
        for the same date (safe to call repeatedly on the same day).
        """
        async with aiosqlite.connect(self._db_path) as conn:
            await conn.execute(
                "INSERT OR REPLACE INTO universe_cache (as_of, tickers) VALUES (?, ?)",
                (as_of.isoformat(), json.dumps(tickers)),
            )
            await conn.commit()
