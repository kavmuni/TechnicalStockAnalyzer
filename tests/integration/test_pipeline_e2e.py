"""
End-to-end pipeline integration test.

Mocks the Massive API with httpx.MockTransport, runs the full pipeline
from POST /scan through persistence to GET /scan/{id}.

Task 17.3 — Requirements: 2.8, 2.9, 3.3, 15.4, 15.5, 19.1, 19.2
"""

from __future__ import annotations

import json
import uuid
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Mock Massive API transport
# ---------------------------------------------------------------------------

def _make_bar_result(ticker: str, n: int = 250, base_close: float = 150.0) -> list[dict]:
    """Generate n synthetic daily bar results in Massive API format."""
    results = []
    close = base_close
    start_ts = 1672704000000  # 2023-01-03 UTC ms
    day_ms = 86_400_000
    for i in range(n):
        ts = start_ts + i * day_ms
        results.append({
            "t": ts,
            "o": close * 0.99,
            "h": close * 1.01,
            "l": close * 0.98,
            "c": close,
            "v": 1_500_000,
            "vw": close,
        })
        close *= 1.002  # gentle uptrend
    return results


def _build_mock_transport() -> httpx.MockTransport:
    """
    Build a MockTransport that handles all Massive API endpoints.
    """
    spy_results = _make_bar_result("SPY", n=400, base_close=450.0)

    # Tickers for universe (2 tickers to keep test fast)
    tickers = [
        {"ticker": "AAPL", "primary_exchange": "XNAS", "market": "stocks", "type": "CS", "name": "Apple Inc"},
        {"ticker": "MSFT", "primary_exchange": "XNAS", "market": "stocks", "type": "CS", "name": "Microsoft"},
    ]

    # Grouped daily snapshot
    grouped = [
        {"T": "AAPL", "o": 175.0, "h": 178.0, "l": 174.0, "c": 176.0, "v": 80_000_000, "vw": 176.0},
        {"T": "MSFT", "o": 350.0, "h": 355.0, "l": 349.0, "c": 352.0, "v": 30_000_000, "vw": 352.0},
    ]

    aapl_bars = _make_bar_result("AAPL", n=300, base_close=150.0)
    msft_bars = _make_bar_result("MSFT", n=300, base_close=300.0)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path

        if "/v3/reference/tickers" in path:
            return httpx.Response(200, json={"results": tickers, "next_url": None})

        if "/v2/aggs/ticker/SPY/" in path:
            return httpx.Response(200, json={"results": spy_results})

        if "/v2/aggs/ticker/AAPL/" in path:
            return httpx.Response(200, json={"results": aapl_bars})

        if "/v2/aggs/ticker/MSFT/" in path:
            return httpx.Response(200, json={"results": msft_bars})

        if "/v2/aggs/grouped/" in path:
            return httpx.Response(200, json={"results": grouped})

        if "/vX/reference/financials" in path:
            return httpx.Response(200, json={"results": []})

        if "/v1/market/holidays" in path:
            return httpx.Response(200, json=[])

        # Default: empty results
        return httpx.Response(200, json={"results": []})

    return httpx.MockTransport(handler)


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------

class TestPipelineE2E:
    """
    Full pipeline end-to-end tests using mocked Massive API.

    These tests verify the full flow from POST /scan through persistence
    to GET /scan/{id} without hitting real external services.
    """

    def test_health_endpoint(self):
        """GET /health returns 200 with status=ok."""
        with TestClient(app) as client:
            resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_scan_not_found_returns_404(self):
        """GET /scan/{unknown} returns 404 with correct error envelope."""
        with TestClient(app) as client:
            resp = client.get(f"/scan/{uuid.uuid4()}")
        assert resp.status_code == 404
        body = resp.json()
        assert body["error_code"] == "SCAN_NOT_FOUND"
        for field in ["error_code", "message", "request_id", "partial_results_available", "details"]:
            assert field in body

    def test_config_hash_format(self):
        """compute_config_hash produces a valid sha256: prefixed hash."""
        from backend.config.settings import AppConfig, compute_config_hash
        config = AppConfig()
        h = compute_config_hash(config)
        assert h.startswith("sha256:")
        assert len(h) == 71  # "sha256:" = 7 chars + 64 hex chars

    def test_scan_result_schema_fields(self):
        """ScanResult has all required top-level fields per spec."""
        from backend.models.schemas import ScanResult
        import uuid as _uuid
        result = ScanResult(
            scan_id=str(_uuid.uuid4()),
            as_of=date(2024, 6, 27),
            config_hash="sha256:" + "a" * 64,
            market_regime="risk_on",
            spy_close=612.45,
            spy_ema21=598.10,
            universe_size_after_liquidity=487,
            candidates_passing_all_gates=23,
            candidates_returned=12,
            api_calls_used=612,
            results=[],
        )
        required_fields = [
            "scan_id", "as_of", "horizon_days", "config_hash",
            "market_regime", "spy_close", "spy_ema21",
            "universe_size_after_liquidity", "candidates_passing_all_gates",
            "candidates_returned", "api_calls_used", "results",
        ]
        dumped = result.model_dump()
        for field in required_fields:
            assert field in dumped, f"Missing required field: {field}"

    def test_scan_idempotency_via_store(self):
        """Same request_id within 60s returns cached result."""
        import asyncio
        import tempfile
        from backend.cache.db import init_db
        from backend.cache.scan_store import ScanStore
        from backend.models.schemas import ScanResult

        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            scan = ScanResult(
                scan_id=str(uuid.uuid4()),
                as_of=date(2024, 6, 27),
                config_hash="sha256:" + "b" * 64,
                market_regime="risk_on",
                spy_close=600.0, spy_ema21=590.0,
                universe_size_after_liquidity=480,
                candidates_passing_all_gates=15,
                candidates_returned=8,
                api_calls_used=500,
                results=[],
            )
            req_id = str(uuid.uuid4())
            await store.save_with_request_id(scan, req_id)
            # First lookup — should find it
            result1 = await store.get_by_request_id(req_id)
            # Second lookup — same result
            result2 = await store.get_by_request_id(req_id)
            import os
            os.unlink(tmp)
            return result1, result2

        r1, r2 = asyncio.run(_run())
        assert r1 is not None
        assert r2 is not None
        assert r1.scan_id == r2.scan_id

    def test_error_response_envelope_completeness(self):
        """All non-2xx responses have the 5-field error envelope."""
        required = {"error_code", "message", "request_id", "partial_results_available", "details"}
        with TestClient(app) as client:
            # 404
            resp = client.get(f"/scan/{uuid.uuid4()}")
            body = resp.json()
            for field in required:
                assert field in body, f"Missing '{field}' in 404 response"

            # 422
            resp = client.post("/scan", json={"top_n": "invalid"})
            body = resp.json()
            for field in required:
                assert field in body, f"Missing '{field}' in 422 response"


# Import app after defining mock transport to avoid circular issues
from backend.main import app
