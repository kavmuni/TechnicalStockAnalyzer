# Project Structure

```
TechnicalStockAnalyzer/
├── .git/                          # Git repository
├── .kiro/                         # Kiro configuration
│   ├── hooks/                     # Automation hooks
│   ├── specs/
│   │   ├── technical-stock-analyzer/   # ACTIVE SPEC — implement this
│   │   │   ├── requirements.md         # 23 requirements (complete)
│   │   │   ├── design.md               # Full technical design (complete)
│   │   │   ├── tasks.md                # 90 tasks — 2 done, 88 remaining
│   │   │   └── .config.kiro
│   │   └── userr-authentication/  # OLD SPEC — ignore, wrong feature
│   └── steering/                  # This folder
├── backend/                       # FastAPI backend (Python 3.11+)
│   ├── __init__.py
│   ├── main.py                    # FastAPI app entry point
│   ├── api/                       # Route handlers (to be implemented)
│   │   └── __init__.py
│   ├── pipeline/                  # Scanner pipeline components (to be implemented)
│   │   └── __init__.py
│   ├── cache/                     # Bar/universe/scan caching (to be implemented)
│   │   └── __init__.py
│   ├── models/                    # Dataclasses and Pydantic models (to be implemented)
│   │   └── __init__.py
│   └── config/                    # AppConfig / ScoringConfig (to be implemented)
│       └── __init__.py
├── frontend/                      # React 18 + CloudScape frontend
│   ├── src/
│   │   ├── main.tsx               # Entry point — imports CloudScape global styles
│   │   ├── App.tsx                # Root component with AppLayout + SideNavigation
│   │   ├── vite-env.d.ts
│   │   └── components/            # ScanForm, ResultsTable, TickerDrillDown, ScanMetadata (to be implemented)
│   ├── index.html
│   ├── package.json               # React 18, CloudScape 3.x, Vite 5.x
│   ├── vite.config.ts             # Dev proxy → http://localhost:8000
│   ├── tsconfig.json
│   ├── tsconfig.node.json
│   └── .gitignore
├── tests/                         # Backend test suite
│   ├── __init__.py
│   ├── unit/                      # Unit / example tests
│   ├── property/                  # Hypothesis property-based tests (20 properties)
│   └── integration/               # End-to-end pipeline tests
├── pyproject.toml                 # All backend deps + pytest/ruff/black/mypy config
├── requirements.txt               # Flat dependency list
├── update_docs.py                 # Documentation update script
├── code_review.py                 # Automated code review script
├── README.md                      # Project README
├── LICENSE
└── .gitignore
```

## Current Implementation State

| Phase | Tasks | Status |
|-------|-------|--------|
| 1. Project scaffolding | 1.1, 1.4 | ✅ Done |
| 1. Config + DB schema | 1.2, 1.3 | 🔜 Next |
| 2. Data layer | 2.1–2.4 | ⏳ Pending |
| 3. API Client | 3.1–3.2 | ⏳ Pending |
| 4. Indicator Engine | 4.1–4.7 | ⏳ Pending |
| 5. Filter Engine | 5.1–5.5 | ⏳ Pending |
| 7. Pattern Detector | 7.1–7.7 | ⏳ Pending |
| 8. Score Engine | 8.1–8.8 | ⏳ Pending |
| 9. Confluence Evaluator | 9.1–9.5 | ⏳ Pending |
| 10. Regime + Risk | 10.1–10.3 | ⏳ Pending |
| 11. Scanner Pipeline | 11.1–11.9 | ⏳ Pending |
| 13. FastAPI Endpoints | 13.1–13.6 | ⏳ Pending |
| 14. React Frontend | 14.1–14.5 | ⏳ Pending |
| 16–17. Tests | 16.1–17.3 | ⏳ Pending |

## Key Design Decisions

- All scoring thresholds live in `AppConfig.ScoringConfig` — no magic numbers in business logic
- Strict no-look-ahead: every indicator uses only `bar_date ≤ as_of`
- Concurrency: `asyncio.Semaphore(5)` caps parallel Massive API calls
- Bar cache keyed by `(ticker, date)` in SQLite — immutable historical bars cached forever
- 20 correctness properties validated via Hypothesis property-based tests
- `config_hash` (SHA-256) recorded on every scan for deterministic replay

## Current State

The project has 13 Python file(s) with 634 line(s) of code.
