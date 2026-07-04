"""
RiskCalculator — entry zone, stop, targets, position size.

Entry lower = pivot × 1.001
Entry upper = pivot × 1.02
Entry midpoint = (lower + upper) / 2

Stop = max(min(pattern_low, SMA50) × 0.999, entry_midpoint − 2 × ATR14)

Rejections:
  INVALID_STOP_GEOMETRY  if stop >= entry_midpoint × 0.99
  RISK_TOO_WIDE          if risk_pct > 7%

Target 1 = entry_midpoint + 1.0 × base_height
Target 2 = entry_midpoint + 1.5 × base_height

Position size hint: entry-to-stop distance = 1% of account capital

Task 10.2 — Requirements: 18.1–18.9
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.config.settings import ScoringConfig
from backend.models.domain import IndicatorSet, PatternResult, RiskResult
from backend.pipeline.exceptions import InvalidStopGeometryError, RiskTooWideError


@dataclass
class RejectionResult:
    """Returned when RiskCalculator rejects a candidate."""
    reason: str   # "INVALID_STOP_GEOMETRY" | "RISK_TOO_WIDE"


class RiskCalculator:
    """
    Computes trade parameters from pattern pivot and indicator data.

    Returns RiskResult on success or raises InvalidStopGeometryError /
    RiskTooWideError on constraint violations.
    """

    def compute(
        self,
        pattern: PatternResult,
        indicators: IndicatorSet,
        config: ScoringConfig,
    ) -> RiskResult:
        """
        Compute entry zone, stop, targets, and position size hint.

        Raises:
          InvalidStopGeometryError  if stop >= entry_midpoint × 0.99
          RiskTooWideError          if risk_pct > config.max_risk_pct (7%)

        Requirements 18.1–18.9
        """
        pivot = pattern.pivot
        base_height = pattern.base_height
        base_low = pattern.base_low

        # Require a valid pivot
        if pivot is None or pivot <= 0:
            raise InvalidStopGeometryError(
                f"Invalid pivot {pivot!r} for {indicators.ticker}"
            )

        # Entry zone (Requirements 18.1, 18.2)
        entry_lower = pivot * (1.0 + config.entry_lower_offset)   # pivot × 1.001
        entry_upper = pivot * (1.0 + config.entry_upper_offset)   # pivot × 1.02
        entry_midpoint = (entry_lower + entry_upper) / 2.0

        # Stop calculation (Requirement 18.3)
        sma50 = indicators.sma50
        pattern_low = base_low if base_low is not None else sma50 * 0.95
        structural_stop = min(pattern_low, sma50) * config.stop_buffer  # × 0.999
        atr_stop = entry_midpoint - config.stop_atr_multiplier * indicators.atr14  # entry - 2×ATR
        stop = max(structural_stop, atr_stop)

        # Geometry check (Requirement 18.4)
        if stop >= entry_midpoint * 0.99:
            raise InvalidStopGeometryError(
                f"Stop {stop:.4f} >= entry_midpoint×0.99 ({entry_midpoint * 0.99:.4f}) "
                f"for {indicators.ticker}"
            )

        # Risk per trade (Requirement 18.5)
        risk_pct = (entry_midpoint - stop) / entry_midpoint

        # Risk width check (Requirement 18.6)
        if risk_pct > config.max_risk_pct:
            raise RiskTooWideError(
                f"Risk {risk_pct:.2%} > max {config.max_risk_pct:.2%} "
                f"for {indicators.ticker}"
            )

        # Targets (Requirements 18.7, 18.8)
        effective_base_height = base_height if base_height and base_height > 0 else pivot * 0.08
        target_1 = entry_midpoint + 1.0 * effective_base_height
        target_2 = entry_midpoint + 1.5 * effective_base_height

        # Position size hint (Requirement 18.9)
        # entry-to-stop distance = 1% of account capital
        # position_size = account_risk_pct / risk_pct
        position_size_hint = (
            config.account_risk_pct / risk_pct
            if risk_pct > 0 else 0.0
        )

        return RiskResult(
            entry_lower=entry_lower,
            entry_upper=entry_upper,
            entry_midpoint=entry_midpoint,
            stop=stop,
            risk_pct=risk_pct,
            target_1=target_1,
            target_2=target_2,
            position_size_hint_pct_account=position_size_hint,
        )
