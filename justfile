# Run `just` to list the recipes.

default:
    @just --list

# Install the packages and dev tools into .venv
sync:
    uv sync

# Lint, formatting, types and tests: what CI runs
check: lint format-check typecheck test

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

# Regenerate vectors/ from the Python implementation (changing published vectors changes v1)
vectors:
    uv run python packages/glassbowl-draw/scripts/generate_vectors.py

# Run the tests without the slow statistical ones
test-fast *args:
    uv run pytest -m "not slow" {{ args }}

# Start Postgres in Docker (development and test databases)
db-up:
    docker compose up -d --wait db

# Stop Postgres; the data volume is kept
db-down:
    docker compose down

# Apply migrations to the development database
migrate:
    cd server && uv run alembic upgrade head

# Run the API with reload on http://localhost:8000 (needs `just db-up`)
serve:
    GLASSBOWL_SECURE_COOKIES=false GLASSBOWL_LOG_EMAILS=true uv run uvicorn --factory glassbowl_server.app:create_app --reload --app-dir server/src

# Run the server tests against the Docker database
test-server *args:
    GLASSBOWL_TEST_DATABASE_URL=postgresql+asyncpg://glassbowl:glassbowl@localhost:5432/glassbowl_test GLASSBOWL_REQUIRE_DB=1 uv run pytest server/tests {{ args }}
