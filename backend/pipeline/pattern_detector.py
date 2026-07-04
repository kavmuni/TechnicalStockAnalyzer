"""
PatternDetector — VCP, Flat Base, Darvas Box, Tight Flag detection.

All detectors return a PatternResult with a confidence in [0.0, 1.0].
The confidence formula uses clamp01() as the outermost operation, so
the bound is guaranteed by construction.

Selection priority (when confidence >= 0.4):
  VCP > Darvas Box > Flat Base > Tight Flag

When no pattern reaches confidence >= 0.4, returns NULL_PATTERN and
the Score Engine caps the pattern subscore at 5.

Tasks 7.1–7.5 — Requirements: 11.1–11.15
"""

from __future__ import annotations

import math
from datetime import date
from typing import Sequence

from backend.models.domain import Bar, IndicatorSet, NULL_PATTERN, PatternResult
from backend.pipeline.indicator_engine import _filter_as_of


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _avg_volume(bars: Sequence[Bar]) -> float:
    if not bars:
        return 0.0
    return sum(b.volume for b in bars) / len(bars)


# ---------------------------------------------------------------------------
# Task 7.1 — VCP (Volatility Contraction Pattern)
# Requirements 11.3, 11.4, 11.5
# ---------------------------------------------------------------------------


def detect_vcp(bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
    """
    Detect a Volatility Contraction Pattern.

    Criteria:
      - At least 30 bars of history
      - Up to 3 contractions, each >= 10% deep
      - Each contraction depth <= 50% of the prior contraction depth

    Confidence = clamp01(
        0.40 × (contractions / 3)
      + 0.30 × volume_decline_quality
      + 0.30 × recency_factor
    )

    Confirmed when: close > pivot AND volume >= 2.0 × vol_avg_20
    """
    filtered = _filter_as_of(bars, indicators.as_of)
    if len(filtered) < 30:
        return NULL_PATTERN

    # Find price contractions in the last 90 bars (enough context)
    window = filtered[-90:]

    contractions: list[tuple[float, int]] = []   # (depth_pct, bar_index_of_low)
    pivot: float | None = None
    i = 1
    while i < len(window) - 1 and len(contractions) < 3:
        # Look for a local peak followed by a trough
        peak_idx = None
        peak_price = window[i - 1].close
        for j in range(i, min(i + 30, len(window))):
            if window[j].close > peak_price:
                peak_price = window[j].close
                peak_idx = j
            elif window[j].close < peak_price * 0.90 and peak_idx is not None:
                # Found a contraction of >= 10%
                trough = window[j].close
                depth = (peak_price - trough) / peak_price
                if depth >= 0.10:
                    contractions.append((depth, j))
                    pivot = peak_price
                    i = j + 1
                    break
        else:
            i += 1

    n_contractions = len(contractions)
    if n_contractions == 0:
        return NULL_PATTERN

    # Check that each successive contraction <= 50% depth of prior
    valid = True
    for k in range(1, n_contractions):
        if contractions[k][0] > contractions[k - 1][0] * 0.50:
            valid = False
            break

    if not valid:
        return NULL_PATTERN

    # Confidence components
    bars_since_last = len(window) - 1 - contractions[-1][1]
    recency_factor = _clamp01(1.0 - bars_since_last / 30.0)

    # Volume decline quality: avg vol in last contraction vs first
    first_bar_idx = contractions[0][1]
    last_bar_idx = contractions[-1][1]
    first_vol = _avg_volume(window[max(0, first_bar_idx - 5):first_bar_idx + 1])
    last_vol = _avg_volume(window[max(0, last_bar_idx - 5):last_bar_idx + 1])
    volume_decline_quality = (
        _clamp01(1.0 - last_vol / first_vol) if first_vol > 0 else 0.0
    )

    confidence = _clamp01(
        0.40 * (n_contractions / 3.0)
        + 0.30 * volume_decline_quality
        + 0.30 * recency_factor
    )

    # Pivot is the most recent high
    base_high = max(b.high for b in window)
    base_low = min(b.low for b in window[-20:])
    base_height = base_high - base_low if base_high > base_low else None
    current_pivot = pivot or base_high

    # Confirmation check
    confirmed = (
        filtered[-1].close > current_pivot
        and filtered[-1].volume >= indicators.vol_avg_20 * 2.0
    )

    return PatternResult(
        name="VCP",
        confirmed=confirmed,
        confidence=confidence,
        pivot=current_pivot,
        base_high=base_high,
        base_low=base_low,
        base_height=base_height,
        bars_in_base=len(window),
    )


# ---------------------------------------------------------------------------
# Task 7.2 — Flat Base
# Requirements 11.6, 11.7, 11.8
# ---------------------------------------------------------------------------


def detect_flat_base(bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
    """
    Detect a Flat Base pattern.

    Criteria:
      - Base spans 20–120 bars
      - High-low range <= 15% of midpoint
      - Volume in second half < volume in first half

    Confidence = clamp01(
        0.50 × tightness
      + 0.30 × volume_dryup
      + 0.20 × duration_factor
    )
    where:
      tightness     = 1 − (range_pct / 0.15)
      volume_dryup  = clamp01(1 − avg_vol_second_half / avg_vol_first_half)
      duration_factor = min(bars_in_base, 60) / 60

    Confirmed when: close > base_top AND volume >= 1.5 × vol_avg_20
    """
    filtered = _filter_as_of(bars, indicators.as_of)

    best: PatternResult | None = None
    best_conf = 0.0

    # Try different base lengths (20 to min(120, available))
    for base_len in range(20, min(121, len(filtered) + 1)):
        window = filtered[-base_len:]
        highs = [b.high for b in window]
        lows = [b.low for b in window]
        base_high = max(highs)
        base_low = min(lows)
        midpoint = (base_high + base_low) / 2.0
        if midpoint == 0:
            continue
        range_pct = (base_high - base_low) / midpoint

        if range_pct > 0.15:
            continue  # too wide

        half = base_len // 2
        first_half_vol = _avg_volume(window[:half])
        second_half_vol = _avg_volume(window[half:])

        if first_half_vol == 0 or second_half_vol >= first_half_vol:
            continue  # volume not drying up

        tightness = _clamp01(1.0 - (range_pct / 0.15))
        volume_dryup = _clamp01(1.0 - second_half_vol / first_half_vol)
        duration_factor = min(base_len, 60) / 60.0

        confidence = _clamp01(
            0.50 * tightness + 0.30 * volume_dryup + 0.20 * duration_factor
        )

        if confidence > best_conf:
            best_conf = confidence
            base_top = base_high
            confirmed = (
                filtered[-1].close > base_top
                and filtered[-1].volume >= indicators.vol_avg_20 * 1.5
            )
            best = PatternResult(
                name="FlatBase",
                confirmed=confirmed,
                confidence=confidence,
                pivot=base_top,
                base_high=base_high,
                base_low=base_low,
                base_height=base_high - base_low,
                bars_in_base=base_len,
            )

    return best if best is not None else NULL_PATTERN


# ---------------------------------------------------------------------------
# Task 7.3 — Darvas Box
# Requirements 11.9, 11.10, 11.11
# ---------------------------------------------------------------------------


def detect_darvas_box(bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
    """
    Detect a Darvas Box pattern.

    Criteria:
      - Prior advance of >= 8% leading into the box
      - Box spans 3–40 bars
      - Box depth (high-low range) is 1–15%

    Confidence = clamp01(
        0.50 × (1 − depth / 0.15)
      + 0.50 × box_avg_vol_decline
    )

    Confirmed when: close > box_top AND volume >= 1.5 × box_avg_volume
    """
    filtered = _filter_as_of(bars, indicators.as_of)
    if len(filtered) < 10:
        return NULL_PATTERN

    best: PatternResult | None = None
    best_conf = 0.0

    for box_len in range(3, min(41, len(filtered))):
        box = filtered[-box_len:]
        box_high = max(b.high for b in box)
        box_low = min(b.low for b in box)
        midpoint = (box_high + box_low) / 2.0
        if midpoint == 0:
            continue
        depth = (box_high - box_low) / midpoint

        if not (0.01 <= depth <= 0.15):
            continue

        # Prior advance: check price before the box
        pre_box_start = len(filtered) - box_len - 1
        if pre_box_start < 1:
            continue
        pre_close = filtered[pre_box_start].close
        box_entry = filtered[-(box_len + 1)].close if box_len + 1 <= len(filtered) else pre_close
        prior_advance = (box_entry - pre_close) / pre_close if pre_close > 0 else 0.0
        if prior_advance < 0.08:
            continue

        # Volume decline inside box vs pre-box
        pre_box_bars = filtered[max(0, pre_box_start - 10):pre_box_start]
        pre_vol = _avg_volume(pre_box_bars) if pre_box_bars else 0.0
        box_vol = _avg_volume(box)
        box_avg_vol_decline = (
            _clamp01(1.0 - box_vol / pre_vol) if pre_vol > 0 else 0.0
        )

        confidence = _clamp01(
            0.50 * (1.0 - depth / 0.15) + 0.50 * box_avg_vol_decline
        )

        if confidence > best_conf:
            best_conf = confidence
            box_top = box_high
            confirmed = (
                filtered[-1].close > box_top
                and filtered[-1].volume >= box_vol * 1.5
            )
            best = PatternResult(
                name="DarvasBox",
                confirmed=confirmed,
                confidence=confidence,
                pivot=box_top,
                base_high=box_high,
                base_low=box_low,
                base_height=box_high - box_low,
                bars_in_base=box_len,
            )

    return best if best is not None else NULL_PATTERN


# ---------------------------------------------------------------------------
# Task 7.4 — Tight Flag
# Requirements 11.12, 11.13, 11.14
# ---------------------------------------------------------------------------


def detect_tight_flag(bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
    """
    Detect a Tight Flag pattern.

    Criteria:
      - Flagpole of >= 8% occurred within the last 15 bars
      - Flag retraces <= 50% of the pole
      - Flag body spans <= 20 bars

    Confidence = clamp01(
        0.40 × pole_strength
      + 0.30 × (1 − retrace_pct / 0.50)
      + 0.30 × (1 − flag_bars / 20)
    )
    where pole_strength = min(pole_pct, 0.25) / 0.25

    Confirmed when: close > flag_high AND volume >= 1.5 × vol_avg_20
    """
    filtered = _filter_as_of(bars, indicators.as_of)
    if len(filtered) < 5:
        return NULL_PATTERN

    best: PatternResult | None = None
    best_conf = 0.0

    # Search for flagpole in last 15 bars
    for pole_start in range(max(0, len(filtered) - 15), len(filtered) - 2):
        pole_low = filtered[pole_start].close
        pole_high = max(b.close for b in filtered[pole_start:])
        pole_pct = (pole_high - pole_low) / pole_low if pole_low > 0 else 0.0

        if pole_pct < 0.08:
            continue

        # Pole end: find where the high occurred
        pole_end_idx = pole_start
        for k in range(pole_start, len(filtered)):
            if filtered[k].close >= pole_high * 0.99:
                pole_end_idx = k
                break

        # Flag: bars after pole end
        flag_bars_list = filtered[pole_end_idx + 1:]
        flag_len = len(flag_bars_list)
        if flag_len == 0 or flag_len > 20:
            continue

        flag_high = max(b.high for b in flag_bars_list)
        flag_low = min(b.low for b in flag_bars_list)
        retrace = (pole_high - flag_low) / (pole_high - pole_low) if (pole_high - pole_low) > 0 else 1.0

        if retrace > 0.50:
            continue

        pole_strength = min(pole_pct, 0.25) / 0.25
        confidence = _clamp01(
            0.40 * pole_strength
            + 0.30 * (1.0 - retrace / 0.50)
            + 0.30 * (1.0 - flag_len / 20.0)
        )

        if confidence > best_conf:
            best_conf = confidence
            confirmed = (
                filtered[-1].close > flag_high
                and filtered[-1].volume >= indicators.vol_avg_20 * 1.5
            )
            best = PatternResult(
                name="TightFlag",
                confirmed=confirmed,
                confidence=confidence,
                pivot=flag_high,
                base_high=pole_high,
                base_low=pole_low,
                base_height=pole_high - pole_low,
                bars_in_base=flag_len,
            )

    return best if best is not None else NULL_PATTERN


# ---------------------------------------------------------------------------
# Task 7.5 — Pattern selector
# Requirements 11.1, 11.2, 11.15
# ---------------------------------------------------------------------------

# Priority order when multiple patterns reach confidence >= 0.4
_PRIORITY: dict[str, int] = {
    "VCP": 0,
    "DarvasBox": 1,
    "FlatBase": 2,
    "TightFlag": 3,
}


def select_best_pattern(results: list[PatternResult]) -> PatternResult:
    """
    Select the best pattern from a list of detector outputs.

    Priority: VCP > Darvas Box > Flat Base > Tight Flag.
    Only patterns with confidence >= 0.4 are considered.
    Returns NULL_PATTERN (with confidence 0.0) when no pattern qualifies.

    Requirements 11.1, 11.2, 11.15
    """
    candidates = [r for r in results if r.name is not None and r.confidence >= 0.4]
    if not candidates:
        return NULL_PATTERN

    # Sort by priority (ascending = higher priority first), then confidence desc
    candidates.sort(key=lambda r: (_PRIORITY.get(r.name or "", 99), -r.confidence))
    return candidates[0]


class PatternDetector:
    """
    Facade that runs all four detectors and returns the best pattern.
    """

    def detect_vcp(self, bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
        return detect_vcp(bars, indicators)

    def detect_flat_base(self, bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
        return detect_flat_base(bars, indicators)

    def detect_darvas_box(self, bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
        return detect_darvas_box(bars, indicators)

    def detect_tight_flag(self, bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
        return detect_tight_flag(bars, indicators)

    def select_best_pattern(self, results: list[PatternResult]) -> PatternResult:
        return select_best_pattern(results)

    def detect_all(self, bars: Sequence[Bar], indicators: IndicatorSet) -> PatternResult:
        """Run all detectors and return the highest-priority pattern."""
        results = [
            self.detect_vcp(bars, indicators),
            self.detect_flat_base(bars, indicators),
            self.detect_darvas_box(bars, indicators),
            self.detect_tight_flag(bars, indicators),
        ]
        return self.select_best_pattern(results)
