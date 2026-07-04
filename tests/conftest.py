"""
Shared Hypothesis strategies for property-based tests.

Task 16.1 — Requirement: 20.4
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from hypothesis import strategies as st

from backend.models.domain import Bar, ElderImpulse, ExtensionResult, IndicatorSet, PatternResult
from backend.models.schemas import (
    Candidate,
    FilterResultSchema,
    PatternResultSchema,
    ScanResult,
    Stage2ResultSchema,
    StrategyResultSchema,
    SubScoresSchema,
)


# ---------------------------------------------------------------------------
# bar_strategy — generates a single valid daily Bar
# ---------------------------------------------------------------------------

@st.composite
def bar_strategy(draw, ticker: str = "TEST") -> Bar:
    close = draw(st.floats(min_value=5.0, max_value=5000.0, allow_nan=False, allow_infinity=False))
    high = close * draw(st.floats(min_value=1.0, max_value=1.05, allow_nan=False, allow_infinity=False))
    low = close * draw(st.floats(min_value=0.95, max_value=1.0, allow_nan=False, allow_infinity=False))
    return Bar(
        ticker=ticker,
        date=date(2024, 1, 2),
        open=close * draw(st.floats(min_value=0.98, max_value=1.02, allow_nan=False, allow_infinity=False)),
        high=high,
        low=low,
        close=close,
        volume=draw(st.integers(min_value=100_000, max_value=50_000_000)),
    )


# ---------------------------------------------------------------------------
# indicator_set_strategy — generates a valid IndicatorSet
# ---------------------------------------------------------------------------

@st.composite
def indicator_set_strategy(draw, ticker: str = "TEST") -> IndicatorSet:
    close = draw(st.floats(min_value=10.0, max_value=2000.0, allow_nan=False, allow_infinity=False))
    sma200 = close * draw(st.floats(min_value=0.6, max_value=1.1, allow_nan=False, allow_infinity=False))
    sma50 = close * draw(st.floats(min_value=0.7, max_value=1.05, allow_nan=False, allow_infinity=False))
    return IndicatorSet(
        ticker=ticker,
        as_of=date(2024, 6, 27),
        close=close,
        sma10=close * 0.99, sma20=close * 0.97, sma50=sma50,
        sma150=close * 0.88, sma200=sma200,
        sma10_slope=draw(st.floats(min_value=-0.01, max_value=0.01, allow_nan=False, allow_infinity=False)),
        sma20_slope=draw(st.floats(min_value=-0.01, max_value=0.01, allow_nan=False, allow_infinity=False)),
        sma50_slope=draw(st.floats(min_value=-0.01, max_value=0.01, allow_nan=False, allow_infinity=False)),
        sma150_slope=draw(st.floats(min_value=-0.01, max_value=0.01, allow_nan=False, allow_infinity=False)),
        sma200_slope=draw(st.floats(min_value=-0.01, max_value=0.01, allow_nan=False, allow_infinity=False)),
        ema13_weekly=close * 0.95,
        ema13_weekly_prev=close * 0.94,
        macd_histogram_weekly=draw(st.floats(min_value=-2.0, max_value=2.0, allow_nan=False, allow_infinity=False)),
        macd_histogram_weekly_prev=draw(st.floats(min_value=-2.0, max_value=2.0, allow_nan=False, allow_infinity=False)),
        vol_avg_20=draw(st.floats(min_value=100_000.0, max_value=50_000_000.0, allow_nan=False, allow_infinity=False)),
        rvol=draw(st.floats(min_value=0.1, max_value=10.0, allow_nan=False, allow_infinity=False)),
        high_52w=close * draw(st.floats(min_value=1.0, max_value=1.5, allow_nan=False, allow_infinity=False)),
        low_52w=close * draw(st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False)),
        rs_rank=draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)),
        rmv15=draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)),
        atr14=draw(st.floats(min_value=0.1, max_value=close * 0.1, allow_nan=False, allow_infinity=False)),
        return_63d=draw(st.floats(min_value=-0.5, max_value=2.0, allow_nan=False, allow_infinity=False)),
    )


# ---------------------------------------------------------------------------
# pattern_result_strategy
# ---------------------------------------------------------------------------

@st.composite
def pattern_result_strategy(draw) -> PatternResult:
    has_pattern = draw(st.booleans())
    if not has_pattern:
        from backend.models.domain import NULL_PATTERN
        return NULL_PATTERN
    pivot = draw(st.floats(min_value=10.0, max_value=2000.0, allow_nan=False, allow_infinity=False))
    base_low = pivot * draw(st.floats(min_value=0.8, max_value=0.99, allow_nan=False, allow_infinity=False))
    base_high = pivot * draw(st.floats(min_value=1.0, max_value=1.1, allow_nan=False, allow_infinity=False))
    return PatternResult(
        name=draw(st.sampled_from(["VCP", "FlatBase", "DarvasBox", "TightFlag"])),
        confirmed=draw(st.booleans()),
        confidence=draw(st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)),
        pivot=pivot,
        base_high=base_high,
        base_low=base_low,
        base_height=base_high - base_low,
        bars_in_base=draw(st.integers(min_value=5, max_value=120)),
    )


# ---------------------------------------------------------------------------
# candidate_strategy
# ---------------------------------------------------------------------------

@st.composite
def candidate_strategy(draw) -> Candidate:
    symbol = draw(st.sampled_from(["AAPL", "NVDA", "MSFT", "META", "TSLA", "AMZN"]))
    final_score = draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    hint = draw(st.floats(min_value=0.005, max_value=0.08, allow_nan=False, allow_infinity=False))
    pattern = PatternResultSchema(
        name="VCP", confirmed=True, confidence=0.7,
        pivot=150.0, base_high=155.0, base_low=140.0, base_height=15.0, bars_in_base=30,
    )
    return Candidate(
        symbol=symbol,
        sector=draw(st.sampled_from(["Technology", "Healthcare", "Financials", "Energy"])),
        signal=draw(st.sampled_from(["BUY", "WATCH", "AVOID"])),
        final_score=final_score,
        composite_score=draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)),
        stage=2,
        pattern=pattern,
        strategies_passing=draw(st.lists(st.sampled_from(["minervini", "stine", "elder_weekly"]), max_size=3, unique=True)),
        minervini_pass_count=draw(st.integers(min_value=0, max_value=10)),
        rs_rank=draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)),
        rmv15=draw(st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)),
        rvol_today=draw(st.floats(min_value=0.1, max_value=10.0, allow_nan=False, allow_infinity=False)),
        atr_14=draw(st.floats(min_value=0.1, max_value=20.0, allow_nan=False, allow_infinity=False)),
        extension_severity=draw(st.integers(min_value=0, max_value=7)),
        chasing=draw(st.booleans()),
        entry_zone=(148.0, 153.0),
        stop=140.0,
        risk_pct=0.055,
        target_1=165.0,
        target_2=172.0,
        position_size_hint_pct_account=hint,
        thesis="Stage 2 + VCP + Minervini 7/10",
        filter_result=FilterResultSchema(h1_pass=True, h2_pass=True, h3_pass=True, h4_pass=True, h5_pass=True, failing_rule=None, signal="CONTINUE"),
        stage2_result=Stage2ResultSchema(is_stage2=True, cond_a=True, cond_b=True, cond_c=True, cond_d=True, cond_e=True),
        strategy_results=[StrategyResultSchema(name="minervini", triggered=True, pass_count=7, details={})],
        subscores=SubScoresSchema(volume_subscore=28.0, structure_subscore=22.0, pattern_subscore=15.0, rs_subscore=7.0, composite_score=74.0),
    )


# ---------------------------------------------------------------------------
# scan_result_strategy
# ---------------------------------------------------------------------------

@st.composite
def scan_result_strategy(draw) -> ScanResult:
    n = draw(st.integers(min_value=0, max_value=5))
    results = [draw(candidate_strategy()) for _ in range(n)]
    return ScanResult(
        scan_id=str(uuid.uuid4()),
        as_of=date(2024, 6, 27),
        config_hash="sha256:" + "a" * 64,
        market_regime=draw(st.sampled_from(["risk_on", "risk_off"])),
        spy_close=draw(st.floats(min_value=300.0, max_value=700.0, allow_nan=False, allow_infinity=False)),
        spy_ema21=draw(st.floats(min_value=300.0, max_value=700.0, allow_nan=False, allow_infinity=False)),
        universe_size_after_liquidity=draw(st.integers(min_value=100, max_value=600)),
        candidates_passing_all_gates=draw(st.integers(min_value=0, max_value=50)),
        candidates_returned=len(results),
        api_calls_used=draw(st.integers(min_value=0, max_value=1000)),
        results=results,
    )
