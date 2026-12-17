# Deployment

Glassbowl runs on free tiers, so the only fixed cost is the domain `glassbowl.app`. Nothing is deployed yet; [#28](https://github.com/CPTimario/glassbowl/issues/28) tracks it. This page describes the target setup and what it asks of the code.

Related: [Architecture](architecture.md) · [Configuration](configuration.md) · [Live updates](live-updates.md)

## Topology

```mermaid
flowchart LR
    subgraph Cloudflare
        DNS[DNS and proxy]
        Pages[Pages: glassbowl.app]
        Worker[Worker cron: ping /health every 10 min]
    end
    Browser[Browsers: organiser, operator, projector, phones] --> DNS
    DNS --> Pages
    DNS --> API[Render free web service, Frankfurt: api.glassbowl.app]
    Worker --> API
    API --> Neon[(Neon Free Postgres, Frankfurt)]
    API --> Resend[Resend: mail.glassbowl.app]
    API --> drand[drand quicknet relays]
    API --> Pay[Polar, merchant of record: hosted checkout and webhook]
    Browser -. Verify fetches beacons .-> drand
```

| Piece | Service | Notes |
|---|---|---|
| API | Render free web service, Frankfurt, `api.glassbowl.app` | The container in `server/Dockerfile`: it migrates at start (no pre-deploy step on the free plan), then serves the API and the in-process batch resolver. 512 MB RAM, no shell, may restart at any time. Sleeps after 15 minutes without traffic and takes about a minute to wake. |
| Keep-alive | Cloudflare Worker cron (`*/10 * * * *`) | Pings `/health`, using about 720–744 of the 750 free instance hours a month, so the API is the only free service kept warm. |
| Database | Neon Free, AWS Frankfurt | 100 compute-hours a month, compute that sleeps after 5 minutes idle, 6-hour point-in-time restore. The app uses the pooled endpoint; migrations and `LISTEN` use the direct one. asyncpg URLs need `ssl=require` and no `channel_binding`. |
| Web app | Cloudflare Pages, `glassbowl.app` | Built from `web/` after `pnpm install --frozen-lockfile` at the repository root (the app depends on the TypeScript draw engine through the workspace). `www` redirects to the apex with a Cloudflare rule. |
| DNS, proxy, cache | Cloudflare | TLS mode Full. Caches the immutable public results and bundles. |
| Email | Resend, from `mail.glassbowl.app` | SPF and DKIM records unproxied in Cloudflare DNS, plus a DMARC record. Free plan: 100 emails a day. |
| Inbound mail | Cloudflare Email Routing | `hello@glassbowl.app` for help, such as a payment that's slow to arrive. |

## What the free tiers ask of the code

- **Nothing on a timer may query Postgres while idle**, or Neon never sleeps and the compute budget runs out. The resolver polls only while batches are pending, the retention sweep runs only on requests that already use the database, the SSE `LISTEN` connection is open only while a console is connected, and rate limits count in memory. Before launch, `/health` must stop querying Postgres too (#28).
- **The API may restart at any time**, mid-draw included: the resolver is idempotent and resumes pending batches on boot, and SSE clients reconnect.
- **Cold starts** of about a minute: the web app shows "Waking up the server…" until `/health` answers, and payment webhooks are retried by Polar and handled idempotently.

## Production setup, once

1. **Database roles.** Migration 0003 creates the `glassbowl_app` role. Create a login for the app as the owner, `CREATE ROLE <name> LOGIN PASSWORD '…' IN ROLE glassbowl_app`, and point `GB_DATABASE_URL` at it (pooled endpoint), with `GB_DATABASE_MIGRATION_URL` as the owner (direct endpoint) and `GB_DATABASE_LISTEN_URL` on the direct endpoint as the app login. Not yet checked: that Neon lets the owner create roles this way.
2. **Settings.** Set the production column of [Configuration](configuration.md) on Render: `GB_APP_URL`, `GB_EMAIL_RESEND_API_KEY`, the `GB_POLAR_*` settings (with `GB_POLAR_SERVER=production`), and the three `GB_PROXY_*` settings.
3. **Cloudflare Transform Rule** that sets `X-Glassbowl-Edge` to `GB_PROXY_EDGE_SECRET` on requests to `api.glassbowl.app`, so the API trusts `CF-Connecting-IP` only from Cloudflare.
4. **Cache rules:** never cache `/health`; cache the immutable per-batch results and finished audit bundles. A rate-limiting rule on `/public/*/bundles/*` backs up the server's own bundle limits.
5. **Load test** before launch: 500 simulated phones polling the version endpoint every 2 s against the free instance.

## Upgrade path

The paid Render web service and paid Postgres on Render or Neon. The API is a plain container, and Pages and the Worker are small, so moving means changing URLs, not code.
