# Arman Sarmaye — TSETMC service

Phases 1–2 provide the service foundation and persistence layer: Python 3.12,
Django 5.2, an async Django Ninja health API, PostgreSQL 16, Redis 7, structured
logs, typed settings, domain values and Protocols, market/user models and
migrations, async ORM repositories, and container tooling. Ingestion, analytics,
JWT, workers, Nginx, and monitoring belong to subsequent phases.

## Architecture

```mermaid
flowchart LR
    HTTP[Async Ninja API] --> Composition[core/container.py]
    Composition --> UseCase[CheckHealth use case]
    UseCase --> Protocol[HealthProbe protocol]
    Postgres[Async psycopg adapter] -. implements .-> Protocol
    Redis[Async Redis adapter] -. implements .-> Protocol
    Postgres --> DB[(PostgreSQL 16)]
    Redis --> Cache[(Redis 7)]
    Composition --> Repos[Market and user repository Protocols]
    ORM[Async Django ORM adapters] -. implements .-> Repos
    ORM --> DB
```

`core` owns settings and shared health infrastructure. `identity` and `market`
have package boundaries for `domain`, `application`, `infrastructure`, and `api`.
Domain and application packages do not import Django. The composition root
constructs adapters and injects them into the use case. The endpoint only
invokes the use case and serializes its result. The original `tsetmc_core`
entry points delegate to the new settings and URL configuration for compatibility.

## Local setup

Install Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/)
(the Docker builder uses uv 0.13.15), Docker, and Docker Compose v2 or newer.

```sh
make env              # create ignored .env with fresh secrets; preserve an existing file
make install          # uv sync --frozen, including dev tools
make services         # start PostgreSQL and Redis with localhost-only ports
make migrate
make run              # ASGI on http://127.0.0.1:8000, development settings
curl -i http://127.0.0.1:8000/api/v1/health
```

For conflicting ports, change `POSTGRES_PORT`, `REDIS_PORT`, and the matching
`REDIS_URL` in `.env` before starting services. Stop services with `make down`;
named data volumes are retained. `.env.example` documents the variables;
do not use its placeholder secrets for deployment. `make env` generates both
secrets using Python's `secrets` module and restricts `.env` to mode 0600.

Development API documentation is at `/api/v1/docs` and its schema at
`/api/v1/openapi.json`. Both are disabled outside development until JWT-based
documentation access is implemented. No admin UI or market/auth endpoints are
exposed in this phase.

## Settings and environment

`core.settings.base` contains shared configuration. `development` enables debug
and a development-only fallback signing key. `production` disables debug and
refuses missing, short, or template signing keys, missing/template database
passwords, and empty/wildcard allowed hosts. `test` uses the real PostgreSQL
backend with a test-only signing key and fast password hasher. Unit tests fake
dependency boundaries and need no running database or Redis.

Pydantic Settings loads the repository `.env` as UTF-8. Process environment
variables take precedence, including explicit empty values. Unknown variables
are ignored so Compose can share the same file. Configuration errors fail
startup; secret fields mask their values in configuration representations.

| Variable | Default / purpose |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | `core.settings.development` for manage.py; `core.settings.production` for ASGI and Compose |
| `DJANGO_SECRET_KEY` | Required in production; at least 50 random characters |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated `localhost,127.0.0.1,[::1]`; set deployment hosts explicitly |
| `DJANGO_LOG_LEVEL` | `INFO`; DEBUG, INFO, WARNING, ERROR, CRITICAL accepted |
| `POSTGRES_DB` | `arman_sarmaye` |
| `POSTGRES_USER` | `arman` |
| `POSTGRES_PASSWORD` | Required in production and Compose |
| `POSTGRES_HOST` | `localhost`; Compose overrides to `db` |
| `POSTGRES_PORT` | `5432`; Compose API always uses internal port 5432 |
| `REDIS_URL` | `redis://localhost:6379/0`; Compose API overrides to `redis://redis:6379/0` |
| `REDIS_PORT` | `6379`; development Compose host port, keep local REDIS_URL in sync |
| `HEALTH_TIMEOUT_SECONDS` | `2`; positive, up to 30 seconds, per dependency |
| `API_PORT` | `8000`; development Compose host port only |

