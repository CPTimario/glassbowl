# glassbowl-server

The Glassbowl API: FastAPI over Postgres (SQLAlchemy 2 async with asyncpg, Alembic migrations). Layers are routes, then services, then repositories.

## Running locally

Needs Docker, uv and just.

```sh
just db-up        # Postgres 18 on localhost:5432, with glassbowl and glassbowl_test databases
just migrate      # apply migrations to the development database
just serve        # the API with reload on http://localhost:8000; GET /health checks the database
just test-server  # server tests, including those that need Postgres
just db-down      # stop Postgres (the data volume is kept)
```

`docker compose up` builds the API image (`server/Dockerfile`) and runs it with the database; the container migrates, then serves.

Settings come from the environment with the prefix `GLASSBOWL_` (or a `.env` file); see `config.py`. The main ones: `GLASSBOWL_DATABASE_URL` (async SQLAlchemy URL), `GLASSBOWL_APP_URL` (the web app, for links in emails) and `GLASSBOWL_SECURE_COOKIES` (set `false` only for local HTTP, e.g. `just serve`).

## Accounts and tenancy

- **Sign-in** is by emailed link: `POST /auth/sign-in` sends a one-time link (15 minutes), `POST /auth/sign-in/complete` redeems it and sets the `glassbowl_session` cookie (HttpOnly, SameSite=Lax, 30 days). The database keeps only SHA-256 hashes of link and session tokens. No email provider is wired up yet, so the app refuses to start unless `GLASSBOWL_LOG_EMAILS=true` (set by `just serve` and Compose), which writes messages, sign-in links included, to the log.
- **CSRF:** every unsafe request (POST, PATCH, PUT, DELETE) must send the `X-Glassbowl-Client` header (any value), see `csrf.py`. When CORS is added for the web app, list its exact origins with credentials allowed, never a wildcard.
- **Tenancy:** `EventRepository` is built for one account and every query joins on that account's memberships, so another tenant's event reads as not found (404) and writes change nothing.
- **Roles:** each event has one owner and any number of operators. `services/permissions.py` says which role may do what; services call it (`EventService.authorize`) before acting, so routes never decide.

## Errors

Services raise the domain errors in `glassbowl_server/errors.py`; `STATUS_CODES` there is the only place they become HTTP status codes (403 forbidden, 404 not found, 409 conflict, 503 beacon unavailable). Every error body is `{"error": {"code": ..., "message": ...}}`.

## Tests

Tests marked `db` need `GLASSBOWL_TEST_DATABASE_URL`. `just check` skips them when it's unset; `just test-server` and CI set it (CI uses a Postgres service container) together with `GLASSBOWL_REQUIRE_DB`, which turns a missing database into an error instead of a skip.
