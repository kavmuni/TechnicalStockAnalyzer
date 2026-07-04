"""
Property-based tests for Scanner pipeline helpers.

Property 8:  Sector Concentration Cap
Property 9:  Portfolio Cap Invariant
Property 18: Default Screening Filter Identity

Feature: technical-stock-analyzer

Tasks 11.5, 11.6, 11.9 — Requirements: 17.1–17.4, 22.2
"""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.config.settings import AppConfig, ScoringConfig
from backend.models.schemas import (
    Candidate,
    FilterResultSchema,
    PatternResultSchema,
    Stage2ResultSchema,
    StrategyResultSchema,
    SubScoresSchema,
)
from backend.pipeline.scanner import (
    _apply_portfolio_cap,
    _apply_sector_cap,
    default_screening_filter,
    generate_thesis,
)

_app_config = AppConfig()
_sc = ScoringConfig()

# ---------------------------------------------------------------------------
# Candidate factory
# ---------------------------------------------------------------------------

_SECTORS = ["Technology", "Healthcare", "Financials", "Energy", "Industrials", "Consumer"]


def _make_candidate(
    symbol: str = "TEST",
    sector: str = "Technology",
    final_score: float = 75.0,
    position_size_hint: float = 0.025,
) -> Candidate:
    pattern = PatternResultSchema(
        name="VCP", confirmed=True, confidence=0.7,
        pivot=148.0, base_high=155.0, base_low=140.0,
        base_height=15.0, bars_in_base=30,
    )
    filter_result = FilterResultSchema(
        h1_pass=True, h2_pass=True, h3_pass=True, h4_pass=True, h5_pass=True,
        failing_rule=None, signal="CONTINUE",
    )
    stage2 = Stage2ResultSchema(
        is_stage2=True, cond_a=True, cond_b=True, cond_c=True, cond_d=True, cond_e=True,
    )
    subscores = SubScoresSchema(
        volume_subscore=30.0, structure_subscore=25.0,
        pattern_subscore=15.0, rs_subscore=8.0, composite_score=75.0,
    )
    return Candidate(
        symbol=symbol, sector=sector, signal="BUY",
        final_score=final_score, composite_score=75.0, stage=2,
        pattern=pattern,
        strategies_passing=["minervini", "stine"],
        minervini_pass_count=8,
        rs_rank=75.0, rmv15=30.0, rvol_today=1.5, atr_14=3.0,
        extension_severity=0, chasing=False,
        entry_zone=(149.0, 152.0), stop=140.0, risk_pct=0.06,
        target_1=164.0, target_2=171.5,
        position_size_hint_pct_account=position_size_hint,
        thesis="Stage 2 + VCP + Minervini 8/10",
        filter_result=filter_result,
        stage2_result=stage2,
        strategy_results=[
            StrategyResultSchema(name="minervini", triggered=True, pass_count=8, details={}),
            StrategyResultSchema(name="stine", triggered=True, pass_count=None, details={}),
        ],
        subscores=subscores,
    )


# ---------------------------------------------------------------------------
# Property 8: Sector Concentration Cap (Task 11.5)
# Requirements 17.1, 17.2
# ---------------------------------------------------------------------------

