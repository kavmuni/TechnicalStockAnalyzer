# Session Context — Cross-Session Continuity

This file is the single source of truth for decisions, known issues, and current status
that must survive across Kiro sessions. Update this file whenever a significant change
is made to the codebase.

---

## Current Application State

| Aspect | Status |
|--------|--------|
| Backend | ✅ Running on `uvicorn backend.main:app --reload --port 8000` |
| Frontend | ✅ Running on `cd frontend && npm run dev` (port 3000) |
| Data source | ✅ Yahoo Finance API (migrated from Polygon/Massive) |
| API key | ✅ None required |
| Tests | ✅ 139 passing (some integration tests mock Massive API — may need updating) |

---

## Critical Architecture Decisions

### 1. Yahoo Finance API (not Polygon/Massive)
- **Decision**: Migrated from Polygon/Massive REST API to Yahoo Finance
- **Endpoint**: `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}`
- **Params**: `interval=1d`, `period1`/`period2` as Unix timestamps, `includeAdjustedClose=true`
- **Why**: No API key needed; supports Indian NSE/BSE tickers out of the box
- **Files changed**: `backend/pipeline/api_client.py` (full rewrite), `backend/config/settings.py`

### 2. Tickers supplied by caller (not fetched from API)
- **Decision**: Yahoo Finance has no bulk ticker list endpoint
- **Impact**: `ScanRequest` now has a required `tickers: list[str]` field
- **Frontend**: `ScanForm.tsx` has a Tickers textarea as the first input
- **Backend**: `UniverseBuilder.build()` takes `tickers` param; `scanner.py` passes `request.tickers`
- **Files**: `backend/models/schemas.py`, `backend/pipeline/universe_builder.py`, `backend/pipeline/scanner.py`

### 3. Route uses `{symbol:path}` for dot-containing tickers
- **Decision**: FastAPI's default `{symbol}` path parameter strips after the dot
- **Fix**: Changed to `{symbol:path}` in `backend/api/ticker.py`
- **Example**: `/ticker/RELIANCE.NS` works correctly now

### 4. Delta fetch guard
- **Decision**: When `fetch_from > as_of` (cache already current), skip API call
- **Why**: Yahoo Finance returns HTTP 400 for inverted date ranges
- **Fixed in**: `backend/api/ticker.py` and `backend/pipeline/scanner.py`

### 5. Frontend dual-tab results view
- **Decision**: Added "All Tickers" tab to `ResultsTable` showing ALL scanned tickers
- **Why**: All stocks can fail hard filters; UI was showing empty state with no info
- **Behavior**: Auto-switches to "All Tickers" tab when 0 candidates pass
- **Shows**: H1–H5 pass/fail, Stage2, composite score, first failing rule per ticker
- **File**: `frontend/src/components/ResultsTable.tsx`

---

## Known Issues & Observations

### Why scans return 0 candidates (expected behavior)
The pipeline applies strict Minervini-style technical filters. Zero results is correct when:
- **H1 fails**: Close is below 200-day SMA (stock in downtrend) — affects most Indian NSE stocks currently
- **H2 fails**: Not at least 50% above 52-week low
- **H3 fails**: More than 35% below 52-week high
- **H4 fails**: Had a close below SMA50 in the last 5 sessions
- **H5 fails**: Earnings announcement within next 10 trading days

Use the **All Tickers tab** in the UI or `GET /ticker/{symbol}` to see why each stock failed.

### Integration tests use mocked Massive API
- `tests/integration/test_pipeline_e2e.py` mocks the old Massive API
- These tests may need updating to mock Yahoo Finance calls instead
- Run `python -m pytest tests/unit/` for reliable fast tests

### Universe cache
- The universe (ticker list) is cached per `as_of` date in SQLite
- If you change the ticker list for the same date, clear with:
  ```python
  # In Python shell from project root:
  import asyncio, aiosqlite
  async def clear(): 
      async with aiosqlite.connect('bar_cache.db') as c:
          await c.execute('DELETE FROM universe_cache')
          await c.commit()
  asyncio.run(clear())
  ```

---

## Files Modified Since Original Spec

| File | Change |
|------|--------|
| `backend/pipeline/api_client.py` | Full rewrite — Yahoo Finance, no Bearer auth |
| `backend/config/settings.py` | Removed `polygon_token`, `massive_base_url` |
| `backend/models/schemas.py` | Added `tickers: list[str]` to `ScanRequest` |
| `backend/pipeline/universe_builder.py` | Uses caller-supplied tickers, not API |
| `backend/pipeline/scanner.py` | Passes `request.tickers` to builder; fixed `api_max_concurrent`; delta fetch guard |
| `backend/api/ticker.py` | `{symbol:path}` route; delta fetch guard; symbol-not-found detection |
| `backend/api/errors.py` | Updated "Massive API" message to "Yahoo Finance" |
| `frontend/src/types.ts` | Added `tickers?: string[]` to `ScanRequest` |
| `frontend/src/components/ScanForm.tsx` | Added Tickers textarea as first field |
| `frontend/src/components/ResultsTable.tsx` | Full rewrite — dual-tab Candidates + All Tickers |
| `frontend/src/App.tsx` | Added `scannedTickers` state; passes to ResultsTable |
| `.kiro/steering/tech.md` | Updated for Yahoo Finance |
| `.kiro/steering/product.md` | Updated for Yahoo Finance + new UI features |
| `.kiro/steering/structure.md` | Updated for all structural changes |

---

## Next Potential Improvements (not yet done)

1. **Update integration tests** to mock Yahoo Finance instead of Massive API
2. **Lower default `min_score`** from 65 to something lower for demo purposes (or add a "show all" toggle)
3. **Add price display** — show current close price in the All Tickers table
4. **Sector data** — Yahoo Finance meta has exchange info; sector requires a separate call to Yahoo Finance quoteSummary
5. **Chart visualization** — add a simple price chart for each ticker in the drill-down
6. **Watchlist presets** — pre-filled ticker lists for Nifty50, Sensex, S&P500 top stocks

---

## How to Resume in a New Session

1. Read this file first (`session-context.md`)
2. Read `product.md` for what the app does
3. Read `tech.md` for stack and module details
4. Read `structure.md` for file layout
5. Check if servers are running: `GET http://localhost:8000/health`
6. If not running, start both servers (see commands in `tech.md`)
7. Check `backend/pipeline/api_client.py` for current data source implementation
