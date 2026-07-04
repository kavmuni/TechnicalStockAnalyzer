"""
Pydantic API schemas — Candidate, ScanRequest, ScanResult, ErrorResponse.

These are the request/response bodies used by the FastAPI endpoints.
Candidate wraps the domain dataclasses and serialises them for the
JSON API.  ScanRequest / ScanResult define the POST /scan contract.

Task 2.1 — Requirements: 7.3, 19.1, 19.2, 19.4
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from backend.models.domain import (
    ElderImpulse,
    ExtensionResult,
    FilterResult,
    PatternResult,
    Stage2Result,
    StrategyResult,
    SubScores,
)


# ---------------------------------------------------------------------------
# Nested serialisable wrappers
# (Pydantic can serialise dataclasses directly; these re-export them so
#  FastAPI auto-generates the OpenAPI schema correctly.)
# ---------------------------------------------------------------------------


class PatternResultSchema(BaseModel):
    name: str | None
    confirmed: bool
    confidence: float
    pivot: float | None
    base_high: float | None
    base_low: float | None
    base_height: float | None
    bars_in_base: int | None

    model_config = {"from_attributes": True}


class FilterResultSchema(BaseModel):
    h1_pass: bool
    h2_pass: bool
    h3_pass: bool
    h4_pass: bool
    h5_pass: bool
    failing_rule: str | None
    signal: str

    model_config = {"from_attributes": True}


class Stage2ResultSchema(BaseModel):
    is_stage2: bool
    cond_a: bool
    cond_b: bool
    cond_c: bool
    cond_d: bool
    cond_e: bool

    model_config = {"from_attributes": True}


class StrategyResultSchema(BaseModel):
    name: str
    triggered: bool
    pass_count: int | None
    details: dict

    model_config = {"from_attributes": True}


class SubScoresSchema(BaseModel):
    volume_subscore: float
    structure_subscore: float
    pattern_subscore: float
    rs_subscore: float
    composite_score: float

    model_config = {"from_attributes": True}


class ExtensionResultSchema(BaseModel):
    severity: int
    chasing: bool
    score_penalty: int
    signal_demotion: bool

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Candidate — one ranked result entry
# ---------------------------------------------------------------------------


class Candidate(BaseModel):
    """
    A single bullish candidate returned in a scan result.

    Contains all trade parameters, scores, and intermediate signals
    needed to display in the UI and for the debug endpoint.
    """

    symbol: str
    sector: str
    signal: str                         # "BUY" | "WATCH" | "AVOID"
    final_score: float
    composite_score: float
    stage: int                          # 2 for all survivors; kept for future use

    # Pattern
    pattern: PatternResultSchema

    # Strategy confluence
    strategies_passing: list[str]       # e.g. ["minervini", "stine"]
    minervini_pass_count: int

    # Indicator snapshots
    rs_rank: float
    rmv15: float
    rvol_today: float
    atr_14: float

    # Extension guardrail
    extension_severity: int
    chasing: bool

    # Trade parameters
    entry_zone: tuple[float, float]     # (lower, upper)
    stop: float
    risk_pct: float
    target_1: float
    target_2: float
    position_size_hint_pct_account: float

    # Human-readable thesis
    thesis: str

    # Intermediate signals (populated for /ticker debug endpoint)
    filter_result: FilterResultSchema
    stage2_result: Stage2ResultSchema
    strategy_results: list[StrategyResultSchema]
    subscores: SubScoresSchema


# ---------------------------------------------------------------------------
# POST /scan request body
# ---------------------------------------------------------------------------


class RuleOverrides(BaseModel):
    """
    Optional per-scan overrides for ScoringConfig thresholds.

    Only supplied fields override the server defaults — unset fields
    use the server's configured values.  This allows the Rules screen
    to send only the fields the user actually changed.
    """
    # Hard filter thresholds
    h2_min_above_52w_low: float | None = None
    h3_max_below_52w_high: float | None = None
    h4_lookback_days: int | None = None

    # Stage 2
    stage2_sma50_slope_min: float | None = None
    stage2_min_above_52w_low: float | None = None
    stage2_min_pct_of_52w_high: float | None = None

    # Composite score weights
    weight_volume: float | None = None
    weight_structure: float | None = None
    weight_pattern: float | None = None
    weight_rs: float | None = None

    # Signal thresholds
    signal_buy_threshold: float | None = None
    signal_watch_threshold: float | None = None

    # Minervini
    minervini_min_pass_count: int | None = None
    minervini_min_composite_score: float | None = None

    # Risk
    max_risk_pct: float | None = None
    stop_atr_multiplier: float | None = None

    # Regime
    regime_score_multiplier: float | None = None

    # Liquidity
    liquidity_min_close: float | None = None
    liquidity_min_history_days: int | None = None


class ScanRequest(BaseModel):
    """
    Optional JSON body for POST /scan.

    All fields have defaults matching the design specification.
    """

    tickers: list[str] = Field(
        default_factory=list,
        description="List of ticker symbols to scan (e.g. ['RELIANCE.NS', 'INFY.NS', 'AAPL']). Required — Yahoo Finance has no bulk ticker list endpoint.",
    )
    rule_overrides: RuleOverrides | None = Field(
        default=None,
        description="Optional per-scan rule overrides. Unset fields use server defaults.",
    )
    as_of: date | None = Field(
        default=None,
        description="Scan date (YYYY-MM-DD). Defaults to latest closed trading day.",
    )
    top_n: int = Field(default=20, ge=1, le=500, description="Maximum candidates to return.")
    min_score: float = Field(default=65.0, ge=0.0, le=100.0, description="Minimum final score threshold.")
    max_per_sector: int = Field(default=3, ge=1, description="Maximum candidates per GICS sector.")
    exclude: list[str] = Field(default_factory=list, description="Ticker symbols to exclude from results.")
    request_id: str | None = Field(
        default=None,
        description="Client-supplied idempotency key. Duplicate within 60 s returns cached result.",
    )
    mode: Literal["live", "backtest"] = Field(
        default="live",
        description="'live' uses latest data; 'backtest' reconstructs universe at as_of.",
    )
    dry_run: bool = Field(
        default=False,
        description="If true, validates request and returns mock structure without running the pipeline.",
    )


# ---------------------------------------------------------------------------
# POST /scan / GET /scan/{id} response body
# ---------------------------------------------------------------------------


class ScanResult(BaseModel):
    """
    Complete scan result returned by POST /scan and GET /scan/{scan_id}.

    Persisted verbatim to the scan_results table so GET /scan/{id}
    can return byte-identical JSON.
    """

    scan_id: str = Field(description="UUID assigned to this scan.")
    as_of: date = Field(description="Scan date used for all indicator computations.")
    horizon_days: int = Field(default=30, description="Forward-looking horizon in trading days.")
    config_hash: str = Field(description="SHA-256 of the active AppConfig for deterministic replay.")
    market_regime: Literal["risk_on", "risk_off"] = Field(description="SPY regime at as_of.")
    spy_close: float = Field(description="SPY closing price at as_of.")
    spy_ema21: float = Field(description="SPY 21-day EMA at as_of.")
    universe_size_after_liquidity: int = Field(description="Tickers remaining after liquidity gate.")
    candidates_passing_all_gates: int = Field(description="Tickers that passed all pipeline gates.")
    candidates_returned: int = Field(description="Candidates in the results list.")
    api_calls_used: int = Field(description="Total outbound Massive API calls made during this scan.")
    results: list[Candidate] = Field(default_factory=list, description="Ranked candidates.")


# ---------------------------------------------------------------------------
# Error response envelope (all non-2xx responses)
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    """
    Standardised error envelope.

    Every non-2xx response from the API must include all five fields.
    Requirement 1.2.
    """

    error_code: str = Field(description="Machine-readable error identifier.")
    message: str = Field(description="Human-readable description of the error.")
    request_id: str = Field(description="Echo of the client request_id, or server-generated UUID.")
    partial_results_available: bool = Field(
        default=False,
        description="True when a partial ScanResult was produced despite the error.",
    )
    details: dict = Field(default_factory=dict, description="Additional structured context.")
