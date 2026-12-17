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

Settings come from the environment with the prefix `GLASSBOWL_` (or a `.env` file); see `config.py`. The main ones: `GLASSBOWL_DATABASE_URL` (async SQLAlchemy URL), `GLASSBOWL_APP_URL` (the web app: links in emails, and the one origin CORS allows) and `GLASSBOWL_SECURE_COOKIES` (set `false` only for local HTTP, as `.env.example` does).

## Accounts and tenancy

- **Sign-in** is by emailed link: `POST /auth/sign-in` sends a one-time link (15 minutes), `POST /auth/sign-in/complete` redeems it and sets the `glassbowl_session` cookie (HttpOnly, SameSite=Lax, 30 days). The database keeps only SHA-256 hashes of link and session tokens. No email provider is wired up yet, so the app refuses to start unless `GLASSBOWL_LOG_EMAILS=true` (set by `just serve` and Compose), which writes messages, sign-in links included, to the log.
- **CSRF:** every unsafe request (POST, PATCH, PUT, DELETE) must send the `X-Glassbowl-Client` header (any value), see `csrf.py`. CORS (`cors.py`) allows only the web app's exact origin, from `GLASSBOWL_APP_URL`, with credentials, never a wildcard; `GLASSBOWL_EXTRA_CORS_ORIGINS` (a JSON list) adds more for local development.
- **Tenancy:** `EventRepository` is built for one account and every query joins on that account's memberships, so another tenant's event reads as not found (404) and writes change nothing.
- **Roles:** each event has one owner and any number of operators. `services/permissions.py` says which role may do what; services call it (`EventService.authorize`) before acting, so routes never decide.

## Errors

Services raise the domain errors in `glassbowl_server/errors.py`; `STATUS_CODES` there is the only place they become HTTP status codes (403 forbidden, 404 not found, 409 conflict, 503 beacon unavailable). Every error body is `{"error": {"code": ..., "message": ...}}`.

## Entry lists

The owner imports the list as CSV, Excel (.xlsx, choosing the sheet), TXT, or a paste of up to 10 lines; `entries/parsing.py` reads them, with `POST /events/{id}/entries/inspect` to see an upload's sheets, columns and first rows before choosing.

- **CSV and Excel:** the owner picks the public ID column (none: `E-0001`… in row order, zero-padded to the list size) and an optional label column (none: the ID is shown). Every column except the ID is private, the label included, so the pool root binds it too. Duplicate or blank IDs are refused with their rows listed in `details`.
- **TXT and paste:** one entry per line, blank lines dropped; the line is the label and IDs are assigned.
- **Limits:** 10 MB per file (requests over that are refused with 413 before anything reads them), 20,000 entries, IDs up to 200 and labels up to 500 characters, and workbooks that unpack to more than 200 MB are refused. Each event's plan sets its own limits on top (`plans.py`): Free takes 1,000 entries, 3 rounds and no operators, and one free event per account can be live at a time (until the end of its event day, fixed at the freeze, and at least the day after it); the Event Pass takes 3,000 entries; a custom plan its own limit up to 20,000. They're checked at the freeze, when a round is added and when an operator is invited, and refused with 402 `plan_limit_exceeded`, whose details say what lifts the limit. The plan can't change once the list is frozen (a trigger enforces it). Verification doesn't depend on it: it's the same on every plan. Plan changes are logged (`plan.changed`, with a custom plan's limit, never billing details), so the public log shows an event's plan.
- `GET /events/{id}/entries/export.csv` is the ID-to-row export for telling entrants their IDs (owner only; cells that would run as spreadsheet formulas are escaped).
- **Values:** Excel numbers are written as Excel shows them (15 significant digits) and midnight dates as dates; a formula without a saved result is refused. CSV and TXT may be UTF-8, UTF-16 (with a BOM) or Windows-1252; row numbers are the rows a spreadsheet shows.
- **Freeze** (`POST /events/{id}/entries/freeze`) fixes IDs and order for good and logs `entries.frozen` with the count and the Merkle root (`poolRoot`). Each entry stores `private_hash`, the hash of its private columns, and the entry list returns it, so the root can be recomputed even after the columns are deleted under the retention rule. Database triggers reject any change to a frozen event's entries except clearing `private` and `label` (the app may update only those two columns), and any change to its `frozen_at` and `pool_root`.

