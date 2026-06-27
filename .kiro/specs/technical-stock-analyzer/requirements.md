# Requirements Document

## Introduction

The Technical Stock Analyzer is a full-stack application that scans US equities using technical analysis rules and returns a ranked list of the most bullish tickers expected to perform well over the next 30 trading days. The backend is built with FastAPI (Python) and communicates with the Massive REST API (formerly Polygon.io) for market data. The frontend is built with React and the CloudScape (AWS) design system for a professional, lightweight UI. The system applies a multi-stage pipeline: universe construction, indicator computation, hard filters, Stage 2 classification, pattern detection, composite scoring, strategy confluence, extension guardrails, market regime overlay, and final ranking — then returns structured JSON results with entry zones, stops, targets, and a thesis string per candidate.

---

## Glossary

- **System**: The Technical Stock Analyzer application as a whole.
- **Scanner**: The backend pipeline component that processes tickers and produces ranked candidates.
- **API_Client**: The component responsible for all outbound calls to the Massive REST API.
- **Universe_Builder**: The component that constructs the filtered list of eligible US equities.
- **Indicator_Engine**: The component that computes all technical indicators from bar data.
- **Filter_Engine**: The component that applies hard filters and Stage 2 classification.
- **Pattern_Detector**: The component that detects chart patterns and computes confidence scores.
- **Score_Engine**: The component that computes the composite score and final ranking score.
- **Confluence_Evaluator**: The component that evaluates Minervini, Stine, and Elder strategy confluence.
- **Regime_Analyzer**: The component that determines the SPY market regime.
- **Risk_Calculator**: The component that computes entry zones, stops, targets, and position sizes.
- **Cache**: The local storage layer for bar data, universe snapshots, and scan results.
- **Frontend**: The React + CloudScape web application.
- **Trading day**: A US market session (NYSE/Nasdaq open day). Weekends and holidays do not count.
- **as_of**: A single trading date in US Eastern Time. All bar data used must satisfy bar_date ≤ as_of.
- **bar**: One OHLCV record for a single trading day, adjusted for splits and dividends.
- **Stage 2**: An institutional uptrend classification requiring all five structural conditions to be true simultaneously.
- **Massive API**: The REST data provider at https://api.massive.com, authenticated via POLYGON_TOKEN.
- **scan_id**: A UUID assigned to each scan result for later retrieval.
- **request_id**: A client-supplied idempotency key for deduplication within 60 seconds.
- **config_hash**: A SHA-256 hash of the active configuration object used to ensure deterministic replays.
- **RVOL**: Relative volume — today's volume divided by the 20-day average volume.
- **RMV15**: Rolling 15-bar standard deviation of log returns, percentile-ranked against the ticker's own prior 60 bars.
- **ATR**: Average True Range using Wilder's method over 14 bars.
- **RS rank**: Percentile of a stock's 63-day return vs SPY's 63-day return, computed across the post-liquidity-filter universe.
- **VCP**: Volatility Contraction Pattern — a series of successively tighter price contractions before a breakout.
- **Flat Base**: A sideways consolidation pattern with ≤ 15% range over 20–120 bars.
- **Darvas Box**: A box-shaped consolidation preceded by an 8%+ advance.
- **Tight Flag**: A short consolidation after a sharp flagpole advance.
- **clamp01(x)**: Mathematical function — max(0, min(1, x)).
- **Sector**: The GICS sector classification of a ticker.
- **position_size_hint_pct_account**: Suggested position size as a percentage of total account capital.

---

## Requirements

### Requirement 1: Service Health and API Contract

**User Story:** As a system operator, I want a health check endpoint and standardized error responses, so that I can monitor system availability and handle errors consistently.

#### Acceptance Criteria

1. THE System SHALL expose a `GET /health` endpoint that returns `{"status": "ok", "as_of": "<latest_closed_trading_day>"}` with HTTP 200.
2. WHEN any non-2xx response is returned, THE System SHALL include fields `error_code`, `message`, `request_id`, `partial_results_available`, and `details` in the response body.
3. WHEN individual ticker fetches fail during a scan, THE Scanner SHALL drop the failing ticker, log the failure, and continue processing the remaining universe.
4. IF more than 20% of the universe fails to fetch during a scan, THEN THE System SHALL return HTTP 502 with `partial_results_available: true` and include the results processed so far.
5. IF the SPY market regime data fetch fails, THEN THE Scanner SHALL abort the scan and return an error, because the scan is not valid without regime data.

---

### Requirement 2: POST /scan Endpoint

