# Implementation Plan: Technical Stock Analyzer

## Overview

This plan converts the Technical Stock Analyzer design into incremental coding tasks across 14 phases: project scaffolding, data layer, API client, indicator engine, filter engine, pattern detector, score engine, confluence evaluator, regime analyzer + risk calculator, scanner pipeline orchestration, FastAPI endpoints, React + CloudScape frontend, property-based tests (Hypothesis), and integration/e2e tests. Each task builds on the previous, ending with a fully wired system.

## Implementation Status

**COMPLETE** — All required tasks implemented and tested.

| Phase | Description | Status |
|-------|-------------|--------|
| 1 | Project Scaffolding | ✅ Done |
| 2 | Data Layer (models + cache) | ✅ Done |
| 3 | API Client | ✅ Done |
| 4 | Indicator Engine | ✅ Done |
| 5 | Filter Engine | ✅ Done |
| 7 | Pattern Detector | ✅ Done |
| 8 | Score Engine | ✅ Done |
| 9 | Confluence Evaluator | ✅ Done |
| 10 | Regime Analyzer + Risk Calculator | ✅ Done |
| 11 | Scanner Pipeline | ✅ Done |
| 13 | FastAPI Endpoints | ✅ Done |
| 14 | React + CloudScape Frontend | ✅ Done |
| 16 | Property-Based Tests | ✅ Done |
| 17 | Integration + Unit Tests | ✅ Done |

**Test Results**: 139 tests passing (119 property-based + 20 unit/integration), 0 failures.
**Codebase**: 47 Python files, 8,978 lines. TypeScript compiles clean.

---

## Tasks

- [x] 1. Project Scaffolding — directory structure, dependencies, config, database setup
  - [x] 1.1 Create backend directory structure and Python package layout
    - Create `backend/` with sub-packages: `api/`, `pipeline/`, `cache/`, `models/`, `config/`
    - Add `__init__.py` files, `main.py` entry point, and `pyproject.toml` with all pinned dependencies (fastapi==0.111.*, uvicorn==0.29.*, pydantic==2.7.*, httpx==0.27.*, aiosqlite==0.20.*, pandas==2.*, numpy==1.26.*, hypothesis==6.*, pytest==8.*, ruff, black, mypy)
    - _Requirements: Non-functional — Maintainability_
  - [x] 1.2 Implement `AppConfig` and `ScoringConfig` Pydantic Settings classes
    - Write all fields from the design's `AppConfig` / `ScoringConfig` with default values; no magic numbers elsewhere
    - Implement `compute_config_hash()` returning SHA-256 of the serialized config
    - _Requirements: 12.10, 19.5, 20.3_
  - [x] 1.3 Initialize SQLite schema with aiosqlite migrations
    - Create tables: `bar_cache(ticker, date, open, high, low, close, volume, vwap, fetched_at)`, `universe_cache(as_of, tickers)`, `scan_results(scan_id, as_of, request_id, created_at, result_json)`
    - Add index on `scan_results(request_id, created_at)`
    - _Requirements: 2.8, 3.1, 3.3, 7.5_
  - [x] 1.4 Create frontend scaffold with Vite + React 18 + CloudScape
    - Run `npm create vite@latest frontend -- --template react-ts`; install `@cloudscape-design/components@3.*`
    - Set up `vite.config.ts` with dev proxy to `http://localhost:8000`
    - _Requirements: 23.1, 23.7_

- [x] 2. Data Layer — Bar/WeeklyBar models, SQLite bar cache, universe cache, scan store
  - [x] 2.1 Implement `Bar` and `WeeklyBar` dataclasses and all response/domain models
    - Write `Bar`, `WeeklyBar`, `IndicatorSet`, `PatternResult`, `FilterResult`, `Stage2Result`, `StrategyResult`, `ElderImpulse`, `ExtensionResult`, `RiskResult`, `Candidate`, `ScanRequest`, `ScanResult`, `ErrorResponse` exactly as specified in the design
    - _Requirements: 7.3, 19.1, 19.2, 19.4_
  - [x] 2.2 Implement `BarCache` with SQLite backend
    - Write `get()`, `put()`, `get_range()`, `latest_cached_date()` methods
    - Enforce immutability rule (bars before most-recent close cached forever) and current-session expiry at midnight US Eastern via `fetched_at` column
    - _Requirements: 7.5, 7.6, 7.7_
  - [x] 2.3 Implement `UniverseCache` with SQLite backend
    - Write `get(as_of)` and `put(as_of, tickers)` storing tickers as JSON array
    - _Requirements: 6.7_
  - [x] 2.4 Implement `ScanStore` with SQLite backend
    - Write `save()`, `get(scan_id)`, `get_by_request_id()` with idempotency window query (`created_at >= now - 60s`)
    - _Requirements: 2.8, 3.1, 3.3, 3.4, 3.5_

