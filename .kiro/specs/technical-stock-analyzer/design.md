# Design Document: Technical Stock Analyzer

## Overview

The Technical Stock Analyzer is a full-stack application that scans US equities using a multi-stage technical analysis pipeline and returns a ranked list of the most bullish candidates expected to perform well over the next 30 trading days.

The system is designed around strict no-look-ahead correctness, deterministic reproducibility, and a configuration-driven scoring engine. All thresholds, weights, and algorithm parameters live in a single Pydantic Settings object; no magic numbers appear in business logic. Every scan is assigned a UUID and persisted for later retrieval, and a `config_hash` (SHA-256 of the active config) is recorded alongside each result so any scan can be exactly replayed.

**Key design goals:**

- **Correctness first** — no bar with `bar_date > as_of` may influence any rule, indicator, or score.
- **Determinism** — identical `(as_of, config_hash, universe_snapshot)` inputs produce byte-identical outputs.
- **Resilience** — individual ticker failures are isolated; only >20% failure rate aborts the scan.
- **Performance** — warm-cache scan over 500 tickers completes in ≤60 s; cold-cache in ≤120 s.
- **Extensibility** — post-rank screening hook seam requires zero refactoring to wire custom logic.

---

## Architecture

The system follows a layered architecture with a clear separation between the data layer, pipeline engine, API layer, and frontend.

```mermaid
graph TD
    FE[React + CloudScape Frontend]
    API[FastAPI Application Layer]
    Pipeline[Scanner Pipeline]
    UB[Universe_Builder]
    IE[Indicator_Engine]
    FE2[Filter_Engine]
    PD[Pattern_Detector]
    SE[Score_Engine]
    CE[Confluence_Evaluator]
    RA[Regime_Analyzer]
    RC[Risk_Calculator]
    AC[API_Client]
    Cache[Cache Layer]
    Massive[Massive REST API]
    Store[Scan Store - SQLite/JSON]

    FE -->|HTTP/JSON| API
    API --> Pipeline
    Pipeline --> UB
    Pipeline --> RA
    Pipeline --> IE
    Pipeline --> FE2
    Pipeline --> PD
    Pipeline --> SE
    Pipeline --> CE
    Pipeline --> RC
    UB --> AC
    IE --> AC
    RA --> AC
    AC --> Cache
    AC --> Massive
    API --> Store
```

### Deployment topology

- **Backend**: Single Python 3.11+ process, FastAPI with Uvicorn. Runs locally or in a container.
- **Frontend**: React 18 SPA served statically (Vite build), proxied through or co-located with the backend in development.
- **Storage**: SQLite database (single file) for scan result persistence. Local filesystem cache for bar data (JSON or SQLite KV).
- **External dependency**: Massive REST API (`https://api.massive.com`), authenticated via `POLYGON_TOKEN` env var.


---

## Components and Interfaces

### API_Client

Responsible for all outbound calls to the Massive REST API.

```python
class APIClient:
    async def get_ticker_bars(ticker: str, from_date: date, to_date: date) -> list[Bar]
    async def get_spy_bars(from_date: date, to_date: date) -> list[Bar]
    async def get_universe_tickers() -> list[TickerRef]
    async def get_grouped_daily(date: date) -> list[GroupedBar]
    async def get_earnings_calendar(ticker: str, as_of: date) -> list[EarningsEvent]
    async def get_halt_list(date: date) -> list[str]
    async def get_reg_sho_list(date: date) -> list[str]
```

- Auth: `Authorization: Bearer {POLYGON_TOKEN}` on every request.
- Timeout: 10 s per request.
- Retry: up to 3 attempts with backoff intervals 1 s, 2 s, 4 s. Respects HTTP 429.
- Concurrency: `asyncio.Semaphore(config.api.max_concurrent)` — default 5 (paid), 1 (free).
- On exhausted retries: logs failure and raises `UpstreamError`.

### Cache

Two-level cache keyed by `(ticker, date)` for bars, plus daily snapshots for universe and scan results.

```python
class BarCache:
    def get(ticker: str, date: date) -> Bar | None
    def put(ticker: str, date: date, bar: Bar) -> None
    def get_range(ticker: str, from_date: date, to_date: date) -> list[Bar]
    def latest_cached_date(ticker: str) -> date | None

class UniverseCache:
    def get(as_of: date) -> list[str] | None
    def put(as_of: date, tickers: list[str]) -> None

class ScanStore:
    def save(scan_id: str, result: ScanResult) -> None
    def get(scan_id: str) -> ScanResult | None
    def get_by_request_id(request_id: str) -> ScanResult | None
```

Cache rules: bars with `bar_date < most_recent_close` are immutable (cached forever). Current session bars expire at midnight US Eastern Time. Universe snapshot cached daily.

### Universe_Builder

```python
class UniverseBuilder:
    async def build(as_of: date, mode: str) -> list[str]
```

Steps: fetch tickers → filter by exchange → pull grouped daily → apply liquidity gate ($10 close, $20M avg dollar vol) → apply IPO-age filter (≥150 trading days) → apply halt/Reg SHO filter (best-effort) → cache result.

Backtest mode reconstructs the universe as it existed at `as_of`.

### Indicator_Engine

Pure functions operating only on bar arrays. Every function signature takes `bars: list[Bar]` and `as_of: date` and must never reference index positions beyond `bar_date <= as_of`.

```python
class IndicatorEngine:
    def compute_sma(bars: list[Bar], window: int) -> float
    def compute_ema(bars: list[Bar], window: int) -> float
    def compute_macd_weekly(weekly_bars: list[WeeklyBar]) -> MACDResult
    def compute_rvol(bars: list[Bar]) -> float
    def compute_52w_high_low(bars: list[Bar]) -> tuple[float, float]
    def compute_rs_line(ticker_bars: list[Bar], spy_bars: list[Bar]) -> list[float]
    def compute_rs_rank(ticker_return_63d: float, universe_returns: list[float]) -> float
    def compute_rmv15(bars: list[Bar]) -> float
    def compute_atr14(bars: list[Bar]) -> float
    def compute_ma_slope(bars: list[Bar], window: int) -> float
    def resample_to_weekly(bars: list[Bar], as_of: date) -> list[WeeklyBar]
    def compute_all(bars: list[Bar], weekly_bars: list[WeeklyBar], spy_bars: list[Bar], universe_returns: list[float], as_of: date) -> IndicatorSet
```