**User Story:** As a trader, I want to trigger a full universe scan via a POST request, so that I can receive a ranked list of the most bullish tickers for the next 30 trading days.

#### Acceptance Criteria

1. THE System SHALL expose a `POST /scan` endpoint that accepts an optional JSON body with fields: `as_of`, `top_n`, `min_score`, `max_per_sector`, `exclude`, `request_id`, `mode`, and `dry_run`.
2. WHEN `as_of` is omitted, THE Scanner SHALL default to the latest closed trading day in US Eastern Time.
3. WHEN `top_n` is omitted, THE Scanner SHALL default to 20.
4. WHEN `min_score` is omitted, THE Scanner SHALL default to 65.
5. WHEN `max_per_sector` is omitted, THE Scanner SHALL default to 3.
6. WHEN `mode` is omitted, THE Scanner SHALL default to `"live"`.
7. WHEN `dry_run` is omitted, THE Scanner SHALL default to `false`.
8. THE System SHALL assign a UUID `scan_id` to every scan result and persist the full result JSON for later retrieval.
9. WHEN the scan completes with a warm cache, THE System SHALL return the response within 60 seconds for a 500-ticker universe.
10. WHEN the scan runs with a cold cache, THE System SHALL return the response within 120 seconds for a 500-ticker universe.

---

### Requirement 3: Idempotency and Scan Retrieval

**User Story:** As a trader, I want duplicate scan requests to return cached results and prior scans to be retrievable by ID, so that I avoid redundant computation and can review historical scans.

#### Acceptance Criteria

1. WHEN a `POST /scan` request arrives with a `request_id` that matches a prior request within 60 seconds, THE System SHALL return the cached result without running a new scan.
2. WHEN a `POST /scan` request arrives with a `request_id` that has not been seen, or was seen more than 60 seconds ago, THE Scanner SHALL execute a new scan.
3. THE System SHALL expose a `GET /scan/{scan_id}` endpoint that retrieves a previously persisted scan result by its UUID.
4. WHEN a `GET /scan/{scan_id}` request is made with a valid `scan_id`, THE System SHALL return the complete scan result JSON unchanged.
5. IF a `GET /scan/{scan_id}` request references a `scan_id` that does not exist, THEN THE System SHALL return HTTP 404 with a structured error response.

---

### Requirement 4: Single-Ticker Debug Endpoint

**User Story:** As a developer, I want to inspect every intermediate signal for a single ticker, so that I can debug pipeline behavior and verify rule logic.

#### Acceptance Criteria

1. THE System SHALL expose a `GET /ticker/{symbol}?as_of=YYYY-MM-DD` endpoint that runs the full pipeline for one symbol.
2. WHEN a single-ticker request is processed, THE System SHALL return all intermediate signals including: each hard filter result (pass/fail), stage classification result, every score component (volume subscore, structure subscore, pattern subscore, RS subscore), each strategy trigger result (Minervini pass count, Stine pass/fail, Elder impulse color), and all extension flags.
3. WHEN `as_of` is omitted from a single-ticker request, THE System SHALL default to the latest closed trading day in US Eastern Time.
4. IF the requested symbol is not found in the Massive API, THEN THE System SHALL return HTTP 404 with error_code `SYMBOL_NOT_FOUND`.

---

### Requirement 5: Massive API Integration and Rate Limiting

**User Story:** As a system operator, I want the application to communicate reliably with the Massive REST API while respecting rate limits, so that data is fetched without errors or bans.

#### Acceptance Criteria

1. THE API_Client SHALL read the Massive API key exclusively from the `POLYGON_TOKEN` environment variable and pass it as `Authorization: Bearer <token>` on every request.
2. THE API_Client SHALL apply a 10-second timeout to every outbound Massive API request.
3. WHEN a Massive API request fails with a transient error, THE API_Client SHALL retry up to 3 times with exponential backoff intervals of 1 second, 2 seconds, and 4 seconds.
4. WHEN the Massive API returns HTTP 429, THE API_Client SHALL respect the rate limit by waiting the backoff interval before retrying.
5. THE API_Client SHALL cap concurrent in-flight Massive API requests at 5 on paid plans and 1 on free tier, with the plan tier configurable via application config.
6. IF all 3 retries are exhausted for a Massive API request, THEN THE API_Client SHALL log the failure and propagate an error to the calling pipeline stage.

---

### Requirement 6: Universe Construction

**User Story:** As a trader, I want the scanner to operate on a filtered universe of liquid, actively traded US common stocks, so that results are based on investable securities only.

