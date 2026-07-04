"""
Property-based tests for FilterEngine.

Property 6: Hard Filter Monotonicity
Property 7: Stage 2 Gate Completeness

Feature: technical-stock-analyzer

Tasks 5.3, 5.5 — Requirements: 9.1–9.4, 9.7, 10.1, 10.2
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from backend.config.settings import ScoringConfig
from backend.models.domain import Bar, IndicatorSet
from backend.pipeline.filter_engine import FilterEngine


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_engine = FilterEngine()
_config = ScoringConfig()


def _make_indicators(
    close: float = 150.0,
    sma10: float = 148.0,
    sma20: float = 145.0,
    sma50: float = 140.0,
    sma150: float = 130.0,
    sma200: float = 120.0,
    sma10_slope: float = 0.005,
    sma20_slope: float = 0.005,
    sma50_slope: float = 0.005,
    sma150_slope: float = 0.004,
    sma200_slope: float = 0.003,
    high_52w: float = 165.0,
    low_52w: float = 80.0,
    rs_rank: float = 75.0,
    rmv15: float = 30.0,
    rvol: float = 1.5,
    atr14: float = 3.0,
    ema13_weekly: float = 142.0,
    ema13_weekly_prev: float = 140.0,
    macd_histogram_weekly: float = 0.5,
    macd_histogram_weekly_prev: float = 0.3,
    vol_avg_20: float = 1_000_000.0,
    return_63d: float = 0.12,
    ticker: str = "TEST",
    as_of: date = date(2024, 6, 27),
) -> IndicatorSet:
    return IndicatorSet(
        ticker=ticker,
        as_of=as_of,
        close=close,
        sma10=sma10,
        sma20=sma20,
        sma50=sma50,
        sma150=sma150,
        sma200=sma200,
        sma10_slope=sma10_slope,
        sma20_slope=sma20_slope,
        sma50_slope=sma50_slope,
        sma150_slope=sma150_slope,
        sma200_slope=sma200_slope,
        ema13_weekly=ema13_weekly,
        ema13_weekly_prev=ema13_weekly_prev,
        macd_histogram_weekly=macd_histogram_weekly,
        macd_histogram_weekly_prev=macd_histogram_weekly_prev,
        vol_avg_20=vol_avg_20,
        rvol=rvol,
        high_52w=high_52w,
        low_52w=low_52w,
        rs_rank=rs_rank,
        rmv15=rmv15,
        atr14=atr14,
        return_63d=return_63d,
    )


def _make_bars_above_sma50(
    n: int = 10, close: float = 150.0, sma50: float = 140.0
) -> list[Bar]:
    """Create bars whose closes are above sma50."""
    bars = []
    as_of = date(2024, 6, 27)
    for i in range(n):
        d = as_of - timedelta(days=n - i - 1)
        bars.append(Bar("TEST", d, close, close * 1.01, close * 0.99, close, 1_000_000))
    return bars


def _make_bars_below_sma50(
    n: int = 10, close: float = 130.0, sma50: float = 140.0
) -> list[Bar]:
    """Create bars whose closes are below sma50."""
    bars = []
    as_of = date(2024, 6, 27)
    for i in range(n):
        d = as_of - timedelta(days=n - i - 1)
        bars.append(Bar("TEST", d, close, close * 1.01, close * 0.99, close, 1_000_000))
    return bars


# ---------------------------------------------------------------------------
# Property 6: Hard Filter Monotonicity (Task 5.3)
# Requirement 9.1, 9.2, 9.3, 9.4, 9.7
# ---------------------------------------------------------------------------

class TestHardFilterMonotonicity:
    """
    Property 6: Hard Filter Monotonicity

    Any ticker failing H1–H4 must exit with signal=AVOID.
    No such ticker may appear in final results with any other signal.
    """

    @given(
        close=st.floats(min_value=1.0, max_value=500.0, allow_nan=False, allow_infinity=False),
        sma200=st.floats(min_value=1.0, max_value=500.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_h1_failure_always_avoid(self, close: float, sma200: float):
        """H1 failure (close <= SMA200) always produces signal=AVOID."""
        assume(close <= sma200)  # force H1 failure
        indicators = _make_indicators(close=close, sma200=sma200)
        bars = _make_bars_above_sma50(close=close)
        result = _engine.apply_hard_filters(
            indicators, bars, _config,
            upcoming_earnings_dates=[], earnings_data_available=True
        )
        assert result.signal == "AVOID", f"Expected AVOID for H1 failure, got {result.signal}"
        assert result.failing_rule == "H1", f"Expected H1 as failing rule, got {result.failing_rule}"
        assert result.h1_pass is False

    @given(
        close=st.floats(min_value=50.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        low_52w=st.floats(min_value=50.0, max_value=200.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_h2_failure_always_avoid(self, close: float, low_52w: float):
        """H2 failure (close < 1.50 × low_52w) always produces signal=AVOID."""
        assume(close > 0 and low_52w > 0)
        assume(close < low_52w * 1.50)  # force H2 failure
        assume(close > low_52w * 0.90)  # realistic price range

        # H1 must pass: close > sma200
        sma200 = close * 0.90
        indicators = _make_indicators(
            close=close, sma200=sma200, low_52w=low_52w,
            high_52w=close * 1.5  # H3 passes
        )
        bars = _make_bars_above_sma50(close=close)
        result = _engine.apply_hard_filters(
            indicators, bars, _config,
            upcoming_earnings_dates=[], earnings_data_available=True
        )
        assert result.signal == "AVOID"
        assert result.h2_pass is False

    @given(
        close=st.floats(min_value=50.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        high_52w=st.floats(min_value=50.0, max_value=500.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_h3_failure_always_avoid(self, close: float, high_52w: float):
        """H3 failure (close < 0.65 × high_52w) always produces signal=AVOID."""
        assume(close < high_52w * 0.65)  # force H3 failure
        assume(close > high_52w * 0.30)  # realistic

        # H1 passes, H2 passes
        sma200 = close * 0.90
        low_52w = close * 0.60  # H2 passes: close >= 1.50 × low_52w
        indicators = _make_indicators(
            close=close, sma200=sma200, low_52w=low_52w, high_52w=high_52w
        )
        bars = _make_bars_above_sma50(close=close)
        result = _engine.apply_hard_filters(
            indicators, bars, _config,
            upcoming_earnings_dates=[], earnings_data_available=True
        )
        assert result.signal == "AVOID"
        assert result.h3_pass is False

    @given(close_below_sma50=st.floats(min_value=50.0, max_value=130.0, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_h4_failure_always_avoid(self, close_below_sma50: float):
        """H4 failure (close < SMA50 in last 5 sessions) always produces signal=AVOID."""
        sma50 = close_below_sma50 * 1.10  # close is below SMA50
        assume(sma50 > 0)

        # H1, H2, H3 all pass
        close = close_below_sma50 * 1.30  # the indicator close is above SMA50...
        sma200 = close * 0.85
        low_52w = close * 0.55
        high_52w = close * 1.30
        indicators = _make_indicators(
            close=close, sma50=sma50, sma200=sma200,
            low_52w=low_52w, high_52w=high_52w
        )
        # But recent bars have close < sma50 (H4 failure)
        bars = _make_bars_below_sma50(close=close_below_sma50, sma50=sma50)
        result = _engine.apply_hard_filters(
            indicators, bars, _config,
            upcoming_earnings_dates=[], earnings_data_available=True
        )
        assert result.signal == "AVOID"
        assert result.h4_pass is False

    def test_all_filters_pass_returns_continue(self):
        """When H1–H5 all pass, signal must be CONTINUE."""
        indicators = _make_indicators(
            close=150.0, sma200=120.0, sma50=140.0,
            low_52w=80.0, high_52w=165.0
        )
        bars = _make_bars_above_sma50(close=150.0, sma50=140.0)
        result = _engine.apply_hard_filters(
            indicators, bars, _config,
            upcoming_earnings_dates=[], earnings_data_available=True
        )
        assert result.signal == "CONTINUE"
        assert result.failing_rule is None
        assert all([result.h1_pass, result.h2_pass, result.h3_pass,
                    result.h4_pass, result.h5_pass])

    def test_failing_rule_recorded_correctly_h1(self):
        """The first failing rule is always recorded, not a later one."""
        # Close below SMA200 (H1 fails) AND below SMA50 (H4 also fails)
        indicators = _make_indicators(close=100.0, sma200=110.0, sma50=140.0)
        bars = _make_bars_below_sma50(close=100.0, sma50=140.0)
        result = _engine.apply_hard_filters(
            indicators, bars, _config,
            upcoming_earnings_dates=[], earnings_data_available=True
        )
        assert result.failing_rule == "H1"  # H1 is first, not H4


# ---------------------------------------------------------------------------
# Property 7: Stage 2 Gate Completeness (Task 5.5)
# Requirements 10.1, 10.2
# ---------------------------------------------------------------------------

class TestStage2GateCompleteness:
    """
    Property 7: Stage 2 Gate Completeness

    For any IndicatorSet where at least one Stage 2 condition is false,
    is_stage2 must be False — no partial credit.
    """

    @given(
        close=st.floats(min_value=50.0, max_value=300.0, allow_nan=False, allow_infinity=False),
        sma50=st.floats(min_value=50.0, max_value=300.0, allow_nan=False, allow_infinity=False),
        sma200=st.floats(min_value=50.0, max_value=300.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_condition_a_failure_prevents_stage2(self, close, sma50, sma200):
        """If close > SMA50 > SMA200 is violated, is_stage2=False."""
        # Force condition (a) to fail: close <= sma50
        assume(not (close > sma50 > sma200))
        indicators = _make_indicators(
            close=close, sma50=sma50, sma200=sma200,
            sma50_slope=0.005,   # (b) passes
            sma200_slope=0.002,  # (c) passes
            low_52w=close * 0.60,  # (d) passes
            high_52w=close * 1.30, # (e) passes
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is False
        assert result.cond_a is False

    @given(sma50_slope=st.floats(min_value=-0.10, max_value=0.002, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_condition_b_failure_prevents_stage2(self, sma50_slope: float):
        """If SMA50 slope <= +0.3% (0.003), is_stage2=False."""
        assume(sma50_slope <= _config.stage2_sma50_slope_min)
        indicators = _make_indicators(
            close=150.0, sma50=140.0, sma200=120.0,  # (a) passes
            sma50_slope=sma50_slope,   # (b) fails
            sma200_slope=0.002,        # (c) passes
            low_52w=80.0,              # (d) passes: 150 >= 80*1.30=104
            high_52w=165.0,            # (e) passes: 150 >= 165*0.75=123.75
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is False
        assert result.cond_b is False

    @given(sma200_slope=st.floats(min_value=-0.10, max_value=-0.0001, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_condition_c_failure_prevents_stage2(self, sma200_slope: float):
        """If SMA200 slope < 0%, is_stage2=False."""
        assume(sma200_slope < _config.stage2_sma200_slope_min)
        indicators = _make_indicators(
            close=150.0, sma50=140.0, sma200=120.0,
            sma50_slope=0.005,
            sma200_slope=sma200_slope,  # (c) fails
            low_52w=80.0,
            high_52w=165.0,
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is False
        assert result.cond_c is False

    @given(
        close=st.floats(min_value=50.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        low_52w=st.floats(min_value=50.0, max_value=200.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_condition_d_failure_prevents_stage2(self, close: float, low_52w: float):
        """If close < 1.30 × low_52w, is_stage2=False."""
        assume(close < low_52w * _config.stage2_min_above_52w_low)
        assume(close > 10.0)
        indicators = _make_indicators(
            close=close, sma50=close * 0.90, sma200=close * 0.80,
            sma50_slope=0.005, sma200_slope=0.002,
            low_52w=low_52w,
            high_52w=close * 1.40,
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is False
        assert result.cond_d is False

    @given(
        close=st.floats(min_value=50.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        high_52w=st.floats(min_value=50.0, max_value=500.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_condition_e_failure_prevents_stage2(self, close: float, high_52w: float):
        """If close < 0.75 × high_52w, is_stage2=False."""
        assume(close < high_52w * _config.stage2_min_pct_of_52w_high)
        assume(close > 10.0 and high_52w > close)
        indicators = _make_indicators(
            close=close, sma50=close * 0.90, sma200=close * 0.80,
            sma50_slope=0.005, sma200_slope=0.002,
            low_52w=close * 0.60,
            high_52w=high_52w,
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is False
        assert result.cond_e is False

    def test_all_conditions_pass_returns_stage2_true(self):
        """When all 5 conditions hold, is_stage2=True."""
        indicators = _make_indicators(
            close=150.0,
            sma50=140.0,    # close > sma50 > sma200 ✓
            sma200=120.0,
            sma50_slope=0.005,   # > 0.003 ✓
            sma200_slope=0.002,  # >= 0 ✓
            low_52w=80.0,        # 150 >= 80*1.30=104 ✓
            high_52w=165.0,      # 150 >= 165*0.75=123.75 ✓
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is True
        assert all([result.cond_a, result.cond_b, result.cond_c,
                    result.cond_d, result.cond_e])

    @given(
        cond_mask=st.integers(min_value=1, max_value=30)  # at least 1 condition false
    )
    @settings(max_examples=50)
    def test_any_failing_condition_prevents_stage2(self, cond_mask: int):
        """
        For any combination of failing conditions (1–5), is_stage2=False.

        Uses a bitmask where bits 0–4 represent conditions a–e.
        At least one bit must be set (cond_mask >= 1).
        """
        # Build an IndicatorSet that fails exactly the conditions in mask
        close = 150.0
        sma50 = 140.0 if not (cond_mask & 1) else 155.0    # a: close > sma50
        sma200 = 120.0
        sma50_slope = 0.005 if not (cond_mask & 2) else 0.001  # b
        sma200_slope = 0.002 if not (cond_mask & 4) else -0.001  # c
        low_52w = 80.0 if not (cond_mask & 8) else 130.0    # d: 150 >= low*1.30
        high_52w = 165.0 if not (cond_mask & 16) else 250.0  # e: 150 >= high*0.75

        indicators = _make_indicators(
            close=close, sma50=sma50, sma200=sma200,
            sma50_slope=sma50_slope, sma200_slope=sma200_slope,
            low_52w=low_52w, high_52w=high_52w,
        )
        result = _engine.classify_stage2(indicators, _config)
        assert result.is_stage2 is False, \
            f"Expected Stage2=False with mask {cond_mask:05b}, got True"
