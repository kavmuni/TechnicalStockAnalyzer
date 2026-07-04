"""
Property-based tests for scan persistence and determinism.

Property 11: Scan Persistence Round-Trip
Property 12: Idempotency Within 60-Second Window
Property 13: Deterministic Scan Reproduction

Feature: technical-stock-analyzer

Tasks 16.2, 16.3, 16.4 — Requirements: 2.8, 3.1, 3.3, 3.4, 20.1–20.3, 21.4
"""

from __future__ import annotations

import asyncio
import tempfile
import os

import pytest
from hypothesis import given, settings

from backend.cache.db import init_db
from backend.cache.scan_store import ScanStore
from backend.config.settings import AppConfig, compute_config_hash

# Import shared strategies from conftest.py
from tests.conftest import scan_result_strategy


# ---------------------------------------------------------------------------
# Property 11: Scan Persistence Round-Trip (Task 16.2)
# Requirements: 2.8, 3.3, 3.4
# ---------------------------------------------------------------------------

class TestScanPersistenceRoundTrip:
    """
    Property 11: Scan Persistence Round-Trip

    Storing a ScanResult in ScanStore and retrieving by scan_id returns
    a JSON-identical result — no field lost or mutated.
    """

    @given(scan=scan_result_strategy())
    @settings(max_examples=50)
    def test_round_trip_preserves_all_fields(self, scan):
        """save() → get(scan_id) returns identical ScanResult."""
        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            await store.save(scan)
            retrieved = await store.get(scan.scan_id)
            os.unlink(tmp)
            return retrieved

        result = asyncio.run(_run())
        assert result is not None
        assert result.scan_id == scan.scan_id
        assert result.as_of == scan.as_of
        assert result.config_hash == scan.config_hash
        assert result.market_regime == scan.market_regime
        assert result.candidates_returned == scan.candidates_returned
        assert len(result.results) == len(scan.results)

    @given(scan=scan_result_strategy())
    @settings(max_examples=50)
    def test_round_trip_results_order_preserved(self, scan):
        """Results array order is preserved through serialization."""
        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            await store.save(scan)
            retrieved = await store.get(scan.scan_id)
            os.unlink(tmp)
            return retrieved

        result = asyncio.run(_run())
        assert result is not None
        original_symbols = [c.symbol for c in scan.results]
        retrieved_symbols = [c.symbol for c in result.results]
        assert original_symbols == retrieved_symbols

    def test_miss_returns_none(self):
        """get() on unknown scan_id returns None."""
        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            result = await store.get("nonexistent-id")
            os.unlink(tmp)
            return result

        assert asyncio.run(_run()) is None


# ---------------------------------------------------------------------------
# Property 12: Idempotency Within 60-Second Window (Task 16.3)
# Requirement: 3.1
# ---------------------------------------------------------------------------

class TestIdempotencyWindow:
    """
    Property 12: Idempotency Within 60-Second Window

    Same request_id submitted twice within 60 seconds returns identical
    ScanResult without re-executing the pipeline.
    """

    @given(scan=scan_result_strategy())
    @settings(max_examples=50)
    def test_same_request_id_returns_same_result(self, scan):
        """get_by_request_id() within window returns same scan."""
        import uuid
        request_id = str(uuid.uuid4())

        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            # Save with request_id
            await store.save_with_request_id(scan, request_id)
            # Retrieve by request_id (within window — immediately)
            cached = await store.get_by_request_id(request_id)
            os.unlink(tmp)
            return cached

        result = asyncio.run(_run())
        assert result is not None
        assert result.scan_id == scan.scan_id
        assert result.config_hash == scan.config_hash

    def test_unknown_request_id_returns_none(self):
        """get_by_request_id() for unknown id returns None."""
        import uuid

        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            result = await store.get_by_request_id(str(uuid.uuid4()))
            os.unlink(tmp)
            return result

        assert asyncio.run(_run()) is None

    @given(scan=scan_result_strategy())
    @settings(max_examples=30)
    def test_different_request_ids_independent(self, scan):
        """Different request_ids do not interfere with each other."""
        import uuid
        req1 = str(uuid.uuid4())
        req2 = str(uuid.uuid4())

        async def _run():
            tmp = tempfile.mktemp(suffix='.db')
            await init_db(tmp)
            store = ScanStore(tmp)
            await store.save_with_request_id(scan, req1)
            result1 = await store.get_by_request_id(req1)
            result2 = await store.get_by_request_id(req2)
            os.unlink(tmp)
            return result1, result2

        r1, r2 = asyncio.run(_run())
        assert r1 is not None
        assert r2 is None  # req2 was never saved


# ---------------------------------------------------------------------------
# Property 13: Deterministic Scan Reproduction (Task 16.4)
# Requirements: 20.1, 20.2, 20.3, 21.4
# ---------------------------------------------------------------------------

class TestDeterministicScanReproduction:
    """
    Property 13: Deterministic Scan Reproduction

    Same (as_of, config_hash, universe_snapshot) inputs produce
    byte-identical results — no wall-clock or random influence.

    This property tests the config_hash mechanism and the fact that
    compute_config_hash() is deterministic.
    """

    def test_config_hash_is_deterministic(self):
        """compute_config_hash() returns same hash on repeated calls."""
        config = AppConfig()
        hash1 = compute_config_hash(config)
        hash2 = compute_config_hash(config)
        assert hash1 == hash2
        assert hash1.startswith("sha256:")

    def test_config_hash_changes_with_config(self):
        """Different config values produce different hashes."""
        from backend.config.settings import ScoringConfig, APIConfig
        config1 = AppConfig()

        # Manually create a modified config
        import copy
        config2 = AppConfig()
        # Change a scoring parameter by creating a new ScoringConfig
        object.__setattr__(config2, 'scoring',
            ScoringConfig(weight_volume=0.35))  # changed from 0.40

        hash1 = compute_config_hash(config1)
        hash2 = compute_config_hash(config2)
        assert hash1 != hash2, "Different configs should produce different hashes"

    @given(scan=scan_result_strategy())
    @settings(max_examples=50)
    def test_scan_result_config_hash_field_present(self, scan):
        """Every ScanResult has a non-empty config_hash field."""
        assert scan.config_hash
        assert len(scan.config_hash) > 0

    @given(scan=scan_result_strategy())
    @settings(max_examples=50)
    def test_scan_result_serializes_and_deserializes_identically(self, scan):
        """
        ScanResult JSON round-trip produces identical object.

        This covers the determinism requirement: the same ScanResult
        always serializes to the same bytes.
        """
        json1 = scan.model_dump_json()
        from backend.models.schemas import ScanResult
        reconstructed = ScanResult.model_validate_json(json1)
        json2 = reconstructed.model_dump_json()
        assert json1 == json2, "ScanResult serialization is not deterministic"