Timezone-aware datetimes use `Asia/Tehran`. Holiday storage is implemented;
trading sessions, configurable weekends, and calendar decisions will be
introduced with ingestion.

## Domain and persistence

Frozen dataclasses in `market/domain/entities.py` represent Industry,
SecurityType, Instrument, MarketSnapshot, DailyClosingPrice, TradingHoliday,
and ranking entries. Numeric validation rejects floats, non-finite numbers,
negative quantities, and values requiring silent rounding. Dates are explicit
trade dates; fetched timestamps must be timezone aware. Zero prices and volume
are valid, including a zero previous close; future volatility strategies must
handle the zero denominator. Industry/security type codes remain strings to
preserve leading zeroes; instrument codes contain up to 20 ASCII digits. ISIN
may be blank when the source has not provided one.

```mermaid
erDiagram
    Industry ||--o{ Instrument : classifies
    SecurityType ||--o{ Instrument : classifies
    Instrument ||--o{ MarketSnapshot : observes
    Instrument ||--o{ DailyClosingPrice : closes
    TradingHoliday {
        date date UK
        string description
    }
```

| Data | PostgreSQL representation / identity |
| --- | --- |
| Industry, SecurityType | Unique code; names stored separately |
| Instrument | Unique `ins_code`, indexed symbol, protected classification FKs |
| Prices | `numeric(24,4)`, up to 20 integral digits and 4 fractional digits |
| Traded value | `numeric(30,0)`, whole rials, supports values above bigint range |
| Volume, trade count | Nonnegative signed 64-bit integers |
| MarketSnapshot | Unique `(instrument, bucket_at)`; database-generated 30-second UTC bucket |
| DailyClosingPrice | Unique `(instrument, trade_date)` |
| TradingHoliday | Unique date, optional description |
| User | `identity.User`, extending Django AbstractUser |

Database check constraints enforce nonnegative/finite money and `high >= low`.
Explicit upper bounds also reject PostgreSQL numeric `NaN`, which otherwise
passes a nonnegative check. Foreign keys protect classification and price
history from accidental deletion. Snapshot indexes cover `(instrument,
-fetched_at)`, `fetched_at`, and `trade_date` for history/latest reads and
retention. Snapshot buckets are generated by PostgreSQL `date_bin`; this schema
deliberately targets PostgreSQL 16 rather than SQLite.

Repository contracts live in `market/domain/protocols.py`; the composition root
`build_market_repositories()` returns adapters for all six market entity types.
`build_user_repository()` provides user creation and lookups using the identity
domain Protocol. All public repository methods are async, use async ORM
evaluation, and return domain values. Joined relations are selected eagerly,
so reading an instrument's industry/security type never triggers hidden sync
queries. Providers and ranking strategies have domain Protocols, without
provider/algorithm implementations in this phase. A `MarketWatchRow` is a
snapshot domain value containing its instrument and classifications; IDs may
be absent before storage. A separate Clock Protocol supplies aware instants.

Market writes use `abulk_create(update_conflicts=True)` in batches of 500, with
natural keys and duplicate inputs collapsed before issuing SQL. The last
occurrence of a duplicate wins; returned reference/instrument entities preserve
first-key input order and include database IDs. Supplied IDs are ignored for
upserts; related rows resolve by their natural codes. Snapshot/closing upserts
return the number of unique keys processed, including updated rows. References
must exist before dependent writes; unresolved references fail before any batch
rows are written. Each bulk call is atomic, including its SQL batches. There is
no cross-repository transaction or ingestion orchestration in this phase.

Upserts preserve existing primary keys. Within one snapshot bucket the last
write replaces the previous observation, even if its timestamp is older;
the ingestion phase must serialize writes and decide whether stale observations
are acceptable. Latest queries order by fetched timestamp then ID. Latest lists
return one observation per instrument and exclude inactive instruments by
default; an optional trade date is applied before selecting the latest row.
Stored observations return current instrument/classification metadata rather
than a historical copy of taxonomy names.

Instrument queries combine industry code, security type code, activity, and
case-insensitive substring search across symbol/name/code/ISIN. They sort by
symbol then ID. Snapshot history sorts by descending fetched timestamp/ID;
daily history sorts by descending trade date. Date bounds are inclusive and
pagination accepts limits 1–1000 and nonnegative offsets. Counts and page reads
are separate queries, so concurrent writes can change the total between reads.
Missing instrument/user lookups raise domain EntityNotFound; missing snapshot
or history reads return None/an empty page. Retention deletes snapshots with
`trade_date < cutoff`, leaving daily closing records intact.

