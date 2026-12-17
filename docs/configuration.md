# Configuration

The API reads its settings from the environment, or from a `.env` file in the working directory. Settings come in groups, and each variable is named after its group: `EMAIL_RESEND_API_KEY` is `settings.email.resend_api_key` in code. [`.env.example`](../.env.example) lists every setting by group, and `server/src/glassbowl_server/config.py` documents each one.

Related: [Development](development.md) · [Deployment](deployment.md) · [Accounts and security](accounts-and-security.md)

## Formats

- **Durations** are ISO 8601: `PT15M` is 15 minutes, `P30D` 30 days.
- **Rates** are `count/period`, with units `s`, `m`, `h` and `d`: `5/15m`, `30/h`, `90/d`.
- **Lists** are JSON: `["http://127.0.0.1:5173"]`.
- **Booleans:** `true` or `false`.

Changing a setting takes a restart with the new value, not a new build.

The names have no prefix, so the app reads only `GROUP_FIELD` names: a variable named exactly after a group (`EMAIL`, `PROXY`) is ignored, and names outside the groups (`POSTGRES_USER`, `LOCAL_APP_LOGIN`, `TEST_*`) aren't settings. A variable exported in your shell wins over `.env`, so beware of a stray `DATABASE_URL` or `STRIPE_API_KEY` from another project.

## Settings

Only `DATABASE_URL` is required. The production column says what a deployment needs that differs from the default.

### `DATABASE_*`: Postgres

| Variable | Default | Production |
|---|---|---|
| `DATABASE_URL` | (required) | Neon's pooled endpoint, as a login in the `glassbowl_app` role (`postgresql+asyncpg://…?ssl=require`) |
| `DATABASE_MIGRATION_URL` | `DATABASE_URL` | Neon's direct endpoint, as the schema owner |
| `DATABASE_LISTEN_URL` | `DATABASE_URL` | Neon's direct endpoint: `LISTEN` needs a session-level connection, which the pooler doesn't give |

### `APP_*`: the web app

| Variable | Default | Production |
|---|---|---|
| `APP_URL` | `http://localhost:5173` | `https://glassbowl.app`. Sign-in links point at it, and it's the one origin CORS allows. |
| `APP_EXTRA_CORS_ORIGINS` | `[]` | Leave empty |

### `AUTH_*`: sign-in and sessions

| Variable | Default | Production |
|---|---|---|
| `AUTH_SECURE_COOKIES` | `true` | Keep `true`. Set `false` only for local HTTP. |
| `AUTH_SIGN_IN_LINK_LIFETIME` | `PT15M` | |
| `AUTH_SESSION_LIFETIME` | `P30D` | |

### `EMAIL_*`: outgoing email

| Variable | Default | Production |
|---|---|---|
| `EMAIL_RESEND_API_KEY` | none | A Resend key with sending access only (`re_…`) |
| `EMAIL_SENDER` | `Glassbowl <noreply@mail.glassbowl.app>` | |
| `EMAIL_LOG_ONLY` | `false` | Must stay `false`: refused wherever the app looks deployed |

### `DRAWS_*`: commitments, beacons and the resolver

| Variable | Default | Meaning |
|---|---|---|
| `DRAWS_BEACON_LEAD` | `PT10S` | How far ahead a commitment's drand round is |
| `DRAWS_BEACON_MIN_LEAD` | `PT3S` | The least lead left when the commitment is logged; must be at least two drand periods (6 s) below the lead |
| `DRAWS_BEACON_UNAVAILABLE_AFTER` | `PT2M` | How long a due batch waits for drand before it's voided |
| `DRAWS_RESOLVER_INTERVAL` | `PT1S` | Retry interval while a due batch waits for its beacon |
| `DRAWS_RESOLVER_ENABLED` | `true` | Tests turn it off and call the resolver themselves |
| `DRAWS_FIXTURE_BEACONS` | `false` | Draw against made-up beacons instead of drand. Local only, and refused wherever the app looks deployed. |

### `LIVE_*`, `RETENTION_*`

| Variable | Default | Meaning |
|---|---|---|
| `LIVE_VERSION_CACHE_TTL` | `PT1S` | How long each event's public version is held in memory |
| `RETENTION_SWEEP_EVERY` | `PT1H` | How often, at most, the retention sweep runs (only when a request uses the database) |
| `RETENTION_ENABLED` | `true` | Tests turn it off and call the sweep themselves |

### `STRIPE_*`: Event Pass checkout

Without these, checkout answers 503 `payments_unavailable`. To be replaced by Polar settings ([#72](https://github.com/CPTimario/glassbowl/issues/72)).

| Variable | Production |
|---|---|
| `STRIPE_API_KEY` | A restricted key (`rk_…`) that may write Checkout Sessions |
| `STRIPE_EVENT_PASS_PRICE` | The Event Pass's one-time Price ID (`price_…`) |
| `STRIPE_WEBHOOK_SECRET` | The webhook endpoint's signing secret (`whsec_…`) |

### `LIMITS_*`: free-tier abuse limits

| Variable | Default |
|---|---|
| `LIMITS_FREE_EVENTS_PER_MONTH` | `10/30d` |
| `LIMITS_SIGN_IN_PER_EMAIL` | `5/15m` |
| `LIMITS_SIGN_IN_PER_IP` | `30/h` |
| `LIMITS_SIGN_IN_OVERALL` | `90/d` |
| `LIMITS_IMPORTS_PER_ACCOUNT` | `60/h` |

What each one limits: [Accounts and security](accounts-and-security.md#free-tier-abuse-limits).

### `PROXY_*`: the client's address

| Variable | Default | Production |
|---|---|---|
| `PROXY_TRUST_FORWARDED_FOR` | `false` | `true` (Render's proxy adds the last `X-Forwarded-For` entry) |
| `PROXY_CLIENT_IP_HEADER` | none | `CF-Connecting-IP` |
| `PROXY_EDGE_SECRET` | none | A random secret, which a Cloudflare Transform Rule sends as `X-Glassbowl-Edge` |

## Local-only variables

These aren't API settings; Docker, `just` and the tests read them.

| Variable | Read by | Meaning |
|---|---|---|
| `POSTGRES_USER` | Docker Compose | The local database's owner role |
| `LOCAL_APP_LOGIN` | Docker Compose, `just db-up` | The app's local login, created as a member of `glassbowl_app` |
| `TEST_DATABASE_URL` | Server tests | The test database, as the owner. Without it, database tests are skipped. |
| `TEST_APP_LOGIN` | Server tests | The restricted login the tests connect as |
| `TEST_REQUIRE_DB` | Server tests | Fail instead of skipping when the test database is missing (`just test-server` and CI set it) |

The web app has its own build-time settings in `web/.env.development` and `web/.env.production` (`VITE_API_URL`), which hold public URLs only.

## Adding a setting

1. Add the field to its group's model in `config.py`, with a docstring saying what it does and when to change it. A new group is a new model and a new field on `Settings`.
2. Add it to `.env.example` under its group, commented out with its default.
3. Add it to the table above.
4. In tests, pass whole groups to `local_settings` (`server/tests/app_settings.py`), which pins every group so `.env` never leaks in.