### Filter_Engine

```python
class FilterEngine:
    def apply_hard_filters(indicators: IndicatorSet, config: ScoringConfig) -> FilterResult
    def classify_stage2(indicators: IndicatorSet, config: ScoringConfig) -> Stage2Result
```

Hard filters H1–H5 evaluated in order. First failure sets `signal=AVOID` and records the failing rule. Stage 2 requires all five conditions simultaneously.

### Pattern_Detector

```python
class PatternDetector:
    def detect_vcp(bars: list[Bar], indicators: IndicatorSet) -> PatternResult
    def detect_flat_base(bars: list[Bar], indicators: IndicatorSet) -> PatternResult
    def detect_darvas_box(bars: list[Bar], indicators: IndicatorSet) -> PatternResult
    def detect_tight_flag(bars: list[Bar], indicators: IndicatorSet) -> PatternResult
    def select_best_pattern(results: list[PatternResult]) -> PatternResult | None
```

Priority on equal confidence: VCP > Darvas Box > Flat Base > Tight Flag. If no pattern reaches confidence ≥ 0.4, returns a null pattern (caps pattern subscore at 5).

### Score_Engine

```python
class ScoreEngine:
    def compute_volume_subscore(indicators: IndicatorSet, pattern: PatternResult, config: ScoringConfig) -> float
    def compute_structure_subscore(indicators: IndicatorSet, config: ScoringConfig) -> float
    def compute_pattern_subscore(pattern: PatternResult, config: ScoringConfig) -> float
    def compute_rs_subscore(indicators: IndicatorSet, config: ScoringConfig) -> float
    def compute_composite_score(subscores: SubScores, config: ScoringConfig) -> float
    def compute_extension_severity(indicators: IndicatorSet, pattern: PatternResult, config: ScoringConfig) -> ExtensionResult
    def compute_final_score(composite: float, indicators: IndicatorSet, extension: ExtensionResult, regime_ok: bool, config: ScoringConfig) -> float
    def map_signal(score: float, chasing: bool, config: ScoringConfig) -> Signal
```

All weights and thresholds sourced from `config.scoring` — no magic numbers.

### Confluence_Evaluator

```python
class ConfluenceEvaluator:
    def evaluate_minervini(indicators: IndicatorSet, pattern: PatternResult, composite_score: float, config: ScoringConfig) -> StrategyResult
    def evaluate_stine(indicators: IndicatorSet, config: ScoringConfig) -> StrategyResult
    def evaluate_elder_weekly(weekly_bars: list[WeeklyBar], indicators: IndicatorSet, config: ScoringConfig) -> StrategyResult
    def check_confluence(results: list[StrategyResult]) -> bool
```

Requires ≥ 2 of 3 strategy entry triggers. If fewer than 2 pass, ticker exits pipeline.

### Regime_Analyzer

```python
class RegimeAnalyzer:
    def compute(spy_bars: list[Bar], as_of: date) -> RegimeResult
```

Returns `regime_ok: bool` and `spy_ema21: float`. `regime_ok = True` iff SPY close > EMA21 AND EMA21 rising over last 5 bars.

### Risk_Calculator

```python
class RiskCalculator:
    def compute(pattern: PatternResult, indicators: IndicatorSet, config: ScoringConfig) -> RiskResult | RejectionResult
```

Computes entry zone, stop, risk_pct, targets, and position_size_hint. Rejects with `INVALID_STOP_GEOMETRY` or `RISK_TOO_WIDE` when invariants are violated.


---

## Data Models

### Bar (daily OHLCV)

```python
@dataclass
class Bar:
    ticker: str
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    vwap: float | None = None
```

### WeeklyBar

```python
@dataclass
class WeeklyBar:
    ticker: str
    iso_week: str        # e.g. "2024-W23"
    week_start: date
    week_end: date
    open: float          # first daily open of the ISO week
    high: float          # max daily high
    low: float           # min daily low
    close: float         # last daily close
    volume: int          # sum of daily volumes
    partial: bool        # True if week is not yet complete
```

### IndicatorSet

```python
@dataclass
class IndicatorSet:
    ticker: str
    as_of: date
    close: float
    sma10: float; sma20: float; sma50: float; sma150: float; sma200: float
    sma10_slope: float; sma20_slope: float; sma50_slope: float
    sma150_slope: float; sma200_slope: float
    ema13_weekly: float
    ema13_weekly_prev: float
    macd_histogram_weekly: float
    macd_histogram_weekly_prev: float
    vol_avg_20: float
    rvol: float
    high_52w: float
    low_52w: float
    rs_rank: float          # 0–100
    rmv15: float            # 0–100
    atr14: float
    return_63d: float
```

### PatternResult

```python
@dataclass
class PatternResult:
    name: str | None        # "VCP" | "FlatBase" | "DarvasBox" | "TightFlag" | None
    confirmed: bool
    confidence: float       # 0.0–1.0
    pivot: float | None
    base_high: float | None
    base_low: float | None
    base_height: float | None
    bars_in_base: int | None
```

### FilterResult

```python
@dataclass
class FilterResult:
    h1_pass: bool; h2_pass: bool; h3_pass: bool; h4_pass: bool; h5_pass: bool
    failing_rule: str | None   # e.g. "H2" or None if all pass
    signal: str                # "AVOID" or "CONTINUE"
```

### Stage2Result

```python
@dataclass
class Stage2Result:
    is_stage2: bool
    cond_a: bool   # close > SMA50 > SMA200
    cond_b: bool   # SMA50 slope > +0.3%
    cond_c: bool   # SMA200 slope >= 0%
    cond_d: bool   # close >= 1.30 × low_52w
    cond_e: bool   # close >= 0.75 × high_52w
```