The custom user model is established before authentication endpoints. User
repositories accept an already hashed password (or Django's unusable-password
marker), store it unchanged, and hide it in domain representations. They do
not hash raw passwords or implement login. Fresh databases use `identity_user`;
any populated database previously using `auth.User` needs an explicit account
data migration when switching models. Phase 1 provided no user creation flow.

## Health and logging

`GET /api/v1/health` is public. HTTP 200 means both dependencies respond to a
real PostgreSQL `SELECT 1` and Redis `PING`. HTTP 503 means at least one dependency
failed or timed out. The payload always includes `alive: true` when the process
can respond and `ready` for dependency readiness:

```json
{"status":"ok","alive":true,"ready":true,"checks":{"database":"ok","redis":"ok"}}
```

Probes run concurrently, have independent bounded timeouts, and close their
connections after every request. Native async psycopg avoids blocking Django's
event loop. Short-lived probe connections trade a little overhead for simple
lifecycle management; these are health probes, not the future repository pool.
Provider exceptions and connection details are not returned. Health 503 payloads
retain the health schema; application errors use
`{"error":{"code":"...","message":"...","request_id":"..."}}`.

Logs are JSON on stdout for structlog and standard-library application loggers.
`X-Request-ID` accepts 1–128 ASCII letters, digits, dots, underscores or hyphens;
otherwise a fresh UUID is generated. It is returned in the response and bound
to async-local log context, then cleaned up after the request. Completion events
record HTTP method, status, and elapsed milliseconds, without request bodies,
authorization headers, or query strings. The logging pipeline also preserves
a bound `task_id` for later Celery integration.

## Containers

```sh
make env
make up               # build and wait for db, redis, and API readiness
docker compose exec api python scripts/healthcheck.py
docker compose exec api python manage.py migrate
make logs
make down
```

The multi-stage slim image installs exact locked production dependencies only
and runs Gunicorn with two Uvicorn workers as a non-root user. Compose waits
for database and Redis healthchecks before launching the API, uses persistent
named volumes, and applies restart policies. The API has a read-only filesystem,
a temporary `/tmp`, and no Linux capabilities. Database migrations are an explicit
deployment step rather than a worker startup race. The health query does not
require application tables, so migrations can run after initial startup.