#### Acceptance Criteria

1. THE Universe_Builder SHALL fetch active US common stocks from the Massive API endpoint `GET /v3/reference/tickers?market=stocks&type=CS&active=true` and paginate through all results via `next_url`.
2. THE Universe_Builder SHALL filter tickers to only those whose primary exchange is one of: XNYS, XNAS, ARCX, or BATS.
3. THE Universe_Builder SHALL apply a liquidity gate: last close must be greater than or equal to $10 AND the 20-day average dollar volume must be greater than or equal to $20 million.
4. THE Universe_Builder SHALL apply an IPO-age filter: the ticker must have at least 150 trading days of history before `as_of`.
5. THE Universe_Builder SHALL exclude any ticker whose latest snapshot reports a halted state, an LULD pause, or that appears on the day's Reg SHO threshold list.
6. IF the halt or Reg SHO data source is unavailable, THEN THE Universe_Builder SHALL log the unavailability and continue universe construction without the halt filter.
7. THE Universe_Builder SHALL cache the qualifying universe daily and reuse the cached snapshot for subsequent scans on the same `as_of` date.
8. WHEN `mode` is `"backtest"`, THE Universe_Builder SHALL reconstruct the universe as it existed at `as_of`, using only tickers and liquidity data available at that historical date, to prevent survivorship bias.

---

### Requirement 7: Bar Data Fetching and Weekly Resampling

**User Story:** As a developer, I want the system to fetch sufficient daily bar history per ticker and resample it to weekly bars locally, so that all indicators can be computed accurately.

#### Acceptance Criteria

1. THE API_Client SHALL fetch daily OHLCV bars for each ticker using `GET /v2/aggs/ticker/{ticker}/range/1/day/{from}/{to}?adjusted=true&sort=asc&limit=50000`, where `from` is `as_of` minus 430 calendar days and `to` is `as_of`.
2. THE API_Client SHALL fetch SPY daily bars covering at least 1 year of history per scan for market regime computation.
3. THE Indicator_Engine SHALL resample daily bars to weekly bars locally using these rules: `open` = first daily open of the ISO week, `high` = maximum daily high of the week, `low` = minimum daily low of the week, `close` = last daily close of the week, `volume` = sum of all daily volumes in the week.
4. WHILE the current ISO week is partially complete, THE Indicator_Engine SHALL include the partial week only if at least one trading session has closed; otherwise THE Indicator_Engine SHALL use the prior completed week as the latest weekly bar.
5. THE Cache SHALL store daily bars keyed by `(ticker, date)` and reuse cached bars on subsequent runs by fetching only the delta since the last cached date.
6. THE Cache SHALL treat bars for dates before the most recent close as immutable and cache them indefinitely, subject to manual flush for corporate-action re-adjustments.
7. THE Cache SHALL expire bars for the current trading session at midnight US Eastern Time.
8. WHEN `mode` is `"backtest"`, THE API_Client SHALL use only bar data with `bar_date ≤ as_of` and SHALL NOT reference any data adjusted by post-as_of corporate actions.

---

### Requirement 8: Indicator Computation

**User Story:** As a trader, I want the system to compute all required technical indicators from bar data, so that filters, scoring, and strategy rules have accurate inputs.

#### Acceptance Criteria

1. THE Indicator_Engine SHALL compute Simple Moving Averages (SMA) for windows of 10, 20, 50, 150, and 200 trading days on daily bars for each ticker.
2. THE Indicator_Engine SHALL compute a 21-day Exponential Moving Average (EMA) on SPY daily bars for market regime determination.
3. THE Indicator_Engine SHALL compute a 13-week EMA on each ticker's weekly bars for Elder Impulse strategy evaluation.
4. THE Indicator_Engine SHALL compute weekly MACD with parameters 12/26/9 on weekly bars and store the full histogram series for each ticker.
5. THE Indicator_Engine SHALL compute the 20-day rolling average volume for each ticker on daily bars.
6. THE Indicator_Engine SHALL compute RVOL as today's volume divided by the 20-day average volume.
7. THE Indicator_Engine SHALL compute the 52-week high and 52-week low as rolling maximums and minimums over 252 trading days.
8. THE Indicator_Engine SHALL compute the RS line as the ratio of the ticker's close to SPY's close on the same date.
9. THE Indicator_Engine SHALL compute RS rank as the percentile of the ticker's 63-day return versus SPY's 63-day return, computed across the full post-liquidity-filter universe at `as_of`. RS rank SHALL range from 0 to 100.
10. THE Indicator_Engine SHALL compute RMV15 as the rolling 15-bar standard deviation of daily log returns, percentile-ranked against the same ticker's own prior 60 bars of standard deviation values, where 0 = tightest in 60 bars and 100 = widest.
11. THE Indicator_Engine SHALL compute ATR(14) using Wilder's method on daily bars.
12. THE Indicator_Engine SHALL compute MA slope as `(MA_today − MA_21_bars_ago) / MA_21_bars_ago` for each SMA series.
13. THE Indicator_Engine SHALL use only bar data with `bar_date ≤ as_of` for every indicator computation, with no look-ahead into future bars.