### StrategyResult

```python
@dataclass
class StrategyResult:
    name: str              # "minervini" | "stine" | "elder_weekly"
    triggered: bool
    pass_count: int | None # for Minervini only
    details: dict          # per-condition pass/fail flags
```

### ElderImpulse

```python
class ElderImpulse(str, Enum):
    GREEN = "GREEN"
    RED = "RED"
    BLUE = "BLUE"
```

### ExtensionResult

```python
@dataclass
class ExtensionResult:
    severity: int           # 0–7
    chasing: bool
    score_penalty: int      # 0 or 20
    signal_demotion: bool
```

### RiskResult

```python
@dataclass
class RiskResult:
    entry_lower: float
    entry_upper: float
    entry_midpoint: float
    stop: float
    risk_pct: float
    target_1: float
    target_2: float
    position_size_hint_pct_account: float
```

### Candidate

```python
@dataclass
class Candidate:
    symbol: str
    sector: str
    signal: str              # "BUY" | "WATCH" | "AVOID"
    final_score: float
    composite_score: float
    stage: int
    pattern: PatternResult
    strategies_passing: list[str]
    minervini_pass_count: int
    rs_rank: float
    rmv15: float
    rvol_today: float
    atr_14: float
    extension_severity: int
    chasing: bool
    entry_zone: tuple[float, float]
    stop: float
    risk_pct: float
    target_1: float
    target_2: float
    position_size_hint_pct_account: float
    thesis: str
    # intermediate signals for debug endpoint
    filter_result: FilterResult
    stage2_result: Stage2Result
    strategy_results: list[StrategyResult]
    subscores: SubScores
```

### ScanRequest

```python
class ScanRequest(BaseModel):
    as_of: date | None = None
    top_n: int = 20
    min_score: float = 65.0
    max_per_sector: int = 3
    exclude: list[str] = []
    request_id: str | None = None
    mode: Literal["live", "backtest"] = "live"
    dry_run: bool = False
```

### ScanResult

```python
class ScanResult(BaseModel):
    scan_id: str
    as_of: date
    horizon_days: int = 30
    config_hash: str
    market_regime: Literal["risk_on", "risk_off"]
    spy_close: float
    spy_ema21: float
    universe_size_after_liquidity: int
    candidates_passing_all_gates: int
    candidates_returned: int
    api_calls_used: int
    results: list[Candidate]
```

### AppConfig (Pydantic Settings)

```python
class ScoringConfig(BaseSettings):
    # Composite score weights
    weight_volume: float = 0.40
    weight_structure: float = 0.30
    weight_pattern: float = 0.20
    weight_rs: float = 0.10
    # Volume subscore caps
    vol_trend_max: float = 15.0
    breakout_vol_max: float = 15.0
    base_dryup_max: float = 10.0
    # Structure subscore points
    struct_above_sma200: float = 10.0
    struct_aligned_smas: float = 8.0
    struct_rising_ma_max: float = 7.0
    struct_proximity_max: float = 5.0
    # Pattern thresholds
    pattern_min_confidence: float = 0.4
    pattern_confirmed_pts: float = 12.0
    pattern_confidence_multiplier: float = 5.0
    pattern_confidence_bonus_threshold: float = 0.5
    pattern_confidence_bonus_pts: float = 3.0
    pattern_no_pattern_cap: float = 5.0
    # RS subscore thresholds
    rs_tier_high: float = 80.0;  rs_pts_high: float = 10.0
    rs_tier_mid: float = 70.0;   rs_pts_mid: float = 7.0
    rs_tier_low: float = 50.0;   rs_pts_low: float = 4.0
    # Signal mapping
    signal_buy_threshold: float = 70.0
    signal_watch_threshold: float = 50.0
    # Final score weights
    final_weight_composite: float = 0.40
    final_weight_minervini: float = 0.20
    final_weight_rmv15: float = 0.15
    final_weight_rs_rank: float = 0.15
    final_weight_elder: float = 0.10
    # Hard filter thresholds
    h2_min_above_52w_low: float = 0.50
    h3_max_below_52w_high: float = 0.35
    h4_lookback_days: int = 5
    h5_earnings_window_days: int = 10
    # Stage 2 thresholds
    stage2_sma50_slope_min: float = 0.003
    stage2_sma200_slope_min: float = 0.0
    stage2_min_above_52w_low: float = 1.30
    stage2_min_pct_of_52w_high: float = 0.75
    # Extension guardrail
    ext_5d_pct_threshold: float = 0.10
    ext_10d_pct_threshold: float = 0.15
    ext_above_sma20_threshold: float = 0.10
    ext_above_sma50_threshold: float = 0.15
    ext_above_pivot_threshold: float = 0.05
    ext_score_penalty: int = 20
    ext_severity_threshold: int = 2
    # Regime
    regime_ema_window: int = 21
    regime_ema_rising_lookback: int = 5
    regime_score_multiplier: float = 0.65
    # Risk calculator
    entry_lower_offset: float = 0.001
    entry_upper_offset: float = 0.02
    stop_atr_multiplier: float = 2.0
    stop_buffer: float = 0.999
    max_risk_pct: float = 0.07
    account_risk_pct: float = 0.01
    portfolio_cap_pct: float = 0.12
    # API client
    api_max_concurrent: int = 5
    api_timeout_s: float = 10.0
    api_retry_backoff: list[float] = [1.0, 2.0, 4.0]
    # Minervini
    minervini_min_pass_count: int = 6
    minervini_max_pct_from_pivot: float = 0.05
    minervini_min_composite_score: float = 60.0
    # Liquidity
    liquidity_min_close: float = 10.0
    liquidity_min_avg_dollar_vol: float = 20_000_000.0
    liquidity_min_history_days: int = 150

class AppConfig(BaseSettings):
    scoring: ScoringConfig = ScoringConfig()
    polygon_token: str = Field(..., env="POLYGON_TOKEN")
    massive_base_url: str = "https://api.massive.com"
    scan_store_path: str = "scans.db"
    bar_cache_path: str = "bar_cache.db"
    log_level: str = "INFO"
```


