# Phase 4 — 2026-12-14

Added typed ranking results, async strategy/cache Protocols, and PostgreSQL
strategies for symbol value, industry value and volatility. Each strategy uses
one query with latest-per-active-instrument selection; ties are deterministic
and zero/null previous close is excluded from volatility. Added complete-version
Redis publication with TTL, Decimal-safe JSON, corruption-as-miss behavior,
ComputeRankings/GetRankings use cases and post-ingest composition hook.

No dependencies added; Prometheus counters skipped because prometheus-client
is not installed. Tests cover SQL query counts, latest-only semantics, ties,
single-symbol industries, zero denominator, cache hit/miss/fallback and atomic
version publication with owner-specific test-key cleanup.

Ruff and strict mypy passed (87 source files). Initial 145-test run passed 144;
the remaining SQL test expected 30 rather than the sample's actual 30.25 spread.
Corrected the expected value and reran the SQL ranking tests before committing.
