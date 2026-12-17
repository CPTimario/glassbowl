# glassbowl-server

The Glassbowl API: FastAPI over Postgres (SQLAlchemy 2 async with asyncpg, Alembic migrations in `migrations/`). Layers are routes (`api/`), services (`services/`) and repositories (`repositories/`).

```sh
just db-up        # Postgres in Docker
just migrate      # apply migrations
just serve        # the API with reload on http://localhost:8000
just test-server  # the server tests, including those that need Postgres
```

Documentation:

- [Server](../docs/server.md): layers, code map and every route.
- [Configuration](../docs/configuration.md): settings (`GB_DATABASE_URL`, `GB_EMAIL_*`, `GB_LIMITS_*`…).
- Behaviour: [draws](../docs/draws.md), [verification](../docs/verification.md), [live updates](../docs/live-updates.md), [entry lists](../docs/entry-lists.md), [plans and payments](../docs/plans-and-payments.md), [accounts and security](../docs/accounts-and-security.md).
- [Development](../docs/development.md) (migrations included), [testing](../docs/testing.md) and [deployment](../docs/deployment.md).