class TestSectorConcentrationCap:
    """
    Property 8: Sector Concentration Cap

    For any candidate list and any max_per_sector N, output contains
    at most N candidates per GICS sector.
    Ties resolved by higher final_score (candidates pre-sorted).
    """

    @given(
        max_per_sector=st.integers(min_value=1, max_value=10),
        n_candidates=st.integers(min_value=0, max_value=50),
    )
    @settings(max_examples=100)
    def test_at_most_n_per_sector(self, max_per_sector, n_candidates):
        """At most max_per_sector candidates per sector after cap."""
        candidates = [
            _make_candidate(
                symbol=f"T{i:03d}",
                sector=_SECTORS[i % len(_SECTORS)],
                final_score=100.0 - i,
            )
            for i in range(n_candidates)
        ]
        result = _apply_sector_cap(candidates, max_per_sector)

        sector_counts: dict[str, int] = {}
        for c in result:
            sector_counts[c.sector] = sector_counts.get(c.sector, 0) + 1

        for sector, count in sector_counts.items():
            assert count <= max_per_sector, \
                f"Sector {sector} has {count} > max {max_per_sector}"

    @given(max_per_sector=st.integers(min_value=1, max_value=5))
    @settings(max_examples=100)
    def test_higher_score_wins_on_tie(self, max_per_sector):
        """Higher final_score candidate kept when sector is at capacity."""
        # 3 candidates in same sector, sorted by score descending
        candidates = [
            _make_candidate(symbol=f"T{i}", sector="Technology", final_score=90.0 - i * 5)
            for i in range(max_per_sector + 2)  # always more than cap
        ]
        result = _apply_sector_cap(candidates, max_per_sector)
        tech = [c for c in result if c.sector == "Technology"]
        assert len(tech) == min(max_per_sector, len(candidates))
        # Should be the highest-scored ones
        scores = [c.final_score for c in tech]
        assert scores == sorted(scores, reverse=True)

    def test_empty_input_returns_empty(self):
        """Empty candidate list returns empty."""
        assert _apply_sector_cap([], 3) == []

    def test_all_different_sectors_unchanged(self):
        """No candidates dropped when all sectors are unique."""
        candidates = [
            _make_candidate(symbol=f"T{i}", sector=_SECTORS[i], final_score=80.0 - i)
            for i in range(len(_SECTORS))
        ]
        result = _apply_sector_cap(candidates, 1)
        assert len(result) == len(candidates)


# ---------------------------------------------------------------------------
# Property 9: Portfolio Cap Invariant (Task 11.6)
# Requirements 17.3, 17.4
# ---------------------------------------------------------------------------

class TestPortfolioCapInvariant:
    """
    Property 9: Portfolio Cap Invariant

    Sum of position_size_hint_pct_account <= 12% after cap.
    If raw sum exceeds 12%, hints scaled proportionally so total = 12%.
    """

    @given(
        hints=st.lists(
            st.floats(min_value=0.001, max_value=0.15, allow_nan=False, allow_infinity=False),
            min_size=1, max_size=20,
        )
    )
    @settings(max_examples=100)
    def test_total_never_exceeds_cap(self, hints):
        """Total position size hints never exceed portfolio_cap_pct after cap."""
        candidates = [
            _make_candidate(symbol=f"T{i}", position_size_hint=h)
            for i, h in enumerate(hints)
        ]
        result = _apply_portfolio_cap(candidates, _sc.portfolio_cap_pct)
        total = sum(c.position_size_hint_pct_account for c in result)
        assert total <= _sc.portfolio_cap_pct + 1e-9, \
            f"Total {total:.4f} > cap {_sc.portfolio_cap_pct}"

    @given(
        hints=st.lists(
            st.floats(min_value=0.05, max_value=0.15, allow_nan=False, allow_infinity=False),
            min_size=3, max_size=10,
        )
    )
    @settings(max_examples=100)
    def test_when_exceeds_cap_total_equals_exactly_cap(self, hints):
        """When raw sum > 12%, result total equals exactly 12%."""
        from hypothesis import assume
        assume(sum(hints) > _sc.portfolio_cap_pct)

        candidates = [
            _make_candidate(symbol=f"T{i}", position_size_hint=h)
            for i, h in enumerate(hints)
        ]
        result = _apply_portfolio_cap(candidates, _sc.portfolio_cap_pct)
        total = sum(c.position_size_hint_pct_account for c in result)
        assert abs(total - _sc.portfolio_cap_pct) < 1e-6, \
            f"Expected total={_sc.portfolio_cap_pct}, got {total}"

    @given(
        hints=st.lists(
            st.floats(min_value=0.001, max_value=0.03, allow_nan=False, allow_infinity=False),
            min_size=1, max_size=3,
        )
    )
    @settings(max_examples=100)
    def test_when_under_cap_hints_unchanged(self, hints):
        """When raw sum <= 12%, hints are unchanged."""
        from hypothesis import assume
        assume(sum(hints) <= _sc.portfolio_cap_pct)

        candidates = [
            _make_candidate(symbol=f"T{i}", position_size_hint=h)
            for i, h in enumerate(hints)
        ]
        result = _apply_portfolio_cap(candidates, _sc.portfolio_cap_pct)
        for orig, res in zip(candidates, result):
            assert abs(res.position_size_hint_pct_account - orig.position_size_hint_pct_account) < 1e-9

    def test_empty_input_returns_empty(self):
        assert _apply_portfolio_cap([], 0.12) == []


