"""
GET /ticker/{symbol} debug endpoint.

Runs the full pipeline for a single symbol and returns all intermediate
signals for debugging and verification.

Task 13.4 — Requirements: 4.1–4.4
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Request

from backend.pipeline.scanner import _latest_closed_trading_day
from backend.pipeline.exceptions import SymbolNotFoundError, UpstreamError

router = APIRouter(tags=["ticker"])


@router.get("/ticker/{symbol:path}")
async def get_ticker(
    symbol: str,
    request: Request,
    as_of: date | None = None,
) -> dict[str, Any]:
    """
    Run the full pipeline for a single ticker and return all intermediate signals.

    Returns:
      - filter_result: H1–H5 pass/fail
      - stage2_result: conditions a–e
      - subscores: volume, structure, pattern, RS, composite
      - strategy_results: Minervini pass count, Stine, Elder impulse
      - extension_result: severity and chasing flag
      - pattern: name, confidence, pivot, base_height
      - final_score, signal
      - entry_zone, stop, risk_pct, target_1, target_2

    Requirement 4.1–4.4
    """
    from datetime import timedelta
    import asyncio

    from backend.cache.bar_cache import BarCache
    from backend.config.settings import AppConfig
    from backend.models.domain import NULL_PATTERN
    from backend.pipeline.api_client import APIClient
    from backend.pipeline.confluence_evaluator import ConfluenceEvaluator
    from backend.pipeline.exceptions import (
        InvalidStopGeometryError,
        MissingEarningsDataError,
        RiskTooWideError,
    )
    from backend.pipeline.filter_engine import FilterEngine
    from backend.pipeline.indicator_engine import compute_all, resample_to_weekly
    from backend.pipeline.pattern_detector import PatternDetector
    from backend.pipeline.regime_analyzer import RegimeAnalyzer
    from backend.pipeline.risk_calculator import RiskCalculator
    from backend.pipeline.score_engine import (
        compute_all_subscores,
        compute_extension_severity,
        compute_final_score,
        map_signal,
    )

    config: AppConfig = request.app.state.config
    bar_cache: BarCache = request.app.state.bar_cache
    sc = config.scoring

    if as_of is None:
        as_of = _latest_closed_trading_day()

    async with APIClient(config) as client:
        # Fetch SPY bars for regime
        spy_from = as_of - timedelta(days=config.api.spy_lookback_calendar_days)
        spy_bars = await client.get_spy_bars(spy_from, as_of)
        regime_result = RegimeAnalyzer().compute(spy_bars, as_of)

        # Fetch ticker bars (delta from cache)
        lookback = config.api.bar_lookback_calendar_days
        from_date = as_of - timedelta(days=lookback)
        latest = await bar_cache.latest_cached_date(symbol)
        fetch_from = (latest + timedelta(days=1)) if latest else from_date

        # Skip fetch if date range is inverted (cache already up to date)
        if fetch_from > as_of:
            new_bars = []
        else:
            try:
                new_bars = await client.get_ticker_bars(symbol, fetch_from, as_of)
            except UpstreamError as exc:
                err_str = str(exc)
                if "not found" in err_str.lower():
                    from fastapi import HTTPException
                    raise HTTPException(status_code=404, detail="SYMBOL_NOT_FOUND")
                raise

        if new_bars:
            await bar_cache.put_many(new_bars)

        if not await bar_cache.latest_cached_date(symbol):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="SYMBOL_NOT_FOUND")
        bars = await bar_cache.get_range(symbol, from_date, as_of)

        if not bars:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="SYMBOL_NOT_FOUND")

        # Compute indicators
        weekly_bars = resample_to_weekly(bars, as_of)
        indicators = compute_all(bars, weekly_bars, spy_bars, [], as_of)

        # Hard filters
        try:
            earnings = await client.get_earnings_calendar(symbol, as_of)
            earnings_dates = [e.report_date for e in earnings]
            earnings_available = True
        except UpstreamError:
            earnings_dates = None
            earnings_available = False

        filter_engine = FilterEngine()
        filter_result = filter_engine.apply_hard_filters(
            indicators, bars, sc,
            upcoming_earnings_dates=earnings_dates,
            earnings_data_available=earnings_available,
        )

        # Stage 2
        stage2_result = filter_engine.classify_stage2(indicators, sc)

        # Pattern
        detector = PatternDetector()
        pattern = detector.detect_all(bars, indicators)

        # Subscores
        subscores = compute_all_subscores(indicators, bars, pattern, sc)
        composite = subscores.composite_score

        # Strategy confluence
        confluence = ConfluenceEvaluator()
        minervini = confluence.evaluate_minervini(
            indicators, pattern, composite, stage2_result.is_stage2, sc
        )
        stine = confluence.evaluate_stine(indicators, sc)
        elder = confluence.evaluate_elder_weekly(indicators, sc)
        elder_impulse = confluence.get_elder_impulse(indicators)

        # Extension
        extension = compute_extension_severity(indicators, bars, pattern, sc)

        # Final score
        final_score = compute_final_score(
            composite=composite,
            indicators=indicators,
            extension=extension,
            regime_ok=regime_result.regime_ok,
            config=sc,
            minervini_pass_count=minervini.pass_count or 0,
            elder_impulse=elder_impulse,
        )

        signal = map_signal(composite, extension.chasing, sc)

        # Risk
        risk_data: dict[str, Any] = {}
        try:
            risk = RiskCalculator().compute(pattern, indicators, sc)
            risk_data = {
                "entry_zone": [risk.entry_lower, risk.entry_upper],
                "stop": risk.stop,
                "risk_pct": risk.risk_pct,
                "target_1": risk.target_1,
                "target_2": risk.target_2,
                "position_size_hint_pct_account": risk.position_size_hint_pct_account,
            }
        except (InvalidStopGeometryError, RiskTooWideError) as exc:
            risk_data = {"risk_rejection": str(exc)}

        return {
            "symbol": symbol,
            "as_of": as_of.isoformat(),
            "filter_result": filter_result.__dict__,
            "stage2_result": stage2_result.__dict__,
            "subscores": subscores.__dict__,
            "strategy_results": [
                {**r.__dict__, "as_of": as_of.isoformat()}
                for r in [minervini, stine, elder]
            ],
            "extension_result": {
                "severity": extension.severity,
                "chasing": extension.chasing,
                "score_penalty": extension.score_penalty,
                "signal_demotion": extension.signal_demotion,
            },
            "pattern": pattern.__dict__,
            "final_score": final_score,
            "signal": signal,
            "market_regime": "risk_on" if regime_result.regime_ok else "risk_off",
            **risk_data,
        }
