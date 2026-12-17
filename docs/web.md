# Web app

The React app (`web/`): Vite, React, TypeScript and react-router, built with pnpm and deployed to Cloudflare Pages at `glassbowl.app`. It holds the organiser's app, the operator console, the presenter window and the public audit page.

Related: [Architecture](architecture.md) · [Live updates](live-updates.md) · [Verification](verification.md) · [Conventions](conventions.md)

## Screens

| Path | Screen | Who |
|---|---|---|
| `/sign-in` | Sign in by email link | anyone |
| `/` | Your events | signed in |
| `/events/new` | New event | signed in |
| `/events/:id` | The event: list, rounds, members | member |
| `/events/:id/setup/{details,entries,columns,check,rounds,lock}` | The setup steps: details, upload, columns, check the list, rounds, lock in (with the upgrade prompt where a limit applies) | owner |
| `/events/:id/console` | Operator console: pre-draw check, draw batches, redraw, void, open the presenter | owner, operator |
| `/events/:id/present` | Presenter window, opened from the console, for the projector: public views, plus entry labels when signed in | anyone |
| `/v/:id` | Public audit page with the Verify button; the projector's QR code points here | anyone |
| `/pricing` | Plans | anyone |
| `/design` | Every component in both themes; internal, nothing links to it | anyone |

## Code layout

One folder per feature under `web/src/`:

| Folder | Holds |
|---|---|
| `setup/` | The setup steps, round configuration (`RoundEditor`, `rounds.ts`, `reveal.ts`, also used by the console) and the plan and checkout prompts |
| `events/` | The event page, its entry table and its people (the owner adds and removes operators) |
| `console/` | The operator console: its state hooks (`useRoundStates`, `usePresenterLink`, `useEventStream`), the round panel, dialogs and the pre-draw check |
| `presenter/` | The presenter window: the link to the console (`channel.ts`, `useConsoleLink`), the controls (keys, clicker, full screen) and the screens |
| `audit/` | The public record and its check (`verify.ts`, the browser verifier) |
| `public/` | The public API client and polling (`usePublicState`) that the presenter and audit page share, and drand helpers |
| `pages/`, `layouts/` | Stand-alone pages (your events, sign-in, pricing, not found, the design preview) and the app's frames |
| `auth/`, `wake/` | The signed-in account; the "Waking up the server…" gate |
| `lib/` | What several features share: dates, the ticking clock, error messages, `useLoaded` |
| `components/` | The design system (`ui/`, `presenter/`) and the whole-page load states |

`api.ts` is the signed-in API client and `paths.ts` builds the app's own event paths. `test/fakeApi.ts` is the fake API every test uses.

## How the screens talk

- **API:** `api.ts` sends the session cookie and the `X-Glassbowl-Client` header on every request; errors arrive as `{"error": {code, message, details}}`.
- **Console:** loads the event's state, then follows the SSE stream from that audit head (`useEventStream`).
- **Presenter:** opened by the console, which drives it over a `BroadcastChannel` (`presenter/channel.ts`): next, reveal mode, status. Results come from the public views, so the projector shows only what's public.
- **Audit page:** polls the public views, and Verify replays the event in the browser with `glassbowl-draw-ts`, fetching beacons from drand's relays.
- **Waking up:** on load the app pings `/health` until it answers, then every 10 minutes while the tab is visible.

## Design system

From the Glassbowl Penpot file ("Brand" tokens, the "1 · Components" board and, for large displays, "5 · Presenter window").

- `src/styles/tokens.css` holds every colour, space, radius and type token. Each semantic colour is `light-dark(light, dark)`, so the app follows the system theme; `.theme-dark` forces dark for a subtree (the presenter window, the sign-in brand panel).
- Raw colours live only in `tokens.css`: a test scans the stylesheets and components for hex, colour functions and colour names. Another checks the text and background pairs the components use (listed in `tokens.test.ts`; add new ones there) against WCAG AA in both themes.
- `src/styles/components.css` and `src/components/ui/`: buttons, text field, paste box, segmented control, badges, the fingerprint chip, and the batch result, countdown and winner cards. `src/components/presenter/`: the large-display winner, the 5 × 2 batch grid and the proof strip, scaled to the viewport.
- The logo is `web/public/logo.svg`. After changing it, run `pnpm icons` to regenerate the favicon and app icons, and commit them.

## Build and deploy

```sh
just web          # dev server on :5173, calling the API at VITE_API_URL (web/.env.development)
just check-web    # oxlint, tsc, vitest, production build
```

- Cloudflare Pages builds `web/` (`pnpm build`, output `dist`, Node from `.node-version`) after `pnpm install --frozen-lockfile` at the repository root, because the app depends on `packages/glassbowl-draw-ts` through the workspace.
- With no `404.html`, Pages serves `index.html` for every route, so client-side routes work without a `_redirects` rule.
- `web/public/_headers` sets the security headers, including a strict Content Security Policy: the API and drand's relays are the only other origins. It also caches the hashed assets.
- `www.glassbowl.app` redirects to `glassbowl.app` with a Cloudflare rule, outside the repo.
- Pull requests get preview deployments on `pages.dev`, but sign-in doesn't work there: the session cookie is for `glassbowl.app`, and the API allows only that origin.
