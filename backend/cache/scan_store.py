"""
ScanStore — SQLite-backed persistence for ScanResult objects.

Every completed scan is saved verbatim as JSON so GET /scan/{id} can
return a byte-identical response.  The idempotency lookup queries for a
result with the same request_id created within the last 60 seconds.

Task 2.4 — Requirements: 2.8, 3.1, 3.3, 3.4, 3.5
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import aiosqlite

from backend.models.schemas import ScanResult


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ScanStore:
    """
    Async SQLite store for ScanResult objects.

    All methods are coroutines; callers must await them.
    The database file must already be initialised via cache.db.init_db().
    """

    # Idempotency window: duplicate request_id within this window returns
    # the cached result without re-running the pipeline.
    IDEMPOTENCY_WINDOW_SECONDS: int = 60

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    async def save(self, result: ScanResult) -> None:
        """
        Persist a ScanResult.  Uses INSERT OR REPLACE so re-saving the
        same scan_id is idempotent (e.g. after a retry).
        """
        async with aiosqlite.connect(self._db_path) as conn:
            await conn.execute(
                """
                INSERT OR REPLACE INTO scan_results
                    (scan_id, as_of, request_id, created_at, result_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    result.scan_id,
                    result.as_of.isoformat(),
                    None,           # request_id attached separately via save_with_request_id
                    _now_utc_iso(),
                    result.model_dump_json(),
                ),
            )
            await conn.commit()

    async def save_with_request_id(
        self, result: ScanResult, request_id: str | None
    ) -> None:
        """
        Persist a ScanResult together with the client-supplied request_id.
        This is the preferred method for POST /scan so the idempotency
        lookup can find the result by request_id.
        """
        async with aiosqlite.connect(self._db_path) as conn:
            await conn.execute(
                """
                INSERT OR REPLACE INTO scan_results
                    (scan_id, as_of, request_id, created_at, result_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    result.scan_id,
                    result.as_of.isoformat(),
                    request_id,
                    _now_utc_iso(),
                    result.model_dump_json(),
                ),
            )
            await conn.commit()

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get(self, scan_id: str) -> ScanResult | None:
        """
        Retrieve a ScanResult by its UUID.  Returns None if not found.
        """
        async with aiosqlite.connect(self._db_path) as conn:
            cur = await conn.execute(
                "SELECT result_json FROM scan_results WHERE scan_id = ?",
                (scan_id,),
            )
            row = await cur.fetchone()

        if row is None:
            return None
        return ScanResult.model_validate_json(row[0])

    async def get_by_request_id(self, request_id: str) -> ScanResult | None:
        """
        Idempotency lookup: return a cached ScanResult if a result with
        the same request_id was created within the last 60 seconds.

        Returns None when no matching result exists within the window,
        which tells the caller to execute a new scan.
        """
        window_start = (
            datetime.now(timezone.utc)
            - timedelta(seconds=self.IDEMPOTENCY_WINDOW_SECONDS)
        ).isoformat()

        async with aiosqlite.connect(self._db_path) as conn:
            # The composite index on (request_id, created_at) makes this fast.
            cur = await conn.execute(
                """
                SELECT result_json FROM scan_results
                WHERE request_id = ?
                  AND created_at >= ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (request_id, window_start),
            )
            row = await cur.fetchone()

        if row is None:
            return None
        return ScanResult.model_validate_json(row[0])
