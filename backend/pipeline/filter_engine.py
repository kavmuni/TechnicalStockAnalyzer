"""
FilterEngine — hard filters H1–H5 and Stage 2 classification.

H1: close > SMA200
H2: close >= 1.50 × low_52w  (at least 50% above 52-week low)
H3: close >= 0.65 × high_52w (no more than 35% below 52-week high)
H4: no daily close in last 5 sessions below SMA50
    (ex-dividend gap-down exception: gap <= dividend amount)
H5: no earnings announcement within next 10 trading days

Stage 2 requires ALL five conditions simultaneously:
  (a) close > SMA50 > SMA200
  (b) SMA50 slope > +0.3%
  (c) SMA200 slope >= 0%
  (d) close >= 1.30 × low_52w
  (e) close >= 0.75 × high_52w

Tasks 5.1, 5.2 — Requirements: 9.1–9.8, 10.1–10.3
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from backend.config.settings import ScoringConfig
from backend.models.domain import Bar, FilterResult, IndicatorSet, Stage2Result
from backend.pipeline.exceptions import MissingEarningsDataError
from backend.pipeline.indicator_engine import _filter_as_of


class FilterEngine:
    """
    Applies hard filters and Stage 2 classification to a ticker.

    All methods are pure (no I/O, no state) — they take an IndicatorSet
    and return a result dataclass.  H5 additionally requires the raw
    daily bars and a list of upcoming earnings dates (sourced externally
    by the pipeline from APIClient).
    """

    # ------------------------------------------------------------------
    # Task 5.1 — Hard filters H1–H4
    # ------------------------------------------------------------------

    def apply_hard_filters(
        self,
        indicators: IndicatorSet,
        bars: Sequence[Bar],
        config: ScoringConfig,
        upcoming_earnings_dates: list[date] | None = None,
        earnings_data_available: bool = True,
    ) -> FilterResult:
        """
        Apply hard filters H1–H5 in order.

        On the first failure, set signal=AVOID, record the failing rule,
        and return immediately without evaluating subsequent filters.

        `upcoming_earnings_dates` is the list of report dates for the
        ticker returned by APIClient.  If None and
        `earnings_data_available` is False, raises MissingEarningsDataError.

        Requirements 9.1–9.7
        """
        close = indicators.close
        sma200 = indicators.sma200
        sma50 = indicators.sma50
        high_52w = indicators.high_52w
        low_52w = indicators.low_52w
        as_of = indicators.as_of

        # H1: close > SMA200
        h1 = close > sma200 if sma200 > 0 else False

        # H2: close >= 1.50 × low_52w  (50% above 52-week low)
        h2 = close >= low_52w * (1.0 + config.h2_min_above_52w_low) if low_52w > 0 else False

        # H3: close >= 0.65 × high_52w  (within 35% of 52-week high)
        h3 = close >= high_52w * (1.0 - config.h3_max_below_52w_high) if high_52w > 0 else False

        # H4: no daily close in last 5 sessions below SMA50
        h4 = self._check_h4(bars, sma50, as_of, config)

        # Evaluate H1–H4 in order; stop at first failure
        for rule, passed in [("H1", h1), ("H2", h2), ("H3", h3), ("H4", h4)]:
            if not passed:
                return FilterResult(
                    h1_pass=h1,
                    h2_pass=h2,
                    h3_pass=h3,
                    h4_pass=h4,
                    h5_pass=False,
                    failing_rule=rule,
                    signal="AVOID",
                )

        # H5: earnings window check (Task 5.2)
        h5, h5_failing_rule = self._check_h5(
            indicators=indicators,
            upcoming_earnings_dates=upcoming_earnings_dates,
            earnings_data_available=earnings_data_available,
            config=config,
        )

        if not h5:
            return FilterResult(
                h1_pass=h1,
                h2_pass=h2,
                h3_pass=h3,
                h4_pass=h4,
                h5_pass=False,
                failing_rule=h5_failing_rule or "H5",
                signal="AVOID",
            )

        return FilterResult(
            h1_pass=True,
            h2_pass=True,
            h3_pass=True,
            h4_pass=True,
            h5_pass=True,
            failing_rule=None,
            signal="CONTINUE",
        )

    # ------------------------------------------------------------------
    # Task 5.2 — H5 earnings window with dual-source fallback
    # ------------------------------------------------------------------

    def _check_h5(
        self,
        indicators: IndicatorSet,
        upcoming_earnings_dates: list[date] | None,
        earnings_data_available: bool,
        config: ScoringConfig,
    ) -> tuple[bool, str | None]:
        """
        Check that no earnings announcement falls within the next
        `config.h5_earnings_window_days` trading days from as_of.

        If both data sources are unavailable, raises MissingEarningsDataError
        per Requirement 9.6.

        Returns (pass: bool, failing_rule: str | None).
        """
        if not earnings_data_available:
            # Both Massive 8-K filings and financials calendar unavailable.
            raise MissingEarningsDataError(
                f"Both earnings data sources unavailable for {indicators.ticker}"
            )

        if upcoming_earnings_dates is None:
            # No data returned (empty response) — treat as no upcoming earnings
            return True, None

        as_of = indicators.as_of
        # Approximate trading days by counting calendar days × 5/7
        # A precise implementation would use a trading calendar; for now
        # use a conservative 14-calendar-day proxy for 10 trading days.
        max_calendar_days = int(config.h5_earnings_window_days * 14 / 10)

        from datetime import timedelta
        cutoff = as_of + timedelta(days=max_calendar_days)

        for report_date in upcoming_earnings_dates:
            if as_of <= report_date <= cutoff:
                return False, "H5"

        return True, None

    # ------------------------------------------------------------------
    # Internal H4 helper
    # ------------------------------------------------------------------

    @staticmethod
    def _check_h4(
        bars: Sequence[Bar],
        sma50: float,
        as_of: date,
        config: ScoringConfig,
    ) -> bool:
        """
        H4: no daily close in the last 5 trading sessions is below SMA50.

        Ex-dividend gap-down exception: if a close is below SMA50 but
        the gap from the prior close is <= the dividend amount (inferred
        as a gap-down on ex-date), it is excused.

        Since dividend data is not available in this scope, we apply a
        simplified heuristic: a close is excused if it is a gap-down
        of > 1% from the prior session (a proxy for ex-dividend action).

        Requirements 9.4
        """
        if sma50 <= 0:
            return True  # can't evaluate without SMA50

        filtered = _filter_as_of(bars, as_of)
        lookback = filtered[-config.h4_lookback_days:] if len(filtered) >= config.h4_lookback_days else filtered

        for i, bar in enumerate(lookback):
            if bar.close < sma50:
                # Check ex-dividend gap-down exception
                if i > 0 or len(filtered) > config.h4_lookback_days:
                    # Find prior bar
                    full_idx = filtered.index(bar)
                    if full_idx > 0:
                        prev_close = filtered[full_idx - 1].close
                        gap_pct = (prev_close - bar.open) / prev_close if prev_close > 0 else 0
                        # Excuse gap-down > 1% as potential ex-dividend
                        if gap_pct > 0.01:
                            continue
                return False

        return True

    # ------------------------------------------------------------------
    # Task 5.4 — Stage 2 classification
    # ------------------------------------------------------------------

    def classify_stage2(
        self, indicators: IndicatorSet, config: ScoringConfig
    ) -> Stage2Result:
        """
        Classify a ticker as Stage 2 when ALL five conditions hold
        simultaneously.

        Condition (a): close > SMA50 > SMA200
        Condition (b): SMA50 slope > +0.3%
        Condition (c): SMA200 slope >= 0%
        Condition (d): close >= 1.30 × low_52w
        Condition (e): close >= 0.75 × high_52w

        Records per-condition pass/fail in Stage2Result.
        Requirements 10.1–10.3
        """
        close = indicators.close
        sma50 = indicators.sma50
        sma200 = indicators.sma200
        sma50_slope = indicators.sma50_slope
        sma200_slope = indicators.sma200_slope
        high_52w = indicators.high_52w
        low_52w = indicators.low_52w

        # (a) close > SMA50 > SMA200
        cond_a = (close > sma50 > sma200) if (sma50 > 0 and sma200 > 0) else False

        # (b) SMA50 slope > +0.3%
        cond_b = sma50_slope > config.stage2_sma50_slope_min

        # (c) SMA200 slope >= 0%
        cond_c = sma200_slope >= config.stage2_sma200_slope_min

        # (d) close >= 1.30 × low_52w
        cond_d = (close >= low_52w * config.stage2_min_above_52w_low) if low_52w > 0 else False

        # (e) close >= 0.75 × high_52w
        cond_e = (close >= high_52w * config.stage2_min_pct_of_52w_high) if high_52w > 0 else False

        is_stage2 = cond_a and cond_b and cond_c and cond_d and cond_e

        return Stage2Result(
            is_stage2=is_stage2,
            cond_a=cond_a,
            cond_b=cond_b,
            cond_c=cond_c,
            cond_d=cond_d,
            cond_e=cond_e,
        )