## Payments

The Event Pass is bought through Stripe Checkout (hosted, one-time), so card details never reach our domains.

- **Checkout:** `POST /events/{id}/checkout` (owner only) answers `{"url"}`, Stripe's payment page, for a free event whose list isn't locked in. While the event's last session can still be paid (sessions last 30 minutes, and one with under 5 left isn't reused), the same URL comes back, so a second tab or a reload doesn't lead to paying twice (`open_checkouts`). The session carries the event ID in `client_reference_id` and its metadata. Stripe sends the organiser back to the setup step named in the optional body `{"step": "details" | "check" | "rounds" | "lock"}` (default `check`), with `?checkout=done` (or `cancelled`). A reused session keeps the step it was opened from; every step handles the return, so that's harmless. A list over the Event Pass's 3,000 entries gets 402 `plan_limit_exceeded` with `lift: "contact"` instead. Without `GLASSBOWL_STRIPE_API_KEY` (a restricted `rk_` key that can write Checkout Sessions) and `GLASSBOWL_STRIPE_EVENT_PASS_PRICE` (the Price ID), it answers 503 `payments_unavailable`.
- **Webhook:** `POST /stripe/webhook`, signed with `GLASSBOWL_STRIPE_WEBHOOK_SECRET` (`whsec_…`). It's exempt from the client-header check, because Stripe can't send that header and the webhook doesn't use a cookie. The signature is checked against the raw body, and deliveries over 5 minutes old are refused (400 `invalid_webhook`). It handles `checkout.session.completed` (only when `payment_status` is `paid`), `checkout.session.async_payment_succeeded`, `charge.refunded` and `charge.dispute.created`, and answers 200 to every other type. Each Stripe event is handled once (`stripe_events`) and each Checkout Session is recorded once (`payments`), in the same transaction as the effects, so a failure is retried by Stripe and a redelivery changes nothing.
- **Effects:** a paid session puts a free, unlocked event on the Event Pass. A payment that can't apply (the list is already locked in, or the event already has a pass) is logged with `applied: false` and at error level, for a manual refund. A full refund before the freeze puts the event back on Free, if that payment is what put it on the pass and no other payment still covers it. A refund or dispute for a PaymentIntent the webhook hasn't recorded yet (Stripe doesn't promise order) is refused with 409 `payment_not_recorded` when Stripe says it's an Event Pass (its metadata has the event ID), so Stripe retries it after the payment; other PaymentIntents are ignored. Not followed yet: `refund.failed` and `charge.dispute.closed`. After the freeze the plan stays, as it's bound to the event. Disputes are logged.
- **Public log:** `payment.received` (`plan`, `amount`, `currency`, `applied`), `payment.refunded` (`amount`, `currency`, `full`) and `payment.disputed` (`amount`, `currency`), with amounts in the currency's smallest unit, plus `plan.changed`. Never card or billing details: those stay in Stripe, and `payments` keeps only the session, the PaymentIntent, the amounts and whether it applied.
- **Organiser logo:** an Event Pass (or custom plan) event can replace the projector's “Powered by Glassbowl” badge with its own logo. `PUT /events/{id}/logo` (owner, multipart `file`) takes a PNG or SVG of up to 256 KB and 4,096 pixels a side, and answers `{"url"}`; a Free event gets 402 `plan_limit_exceeded` with `limit: "logo"`. An SVG may hold only a fixed set of SVG elements (shapes, text, gradients, clipping, masks and filters; no scripts, links, images, foreign content or animation), every reference has to point inside the file (`#id`, `url(#id)`), and it can't have a document type, processing instructions, an encoding other than UTF-8, editor attributes, CSS escapes or at-rules; anything else is refused with 422 rather than cleaned up. `DELETE /events/{id}/logo` removes it. The logo is served at `GET /public/events/{id}/logo/{sha256}`, immutable and cached for a year (a new upload gets a new URL), with a `sandbox` Content-Security-Policy, `nosniff` and `Content-Disposition: attachment`. The origin answers 404 for a replaced or removed logo, but Cloudflare and browsers may keep serving copies of the old URL; the projector stops asking for it within a minute (the cached `/public/events/{id}`). The web app's CSP allows images from the API's origin for it. The event (`logo`) and `GET /public/events/{id}` (`logo`, `badge`) carry its URL.
- **Local testing:** `stripe listen --forward-to localhost:8000/stripe/webhook` prints a `whsec_…` secret for `.env`. Pay with card 4242 4242 4242 4242.

## Rounds and batch draws

- **Rounds** (`POST /events/{id}/rounds`, owner): prize, total winners, batch size, alternates (default: the batch size), `prior_winners` (`EXCLUDE` by default or `INCLUDE`) and live view. Settings can change until the round's first batch is committed, and stay fixed after that even if that batch is voided. Rounds are drawn in order: round n+1 can't start until round n has all its winners.
- **Drawing a batch** (`POST /events/{id}/rounds/{n}/batches`, owner or operator): needs a frozen list. Under the event's row lock, the server replays the draw log, commits the next batch (its size is the batch size or the winners still to draw, whichever is smaller) to the drand quicknet round `GLASSBOWL_BEACON_LEAD` ahead by its clock (10 s by default), logs it and records it in `pending_batches`. Before that it asks drand for its latest published round, verified: a commitment to a round at or before it is refused (`beacon_round_already_past`, 409, meaning the server's clock is behind), and if drand can't be reached nothing is committed (`beacon_unavailable`, 503). The round is picked after the replay, and just before logging the server checks that at least `GLASSBOWL_BEACON_MIN_LEAD` (3 s) is left, both by its clock and by drand's latest round plus the time since it was fetched; if not (a slow replay or database), nothing is committed (`beacon_lead_too_short`, 503) and drawing again picks a later round. A new batch while one is pending is refused too.
- **The draw log** is the audit chain: `draw.commit`, `draw.reveal` and `draw.void` records carry the draw engine's own event JSON under `"event"` (reveals also carry the beacon's signature), and every batch, winner and commitment is `glassbowl_draw.raffle.replay_json` over them, with the event's UUID as the raffle ID (`draws/log.py`). The server and any verifier run the same code on the same log.
- **The resolver** (`draws/resolver.py`) runs inside the server process. For each due pending batch it fetches and verifies the beacon, then, holding the event's lock and only if the pending row is still there, logs the reveal and deletes the row in one transaction: each batch resolves exactly once, across restarts and concurrent instances, with no client connected. If drand stays unavailable for `GLASSBOWL_BEACON_UNAVAILABLE_AFTER` (2 minutes), the batch is voided with reason `BeaconUnavailable` (`BeaconSignatureInvalid` if relays served only forged beacons; each forged one is logged at error level and the other relays are tried) and the next draw commits it afresh.
- **Idle means no queries**, because Neon's free compute sleeps only after 5 minutes without one. The resolver checks `pending_batches` once at startup (picking up batches left by a restart), sleeps until the earliest is due, retries every `GLASSBOWL_RESOLVER_INTERVAL` (1 s) until it's resolved, and with nothing pending waits for a commit in its own process to wake it. With several instances, each resolves its own commits; another instance's commit is seen at the next wake or restart.
- **Redraws** (`POST /events/{id}/rounds/{n}/batches/{b}/redraws`, owner or operator, with `entry_id` and a mandatory `reason`): the winner is replaced by the batch's next unused alternate in the committed sequence; nobody picks it. The redrawn entry stays out of the pool for the rest of the round. Only the latest batch can be redrawn: committing the next one closes it (`round_closed`). When the alternates run out (`alternates_exhausted`), voiding is the only way forward.
- **Voids** (owner only, mandatory `reason`): `POST /events/{id}/rounds/{n}/batches/{b}/void` voids the latest batch, and `POST /events/{id}/rounds/{n}/void` voids every batch of the latest round, newest first. A voided batch stays in the log with its winners and reason, and drawing again commits it afresh to a later beacon round. A pending batch can be voided only before its beacon round is due (`beacon_due` after that, because anyone could then work out its winners: it's revealed first). Voiding it removes it from `pending_batches`, so it's never revealed. Reasons go into the public audit log, so they shouldn't name people.
- `GET /events/{id}/rounds/{n}` gives the round's settings, winners drawn so far and its batches (status, commitment and hash, beacon round and reveal time, winners with labels, redraws and void reason).

## Large lists

Lists go up to 20,000 entries on one small instance, so heavy work stays off the event loop and isn't repeated (`cpu.py`, `draws/replays.py`):

- **Replays are kept.** Each event's draw log, replayed so far, is kept in memory (the 8 most recent events) and extended with new events, so a round read whose log hasn't changed replays nothing and a draw replays one step. A kept replay is used only when its events are a prefix of the log being replayed, so it can be stale but never wrong; after a restart the first read replays from scratch.
- **CPU work runs elsewhere.** Reading and hashing an upload, the freeze's Merkle root and replays from scratch run in one worker process, started with the app (about 45 MB). Threads wouldn't do: Python-bound hashing holds the GIL, and the event loop then waits for it after every database round trip. Small steps on a kept replay run in a thread. Entries are stored with `COPY`, not an ORM insert.
- **Excel:** a workbook is read in one pass unless it holds formulas, which need a second to catch formulas without a saved result.
- `test_large_lists.py` has a benchmark at 5,000 and 20,000 entries (`just benchmark`; it's skipped otherwise): CSV and Excel imports, the freeze, and a round of 50 batches.

## Live updates

- **Operator console:** `GET /events/{id}/stream` (owner or operator) is Server-Sent Events. Each message is one audit record (`event` is its type, `id` its seq, `data` the record) as it's committed, in order. The console opens it with `?after=<seq>`, the audit head it loaded its state at, so nothing in between is missed; a reconnecting browser sends `Last-Event-ID`, which wins. Access is checked when the stream opens, and the stream holds no pooled connection while it waits. Every audit append sends `NOTIFY glassbowl_audit` in its own transaction, so records from any process (the resolver included) or instance arrive. The server holds a `LISTEN` connection only while a console is connected, so an idle event costs no database time. `LISTEN` needs a session-level connection: with Neon, point `GLASSBOWL_LISTEN_DATABASE_URL` at the direct endpoint, not the pooler (it defaults to `GLASSBOWL_DATABASE_URL`).
- **Projector and phones** need no account. They poll `GET /public/events/{id}/version` every 1–2 s: `{"version", "index"}` with an ETag, answering `304` while the version hasn't moved. The server holds each event's version in memory for `GLASSBOWL_VERSION_CACHE_TTL` (1 s), so polling costs at most one query a second per event, and none once clients stop.
- **When the version moves,** clients fetch its index, `GET /public/events/{id}/versions/{v}` (round settings, and each batch's status and latest result URL), then any result they haven't seen, `GET /public/events/{id}/results/{seq}`: the batch as it stood once audit record `seq` was logged (commitment and hash, beacon with its signature, winners and redraws, void reason). Both are a pure function of the append-only log, so they never change and are served with `Cache-Control: public, max-age=31536000, immutable` for Cloudflare to keep. A redraw or void doesn't change an existing URL; it adds a new one. Errors are `no-store`, so a URL that isn't public yet is never cached. Public views hold entry IDs only, never labels.
- **Publishing rule** (`live/publication.py`): round settings and commitments are public as soon as they're logged. Reveals, redraws and voids are public at once in a live round. With live view off, they're logged as usual but published only when the round has all its winners, all together. Publication never goes back, even if a void later reopens the round. Live view off keeps results off the projector and phones; it doesn't make them secret. The draw stays verifiable, so once a batch's beacon is out, anyone with the entry list can compute its winners from its public commitment.

## Audit bundle

`GET /public/events/{id}/bundle` (no account) redirects (`307`, `no-cache`) to the newest bundle, `GET /public/events/{id}/bundles/{upto}`: one JSON file with everything needed to verify the event offline, up to audit record `upto`.

- **`entries`:** the frozen list as the pool commits to it, each entry's `id`, `privateHash` and Merkle `leafHash`, with `poolRoot` (`null` before the freeze). Never private column values or labels.
- **`draws`:** the draw engine's events. `glassbowl_draw.raffle.replay_json(raffleId, entries, draws)` gives `batches`.
- **`batches`:** each batch's commitment and hash, beacon (round, randomness, drand's signature), winners, redraws and void reason.
- **`audit`:** the hash-chained audit records, which `verify_chain` checks back to the event's published head.

A bundle is a pure function of the append-only log, so it never changes and is served `immutable` for Cloudflare to keep. The newest stops just before the first draw record that isn't public yet (a reveal held back in a live-off round), because the chain and the draw log must be contiguous to verify and replay.

Building replays every batch over the frozen list, and anyone can ask for any `upto`. So the list's JSON is rendered once per event, replayed batches are kept per draw prefix, only one bundle is built at a time, and the newest `upto` is held for a second. Asking for many different `upto` values can still cost CPU; a Cloudflare rate-limiting rule on `/public/*/bundles/*` is the backstop.

What the bundle makes public, beyond the views above:
- **Live-off rounds:** the bundle carries the ordered frozen list next to each commitment, so a held batch's winners can be computed once its beacon is out (see the publishing rule).
- **Guessable private columns:** `privateHash` is an unsalted hash of the private columns. Anyone who guesses an entry's exact values (a pasted list holds only a name) can confirm the guess. Salting it would be a new algorithm version.

## Audit log

Every change to an event is appended to its audit chain (`audit_events`) in the same transaction: `hash = SHA-256(prevHash ‖ JCS(record))`, with the record format in `audit/chain.py` and `verify_chain` to check a whole chain. Appends to one event are serialised by locking the event row. `GET /events/{id}/audit/head` gives the latest `seq` and hash. Payloads hold account IDs, never emails, because the log is permanent and becomes public.

The log can't be changed in place, for two reasons:

- a trigger rejects UPDATE, DELETE and TRUNCATE on `audit_events` for every user. That stops accidents, not the owner or a superuser, who can disable it; so the app never connects as the owner;
- the app connects as a login in the `glassbowl_app` role, which has only SELECT and INSERT on it. Migrations run as the schema owner (`GLASSBOWL_MIGRATION_DATABASE_URL`). Locally that login is `GLASSBOWL_APP_LOGIN` from `.env`, created by `just db-up`.

What neither guard can stop, a cut-off tail or a rewritten chain, `verify_chain(..., published=head)` catches against a head shown earlier (presenter window, audit page, exported bundle).

Tables created by later migrations are SELECT and INSERT only for `glassbowl_app` by default privileges; a migration that needs UPDATE or DELETE on a table grants it explicitly. Default privileges apply to tables created by the login that ran 0003, so migrations must always run as that same owner.

**Production setup (once):** migration 0003 creates the `glassbowl_app` role. Create a login for the app, `CREATE ROLE <name> LOGIN PASSWORD '...' IN ROLE glassbowl_app`, and point `GLASSBOWL_DATABASE_URL` at it, with `GLASSBOWL_MIGRATION_DATABASE_URL` as the owner. In production the database is Neon (app login on the pooled endpoint, owner on the direct one). Not yet checked: that Neon lets the owner create roles this way.

## Tests

Tests marked `db` need `GLASSBOWL_TEST_DATABASE_URL`. `just check` skips them when it's unset; `just test-server` and CI set it (CI uses a Postgres service container) together with `GLASSBOWL_REQUIRE_DB`, which turns a missing database into an error instead of a skip.
