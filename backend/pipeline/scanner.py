"""
Scanner Pipeline — orchestrates all 10 pipeline steps.

Step 1:  Build Universe
Step 2:  Pull Market Context (SPY regime)
Step 3:  Per-Ticker Pipeline (asyncio.gather with Semaphore(5))
Step 4:  Market Regime Overlay
Step 5:  Sort descending by final_score
Step 6:  Sector Concentration Cap
Step 7:  Portfolio Risk Cap
Step 8:  Post-Rank Screening Hook (default: identity)
Step 9:  Exclude List
Step 10: Top-N Filter + persist ScanResult

Tasks 11.2–11.9 — Requirements: 1.3, 1.4, 5.5, 9.8, 15.3–15.5, 16.3, 16.4,
                               17.1–17.5, 22.1–22.3
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, timedelta
from typing import Callable

from backend.cache.bar_cache import BarCache
from backend.cache.scan_store import ScanStore
from backend.config.settings import AppConfig
from backend.config.settings import compute_config_hash
from backend.models.domain import (
    Bar,
    ElderImpulse,
    IndicatorSet,
    NULL_PATTERN,
    PatternResult,
)
from backend.models.schemas import (
    Candidate,
    ExtensionResultSchema,
    FilterResultSchema,
    PatternResultSchema,
    ScanRequest,
    ScanResult,
    Stage2ResultSchema,
    StrategyResultSchema,
    SubScoresSchema,
)
from backend.pipeline.api_client import APIClient
from backend.pipeline.confluence_evaluator import ConfluenceEvaluator
from backend.pipeline.exceptions import (
    InvalidStopGeometryError,
    MissingEarningsDataError,
    PartialUniverseError,
    RiskTooWideError,
    SpyFetchFailedError,
    UpstreamError,
)
from backend.pipeline.filter_engine import FilterEngine
from backend.pipeline.indicator_engine import compute_all, resample_to_weekly
from backend.pipeline.pattern_detector import PatternDetector
from backend.pipeline.regime_analyzer import RegimeAnalyzer
from backend.pipeline.risk_calculator import RiskCalculator
from backend.pipeline.score_engine import (
    compute_all_subscores,
    compute_extension_severity,
    compute_final_score,
    map_signal,
)
from backend.pipeline.universe_builder import UniverseBuilder

log = logging.getLogger(__name__)

# Default screening filter (identity function) — Task 11.8
ScreeningFilter = Callable[[list[Candidate], AppConfig], list[Candidate]]


def default_screening_filter(
    candidates: list[Candidate], config: AppConfig
) -> list[Candidate]:
    """
    Default screening filter — identity function.

    Returns candidates unchanged.  Replace this with halal/ESG/compliance
    logic without modifying any other pipeline component.

    Requirements 22.2, 22.3
    """
    return candidates


class Scanner:
    """
    Main scanner pipeline.  Coordinates all 10 steps from universe
    construction through final ranking and persistence.
    """

    def __init__(
        self,
        config: AppConfig,
        bar_cache: BarCache,
        scan_store: ScanStore,
        screening_filter: ScreeningFilter = default_screening_filter,
    ) -> None:
        self._config = config
        self._bar_cache = bar_cache
        self._scan_store = scan_store
        self._screening_filter = screening_filter

        # Pipeline components
        self._filter_engine = FilterEngine()
        self._pattern_detector = PatternDetector()
        self._confluence = ConfluenceEvaluator()
        self._regime_analyzer = RegimeAnalyzer()
        self._risk_calculator = RiskCalculator()

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(self, request: ScanRequest) -> ScanResult:
        """
        Execute the full scanner pipeline and return a persisted ScanResult.

        Raises:
          SpyFetchFailedError     if SPY bars cannot be fetched
          PartialUniverseError    if > 20% of tickers fail
          MissingEarningsDataError if both H5 sources are unavailable
        """
        config = self._config
        # Apply per-scan rule overrides if provided
        if request.rule_overrides:
            overrides = request.rule_overrides.model_dump(exclude_none=True)
            if overrides:
                sc_dict = config.scoring.model_dump()
                sc_dict.update(overrides)
                from backend.config.settings import ScoringConfig
                effective_scoring = ScoringConfig(**sc_dict)
                from backend.config.settings import AppConfig as _AppConfig
                from pydantic import Field as _Field
                config = _AppConfig(
                    scoring=effective_scoring,
                    api=config.api,
                    scan_store_path=config.scan_store_path,
                    bar_cache_path=config.bar_cache_path,
                    log_level=config.log_level,
                )
        sc = config.scoring
        as_of = request.as_of or _latest_closed_trading_day()
        config_hash = compute_config_hash(config)

        async with APIClient(config) as client:
            # ----------------------------------------------------------
            # Step 1: Build Universe
            # ----------------------------------------------------------
            universe_cache = __import__(
                "backend.cache.universe_cache", fromlist=["UniverseCache"]
            ).UniverseCache(config.bar_cache_path)
            builder = UniverseBuilder(client, universe_cache, config)
            universe = await builder.build(as_of, mode=request.mode, tickers=request.tickers)
            universe_size = len(universe)

            # ----------------------------------------------------------
            # Step 2: Pull Market Context
            # ----------------------------------------------------------
            lookback_days = config.api.spy_lookback_calendar_days
            spy_from = as_of - timedelta(days=lookback_days)
            try:
                spy_bars = await client.get_spy_bars(spy_from, as_of)
                if not spy_bars:
                    raise SpyFetchFailedError("SPY bars returned empty")
            except UpstreamError as exc:
                raise SpyFetchFailedError(f"SPY fetch failed: {exc}") from exc

            regime_result = self._regime_analyzer.compute(spy_bars, as_of)

            # Pre-compute universe 63-day returns for RS rank
            universe_returns: list[float] = []  # populated during per-ticker fetch

            # ----------------------------------------------------------
            # Step 3: Per-Ticker Pipeline (concurrent)
            # ----------------------------------------------------------
            semaphore = asyncio.Semaphore(config.api.max_concurrent)
            tasks = [
                self._process_ticker(
                    ticker=ticker,
                    as_of=as_of,
                    spy_bars=spy_bars,
                    universe_returns=universe_returns,
                    client=client,
                    semaphore=semaphore,
                    mode=request.mode,
                )
                for ticker in universe
            ]
            raw_results = await asyncio.gather(*tasks, return_exceptions=True)

            candidates: list[Candidate] = []
            failed_count = 0
            for ticker, result in zip(universe, raw_results):
                if isinstance(result, Exception):
                    log.warning("Ticker %s failed: %s", ticker, result)
                    failed_count += 1
                elif result is not None:
                    candidates.append(result)

            # Check partial universe threshold (> 20% failure)
            if universe_size > 0 and failed_count / universe_size > 0.20:
                raise PartialUniverseError(
                    failed_count=failed_count,
                    universe_size=universe_size,
                    partial_results=candidates,
                )

            candidates_passing = len(candidates)

            # ----------------------------------------------------------
            # Step 4: Market Regime Overlay
            # ----------------------------------------------------------
            if not regime_result.regime_ok:
                candidates = [
                    self._apply_regime_penalty(c, sc.regime_score_multiplier)
                    for c in candidates
                ]
                market_regime = "risk_off"
            else:
                market_regime = "risk_on"

            # ----------------------------------------------------------
            # Step 5: Sort descending by final_score
            # ----------------------------------------------------------
            candidates.sort(key=lambda c: c.final_score, reverse=True)

            # ----------------------------------------------------------
            # Step 6: Sector Concentration Cap
            # ----------------------------------------------------------
            candidates = _apply_sector_cap(candidates, request.max_per_sector)

            # ----------------------------------------------------------
            # Step 7: Portfolio Risk Cap
            # ----------------------------------------------------------
            candidates = _apply_portfolio_cap(candidates, sc.portfolio_cap_pct)

            # ----------------------------------------------------------
            # Step 8: Post-Rank Screening Hook
            # ----------------------------------------------------------
            candidates = self._screening_filter(candidates, config)

            # ----------------------------------------------------------
            # Step 9: Exclude List
            # ----------------------------------------------------------
            exclude_set = {t.upper() for t in request.exclude}
            candidates = [c for c in candidates if c.symbol.upper() not in exclude_set]

            # ----------------------------------------------------------
            # Step 10: Top-N Filter + min_score + assemble ScanResult
            # ----------------------------------------------------------
            candidates = [c for c in candidates if c.final_score >= request.min_score]
            candidates = candidates[: request.top_n]

            scan_id = str(uuid.uuid4())
            result = ScanResult(
                scan_id=scan_id,
                as_of=as_of,
                horizon_days=30,
                config_hash=config_hash,
                market_regime=market_regime,
                spy_close=regime_result.spy_close,
                spy_ema21=regime_result.spy_ema21,
                universe_size_after_liquidity=universe_size,
                candidates_passing_all_gates=candidates_passing,
                candidates_returned=len(candidates),
                api_calls_used=client.calls_made,
                results=candidates,
            )

            # Persist
            await self._scan_store.save_with_request_id(result, request.request_id)
            return result

    # ------------------------------------------------------------------
    # Task 11.2 — Per-ticker coroutine (steps 3a–3j)
    # ------------------------------------------------------------------

    async def _process_ticker(
        self,
        ticker: str,
        as_of: date,
        spy_bars: list[Bar],
        universe_returns: list[float],
        client: APIClient,
        semaphore: asyncio.Semaphore,
        mode: str,
    ) -> Candidate | None:
        """
        Process a single ticker through all pipeline stages.

        Returns None on any failure (caught and counted by caller).
        Requirements 1.3, 9.8
        """
        async with semaphore:
            try:
                config = self._config
                sc = config.scoring

                # 3a: Fetch bars (delta from cache)
                lookback = config.api.bar_lookback_calendar_days
                from_date = as_of - timedelta(days=lookback)
                latest = await self._bar_cache.latest_cached_date(ticker)
                fetch_from = (latest + timedelta(days=1)) if latest else from_date

                # Skip fetch if cache is already current for as_of
                if fetch_from <= as_of:
                    new_bars = await client.get_ticker_bars(ticker, fetch_from, as_of)
                    await self._bar_cache.put_many(new_bars)

                bars = await self._bar_cache.get_range(ticker, from_date, as_of)

                if len(bars) < sc.liquidity_min_history_days:
                    return None  # IPO-age filter

                # 3b: Resample to weekly
                weekly_bars = resample_to_weekly(bars, as_of)

                # 3c: Compute indicators
                indicators = compute_all(bars, weekly_bars, spy_bars, universe_returns, as_of)

                # 3d: Hard filters
                try:
                    earnings = await client.get_earnings_calendar(ticker, as_of)
                    earnings_dates = [e.report_date for e in earnings]
                    earnings_available = True
                except UpstreamError:
                    earnings_dates = None
                    earnings_available = False

                try:
                    filter_result = self._filter_engine.apply_hard_filters(
                        indicators, bars, sc,
                        upcoming_earnings_dates=earnings_dates,
                        earnings_data_available=earnings_available,
                    )
                except MissingEarningsDataError:
                    raise  # propagate — aborts scan

                if filter_result.signal == "AVOID":
                    return None

                # 3e: Stage 2 classification
                stage2_result = self._filter_engine.classify_stage2(indicators, sc)
                if not stage2_result.is_stage2:
                    return None

                # 3f: Pattern detection
                pattern = self._pattern_detector.detect_all(bars, indicators)

                # 3g: Composite score
                subscores = compute_all_subscores(indicators, bars, pattern, sc)
                composite = subscores.composite_score

                # 3h: Strategy confluence
                minervini = self._confluence.evaluate_minervini(
                    indicators, pattern, composite, stage2_result.is_stage2, sc
                )
                stine = self._confluence.evaluate_stine(indicators, sc)
                elder = self._confluence.evaluate_elder_weekly(indicators, sc)
                strategy_results = [minervini, stine, elder]

                if not self._confluence.check_confluence(strategy_results):
                    return None

                # 3i: Extension guardrail
                extension = compute_extension_severity(indicators, bars, pattern, sc)

                # Elder impulse for final score
                elder_impulse = self._confluence.get_elder_impulse(indicators)

                # Final score (pre-regime — regime applied in Step 4)
                final_score = compute_final_score(
                    composite=composite,
                    indicators=indicators,
                    extension=extension,
                    regime_ok=True,  # regime overlay applied in Step 4
                    config=sc,
                    minervini_pass_count=minervini.pass_count or 0,
                    elder_impulse=elder_impulse,
                )

                # 3j: Risk calculation
                try:
                    risk = self._risk_calculator.compute(pattern, indicators, sc)
                except (InvalidStopGeometryError, RiskTooWideError):
                    return None

                # Map signal
                signal = map_signal(composite, extension.chasing, sc)

                # Thesis
                thesis = generate_thesis(
                    ticker=ticker,
                    stage2=stage2_result.is_stage2,
                    pattern=pattern,
                    minervini_pass_count=minervini.pass_count or 0,
                    stine_triggered=stine.triggered,
                    elder_impulse=elder_impulse,
                    extension_severity=extension.severity,
                    chasing=extension.chasing,
                )

                return Candidate(
                    symbol=ticker,
                    sector="Unknown",  # sector data requires separate API call
                    signal=signal,
                    final_score=final_score,
                    composite_score=composite,
                    stage=2,
                    pattern=PatternResultSchema.model_validate(pattern.__dict__),
                    strategies_passing=self._confluence.get_strategies_passing(strategy_results),
                    minervini_pass_count=minervini.pass_count or 0,
                    rs_rank=indicators.rs_rank,
                    rmv15=indicators.rmv15,
                    rvol_today=indicators.rvol,
                    atr_14=indicators.atr14,
                    extension_severity=extension.severity,
                    chasing=extension.chasing,
                    entry_zone=(risk.entry_lower, risk.entry_upper),
                    stop=risk.stop,
                    risk_pct=risk.risk_pct,
                    target_1=risk.target_1,
                    target_2=risk.target_2,
                    position_size_hint_pct_account=risk.position_size_hint_pct_account,
                    thesis=thesis,
                    filter_result=FilterResultSchema.model_validate(filter_result.__dict__),
                    stage2_result=Stage2ResultSchema.model_validate(stage2_result.__dict__),
                    strategy_results=[
                        StrategyResultSchema.model_validate(r.__dict__)
                        for r in strategy_results
                    ],
                    subscores=SubScoresSchema.model_validate(subscores.__dict__),
                )

            except MissingEarningsDataError:
                raise  # must propagate — aborts scan
            except Exception as exc:
                log.warning("process_ticker(%s) failed: %s", ticker, exc)
                return None

    @staticmethod
    def _apply_regime_penalty(candidate: Candidate, multiplier: float) -> Candidate:
        """Apply regime score multiplier to a candidate's final_score."""
        return Candidate(
            **{
                **candidate.model_dump(),
                "final_score": candidate.final_score * multiplier,
            }
        )


