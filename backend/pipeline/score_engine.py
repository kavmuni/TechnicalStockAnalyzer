"""
ScoreEngine — composite score, extension guardrail, final ranking score.

All weights and thresholds are sourced from ScoringConfig.
No magic numbers appear in business logic.

Composite score = 0.40×volume + 0.30×structure + 0.20×pattern + 0.10×rs

Final score = 0.40×composite + 0.20×(minervini_pass_count×10)
            + 0.15×(100−rmv15) + 0.15×rs_rank + 0.10×elder_weekly_points

Modifier order (Requirement 16.3):
  1. Extension penalty (−20 if severity >= 2)
  2. Regime multiplier (×0.65 if risk_off)

Tasks 8.1–8.6 — Requirements: 12.1–12.10, 14.1–14.4, 15.3, 16.1–16.3
"""

from __future__ import annotations

from typing import Sequence

from backend.config.settings import ScoringConfig
from backend.models.domain import (
    Bar,
    ElderImpulse,
    ExtensionResult,
    IndicatorSet,
    PatternResult,
    SubScores,
)
from backend.pipeline.indicator_engine import _filter_as_of


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


# ---------------------------------------------------------------------------
# Task 8.1 — Volume, Structure, RS subscores
# Requirements 12.2–12.6, 12.8
# ---------------------------------------------------------------------------


def compute_volume_subscore(
    indicators: IndicatorSet,
    bars: Sequence[Bar],
    pattern: PatternResult,
    config: ScoringConfig,
) -> float:
    """
    Volume subscore (0–40).

    Components:
      volume_trend   (0–15): clamp01(avg_vol[-10:] / avg_vol[-20:-10] − 1) × 15
      breakout_vol   (0–15): (today_vol / vol_avg_20) scaled linearly to 2.0× = 15
      base_dryup     (0–10): clamp01(1 − avg_vol_second_half / avg_vol_first_half) × 10
                             over last ~40 base bars
    """
    filtered = _filter_as_of(bars, indicators.as_of)
    if len(filtered) < 20:
        return 0.0

    vols = [b.volume for b in filtered]

    # Volume trend: recent 10 vs prior 10
    recent_10 = sum(vols[-10:]) / 10.0
    prior_10 = sum(vols[-20:-10]) / 10.0 if len(vols) >= 20 else recent_10
    vol_trend = (
        _clamp01(recent_10 / prior_10 - 1.0) * config.vol_trend_max
        if prior_10 > 0 else 0.0
    )

    # Breakout volume: today's volume vs 20-day average
    today_vol = filtered[-1].volume
    vol_avg_20 = indicators.vol_avg_20
    breakout_ratio = today_vol / vol_avg_20 if vol_avg_20 > 0 else 0.0
    breakout_vol = min(
        (breakout_ratio / config.breakout_vol_scale_factor) * config.breakout_vol_max,
        config.breakout_vol_max,
    )

    # Base dryup: last ~40 bars
    base_window = filtered[-40:] if len(filtered) >= 40 else filtered
    half = len(base_window) // 2
    if half > 0:
        first_half_vol = sum(b.volume for b in base_window[:half]) / half
        second_half_vol = sum(b.volume for b in base_window[half:]) / max(len(base_window) - half, 1)
        base_dryup = (
            _clamp01(1.0 - second_half_vol / first_half_vol) * config.base_dryup_max
            if first_half_vol > 0 else 0.0
        )
    else:
        base_dryup = 0.0

    return vol_trend + breakout_vol + base_dryup


