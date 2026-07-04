"""
RegimeAnalyzer — SPY EMA21 market regime computation.

regime_ok = True iff:
  SPY close > EMA21  AND  EMA21 is rising over the last 5 bars

Task 10.1 — Requirements: 15.1, 15.2
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from backend.models.domain import Bar, RegimeResult
from backend.pipeline.indicator_engine import _filter_as_of, compute_ema


class RegimeAnalyzer:
    """
    Computes the SPY market regime from daily SPY bars.

    Returns a RegimeResult with regime_ok, spy_close, and spy_ema21.
    All computation uses only bar_date <= as_of (no look-ahead).
    """

    def compute(self, spy_bars: Sequence[Bar], as_of: date) -> RegimeResult:
        """
        Compute regime from SPY daily bars.

        regime_ok = True when:
          (1) SPY close > SPY EMA21
          (2) SPY EMA21 is rising over the last 5 bars
              (EMA21_today > EMA21_5_bars_ago, approximated by computing
               EMA21 at as_of and at as_of-5 and comparing)

        Requirements 15.1, 15.2
        """
        filtered = _filter_as_of(spy_bars, as_of)
        if not filtered:
            return RegimeResult(regime_ok=False, spy_close=0.0, spy_ema21=0.0)

        spy_close = filtered[-1].close

        # EMA21 at as_of
        ema21_today = compute_ema(spy_bars, 21, as_of)

        # EMA21 5 bars ago — recompute on bars ending 5 positions earlier
        if len(filtered) >= 6:
            ema21_5ago_date = filtered[-6].date
            ema21_5ago = compute_ema(spy_bars, 21, ema21_5ago_date)
        else:
            ema21_5ago = ema21_today  # not enough history — treat as flat

        ema_rising = ema21_today > ema21_5ago
        regime_ok = spy_close > ema21_today and ema_rising

        return RegimeResult(
            regime_ok=regime_ok,
            spy_close=spy_close,
            spy_ema21=ema21_today,
        )
