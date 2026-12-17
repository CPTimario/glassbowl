# Plans and payments

Every event starts free. A one-off Event Pass lifts its limits; bigger events get a custom plan by quote. Verification is the same on every plan.

Related: [Overview](overview.md) · [Entry lists](entry-lists.md) · [Configuration](configuration.md)

> **Changing:** payments are moving from Stripe Checkout to Polar as merchant of record ([#72](https://github.com/CPTimario/glassbowl/issues/72)). This page describes the code as it is, on Stripe. The plans, prices and flow stay the same.

## Plans

| | Free | Event Pass | Custom |
|---|---|---|---|
| Price | $0 | $9 once, per event | By quote |
| Entries | 1,000 | 3,000 | Set per event, more than 3,000, up to 20,000 |
| Rounds | 3 | Unlimited | Unlimited |
| Operators | Owner only | Invited operators | Invited operators |
| Presenter badge | "Powered by Glassbowl" | Organiser logo, or none | Organiser logo, or none |
| Live free events | One at a time per account | | |
| Verification | Everything | Everything | Everything |

- Limits are checked at the freeze, when a round is added and when an operator is invited. A request over a limit gets 402 `plan_limit_exceeded`, whose details say what lifts it (`lift: "event_pass"` or `"contact"`).
- One free event per account can be live at a time: from the freeze until the end of its event day (and at least the day after the freeze).
- The plan is bound to the event once its list is frozen: it can't change after that (a trigger enforces it).
- Plan changes are logged (`plan.changed`, or `plan.granted` for a custom plan with its limit and the payment's reference; never billing details), so the public log shows an event's plan.

## Buying an Event Pass

Through Stripe Checkout (hosted, one-time), so card details never reach Glassbowl's domains.

- **Checkout:** `POST /events/{id}/checkout` (owner only) answers `{"url"}`, Stripe's payment page, for a free event whose list isn't frozen.
  - While the event's last session can still be paid (sessions last 30 minutes, and one with under 5 left isn't reused), the same URL comes back, so a second tab or a reload doesn't lead to paying twice.
  - The session carries the event ID in `client_reference_id` and its metadata, with `plan: PASS`.
  - Stripe sends the organiser back to the setup step named in the optional body `{"step": "details" | "check" | "rounds" | "lock"}` (default `check`), with `?checkout=done` or `cancelled`.
  - A list over the pass's 3,000 entries gets 402 `plan_limit_exceeded` with `lift: "contact"` instead.
  - Without `GB_STRIPE_API_KEY` and `GB_STRIPE_EVENT_PASS_PRICE` it answers 503 `payments_unavailable`.
- **Webhook:** `POST /stripe/webhook`, signed with `GB_STRIPE_WEBHOOK_SECRET`. The signature is checked against the raw body, and deliveries over 5 minutes old are refused (400 `invalid_webhook`). It handles `checkout.session.completed` (only when `payment_status` is `paid`), `checkout.session.async_payment_succeeded`, `charge.refunded` and `charge.dispute.created`, and answers 200 to every other type.
- **Idempotency:** each Stripe event is handled once (`stripe_events`) and each Checkout Session is recorded once (`payments`), in the same transaction as the effects. A failure is retried by Stripe, and a redelivery changes nothing.

### Effects

- A paid session puts a free, unfrozen event on the Event Pass.
- A payment that can't apply (the list is already frozen, or the event already has a pass) is logged with `applied: false`, at error level, for a manual refund.
- A full refund before the freeze puts the event back on Free, if that payment is what put it on the pass and no other payment still covers it. After the freeze the plan stays, as it's bound to the event.
- A refund or dispute for a payment the webhook hasn't recorded yet (Stripe doesn't promise order) is refused with 409 `payment_not_recorded` when it's an Event Pass, so Stripe retries it after the payment; other payments are ignored.
- Disputes are logged. Not handled yet: `refund.failed` and `charge.dispute.closed`.

### What's public

`payment.received` (`plan`, `amount`, `currency`, `applied`), `payment.refunded` (`amount`, `currency`, `full`) and `payment.disputed` (`amount`, `currency`), with amounts in the currency's smallest unit. Never card or billing details: those stay with the payment provider, and `payments` keeps only the session, the payment, the amounts and whether it applied.

## Custom plans

For events over the pass's 3,000 entries: the organiser emails `hello@glassbowl.app` (the app's Contact links name the event in the subject), gets a quote within one working day, pays, and the service operator grants the plan from the command line. No route can change a plan, and event create and update refuse fields they don't know (422).

```sh
uv run --env-file .env.production glassbowl-admin show EVENT_ID
uv run --env-file .env.production glassbowl-admin grant EVENT_ID --entries 8000 --reference in_…
```

- `grant` prints which database it's on, shows the event (name, owner, plan, list size) and asks for confirmation (`--yes` skips it).
- The limit must be over 3,000 and at least the list's size. Like a pass, it works only before the freeze. Granting again changes the limit, or with the same limit records another payment.
- It connects as the app (`GB_DATABASE_URL`) and logs `plan.granted` with the payment's reference and no billing details or operator identity.
- An invoice or payment link may carry the event ID in its metadata, but never `plan: PASS`: the webhook treats only payments marked so as Event Passes. A refund of a custom plan is handled by hand; it doesn't change the plan.
- Keep production settings in `.env.production`, which git ignores.

## Organiser logo

An Event Pass or custom event can replace the presenter window's "Powered by Glassbowl" badge with its own logo.

- `PUT /events/{id}/logo` (owner, multipart `file`) takes a PNG or SVG of up to 256 KB and 4,096 pixels a side, and answers `{"url"}`. A Free event gets 402 `plan_limit_exceeded` with `limit: "logo"`. `DELETE /events/{id}/logo` removes it.
- **SVGs are allowlisted, not cleaned:** only a fixed set of elements (shapes, text, gradients, clipping, masks and filters; no scripts, links, images, foreign content or animation), every reference pointing inside the file (`#id`, `url(#id)`), and no document type, processing instructions, encodings other than UTF-8, editor attributes, CSS escapes or at-rules. Anything else is refused with 422.
- **Serving:** `GET /public/events/{id}/logo/{sha256}`, immutable and cached for a year (a new upload gets a new URL), with a `sandbox` Content-Security-Policy, `nosniff` and `Content-Disposition: attachment`. A replaced or removed logo answers 404 at the origin, though caches may keep old copies; the projector stops asking for it within a minute.

## Testing payments locally

`stripe listen --forward-to localhost:8000/stripe/webhook` prints a `whsec_…` secret for `.env`. Pay with card 4242 4242 4242 4242.