---

### Requirement 9: Hard Filters

**User Story:** As a trader, I want every ticker to pass a set of mandatory hard filters before further analysis, so that only technically sound candidates are considered.

#### Acceptance Criteria

1. THE Filter_Engine SHALL apply hard filter H1: the ticker's close must be strictly greater than its 200-day SMA.
2. THE Filter_Engine SHALL apply hard filter H2: the ticker's close must be at least 50% above its 52-week low.
3. THE Filter_Engine SHALL apply hard filter H3: the ticker's close must be no more than 35% below its 52-week high.
4. THE Filter_Engine SHALL apply hard filter H4: no daily close in the last 5 trading sessions may be below the 50-day SMA, excluding ex-dividend gap-downs where the gap is less than or equal to the dividend amount.
5. THE Filter_Engine SHALL apply hard filter H5: the ticker must have no earnings announcement within the next 10 trading days from `as_of`, sourced from Massive 8-K filings and financials calendar.
6. IF both the Massive 8-K filings and financials calendar data are unavailable for H5, THEN THE Filter_Engine SHALL fail the scan with error_code `MISSING_EARNINGS_DATA` rather than silently skipping the filter.
7. WHEN any of filters H1 through H4 fails for a ticker, THE Filter_Engine SHALL set `signal=AVOID` for that ticker, record the specific failing rule, and exit the pipeline for that ticker without further processing.
8. THE Filter_Engine SHALL process hard filters in parallel across tickers, with concurrency capped at 5 simultaneous ticker pipelines.

---

### Requirement 10: Stage 2 Classification

**User Story:** As a trader, I want only stocks in an institutional uptrend (Stage 2) to proceed through the pipeline, so that candidates are in confirmed uptrends with strong structural support.

#### Acceptance Criteria

1. THE Filter_Engine SHALL classify a ticker as Stage 2 only when ALL five conditions are simultaneously true: (a) close > SMA50 > SMA200, (b) SMA50 slope > +0.3%, (c) SMA200 slope ≥ 0%, (d) close ≥ 1.30 × 52-week low, (e) close ≥ 0.75 × 52-week high.
2. WHEN a ticker does not meet all five Stage 2 conditions, THE Filter_Engine SHALL exit the pipeline for that ticker without further scoring or pattern detection.
3. THE Filter_Engine SHALL record the Stage 2 classification result, including which specific conditions passed and failed, in the ticker's intermediate signal output.

---

### Requirement 11: Pattern Detection

**User Story:** As a trader, I want the system to detect high-confidence chart patterns and assign confidence scores, so that pattern quality contributes accurately to the overall score.

#### Acceptance Criteria

