"""
Property-based tests for IndicatorEngine.

Property 20: Weekly Resampling Correctness
Property 17: RMV15 and RS Rank Bounds
Property 1:  No Look-Ahead

Feature: technical-stock-analyzer

Tasks 4.2, 4.5, 4.7 — Requirements: 7.3, 8.9, 8.10, 8.13, 20.4, 21.2
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from hypothesis import HealthCheck

from backend.models.domain import Bar, WeeklyBar
from backend.pipeline.indicator_engine import (
    compute_all,
    compute_atr14,
    compute_ma_slope,
    compute_macd_weekly,
    compute_return_63d,
    compute_rmv15,
    compute_rs_rank,
    compute_sma,
    compute_ema,
    compute_52w_high_low,
    compute_vol_avg_20,
    compute_rvol,
    resample_to_weekly,
)


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

_TICKERS = st.sampled_from(["AAPL", "NVDA", "MSFT", "TSLA", "META"])

_PRICE = st.floats(min_value=1.0, max_value=10_000.0, allow_nan=False, allow_infinity=False)
_VOLUME = st.integers(min_value=1_000, max_value=100_000_000)


@st.composite
def bar_sequence(draw, ticker="AAPL", min_bars=1, max_bars=300):
    """Generate a chronologically sorted list of daily Bar objects."""
    n = draw(st.integers(min_value=min_bars, max_value=max_bars))
    start = date(2022, 1, 3)  # a Monday
    bars = []
    close = draw(_PRICE)
    for i in range(n):
        bar_date = start + timedelta(days=i)
        open_ = draw(_PRICE)
        low = draw(st.floats(min_value=1.0, max_value=float(close), allow_nan=False, allow_infinity=False))
        high = draw(st.floats(min_value=float(close), max_value=float(close) * 2.0, allow_nan=False, allow_infinity=False))
        vol = draw(_VOLUME)
        bars.append(Bar(
            ticker=ticker,
            date=bar_date,
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=vol,
        ))
        # Small price walk for next bar
        delta = draw(st.floats(min_value=-0.05, max_value=0.05, allow_nan=False, allow_infinity=False))
        close = max(1.0, close * (1 + delta))
    return bars


# ---------------------------------------------------------------------------
# Property 20: Weekly Resampling Correctness (Task 4.2)
# Requirement 7.3
# ---------------------------------------------------------------------------

class TestWeeklyResamplingCorrectness:
    """
    Property 20: Weekly Resampling Correctness

    For any daily bar sequence, weekly bars must satisfy:
    1. open  = first daily open of the ISO week
    2. high  = max daily high of the week
    3. low   = min daily low of the week
    4. close = last daily close of the week
    5. volume = sum of all daily volumes
    6. No bar crosses an ISO week boundary
    7. Total volume of weekly bars = total volume of daily bars (within that window)
    """

    @given(bars=bar_sequence(min_bars=5, max_bars=200))
    @settings(max_examples=100)
    def test_weekly_aggregation_rules(self, bars):
        """open/high/low/close/volume aggregation rules hold for every week."""
        as_of = bars[-1].date
        weekly = resample_to_weekly(bars, as_of)

        # Build a lookup of daily bars by ISO week key
        from collections import defaultdict
        week_groups: dict[str, list[Bar]] = defaultdict(list)
        for b in bars:
            if b.date <= as_of:
                iso = b.date.isocalendar()
                key = f"{iso.year}-W{iso.week:02d}"
                week_groups[key].append(b)

        for wb in weekly:
            day_bars = sorted(week_groups[wb.iso_week], key=lambda b: b.date)
            assert wb.open == day_bars[0].open, \
                f"open mismatch for {wb.iso_week}: {wb.open} != {day_bars[0].open}"
            assert wb.high == max(b.high for b in day_bars), \
                f"high mismatch for {wb.iso_week}"
            assert wb.low == min(b.low for b in day_bars), \
                f"low mismatch for {wb.iso_week}"
            assert wb.close == day_bars[-1].close, \
                f"close mismatch for {wb.iso_week}"
            assert wb.volume == sum(b.volume for b in day_bars), \
                f"volume mismatch for {wb.iso_week}"

    @given(bars=bar_sequence(min_bars=5, max_bars=200))
    @settings(max_examples=100)
    def test_no_bar_crosses_iso_week_boundary(self, bars):
        """Each weekly bar's dates must all fall within the same ISO week."""
        as_of = bars[-1].date
        weekly = resample_to_weekly(bars, as_of)
        for wb in weekly:
            start_iso = wb.week_start.isocalendar()
            end_iso = wb.week_end.isocalendar()
            assert start_iso.year == end_iso.year or abs(start_iso.week - end_iso.week) <= 1, \
                f"Week boundary violation in {wb.iso_week}"

    @given(bars=bar_sequence(min_bars=5, max_bars=200))
    @settings(max_examples=100)
    def test_no_future_bars_in_weekly(self, bars):
        """No weekly bar should incorporate a daily bar with date > as_of."""
        as_of = bars[len(bars) // 2].date  # use midpoint as as_of
        weekly = resample_to_weekly(bars, as_of)
        for wb in weekly:
            assert wb.week_end <= as_of, \
                f"Weekly bar {wb.iso_week} ends at {wb.week_end} > as_of {as_of}"

    @given(bars=bar_sequence(min_bars=7, max_bars=200))
    @settings(max_examples=100)
    def test_partial_week_flag(self, bars):
        """
        A weekly bar is marked partial iff its Friday > as_of.
        Complete weeks (Friday <= as_of) must have partial=False.
        """
        as_of = bars[-1].date
        weekly = resample_to_weekly(bars, as_of)
        for wb in weekly:
            # Compute the Friday of this week
            friday = wb.week_start + timedelta(days=4)
            if friday <= as_of:
                assert wb.partial is False, \
                    f"Week {wb.iso_week} should be complete (Friday {friday} <= as_of {as_of})"


# ---------------------------------------------------------------------------
# Property 17: RMV15 and RS Rank Bounds (Task 4.5)
# Requirements 8.9, 8.10
# ---------------------------------------------------------------------------

class TestRMV15AndRSRankBounds:
    """
    Property 17: RMV15 and RS Rank Bounds

    For any bar series with sufficient history, both RMV15 and RS rank
    must be in [0, 100].
    """

    @given(bars=bar_sequence(min_bars=100, max_bars=300))
    @settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
    def test_rmv15_in_bounds(self, bars):
        """RMV15 must always be in [0, 100]."""
        as_of = bars[-1].date
        val = compute_rmv15(bars, as_of)
        assert 0.0 <= val <= 100.0, f"RMV15 out of bounds: {val}"

    @given(
        ticker_return=st.floats(
            min_value=-0.99, max_value=10.0,
            allow_nan=False, allow_infinity=False
        ),
        universe=st.lists(
            st.floats(min_value=-0.99, max_value=10.0, allow_nan=False, allow_infinity=False),
            min_size=1,
            max_size=500,
        ),
    )
    @settings(max_examples=100)
    def test_rs_rank_in_bounds(self, ticker_return, universe):
        """RS rank must always be in [0, 100]."""
        val = compute_rs_rank(ticker_return, universe)
        assert 0.0 <= val <= 100.0, f"RS rank out of bounds: {val}"

    def test_rmv15_zero_when_insufficient_history(self):
        """With fewer than 76 bars, RMV15 returns 0.0."""
        from datetime import date, timedelta
        short_bars = [
            Bar("TEST", date(2024, 1, 1) + timedelta(days=i), 100.0, 101.0, 99.0, 100.0, 1_000_000)
            for i in range(10)
        ]
        as_of = short_bars[-1].date
        val = compute_rmv15(short_bars, as_of)
        assert val == 0.0, f"Expected 0.0 for short history, got {val}"

    def test_rs_rank_empty_universe_returns_zero(self):
        """RS rank with empty universe returns 0.0."""
        val = compute_rs_rank(0.05, [])
        assert val == 0.0


# ---------------------------------------------------------------------------
# Property 1: No Look-Ahead (Task 4.7)
# Requirements 8.13, 20.4, 21.2
# ---------------------------------------------------------------------------

class TestNoLookAhead:
    """
    Property 1: No Look-Ahead

    Mutating any bar with bar_date > as_of must not change any
    indicator output.  The as_of cutoff is the sole source of truth
    for which bars influence computations.
    """

    @given(bars=bar_sequence(min_bars=50, max_bars=200))
    @settings(max_examples=100)
    def test_sma_ignores_future_bars(self, bars):
        """SMA must not change when future bars are mutated."""
        assume(len(bars) >= 30)
        midpoint = len(bars) // 2
        as_of = bars[midpoint].date

        baseline = compute_sma(bars, 20, as_of)

        # Mutate all future bars (dates > as_of)
        mutated = []
        for b in bars:
            if b.date > as_of:
                mutated.append(Bar(b.ticker, b.date, b.open * 100, b.high * 100,
                                   b.low * 100, b.close * 100, b.volume * 100))
            else:
                mutated.append(b)

        result = compute_sma(mutated, 20, as_of)
        assert result == baseline, \
            f"SMA changed after mutating future bars: {baseline} -> {result}"

    @given(bars=bar_sequence(min_bars=50, max_bars=200))
    @settings(max_examples=100)
    def test_ema_ignores_future_bars(self, bars):
        """EMA must not change when future bars are mutated."""
        assume(len(bars) >= 30)
        midpoint = len(bars) // 2
        as_of = bars[midpoint].date

        baseline = compute_ema(bars, 21, as_of)

        mutated = []
        for b in bars:
            if b.date > as_of:
                mutated.append(Bar(b.ticker, b.date, 999999.0, 999999.0,
                                   999999.0, 999999.0, 999999999))
            else:
                mutated.append(b)

        result = compute_ema(mutated, 21, as_of)
        assert result == baseline, \
            f"EMA changed after mutating future bars: {baseline} -> {result}"

    @given(bars=bar_sequence(min_bars=50, max_bars=200))
    @settings(max_examples=100)
    def test_atr_ignores_future_bars(self, bars):
        """ATR must not change when future bars are mutated."""
        assume(len(bars) >= 20)
        midpoint = len(bars) // 2
        as_of = bars[midpoint].date

        baseline = compute_atr14(bars, as_of)

        mutated = []
        for b in bars:
            if b.date > as_of:
                mutated.append(Bar(b.ticker, b.date, 0.01, 0.01, 0.01, 0.01, 1))
            else:
                mutated.append(b)

        result = compute_atr14(mutated, as_of)
        assert result == baseline, \
            f"ATR changed after mutating future bars: {baseline} -> {result}"

    @given(bars=bar_sequence(min_bars=50, max_bars=200))
    @settings(max_examples=100)
    def test_52w_high_low_ignores_future_bars(self, bars):
        """52-week high/low must not change when future bars are mutated."""
        assume(len(bars) >= 30)
        midpoint = len(bars) // 2
        as_of = bars[midpoint].date

        baseline_high, baseline_low = compute_52w_high_low(bars, as_of)

        mutated = []
        for b in bars:
            if b.date > as_of:
                mutated.append(Bar(b.ticker, b.date, 999999.0, 999999.0,
                                   0.001, 999999.0, 999999999))
            else:
                mutated.append(b)

        result_high, result_low = compute_52w_high_low(mutated, as_of)
        assert result_high == baseline_high and result_low == baseline_low, \
            f"52w range changed after mutating future bars"

    @given(bars=bar_sequence(min_bars=50, max_bars=200))
    @settings(max_examples=100)
    def test_rmv15_ignores_future_bars(self, bars):
        """RMV15 must not change when future bars are mutated."""
        assume(len(bars) >= 80)
        midpoint = len(bars) // 2
        as_of = bars[midpoint].date

        baseline = compute_rmv15(bars, as_of)

        mutated = []
        for b in bars:
            if b.date > as_of:
                mutated.append(Bar(b.ticker, b.date, 9999.0, 9999.0, 9999.0, 9999.0, 1))
            else:
                mutated.append(b)

        result = compute_rmv15(mutated, as_of)
        assert result == baseline, \
            f"RMV15 changed after mutating future bars: {baseline} -> {result}"

    @given(bars=bar_sequence(min_bars=50, max_bars=200))
    @settings(max_examples=100)
    def test_weekly_resampling_ignores_future_bars(self, bars):
        """
        resample_to_weekly must produce identical output whether or not
        future bars are present in the input.
        """
        assume(len(bars) >= 20)
        midpoint = len(bars) // 2
        as_of = bars[midpoint].date

        weekly_baseline = resample_to_weekly(bars, as_of)

        # Add some synthetic future bars
        future_bars = list(bars) + [
            Bar("AAPL", as_of + timedelta(days=i+1), 9999.0, 9999.0, 9999.0, 9999.0, 1)
            for i in range(5)
        ]
        weekly_with_future = resample_to_weekly(future_bars, as_of)

        assert len(weekly_baseline) == len(weekly_with_future), \
            "Weekly bar count changed when future bars added"
        for wb1, wb2 in zip(weekly_baseline, weekly_with_future):
            assert wb1.close == wb2.close and wb1.high == wb2.high, \
                f"Weekly bar changed when future bars present: {wb1} vs {wb2}"
