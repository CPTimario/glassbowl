# Run `just` to list the recipes. Local settings come from .env (copy .env.example).

set dotenv-load

default:
    @just --list

# Install the packages and dev tools into .venv, and the Node packages' into their node_modules
sync:
    uv sync
    cd packages/glassbowl-draw-ts && pnpm install --frozen-lockfile
    cd web && pnpm install --frozen-lockfile

# Everything CI runs: the Python checks, the TypeScript draw engine's and the web app's
check: check-python check-draw-ts check-web

# Lint, formatting, types and tests for the Python packages and the server
check-python: lint format-check typecheck test

# Lint with ruff
lint:
    uv run ruff check

# Check formatting without changing files
format-check:
    uv run ruff format --check

# Apply lint fixes and formatting
fix:
    uv run ruff check --fix
    uv run ruff format

# Type check (mypy, strict)
typecheck:
    uv run mypy

# Run the tests; pass pytest arguments, e.g. `just test -k merkle`
test *args:
    uv run pytest {{ args }}

# Lint, type check and test the TypeScript draw engine, which must pass every file in vectors/
check-draw-ts:
    cd packages/glassbowl-draw-ts && pnpm lint && pnpm typecheck && pnpm test

# Regenerate vectors/ from the Python implementation (changing published vectors changes v1)
vectors:
    uv run python packages/glassbowl-draw/scripts/generate_vectors.py

# Run the tests without the slow statistical ones
test-fast *args:
    uv run pytest -m "not slow" {{ args }}

# Run the large-list benchmark (5,000 and 20,000 entries; needs `just db-up`) and print timings
benchmark:
    GLASSBOWL_REQUIRE_DB=1 uv run pytest server/tests -m benchmark -s -q

# Start Postgres in Docker (development and test databases)
db-up:
    docker compose up -d --wait db
    docker compose exec -T db sh /docker-entrypoint-initdb.d/app-login.sh

# Stop Postgres; the data volume is kept
db-down:
    docker compose down

# Apply migrations to the development database
migrate:
    cd server && uv run alembic upgrade head

# Run the API with reload on http://localhost:8000 (needs `just db-up`)
serve:
    uv run uvicorn --factory glassbowl_server.app:create_app --reload --app-dir server/src

# The API as `just serve` does, drawing against made-up beacons instead of drand (local only)
serve-fixture:
    GLASSBOWL_FIXTURE_BEACONS=true uv run uvicorn --factory glassbowl_server.app:create_app --reload --app-dir server/src

# Run the server tests against the Docker database
test-server *args:
    GLASSBOWL_REQUIRE_DB=1 uv run pytest server/tests {{ args }}

# Lint, type check, test and build the web app
check-web:
    cd web && pnpm lint && pnpm typecheck && pnpm test && pnpm build

# Run the web app on http://localhost:5173 against the local API (`just serve`)
web:
    cd web && pnpm dev
