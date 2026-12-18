# The API image. Build from the repository root: docker build -f server/Dockerfile .
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app
COPY pyproject.toml uv.lock ./
# Every workspace member, so uv can read the workspace; --package installs only the server's.
COPY packages/glassbowl-draw packages/glassbowl-draw
COPY packages/glassbowl-verify packages/glassbowl-verify
COPY server server
RUN uv sync --locked --no-dev --package glassbowl-server

ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app/server
EXPOSE 8000
# Migrate, then serve. Render sets PORT; locally it defaults to 8000.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory glassbowl_server.app:create_app --no-access-log --host 0.0.0.0 --port ${PORT:-8000}"]
