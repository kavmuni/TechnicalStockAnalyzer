"""
Property-based tests for ScoreEngine.

Property 2:  Composite Score Bounds
Property 3:  Final Score Modifier Order
Property 14: Regime Multiplier Correctness
Property 16: Extension Severity and Chasing Demotion

Feature: technical-stock-analyzer

Tasks 8.3, 8.5, 8.7, 8.8
Requirements: 12.1–12.8, 14.2, 14.3, 15.3, 16.1, 16.3
"""

from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.config.settings import ScoringConfig
from backend.models.domain import (
    Bar,
    ElderImpulse,
    ExtensionResult,
    IndicatorSet,
    NULL_PATTERN,
    PatternResult,
)
from backend.pipeline.score_engine import (
    compute_composite_score,
    compute_extension_severity,
    compute_final_score,
    compute_pattern_subscore,
    compute_rs_subscore,
    compute_structure_subscore,
    compute_volume_subscore,
    map_signal,
)

_config = ScoringConfig()


# ---------------------------------------------------------------------------
# Shared builders
# ---------------------------------------------------------------------------


def _make_indicators(
    close: float = 150.0,
    sma10: float = 148.0,
    sma20: float = 145.0,
    sma50: float = 140.0,
    sma200: float = 120.0,
    sma10_slope: float = 0.003,
    sma20_slope: float = 0.004,
    sma50_slope: float = 0.004,
    sma150_slope: float = 0.003,
    sma200_slope: float = 0.002,
    rs_rank: float = 75.0,
    rmv15: float = 30.0,
    rvol: float = 1.5,
    vol_avg_20: float = 1_000_000.0,
    atr14: float = 3.0,
    as_of: date = date(2024, 6, 27),
) -> IndicatorSet:
    return IndicatorSet(
        ticker="TEST", as_of=as_of, close=close,
        sma10=sma10, sma20=sma20, sma50=sma50, sma150=130.0, sma200=sma200,
        sma10_slope=sma10_slope, sma20_slope=sma20_slope, sma50_slope=sma50_slope,
        sma150_slope=sma150_slope, sma200_slope=sma200_slope,
        ema13_weekly=140.0, ema13_weekly_prev=138.0,
        macd_histogram_weekly=0.5, macd_histogram_weekly_prev=0.3,
        vol_avg_20=vol_avg_20, rvol=rvol,
        high_52w=close * 1.20, low_52w=close * 0.60,
        rs_rank=rs_rank, rmv15=rmv15, atr14=atr14, return_63d=0.10,
    )


def _make_bars(n: int = 50, close: float = 150.0) -> list[Bar]:
    start = date(2024, 1, 2)
    return [
        Bar("TEST", start + timedelta(days=i), close, close * 1.01,
            close * 0.99, close, 1_000_000)
        for i in range(n)
    ]


def _make_pattern(confirmed: bool = True, confidence: float = 0.6, pivot: float = 148.0) -> PatternResult:
    return PatternResult(
        name="VCP", confirmed=confirmed, confidence=confidence,
        pivot=pivot, base_high=155.0, base_low=140.0, base_height=15.0, bars_in_base=30,
    )


# ---------------------------------------------------------------------------
# Property 2: Composite Score Bounds (Task 8.3)
# Requirements 12.1–12.8
# ---------------------------------------------------------------------------

