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

Settings come from the environment with the prefix `GLASSBOWL_` (or a `.env` file): `GLASSBOWL_DATABASE_URL` is the async SQLAlchemy URL.

## Errors

Services raise the domain errors in `glassbowl_server/errors.py`; `STATUS_CODES` there is the only place they become HTTP status codes (403 forbidden, 404 not found, 409 conflict, 503 beacon unavailable). Every error body is `{"error": {"code": ..., "message": ...}}`.

## Tests

Tests marked `db` need `GLASSBOWL_TEST_DATABASE_URL`. `just check` skips them when it's unset; `just test-server` and CI set it (CI uses a Postgres service container) together with `GLASSBOWL_REQUIRE_DB`, which turns a missing database into an error instead of a skip.