def compute_structure_subscore(
    indicators: IndicatorSet, config: ScoringConfig
) -> float:
    """
    Structure subscore (0–30).

    Points awarded:
      10 pts if close > SMA200
       8 pts if close > SMA20 > SMA50 > SMA200 (aligned)
      up to 7 pts for rising MAs: 2 for SMA20, 2 for SMA50, 2 for SMA200, 1 for SMA10
      5/3/1 pts if close within 5%/10%/15% of SMA20
    """
    close = indicators.close
    sma10 = indicators.sma10
    sma20 = indicators.sma20
    sma50 = indicators.sma50
    sma200 = indicators.sma200

    pts = 0.0

    # 10 pts: close > SMA200
    if close > sma200 > 0:
        pts += config.struct_above_sma200

    # 8 pts: fully aligned SMAs
    if close > sma20 > sma50 > sma200 > 0:
        pts += config.struct_aligned_smas

    # Rising MA bonus (up to 7 pts)
    if indicators.sma20_slope > 0:
        pts += config.struct_rising_sma20_pts
    if indicators.sma50_slope > 0:
        pts += config.struct_rising_sma50_pts
    if indicators.sma200_slope > 0:
        pts += config.struct_rising_sma200_pts
    if indicators.sma10_slope > 0:
        pts += config.struct_rising_sma10_pts

    # Proximity to SMA20
    if sma20 > 0:
        pct_from_sma20 = abs(close - sma20) / sma20
        if pct_from_sma20 <= 0.05:
            pts += config.struct_proximity_5pct
        elif pct_from_sma20 <= 0.10:
            pts += config.struct_proximity_10pct
        elif pct_from_sma20 <= 0.15:
            pts += config.struct_proximity_15pct

    return min(pts, 30.0)  # cap at max possible


def compute_rs_subscore(
    indicators: IndicatorSet, config: ScoringConfig
) -> float:
    """
    RS subscore (0–10).

    10 pts if RS rank >= 80
     7 pts if RS rank >= 70
     4 pts if RS rank >= 50
     0 pts otherwise
    """
    rs = indicators.rs_rank
    if rs >= config.rs_tier_high:
        return config.rs_pts_high
    if rs >= config.rs_tier_mid:
        return config.rs_pts_mid
    if rs >= config.rs_tier_low:
        return config.rs_pts_low
    return 0.0


# ---------------------------------------------------------------------------
# Task 8.2 — Pattern subscore and composite score
# Requirements 12.1, 12.7, 12.10
# ---------------------------------------------------------------------------


def compute_pattern_subscore(
    pattern: PatternResult, config: ScoringConfig
) -> float:
    """
    Pattern subscore (0–20).

    12 pts if confirmed
    confidence × 5 pts (0–5)
    3 bonus pts if confidence >= 0.5

    Cap at `pattern_no_pattern_cap` (5) when no pattern detected.
    """
    if pattern.name is None:
        return config.pattern_no_pattern_cap

    pts = pattern.confidence * config.pattern_confidence_multiplier
    if pattern.confirmed:
        pts += config.pattern_confirmed_pts
    if pattern.confidence >= config.pattern_confidence_bonus_threshold:
        pts += config.pattern_confidence_bonus_pts

    return min(pts, 20.0)


def compute_composite_score(
    volume_subscore: float,
    structure_subscore: float,
    pattern_subscore: float,
    rs_subscore: float,
    config: ScoringConfig,
) -> float:
    """
    Composite score (0–100).

    0.40×volume + 0.30×structure + 0.20×pattern + 0.10×rs
    All weights sourced from config.
    """
    return (
        config.weight_volume * volume_subscore
        + config.weight_structure * structure_subscore
        + config.weight_pattern * pattern_subscore
        + config.weight_rs * rs_subscore
    )


# ---------------------------------------------------------------------------
# Task 8.4 — Extension severity and signal mapping
# Requirements 12.9, 14.1–14.4
# ---------------------------------------------------------------------------


def compute_extension_severity(
    indicators: IndicatorSet,
    bars: Sequence[Bar],
    pattern: PatternResult,
    config: ScoringConfig,
) -> ExtensionResult:
    """
    Extension severity score (0–7).

    Penalty points:
      +1 if 5-day price change >= 10%
      +2 if 10-day price change >= 15%
      +1 if close > SMA20 by more than 10%
      +1 if close > SMA50 by more than 15%
      +2 if close > pattern pivot by more than 5% (sets chasing=True)

    Signal demotion: True when chasing=True.
    Score penalty: 20 when severity >= ext_severity_threshold (2).
    """
    filtered = _filter_as_of(bars, indicators.as_of)
    close = indicators.close
    severity = 0
    chasing = False

    # 5-day price change
    if len(filtered) >= 6:
        price_5d_ago = filtered[-6].close
        change_5d = (close - price_5d_ago) / price_5d_ago if price_5d_ago > 0 else 0.0
        if change_5d >= config.ext_5d_pct_threshold:
            severity += 1

    # 10-day price change
    if len(filtered) >= 11:
        price_10d_ago = filtered[-11].close
        change_10d = (close - price_10d_ago) / price_10d_ago if price_10d_ago > 0 else 0.0
        if change_10d >= config.ext_10d_pct_threshold:
            severity += 2

    # Close > SMA20 by more than 10%
    if indicators.sma20 > 0:
        pct_above_sma20 = (close - indicators.sma20) / indicators.sma20
        if pct_above_sma20 > config.ext_above_sma20_threshold:
            severity += 1

    # Close > SMA50 by more than 15%
    if indicators.sma50 > 0:
        pct_above_sma50 = (close - indicators.sma50) / indicators.sma50
        if pct_above_sma50 > config.ext_above_sma50_threshold:
            severity += 1

    # Close > pivot by more than 5% — sets chasing=True
    if pattern.pivot is not None and pattern.pivot > 0:
        pct_above_pivot = (close - pattern.pivot) / pattern.pivot
        if pct_above_pivot > config.ext_above_pivot_threshold:
            severity += 2
            chasing = True

    score_penalty = config.ext_score_penalty if severity >= config.ext_severity_threshold else 0
    signal_demotion = chasing

    return ExtensionResult(
        severity=severity,
        chasing=chasing,
        score_penalty=score_penalty,
        signal_demotion=signal_demotion,
    )


