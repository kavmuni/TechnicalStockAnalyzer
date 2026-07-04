"""
BarCache — SQLite-backed cache for daily OHLCV bars.

Cache rules (per design):
  - Bars with date < most_recent_close are immutable and cached forever.
  - Bars for the current trading session expire at midnight US Eastern
    (implemented via the fetched_at column: cache miss when
     date == today AND fetched_at < today_midnight_et).
  - Delta fetch: callers check latest_cached_date() and fetch only the
    delta, then call put() or put_many() for the new bars.

Task 2.2 — Requirements: 7.5, 7.6, 7.7
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import aiosqlite

from backend.models.domain import Bar

_ET = ZoneInfo("America/New_York")


def _today_midnight_et() -> datetime:
    """Return today's midnight US Eastern as a UTC-aware datetime."""
    now_et = datetime.now(_ET)
    midnight_et = now_et.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight_et.astimezone(timezone.utc)


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today_et() -> date:
    return datetime.now(_ET).date()


class BarCache:
    """
    Async SQLite cache keyed by (ticker, date).

    All methods are coroutines; callers must await them.
    The database file must already exist and have been initialised
    via cache.db.init_db().
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    # ------------------------------------------------------------------
    # Read helpers
    # ------------------------------------------------------------------

    async def get(self, ticker: str, bar_date: date) -> Bar | None:
        """
        Return the cached Bar for (ticker, bar_date), or None on miss.

        A current-session bar (bar_date == today ET) is treated as a
        miss if it was fetched before today's midnight ET.
        """
        async with aiosqlite.connect(self._db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                "SELECT * FROM bar_cache WHERE ticker = ? AND date = ?",
                (ticker, bar_date.isoformat()),
            )
            row = await cur.fetchone()

        if row is None:
            return None

        # Session expiry check
        if bar_date == _today_et():
            fetched_at = datetime.fromisoformat(row["fetched_at"])
            if fetched_at < _today_midnight_et():
                return None  # stale current-session bar

        return self._row_to_bar(row)

    async def get_range(
        self, ticker: str, from_date: date, to_date: date
    ) -> list[Bar]:
        """
        Return all cached bars for ticker in [from_date, to_date], sorted
        ascending by date.  Current-session bars that are stale are excluded.
        """
        async with aiosqlite.connect(self._db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT * FROM bar_cache
                WHERE ticker = ?
                  AND date >= ?
                  AND date <= ?
                ORDER BY date ASC
                """,
                (ticker, from_date.isoformat(), to_date.isoformat()),
            )
            rows = await cur.fetchall()

        today = _today_et()
        midnight = _today_midnight_et()
        result: list[Bar] = []
        for row in rows:
            bar_date = date.fromisoformat(row["date"])
            if bar_date == today:
                fetched_at = datetime.fromisoformat(row["fetched_at"])
                if fetched_at < midnight:
                    continue  # stale current-session bar
            result.append(self._row_to_bar(row))
        return result

    async def latest_cached_date(self, ticker: str) -> date | None:
        """
        Return the most recent date for which a bar is cached, or None
        if no bars exist for this ticker.

        Used by APIClient for delta fetch: fetch only bars after this date.
        """
        async with aiosqlite.connect(self._db_path) as conn:
            cur = await conn.execute(
                "SELECT MAX(date) FROM bar_cache WHERE ticker = ?",
                (ticker,),
            )
            row = await cur.fetchone()

        if row is None or row[0] is None:
            return None
        return date.fromisoformat(row[0])

    # ------------------------------------------------------------------
    # Write helpers
    # ------------------------------------------------------------------

    async def put(self, bar: Bar) -> None:
        """Insert or replace a single bar."""
        await self.put_many([bar])

    async def put_many(self, bars: list[Bar]) -> None:
        """
        Bulk-insert bars using INSERT OR REPLACE.

        The fetched_at timestamp is recorded as the current UTC time so
        the session-expiry rule can be applied correctly on reads.
        """
        if not bars:
            return
        now = _now_utc_iso()
        async with aiosqlite.connect(self._db_path) as conn:
            await conn.executemany(
                """
                INSERT OR REPLACE INTO bar_cache
                    (ticker, date, open, high, low, close, volume, vwap, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        b.ticker,
                        b.date.isoformat(),
                        b.open,
                        b.high,
                        b.low,
                        b.close,
                        b.volume,
                        b.vwap,
                        now,
                    )
                    for b in bars
                ],
            )
            await conn.commit()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_bar(row: aiosqlite.Row) -> Bar:
        return Bar(
            ticker=row["ticker"],
            date=date.fromisoformat(row["date"]),
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row["volume"],
            vwap=row["vwap"],
        )
