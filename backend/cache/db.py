"""
SQLite schema initialization using aiosqlite.

Creates three tables on first startup:
  - bar_cache         keyed by (ticker, date) — immutable historical bars
  - universe_cache    daily universe snapshots keyed by as_of date
  - scan_results      persisted ScanResult JSON blobs, indexed for idempotency

Task 1.3 — Requirements: 2.8, 3.1, 3.3, 7.5
"""

from __future__ import annotations

import aiosqlite

# ---------------------------------------------------------------------------
# DDL statements
# ---------------------------------------------------------------------------

_CREATE_BAR_CACHE = """
CREATE TABLE IF NOT EXISTS bar_cache (
    ticker      TEXT    NOT NULL,
    date        TEXT    NOT NULL,   -- ISO-8601 YYYY-MM-DD
    open        REAL    NOT NULL,
    high        REAL    NOT NULL,
    low         REAL    NOT NULL,
    close       REAL    NOT NULL,
    volume      INTEGER NOT NULL,
    vwap        REAL,               -- nullable
    fetched_at  TEXT    NOT NULL,   -- ISO-8601 UTC timestamp; used for session expiry
    PRIMARY KEY (ticker, date)
);
"""

_CREATE_UNIVERSE_CACHE = """
CREATE TABLE IF NOT EXISTS universe_cache (
    as_of   TEXT    PRIMARY KEY,    -- ISO-8601 YYYY-MM-DD
    tickers TEXT    NOT NULL        -- JSON array of ticker strings
);
"""

_CREATE_SCAN_RESULTS = """
CREATE TABLE IF NOT EXISTS scan_results (
    scan_id     TEXT    PRIMARY KEY,
    as_of       TEXT    NOT NULL,   -- ISO-8601 YYYY-MM-DD
    request_id  TEXT,               -- nullable; client-supplied idempotency key
    created_at  TEXT    NOT NULL,   -- ISO-8601 UTC timestamp
    result_json TEXT    NOT NULL    -- full ScanResult serialised as JSON
);
"""

# Composite index used by the idempotency lookup:
#   SELECT ... WHERE request_id = ? AND created_at >= ?
_CREATE_SCAN_RESULTS_IDX = """
CREATE INDEX IF NOT EXISTS idx_scan_results_request_created
    ON scan_results (request_id, created_at);
"""


# ---------------------------------------------------------------------------
# Public initialisation helper
# ---------------------------------------------------------------------------

async def init_db(db_path: str) -> None:
    """
    Open (or create) the SQLite database at *db_path* and apply all
    schema migrations idempotently.  Safe to call on every startup.

    Args:
        db_path: Filesystem path to the SQLite file.
                 Pass ``":memory:"`` for in-process testing.
    """
    async with aiosqlite.connect(db_path) as conn:
        # Enable WAL mode for better concurrent read/write performance.
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")

        await conn.execute(_CREATE_BAR_CACHE)
        await conn.execute(_CREATE_UNIVERSE_CACHE)
        await conn.execute(_CREATE_SCAN_RESULTS)
        await conn.execute(_CREATE_SCAN_RESULTS_IDX)

        await conn.commit()