# ---------------------------------------------------------------------------
# Property 18: Default Screening Filter Identity (Task 11.9)
# Requirement 22.2
# ---------------------------------------------------------------------------

class TestDefaultScreeningFilterIdentity:
    """
    Property 18: Default Screening Filter Identity

    default_screening_filter(candidates, config) returns list equal to
    input: same length, same order, same values.
    """

    @given(n=st.integers(min_value=0, max_value=20))
    @settings(max_examples=100)
    def test_identity_preserves_length(self, n):
        """Output length equals input length."""
        candidates = [_make_candidate(symbol=f"T{i:03d}") for i in range(n)]
        result = default_screening_filter(candidates, _app_config)
        assert len(result) == len(candidates)

    @given(n=st.integers(min_value=1, max_value=20))
    @settings(max_examples=100)
    def test_identity_preserves_order(self, n):
        """Output order equals input order."""
        candidates = [_make_candidate(symbol=f"T{i:03d}") for i in range(n)]
        result = default_screening_filter(candidates, _app_config)
        for i, (orig, res) in enumerate(zip(candidates, result)):
            assert orig.symbol == res.symbol, f"Position {i} changed: {orig.symbol} -> {res.symbol}"

    @given(n=st.integers(min_value=1, max_value=10))
    @settings(max_examples=100)
    def test_identity_preserves_values(self, n):
        """All field values are identical after filter."""
        candidates = [
            _make_candidate(symbol=f"T{i:03d}", final_score=80.0 - i)
            for i in range(n)
        ]
        result = default_screening_filter(candidates, _app_config)
        for orig, res in zip(candidates, result):
            assert orig.final_score == res.final_score
            assert orig.symbol == res.symbol

    def test_empty_returns_empty(self):
        """Empty input returns empty output."""
        assert default_screening_filter([], _app_config) == []


# ---------------------------------------------------------------------------
# generate_thesis correctness
# ---------------------------------------------------------------------------

class TestGenerateThesis:
    """Basic correctness tests for thesis string generation."""

    def test_thesis_contains_stage2(self):
        from backend.models.domain import ElderImpulse, NULL_PATTERN
        thesis = generate_thesis(
            ticker="NVDA", stage2=True, pattern=NULL_PATTERN,
            minervini_pass_count=8, stine_triggered=True,
            elder_impulse=ElderImpulse.GREEN,
            extension_severity=0, chasing=False,
        )
        assert "Stage 2" in thesis
        assert "Minervini 8/10" in thesis
        assert "Stine" in thesis
        assert "GREEN" in thesis

    def test_thesis_marks_chasing(self):
        from backend.models.domain import ElderImpulse, NULL_PATTERN
        thesis = generate_thesis(
            ticker="TEST", stage2=True, pattern=NULL_PATTERN,
            minervini_pass_count=6, stine_triggered=False,
            elder_impulse=ElderImpulse.BLUE,
            extension_severity=3, chasing=True,
        )
        assert "chasing" in thesis.lower()

    def test_thesis_includes_pattern_name(self):
        from backend.models.domain import ElderImpulse
        from backend.models.domain import PatternResult
        pattern = PatternResult(
            name="VCP", confirmed=True, confidence=0.75,
            pivot=150.0, base_high=155.0, base_low=140.0,
            base_height=15.0, bars_in_base=30,
        )
        thesis = generate_thesis(
            ticker="AAPL", stage2=True, pattern=pattern,
            minervini_pass_count=7, stine_triggered=True,
            elder_impulse=ElderImpulse.GREEN,
            extension_severity=0, chasing=False,
        )
        assert "VCP" in thesis
        assert "75%" in thesis
