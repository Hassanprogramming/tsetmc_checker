# Phase 3 — 2026-12-14

Implemented flat immutable MarketWatchRow values, strict Decimal-safe CDN JSON
parsing, fixture/live providers, transient-only retries, pure Tehran calendar,
ingestion/reconciliation/retention use cases, Redis owner-token locks, Celery/beat
schedules, and CSV/JSON holiday seeding. Added httpx/tenacity/Celery/beat plus
Celery typing support; reused existing repositories and schema.

No input fixtures existed. Live CDN request timed out; synthetic fixture values
follow the field mapping verified in the primary crawler source linked in the
fixture and README. Missing trade dates fail validation; unknown display names
retain classification codes. Phase 4 attaches the injected analytics hook.
Initialized Git and recorded the existing Phase 1–2 baseline for phase commits.

Verified: 139 tests passed, including live PostgreSQL/Redis checks. Ruff clean;
strict mypy clean (81 source files). Corrected Redis's shared sync/async eval
annotation and typed HTTP query parameters after the first type-check run.
