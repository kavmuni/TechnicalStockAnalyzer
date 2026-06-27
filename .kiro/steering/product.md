# TechnicalStockAnalyzer

An Agentic application for Technical Stock Analysis that scans US equities using a multi-stage technical analysis pipeline and returns a ranked list of the most bullish candidates expected to perform well over the next 30 trading days.

## What It Does

- Accepts a list of stock tickers and scans them via the Massive REST API (formerly Polygon.io)
- Applies a full technical analysis pipeline: universe construction → indicator computation → hard filters → Stage 2 classification → pattern detection → composite scoring → strategy confluence → market regime overlay → final ranking
- Returns structured JSON with entry zones, stops, targets, scores, and thesis per candidate
- Exposes a React + CloudScape web UI for professional, lightweight interaction

## Current Status

**Active development** — Spec complete, implementation in progress.

### Spec Location
- Requirements: `.kiro/specs/technical-stock-analyzer/requirements.md`
- Design: `.kiro/specs/technical-stock-analyzer/design.md`
- Tasks: `.kiro/specs/technical-stock-analyzer/tasks.md`

### Task Progress
- **Total tasks**: 90
- **Completed**: 2 (tasks 1.1, 1.4)
- **Remaining**: 88
- **Next ready**: Tasks 1.2 (AppConfig/ScoringConfig) and 1.3 (SQLite schema)

## Stats

- **Python Files**: 13
- **Total Lines of Code**: 634