1. THE Pattern_Detector SHALL attempt to detect four patterns for each ticker that passes Stage 2: VCP, Flat Base, Darvas Box, and Tight Flag.
2. WHEN multiple patterns are detected with confidence ≥ 0.4, THE Pattern_Detector SHALL select the highest-confidence pattern using priority order: VCP > Darvas Box > Flat Base > Tight Flag.
3. THE Pattern_Detector SHALL detect a VCP pattern when: at least 30 bars of history exist, up to 3 contractions are present each at least 10% deep, and each contraction is at most 50% the depth of the prior contraction.
4. THE Pattern_Detector SHALL compute VCP confidence as: `clamp01(0.40 × (contractions / 3) + 0.30 × volume_decline_quality + 0.30 × recency_factor)`, where `volume_decline_quality = clamp01(1 − avg_vol_last_contraction / avg_vol_first_contraction)` and `recency_factor = clamp01(1 − bars_since_last_contraction / 30)`.
5. THE Pattern_Detector SHALL confirm a VCP when: close > pivot AND today's volume ≥ 2.0 × 20-day average volume.
6. THE Pattern_Detector SHALL detect a Flat Base when: the base spans 20–120 bars, the high-low range is ≤ 15% of the midpoint, and volume in the second half of the base is lower than in the first half.
7. THE Pattern_Detector SHALL compute Flat Base confidence as: `clamp01(0.50 × tightness + 0.30 × volume_dryup + 0.20 × duration_factor)`, where `tightness = 1 − (range_pct / 0.15)`, `volume_dryup = clamp01(1 − avg_vol_second_half / avg_vol_first_half)`, and `duration_factor = min(bars_in_base, 60) / 60`.
8. THE Pattern_Detector SHALL confirm a Flat Base when: close > base_top AND today's volume ≥ 1.5 × 20-day average volume.
9. THE Pattern_Detector SHALL detect a Darvas Box when: a prior advance of at least 8% led into the box, the box spans 3–40 bars, and the box depth is 1–15%.
10. THE Pattern_Detector SHALL compute Darvas Box confidence as: `clamp01(0.50 × (1 − depth / 0.15) + 0.50 × box_avg_vol_decline)`.
11. THE Pattern_Detector SHALL confirm a Darvas Box when: close > box_top AND today's volume ≥ 1.5 × box average volume.
12. THE Pattern_Detector SHALL detect a Tight Flag when: a flagpole of at least 8% occurred within the last 15 bars, the flag retraces ≤ 50% of the pole, and the flag body spans ≤ 20 bars.
13. THE Pattern_Detector SHALL compute Tight Flag confidence as: `clamp01(0.40 × pole_strength + 0.30 × (1 − retrace_pct / 0.50) + 0.30 × (1 − flag_bars / 20))`, where `pole_strength = min(pole_pct, 0.25) / 0.25`.
14. THE Pattern_Detector SHALL confirm a Tight Flag when: close > flag_high AND today's volume ≥ 1.5 × 20-day average volume.
15. IF no pattern reaches confidence ≥ 0.4, THEN THE Score_Engine SHALL cap the pattern subscore at 5 and continue the pipeline.

---

### Requirement 12: Composite Score Computation

**User Story:** As a trader, I want a composite score from 0 to 100 that reflects volume quality, price structure, pattern quality, and relative strength, so that candidates are ranked by their overall technical merit.

#### Acceptance Criteria

1. THE Score_Engine SHALL compute the composite score as: `0.40 × volume_subscore + 0.30 × structure_subscore + 0.20 × pattern_subscore + 0.10 × rs_subscore`.
2. THE Score_Engine SHALL compute the volume subscore (0–40) as the sum of: volume trend (0–15), breakout volume (0–15), and base dry-up (0–10).
3. THE Score_Engine SHALL compute volume trend as: `clamp01(avg_vol[-10:] / avg_vol[-20:-10] − 1) × 15`.
4. THE Score_Engine SHALL compute breakout volume as: `(today_vol / vol_avg_20)` scaled linearly up to 2.0× = 15, capped at 15.
5. THE Score_Engine SHALL compute base dry-up as: `clamp01(1 − avg_vol_second_half / avg_vol_first_half) × 10` over the last ~40 base bars.
6. THE Score_Engine SHALL compute the structure subscore (0–30) by awarding: 10 points if close > SMA200, 8 points if close > SMA20 > SMA50 > SMA200, up to 7 bonus points for rising moving averages (2 each for rising SMA20/SMA50/SMA200, 1 for rising SMA10), and 5/3/1 points if close is within 5%/10%/15% of SMA20 respectively.
7. THE Score_Engine SHALL compute the pattern subscore (0–20) by awarding: 12 points if the pattern is confirmed, `confidence × 5` points (0–5), and 3 additional points if confidence ≥ 0.5.
8. THE Score_Engine SHALL compute the RS subscore (0–10) by awarding: 10 points if RS rank ≥ 80, 7 points if RS rank ≥ 70, 4 points if RS rank ≥ 50, and 0 points otherwise.
9. THE Score_Engine SHALL map the composite score to a signal: `score ≥ 70` → `BUY`, `score ≥ 50` → `WATCH`, else → `AVOID`.
10. THE Score_Engine SHALL load all scoring weights and thresholds from a configuration object, with no magic numbers hardcoded in business logic.

---

### Requirement 13: Strategy Confluence Evaluation

**User Story:** As a trader, I want candidates to satisfy at least 2 of 3 institutional trading strategies, so that only high-conviction setups with multiple confirming signals are returned.

#### Acceptance Criteria

