# Project: TSETMC Market Watch & Analytics Service (Arman Sarmaye Backend Assessment)

You are a senior backend engineer. Build a production-grade service. Quality, correctness and
completeness matter more than speed. No pseudocode, no TODO stubs, no placeholder implementations:
every file you write must be complete and runnable.

## Goal
Periodically fetch Tehran Stock Exchange (TSETMC) market-watch data, process and store it,
compute rankings, cache results, and expose everything via a JWT-protected async REST API.

## Stack (mandatory)
Python 3.12, Django 5.x, Django Ninja (async endpoints), PostgreSQL 16 (psycopg3),
Celery + django-celery-beat, Redis 7, JWT (PyJWT, custom implementation), Docker, Docker Compose, Nginx.
Tooling: uv or pip-tools (pinned deps), ruff, mypy, pytest, pytest-django, pytest-asyncio, respx, factory-boy.

## Architecture
Layered / clean architecture with dependency inversion:
- domain/: entities, value objects, Protocols (repositories, providers), domain errors. No Django imports.
- application/: use cases (IngestMarketData, ComputeRankings, FinalizeDailyClosing, Login, ...). Depend only on Protocols.
- infrastructure/: Django ORM repositories, TSETMC provider (httpx), Redis cache, Celery tasks, clock.
- api/: Django Ninja routers, schemas, auth. Thin: parse -> call use case -> serialize.
- A composition root (container.py) wires implementations; no service locator inside use cases.
Patterns: Repository (Protocol-based), Strategy (MarketDataProvider implementations; RankingStrategy
implementations), Dependency Injection via constructor.
Apps: `core` (settings, logging, base), `identity` (users, JWT, sessions), `market` (everything market-related).

## Data model (PostgreSQL)
- Industry(code unique, name)
- SecurityType(code unique, name)
- Instrument(ins_code unique, isin, symbol indexed, name, industry FK, security_type FK, is_active)
- MarketSnapshot(instrument FK, trade_date, fetched_at, open, high, low, last_price, close_price,
  yesterday_close, volume, value, trade_count) -- unique on (instrument, last_trade_time or fetched_at bucket),
  index (instrument, -fetched_at), index (fetched_at)
- DailyClosingPrice(instrument FK, trade_date, open, high, low, last, close, volume, value) unique (instrument, trade_date)
- TradingHoliday(date unique, description)
Use Decimal/BigInteger appropriately (no floats for money). Use bulk_create(update_conflicts=True) for upserts.
Industry and security type are first-class entities and appear in the API and rankings.

## Ingestion
- `MarketDataProvider` Protocol: `async fetch_market_watch() -> list[MarketWatchRow]`.
  Implement TSETMCProvider (httpx.AsyncClient, timeouts, tenacity retries with backoff + jitter,
  strict parsing/validation with pydantic, malformed rows logged and skipped, never crash the batch)
  and a FixtureProvider that reads tests/fixtures (used in tests and offline dev).
- Beat schedule: every 30s. Celery task wraps the use case, with a Redis lock (no overlapping runs),
  acks_late, time limits, retry policy for transient errors, structured logging of duration/row counts.
- Trading calendar service (domain): is_trading_day (Sat-Wed by default, configurable weekend, minus TradingHoliday),
  is_within_ingest_window (08:55-18:05 Asia/Tehran), per-group session end times (12:30 and 18:00).
  Outside trading day/window, the task exits early with a log line. Also skip persistence if the provider's
  trade date is not today.
- After each successful ingest: update daily closing records, recompute rankings, refresh Redis cache.
- Retention task prunes intraday snapshots older than configurable N days.

## Analytics (RankingStrategy implementations, computed on the latest snapshot)
1. Top symbols by traded value
2. Top industries by traded value (sum over symbols)
3. Top symbols by price volatility = (high - low) / yesterday_close * 100 (document this in the README)
Results cached in Redis (versioned keys, TTL, atomic swap); API falls back to computing from DB on cache miss.

## API (Django Ninja, async, prefix /api/v1)
- POST /auth/login (username, password) -> access + refresh
- POST /auth/refresh, POST /auth/logout, GET /auth/me
- GET /market/instruments (filters: industry, security_type, search; pagination)
- GET /market/instruments/{id}/latest, GET /market/instruments/{id}/history (date range, pagination)
- GET /market/industries, GET /market/security-types
- GET /market/rankings/top-value-symbols?limit=
- GET /market/rankings/top-value-industries?limit=
- GET /market/rankings/top-volatility?limit=
- GET /health (liveness + readiness: DB, Redis) -- the only unauthenticated endpoint besides login/refresh
All other endpoints require a valid JWT. Consistent error envelope, request-ID middleware, OpenAPI docs.
Use the async ORM (aget, afilter iteration, etc.), never block the event loop.

## Auth
JWT access (short TTL) + refresh. Password hashing via Django. Claims: sub, exp, iat, jti, sid.
Single active login per user: on login, generate new sid and store `active_sid:{user_id}` in Redis;
auth validates token sid == Redis value on every request, so old sessions are invalid immediately.
Refresh rotates the token. Logout invalidates the session.

## Logging & observability
structlog JSON logs to stdout, request ID / task ID correlation, no secrets in logs.
Expose Prometheus metrics (django-prometheus or prometheus-client): request latency, ingest duration,
rows ingested, ingest failures, cache hit/miss. /metrics reachable only on the internal network.

## Deployment
- Multi-stage Dockerfile, slim base, non-root user, pinned deps, .dockerignore, ASGI via gunicorn + uvicorn worker.
- docker-compose.yml: api (2 instances: api_1, api_2), postgres, redis, celery_worker, celery_beat, nginx.
  Healthchecks, depends_on with conditions, restart policies, named volumes for postgres/redis/static,
  .env + .env.example, only Nginx publishes a port. Nginx upstream balances both API instances.
- Separate docker-compose.monitoring.yml: Prometheus, Grafana (provisioned datasource + dashboard),
  Loki + Promtail, node_exporter, cAdvisor.
- scripts/rolling_update.sh: update api_1, wait for health, then api_2 (zero downtime).
- Makefile with common commands.

## Quality bar
- Type hints everywhere, ruff + mypy clean.
- Tests: unit tests for parsing, calendar, ranking strategies, use cases (with fake repositories);
  integration tests for repositories and API (auth required, single-login invalidation, rankings).
- README: architecture diagram (mermaid), setup, env vars, how trading days/holidays are handled,
  volatility definition, design decisions/trade-offs, how to run tests, deployment on a VM.
- docs/ai-log/: keep a running log of prompts, outputs, what was reviewed/corrected.
- Commit-sized, logically ordered changes. Never leave the repo in a non-running state.

## Working rules
- Work ONE PHASE at a time; when I give a phase, implement it completely, run linters/tests, then stop and
  summarize what was done and any assumptions or deviations.
- If a requirement is ambiguous, choose the most conservative reasonable option, state it, and continue.
- Do not add dependencies without justification. Do not modify files outside the phase scope unless required.