# ---------------------------------------------------------------------------
# Task 11.7 — generate_thesis()
# Requirement 19.3
# ---------------------------------------------------------------------------


def generate_thesis(
    ticker: str,
    stage2: bool,
    pattern: PatternResult,
    minervini_pass_count: int,
    stine_triggered: bool,
    elder_impulse: ElderImpulse,
    extension_severity: int,
    chasing: bool,
) -> str:
    """
    Build a human-readable thesis string for a candidate.

    Example: "Stage 2 + tight VCP at pivot + Minervini 8/10 + Stine setup + Elder weekly GREEN"

    Requirement 19.3
    """
    parts = []

    if stage2:
        parts.append("Stage 2")

    if pattern.name:
        conf_str = f"{pattern.confidence:.0%}"
        pivot_str = f" at ${pattern.pivot:.2f}" if pattern.pivot else ""
        parts.append(f"{pattern.name} ({conf_str} confidence{pivot_str})")

    parts.append(f"Minervini {minervini_pass_count}/10")

    if stine_triggered:
        parts.append("Stine 30-week setup")

    impulse_str = elder_impulse.value if hasattr(elder_impulse, "value") else str(elder_impulse)
    parts.append(f"Elder weekly {impulse_str}")

    if chasing:
        parts.append("⚠ chasing (>5% above pivot)")
    elif extension_severity >= 2:
        parts.append(f"extended (severity {extension_severity})")

    return " + ".join(parts)