---

## API Endpoint Contracts

### POST /scan

Triggers a full universe scan.

**Request body** (all fields optional):
```json
{
  "as_of": "2024-06-27",
  "top_n": 20,
  "min_score": 65,
  "max_per_sector": 3,
  "exclude": ["TSLA"],
  "request_id": "client-uuid-here",
  "mode": "live",
  "dry_run": false
}
```

**Response 200**:
```json
{
  "scan_id": "550e8400-e29b-41d4-a716-446655440000",
  "as_of": "2024-06-27",
  "horizon_days": 30,
  "config_hash": "sha256:abc123...",
  "market_regime": "risk_on",
  "spy_close": 612.45,
  "spy_ema21": 598.10,
  "universe_size_after_liquidity": 487,
  "candidates_passing_all_gates": 23,
  "candidates_returned": 12,
  "api_calls_used": 612,
  "results": [ { "symbol": "NVDA", "..." : "..." } ]
}
```

**Response 502** (>20% universe failure):
```json
{
  "error_code": "PARTIAL_UNIVERSE_FAILURE",
  "message": "More than 20% of universe tickers failed to fetch",
  "request_id": "...",
  "partial_results_available": true,
  "details": { "failed_count": 110, "universe_size": 490, "scan_id": "..." }
}
```

**Idempotency**: If `request_id` matches a result stored within the last 60 seconds, the cached `ScanResult` is returned immediately without re-running the pipeline.

---

### GET /scan/{scan_id}

Retrieves a previously persisted scan result.

**Response 200**: Complete `ScanResult` JSON, byte-identical to the original response.

**Response 404**:
```json
{
  "error_code": "SCAN_NOT_FOUND",
  "message": "No scan found with the provided scan_id",
  "request_id": "...",
  "partial_results_available": false,
  "details": {}
}
```

---

### GET /ticker/{symbol}?as_of=YYYY-MM-DD

Runs the full pipeline for a single symbol and returns all intermediate signals.

**Response 200**:
```json
{
  "symbol": "NVDA",
  "as_of": "2024-06-27",
  "filter_result": {
    "h1_pass": true, "h2_pass": true, "h3_pass": true,
    "h4_pass": true, "h5_pass": true, "failing_rule": null, "signal": "CONTINUE"
  },
  "stage2_result": {
    "is_stage2": true,
    "cond_a": true, "cond_b": true, "cond_c": true, "cond_d": true, "cond_e": true
  },
  "subscores": {
    "volume_subscore": 34.2, "structure_subscore": 28.0,
    "pattern_subscore": 18.5, "rs_subscore": 10.0, "composite_score": 82.0
  },
  "strategy_results": [
    { "name": "minervini", "triggered": true, "pass_count": 8, "details": {} },
    { "name": "stine", "triggered": true, "pass_count": null, "details": {} },
    { "name": "elder_weekly", "triggered": true, "pass_count": null, "details": {} }
  ],
  "extension_result": { "severity": 0, "chasing": false, "score_penalty": 0 },
  "pattern": { "name": "VCP", "confirmed": true, "confidence": 0.78, "pivot": 168.50, "base_height": 12.30 },
  "final_score": 84.2,
  "signal": "BUY",
  "entry_zone": [167.00, 171.87],
  "stop": 156.80,
  "risk_pct": 0.061,
  "target_1": 181.30,
  "target_2": 187.45
}
```

**Response 404**:
```json
{
  "error_code": "SYMBOL_NOT_FOUND",
  "message": "Symbol XYZZ not found in Massive API",
  "request_id": "...",
  "partial_results_available": false,
  "details": {}
}
```

---

### GET /health

**Response 200**:
```json
{ "status": "ok", "as_of": "2024-06-27" }
```

`as_of` is the latest closed trading day in US Eastern Time, derived from the current wall-clock time (the only place in the system where wall-clock time is used).

---

## Pipeline Flow

The scanner executes the following 10 steps in strict order. Steps 1–2 are serial; Step 3 processes all tickers concurrently (semaphore-capped at 5).

```
Step 1: Build Universe
  UniverseBuilder.build(as_of, mode)
  → list[str] of qualifying ticker symbols

Step 2: Pull Market Context
  APIClient.get_spy_bars(as_of - 365 days, as_of)
  RegimeAnalyzer.compute(spy_bars, as_of)
  → RegimeResult(regime_ok, spy_close, spy_ema21)

Step 3: Per-Ticker Pipeline (asyncio.gather with Semaphore(5))
  For each ticker:

  3a. Fetch bars (delta from cache + new bars)
      APIClient.get_ticker_bars(ticker, as_of - 430d, as_of)
      → list[Bar]

  3b. Resample to weekly
      IndicatorEngine.resample_to_weekly(bars, as_of)
      → list[WeeklyBar]

  3c. Compute all indicators
      IndicatorEngine.compute_all(bars, weekly_bars, spy_bars, universe_returns, as_of)
      → IndicatorSet

  3d. Hard filters
      FilterEngine.apply_hard_filters(indicators, config)
      → FilterResult — if signal == AVOID: record and exit

  3e. Stage 2 classification
      FilterEngine.classify_stage2(indicators, config)
      → Stage2Result — if not is_stage2: record and exit

  3f. Pattern detection
      PatternDetector.select_best_pattern(detect all 4 patterns)
      → PatternResult

  3g. Composite score
      ScoreEngine.compute_composite_score(...)
      → float in [0, 100]

  3h. Strategy confluence
      ConfluenceEvaluator.check_confluence(minervini, stine, elder)
      → bool — if False: record and exit

  3i. Extension guardrail
      ScoreEngine.compute_extension_severity(...)
      → ExtensionResult

  3j. Risk calculation
      RiskCalculator.compute(pattern, indicators, config)
      → RiskResult or RejectionResult — if rejected: exit

  → Candidate object assembled

Step 4: Market Regime Overlay
  For each Candidate: if not regime_ok → final_score *= 0.65

Step 5: Sort descending by final_score

Step 6: Sector Concentration Cap
  Apply max_per_sector limit, keeping higher final_score on ties

Step 7: Portfolio Risk Cap
  If sum(position_size_hint_pct_account) > 12%: scale all hints proportionally

Step 8: Post-Rank Screening Hook
  screening_filter(candidates, config) → list[Candidate]  (default: identity)

Step 9: Exclude List
  Remove any ticker in request.exclude

Step 10: Top-N Filter
  Keep candidates where final_score >= min_score, take first top_n
  → ScanResult assembled, scan_id assigned, persisted to ScanStore
```

