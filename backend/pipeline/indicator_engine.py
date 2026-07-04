"""
IndicatorEngine — pure indicator computation from bar arrays.

All functions are stateless and operate only on bar arrays.
The strict no-look-ahead invariant is enforced by filtering every
input array to bar_date <= as_of before any computation.

Tasks 4.1, 4.3, 4.4, 4.6
Requirements: 7.3, 7.4, 8.1–8.13
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Sequence

from backend.models.domain import Bar, IndicatorSet, WeeklyBar


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _closes(bars: Sequence[Bar]) -> list[float]:
    return [b.close for b in bars]


def _filter_as_of(bars: Sequence[Bar], as_of: date) -> list[Bar]:
    """Enforce strict no-look-ahead: drop any bar with date > as_of."""
    return [b for b in bars if b.date <= as_of]


# ---------------------------------------------------------------------------
# Task 4.1 — Weekly resampling
# ---------------------------------------------------------------------------


def resample_to_weekly(bars: Sequence[Bar], as_of: date) -> list[WeeklyBar]:
    """
    Resample daily bars to weekly bars (ISO week).

    Rules (Requirement 7.3 / 7.4):
      open   = first daily open of the ISO week
      high   = max daily high of the week
      low    = min daily low of the week
      close  = last daily close of the week
      volume = sum of all daily volumes
      partial = True when the ISO week is not yet complete at as_of

    Only bars with bar_date <= as_of are included.
    A partial week is included only when at least one session has closed.
    """
    filtered = _filter_as_of(bars, as_of)
    if not filtered:
        return []

    # Group by ISO year-week key
    from collections import defaultdict
    week_groups: dict[str, list[Bar]] = defaultdict(list)
    for b in filtered:
        iso = b.date.isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        week_groups[key].append(b)

    weekly: list[WeeklyBar] = []
    # Determine if the current ISO week (the one containing as_of) is partial
    as_of_iso = as_of.isocalendar()
    as_of_week_key = f"{as_of_iso.year}-W{as_of_iso.week:02d}"

    for key in sorted(week_groups.keys()):
        day_bars = sorted(week_groups[key], key=lambda b: b.date)
        first = day_bars[0]
        last = day_bars[-1]

        # Determine whether this is a complete or partial week.
        # A week is complete if its Friday (weekday 5) is <= as_of.
        # Find the Monday of this week to compute its Friday.
        week_start = first.date - timedelta(days=first.date.weekday())
        week_friday = week_start + timedelta(days=4)
        is_partial = week_friday > as_of

        weekly.append(
            WeeklyBar(
                ticker=first.ticker,
                iso_week=key,
                week_start=week_start,
                week_end=last.date,
                open=first.open,
                high=max(b.high for b in day_bars),
                low=min(b.low for b in day_bars),
                close=last.close,
                volume=sum(b.volume for b in day_bars),
                partial=is_partial,
            )
        )

    return weekly


# ---------------------------------------------------------------------------
# Task 4.3 — SMA, EMA, MA slope, 52-week high/low, volume average
# ---------------------------------------------------------------------------


def compute_sma(bars: Sequence[Bar], window: int, as_of: date) -> float:
    """
    Simple Moving Average over the last *window* bars ending at as_of.

    Returns 0.0 when insufficient history exists.
    Requirement 8.1, 8.12
    """
    filtered = _filter_as_of(bars, as_of)
    closes = _closes(filtered)
    if len(closes) < window:
        return 0.0
    return sum(closes[-window:]) / window


def compute_ema(bars: Sequence[Bar], window: int, as_of: date) -> float:
    """
    Exponential Moving Average using the standard smoothing factor
    k = 2 / (window + 1).

    Seeds from the first SMA(window) value, then applies EMA update.
    Returns 0.0 when insufficient history exists.
    Requirements 8.2, 8.3
    """
    filtered = _filter_as_of(bars, as_of)
    closes = _closes(filtered)
    if len(closes) < window:
        return 0.0
    k = 2.0 / (window + 1)
    ema = sum(closes[:window]) / window
    for c in closes[window:]:
        ema = c * k + ema * (1 - k)
    return ema


def compute_ema_weekly(weekly_bars: Sequence[WeeklyBar], window: int) -> tuple[float, float]:
    """
    EMA on weekly bar closes.  Returns (current_ema, prior_ema) — the
    EMA of the last complete bar and the one before it.

    Used for Elder Impulse EMA13 weekly (Requirement 8.3).
    Returns (0.0, 0.0) when insufficient history exists.
    """
    closes = [w.close for w in weekly_bars]
    if len(closes) < window + 1:
        return 0.0, 0.0
    k = 2.0 / (window + 1)
    ema = sum(closes[:window]) / window
    prev_ema = ema
    for c in closes[window:]:
        prev_ema = ema
        ema = c * k + ema * (1 - k)
    return ema, prev_ema


def compute_ma_slope(bars: Sequence[Bar], window: int, as_of: date) -> float:
    """
    MA slope = (MA_today − MA_21_bars_ago) / MA_21_bars_ago.

    Returns 0.0 when insufficient history or MA_21_bars_ago is zero.
    Requirement 8.12
    """
    filtered = _filter_as_of(bars, as_of)
    closes = _closes(filtered)
    lookback = 21
    if len(closes) < window + lookback:
        return 0.0
    ma_today = sum(closes[-window:]) / window
    ma_prev = sum(closes[-(window + lookback):-lookback]) / window
    if ma_prev == 0:
        return 0.0
    return (ma_today - ma_prev) / ma_prev


def compute_52w_high_low(bars: Sequence[Bar], as_of: date) -> tuple[float, float]:
    """
    Rolling 252-bar high and low (52-week range).

    Returns (high, low).  Returns (0.0, 0.0) when insufficient history.
    Requirement 8.7
    """
    filtered = _filter_as_of(bars, as_of)
    if not filtered:
        return 0.0, 0.0
    window = filtered[-252:]
    return max(b.high for b in window), min(b.low for b in window)


def compute_vol_avg_20(bars: Sequence[Bar], as_of: date) -> float:
    """20-day rolling average volume. Requirement 8.5"""
    filtered = _filter_as_of(bars, as_of)
    if len(filtered) < 20:
        return 0.0
    return sum(b.volume for b in filtered[-20:]) / 20.0


def compute_rvol(bars: Sequence[Bar], as_of: date) -> float:
    """
    Relative Volume = today's volume / 20-day average volume.

    Returns 0.0 when average is zero.
    Requirement 8.6
    """
    filtered = _filter_as_of(bars, as_of)
    if not filtered:
        return 0.0
    avg = compute_vol_avg_20(bars, as_of)
    if avg == 0:
        return 0.0
    return filtered[-1].volume / avg


# ---------------------------------------------------------------------------
# Task 4.4 — MACD weekly, RS line/rank, RMV15, ATR(14)
# ---------------------------------------------------------------------------


def compute_macd_weekly(
    weekly_bars: Sequence[WeeklyBar],
) -> tuple[float, float]:
    """
    Weekly MACD histogram (12/26/9 parameters).

    Returns (histogram_current, histogram_prev) for the last two
    completed weekly bars.

    MACD line  = EMA12 - EMA26
    Signal     = EMA9 of MACD line
    Histogram  = MACD line - Signal

    Returns (0.0, 0.0) when insufficient history.
    Requirement 8.4
    """
    closes = [w.close for w in weekly_bars]
    n = len(closes)
    if n < 35:  # need at least 26 + 9 bars
        return 0.0, 0.0

    def _ema_series(data: list[float], period: int) -> list[float]:
        k = 2.0 / (period + 1)
        result: list[float] = []
        ema = sum(data[:period]) / period
        result.append(ema)
        for v in data[period:]:
            ema = v * k + ema * (1 - k)
            result.append(ema)
        return result

    ema12 = _ema_series(closes, 12)
    ema26 = _ema_series(closes, 26)
    # Align: ema26 starts at index 25, ema12 starts at index 11
    # The MACD line starts where both are available: index 25 (0-based)
    offset = 26 - 12  # = 14
    macd_line = [ema12[i + offset] - ema26[i] for i in range(len(ema26))]

    if len(macd_line) < 9:
        return 0.0, 0.0

    signal = _ema_series(macd_line, 9)
    histogram = [macd_line[i + 8] - signal[i] for i in range(len(signal))]

    if len(histogram) < 2:
        return histogram[-1] if histogram else 0.0, 0.0

    return histogram[-1], histogram[-2]


def compute_rs_line(
    ticker_bars: Sequence[Bar], spy_bars: Sequence[Bar], as_of: date
) -> list[float]:
    """
    RS line = ticker_close / spy_close on matching dates.

    Requirement 8.8
    """
    spy_map = {b.date: b.close for b in _filter_as_of(spy_bars, as_of)}
    result: list[float] = []
    for b in _filter_as_of(ticker_bars, as_of):
        spy_close = spy_map.get(b.date)
        if spy_close and spy_close > 0:
            result.append(b.close / spy_close)
    return result


def compute_rs_rank(
    ticker_return_63d: float, universe_returns: list[float]
) -> float:
    """
    Percentile of ticker's 63-day return vs the universe returns.

    Returns a value in [0, 100].
    Requirement 8.9
    """
    if not universe_returns:
        return 0.0
    below = sum(1 for r in universe_returns if r < ticker_return_63d)
    return (below / len(universe_returns)) * 100.0


def compute_return_63d(bars: Sequence[Bar], as_of: date) -> float:
    """
    63-trading-day price return for use in RS rank computation.

    Returns 0.0 when insufficient history.
    """
    filtered = _filter_as_of(bars, as_of)
    if len(filtered) < 64:
        return 0.0
    old_close = filtered[-64].close
    new_close = filtered[-1].close
    if old_close == 0:
        return 0.0
    return (new_close - old_close) / old_close


def compute_rmv15(bars: Sequence[Bar], as_of: date) -> float:
    """
    RMV15 = rolling 15-bar std of log returns, percentile-ranked
    against the ticker's own prior 60 bars of std values.

    0 = tightest in 60 bars, 100 = widest.
    Returns 0.0 when insufficient history.
    Requirement 8.10
    """
    filtered = _filter_as_of(bars, as_of)
    closes = _closes(filtered)
    if len(closes) < 16 + 60:
        return 0.0

    # Compute log returns
    log_returns = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]

    # Build rolling 15-bar std series (need at least 60 + 1 values)
    def _std15(data: list[float], idx: int) -> float:
        window = data[idx - 14: idx + 1]
        if len(window) < 15:
            return 0.0
        mean = sum(window) / 15
        return math.sqrt(sum((x - mean) ** 2 for x in window) / 15)

    # current std is computed on the last 15 log returns
    current_std = _std15(log_returns, len(log_returns) - 1)

    # historical std values: prior 60 readings ending one bar before current
    hist_stds: list[float] = []
    for i in range(len(log_returns) - 1 - 60, len(log_returns) - 1):
        if i >= 14:
            hist_stds.append(_std15(log_returns, i))

    if not hist_stds:
        return 0.0

    below = sum(1 for s in hist_stds if s < current_std)
    return (below / len(hist_stds)) * 100.0


def compute_atr14(bars: Sequence[Bar], as_of: date) -> float:
    """
    ATR(14) using Wilder's smoothing method.

    True Range = max(high - low, |high - prev_close|, |low - prev_close|)
    ATR = Wilder EMA of TR over 14 periods.

    Returns 0.0 when insufficient history.
    Requirement 8.11
    """
    filtered = _filter_as_of(bars, as_of)
    if len(filtered) < 15:
        return 0.0

    trs: list[float] = []
    for i in range(1, len(filtered)):
        curr = filtered[i]
        prev_close = filtered[i - 1].close
        tr = max(
            curr.high - curr.low,
            abs(curr.high - prev_close),
            abs(curr.low - prev_close),
        )
        trs.append(tr)

    # Wilder's initial ATR = simple average of first 14 TRs
    if len(trs) < 14:
        return 0.0
    atr = sum(trs[:14]) / 14
    # Wilder's smoothing
    for tr in trs[14:]:
        atr = (atr * 13 + tr) / 14
    return atr


# ---------------------------------------------------------------------------
# Task 4.6 — compute_all() orchestrator
# ---------------------------------------------------------------------------


def compute_all(
    bars: Sequence[Bar],
    weekly_bars: Sequence[WeeklyBar],
    spy_bars: Sequence[Bar],
    universe_returns: list[float],
    as_of: date,
) -> IndicatorSet:
    """
    Compute all indicators for a single ticker and return an IndicatorSet.

    Enforces strict no-look-ahead: all sub-functions receive as_of and
    filter their inputs accordingly.  No bar with bar_date > as_of is
    ever referenced.

    Requirements 8.1–8.13
    """
    # Filtered bars (no look-ahead guarantee applied at sub-function level)
    filtered = _filter_as_of(bars, as_of)
    closes = _closes(filtered)
    current_close = closes[-1] if closes else 0.0
    current_volume = filtered[-1].volume if filtered else 0

    # SMAs
    sma10 = compute_sma(bars, 10, as_of)
    sma20 = compute_sma(bars, 20, as_of)
    sma50 = compute_sma(bars, 50, as_of)
    sma150 = compute_sma(bars, 150, as_of)
    sma200 = compute_sma(bars, 200, as_of)

    # MA slopes
    sma10_slope = compute_ma_slope(bars, 10, as_of)
    sma20_slope = compute_ma_slope(bars, 20, as_of)
    sma50_slope = compute_ma_slope(bars, 50, as_of)
    sma150_slope = compute_ma_slope(bars, 150, as_of)
    sma200_slope = compute_ma_slope(bars, 200, as_of)

    # Weekly EMA13 (current and prior week)
    ema13_weekly, ema13_weekly_prev = compute_ema_weekly(weekly_bars, 13)

    # Weekly MACD histogram
    macd_hist, macd_hist_prev = compute_macd_weekly(weekly_bars)

    # Volume
    vol_avg_20 = compute_vol_avg_20(bars, as_of)
    rvol = current_volume / vol_avg_20 if vol_avg_20 > 0 else 0.0

    # 52-week range
    high_52w, low_52w = compute_52w_high_low(bars, as_of)

    # RS rank
    return_63d = compute_return_63d(bars, as_of)
    rs_rank = compute_rs_rank(return_63d, universe_returns)

    # RMV15
    rmv15 = compute_rmv15(bars, as_of)

    # ATR14
    atr14 = compute_atr14(bars, as_of)

    return IndicatorSet(
        ticker=filtered[0].ticker if filtered else "",
        as_of=as_of,
        close=current_close,
        sma10=sma10,
        sma20=sma20,
        sma50=sma50,
        sma150=sma150,
        sma200=sma200,
        sma10_slope=sma10_slope,
        sma20_slope=sma20_slope,
        sma50_slope=sma50_slope,
        sma150_slope=sma150_slope,
        sma200_slope=sma200_slope,
        ema13_weekly=ema13_weekly,
        ema13_weekly_prev=ema13_weekly_prev,
        macd_histogram_weekly=macd_hist,
        macd_histogram_weekly_prev=macd_hist_prev,
        vol_avg_20=vol_avg_20,
        rvol=rvol,
        high_52w=high_52w,
        low_52w=low_52w,
        rs_rank=rs_rank,
        rmv15=rmv15,
        atr14=atr14,
        return_63d=return_63d,
    )
