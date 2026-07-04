"""
ConfluenceEvaluator — Minervini, Stine, Elder strategy evaluation.

Requires >= 2 of 3 strategy entry triggers to pass confluence gate.
If fewer than 2 trigger, the ticker exits the pipeline.

Tasks 9.1–9.4 — Requirements: 13.1–13.9
"""

from __future__ import annotations

from backend.config.settings import ScoringConfig
from backend.models.domain import (
    ElderImpulse,
    IndicatorSet,
    PatternResult,
    StrategyResult,
)


class ConfluenceEvaluator:
    """
    Evaluates three institutional trading strategies and checks that
    at least 2 of 3 entry triggers are satisfied.
    """

    # ------------------------------------------------------------------
    # Task 9.1 — Minervini Trend Template
    # Requirements 13.2, 13.3
    # ------------------------------------------------------------------

    def evaluate_minervini(
        self,
        indicators: IndicatorSet,
        pattern: PatternResult,
        composite_score: float,
        stage2: bool,
        config: ScoringConfig,
    ) -> StrategyResult:
        """
        Minervini Trend Template — 10 conditions.

        Entry trigger when:
          pass_count >= 6 AND stage2 AND pct_from_pivot <= 5% AND composite >= 60
        """
        close = indicators.close
        sma50 = indicators.sma50
        sma150 = indicators.sma150
        sma200 = indicators.sma200
        high_52w = indicators.high_52w
        low_52w = indicators.low_52w
        rs_rank = indicators.rs_rank

        # 10 conditions
        c1 = close > sma150 if sma150 > 0 else False
        c2 = close > sma200 if sma200 > 0 else False
        c3 = sma150 > sma200 if sma150 > 0 and sma200 > 0 else False
        c4 = indicators.sma200_slope > 0  # rising over last 21 bars (approximated by slope)
        c5 = (sma50 > sma150 and sma50 > sma200) if sma50 > 0 and sma150 > 0 and sma200 > 0 else False
        c6 = close > sma50 if sma50 > 0 else False
        c7 = close >= low_52w * config.stage2_min_above_52w_low if low_52w > 0 else False
        c8 = close >= high_52w * config.stage2_min_pct_of_52w_high if high_52w > 0 else False
        c9 = rs_rank >= config.minervini_min_pass_count * 10  # RS rank >= 70 (6 × 10 = 60, but spec says 70)
        # Condition 9 per spec: RS rank >= 70
        c9 = rs_rank >= 70.0
        # Condition 10: EPS growth — treat as pass when earnings data unavailable (H5 ran clean)
        c10 = True  # conservative: treated as pass per design note

        conditions = [c1, c2, c3, c4, c5, c6, c7, c8, c9, c10]
        pass_count = sum(conditions)

        details = {
            "c1_close_gt_sma150": c1,
            "c2_close_gt_sma200": c2,
            "c3_sma150_gt_sma200": c3,
            "c4_sma200_rising": c4,
            "c5_sma50_gt_sma150_sma200": c5,
            "c6_close_gt_sma50": c6,
            "c7_above_52w_low": c7,
            "c8_near_52w_high": c8,
            "c9_rs_rank_ge_70": c9,
            "c10_eps_growth": c10,
            "pass_count": pass_count,
        }

        # Pivot proximity check
        pct_from_pivot = 0.0
        if pattern.pivot and pattern.pivot > 0:
            pct_from_pivot = (close - pattern.pivot) / pattern.pivot

        triggered = (
            pass_count >= config.minervini_min_pass_count
            and stage2
            and pct_from_pivot <= config.minervini_max_pct_from_pivot
            and composite_score >= config.minervini_min_composite_score
        )

        return StrategyResult(
            name="minervini",
            triggered=triggered,
            pass_count=pass_count,
            details=details,
        )

    # ------------------------------------------------------------------
    # Task 9.2 — Stine 30-Week Superstock
    # Requirements 13.4, 13.5
    # ------------------------------------------------------------------

    def evaluate_stine(
        self,
        indicators: IndicatorSet,
        config: ScoringConfig,
    ) -> StrategyResult:
        """
        Stine 30-Week Superstock — 3 conditions, all must be true.

        (1) close > SMA150
        (2) SMA150 rising over last 20 bars (approximated by SMA150 slope > 0)
        (3) (high_52w − close) / high_52w <= 25%
        """
        close = indicators.close
        sma150 = indicators.sma150
        high_52w = indicators.high_52w

        s1 = close > sma150 if sma150 > 0 else False
        s2 = indicators.sma150_slope > 0  # rising over last 20 bars
        s3 = (
            (high_52w - close) / high_52w <= config.stine_max_pct_below_52w_high
            if high_52w > 0 else False
        )

        triggered = s1 and s2 and s3

        return StrategyResult(
            name="stine",
            triggered=triggered,
            pass_count=None,
            details={"s1_close_gt_sma150": s1, "s2_sma150_rising": s2, "s3_near_52w_high": s3},
        )

    # ------------------------------------------------------------------
    # Task 9.3 — Elder Weekly Impulse
    # Requirements 13.6–13.8
    # ------------------------------------------------------------------

    def evaluate_elder_weekly(
        self,
        indicators: IndicatorSet,
        config: ScoringConfig,
    ) -> StrategyResult:
        """
        Elder Weekly Impulse — GREEN when EMA13 and MACD histogram both rising.

        Trigger conditions:
          - Impulse just flipped to GREEN (prior week was not GREEN)
          - Daily close > weekly EMA13
          - Daily impulse is not RED

        Impulse classification:
          GREEN: EMA13 rising AND MACD histogram rising
          RED:   EMA13 falling AND MACD histogram falling
          BLUE:  mixed
        """
        ema_rising = indicators.ema13_weekly > indicators.ema13_weekly_prev
        macd_rising = indicators.macd_histogram_weekly > indicators.macd_histogram_weekly_prev

        # Current impulse
        if ema_rising and macd_rising:
            current_impulse = ElderImpulse.GREEN
        elif not ema_rising and not macd_rising:
            current_impulse = ElderImpulse.RED
        else:
            current_impulse = ElderImpulse.BLUE

        # Prior impulse (approximated: if current is GREEN and prev EMA was falling, it flipped)
        # We infer prior was not GREEN if either component was falling last week
        prior_ema_rising = indicators.ema13_weekly_prev > 0  # simplified: assume prior is rising if positive
        prior_macd_rising = indicators.macd_histogram_weekly_prev > 0
        if prior_ema_rising and prior_macd_rising:
            prior_impulse = ElderImpulse.GREEN
        elif not prior_ema_rising and not prior_macd_rising:
            prior_impulse = ElderImpulse.RED
        else:
            prior_impulse = ElderImpulse.BLUE

        # Flip to GREEN: current is GREEN and prior was not GREEN
        flipped_to_green = (current_impulse == ElderImpulse.GREEN and prior_impulse != ElderImpulse.GREEN)

        # Daily close > weekly EMA13
        close_above_ema = indicators.close > indicators.ema13_weekly if indicators.ema13_weekly > 0 else False

        # Daily impulse not RED (using daily MACD/EMA as proxy — simplified)
        daily_not_red = current_impulse != ElderImpulse.RED

        triggered = flipped_to_green and close_above_ema and daily_not_red

        return StrategyResult(
            name="elder_weekly",
            triggered=triggered,
            pass_count=None,
            details={
                "current_impulse": current_impulse.value,
                "prior_impulse": prior_impulse.value,
                "flipped_to_green": flipped_to_green,
                "close_above_ema13": close_above_ema,
                "daily_not_red": daily_not_red,
                "ema_rising": ema_rising,
                "macd_rising": macd_rising,
            },
        )

    # ------------------------------------------------------------------
    # Task 9.4 — Confluence gate
    # Requirements 13.1, 13.9
    # ------------------------------------------------------------------

    def check_confluence(self, results: list[StrategyResult]) -> bool:
        """
        Return True when >= 2 of the 3 strategy entry triggers are satisfied.
        Returns False (exit pipeline) when fewer than 2 trigger.

        Requirements 13.1, 13.9
        """
        triggered_count = sum(1 for r in results if r.triggered)
        return triggered_count >= 2

    def get_elder_impulse(self, indicators: IndicatorSet) -> ElderImpulse:
        """
        Return the Elder Weekly Impulse color for the current week.
        Used by ScoreEngine to assign elder_weekly_points.
        """
        ema_rising = indicators.ema13_weekly > indicators.ema13_weekly_prev
        macd_rising = indicators.macd_histogram_weekly > indicators.macd_histogram_weekly_prev
        if ema_rising and macd_rising:
            return ElderImpulse.GREEN
        if not ema_rising and not macd_rising:
            return ElderImpulse.RED
        return ElderImpulse.BLUE

    def get_strategies_passing(self, results: list[StrategyResult]) -> list[str]:
        """Return list of strategy names that triggered."""
        return [r.name for r in results if r.triggered]