### Concurrency model

```python
semaphore = asyncio.Semaphore(config.api.max_concurrent)  # 5 by default

async def process_ticker(ticker: str, ...) -> Candidate | None:
    async with semaphore:
        # steps 3a–3j

candidates = await asyncio.gather(
    *[process_ticker(t, ...) for t in universe],
    return_exceptions=True
)
# Filter out exceptions (logged as ticker failures), check >20% threshold
```

Ticker-level exceptions are caught, logged, and counted. If more than 20% fail, the pipeline raises `PartialUniverseError` which the API layer converts to HTTP 502.


---

## Caching Strategy

### Bar Cache

- **Storage**: SQLite table `bar_cache(ticker TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume INTEGER, vwap REAL)` with primary key `(ticker, date)`.
- **Key**: `(ticker, date)` — e.g. `("NVDA", "2024-06-27")`.
- **Immutability rule**: Bars with `date < most_recent_close` are treated as immutable and cached indefinitely. Only re-fetched on explicit flush (e.g. corporate action re-adjustment).
- **Current session expiry**: Bars for the current trading session expire at midnight US Eastern Time. Implemented via a `fetched_at` column; cache miss if `date == today AND fetched_at < today_midnight_et`.
- **Delta fetch**: On each run, `APIClient` checks `BarCache.latest_cached_date(ticker)` and fetches only bars from that date forward, merging into cache. This reduces API calls on warm runs to near zero for historical bars.

### Universe Cache

- **Storage**: SQLite table `universe_cache(as_of TEXT PRIMARY KEY, tickers TEXT)` where `tickers` is a JSON array.
- **TTL**: One entry per `as_of` date. Reused for all scans on the same date (both live and backtest). Never expires for historical dates.

### Scan Store

- **Storage**: SQLite table `scan_results(scan_id TEXT PRIMARY KEY, as_of TEXT, request_id TEXT, created_at TEXT, result_json TEXT)`.
- **Index** on `(request_id, created_at)` for idempotency lookup.
- **Idempotency window**: On each `POST /scan`, query for a result with the same `request_id` where `created_at >= now - 60s`. If found, return immediately without re-running.
- **Persistence**: Full `ScanResult` JSON stored. Never deleted automatically (enables `GET /scan/{id}` forever).

### Cache sizing estimate

For a 500-ticker universe with 430 days of daily bars per ticker: ~500 × 430 = ~215,000 rows in bar cache. At ~100 bytes per row, this is ~21 MB — trivially small for SQLite.

---

## Frontend Component Structure

The frontend is a React 18 SPA using `@cloudscape-design/components` with a light theme. Built with Vite. Communicates with the FastAPI backend via `fetch` against a configurable base URL (default: `http://localhost:8000`).

### Component tree

```
App
├── AppLayout (CloudScape AppLayout)
│   ├── NavigationPanel
│   │   └── SideNavigation
│   ├── ContentArea
│   │   ├── ScanForm
│   │   │   ├── FormField (as_of date picker)
│   │   │   ├── FormField (top_n input)
│   │   │   ├── FormField (min_score input)
│   │   │   ├── FormField (max_per_sector input)
│   │   │   ├── FormField (exclude tickers textarea)
│   │   │   └── Button ("Run Scan")
│   │   ├── ScanMetadata   (shown after scan completes)
│   │   │   └── KeyValuePairs (as_of, regime, universe_size, candidates_returned, api_calls_used)
│   │   ├── ResultsTable   (shown after scan completes)
│   │   │   └── Table (CloudScape) with columns:
│   │   │       symbol, signal (Badge), final_score, pattern name+confidence,
│   │   │       entry_zone, stop, risk_pct, target_1, target_2, thesis
│   │   └── TickerDrillDown  (shown when row expanded or symbol clicked)
│   │       ├── ExpandableSection "Hard Filters"
│   │       │   └── StatusIndicator per H1–H5
│   │       ├── ExpandableSection "Stage 2 Classification"
│   │       │   └── StatusIndicator per condition a–e
│   │       ├── ExpandableSection "Score Components"
│   │       │   └── ProgressBar per subscore
│   │       ├── ExpandableSection "Strategy Confluence"
│   │       │   └── StatusIndicator per strategy + pass counts
│   │       └── ExpandableSection "Extension Flags"
│   │           └── KeyValuePairs
│   └── Flashbar  (error and info notifications)
```

### Key UI behaviors

- **Loading state**: While `POST /scan` is in-flight, a `Spinner` overlays the scan button and the results area shows a `StatusIndicator type="loading"`.
- **Error display**: API errors are shown in a `Flashbar` at the top of the content area with `type="error"`, displaying `error_code` and `message`.
- **Market regime badge**: `ScanMetadata` shows a colored `Badge` — green for `risk_on`, orange for `risk_off`.
- **Signal coloring**: In `ResultsTable`, the `signal` column uses `Badge color="green"` for BUY, `color="blue"` for WATCH, `color="red"` for AVOID.
- **Drill-down**: Clicking a symbol row expands an inline `TickerDrillDown` panel that calls `GET /ticker/{symbol}?as_of={as_of}` and renders intermediate signals.
- **Theme**: CloudScape default light theme. No custom CSS overrides needed for the initial version.

