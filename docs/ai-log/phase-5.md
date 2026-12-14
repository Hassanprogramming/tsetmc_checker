# Phase 5 — 2026-12-14

Implemented custom HS256 PyJWT signing/validation, explicit claims and expiry
checks with an injected clock, async-safe Django password verification, and
single-session Redis state. Refresh JTI comparison/rotation and owner-safe
logout use atomic Lua; session outages raise 503 rather than permitting access.
PyJWT is the only dependency added for this phase.

Added default async bearer authentication, auth and market routers, query use
cases and typed UI response shapes. Instrument list quotes load in one bounded
query through a minimal repository extension; history uses daily closings.
Preserved request-ID correlation and sanitized errors; normalized method errors
and protected development docs/schema. Updated the older docs test to require
authentication, as requested by the new public-route policy.

Tests cover fake auth use cases, claim validation, real Redis rotation races,
stale-session logout, API login/refresh/logout, session invalidation, protected
routes, disabled users, Redis outages, filters/pages/history and cache/fallback
rankings. Existing health checks and prior-phase behavior remain covered.

Verified: 163 tests passed, including all earlier phases. Ruff clean and strict
mypy clean (100 source files). Corrected a Redis comparison's Any return type
and modeled Ninja's dynamically attached request auth for strict typing. No
deployment files were changed; worker/beat commands are documented for the
existing environment. The README's operational addition stays under 80 lines.
