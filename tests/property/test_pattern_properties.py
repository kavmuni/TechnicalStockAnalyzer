"""
Property-based tests for PatternDetector.

Property 4: Pattern Confidence Bounds
Property 5: Pattern Priority Selection

Feature: technical-stock-analyzer

Tasks 7.6, 7.7 — Requirements: 11.2, 11.4, 11.7, 11.10, 11.13
"""

from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given, settings, assume
from hypothesis import strategies as st

from backend.models.domain import Bar, IndicatorSet, NULL_PATTERN, PatternResult
from backend.pipeline.pattern_detector import (
    PatternDetector,
    detect_darvas_box,
    detect_flat_base,
    detect_tight_flag,
    detect_vcp,
    select_best_pattern,
)


# ---------------------------------------------------------------------------
# Shared strategies and helpers
# ---------------------------------------------------------------------------

_detector = PatternDetector()


def _make_indicators(
    close: float = 150.0,
    vol_avg_20: float = 1_000_000.0,
    rvol: float = 1.5,
    as_of: date = date(2024, 6, 27),
) -> IndicatorSet:
    return IndicatorSet(
        ticker="TEST",
        as_of=as_of,
        close=close,
        sma10=close * 0.98,
        sma20=close * 0.96,
        sma50=close * 0.93,
        sma150=close * 0.88,
        sma200=close * 0.85,
        sma10_slope=0.002,
        sma20_slope=0.003,
        sma50_slope=0.004,
        sma150_slope=0.003,
        sma200_slope=0.002,
        ema13_weekly=close * 0.95,
        ema13_weekly_prev=close * 0.94,
        macd_histogram_weekly=0.5,
        macd_histogram_weekly_prev=0.3,
        vol_avg_20=vol_avg_20,
        rvol=rvol,
        high_52w=close * 1.20,
        low_52w=close * 0.60,
        rs_rank=75.0,
        rmv15=30.0,
        atr14=close * 0.02,
        return_63d=0.12,
    )