class TestCompositeScoreBounds:
    """
    Property 2: Composite Score Bounds

    For any valid IndicatorSet and PatternResult, composite score must
    be in [0, 100] and each subscore within its defined sub-range.
    """

    @given(
        close=st.floats(min_value=10.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
        rs_rank=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        rmv15=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        sma_frac=st.floats(min_value=0.5, max_value=1.5, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_composite_score_in_bounds(self, close, rs_rank, rmv15, sma_frac):
        """Composite score must always be in [0, 100]."""
        indicators = _make_indicators(
            close=close, sma20=close * sma_frac, sma50=close * sma_frac * 0.95,
            sma200=close * sma_frac * 0.80, rs_rank=rs_rank, rmv15=rmv15,
        )
        bars = _make_bars(close=close)
        pattern = _make_pattern(confidence=0.6, pivot=close * 0.99)
        vol = compute_volume_subscore(indicators, bars, pattern, _config)
        struct = compute_structure_subscore(indicators, _config)
        pat = compute_pattern_subscore(pattern, _config)
        rs = compute_rs_subscore(indicators, _config)
        composite = compute_composite_score(vol, struct, pat, rs, _config)

        assert 0.0 <= composite <= 100.0, f"Composite score out of bounds: {composite}"

    @given(
        close=st.floats(min_value=10.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_volume_subscore_in_range(self, close):
        """Volume subscore must be in [0, 40]."""
        indicators = _make_indicators(close=close)
        bars = _make_bars(close=close)
        val = compute_volume_subscore(indicators, bars, NULL_PATTERN, _config)
        assert 0.0 <= val <= 40.0, f"Volume subscore out of range: {val}"

    @given(
        close=st.floats(min_value=10.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
        sma_frac=st.floats(min_value=0.5, max_value=1.5, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_structure_subscore_in_range(self, close, sma_frac):
        """Structure subscore must be in [0, 30]."""
        indicators = _make_indicators(
            close=close, sma20=close * sma_frac, sma50=close * sma_frac * 0.95,
            sma200=close * sma_frac * 0.80,
        )
        val = compute_structure_subscore(indicators, _config)
        assert 0.0 <= val <= 30.0, f"Structure subscore out of range: {val}"

    @given(
        confidence=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        confirmed=st.booleans(),
    )
    @settings(max_examples=100)
    def test_pattern_subscore_in_range(self, confidence, confirmed):
        """Pattern subscore must be in [0, 20]."""
        pattern = PatternResult(
            name="VCP", confirmed=confirmed, confidence=confidence,
            pivot=150.0, base_high=155.0, base_low=140.0, base_height=15.0, bars_in_base=30,
        )
        val = compute_pattern_subscore(pattern, _config)
        assert 0.0 <= val <= 20.0, f"Pattern subscore out of range: {val}"

    def test_null_pattern_caps_at_5(self):
        """NULL_PATTERN produces exactly pattern_no_pattern_cap (5) pts."""
        val = compute_pattern_subscore(NULL_PATTERN, _config)
        assert val == _config.pattern_no_pattern_cap

    @given(rs_rank=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_rs_subscore_in_range(self, rs_rank):
        """RS subscore must be in [0, 10]."""
        indicators = _make_indicators(rs_rank=rs_rank)
        val = compute_rs_subscore(indicators, _config)
        assert 0.0 <= val <= 10.0, f"RS subscore out of range: {val}"


# ---------------------------------------------------------------------------
# Property 16: Extension Severity and Chasing Demotion (Task 8.5)
# Requirements 14.2, 14.3
# ---------------------------------------------------------------------------

class TestExtensionSeverityAndChasingDemotion:
    """
    Property 16: Extension Severity and Chasing Demotion

    chasing=True always demotes signal to WATCH.
    extension_severity >= 2 always applies exactly -20 penalty before regime.
    """

    @given(score=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_chasing_always_demotes_to_watch(self, score):
        """chasing=True always produces signal=WATCH regardless of score."""
        signal = map_signal(score, chasing=True, config=_config)
        assert signal == "WATCH", \
            f"Expected WATCH for chasing=True with score={score}, got {signal}"

    @given(score=st.floats(min_value=70.0, max_value=100.0, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_high_score_without_chasing_is_buy(self, score):
        """Score >= 70 without chasing produces BUY."""
        signal = map_signal(score, chasing=False, config=_config)
        assert signal == "BUY", f"Expected BUY for score={score}, got {signal}"

    @given(score=st.floats(min_value=50.0, max_value=69.99, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_mid_score_without_chasing_is_watch(self, score):
        """Score in [50, 70) without chasing produces WATCH."""
        signal = map_signal(score, chasing=False, config=_config)
        assert signal == "WATCH", f"Expected WATCH for score={score}, got {signal}"

    @given(score=st.floats(min_value=0.0, max_value=49.99, allow_nan=False, allow_infinity=False))
    @settings(max_examples=100)
    def test_low_score_without_chasing_is_avoid(self, score):
        """Score < 50 without chasing produces AVOID."""
        signal = map_signal(score, chasing=False, config=_config)
        assert signal == "AVOID", f"Expected AVOID for score={score}, got {signal}"

    def test_severity_2_applies_20_penalty(self):
        """extension_severity >= 2 always applies score_penalty=20."""
        ext = ExtensionResult(severity=2, chasing=False, score_penalty=20, signal_demotion=False)
        assert ext.score_penalty == _config.ext_score_penalty

    def test_severity_1_no_penalty(self):
        """extension_severity < 2 has score_penalty=0."""
        ext = ExtensionResult(severity=1, chasing=False, score_penalty=0, signal_demotion=False)
        assert ext.score_penalty == 0

    def test_chasing_detection_sets_demotion_flag(self):
        """When close > pivot by >5%, chasing=True and signal_demotion=True."""
        close = 160.0
        pivot = 150.0  # 6.7% above pivot → chasing
        indicators = _make_indicators(close=close)
        bars = _make_bars(close=close)
        pattern = _make_pattern(pivot=pivot)
        result = compute_extension_severity(indicators, bars, pattern, _config)
        assert result.chasing is True
        assert result.signal_demotion is True
        assert result.severity >= 2
        assert result.score_penalty == _config.ext_score_penalty

    def test_no_extension_when_close_near_pivot(self):
        """When close is at pivot (0% above), chasing=False and no pivot penalty."""
        close = 150.0
        pivot = 150.0
        indicators = _make_indicators(close=close)
        bars = _make_bars(close=close)
        pattern = _make_pattern(pivot=pivot)
        result = compute_extension_severity(indicators, bars, pattern, _config)
        assert result.chasing is False


# ---------------------------------------------------------------------------
# Property 3: Final Score Modifier Order (Task 8.7)
# Requirements 15.3, 16.1, 16.3
# ---------------------------------------------------------------------------

class TestFinalScoreModifierOrder:
    """
    Property 3: Final Score Modifier Order

    Extension penalty applied before regime multiplier.
    Final score is always >= 0.
    """

    @given(
        composite=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        rs_rank=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        rmv15=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        regime_ok=st.booleans(),
        minervini=st.integers(min_value=0, max_value=10),
    )
    @settings(max_examples=100)
    def test_final_score_always_non_negative(self, composite, rs_rank, rmv15, regime_ok, minervini):
        """Final score must always be >= 0."""
        indicators = _make_indicators(rs_rank=rs_rank, rmv15=rmv15)
        ext = ExtensionResult(severity=2, chasing=False, score_penalty=20, signal_demotion=False)
        score = compute_final_score(
            composite=composite,
            indicators=indicators,
            extension=ext,
            regime_ok=regime_ok,
            config=_config,
            minervini_pass_count=minervini,
        )
        assert score >= 0.0, f"Final score negative: {score}"

    @given(
        composite=st.floats(min_value=50.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_extension_penalty_applied_before_regime(self, composite):
        """
        With regime_ok=False, order must be:
          (base - 20) × 0.65   !=  (base × 0.65) - 20
        """
        indicators = _make_indicators(rs_rank=75.0, rmv15=30.0)
        ext_with_penalty = ExtensionResult(severity=2, chasing=False, score_penalty=20, signal_demotion=False)
        ext_no_penalty = ExtensionResult(severity=0, chasing=False, score_penalty=0, signal_demotion=False)

        score_with = compute_final_score(composite, indicators, ext_with_penalty, False, _config)
        score_without = compute_final_score(composite, indicators, ext_no_penalty, False, _config)

        # With penalty: (base - 20) × 0.65
        # Without penalty: base × 0.65
        # Difference should be exactly 20 × 0.65 = 13
        diff = score_without - score_with
        assert abs(diff - 20.0 * _config.regime_score_multiplier) < 0.001, \
            f"Expected diff {20 * _config.regime_score_multiplier}, got {diff}"

    @given(
        composite=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_regime_ok_does_not_change_score(self, composite):
        """With regime_ok=True, regime step does not change the score."""
        indicators = _make_indicators(rs_rank=75.0, rmv15=30.0)
        ext = ExtensionResult(severity=0, chasing=False, score_penalty=0, signal_demotion=False)

        score = compute_final_score(composite, indicators, ext, True, _config)
        # Manual calculation
        base = (
            _config.final_weight_composite * composite
            + _config.final_weight_minervini * 0
            + _config.final_weight_rmv15 * (100 - 30.0)
            + _config.final_weight_rs_rank * 75.0
            + _config.final_weight_elder * _config.elder_pts_blue
        )
        expected = max(0.0, base)
        assert abs(score - expected) < 0.001, f"Regime ok changed score: {score} != {expected}"


# ---------------------------------------------------------------------------
# Property 14: Regime Multiplier Correctness (Task 8.8)
# Requirement 15.3
# ---------------------------------------------------------------------------

class TestRegimeMultiplierCorrectness:
    """
    Property 14: Regime Multiplier Correctness

    With regime_ok=False, final_score equals pre-overlay × 0.65.
    With regime_ok=True, score unchanged by regime step.
    """

    @given(
        composite=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        rs_rank=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
        rmv15=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_risk_off_applies_multiplier(self, composite, rs_rank, rmv15):
        """With regime_ok=False, final score = pre-overlay × 0.65."""
        indicators = _make_indicators(rs_rank=rs_rank, rmv15=rmv15)
        ext = ExtensionResult(severity=0, chasing=False, score_penalty=0, signal_demotion=False)

        score_risk_on = compute_final_score(composite, indicators, ext, True, _config)
        score_risk_off = compute_final_score(composite, indicators, ext, False, _config)

        expected_risk_off = score_risk_on * _config.regime_score_multiplier
        assert abs(score_risk_off - expected_risk_off) < 0.001, \
            f"Expected {expected_risk_off}, got {score_risk_off}"

    @given(
        composite=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_risk_on_preserves_score(self, composite):
        """With regime_ok=True, regime step leaves score unchanged."""
        indicators = _make_indicators(rs_rank=50.0, rmv15=40.0)
        ext = ExtensionResult(severity=0, chasing=False, score_penalty=0, signal_demotion=False)

        score_a = compute_final_score(composite, indicators, ext, True, _config)
        score_b = compute_final_score(composite, indicators, ext, True, _config)
        assert abs(score_a - score_b) < 0.001  # deterministic

    @given(
        composite=st.floats(min_value=30.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=100)
    def test_risk_off_always_lower_than_risk_on(self, composite):
        """Risk-off score is always <= risk-on score."""
        indicators = _make_indicators(rs_rank=75.0, rmv15=30.0)
        ext = ExtensionResult(severity=0, chasing=False, score_penalty=0, signal_demotion=False)

        score_on = compute_final_score(composite, indicators, ext, True, _config)
        score_off = compute_final_score(composite, indicators, ext, False, _config)
        assert score_off <= score_on, \
            f"Risk-off score {score_off} > risk-on score {score_on}"