The base Compose file publishes **no host ports**. All three services communicate
on a dedicated bridge network. For local-only full-stack access:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d --wait
curl -i http://127.0.0.1:8000/api/v1/health
```

The development override explicitly publishes API, PostgreSQL, and Redis on
127.0.0.1. On a VM use the base configuration, set independent production secrets
and explicit allowed hosts, and keep the services private. Public access, TLS
termination, two API instances, rolling deployment, static serving, and the
"only Nginx publishes a port" topology are reserved for the deployment phase.
HTTPS redirect and trusted proxy headers must be configured with that proxy;
Phase 1 internal HTTP health checks remain usable. This is a runnable foundation,
not the complete public-facing deployment.

## Verification

```sh
make check            # Ruff lint + format check, strict mypy, hermetic tests
make services
make test-integration # real PostgreSQL 16 and Redis 7 health checks
uv run --frozen pytest # all tests, requires the external services
uv run --frozen python manage.py check
docker compose config --quiet
```

Tests cover environment precedence/validation, production fail-closed behavior,
probe concurrency, failure/timeout/cancellation, public health response codes,
request-ID isolation and cleanup, JSON logging, and real dependency readiness.
The shared repository contract suite runs against independent in-memory fakes
and real PostgreSQL repositories. It checks upserts/duplicates, exact decimal
round trips, joined references, filters, Unicode search, pagination, latest
selection, date bounds, retention, holidays, and user uniqueness. Separate
database tests verify generated buckets, constraints, protected foreign keys,
and required indexes. PostgreSQL tests use a separate Django test database and
transactional isolation; the test user needs permission to create a database.
Async ORM connections close in their owning thread during test teardown.
`pytest-asyncio` runs async tests; `pytest-django` supplies the Django environment.
Respx and factory-boy are configured as development dependencies for subsequent
provider/repository phases. `uv.lock` pins every transitive dependency with
hashes; commit it and use `--frozen` for reproducibility. After intentional
dependency changes run `uv lock` and repeat verification.

Pydantic Settings provides typed env/dotenv validation; Redis and psycopg provide
native async probes; structlog provides the required JSON pipeline; Gunicorn,
Uvicorn and uvicorn-worker provide ASGI process/worker management. Celery,
django-celery-beat, JWT and metrics dependencies will be added when their
implementations enter scope.

## Phases 3–5 operation

- Ingestion polls the CDN `GetMarketWatch` JSON endpoint, resolves static
  classifications and per-market trade dates, validates rows, and skips malformed
  observations. Network/timeouts/5xx are retried; invalid data and 4xx are not.
- The CDN could not be reached during development. `tests/fixtures/market_watch.json`
  has synthetic values using the [verified wire field mapping](https://github.com/behnamhatami/stock/blob/master/crawler/helper.py).
  Unknown classification names retain the provider code rather than inventing a name.
- `MARKET_PROVIDER=fixture` selects offline input; update its explicit trade dates
  for today's session. Stale feed dates never persist. A completed ingest upserts
  classifications, instruments, snapshots and daily closes, then invokes analytics.
- Trading days default to Saturday–Wednesday, minus stored holidays. Set
  `TRADING_WEEKEND` using Python weekday numbers (Thu=3, Fri=4). The ingest window
  includes 08:55 and 18:05 Tehran. `TRADING_SESSION_ENDS` maps security type codes
  to session closes (300=12:30, 305=18:00; unknown groups default to 12:30).
- `uv run python manage.py seed_holidays holidays.csv` accepts `date,description`
  columns or a JSON array of ISO dates / objects with date and description.
- Run `uv run python manage.py migrate`, then start workers with
  `DJANGO_SETTINGS_MODULE=core.settings.development uv run celery -A core.celery:app worker -l INFO`
  and beat with the same prefix plus `beat -l INFO`. Ingest runs every
  `INGEST_INTERVAL_SECONDS` (30 by default), reconciliation at 18:10 Tehran,
  retention at 02:00. `SNAPSHOT_RETENTION_DAYS` defaults to 7.
- Ingest/reconciliation/retention share a 150-second owner-token Redis lock.
  Tasks have 100/120-second soft/hard limits; failed batches can be retried
  idempotently. Repository calls are atomic individually; ingest is not a single
  database transaction. A ranking failure can be retried without duplicating data.
- Rankings use the latest snapshot per active instrument: traded value per
  symbol, summed traded value per industry, and volatility
  `(high - low) / yesterday_close * 100`. Zero/null previous closes are excluded
  from volatility. Ties use instrument ID / industry code. Each strategy uses
  one SQL query, including latest-row selection; no quote history is summed twice.
- All three rankings are published as one Redis version via MULTI/EXEC with a
  pointer swap. TTL defaults to 60 seconds (`RANKING_CACHE_TTL`); Decimal values
  serialize as strings. Cache misses compute/repopulate; cache failure still
  permits database fallback. Metrics are deferred because prometheus-client
  was not installed in the existing project environment.
- Authentication uses HS256 access/refresh JWTs. `JWT_SECRET_KEY` uses the Django
  signing key when empty; access/refresh TTLs are `JWT_ACCESS_TTL_SECONDS=300`
  and `JWT_REFRESH_TTL_SECONDS=86400`. Create a user with
  `uv run python manage.py createsuperuser`, then POST username/password to
  `/api/v1/auth/login`. Send `Authorization: Bearer <access>` for protected routes.
- Login atomically replaces `active_sid:{user_id}` and its refresh JTI in Redis.
  Every authenticated request checks the SID and user activity. Refresh accepts
  `{refresh}`, atomically rotates its JTI with the same SID, and rejects reuse.
  Logout deletes only the matching session. Redis outages return 503 and fail closed.
- Instrument/history pagination returns `{items,total,page,page_size}` with
  page sizes 1–100. History reads daily closings; ranking limits are 1–100.
  Monetary API values are JSON strings for precision. Only login, refresh and
  health are public; development docs/schema also require an access bearer token.
- Run `make check` for hermetic checks and `make test-integration` with services
  running for PostgreSQL, Redis, JWT and API integration coverage.