---

## Error Handling

### Error response envelope

Every non-2xx response uses a consistent envelope:

```python
class ErrorResponse(BaseModel):
    error_code: str
    message: str
    request_id: str
    partial_results_available: bool = False
    details: dict = {}
```

### Error codes

| Error Code | HTTP Status | Trigger |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Request body fails Pydantic validation |
| `INVALID_AS_OF` | 400 | `as_of` is in the future or not a trading day |
| `SYMBOL_NOT_FOUND` | 404 | Ticker not in Massive API |
| `SCAN_NOT_FOUND` | 404 | `scan_id` not in store |
| `MISSING_EARNINGS_DATA` | 502 | Both H5 data sources unavailable |
| `SPY_FETCH_FAILED` | 502 | SPY bars fetch failed after all retries |
| `PARTIAL_UNIVERSE_FAILURE` | 502 | >20% of tickers failed to fetch |
| `UPSTREAM_RATE_LIMIT` | 502 | API_Client exhausted retries due to 429 |
| `UPSTREAM_TIMEOUT` | 502 | API_Client timed out after all retries |
| `INTERNAL_ERROR` | 500 | Unhandled exception |

### Exception hierarchy

```python
class ScannerError(Exception): pass
class UpstreamError(ScannerError):
    error_code: str
class PartialUniverseError(ScannerError):
    failed_count: int
    universe_size: int
    partial_results: list[Candidate]
class MissingEarningsDataError(ScannerError): pass
class InvalidStopGeometryError(ScannerError): pass
class RiskTooWideError(ScannerError): pass
class SymbolNotFoundError(ScannerError): pass
```

### FastAPI exception handlers

```python
@app.exception_handler(ScannerError)
async def scanner_error_handler(request, exc: ScannerError) -> JSONResponse:
    # maps exception type to HTTP status + error_code

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc) -> JSONResponse:
    # returns 422 with VALIDATION_ERROR

@app.exception_handler(Exception)
async def generic_error_handler(request, exc) -> JSONResponse:
    # returns 500 with INTERNAL_ERROR, logs full traceback
```

### Ticker-level failure isolation

Individual ticker failures (network errors, 404, malformed bars) are caught inside `process_ticker()`, logged with ticker symbol and error details, and returned as `None`. The gather loop filters out `None` values. Only when the `None` count exceeds 20% of universe size does `PartialUniverseError` get raised.


---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: No Look-Ahead

*For any* ticker bar series and any `as_of` date, mutating, adding, or removing any bar where `bar_date > as_of` must not change the output of any indicator, filter, score, pattern, or final ranking computation.

This is the most critical correctness property of the system. Every component that touches bar data must enforce this invariant. A no-look-ahead test inserts a synthetic "future bar" with `bar_date = as_of + 1` with extreme values (e.g. close = 999999) and asserts that all outputs remain identical to the baseline run.

**Validates: Requirements 8.13, 20.4, 21.2**

---

### Property 2: Composite Score Bounds

*For any* valid `IndicatorSet` and `PatternResult`, the composite score computed by `ScoreEngine` must be in the closed interval `[0, 100]`, and each subscore must lie within its defined sub-range: `volume_subscore ∈ [0, 40]`, `structure_subscore ∈ [0, 30]`, `pattern_subscore ∈ [0, 20]`, `rs_subscore ∈ [0, 10]`.

**Validates: Requirements 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8**

---

### Property 3: Final Score Bounds and Modifier Order

*For any* candidate with a valid composite score, the final score after all modifiers (extension penalty, regime multiplier) must satisfy: `final_score ≥ 0`. Additionally, the regime multiplier (×0.65) is always applied *after* the extension penalty (−20), not before. For any candidate with `regime_ok=False` and `extension_severity ≥ 2`, `final_score = (composite_derived_final − 20) × 0.65`.

**Validates: Requirements 15.3, 16.1, 16.3**

---

### Property 4: Pattern Confidence Bounds

*For any* bar history, the confidence score for every pattern detector (VCP, Flat Base, Darvas Box, Tight Flag) must be in `[0.0, 1.0]`. The `clamp01` function must be applied as the outermost operation of every confidence formula.

**Validates: Requirements 11.4, 11.7, 11.10, 11.13**

---

### Property 5: Pattern Priority Selection

*For any* set of detected patterns where multiple patterns have confidence ≥ 0.4, the selected pattern must follow the priority order VCP > Darvas Box > Flat Base > Tight Flag. That is, if VCP has confidence ≥ 0.4, it is always selected regardless of other patterns' confidences.

**Validates: Requirements 11.2**

---

### Property 6: Hard Filter Monotonicity

*For any* ticker that fails any one of filters H1–H4, the ticker must exit the pipeline with `signal=AVOID` and the failing rule recorded. No ticker with a failing H1–H4 filter may appear in the final results with any signal other than AVOID.

**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.7**

---

### Property 7: Stage 2 Gate Completeness

*For any* `IndicatorSet` where at least one of the five Stage 2 conditions is false, `classify_stage2` must return `is_stage2=False` and the ticker must not receive a composite score, pattern subscore, strategy evaluation, or appear in scan results.

**Validates: Requirements 10.1, 10.2**

---

### Property 8: Sector Concentration Cap

*For any* ranked candidate list and any `max_per_sector` value N, after applying the sector concentration cap the output list must contain at most N candidates from each GICS sector. When two candidates from the same sector compete for the last slot, the one with the higher `final_score` is retained.

**Validates: Requirements 17.1, 17.2**

---

### Property 9: Portfolio Cap Invariant

*For any* list of candidates returned by the scanner, the sum of `position_size_hint_pct_account` across all returned candidates must be ≤ 12%. If the raw sum exceeds 12%, all hints are scaled down proportionally such that the total equals exactly 12%.

**Validates: Requirements 17.3, 17.4**