1. THE Confluence_Evaluator SHALL require each candidate to satisfy the entry trigger of at least 2 of the following 3 strategies: Minervini Trend Template, Stine 30-Week Superstock, and Elder Weekly Impulse.
2. THE Confluence_Evaluator SHALL evaluate the Minervini Trend Template by checking 10 conditions: (1) close > SMA150, (2) close > SMA200, (3) SMA150 > SMA200, (4) SMA200 rising over last 21 bars, (5) SMA50 > SMA150 AND SMA50 > SMA200, (6) close > SMA50, (7) close ≥ 1.30 × 52-week low, (8) close ≥ 0.75 × 52-week high, (9) RS rank ≥ 70, (10) EPS growth positive (treated as pass when earnings data is unavailable and H5 ran clean).
3. THE Confluence_Evaluator SHALL trigger the Minervini entry when: pass_count ≥ 6 AND the ticker is Stage 2 AND `pct_from_pivot ≤ 5%` AND composite score ≥ 60.
4. THE Confluence_Evaluator SHALL evaluate the Stine 30-Week Superstock by checking: (1) close > SMA150, (2) SMA150 rising over last 20 bars, (3) `(high_52w − close) / high_52w ≤ 25%`.
5. THE Confluence_Evaluator SHALL trigger the Stine entry when all three Stine conditions are true simultaneously.
6. THE Confluence_Evaluator SHALL evaluate the Elder Weekly Impulse using weekly bars: the weekly EMA13 is rising (today > yesterday) AND the weekly MACD histogram is rising versus the prior week.
7. THE Confluence_Evaluator SHALL classify the Elder Weekly Impulse as GREEN when both EMA13 and MACD histogram are rising, RED when both are falling, and BLUE when mixed.
8. THE Confluence_Evaluator SHALL trigger the Elder entry when: the impulse just flipped to GREEN (prior week was not GREEN, current week is GREEN) AND daily close > weekly EMA13 AND daily impulse is not RED.
9. WHEN a ticker satisfies fewer than 2 strategy entry triggers, THE Confluence_Evaluator SHALL exit the pipeline for that ticker.

---

### Requirement 14: Extension and Chase Guardrail

**User Story:** As a trader, I want overextended tickers to be demoted or penalized, so that I am not chasing extended breakouts with poor risk/reward.

#### Acceptance Criteria

1. THE Score_Engine SHALL compute an extension severity score by summing: +1 if the 5-day price change ≥ 10%, +2 if the 10-day price change ≥ 15%, +1 if close > SMA20 by more than 10%, +1 if close > SMA50 by more than 15%, +2 if close > pattern pivot by more than 5% (and flag `chasing=true`).
2. WHEN `chasing` is true for a ticker, THE Score_Engine SHALL demote the ticker's signal to `WATCH` regardless of its composite score.
3. WHEN the extension severity total is ≥ 2, THE Score_Engine SHALL reduce the ticker's final score by 20 points.
4. THE Score_Engine SHALL record the `extension_severity` value and `chasing` flag in the ticker's output.

---

### Requirement 15: Market Regime Overlay

**User Story:** As a trader, I want all candidate scores to reflect the current SPY market regime, so that scores are appropriately discounted during risk-off conditions.

#### Acceptance Criteria

1. THE Regime_Analyzer SHALL compute the SPY EMA21 from SPY daily bars fetched per scan.
2. THE Regime_Analyzer SHALL determine `regime_ok` as true only when both conditions hold: SPY close > EMA21 AND EMA21 is rising over the last 5 bars.
3. WHEN `regime_ok` is false, THE Score_Engine SHALL multiply every candidate's final score by 0.65.
4. WHEN `regime_ok` is false, THE System SHALL set the top-level field `market_regime: "risk_off"` in the scan response.
5. WHEN `regime_ok` is true, THE System SHALL set the top-level field `market_regime: "risk_on"` in the scan response.

---

### Requirement 16: Final Ranking Score

**User Story:** As a trader, I want a final ranking score that weighs composite quality, Minervini alignment, volatility tightness, relative strength, and Elder impulse together, so that the best overall candidates appear at the top.

#### Acceptance Criteria

1. THE Score_Engine SHALL compute the final score for each surviving candidate as: `0.40 × composite_score + 0.20 × (minervini_pass_count × 10) + 0.15 × (100 − rmv15) + 0.15 × rs_rank + 0.10 × elder_weekly_points`.
2. THE Score_Engine SHALL assign `elder_weekly_points` as: 100 if weekly impulse is GREEN, 50 if BLUE, and 0 if RED.
3. THE Score_Engine SHALL apply modifiers in this order: extension demotion (−20 if severity ≥ 2) → regime multiplier (×0.65 if risk_off) → sort descending by final score → sector concentration cap → portfolio risk cap → screening hook → exclude list → top N filter.
4. THE Score_Engine SHALL return only candidates where `final_score ≥ min_score` after all modifiers are applied.

