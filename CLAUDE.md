# Glassbowl

A hosted tool for organisers to run multi-round raffle draws at their events: genuinely random, publicly verifiable draws in batches per round, a live projector view and audited redraws. See README.md for the product overview.

## Where things are

- **Work items:** GitHub issues in this repo, grouped into epics (parent issues with sub-issues) on the "glassbowl" GitHub Project. Each issue is self-contained: its body is the spec, and its "Done when" list is the acceptance criteria. Reference the issue in commits (`Closes #N`).
- **Code layout:**
  - `packages/glassbowl-draw/`: the draw engine in Python (`glassbowl_draw`). Pure functions; the drand client is the only I/O.
  - `packages/glassbowl-draw-ts/`: TypeScript port for the browser verifier (not started).
  - `spec/glassbowl-draw-v1.md`: the algorithm spec for third-party verifiers. Keep it in step with the code; it's a contract, not a design note.
  - `vectors/`: shared JSON test vectors, each with a JSON Schema in `vectors/schema/`. Both implementations must pass them byte for byte. Regenerate with `just vectors`.
  - `server/`: FastAPI app (`glassbowl_server`): routes → services → repositories, SQLAlchemy 2 async (asyncpg), Alembic in `server/migrations/`. Domain errors map to HTTP status codes only in `errors.py`.
  - `web/`: React app (not started).
- Design notes live outside the repo. Don't add planning docs here; put decisions that matter to code in the issue or in code comments.

## Commands

Use `just`; recipes wrap uv. `just check` is what CI runs and what "done" means.

```sh
just sync        # install packages and dev tools into .venv
just check       # lint, format check, mypy (strict), tests
just fix         # apply ruff fixes and formatting
just test -k x   # pytest with arguments; just test-fast skips @pytest.mark.slow
just db-up       # Postgres in Docker; then just test-server runs the @pytest.mark.db tests
just serve       # the API on :8000 (just migrate first)
```

Python 3.12+, uv workspace (root `pyproject.toml` holds the tool settings), ruff, mypy strict, pytest.

## Rules for the draw engine

The algorithm is `glassbowl-draw/v1`. Anyone must be able to re-run a draw and get the same winners, so:

- **Never change v1 behaviour.** Any change to output bytes for the same input is a new algorithm version, not a fix.
- **Python and TypeScript move together.** A behaviour change lands with updated vectors in `vectors/`, and both implementations pass them.
- **Determinism only.** No clocks, no system randomness, no floats, no dict-order or locale dependence in anything that is hashed or sampled.
- **Canonical JSON is RFC 8785 (JCS)**, values limited to strings, booleans and integers with |x| < 2^53. The encoder rejects anything else.
- Keep seed derivation in its own function, separate from sampling.

## Key product decisions

- Randomness: commit, then reveal against **drand quicknet**, one beacon per batch. If drand is unavailable, the batch is voided and recommitted.
- Redraws: a single-winner redraw takes the next position in the committed sequence. Voiding a batch or round needs a new commitment. Nothing is ever overwritten; the audit log is append-only and hash-chained.
- An entry is one row of the list (a person or a ticket) and can win once per round. Winners of earlier rounds are excluded by default, settable per round.
- IDs are auto-assigned (`E-0001`…) when the list has none.
- Hosting: Render (web service, Postgres, static site for the React app) in Frankfurt; Cloudflare for DNS and proxy only. No Cloudflare-specific compute.
- Pricing: free up to 100 entries per event; one-off Event Pass per event ($9 up to 2,000 entries, $29 up to 20,000). Verification is never paywalled.
- Online only for v1; offline mode is deferred.