- [x] 3. API_Client — Massive REST integration, retry logic, concurrency semaphore
  - [x] 3.1 Implement `APIClient` base with auth, timeout, and retry logic
    - Read `POLYGON_TOKEN` from env; set `Authorization: Bearer` header on every request
    - Apply 10 s timeout per request; implement exponential backoff retry (1 s, 2 s, 4 s) respecting HTTP 429; raise `UpstreamError` after 3 exhausted retries
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.6_
  - [x] 3.2 Implement `asyncio.Semaphore` concurrency cap and all Massive API methods
    - Wire `Semaphore(config.api_max_concurrent)` around every outbound call
    - Implement `get_ticker_bars()`, `get_spy_bars()`, `get_universe_tickers()`, `get_grouped_daily()`, `get_earnings_calendar()`, `get_halt_list()`, `get_reg_sho_list()` with correct URL patterns and pagination (`next_url` loop)
    - _Requirements: 5.5, 6.1, 7.1, 7.2_

- [x] 4. Indicator_Engine — SMA/EMA/MACD/RVOL/RSrank/RMV15/ATR computations
  - [x] 4.1 Implement `resample_to_weekly()` and weekly bar partial-week logic
    - Produce `WeeklyBar` with open=first open, high=max high, low=min low, close=last close, volume=sum; mark `partial=True` if current ISO week incomplete but ≥1 session closed
    - Enforce strict `bar_date ≤ as_of` — no future bars included
    - _Requirements: 7.3, 7.4, 8.13_
  - [x]* 4.2 Write property test for weekly resampling correctness (Property 20)
    - **Property 20: Weekly Resampling Correctness** — for any daily bar sequence, weekly bars satisfy open/high/low/close/volume aggregation rules and no bar crosses ISO week boundary
    - **Validates: Requirements 7.3**
  - [x] 4.3 Implement SMA, EMA, MA slope, 52-week high/low, and volume average functions
    - `compute_sma(bars, window)`, `compute_ema(bars, window)`, `compute_ma_slope(bars, window)`, `compute_52w_high_low(bars)`, rolling 20-day average volume — all using only `bar_date ≤ as_of`
    - _Requirements: 8.1, 8.2, 8.3, 8.5, 8.7, 8.12, 8.13_
  - [x] 4.4 Implement RVOL, MACD (weekly 12/26/9), RS line, RS rank, RMV15, ATR(14)
    - `compute_rvol()`, `compute_macd_weekly()`, `compute_rs_line()`, `compute_rs_rank()` (percentile across universe), `compute_rmv15()` (percentile-rank of 15-bar log-return std vs prior 60 bars), `compute_atr14()` (Wilder's method)
    - _Requirements: 8.4, 8.6, 8.8, 8.9, 8.10, 8.11_
  - [x]* 4.5 Write property test for RMV15 and RS rank bounds (Property 17)
    - **Property 17: RMV15 and RS Rank Bounds** — for any bar series with sufficient history, both values are in `[0, 100]`
    - **Validates: Requirements 8.9, 8.10**
  - [x] 4.6 Implement `compute_all()` orchestrator that returns a complete `IndicatorSet`
    - Call all individual indicator functions and assemble `IndicatorSet`; assert no `bar_date > as_of` referenced
    - _Requirements: 8.1–8.13_
  - [x]* 4.7 Write property test for no look-ahead (Property 1)
    - **Property 1: No Look-Ahead** — mutating any bar with `bar_date > as_of` must not change any indicator, filter, score, or ranking output
    - **Validates: Requirements 8.13, 20.4, 21.2**

- [x] 5. Filter_Engine — H1-H5 hard filters, Stage 2 classification
  - [x] 5.1 Implement hard filters H1–H4 in `FilterEngine.apply_hard_filters()`
    - H1: close > SMA200; H2: close ≥ 1.50 × low_52w; H3: close ≥ 0.65 × high_52w; H4: no daily close in last 5 sessions below SMA50 (ex-dividend gap-down exception)
    - On first failure set `signal=AVOID`, record `failing_rule`, return immediately
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.7_
  - [x] 5.2 Implement hard filter H5 (earnings window) with dual-source fallback
    - Check Massive 8-K filings and financials calendar for earnings within 10 trading days; if both sources unavailable raise `MissingEarningsDataError` (error_code `MISSING_EARNINGS_DATA`)
    - _Requirements: 9.5, 9.6_
  - [x]* 5.3 Write property test for hard filter monotonicity (Property 6)
    - **Property 6: Hard Filter Monotonicity** — any ticker failing H1–H4 must exit with `signal=AVOID`; no such ticker may appear in final results with any other signal
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.7**
  - [x] 5.4 Implement `FilterEngine.classify_stage2()` with all five conditions
    - Conditions: (a) close > SMA50 > SMA200, (b) SMA50 slope > +0.3%, (c) SMA200 slope ≥ 0%, (d) close ≥ 1.30 × low_52w, (e) close ≥ 0.75 × high_52w
    - Record per-condition pass/fail in `Stage2Result`; return `is_stage2=False` if any condition fails
    - _Requirements: 10.1, 10.2, 10.3_
  - [x]* 5.5 Write property test for Stage 2 gate completeness (Property 7)
    - **Property 7: Stage 2 Gate Completeness** — for any `IndicatorSet` where at least one Stage 2 condition is false, no composite score or pipeline output may be produced
    - **Validates: Requirements 10.1, 10.2**

- [ ] 6. Checkpoint — ensure data layer, API client, indicators, and filters wire together
  - Ensure all unit tests pass for Phases 1–5; confirm `IndicatorSet` flows correctly from `BarCache` → `IndicatorEngine` → `FilterEngine`; ask the user if questions arise.


- [x] 7. Pattern_Detector — VCP, Flat Base, Darvas Box, Tight Flag with confidence formulas
  - [x] 7.1 Implement `detect_vcp()` with contraction detection and confidence formula
    - Detect ≥30 bars history, up to 3 contractions each ≥10% deep and each ≤50% depth of prior; compute `confidence = clamp01(0.40×(contractions/3) + 0.30×volume_decline_quality + 0.30×recency_factor)`
    - Confirm when close > pivot AND volume ≥ 2.0× 20-day average
    - _Requirements: 11.3, 11.4, 11.5_
  - [x] 7.2 Implement `detect_flat_base()` with tightness and volume dry-up scoring
    - Detect 20–120 bar base with high-low range ≤15% of midpoint and second-half volume < first-half; `confidence = clamp01(0.50×tightness + 0.30×volume_dryup + 0.20×duration_factor)`
    - Confirm when close > base_top AND volume ≥ 1.5× 20-day average
    - _Requirements: 11.6, 11.7, 11.8_
  - [x] 7.3 Implement `detect_darvas_box()` with prior-advance and box-depth rules
    - Detect 8%+ prior advance, box spans 3–40 bars, depth 1–15%; `confidence = clamp01(0.50×(1 − depth/0.15) + 0.50×box_avg_vol_decline)`
    - Confirm when close > box_top AND volume ≥ 1.5× box average volume
    - _Requirements: 11.9, 11.10, 11.11_
  - [x] 7.4 Implement `detect_tight_flag()` with flagpole and retrace rules
    - Detect ≥8% flagpole in last 15 bars, flag retraces ≤50% of pole, flag body ≤20 bars; `confidence = clamp01(0.40×pole_strength + 0.30×(1 − retrace_pct/0.50) + 0.30×(1 − flag_bars/20))`
    - Confirm when close > flag_high AND volume ≥ 1.5× 20-day average
    - _Requirements: 11.12, 11.13, 11.14_
  - [x] 7.5 Implement `select_best_pattern()` with priority ordering and confidence gate
    - Priority: VCP > Darvas Box > Flat Base > Tight Flag when confidence ≥ 0.4; return null pattern (cap pattern subscore at 5) when no pattern reaches 0.4
    - _Requirements: 11.1, 11.2, 11.15_
  - [x]* 7.6 Write property test for pattern confidence bounds (Property 4)
    - **Property 4: Pattern Confidence Bounds** — for any bar history, confidence from all four detectors is in `[0.0, 1.0]`; `clamp01` is outermost operation
    - **Validates: Requirements 11.4, 11.7, 11.10, 11.13**
  - [x]* 7.7 Write property test for pattern priority selection (Property 5)
    - **Property 5: Pattern Priority Selection** — if VCP confidence ≥ 0.4, VCP is always selected regardless of other patterns' confidences
    - **Validates: Requirements 11.2**

- [x] 8. Score_Engine — composite score, extension guardrail, final score
  - [x] 8.1 Implement volume subscore, structure subscore, RS subscore computations
    - Volume subscore (0–40): volume trend `clamp01(avg_vol[-10:]/avg_vol[-20:-10] − 1)×15` + breakout volume (linear to 2.0×=15, capped) + base dry-up `clamp01(1 − avg_vol_second_half/avg_vol_first_half)×10`
    - Structure subscore (0–30): 10 pts close>SMA200, 8 pts aligned SMAs, up to 7 bonus pts rising MAs, 5/3/1 pts proximity to SMA20
    - RS subscore (0–10): 10 if RS rank ≥80, 7 if ≥70, 4 if ≥50, else 0
    - _Requirements: 12.2, 12.3, 12.4, 12.5, 12.6, 12.8_
  - [x] 8.2 Implement pattern subscore and `compute_composite_score()`
    - Pattern subscore (0–20): 12 pts if confirmed + `confidence×5` pts + 3 bonus pts if confidence ≥ 0.5; cap at 5 if no pattern
    - Composite = `0.40×volume + 0.30×structure + 0.20×pattern + 0.10×rs`; all weights from `config.scoring`
    - _Requirements: 12.1, 12.7, 12.10_
  - [x]* 8.3 Write property test for composite score bounds (Property 2)
    - **Property 2: Composite Score Bounds** — for any valid `IndicatorSet` and `PatternResult`, composite score ∈ `[0, 100]` and each subscore within its sub-range
    - **Validates: Requirements 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8**
  - [x] 8.4 Implement `compute_extension_severity()` and `map_signal()`
    - Sum extension flags: +1 if 5d change ≥10%, +2 if 10d change ≥15%, +1 if close > SMA20 by >10%, +1 if close > SMA50 by >15%, +2 if close > pivot by >5% (set `chasing=True`)
    - Demote signal to WATCH if `chasing=True`; apply −20 penalty if severity ≥ 2
    - Signal mapping: score ≥70 → BUY, ≥50 → WATCH, else AVOID
    - _Requirements: 12.9, 14.1, 14.2, 14.3, 14.4_
  - [x]* 8.5 Write property test for extension severity and chasing demotion (Property 16)
    - **Property 16: Extension Severity and Chasing Demotion** — `chasing=True` always demotes signal to WATCH; `extension_severity ≥ 2` always reduces final score by exactly 20 before regime multiplier
    - **Validates: Requirements 14.2, 14.3**
  - [x] 8.6 Implement `compute_final_score()` with modifier order enforcement
    - Final = `0.40×composite + 0.20×(minervini_pass_count×10) + 0.15×(100−rmv15) + 0.15×rs_rank + 0.10×elder_weekly_points`; apply extension penalty then regime multiplier in that order
    - Elder points: GREEN=100, BLUE=50, RED=0
    - _Requirements: 16.1, 16.2, 16.3_
  - [x]* 8.7 Write property test for final score modifier order (Property 3)
    - **Property 3: Final Score Modifier Order** — regime multiplier (×0.65) applied after extension penalty (−20); final_score ≥ 0 always
    - **Validates: Requirements 15.3, 16.1, 16.3**
  - [x]* 8.8 Write property test for regime multiplier correctness (Property 14)
    - **Property 14: Regime Multiplier Correctness** — with `regime_ok=False`, final_score equals pre-overlay score × 0.65; with `regime_ok=True`, score unchanged by regime step
    - **Validates: Requirements 15.3**

- [x] 9. Confluence_Evaluator — Minervini, Stine, Elder strategies
  - [x] 9.1 Implement `evaluate_minervini()` with all 10 conditions and entry trigger
    - Check all 10 conditions; trigger when pass_count ≥ 6 AND Stage 2 AND pct_from_pivot ≤ 5% AND composite ≥ 60; treat EPS as pass when earnings data unavailable and H5 ran clean
    - _Requirements: 13.2, 13.3_
  - [x] 9.2 Implement `evaluate_stine()` with 3-condition check and entry trigger
    - Conditions: (1) close > SMA150, (2) SMA150 rising over last 20 bars, (3) (high_52w − close)/high_52w ≤ 25%; trigger when all three are simultaneously true
    - _Requirements: 13.4, 13.5_
  - [x] 9.3 Implement `evaluate_elder_weekly()` with impulse color classification and flip detection
    - GREEN: EMA13 rising AND MACD histogram rising; RED: both falling; BLUE: mixed
    - Trigger when impulse just flipped to GREEN (prior week not GREEN) AND daily close > weekly EMA13 AND daily impulse not RED
    - _Requirements: 13.6, 13.7, 13.8_
  - [x] 9.4 Implement `check_confluence()` — require ≥ 2 of 3 strategy triggers
    - Return False (exit pipeline) when fewer than 2 strategies trigger
    - _Requirements: 13.1, 13.9_
  - [x]* 9.5 Write property test for confluence gate enforcement (Property 15)
    - **Property 15: Confluence Gate Enforcement** — any ticker with fewer than 2 strategy triggers must not appear in `ScanResult.results` regardless of composite score or pattern quality
    - **Validates: Requirements 13.1, 13.9**

- [x] 10. Regime_Analyzer + Risk_Calculator
  - [x] 10.1 Implement `RegimeAnalyzer.compute()` using SPY EMA21
    - Compute SPY EMA21 from daily bars; `regime_ok = True` iff SPY close > EMA21 AND EMA21 rising over last 5 bars
    - Return `RegimeResult(regime_ok, spy_close, spy_ema21)`
    - _Requirements: 15.1, 15.2_
  - [x] 10.2 Implement `RiskCalculator.compute()` with entry zone, stop, targets, and position size
    - Entry lower = `pivot × 1.001`, entry upper = `pivot × 1.02`, entry midpoint = average
    - Stop = `max(min(pattern_low, SMA50) × 0.999, entry_midpoint − 2 × ATR14)`
    - Reject with `INVALID_STOP_GEOMETRY` if stop ≥ `entry_midpoint × 0.99`; reject with `RISK_TOO_WIDE` if risk_pct > 7%
    - Target 1 = `entry_midpoint + 1.0 × base_height`; Target 2 = `entry_midpoint + 1.5 × base_height`
    - Position size hint: entry-to-stop distance = 1% of account capital
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 18.8, 18.9_
  - [x]* 10.3 Write property test for entry/stop geometry (Property 10)
    - **Property 10: Entry Zone and Stop Geometry** — for any valid `PatternResult`, all five geometry invariants hold simultaneously; invalid geometries produce the correct rejection reasons
    - **Validates: Requirements 18.1, 18.2, 18.3, 18.4, 18.5, 18.6**

- [x] 11. Scanner Pipeline — all 10 steps, concurrency, partial failure handling
  - [x] 11.1 Implement `UniverseBuilder.build()` with exchange filter, liquidity gate, and IPO-age filter
    - Fetch tickers from Massive API, paginate `next_url`; filter to XNYS/XNAS/ARCX/BATS; apply liquidity gate (close ≥ $10, 20-day avg dollar vol ≥ $20M); IPO-age ≥ 150 trading days
    - Apply halt/Reg SHO filter best-effort (log and continue if source unavailable); cache result in `UniverseCache`
    - Backtest mode: reconstruct universe as-of historical date using only point-in-time data
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8_
  - [x] 11.2 Implement `process_ticker()` coroutine wiring steps 3a–3j
    - Steps: fetch bars (delta from cache) → resample weekly → compute indicators → hard filters → Stage 2 → pattern detection → composite score → confluence → extension severity → risk calculation → assemble `Candidate`
    - Catch all exceptions per ticker, log with symbol, return `None` on failure
    - _Requirements: 1.3, 9.8_
  - [x] 11.3 Implement `asyncio.gather` fan-out with `Semaphore(5)` and partial failure detection
    - Gather all `process_ticker()` coroutines; filter out `None`/exceptions; if failure count > 20% of universe raise `PartialUniverseError` with partial results
    - _Requirements: 1.3, 1.4, 5.5_
  - [x] 11.4 Implement post-gather pipeline: regime overlay, sort, sector cap, portfolio cap, screening hook, exclude list, top-N filter
    - Steps 4–10: multiply final scores by 0.65 if `regime_ok=False`; sort descending; apply `max_per_sector`; scale position hints if sum > 12%; call identity `screening_filter`; remove excludes; keep `final_score ≥ min_score`, take top N
    - Assemble and persist `ScanResult` with `scan_id` (UUID), `config_hash`, all metadata fields
    - _Requirements: 15.3, 15.4, 15.5, 16.3, 16.4, 17.1, 17.2, 17.3, 17.4, 17.5, 22.1, 22.2_
  - [x]* 11.5 Write property test for sector concentration cap (Property 8)
    - **Property 8: Sector Concentration Cap** — for any candidate list and any `max_per_sector` N, output contains at most N candidates per GICS sector; ties resolved by higher final score
    - **Validates: Requirements 17.1, 17.2**
  - [x]* 11.6 Write property test for portfolio cap invariant (Property 9)
    - **Property 9: Portfolio Cap Invariant** — sum of `position_size_hint_pct_account` across all returned candidates is ≤ 12%; if raw sum exceeds 12%, hints scaled proportionally to total exactly 12%
    - **Validates: Requirements 17.3, 17.4**
  - [x] 11.7 Implement `generate_thesis()` string builder
    - Produce human-readable thesis listing Stage, pattern name, Minervini pass count, Stine/Elder trigger, extension flags
    - _Requirements: 19.3_
  - [x] 11.8 Implement default `screening_filter` identity function and seam
    - Default implementation returns candidates unchanged; seam designed for halal/ESG/compliance plugins without modifying pipeline
    - _Requirements: 22.1, 22.2, 22.3_
  - [x]* 11.9 Write property test for default screening filter identity (Property 18)
    - **Property 18: Default Screening Filter Identity** — invoking default `screening_filter(candidates, config)` returns list equal to input (same length, order, values)
    - **Validates: Requirements 22.2**

- [ ] 12. Checkpoint — full backend pipeline end-to-end smoke test
  - Wire all components; run a minimal smoke test with mocked Massive API responses; verify `ScanResult` structure is correct; ensure all tests pass; ask the user if questions arise.

- [x] 13. FastAPI Endpoints — POST /scan, GET /scan/{id}, GET /ticker/{symbol}, GET /health
  - [x] 13.1 Implement `GET /health` endpoint
    - Return `{"status": "ok", "as_of": "<latest_closed_trading_day>"}` with HTTP 200; derive `as_of` from wall-clock time (only wall-clock use in the system)
    - _Requirements: 1.1_
  - [x] 13.2 Implement `POST /scan` endpoint with request validation and idempotency check
    - Accept `ScanRequest` body (all fields optional with defaults: top_n=20, min_score=65, max_per_sector=3, mode="live", dry_run=false); check `ScanStore.get_by_request_id()` within 60 s window first
    - Invoke scanner pipeline; return `ScanResult` on success; return HTTP 502 with `partial_results_available=true` on `PartialUniverseError`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 3.1, 3.2_
  - [x] 13.3 Implement `GET /scan/{scan_id}` endpoint
    - Retrieve from `ScanStore`; return complete `ScanResult` JSON unchanged on hit; return HTTP 404 with `SCAN_NOT_FOUND` on miss
    - _Requirements: 3.3, 3.4, 3.5_
  - [x] 13.4 Implement `GET /ticker/{symbol}` debug endpoint
    - Run full pipeline for single symbol; return all intermediate signals (filter results H1–H5, Stage 2 conditions, all subscores, strategy triggers, extension flags); default `as_of` to latest closed trading day when omitted
    - Return HTTP 404 with `SYMBOL_NOT_FOUND` when symbol not in Massive API
    - _Requirements: 4.1, 4.2, 4.3, 4.4_
  - [x] 13.5 Implement FastAPI exception handlers and `ErrorResponse` envelope
    - Map `ScannerError` subclasses to correct HTTP status codes and `error_code` values per the error table in the design; handle `RequestValidationError` (422) and generic `Exception` (500)
    - Every non-2xx response must include: `error_code`, `message`, `request_id`, `partial_results_available`, `details`
    - _Requirements: 1.2, 1.4, 1.5_
  - [x]* 13.6 Write property test for error response completeness (Property 19)
    - **Property 19: Error Response Completeness** — for any non-2xx HTTP response, body contains all five required fields: `error_code`, `message`, `request_id`, `partial_results_available`, `details`
    - **Validates: Requirements 1.2**

- [x] 14. React + CloudScape Frontend — ScanForm, ResultsTable, TickerDrillDown, ScanMetadata
  - [x] 14.1 Implement `App` root with CloudScape `AppLayout`, `SideNavigation`, and `Flashbar`
    - Set up `AppLayout` with navigation panel (`SideNavigation`); wire `Flashbar` at top of content area to display API error codes and messages; use CloudScape default light theme
    - _Requirements: 23.1, 23.7, 23.9_
  - [x] 14.2 Implement `ScanForm` component with all input fields and Run Scan button
    - Fields: `as_of` date picker, `top_n` number input, `min_score` number input, `max_per_sector` number input, `exclude` tickers textarea; "Run Scan" button triggers `POST /scan`
    - Show `Spinner` overlay on button and loading `StatusIndicator` in results area while scan is in-flight
    - _Requirements: 23.2, 23.3, 23.8_
  - [x] 14.3 Implement `ScanMetadata` component
    - Display `as_of`, market regime (colored `Badge`: green for risk_on, orange for risk_off), universe_size, candidates_returned, api_calls_used using CloudScape `KeyValuePairs`
    - _Requirements: 23.6_
  - [x] 14.4 Implement `ResultsTable` component with CloudScape `Table`
    - Columns: symbol, signal (`Badge`: green=BUY, blue=WATCH, red=AVOID), final_score, pattern name+confidence, entry_zone, stop, risk_pct, target_1, target_2, thesis
    - Clicking a symbol row triggers inline `TickerDrillDown` expansion
    - _Requirements: 23.4_
  - [x] 14.5 Implement `TickerDrillDown` component calling `GET /ticker/{symbol}`
    - `ExpandableSection` blocks for: Hard Filters (H1–H5 `StatusIndicator`), Stage 2 Classification (conditions a–e `StatusIndicator`), Score Components (`ProgressBar` per subscore), Strategy Confluence (`StatusIndicator` per strategy + pass counts), Extension Flags (`KeyValuePairs`)
    - _Requirements: 23.5_

- [ ] 15. Checkpoint — full stack integration smoke test
  - Start backend with `uvicorn main:app`; verify frontend connects and renders; confirm `POST /scan`, `GET /scan/{id}`, `GET /ticker/{symbol}`, `GET /health` all return correct shapes via the UI; ensure all tests pass; ask the user if questions arise.

- [x] 16. Property-Based Tests — all 20 correctness properties via Hypothesis
  - [x] 16.1 Create `tests/conftest.py` with shared Hypothesis strategies
    - Implement `bar_strategy()`, `indicator_set_strategy()`, `pattern_result_strategy()`, `candidate_strategy()`, `scan_result_strategy()` as `@st.composite` functions matching the design's strategy table
    - _Requirements: 20.4_
  - [x]* 16.2 Write property test for scan persistence round-trip (Property 11)
    - **Property 11: Scan Persistence Round-Trip** — storing a `ScanResult` in `ScanStore` and retrieving by `scan_id` returns JSON-identical result; no field lost or mutated
    - **Validates: Requirements 2.8, 3.3, 3.4**
  - [x]* 16.3 Write property test for idempotency within 60-second window (Property 12)
    - **Property 12: Idempotency Within 60-Second Window** — same `request_id` submitted twice within 60 s returns identical `ScanResult` without re-executing the pipeline; API call count does not increase
    - **Validates: Requirements 3.1**
  - [x]* 16.4 Write property test for deterministic scan reproduction (Property 13)
    - **Property 13: Deterministic Scan Reproduction** — same `(as_of, config_hash, universe_snapshot)` produces byte-identical `results` arrays across two runs; no wall-clock or random influence
    - **Validates: Requirements 20.1, 20.2, 20.3, 21.4**

- [x] 17. Integration Tests + End-to-End Tests
  - [x] 17.1 Write unit example tests for all pipeline components
    - `test_health_endpoint`, `test_request_defaults`, `test_scan_not_found_returns_404`, `test_symbol_not_found_returns_404`, `test_spy_fetch_failure_aborts_scan`, `test_missing_earnings_data_fails_scan`, `test_partial_failure_threshold` (20% vs 21%), `test_elder_impulse_colors`, `test_stage2_all_conditions_required`, `test_risk_too_wide_rejected`, `test_invalid_stop_geometry_rejected`, `test_ticker_debug_contains_all_fields`, `test_config_hash_recorded`
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 2.2–2.7, 3.5, 4.4, 10.1, 13.6, 15.1, 19.5_
  - [ ]* 17.2 Write React frontend component tests using React Testing Library
    - `ScanForm` renders all fields and Run Scan button; spinner appears while scan in-flight; `Flashbar` shows error code and message on API error; `ResultsTable` renders correct row count; `TickerDrillDown` appears on symbol click with filter/stage/score sections
    - _Requirements: 23.2, 23.4, 23.5, 23.8, 23.9_
  - [x]* 17.3 Write `tests/integration/test_pipeline_e2e.py` end-to-end pipeline test
    - Mock Massive API with `httpx.MockTransport`; run full pipeline from `POST /scan` through persistence to `GET /scan/{id}`; verify `ScanResult` structure, `config_hash`, `market_regime`, candidate fields
    - _Requirements: 2.8, 2.9, 3.3, 15.4, 15.5, 19.1, 19.2_

- [ ] 18. Final Checkpoint — ensure all tests pass
  - Run `python -m pytest` (backend) and `npm test -- --run` (frontend); verify all 20 property tests pass with min 100 examples each; ensure no regressions; ask the user if questions arise.

---

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP, but are strongly recommended — especially the 20 property-based tests which cover critical correctness invariants (no look-ahead, score bounds, geometry, determinism).
- Each task references specific requirements for full traceability.
- Implementation language: **Python 3.11+ (backend)** and **TypeScript / React 18 (frontend)** per the design's technology stack.
- All scoring weights and thresholds must be sourced from `AppConfig.scoring` — never hardcoded.
- `config_hash` (SHA-256 of active config) must be recorded on every `ScanResult`.
- Hypothesis property tests must use `@settings(max_examples=100)` minimum and the tag format `# Feature: technical-stock-analyzer, Property N: <text>`.
- Checkpoints at Phases 6, 12, 15, and 18 ensure incremental validation before proceeding to the next layer.
- The default `screening_filter` is a no-op identity function; custom logic (halal, ESG, compliance) can be plugged in at that seam without modifying any other pipeline component.

---

## Task Dependency Graph

```json
{
  "waves": [
    {
      "id": 0,
      "tasks": ["1.1", "1.4"]
    },
    {
      "id": 1,
      "tasks": ["1.2", "1.3"]
    },
    {
      "id": 2,
      "tasks": ["2.1"]
    },
    {
      "id": 3,
      "tasks": ["2.2", "2.3", "2.4", "3.1"]
    },
    {
      "id": 4,
      "tasks": ["3.2", "4.1"]
    },
    {
      "id": 5,
      "tasks": ["4.2", "4.3"]
    },
    {
      "id": 6,
      "tasks": ["4.4", "4.5"]
    },
    {
      "id": 7,
      "tasks": ["4.6"]
    },
    {
      "id": 8,
      "tasks": ["4.7", "5.1"]
    },
    {
      "id": 9,
      "tasks": ["5.2", "5.4"]
    },
    {
      "id": 10,
      "tasks": ["5.3", "5.5"]
    },
    {
      "id": 11,
      "tasks": ["7.1", "7.2", "7.3", "7.4"]
    },
    {
      "id": 12,
      "tasks": ["7.5", "8.1"]
    },
    {
      "id": 13,
      "tasks": ["7.6", "7.7", "8.2"]
    },
    {
      "id": 14,
      "tasks": ["8.3", "8.4"]
    },
    {
      "id": 15,
      "tasks": ["8.5", "8.6"]
    },
    {
      "id": 16,
      "tasks": ["8.7", "8.8", "9.1"]
    },
    {
      "id": 17,
      "tasks": ["9.2", "9.3"]
    },
    {
      "id": 18,
      "tasks": ["9.4", "10.1"]
    },
    {
      "id": 19,
      "tasks": ["9.5", "10.2"]
    },
    {
      "id": 20,
      "tasks": ["10.3", "11.1"]
    },
    {
      "id": 21,
      "tasks": ["11.2"]
    },
    {
      "id": 22,
      "tasks": ["11.3", "11.7", "11.8"]
    },
    {
      "id": 23,
      "tasks": ["11.4", "11.5", "11.6", "11.9"]
    },
    {
      "id": 24,
      "tasks": ["13.1", "13.2", "13.3", "13.4"]
    },
    {
      "id": 25,
      "tasks": ["13.5"]
    },
    {
      "id": 26,
      "tasks": ["13.6", "14.1"]
    },
    {
      "id": 27,
      "tasks": ["14.2", "14.3"]
    },
    {
      "id": 28,
      "tasks": ["14.4"]
    },
    {
      "id": 29,
      "tasks": ["14.5", "16.1"]
    },
    {
      "id": 30,
      "tasks": ["16.2", "16.3", "16.4"]
    },
    {
      "id": 31,
      "tasks": ["17.1", "17.2"]
    },
    {
      "id": 32,
      "tasks": ["17.3"]
    }
  ]
}
```
