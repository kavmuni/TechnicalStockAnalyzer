"""
AppConfig and ScoringConfig — all thresholds, weights, and parameters.

No magic numbers may appear in business logic. Every scoring weight,
filter threshold, and algorithm parameter is sourced from these classes.

Task 1.2 — Requirements: 12.10, 19.5, 20.3
"""

from __future__ import annotations

import hashlib
import json
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ScoringConfig(BaseSettings):
    """All scoring weights and thresholds. Sourced by every pipeline component."""

    model_config = SettingsConfigDict(env_prefix="SCORING_", env_file=".env", extra="ignore")

    # ------------------------------------------------------------------
    # Composite score weights (must sum to 1.0)
    # ------------------------------------------------------------------
    weight_volume: float = 0.40
    weight_structure: float = 0.30
    weight_pattern: float = 0.20
    weight_rs: float = 0.10

    # ------------------------------------------------------------------
    # Volume subscore caps (total = 40)
    # ------------------------------------------------------------------
    vol_trend_max: float = 15.0
    breakout_vol_max: float = 15.0
    base_dryup_max: float = 10.0
    breakout_vol_scale_factor: float = 2.0  # 2.0× = max breakout vol

    # ------------------------------------------------------------------
    # Structure subscore points (total = 30)
    # ------------------------------------------------------------------
    struct_above_sma200: float = 10.0
    struct_aligned_smas: float = 8.0
    struct_rising_ma_max: float = 7.0          # up to 7 pts for rising MAs
    struct_rising_sma20_pts: float = 2.0
    struct_rising_sma50_pts: float = 2.0
    struct_rising_sma200_pts: float = 2.0
    struct_rising_sma10_pts: float = 1.0
    struct_proximity_5pct: float = 5.0         # close within 5% of SMA20
    struct_proximity_10pct: float = 3.0        # close within 10% of SMA20
    struct_proximity_15pct: float = 1.0        # close within 15% of SMA20

    # ------------------------------------------------------------------
    # Pattern subscore (total = 20)
    # ------------------------------------------------------------------
    pattern_min_confidence: float = 0.4
    pattern_confirmed_pts: float = 12.0
    pattern_confidence_multiplier: float = 5.0
    pattern_confidence_bonus_threshold: float = 0.5
    pattern_confidence_bonus_pts: float = 3.0
    pattern_no_pattern_cap: float = 5.0

    # ------------------------------------------------------------------
    # RS subscore thresholds (total = 10)
    # ------------------------------------------------------------------
    rs_tier_high: float = 80.0
    rs_pts_high: float = 10.0
    rs_tier_mid: float = 70.0
    rs_pts_mid: float = 7.0
    rs_tier_low: float = 50.0
    rs_pts_low: float = 4.0

    # ------------------------------------------------------------------
    # Signal mapping thresholds
    # ------------------------------------------------------------------
    signal_buy_threshold: float = 70.0
    signal_watch_threshold: float = 50.0

    # ------------------------------------------------------------------
    # Final score weights (must sum to 1.0)
    # ------------------------------------------------------------------
    final_weight_composite: float = 0.40
    final_weight_minervini: float = 0.20
    final_weight_rmv15: float = 0.15
    final_weight_rs_rank: float = 0.15
    final_weight_elder: float = 0.10

    # Elder weekly impulse points
    elder_pts_green: float = 100.0
    elder_pts_blue: float = 50.0
    elder_pts_red: float = 0.0

    # ------------------------------------------------------------------
    # Hard filter thresholds
    # ------------------------------------------------------------------
    h2_min_above_52w_low: float = 0.50          # close >= 1.50 × low_52w
    h3_max_below_52w_high: float = 0.35         # close >= 0.65 × high_52w
    h4_lookback_days: int = 5
    h5_earnings_window_days: int = 10

    # ------------------------------------------------------------------
    # Stage 2 classification thresholds
    # ------------------------------------------------------------------
    stage2_sma50_slope_min: float = 0.003       # +0.3%
    stage2_sma200_slope_min: float = 0.0
    stage2_min_above_52w_low: float = 1.30
    stage2_min_pct_of_52w_high: float = 0.75

    # ------------------------------------------------------------------
    # Extension guardrail
    # ------------------------------------------------------------------
    ext_5d_pct_threshold: float = 0.10
    ext_10d_pct_threshold: float = 0.15
    ext_above_sma20_threshold: float = 0.10
    ext_above_sma50_threshold: float = 0.15
    ext_above_pivot_threshold: float = 0.05
    ext_score_penalty: int = 20
    ext_severity_threshold: int = 2

    # ------------------------------------------------------------------
    # Market regime
    # ------------------------------------------------------------------
    regime_ema_window: int = 21
    regime_ema_rising_lookback: int = 5
    regime_score_multiplier: float = 0.65

    # ------------------------------------------------------------------
    # Risk calculator
    # ------------------------------------------------------------------
    entry_lower_offset: float = 0.001           # pivot × 1.001
    entry_upper_offset: float = 0.02            # pivot × 1.02
    stop_atr_multiplier: float = 2.0
    stop_buffer: float = 0.999
    max_risk_pct: float = 0.07                  # 7%
    account_risk_pct: float = 0.01              # 1% of account per trade
    portfolio_cap_pct: float = 0.12             # 12% total position hints

    # ------------------------------------------------------------------
    # Minervini Trend Template
    # ------------------------------------------------------------------
    minervini_min_pass_count: int = 6
    minervini_max_pct_from_pivot: float = 0.05
    minervini_min_composite_score: float = 60.0

    # ------------------------------------------------------------------
    # Stine 30-Week Superstock
    # ------------------------------------------------------------------
    stine_max_pct_below_52w_high: float = 0.25  # (high - close)/high <= 25%
    stine_sma150_rising_lookback: int = 20

    # ------------------------------------------------------------------
    # Liquidity gate
    # ------------------------------------------------------------------
    liquidity_min_close: float = 10.0
    liquidity_min_avg_dollar_vol: float = 20_000_000.0
    liquidity_min_history_days: int = 150


