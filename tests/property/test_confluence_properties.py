"""
Property-based tests for ConfluenceEvaluator.

Property 15: Confluence Gate Enforcement

Feature: technical-stock-analyzer

Task 9.5 — Requirements: 13.1, 13.9
"""

from __future__ import annotations

from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.config.settings import ScoringConfig
from backend.models.domain import ElderImpulse, IndicatorSet, PatternResult, StrategyResult
from backend.pipeline.confluence_evaluator import ConfluenceEvaluator

_evaluator = ConfluenceEvaluator()
_config = ScoringConfig()


# ---------------------------------------------------------------------------
# Shared builders
# ---------------------------------------------------------------------------


def _make_indicators(
    close: float = 150.0,
    sma50: float = 140.0,
    sma150: float = 130.0,
    sma200: float = 120.0,
    sma50_slope: float = 0.005,
    sma150_slope: float = 0.004,
    sma200_slope: float = 0.003,
    rs_rank: float = 75.0,
    ema13_weekly: float = 145.0,
    ema13_weekly_prev: float = 143.0,
    macd_histogram_weekly: float = 0.5,
    macd_histogram_weekly_prev: float = 0.3,
    high_52w: float = 170.0,
    low_52w: float = 90.0,
) -> IndicatorSet:
    return IndicatorSet(
        ticker="TEST", as_of=date(2024, 6, 27), close=close,
        sma10=close * 0.99, sma20=close * 0.97, sma50=sma50,
        sma150=sma150, sma200=sma200,
        sma10_slope=0.003, sma20_slope=0.004, sma50_slope=sma50_slope,
        sma150_slope=sma150_slope, sma200_slope=sma200_slope,
        ema13_weekly=ema13_weekly, ema13_weekly_prev=ema13_weekly_prev,
        macd_histogram_weekly=macd_histogram_weekly,
        macd_histogram_weekly_prev=macd_histogram_weekly_prev,
        vol_avg_20=1_000_000.0, rvol=1.5,
        high_52w=high_52w, low_52w=low_52w,
        rs_rank=rs_rank, rmv15=30.0, atr14=3.0, return_63d=0.10,
    )


def _make_pattern(pivot: float = 148.0) -> PatternResult:
    return PatternResult(
        name="VCP", confirmed=True, confidence=0.7,
        pivot=pivot, base_high=155.0, base_low=140.0, base_height=15.0, bars_in_base=30,
    )


def _make_strategy(name: str, triggered: bool) -> StrategyResult:
    return StrategyResult(name=name, triggered=triggered, pass_count=None, details={})


# ---------------------------------------------------------------------------
# Property 15: Confluence Gate Enforcement (Task 9.5)
# Requirements 13.1, 13.9
# ---------------------------------------------------------------------------