---

### Requirement 17: Sector Concentration and Portfolio Risk Cap

**User Story:** As a trader, I want concentration limits applied to the final results, so that the portfolio is not over-exposed to a single sector or total position risk.

#### Acceptance Criteria

1. THE Scanner SHALL apply a sector concentration cap: no more than `max_per_sector` candidates from the same GICS sector appear in the final results.
2. WHEN two candidates from the same sector compete for the last allowed slot, THE Scanner SHALL keep the one with the higher final score and drop the other.
3. THE Scanner SHALL compute the sum of `position_size_hint_pct_account` across all candidates to be returned.
4. IF the cumulative `position_size_hint_pct_account` exceeds 12%, THEN THE Risk_Calculator SHALL scale down all position size hints proportionally so the total equals 12%.
5. THE Scanner SHALL apply the `exclude` list from the request after the concentration and portfolio caps, removing any ticker in the exclude list from the final results.

---

### Requirement 18: Entry Zone, Stop, and Target Calculation

**User Story:** As a trader, I want precise entry zones, stops, and targets for each candidate, so that I have actionable trade parameters with defined risk.

#### Acceptance Criteria

1. THE Risk_Calculator SHALL compute the entry zone lower bound as: `pattern_pivot × 1.001` (pivot + 0.1%).
2. THE Risk_Calculator SHALL compute the entry zone upper bound as: `pattern_pivot × 1.02`.
3. THE Risk_Calculator SHALL compute the stop as: `max(min(pattern_low, SMA50) × 0.999, entry_midpoint − 2 × ATR14)`.
4. IF the computed stop is ≥ `entry_midpoint × 0.99`, THEN THE Risk_Calculator SHALL reject the candidate with reason `INVALID_STOP_GEOMETRY`.
5. THE Risk_Calculator SHALL compute risk per trade as: `(entry_midpoint − stop) / entry_midpoint`.
6. IF the computed risk per trade exceeds 7%, THEN THE Risk_Calculator SHALL reject the candidate with reason `RISK_TOO_WIDE`.
7. THE Risk_Calculator SHALL compute Target 1 as: `entry_midpoint + 1.0 × base_height`, where `base_height = pattern_high − pattern_low`.
8. THE Risk_Calculator SHALL compute Target 2 as: `entry_midpoint + 1.5 × base_height`.
9. THE Risk_Calculator SHALL compute the per-trade position size hint so that the entry-to-stop distance equals 1% of account capital risk.

---

### Requirement 19: Scan Output Schema

**User Story:** As a trader, I want each scan result to include a structured JSON payload with all relevant metadata and per-ticker details, so that I can programmatically consume and display results.

#### Acceptance Criteria

1. THE System SHALL return a scan result JSON containing top-level fields: `scan_id`, `as_of`, `horizon_days` (30), `config_hash`, `market_regime`, `spy_close`, `spy_ema21`, `universe_size_after_liquidity`, `candidates_passing_all_gates`, `candidates_returned`, and `api_calls_used`.
2. THE System SHALL include a `results` array where each entry contains: `symbol`, `sector`, `signal`, `final_score`, `composite_score`, `stage`, `pattern` object, `strategies_passing`, `minervini_pass_count`, `rs_rank`, `rmv15`, `rvol_today`, `atr_14`, `extension_severity`, `chasing`, `entry_zone`, `stop`, `risk_pct`, `target_1`, `target_2`, `position_size_hint_pct_account`, and `thesis`.
3. THE System SHALL populate the `thesis` field with a human-readable string listing the specific rules and signals that triggered for that candidate (e.g. "Stage 2 + tight VCP at pivot + Minervini 8/10 + Stine setup + Elder weekly GREEN").
4. THE System SHALL include the `pattern` object with fields: `name`, `confirmed`, `confidence`, `pivot`, and `base_height`.
5. THE System SHALL compute and include `config_hash` as the SHA-256 hash of the active configuration object in every scan response.

---

### Requirement 20: Determinism and Reproducibility

**User Story:** As a developer, I want scan results to be fully reproducible given the same inputs, so that I can audit, debug, and backtest the system reliably.

#### Acceptance Criteria

