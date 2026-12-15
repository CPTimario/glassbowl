# Glassbowl

Run multi-round raffle draws at your event with results anyone can check.

Glassbowl is a hosted tool for event organisers. You load your entry list, set up rounds of prizes, and draw winners in batches on a projector. Every draw can be verified by anyone in the room, on their own phone, without trusting the organiser or Glassbowl.

## How a draw stays honest

1. **Commit.** Before each batch, Glassbowl publishes a commitment: a hash of the frozen entry pool, the batch settings and a *future* round of the [drand](https://drand.love) public randomness beacon.
2. **Reveal.** A few seconds later drand publishes that round's randomness, signed by its network. Nobody, including Glassbowl, knows it in advance.
3. **Derive.** The winners follow deterministically from the commitment and the beacon (algorithm `glassbowl-draw/v1`). Anyone can re-run the draw in the browser or with the command-line verifier and get the same winners, in the same order.

The full algorithm, precise enough to write your own verifier, is in [`spec/glassbowl-draw-v1.md`](spec/glassbowl-draw-v1.md).

Redraws for no-shows take the next position in the committed sequence. Voiding a batch needs a new commitment, and nothing is ever overwritten: the full history is in a public, hash-chained audit log.

## Status

Early development. Nothing is deployed yet.

## Stack

- Draw engine: Python package `glassbowl-draw`, with a TypeScript port for the browser verifier, kept in lockstep by shared test vectors.
- Server: FastAPI and Postgres.
- Web app: React.

## Repository layout

| Path | What it holds |
|---|---|
| `packages/glassbowl-draw/` | The draw engine in Python (`glassbowl_draw`). |
| `packages/glassbowl-draw-ts/` | The TypeScript port for the browser verifier (later). |
| `spec/` | The `glassbowl-draw/v1` specification, for anyone writing their own verifier. |
| `vectors/` | Shared test vectors both implementations must pass, with their JSON schemas. |
| `server/` | The API: FastAPI, Postgres and Alembic migrations. See [`server/README.md`](server/README.md). |
| `web/` | React app (later). |

The Python side is a [uv](https://docs.astral.sh/uv/) workspace: the root `pyproject.toml` holds the shared dev tools and their settings.

## Running the checks

Needs [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 if you don't have it) and [just](https://just.systems).

```sh
just sync       # create .venv with the packages and dev tools
just check      # lint, format check, type check (strict) and tests
just fix        # apply lint fixes and formatting
just test-fast  # tests without the slow statistical ones
```

The server's database tests need Postgres: copy `.env.example` to `.env` once, then `just db-up` starts it in Docker. With a `.env`, `just check` runs those tests too, so start the database first; without one (as for the draw engine alone) they're skipped.

Run `just` to list every recipe. CI runs `just check` on every pull request and on pushes to `main`.
