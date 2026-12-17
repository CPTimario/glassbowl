# Glassbowl web app

React app: sign-in, the organiser's events and their setup, the operator console, the presenter window and the public audit page.

Vite, React, TypeScript, react-router; pnpm.

## Code layout

One folder per feature under `src/`: `setup/` (the event setup steps), `events/`, `console/` (the operator console), `presenter/` (the projector window), `audit/` (the public record and its check), `public/` (the public views those two poll), `pages/`, `layouts/`, `auth/` and `wake/`. `api.ts` is the signed-in API client and `paths.ts` builds the app's own event paths; `lib/` holds what several features share (dates, the ticking clock, error messages, `useLoaded`); `components/` the design system and the whole-page load states; `test/fakeApi.ts` the fake API the tests use.

## Design system

From the Glassbowl Penpot file ("Brand" tokens, the "1 · Components" board and, for large displays, "5 · Presenter window").

- `src/styles/tokens.css`: every colour, space, radius and type token. Each semantic colour is `light-dark(light, dark)`, so the app follows the system theme as it changes; `.theme-dark` forces dark for a subtree (the presenter window, the sign-in brand panel). Raw colours live only here: a test scans the stylesheets and components for hex, colour functions and common colour names, and another checks the text/background pairs the components use (listed in `tokens.test.ts`; add new ones there) against WCAG AA in both themes.
- `src/styles/components.css` and `src/components/ui/`: buttons, text field, paste box, segmented control, badges, the fingerprint chip, and the batch result, countdown and winner cards. `src/components/presenter/`: the large-display winner, the 5 × 2 batch grid and the proof strip, scaled to the viewport.
- `/design` shows all of it in both themes. It's internal: nothing links to it, and it needs no account or server.
- The logo is `public/logo.svg`. After changing it, run `pnpm icons` to regenerate the favicon and app icons, and commit them.

```sh
just web          # dev server on :5173, calling the API at VITE_API_URL (.env.development)
just check-web    # oxlint, tsc, vitest, production build
```

On load the app pings the API's `/health` until it answers ("Waking up the server…", the free instance sleeps when idle), then every 10 minutes while the tab is visible.

Deployed to Cloudflare Pages from `web/` (build `pnpm build`, output `dist`, Node from `.node-version`). The app depends on `packages/glassbowl-draw-ts` through the root pnpm workspace, so the Pages build must install from the repository root (`pnpm install --frozen-lockfile` there) before building here. With no `404.html`, Pages serves `index.html` for every route, so client-side routes work without a `_redirects` rule. `public/_headers` sets the security headers (a strict CSP: the API and drand's relays, which the audit page's check fetches beacons from, are the only other origins) and caches the hashed assets. `www.glassbowl.app` redirects to `glassbowl.app` with a Cloudflare redirect rule, outside the repo. Pull requests get preview deployments on `pages.dev`, but sign-in doesn't work there: the session cookie is for `glassbowl.app` and the API allows only that origin.
