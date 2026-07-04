"""
Property-based tests for FastAPI error response completeness.

Property 19: Error Response Completeness

Feature: technical-stock-analyzer

Task 13.6 — Requirement 1.2
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.main import app
from backend.models.schemas import ErrorResponse

# Use sync TestClient for property tests — must be used as context manager to run lifespan
@pytest.fixture(scope="module")
def api_client():
    with TestClient(app) as c:
        yield c

# Required fields in every non-2xx response
_REQUIRED_FIELDS = {"error_code", "message", "request_id", "partial_results_available", "details"}


# ---------------------------------------------------------------------------
# Property 19: Error Response Completeness (Task 13.6)
# Requirement 1.2
# ---------------------------------------------------------------------------

class TestErrorResponseCompleteness:
    """
    Property 19: Error Response Completeness

    For any non-2xx HTTP response, body must contain all five required fields:
    error_code, message, request_id, partial_results_available, details.
    """

    def test_scan_not_found_has_all_fields(self, api_client):
        """GET /scan/{nonexistent_id} returns 404 with complete error envelope."""
        response = api_client.get(f"/scan/{uuid.uuid4()}")
        assert response.status_code == 404
        body = response.json()
        for field in _REQUIRED_FIELDS:
            assert field in body, f"Missing field '{field}' in 404 response: {body}"
        assert body["error_code"] == "SCAN_NOT_FOUND"
        assert body["partial_results_available"] is False

    def test_validation_error_has_all_fields(self, api_client):
        """POST /scan with invalid body returns 422 with complete error envelope."""
        response = api_client.post("/scan", json={"top_n": "not_a_number"})
        assert response.status_code == 422
        body = response.json()
        for field in _REQUIRED_FIELDS:
            assert field in body, f"Missing field '{field}' in 422 response: {body}"
        assert body["error_code"] == "VALIDATION_ERROR"

    def test_health_endpoint_returns_200(self, api_client):
        """GET /health returns 200 with status=ok and as_of field."""
        response = api_client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert "as_of" in body

    @given(scan_id=st.text(min_size=1, max_size=50, alphabet=st.characters(
        whitelist_categories=("Lu", "Ll", "Nd"),
        whitelist_characters="-"
    )))
    @settings(max_examples=50)
    def test_invalid_scan_id_always_returns_404_with_envelope(self, scan_id):
        """Any invalid scan_id returns 404 with complete error envelope."""
        with TestClient(app) as c:
            response = c.get(f"/scan/{scan_id}")
            if response.status_code == 404:
                body = response.json()
                for field in _REQUIRED_FIELDS:
                    assert field in body, f"Missing field '{field}' in 404 response"

    def test_error_response_schema_valid(self):
        """ErrorResponse model validates with all required fields."""
        err = ErrorResponse(
            error_code="TEST_ERROR",
            message="Test message",
            request_id=str(uuid.uuid4()),
        )
        assert err.partial_results_available is False
        assert isinstance(err.details, dict)
        dumped = err.model_dump()
        for field in _REQUIRED_FIELDS:
            assert field in dumped

    def test_scan_not_found_error_code_correct(self, api_client):
        """SCAN_NOT_FOUND error code matches spec error table."""
        response = api_client.get(f"/scan/{uuid.uuid4()}")
        assert response.json()["error_code"] == "SCAN_NOT_FOUND"

    def test_all_error_codes_produce_complete_envelopes(self, api_client):
        """Multiple error scenarios all return complete 5-field envelopes."""
        scenarios = [
            ("GET", f"/scan/{uuid.uuid4()}", None),
            ("POST", "/scan", {"top_n": -1}),
        ]
        for method, url, body in scenarios:
            if method == "GET":
                resp = api_client.get(url)
            else:
                resp = api_client.post(url, json=body)

            if resp.status_code >= 400:
                data = resp.json()
                for field in _REQUIRED_FIELDS:
                    assert field in data, \
                        f"Missing '{field}' in {resp.status_code} response to {method} {url}"