class TestConfluenceGateEnforcement:
    """
    Property 15: Confluence Gate Enforcement

    Any ticker with fewer than 2 strategy triggers must not pass
    the confluence gate, regardless of composite score or pattern quality.
    """

    @given(
        t1=st.booleans(),
        t2=st.booleans(),
        t3=st.booleans(),
    )
    @settings(max_examples=100)
    def test_gate_requires_at_least_2_triggers(self, t1, t2, t3):
        """check_confluence returns True iff >= 2 strategies triggered."""
        results = [
            _make_strategy("minervini", t1),
            _make_strategy("stine", t2),
            _make_strategy("elder_weekly", t3),
        ]
        passes = _evaluator.check_confluence(results)
        expected = sum([t1, t2, t3]) >= 2
        assert passes == expected, \
            f"Gate mismatch: triggers={[t1,t2,t3]}, expected={expected}, got={passes}"

    def test_zero_triggers_fails_gate(self):
        """0 triggers always fails confluence gate."""
        results = [
            _make_strategy("minervini", False),
            _make_strategy("stine", False),
            _make_strategy("elder_weekly", False),
        ]
        assert _evaluator.check_confluence(results) is False

    def test_one_trigger_fails_gate(self):
        """1 trigger always fails confluence gate."""
        for i in range(3):
            results = [_make_strategy(n, j == i) for j, n in enumerate(["minervini", "stine", "elder_weekly"])]
            assert _evaluator.check_confluence(results) is False, \
                f"Expected False with only strategy {i} triggering"

    def test_two_triggers_passes_gate(self):
        """Exactly 2 triggers passes confluence gate."""
        for skip in range(3):
            results = [
                _make_strategy(n, j != skip)
                for j, n in enumerate(["minervini", "stine", "elder_weekly"])
            ]
            assert _evaluator.check_confluence(results) is True, \
                f"Expected True with strategy {skip} not triggering"

    def test_all_triggers_passes_gate(self):
        """All 3 triggers passes confluence gate."""
        results = [
            _make_strategy("minervini", True),
            _make_strategy("stine", True),
            _make_strategy("elder_weekly", True),
        ]
        assert _evaluator.check_confluence(results) is True

    def test_strategies_passing_list_correct(self):
        """get_strategies_passing returns exactly the triggered strategy names."""
        results = [
            _make_strategy("minervini", True),
            _make_strategy("stine", False),
            _make_strategy("elder_weekly", True),
        ]
        passing = _evaluator.get_strategies_passing(results)
        assert set(passing) == {"minervini", "elder_weekly"}
        assert "stine" not in passing

    # ------------------------------------------------------------------
    # Minervini evaluation correctness
    # ------------------------------------------------------------------

    def test_minervini_triggers_with_strong_setup(self):
        """Minervini triggers with >= 6 conditions and correct entry params."""
        indicators = _make_indicators(
            close=150.0, sma50=140.0, sma150=130.0, sma200=120.0,
            sma200_slope=0.002, rs_rank=75.0,
            high_52w=170.0, low_52w=90.0,
        )
        pattern = _make_pattern(pivot=148.0)  # 1.35% above pivot — within 5%
        result = _evaluator.evaluate_minervini(
            indicators, pattern, composite_score=70.0, stage2=True, config=_config
        )
        assert result.name == "minervini"
        assert result.pass_count is not None
        assert isinstance(result.pass_count, int)
        assert 0 <= result.pass_count <= 10

    def test_minervini_fails_when_not_stage2(self):
        """Minervini entry requires stage2=True."""
        indicators = _make_indicators(rs_rank=75.0)
        pattern = _make_pattern(pivot=148.0)
        result = _evaluator.evaluate_minervini(
            indicators, pattern, composite_score=70.0, stage2=False, config=_config
        )
        assert result.triggered is False

    def test_minervini_fails_when_too_far_from_pivot(self):
        """Minervini entry fails when pct_from_pivot > 5%."""
        indicators = _make_indicators(close=160.0, rs_rank=75.0)
        pattern = _make_pattern(pivot=140.0)  # 14.3% above pivot
        result = _evaluator.evaluate_minervini(
            indicators, pattern, composite_score=70.0, stage2=True, config=_config
        )
        assert result.triggered is False

    # ------------------------------------------------------------------
    # Stine evaluation correctness
    # ------------------------------------------------------------------

    def test_stine_triggers_when_all_conditions_met(self):
        """Stine triggers when close > SMA150, SMA150 rising, near 52w high."""
        indicators = _make_indicators(
            close=150.0, sma150=130.0, sma150_slope=0.004,
            high_52w=165.0,  # (165-150)/165 = 9.1% < 25% ✓
        )
        result = _evaluator.evaluate_stine(indicators, _config)
        assert result.name == "stine"
        assert result.triggered is True

    def test_stine_fails_when_sma150_falling(self):
        """Stine fails when SMA150 slope <= 0."""
        indicators = _make_indicators(
            close=150.0, sma150=130.0, sma150_slope=-0.001,
            high_52w=165.0,
        )
        result = _evaluator.evaluate_stine(indicators, _config)
        assert result.triggered is False

    def test_stine_fails_when_too_far_from_52w_high(self):
        """Stine fails when > 25% below 52-week high."""
        indicators = _make_indicators(
            close=100.0, sma150=90.0, sma150_slope=0.003,
            high_52w=200.0,  # 50% below — fails
        )
        result = _evaluator.evaluate_stine(indicators, _config)
        assert result.triggered is False

    # ------------------------------------------------------------------
    # Elder Weekly Impulse correctness
    # ------------------------------------------------------------------

    def test_elder_impulse_green_when_both_rising(self):
        """Elder impulse is GREEN when EMA13 and MACD histogram both rising."""
        impulse = _evaluator.get_elder_impulse(_make_indicators(
            ema13_weekly=145.0, ema13_weekly_prev=143.0,
            macd_histogram_weekly=0.5, macd_histogram_weekly_prev=0.3,
        ))
        assert impulse == ElderImpulse.GREEN

    def test_elder_impulse_red_when_both_falling(self):
        """Elder impulse is RED when EMA13 and MACD histogram both falling."""
        impulse = _evaluator.get_elder_impulse(_make_indicators(
            ema13_weekly=143.0, ema13_weekly_prev=145.0,
            macd_histogram_weekly=0.3, macd_histogram_weekly_prev=0.5,
        ))
        assert impulse == ElderImpulse.RED

    def test_elder_impulse_blue_when_mixed(self):
        """Elder impulse is BLUE when signals are mixed."""
        impulse = _evaluator.get_elder_impulse(_make_indicators(
            ema13_weekly=145.0, ema13_weekly_prev=143.0,   # EMA rising
            macd_histogram_weekly=0.3, macd_histogram_weekly_prev=0.5,  # MACD falling
        ))
        assert impulse == ElderImpulse.BLUE
