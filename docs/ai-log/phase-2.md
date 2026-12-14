# Phase 2 implementation log — 2026-12-14

## Request

Implement domain entities and Protocols, Django models and migrations, ORM
repositories, and tests using fake and real repositories. Work one phase at a
time, run linters/tests, and stop after this phase, following AGENTS.md.

## Output

- Immutable validated market entities for all six specified tables, query value
  objects, domain errors, a Clock Protocol, repository Protocols, and typed
  provider/ranking contracts. Domain imports work without importing Django.
- PostgreSQL schema with exact decimals, bigint counters, natural-key uniqueness,
  protected references, required indexes, and database-generated snapshot buckets.
- Async ORM adapters and composition-root factories for all market repositories.
  Bulk conflict updates deduplicate inputs, resolve references by natural codes,
  preserve primary keys, and return domain values with joined classifications.
- Identity-owned AbstractUser model, migration, domain user and async repository,
  established early to avoid replacing the user model during JWT implementation.
- Independent in-memory adapters and shared behavioral tests parameterized over
  fake/PostgreSQL backends, plus domain and direct database constraint tests.
- Updated README with schema, contracts, trade-offs, migration/user assumptions,
  and testing instructions. No additional dependencies were required.

## Assumptions and boundaries

- Snapshot identity uses fixed 30-second UTC buckets, matching ingest cadence;
  PostgreSQL generates bucket_at from fetched_at with date_bin. The last supplied
  observation wins within a bucket; input timestamps are not silently reordered.
- Prices use numeric(24,4); traded values use numeric(30,0) whole rials. Zero
  prices/counters are valid; negative, non-finite, and inexact values are rejected.
- ISIN may be blank, since source metadata may be incomplete. Classification
  references are mandatory. History retains links to current reference metadata.
- Each bulk write is atomic, but cross-repository ingestion orchestration and
  transactions remain for the ingestion phase. No JWT, calendar, provider,
  strategy algorithm, task, cache, or market API implementation was added.
- Identity repositories only accept pre-hashed/unusable passwords. Existing
  populated auth.User data is not automatically transferred to identity_user;
  the initial scaffold exposed no account creation flow.
- The supplied .git directory still lacks repository metadata, so no commits
  can be created. All changes remain within the persistence phase scope.

## Review and corrections

- Validated generated-field SQL and initial migrations against PostgreSQL 16.
- Applied strict typing to Django Meta configuration and the Redis-independent
  repository/domain contracts. Decimal validation avoids arithmetic rounding.
- First full run found dynamically requested database fixtures did not activate
  transaction cleanup early enough. Added explicit django_db(transaction=True)
  marks to PostgreSQL parameters and closed async ORM connections in the same
  thread that owns them before test database teardown.
- After isolation corrections, all initial 118 tests passed on fake and real
  adapters. Database review then identified that PostgreSQL numeric NaN passes
  a nonnegative check; added explicit finite-price upper bounds and regression
  tests for every snapshot monetary field.
- Non-finite database regressions use a bound SQL expression because Django's
  DecimalField already rejects Decimal NaN before issuing SQL. This verifies
  the database constraints independently of ORM/domain validation.
- Verification uses the existing Python 3.12 environment and project PostgreSQL
  16/Redis 7 services. Async/Django tests run outside the sandbox because Phase 1
  established that sandbox thread/event-loop handoffs can stall API tests.

## Final validation

- Full pytest suite: 125 passed, including domain tests, shared fake/PostgreSQL
  repository contracts, direct database constraints/index checks, and Phase 1
  health/API/settings/logging regressions. Fresh test database creation,
  migrations, per-test isolation, and teardown completed without errors.
- Ruff lint and format checks passed (72 Python files formatted).
- Strict mypy passed (68 source files checked).
- Identity initial migration and both market migrations applied successfully;
  makemigrations --check --dry-run reported no changes; Django check was clean.
- Docker API image built successfully with the new models/migrations. Container
  migration execution reported no pending migrations and Django check was clean.
- No dependencies added. Validation containers stopped after testing; named
  volumes, applied development migrations, and the built image retained.

Phase 2 complete; no subsequent-phase implementation started.