1. THE Scanner SHALL produce byte-identical scores when re-run with the same `as_of`, `config_hash`, and universe snapshot.
2. THE Scanner SHALL derive all time references from `as_of` and bar dates only, with no calls to wall-clock time inside any rule or scoring function.
3. THE Scanner SHALL record `config_hash` in every scan result so the exact configuration that produced the result is known and replayable.
4. THE Scanner SHALL enforce strict no-look-ahead: for every rule and indicator, the unit tests SHALL verify that altering any bar with `bar_date > as_of` does not change the rule's output.

---

### Requirement 21: Backtest Mode

**User Story:** As a researcher, I want to run scans in backtest mode against historical dates, so that I can evaluate strategy performance without survivorship bias.

#### Acceptance Criteria

1. WHEN `mode` is `"backtest"`, THE Universe_Builder SHALL reconstruct the universe as it existed at `as_of`, using only tickers active and liquid at that historical date.
2. WHEN `mode` is `"backtest"`, THE API_Client SHALL use only bar data with `bar_date ≤ as_of` and SHALL NOT apply any adjustments made after `as_of` due to corporate actions.
3. WHEN `mode` is `"backtest"`, THE Scanner SHALL use point-in-time bar data if available from the Massive API to avoid contamination from post-as_of re-adjustments.
4. THE Scanner SHALL produce identical results across multiple reruns of the same backtest configuration, satisfying the reproducibility requirement.

---

### Requirement 22: Optional Post-Rank Screening Hook

**User Story:** As a system operator, I want a clean extension point after ranking, so that custom screening logic (halal, ESG, compliance) can be applied without modifying core pipeline code.

#### Acceptance Criteria

1. THE Scanner SHALL call a `screening_filter(candidates, config) -> List[Candidate]` function as the final step before returning results, after all ranking, caps, and the exclude list are applied.
2. THE Default screening_filter SHALL be an identity function that returns all candidates unchanged (no-op).
3. THE screening_filter seam SHALL be designed so that halal/Shariah compliance, ESG exclusions, internal compliance lists, or any custom post-rank logic can be plugged in without modifying any other pipeline component.

---

### Requirement 23: React + CloudScape Frontend

**User Story:** As a trader, I want a professional web UI to enter tickers, trigger scans, and view ranked results, so that I can use the system without writing API calls manually.

#### Acceptance Criteria

1. THE Frontend SHALL be built with React and the AWS CloudScape design system library, providing a professional, lightweight, Amazon/Google-style UI.
2. THE Frontend SHALL provide an input area where users can enter a list of ticker symbols to scan.
3. THE Frontend SHALL provide a button to trigger a `POST /scan` request with the entered tickers as the `exclude`-complement universe override (or pass them as a focused scan parameter if the API supports it).
4. THE Frontend SHALL display a ranked results table showing at minimum: symbol, signal, final score, pattern name and confidence, entry zone, stop, risk %, target 1, target 2, and thesis for each candidate.
5. THE Frontend SHALL provide a per-ticker drill-down view that calls `GET /ticker/{symbol}` and displays all intermediate signals (hard filter results, stage, score components, strategy triggers, extension flags).
6. THE Frontend SHALL display the top-level scan metadata: as_of date, market regime, universe size, candidates returned, and API calls used.
7. THE Frontend SHALL use a light theme consistent with a professional trading tool (not dark mode by default).
8. WHEN a scan is in progress, THE Frontend SHALL show a loading indicator so the user knows the scan is running.
9. WHEN a scan returns an error, THE Frontend SHALL display the error message and error code clearly to the user.

---

## Non-Functional Requirements

### Performance

1. THE System SHALL return `POST /scan` responses within 60 seconds for a 500-ticker universe with warm cache.
2. THE System SHALL return `POST /scan` responses within 120 seconds for a 500-ticker universe with cold cache.
3. THE API_Client SHALL cap concurrent Massive API requests at 5 (paid plans) or 1 (free tier), configurable via application config.
4. A full scan over ~500 liquid names SHALL use no more than ~600 Massive API calls.

### Reliability

1. THE System SHALL retry failed Massive API requests up to 3 times with exponential backoff before propagating an error.
2. THE System SHALL persist every scan result for later retrieval via `GET /scan/{scan_id}`.
3. THE Cache SHALL prevent redundant API calls by reusing immutable historical bar data across runs.

### Security

1. THE System SHALL read the Massive API key exclusively from the `POLYGON_TOKEN` environment variable and SHALL NOT hardcode credentials anywhere in source code.

### Maintainability

1. ALL scoring thresholds, filter values, and algorithm parameters SHALL be loaded from a single configuration object — no magic numbers in business logic.
2. THE System SHALL record `config_hash` on every scan to enable exact replay and auditing.
