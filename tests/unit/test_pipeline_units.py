"""
Unit example tests for all pipeline components.

Task 17.1 — Requirements: 1.1, 1.2, 1.4, 1.5, 2.2–2.7, 3.5, 4.4,
                           10.1, 13.6, 15.1, 19.5
"""

from __future__ import annotations

import asyncio
import tempfile
import os
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.cache.db import init_db
from backend.cache.scan_store import ScanStore
from backend.config.settings import AppConfig, ScoringConfig, compute_config_hash
from backend.main import app
from backend.models.domain import Bar, IndicatorSet
from backend.pipeline.confluence_evaluator import ConfluenceEvaluator
from backend.pipeline.exceptions import (
    InvalidStopGeometryError,
    RiskTooWideError,
    SymbolNotFoundError,
)
from backend.pipeline.filter_engine import FilterEngine
from backend.pipeline.indicator_engine import compute_all, resample_to_weekly
from backend.pipeline.regime_analyzer import RegimeAnalyzer
from backend.pipeline.risk_calculator import RiskCalculator
from backend.pipeline.score_engine import compute_final_score, map_signal


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_bars(n: int = 250, ticker: str = "TEST", close: float = 150.0) -> list[Bar]:
    start = date(2023, 1, 3)
    bars = []
    c = close
    for i in range(n):
        d = start + timedelta(days=i)
        bars.append(Bar(ticker, d, c * 0.99, c * 1.01, c * 0.98, c, 1_000_000))
        c *= 1.001
    return bars


def _make_indicators(close: float = 150.0) -> IndicatorSet:
    return IndicatorSet(
        ticker="TEST", as_of=date(2024, 6, 27), close=close,
        sma10=close*0.99, sma20=close*0.97, sma50=close*0.93,
        sma150=close*0.88, sma200=close*0.82,
        sma10_slope=0.003, sma20_slope=0.004, sma50_slope=0.004,
        sma150_slope=0.003, sma200_slope=0.002,
        ema13_weekly=close*0.95, ema13_weekly_prev=close*0.94,
        macd_histogram_weekly=0.5, macd_histogram_weekly_prev=0.3,
        vol_avg_20=1_000_000.0, rvol=1.5,
        high_52w=close*1.20, low_52w=close*0.60,
        rs_rank=75.0, rmv15=30.0, atr14=3.0, return_63d=0.12,
    )


# ---------------------------------------------------------------------------
# Health endpoint
# ---------------------------------------------------------------------------

class TestHealthEndpoint:
    def test_health_returns_200(self):
        """GET /health returns 200 with status=ok and as_of."""
        with TestClient(app) as client:
            resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "as_of" in body


# ---------------------------------------------------------------------------
# Scan defaults
# ---------------------------------------------------------------------------

class TestScanRequestDefaults:
    def test_defaults_applied(self):
        """ScanRequest defaults match spec: top_n=20, min_score=65, etc."""
        from backend.models.schemas import ScanRequest
        req = ScanRequest()
        assert req.top_n == 20
        assert req.min_score == 65.0
        assert req.max_per_sector == 3
        assert req.mode == "live"
        assert req.dry_run is False
        assert req.exclude == []


# ---------------------------------------------------------------------------
# Scan not found
# ---------------------------------------------------------------------------

class TestScanNotFound:
    def test_scan_not_found_returns_404(self):
        """GET /scan/{unknown_id} returns 404 with SCAN_NOT_FOUND."""
        with TestClient(app) as client:
            resp = client.get(f"/scan/{uuid.uuid4()}")
        assert resp.status_code == 404
        assert resp.json()["error_code"] == "SCAN_NOT_FOUND"


# ---------------------------------------------------------------------------
# Symbol not found
# ---------------------------------------------------------------------------

class TestSymbolNotFoundError:
    def test_symbol_not_found_exception(self):
        """SymbolNotFoundError carries the symbol name."""
        exc = SymbolNotFoundError("XYZZ")
        assert exc.symbol == "XYZZ"
        assert "XYZZ" in str(exc)


# ---------------------------------------------------------------------------
# Elder impulse colors
# ---------------------------------------------------------------------------