def _flat_bars(n: int, close: float = 150.0, vol: int = 500_000) -> list[Bar]:
    """Generate n bars with nearly flat price (good for FlatBase detection)."""
    bars = []
    start = date(2024, 1, 2)
    for i in range(n):
        d = start + timedelta(days=i)
        # Alternate between slightly above/below to create tight range
        c = close * (1.01 if i % 2 == 0 else 0.99)
        bars.append(Bar("TEST", d, c * 0.995, c * 1.005, c * 0.99, c,
                        vol * (2 if i < n // 2 else 1)))  # higher vol in first half
    return bars


@st.composite
def bar_sequence_strategy(draw, min_bars=5, max_bars=150):
    """Generate a valid list of Bar objects."""
    n = draw(st.integers(min_value=min_bars, max_value=max_bars))
    start = date(2022, 1, 3)
    bars = []
    close = draw(st.floats(min_value=10.0, max_value=1000.0, allow_nan=False, allow_infinity=False))
    for i in range(n):
        d = start + timedelta(days=i)
        delta = draw(st.floats(min_value=-0.03, max_value=0.03, allow_nan=False, allow_infinity=False))
        close = max(1.0, close * (1 + delta))
        bars.append(Bar("TEST", d, close * 0.99, close * 1.01, close * 0.98, close,
                        draw(st.integers(min_value=10_000, max_value=10_000_000))))
    return bars


# ---------------------------------------------------------------------------
# Property 4: Pattern Confidence Bounds (Task 7.6)
# Requirements 11.4, 11.7, 11.10, 11.13
# ---------------------------------------------------------------------------

class TestPatternConfidenceBounds:
    """
    Property 4: Pattern Confidence Bounds

    For any bar history, confidence from all four detectors must be
    in [0.0, 1.0].  clamp01 is the outermost operation in each formula.
    """

    @given(bars=bar_sequence_strategy(min_bars=5, max_bars=150))
    @settings(max_examples=100)
    def test_vcp_confidence_in_bounds(self, bars):
        """VCP confidence must always be in [0.0, 1.0]."""
        as_of = bars[-1].date
        indicators = _make_indicators(close=bars[-1].close, as_of=as_of)
        result = detect_vcp(bars, indicators)
        assert 0.0 <= result.confidence <= 1.0, \
            f"VCP confidence out of bounds: {result.confidence}"

    @given(bars=bar_sequence_strategy(min_bars=5, max_bars=150))
    @settings(max_examples=100)
    def test_flat_base_confidence_in_bounds(self, bars):
        """Flat Base confidence must always be in [0.0, 1.0]."""
        as_of = bars[-1].date
        indicators = _make_indicators(close=bars[-1].close, as_of=as_of)
        result = detect_flat_base(bars, indicators)
        assert 0.0 <= result.confidence <= 1.0, \
            f"FlatBase confidence out of bounds: {result.confidence}"

    @given(bars=bar_sequence_strategy(min_bars=5, max_bars=150))
    @settings(max_examples=100)
    def test_darvas_box_confidence_in_bounds(self, bars):
        """Darvas Box confidence must always be in [0.0, 1.0]."""
        as_of = bars[-1].date
        indicators = _make_indicators(close=bars[-1].close, as_of=as_of)
        result = detect_darvas_box(bars, indicators)
        assert 0.0 <= result.confidence <= 1.0, \
            f"DarvasBox confidence out of bounds: {result.confidence}"

    @given(bars=bar_sequence_strategy(min_bars=5, max_bars=150))
    @settings(max_examples=100)
    def test_tight_flag_confidence_in_bounds(self, bars):
        """Tight Flag confidence must always be in [0.0, 1.0]."""
        as_of = bars[-1].date
        indicators = _make_indicators(close=bars[-1].close, as_of=as_of)
        result = detect_tight_flag(bars, indicators)
        assert 0.0 <= result.confidence <= 1.0, \
            f"TightFlag confidence out of bounds: {result.confidence}"

    @given(bars=bar_sequence_strategy(min_bars=5, max_bars=150))
    @settings(max_examples=100)
    def test_null_pattern_has_zero_confidence(self, bars):
        """NULL_PATTERN sentinel always has confidence 0.0."""
        assert NULL_PATTERN.confidence == 0.0
        assert NULL_PATTERN.name is None

    def test_all_detectors_return_valid_confidence_on_flat_bars(self):
        """All detectors return [0,1] confidence on known flat-base input."""
        bars = _flat_bars(60, close=150.0)
        indicators = _make_indicators(close=150.0, as_of=bars[-1].date)
        for fn in [detect_vcp, detect_flat_base, detect_darvas_box, detect_tight_flag]:
            r = fn(bars, indicators)
            assert 0.0 <= r.confidence <= 1.0, \
                f"{fn.__name__} returned confidence {r.confidence}"


# ---------------------------------------------------------------------------
# Property 5: Pattern Priority Selection (Task 7.7)
# Requirement 11.2
# ---------------------------------------------------------------------------

class TestPatternPrioritySelection:
    """
    Property 5: Pattern Priority Selection

    If VCP confidence >= 0.4, VCP is always selected regardless of
    other patterns' confidences.
    """

    @given(
        vcp_conf=st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False),
        other_conf=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_vcp_wins_when_confidence_above_threshold(self, vcp_conf, other_conf):
        """VCP is always selected when its confidence >= 0.4."""
        vcp = PatternResult("VCP", True, vcp_conf, 150.0, 155.0, 140.0, 15.0, 30)
        flat = PatternResult("FlatBase", True, other_conf, 150.0, 155.0, 140.0, 15.0, 30)
        darvas = PatternResult("DarvasBox", True, other_conf, 150.0, 155.0, 140.0, 15.0, 15)
        flag = PatternResult("TightFlag", True, other_conf, 150.0, 155.0, 140.0, 15.0, 10)

        result = select_best_pattern([vcp, flat, darvas, flag])
        assert result.name == "VCP", \
            f"Expected VCP with conf {vcp_conf}, got {result.name} with conf {result.confidence}"

    @given(
        vcp_conf=st.floats(min_value=0.0, max_value=0.399, allow_nan=False, allow_infinity=False),
        darvas_conf=st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_darvas_wins_when_vcp_below_threshold(self, vcp_conf, darvas_conf):
        """When VCP < 0.4 and DarvasBox >= 0.4, DarvasBox wins over FlatBase/TightFlag."""
        vcp = PatternResult("VCP", False, vcp_conf, None, None, None, None, None)
        darvas = PatternResult("DarvasBox", True, darvas_conf, 150.0, 155.0, 140.0, 15.0, 15)
        flat = PatternResult("FlatBase", True, darvas_conf * 0.99, 150.0, 155.0, 140.0, 15.0, 30)

        result = select_best_pattern([vcp, darvas, flat])
        assert result.name == "DarvasBox", \
            f"Expected DarvasBox, got {result.name}"

    def test_null_pattern_returned_when_all_below_threshold(self):
        """Returns NULL_PATTERN when all confidences < 0.4."""
        results = [
            PatternResult("VCP", False, 0.39, None, None, None, None, None),
            PatternResult("FlatBase", False, 0.20, None, None, None, None, None),
            PatternResult("DarvasBox", False, 0.10, None, None, None, None, None),
            PatternResult("TightFlag", False, 0.05, None, None, None, None, None),
        ]
        result = select_best_pattern(results)
        assert result.name is None
        assert result.confidence == 0.0

    def test_empty_input_returns_null_pattern(self):
        """Empty pattern list returns NULL_PATTERN."""
        result = select_best_pattern([])
        assert result.name is None

    @given(
        conf_a=st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False),
        conf_b=st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_priority_order_respected_vcp_over_flatbase(self, conf_a, conf_b):
        """VCP always beats FlatBase regardless of confidence values."""
        vcp = PatternResult("VCP", True, conf_a, 150.0, 155.0, 140.0, 15.0, 30)
        flat = PatternResult("FlatBase", True, conf_b, 150.0, 155.0, 140.0, 15.0, 30)
        result = select_best_pattern([flat, vcp])  # order reversed in input
        assert result.name == "VCP"

    @given(
        conf_a=st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False),
        conf_b=st.floats(min_value=0.4, max_value=1.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_priority_order_flatbase_over_tightflag(self, conf_a, conf_b):
        """FlatBase always beats TightFlag when both >= 0.4."""
        flat = PatternResult("FlatBase", True, conf_a, 150.0, 155.0, 140.0, 15.0, 30)
        flag = PatternResult("TightFlag", True, conf_b, 150.0, 155.0, 140.0, 15.0, 10)
        result = select_best_pattern([flag, flat])
        assert result.name == "FlatBase"

    def test_detector_detect_all_returns_valid_pattern(self):
        """detect_all() on real flat bars returns a valid PatternResult."""
        bars = _flat_bars(50, close=150.0)
        indicators = _make_indicators(close=150.0, as_of=bars[-1].date)
        result = _detector.detect_all(bars, indicators)
        assert 0.0 <= result.confidence <= 1.0
        if result.name is not None:
            assert result.name in ("VCP", "FlatBase", "DarvasBox", "TightFlag")