def map_signal(score: float, chasing: bool, config: ScoringConfig) -> str:
    """
    Map a composite or final score to a signal string.

    score >= 70 → "BUY"
    score >= 50 → "WATCH"
    else        → "AVOID"

    chasing=True always demotes signal to "WATCH" regardless of score.
    Requirement 12.9, 14.2
    """
    if score >= config.signal_buy_threshold and not chasing:
        return "BUY"
    if score >= config.signal_watch_threshold or chasing:
        return "WATCH"
    return "AVOID"


# ---------------------------------------------------------------------------
# Task 8.6 — Final score with modifier order enforcement
# Requirements 16.1–16.3
# ---------------------------------------------------------------------------


def compute_final_score(
    composite: float,
    indicators: IndicatorSet,
    extension: ExtensionResult,
    regime_ok: bool,
    config: ScoringConfig,
    minervini_pass_count: int = 0,
    elder_impulse: ElderImpulse = ElderImpulse.BLUE,
) -> float:
    """
    Final ranking score with modifiers applied in strict order:
      1. Base formula
      2. Extension penalty (−20 if severity >= 2)
      3. Regime multiplier (×0.65 if risk_off)

    Formula:
      0.40×composite
    + 0.20×(minervini_pass_count×10)
    + 0.15×(100−rmv15)
    + 0.15×rs_rank
    + 0.10×elder_weekly_points

    Elder points: GREEN=100, BLUE=50, RED=0
    Result is always >= 0.
    """
    # Elder weekly points
    if elder_impulse == ElderImpulse.GREEN:
        elder_pts = config.elder_pts_green
    elif elder_impulse == ElderImpulse.BLUE:
        elder_pts = config.elder_pts_blue
    else:
        elder_pts = config.elder_pts_red

    base = (
        config.final_weight_composite * composite
        + config.final_weight_minervini * (minervini_pass_count * 10.0)
        + config.final_weight_rmv15 * (100.0 - indicators.rmv15)
        + config.final_weight_rs_rank * indicators.rs_rank
        + config.final_weight_elder * elder_pts
    )

    # Step 1: extension penalty
    after_extension = base - extension.score_penalty

    # Step 2: regime multiplier
    after_regime = (
        after_extension * config.regime_score_multiplier
        if not regime_ok
        else after_extension
    )

    return max(0.0, after_regime)


# ---------------------------------------------------------------------------
# Convenience: compute all subscores together
# ---------------------------------------------------------------------------


def compute_all_subscores(
    indicators: IndicatorSet,
    bars: Sequence[Bar],
    pattern: PatternResult,
    config: ScoringConfig,
) -> SubScores:
    """Compute all subscores and assemble a SubScores dataclass."""
    vol = compute_volume_subscore(indicators, bars, pattern, config)
    struct = compute_structure_subscore(indicators, config)
    pat = compute_pattern_subscore(pattern, config)
    rs = compute_rs_subscore(indicators, config)
    composite = compute_composite_score(vol, struct, pat, rs, config)
    return SubScores(
        volume_subscore=vol,
        structure_subscore=struct,
        pattern_subscore=pat,
        rs_subscore=rs,
        composite_score=composite,
    )