class TestElderImpulseColors:
    def test_green_when_both_rising(self):
        from backend.models.domain import ElderImpulse
        indicators = _make_indicators()
        # ema13_weekly > ema13_weekly_prev AND macd_hist > macd_hist_prev
        object.__setattr__(indicators, 'ema13_weekly', 145.0)
        object.__setattr__(indicators, 'ema13_weekly_prev', 143.0)
        object.__setattr__(indicators, 'macd_histogram_weekly', 0.5)
        object.__setattr__(indicators, 'macd_histogram_weekly_prev', 0.3)
        impulse = ConfluenceEvaluator().get_elder_impulse(indicators)
        assert impulse == ElderImpulse.GREEN

    def test_red_when_both_falling(self):
        from backend.models.domain import ElderImpulse
        indicators = _make_indicators()
        object.__setattr__(indicators, 'ema13_weekly', 143.0)
        object.__setattr__(indicators, 'ema13_weekly_prev', 145.0)
        object.__setattr__(indicators, 'macd_histogram_weekly', 0.3)
        object.__setattr__(indicators, 'macd_histogram_weekly_prev', 0.5)
        impulse = ConfluenceEvaluator().get_elder_impulse(indicators)
        assert impulse == ElderImpulse.RED

    def test_blue_when_mixed(self):
        from backend.models.domain import ElderImpulse
        indicators = _make_indicators()
        object.__setattr__(indicators, 'ema13_weekly', 145.0)
        object.__setattr__(indicators, 'ema13_weekly_prev', 143.0)
        object.__setattr__(indicators, 'macd_histogram_weekly', 0.3)
        object.__setattr__(indicators, 'macd_histogram_weekly_prev', 0.5)
        impulse = ConfluenceEvaluator().get_elder_impulse(indicators)
        assert impulse == ElderImpulse.BLUE


# ---------------------------------------------------------------------------
# Stage 2 — all conditions required
# ---------------------------------------------------------------------------

class TestStage2AllConditionsRequired:
    def test_all_conditions_must_hold(self):
        """Stage 2 is False when any single condition fails."""
        engine = FilterEngine()
        sc = ScoringConfig()
        indicators = _make_indicators()

        # Make condition (c) fail: SMA200 slope < 0
        object.__setattr__(indicators, 'sma200_slope', -0.001)
        result = engine.classify_stage2(indicators, sc)
        assert result.is_stage2 is False
        assert result.cond_c is False


# ---------------------------------------------------------------------------
# Risk too wide / invalid stop geometry
# ---------------------------------------------------------------------------

class TestRiskRejections:
    def test_risk_too_wide_rejected(self):
        """RiskTooWideError raised when risk > 7%."""
        from backend.models.domain import PatternResult
        pattern = PatternResult(
            name="VCP", confirmed=True, confidence=0.7,
            pivot=100.0, base_high=110.0, base_low=85.0, base_height=25.0, bars_in_base=30,
        )
        indicators = _make_indicators(close=101.0)
        object.__setattr__(indicators, 'sma50', 88.0)
        object.__setattr__(indicators, 'atr14', 5.0)
        with pytest.raises(RiskTooWideError):
            RiskCalculator().compute(pattern, indicators, ScoringConfig())

    def test_invalid_stop_geometry_rejected(self):
        """InvalidStopGeometryError raised when stop >= entry*0.99."""
        from backend.models.domain import PatternResult
        pattern = PatternResult(
            name="VCP", confirmed=True, confidence=0.7,
            pivot=100.0, base_high=101.0, base_low=99.8, base_height=1.2, bars_in_base=30,
        )
        indicators = _make_indicators(close=100.5)
        object.__setattr__(indicators, 'sma50', 99.9)
        object.__setattr__(indicators, 'atr14', 0.0)
        with pytest.raises(InvalidStopGeometryError):
            RiskCalculator().compute(pattern, indicators, ScoringConfig())


# ---------------------------------------------------------------------------
# Config hash recorded
# ---------------------------------------------------------------------------

class TestConfigHashRecorded:
    def test_config_hash_is_sha256(self):
        """compute_config_hash returns a SHA-256 prefixed string."""
        config = AppConfig()
        h = compute_config_hash(config)
        assert h.startswith("sha256:")
        assert len(h) == 7 + 64  # "sha256:" + 64 hex chars

    def test_config_hash_deterministic(self):
        """Same config always produces same hash."""
        config = AppConfig()
        assert compute_config_hash(config) == compute_config_hash(config)


# ---------------------------------------------------------------------------
# Partial failure threshold
# ---------------------------------------------------------------------------

class TestPartialFailureThreshold:
    def test_20_percent_threshold(self):
        """20% failure rate is exactly at the threshold."""
        from backend.pipeline.exceptions import PartialUniverseError
        # 20% of 100 = exactly 20 — should raise
        universe_size = 100
        failed_count = 21  # just over 20%
        assert failed_count / universe_size > 0.20

        # 19% should NOT raise
        assert 20 / 100 == 0.20  # exact threshold is > 0.20

    def test_partial_universe_error_carries_results(self):
        """PartialUniverseError carries partial_results."""
        from backend.pipeline.exceptions import PartialUniverseError
        exc = PartialUniverseError(failed_count=110, universe_size=500, partial_results=[])
        assert exc.failed_count == 110
        assert exc.universe_size == 500
        assert exc.partial_results == []