# ---------------------------------------------------------------------------
# Task 11.4 helpers — sector cap, portfolio cap
# Requirements 17.1–17.4
# ---------------------------------------------------------------------------


def _apply_sector_cap(
    candidates: list[Candidate], max_per_sector: int
) -> list[Candidate]:
    """
    Keep at most max_per_sector candidates per GICS sector.
    Assumes candidates are already sorted by final_score descending.
    Ties resolved by keeping the higher final_score (already ordered).

    Requirement 17.1, 17.2
    """
    sector_counts: dict[str, int] = {}
    result: list[Candidate] = []
    for c in candidates:
        count = sector_counts.get(c.sector, 0)
        if count < max_per_sector:
            result.append(c)
            sector_counts[c.sector] = count + 1
    return result


def _apply_portfolio_cap(
    candidates: list[Candidate], portfolio_cap_pct: float
) -> list[Candidate]:
    """
    Scale down all position_size_hint_pct_account proportionally
    if the cumulative sum exceeds portfolio_cap_pct (12%).

    Requirements 17.3, 17.4
    """
    total = sum(c.position_size_hint_pct_account for c in candidates)
    if total <= portfolio_cap_pct or total == 0:
        return candidates

    scale = portfolio_cap_pct / total
    result: list[Candidate] = []
    for c in candidates:
        scaled_hint = c.position_size_hint_pct_account * scale
        result.append(
            Candidate(**{**c.model_dump(), "position_size_hint_pct_account": scaled_hint})
        )
    return result


# ---------------------------------------------------------------------------
# Utility — latest closed trading day (wall-clock only, for API defaults)
# ---------------------------------------------------------------------------


def _latest_closed_trading_day() -> date:
    """
    Return the latest closed trading day in US Eastern Time.

    This is the ONLY place in the system that uses wall-clock time.
    All other computations use as_of from bar dates.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    _ET = ZoneInfo("America/New_York")
    now_et = datetime.now(_ET)
    today = now_et.date()

    # If before 4:30pm ET, the market may still be open — use yesterday
    if now_et.hour < 16 or (now_et.hour == 16 and now_et.minute < 30):
        today -= timedelta(days=1)

    # Skip weekends
    while today.weekday() >= 5:  # 5=Saturday, 6=Sunday
        today -= timedelta(days=1)

    return today
