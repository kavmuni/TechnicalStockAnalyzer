"""
Domain dataclasses — Bar, WeeklyBar, IndicatorSet, PatternResult,
FilterResult, Stage2Result, StrategyResult, ElderImpulse,
ExtensionResult, RiskResult, SubScores, RegimeResult.

These are pure data containers with no business logic.
All pipeline components accept and return these types.

Task 2.1 — Requirements: 7.3, 19.1, 19.2, 19.4
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum


# ---------------------------------------------------------------------------
# Raw bar types
# ---------------------------------------------------------------------------


@dataclass
class Bar:
    """One daily OHLCV record, adjusted for splits and dividends."""

    ticker: str
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    vwap: float | None = None


@dataclass
class WeeklyBar:
    """
    One weekly OHLCV bar resampled from daily bars.

    Aggregation rules (per design):
      open   = first daily open of the ISO week
      high   = maximum daily high of the week
      low    = minimum daily low of the week
      close  = last daily close of the week
      volume = sum of all daily volumes in the week
    """

    ticker: str
    iso_week: str       # e.g. "2024-W23"
    week_start: date
    week_end: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    partial: bool       # True if the ISO week is not yet complete


# ---------------------------------------------------------------------------
# Indicators
# ---------------------------------------------------------------------------


@dataclass
class IndicatorSet:
    """
    All computed technical indicators for a single ticker as of `as_of`.

    Every field is derived exclusively from bars with bar_date <= as_of
    (no look-ahead).
    """

    ticker: str
    as_of: date
    close: float

    # Simple Moving Averages (daily)
    sma10: float
    sma20: float
    sma50: float
    sma150: float
    sma200: float

    # MA slopes: (MA_today - MA_21_bars_ago) / MA_21_bars_ago
    sma10_slope: float
    sma20_slope: float
    sma50_slope: float
    sma150_slope: float
    sma200_slope: float

    # Weekly EMA13 (current and prior week, for Elder Impulse)
    ema13_weekly: float
    ema13_weekly_prev: float

    # Weekly MACD histogram (12/26/9, current and prior week)
    macd_histogram_weekly: float
    macd_histogram_weekly_prev: float

    # Volume
    vol_avg_20: float       # 20-day rolling average volume
    rvol: float             # today's volume / vol_avg_20

    # 52-week range (rolling 252 trading days)
    high_52w: float
    low_52w: float

    # Relative strength
    rs_rank: float          # 0–100 percentile vs universe

    # Volatility
    rmv15: float            # 0–100 percentile of 15-bar log-return std
    atr14: float            # Wilder ATR over 14 bars

    # Return used for RS rank computation
    return_63d: float       # 63-day price return


# ---------------------------------------------------------------------------
# Pattern detection
# ---------------------------------------------------------------------------


@dataclass
class PatternResult:
    """
    Result of a single pattern detector pass.

    `name` is None when no pattern is detected or when confidence < 0.4.
    `pivot`, `base_high`, `base_low`, `base_height`, `bars_in_base` are
    None for the null-pattern sentinel.
    """

    name: str | None            # "VCP" | "FlatBase" | "DarvasBox" | "TightFlag" | None
    confirmed: bool
    confidence: float           # 0.0–1.0
    pivot: float | None
    base_high: float | None
    base_low: float | None
    base_height: float | None
    bars_in_base: int | None


# Sentinel returned when no pattern reaches confidence >= 0.4
NULL_PATTERN = PatternResult(
    name=None,
    confirmed=False,
    confidence=0.0,
    pivot=None,
    base_high=None,
    base_low=None,
    base_height=None,
    bars_in_base=None,
)


# ---------------------------------------------------------------------------
# Filter results
# ---------------------------------------------------------------------------


@dataclass
class FilterResult:
    """
    Outcome of applying hard filters H1–H5 to a ticker.

    `failing_rule` is set to the first rule that fails (e.g. "H2").
    `signal` is "AVOID" when any filter fails, "CONTINUE" otherwise.
    """

    h1_pass: bool
    h2_pass: bool
    h3_pass: bool
    h4_pass: bool
    h5_pass: bool
    failing_rule: str | None    # e.g. "H2" or None if all pass
    signal: str                 # "AVOID" | "CONTINUE"


@dataclass
class Stage2Result:
    """
    Result of Stage 2 institutional uptrend classification.

    All five conditions must be simultaneously true for `is_stage2=True`.
    """

    is_stage2: bool
    cond_a: bool    # close > SMA50 > SMA200
    cond_b: bool    # SMA50 slope > +0.3%
    cond_c: bool    # SMA200 slope >= 0%
    cond_d: bool    # close >= 1.30 × low_52w
    cond_e: bool    # close >= 0.75 × high_52w


# ---------------------------------------------------------------------------
# Strategy results
# ---------------------------------------------------------------------------


class ElderImpulse(str, Enum):
    """Weekly Elder Impulse color classification."""

    GREEN = "GREEN"   # EMA13 rising AND MACD histogram rising
    RED = "RED"       # EMA13 falling AND MACD histogram falling
    BLUE = "BLUE"     # mixed


@dataclass
class StrategyResult:
    """
    Outcome of evaluating one institutional trading strategy.

    `pass_count` is populated for Minervini only (0–10).
    `details` holds per-condition pass/fail flags for transparency.
    """

    name: str               # "minervini" | "stine" | "elder_weekly"
    triggered: bool
    pass_count: int | None  # Minervini only
    details: dict           # per-condition flags


# ---------------------------------------------------------------------------
# Scoring intermediates
# ---------------------------------------------------------------------------


@dataclass
class SubScores:
    """Individual subscore components that feed into the composite score."""

    volume_subscore: float      # 0–40
    structure_subscore: float   # 0–30
    pattern_subscore: float     # 0–20
    rs_subscore: float          # 0–10
    composite_score: float      # 0–100


@dataclass
class ExtensionResult:
    """
    Extension guardrail evaluation.

    `severity` accumulates penalty points (0–7).
    `chasing` is True when close > pivot by more than 5%.
    `score_penalty` is 20 when severity >= 2, else 0.
    `signal_demotion` is True when chasing is True.
    """

    severity: int           # 0–7
    chasing: bool
    score_penalty: int      # 0 or 20
    signal_demotion: bool


# ---------------------------------------------------------------------------
# Risk calculation
# ---------------------------------------------------------------------------


@dataclass
class RiskResult:
    """Trade parameters computed by the Risk_Calculator."""

    entry_lower: float
    entry_upper: float
    entry_midpoint: float
    stop: float
    risk_pct: float
    target_1: float
    target_2: float
    position_size_hint_pct_account: float   # fraction of account (e.g. 0.025 = 2.5%)


# ---------------------------------------------------------------------------
# Market regime
# ---------------------------------------------------------------------------


@dataclass
class RegimeResult:
    """SPY market regime computed by the Regime_Analyzer."""

    regime_ok: bool         # True = risk_on, False = risk_off
    spy_close: float
    spy_ema21: float
