# Glassbowl web app

React app: sign-in and the organiser's events so far; event setup, operator console, presenter window and audit page come next.

Vite, React, TypeScript, react-router; pnpm. Styles are plain CSS on the design tokens in `src/styles/tokens.css` (from the Glassbowl Penpot file); pages use the semantic variables, never raw colours.

```sh
just web          # dev server on :5173, calling the API at VITE_API_URL (.env.development)
just check-web    # oxlint, tsc, vitest, production build
```

On load the app pings the API's `/health` until it answers ("Waking up the server…", the free instance sleeps when idle), then every 10 minutes while the tab is visible.

Deployed to Cloudflare Pages from `web/` (build `pnpm build`, output `dist`, Node from `.node-version`). With no `404.html`, Pages serves `index.html` for every route, so client-side routes work without a `_redirects` rule. `public/_headers` sets the security headers (a strict CSP: the API is the only other origin) and caches the hashed assets. `www.glassbowl.app` redirects to `glassbowl.app` with a Cloudflare redirect rule, outside the repo. Pull requests get preview deployments on `pages.dev`, but sign-in doesn't work there: the session cookie is for `glassbowl.app` and the API allows only that origin.