class APIConfig(BaseSettings):
    """API client settings."""

    model_config = SettingsConfigDict(env_prefix="API_", env_file=".env", extra="ignore")

    max_concurrent: int = 5                      # paid plan; set 1 for free tier
    timeout_s: float = 10.0
    retry_backoff: list[float] = Field(default=[1.0, 2.0, 4.0])
    bar_lookback_calendar_days: int = 430        # ~430 calendar days ≈ 300 trading days
    spy_lookback_calendar_days: int = 365


class AppConfig(BaseSettings):
    """
    Root application configuration.

    All environment variables are read at startup.
    No API key is required — data is sourced from Yahoo Finance (no auth).
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Sub-configs are instantiated as nested objects.
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    api: APIConfig = Field(default_factory=APIConfig)

    # Infrastructure paths
    scan_store_path: str = "scans.db"
    bar_cache_path: str = "bar_cache.db"

    # Logging
    log_level: str = "INFO"


def compute_config_hash(config: AppConfig) -> str:
    """
    Return the SHA-256 hex digest of the serialized AppConfig.

    The hash is recorded on every ScanResult to enable deterministic
    replay: identical (as_of, config_hash, universe_snapshot) inputs
    must produce byte-identical outputs.

    Only `scoring` and `api` sub-configs are hashed — infrastructure
    paths and log level do not affect pipeline outputs.
    """
    # Serialize only the fields that influence pipeline behaviour.
    payload = {
        "scoring": config.scoring.model_dump(),
        "api": {
            "max_concurrent": config.api.max_concurrent,
            "timeout_s": config.api.timeout_s,
            "retry_backoff": config.api.retry_backoff,
            "bar_lookback_calendar_days": config.api.bar_lookback_calendar_days,
            "spy_lookback_calendar_days": config.api.spy_lookback_calendar_days,
        },
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()
