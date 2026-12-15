# glassbowl-server

The Glassbowl API: FastAPI over Postgres (SQLAlchemy 2 async with asyncpg, Alembic migrations). Layers are routes, then services, then repositories.

## Running locally

Needs Docker, uv and just. Local settings live in a gitignored `.env`: copy `.env.example` once and pick your own role names (`cp .env.example .env`). The local database trusts connections and listens on 127.0.0.1 only, so there are no passwords anywhere in the repository.

```sh
just db-up        # Postgres 18 on localhost:5432, with glassbowl and glassbowl_test databases
just migrate      # apply migrations to the development database
just serve        # the API with reload on http://localhost:8000; GET /health checks the database
just test-server  # server tests, including those that need Postgres
just db-down      # stop Postgres (the data volume is kept)
```

`docker compose up` builds the API image (`server/Dockerfile`) and runs it with the database; the container migrates, then serves.

Settings come from the environment with the prefix `GLASSBOWL_` (or a `.env` file); see `config.py`. The main ones: `GLASSBOWL_DATABASE_URL` (async SQLAlchemy URL), `GLASSBOWL_APP_URL` (the web app, for links in emails) and `GLASSBOWL_SECURE_COOKIES` (set `false` only for local HTTP, as `.env.example` does).

## Accounts and tenancy

- **Sign-in** is by emailed link: `POST /auth/sign-in` sends a one-time link (15 minutes), `POST /auth/sign-in/complete` redeems it and sets the `glassbowl_session` cookie (HttpOnly, SameSite=Lax, 30 days). The database keeps only SHA-256 hashes of link and session tokens. No email provider is wired up yet, so the app refuses to start unless `GLASSBOWL_LOG_EMAILS=true` (set by `just serve` and Compose), which writes messages, sign-in links included, to the log.
- **CSRF:** every unsafe request (POST, PATCH, PUT, DELETE) must send the `X-Glassbowl-Client` header (any value), see `csrf.py`. When CORS is added for the web app, list its exact origins with credentials allowed, never a wildcard.
- **Tenancy:** `EventRepository` is built for one account and every query joins on that account's memberships, so another tenant's event reads as not found (404) and writes change nothing.
- **Roles:** each event has one owner and any number of operators. `services/permissions.py` says which role may do what; services call it (`EventService.authorize`) before acting, so routes never decide.

## Errors

Services raise the domain errors in `glassbowl_server/errors.py`; `STATUS_CODES` there is the only place they become HTTP status codes (403 forbidden, 404 not found, 409 conflict, 503 beacon unavailable). Every error body is `{"error": {"code": ..., "message": ...}}`.

## Audit log

Every change to an event is appended to its audit chain (`audit_events`) in the same transaction: `hash = SHA-256(prevHash ‖ JCS(record))`, with the record format in `audit/chain.py` and `verify_chain` to check a whole chain. Appends to one event are serialised by locking the event row. `GET /events/{id}/audit/head` gives the latest `seq` and hash. Payloads hold account IDs, never emails, because the log is permanent and becomes public.

The log can't be changed in place, for two reasons:

- a trigger rejects UPDATE, DELETE and TRUNCATE on `audit_events` for every user. That stops accidents, not the owner or a superuser, who can disable it; so the app never connects as the owner;
- the app connects as a login in the `glassbowl_app` role, which has only SELECT and INSERT on it. Migrations run as the schema owner (`GLASSBOWL_MIGRATION_DATABASE_URL`). Locally that login is `GLASSBOWL_APP_LOGIN` from `.env`, created by `just db-up`.

What neither guard can stop, a cut-off tail or a rewritten chain, `verify_chain(..., published=head)` catches against a head shown earlier (presenter window, audit page, exported bundle).

Tables created by later migrations are SELECT and INSERT only for `glassbowl_app` by default privileges; a migration that needs UPDATE or DELETE on a table grants it explicitly. Default privileges apply to tables created by the login that ran 0003, so migrations must always run as that same owner.

**Production setup (once):** migration 0003 creates the `glassbowl_app` role. Create a login for the app, `CREATE ROLE <name> LOGIN PASSWORD '...' IN ROLE glassbowl_app`, and point `GLASSBOWL_DATABASE_URL` at it, with `GLASSBOWL_MIGRATION_DATABASE_URL` as the owner. Not yet checked: that Render's managed Postgres lets the owner create roles.

## Tests

Tests marked `db` need `GLASSBOWL_TEST_DATABASE_URL`. `just check` skips them when it's unset; `just test-server` and CI set it (CI uses a Postgres service container) together with `GLASSBOWL_REQUIRE_DB`, which turns a missing database into an error instead of a skip.