---

### Property 10: Entry Zone and Stop Geometry

*For any* valid `PatternResult`, the computed entry zone and stop must satisfy all of the following simultaneously:
- `entry_lower = pivot × 1.001`
- `entry_upper = pivot × 1.02`
- `entry_midpoint = (entry_lower + entry_upper) / 2`
- `stop < entry_midpoint × 0.99` (otherwise candidate is rejected with `INVALID_STOP_GEOMETRY`)
- `risk_pct = (entry_midpoint − stop) / entry_midpoint ≤ 0.07` (otherwise rejected with `RISK_TOO_WIDE`)

**Validates: Requirements 18.1, 18.2, 18.3, 18.4, 18.5, 18.6**

---

### Property 11: Scan Persistence Round-Trip

*For any* completed scan, storing it in `ScanStore` and retrieving it by `scan_id` must return a JSON-identical result. No field may be lost, truncated, or mutated by the serialization round-trip.

**Validates: Requirements 2.8, 3.3, 3.4**

---

### Property 12: Idempotency Within 60-Second Window

*For any* `request_id`, if the same `request_id` is submitted a second time within 60 seconds of the first, the system must return the identical `ScanResult` (same `scan_id`, same `results`) without executing the pipeline again. The number of Massive API calls must not increase on the duplicate request.

**Validates: Requirements 3.1**

---

### Property 13: Deterministic Scan Reproduction

*For any* `(as_of, config_hash, universe_snapshot)` triple, running the scanner twice with the same inputs must produce byte-identical `results` arrays (same scores, same ordering, same candidates). No wall-clock time or random number generation may influence any scoring or ranking computation.

**Validates: Requirements 20.1, 20.2, 20.3, 21.4**

---

### Property 14: Regime Multiplier Correctness

*For any* candidate with `regime_ok=False`, the `final_score` after the regime overlay must equal the pre-overlay score multiplied by exactly 0.65. For any candidate with `regime_ok=True`, the `final_score` must be unchanged by the regime step.

**Validates: Requirements 15.3**

---

### Property 15: Confluence Gate Enforcement

*For any* ticker where fewer than 2 of the 3 strategy entry triggers (Minervini, Stine, Elder) fire, the ticker must not appear in `ScanResult.results` regardless of its composite score, stage classification, or pattern quality.

**Validates: Requirements 13.1, 13.9**

---

### Property 16: Extension Severity and Chasing Demotion

*For any* ticker where `chasing=True` (close > pivot by > 5%), the signal must be demoted to `WATCH` regardless of composite score. *For any* ticker where `extension_severity ≥ 2`, the final score must be reduced by exactly 20 points before the regime multiplier is applied.

**Validates: Requirements 14.2, 14.3**

---

### Property 17: RMV15 and RS Rank Bounds

*For any* bar series with sufficient history, `RMV15` must be in `[0, 100]` (0 = tightest in 60 bars, 100 = widest) and `RS rank` must be in `[0, 100]`. Both are percentile values and must never be negative or exceed 100.

**Validates: Requirements 8.9, 8.10**

---

### Property 18: Default Screening Filter Identity

*For any* list of candidates, invoking the default `screening_filter(candidates, config)` must return a list equal to the input — same length, same order, same values. The default filter must be a pure identity function.

**Validates: Requirements 22.2**

---

### Property 19: Error Response Completeness

*For any* non-2xx HTTP response from the system, the response body must contain all five required fields: `error_code`, `message`, `request_id`, `partial_results_available`, and `details`. No error response may omit any of these fields.

**Validates: Requirements 1.2**

---

### Property 20: Weekly Resampling Correctness

*For any* sequence of daily bars spanning one or more ISO weeks, the weekly resampled bars must satisfy: `weekly.open = first daily open of that ISO week`, `weekly.high = max of all daily highs in that week`, `weekly.low = min of all daily lows in that week`, `weekly.close = last daily close of that week`, `weekly.volume = sum of all daily volumes in that week`. No daily bar from a different ISO week may contribute to a weekly bar's values.

**Validates: Requirements 7.3**


---

## Testing Strategy

### Dual Testing Approach

The system uses two complementary test types:

- **Unit/example tests** — verify specific behaviors with concrete inputs, cover error paths, integration wiring, and edge cases.
- **Property-based tests** — verify universal invariants across hundreds of randomly-generated inputs, catching edge cases that example tests miss.

PBT is appropriate here because most pipeline components are pure functions (indicators, filters, scores, risk math) with large input spaces where input variation genuinely reveals bugs.

### Property-Based Testing Library

Use **Hypothesis** (Python) for all property-based tests. Each property test must run a minimum of **100 iterations** (`@settings(max_examples=100)`).

Tag format for each property test:
```python
# Feature: technical-stock-analyzer, Property N: <property_text>
```

### Property Test Implementations

Each of the 20 correctness properties above maps to a single Hypothesis test:

