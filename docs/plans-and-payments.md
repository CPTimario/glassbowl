# Plans and payments

Every event starts free. A one-off Event Pass lifts its limits; bigger events get a custom plan by quote. Verification is the same on every plan.

Related: [Overview](overview.md) · [Entry lists](entry-lists.md) · [Configuration](configuration.md)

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

Through Polar's hosted checkout, one-time. **Polar is the reseller and the merchant of record:** it sells the pass to the organiser, collects and remits VAT and sales tax, and handles refunds and disputes. Card details never reach Glassbowl's domains. The server talks to Polar through its Python SDK (`polar-sdk`, API version 2026-10), in `integrations/payments.py` only.

- **Checkout:** `POST /events/{id}/checkout` (owner only) answers `{"url"}`, Polar's payment page, for a free event whose list isn't frozen.
  - While the event's last checkout is still live, the same URL comes back, so a second tab or a reload doesn't lead to paying twice. Live means Polar hasn't marked it expired or failed, and it has more than 5 minutes left; a confirmed or succeeded one counts as live, so a payment going through isn't followed by a second.
  - The checkout carries `event_id` and `plan: PASS` in its metadata, which Polar copies onto the order.
  - Polar sends the organiser back to the setup step named in the optional body `{"step": "details" | "check" | "rounds" | "lock"}` (default `check`), with `?checkout=done`; the checkout page's back link adds `?checkout=cancelled`.
  - A list over the pass's 3,000 entries gets 402 `plan_limit_exceeded` with `lift: "contact"` instead.
  - Without `GB_POLAR_ACCESS_TOKEN` and `GB_POLAR_EVENT_PASS_PRODUCT` it answers 503 `payments_unavailable`.
- **Webhook:** `POST /polar/webhook`, signed with `GB_POLAR_WEBHOOK_SECRET` as Standard Webhooks sign (`webhook-id`, `webhook-timestamp`, `webhook-signature`). The SDK checks the signature against the raw body under either of Polar's secret formats, and refuses deliveries over 5 minutes old (400 `invalid_webhook`). It acts on `order.paid`, `order.refunded` and `dispute.created`, and answers 200 to every other type, even one the SDK can't read. Subscribe the endpoint to those three events only, in the Raw format and on **API version 2026-10**, the version the SDK's models read: a payload of another version that doesn't load is refused, and the error names its version. A prevented dispute (one Polar refunded to head off) isn't logged as a dispute: its refund is.
- **Idempotency:** each delivery is handled once, by its `webhook-id` (`handled_webhooks`), and each order is recorded once (`payments`), in the same transaction as the effects. A failure is retried by Polar, and a redelivery changes nothing.

### Effects

- A paid order (`order.paid`) puts a free, unfrozen event on the Event Pass. Its amount is what the organiser paid, tax included (`total_amount`).
- A payment that can't apply (the list is already frozen, or the event already has a pass) is logged with `applied: false`, at error level, for a manual refund.
- A full refund before the freeze puts the event back on Free, if that payment is what put it on the pass and no other payment still covers it. After the freeze the plan stays, as it's bound to the event. `order.refunded` carries the order's refunds so far: a refund is full when the order's status is `refunded`, and the amount refunded is `refunded_amount` plus `refunded_tax_amount`.
- A refund or dispute for an order the webhook hasn't recorded yet (Polar doesn't promise order) is refused with 409 `payment_not_recorded` when it's an Event Pass, so Polar retries it after the payment; other orders are ignored. A refund carries the order's metadata; for a dispute, the order is looked up in Polar.
- Disputes (`dispute.created`) are logged, amount and tax together. Polar answers them as the merchant of record. Not followed yet: `dispute.updated` (won or lost).

### What's public

`payment.received` (`plan`, `amount`, `currency`, `applied`), `payment.refunded` (`amount`, `currency`, `full`) and `payment.disputed` (`amount`, `currency`), with amounts in the currency's smallest unit. Never card or billing details: those stay with Polar, and `payments` keeps only the order, its checkout, the amounts and whether it applied.

## Custom plans

For events over the pass's 3,000 entries: the organiser emails `hello@glassbowl.app` (the app's Contact links name the event in the subject), gets a quote within one working day, pays, and the service operator grants the plan from the command line. No route can change a plan, and event create and update refuse fields they don't know (422).

```sh
uv run --env-file .env.production glassbowl-admin show EVENT_ID
uv run --env-file .env.production glassbowl-admin grant EVENT_ID --entries 8000 --reference ORDER_ID
```

- `grant` prints which database it's on, shows the event (name, owner, plan, list size) and asks for confirmation (`--yes` skips it).
- The limit must be over 3,000 and at least the list's size. Like a pass, it works only before the freeze. Granting again changes the limit, or with the same limit records another payment.
- It connects as the app (`GB_DATABASE_URL`) and logs `plan.granted` with the payment's reference, the Polar order's ID, and no billing details or operator identity.
- A custom plan's checkout may carry the event ID in its metadata, but never `plan: PASS`: the webhook treats only orders marked so as Event Passes. A refund of a custom plan is handled by hand; it doesn't change the plan.
- Keep production settings in `.env.production`, which git ignores.

## Organiser logo

An Event Pass or custom event can replace the presenter window's "Powered by Glassbowl" badge with its own logo.

- `PUT /events/{id}/logo` (owner, multipart `file`) takes a PNG or SVG of up to 256 KB and 4,096 pixels a side, and answers `{"url"}`. A Free event gets 402 `plan_limit_exceeded` with `limit: "logo"`. `DELETE /events/{id}/logo` removes it.
- **SVGs are allowlisted, not cleaned:** only a fixed set of elements (shapes, text, gradients, clipping, masks and filters; no scripts, links, images, foreign content or animation), every reference pointing inside the file (`#id`, `url(#id)`), and no document type, processing instructions, encodings other than UTF-8, editor attributes, CSS escapes or at-rules. Anything else is refused with 422.
- **Serving:** `GET /public/events/{id}/logo/{sha256}`, immutable and cached for a year (a new upload gets a new URL), with a `sandbox` Content-Security-Policy, `nosniff` and `Content-Disposition: attachment`. A replaced or removed logo answers 404 at the origin, though caches may keep old copies; the projector stops asking for it within a minute.

## Testing payments locally

In Polar's sandbox (`sandbox.polar.sh`), with `GB_POLAR_SERVER=sandbox`:

1. Create the Event Pass product (one-time, $9) and an organization token with `checkouts:write` and `orders:read`; put both in `.env`.
2. Expose the API with a tunnel (Polar must reach it over HTTPS), and add a webhook endpoint at `https://<tunnel>/polar/webhook`, Raw format, API version 2026-10, for `order.paid`, `order.refunded` and `dispute.created`. Put its `whsec_…` secret in `.env`.
3. Buy the pass from an event's setup page and pay with one of the test cards Polar's sandbox documents.