| Property | Test function | Hypothesis strategy |
|---|---|---|
| P1: No Look-Ahead | `test_no_lookahead_any_component` | `st.lists(bar_strategy())`, mutate future bar |
| P2: Composite Score Bounds | `test_composite_score_in_bounds` | `indicator_set_strategy()` |
| P3: Final Score Modifier Order | `test_final_score_modifier_order` | `st.floats(0,100)`, `st.booleans()` |
| P4: Pattern Confidence Bounds | `test_pattern_confidence_in_0_1` | `st.lists(bar_strategy(), min_size=30)` |
| P5: Pattern Priority Selection | `test_pattern_priority_order` | `st.lists(pattern_result_strategy(), min_size=2)` |
| P6: Hard Filter Monotonicity | `test_hard_filter_avoid_propagation` | `indicator_set_strategy()` |
| P7: Stage 2 Gate | `test_stage2_gate_completeness` | `indicator_set_with_failing_condition_strategy()` |
| P8: Sector Concentration Cap | `test_sector_cap_invariant` | `st.lists(candidate_strategy())`, `st.integers(1,5)` |
| P9: Portfolio Cap Invariant | `test_portfolio_cap_sum_leq_12pct` | `st.lists(candidate_strategy(), min_size=1)` |
| P10: Entry/Stop Geometry | `test_entry_stop_geometry` | `pattern_result_strategy()`, `indicator_set_strategy()` |
| P11: Scan Persistence Round-Trip | `test_scan_persistence_round_trip` | `scan_result_strategy()` |
| P12: Idempotency 60s Window | `test_request_id_idempotency` | `st.text()` (as request_id) |
| P13: Deterministic Reproduction | `test_scan_determinism` | Fixed `as_of`, `config_hash`, randomized universe |
| P14: Regime Multiplier | `test_regime_multiplier_correctness` | `st.floats(0,100)`, `st.booleans()` |
| P15: Confluence Gate | `test_confluence_gate_enforcement` | `st.booleans()` × 3 (strategy triggers) |
| P16: Extension/Chasing Demotion | `test_extension_severity_and_demotion` | `indicator_set_strategy()`, `pattern_result_strategy()` |
| P17: RMV15 and RS Rank Bounds | `test_rmv15_rs_rank_bounds` | `st.lists(bar_strategy(), min_size=80)` |
| P18: Default Screening Identity | `test_default_screening_filter_identity` | `st.lists(candidate_strategy())` |
| P19: Error Response Completeness | `test_error_response_has_all_fields` | `st.sampled_from(all_error_triggers)` |
| P20: Weekly Resampling | `test_weekly_resampling_correctness` | `st.lists(bar_strategy(), min_size=5)` |

### Unit/Example Tests

- `test_health_endpoint` — smoke test GET /health returns 200 and correct shape.
- `test_spy_fetch_failure_aborts_scan` — mocked SPY failure returns error.
- `test_request_defaults` — each optional field defaults to spec value when omitted.
- `test_scan_not_found_returns_404` — unknown scan_id returns 404 with SCAN_NOT_FOUND.
- `test_symbol_not_found_returns_404` — unknown symbol returns 404 with SYMBOL_NOT_FOUND.
- `test_partial_failure_threshold` — exactly 20% failure: no 502; 21% failure: 502 with partial_results_available=true.
- `test_missing_earnings_data_fails_scan` — both H5 sources unavailable: error MISSING_EARNINGS_DATA.
- `test_elder_impulse_colors` — all three combinations (both rising=GREEN, both falling=RED, mixed=BLUE).
- `test_stage2_all_conditions_required` — each of the 5 conditions individually toggled false produces is_stage2=False.
- `test_risk_too_wide_rejected` — risk_pct > 7% produces RISK_TOO_WIDE rejection.
- `test_invalid_stop_geometry_rejected` — stop ≥ entry_midpoint × 0.99 produces INVALID_STOP_GEOMETRY.
- `test_ticker_debug_contains_all_fields` — GET /ticker response contains every required intermediate signal field.
- `test_config_hash_recorded` — every scan result contains a non-empty config_hash matching SHA-256 of config.

### Frontend Tests

- Example-based tests using React Testing Library:
  - `ScanForm` renders all input fields and the Run Scan button.
  - Loading spinner appears while scan is in-flight.
  - Flashbar shows error code and message on API error.
  - ResultsTable renders correct number of rows matching `candidates_returned`.
  - TickerDrillDown panel appears on symbol click and contains filter/stage/score sections.

### Test file layout

```
tests/
├── unit/
│   ├── test_indicator_engine.py
│   ├── test_filter_engine.py
│   ├── test_pattern_detector.py
│   ├── test_score_engine.py
│   ├── test_confluence_evaluator.py
│   ├── test_regime_analyzer.py
│   ├── test_risk_calculator.py
│   └── test_universe_builder.py
├── property/
│   ├── test_no_lookahead.py
│   ├── test_score_bounds.py
│   ├── test_filter_monotonicity.py
│   ├── test_pattern_properties.py
│   ├── test_risk_geometry.py
│   ├── test_persistence_roundtrip.py
│   ├── test_determinism.py
│   ├── test_weekly_resampling.py
│   └── test_output_invariants.py
├── integration/
│   ├── test_api_endpoints.py
│   └── test_pipeline_e2e.py
└── conftest.py       # shared Hypothesis strategies and fixtures
```

### Hypothesis Strategies (conftest.py)

```python
@st.composite
def bar_strategy(draw, ticker="TEST"):
    close = draw(st.floats(1.0, 1000.0, allow_nan=False))
    return Bar(
        ticker=ticker,
        date=draw(st.dates(min_value=date(2020,1,1), max_value=date(2024,12,31))),
        open=close * draw(st.floats(0.95, 1.05)),
        high=close * draw(st.floats(1.0, 1.10)),
        low=close * draw(st.floats(0.90, 1.0)),
        close=close,
        volume=draw(st.integers(100_000, 50_000_000))
    )

@st.composite
def indicator_set_strategy(draw):
    close = draw(st.floats(10.0, 500.0))
    sma200 = close * draw(st.floats(0.5, 1.5))
    # ... build a complete IndicatorSet with consistent values
```

---

## Technology Stack

| Layer | Technology | Version |
|---|---|---|
| Backend language | Python | 3.11+ |
| Web framework | FastAPI | 0.111+ |
| ASGI server | Uvicorn | 0.29+ |
| Data validation | Pydantic v2 | 2.7+ |
| Numerical computing | pandas, numpy | 2.x, 1.26+ |
| HTTP client | httpx (async) | 0.27+ |
| Database | SQLite via aiosqlite | 0.20+ |
| Testing (unit) | pytest | 8.x |
| Testing (PBT) | Hypothesis | 6.x |
| Frontend framework | React | 18.x |
| Frontend build | Vite | 5.x |
| UI component library | @cloudscape-design/components | 3.x |
| Frontend HTTP | Fetch API (native) | — |
| Code formatting | ruff, black | latest |
| Type checking | mypy | 1.x |

