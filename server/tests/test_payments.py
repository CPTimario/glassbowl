"""Buying the Event Pass: the checkout an owner starts, and Stripe's signed webhook."""

import asyncio
import json
import time
import uuid
from datetime import timedelta
from typing import Any

import pytest
from drawing import audit_records, frozen_event
from fakes import FakeClock, FakeGateway, Outbox, SignIn
from fastapi.testclient import TestClient
from paid import event_with, paid_event, set_plan
from sqlalchemy import func, select
from stripe_events import (
    PASS_PRICE,
    WEBHOOK_SECRET,
    charge_refunded,
    checkout_session,
    deliver,
    dispute,
    event_body,
    pay,
    post,
    signature,
)

from glassbowl_server.api.payments import WEBHOOK_PATH
from glassbowl_server.app import create_app
from glassbowl_server.audit.chain import AuditRecord, verify_chain
from glassbowl_server.config import Settings
from glassbowl_server.csrf import SIGNED_PATHS
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.errors import (
    InvalidWebhookError,
    PaymentsUnavailableError,
    PlanLimitExceededError,
)
from glassbowl_server.models import Payment, StripeEvent
from glassbowl_server.payments import CheckoutRequest, NoGateway, verify_webhook
from glassbowl_server.repositories.accounts import AccountRepository
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.services.entries import EntryService
from glassbowl_server.services.events import EventService
from glassbowl_server.services.payments import PaymentWebhooks

db = pytest.mark.db


def _plan(client: TestClient, event_id: str) -> str:
    plan: str = client.get(f"/events/{event_id}").json()["plan"]
    return plan


def _types(url: str, event_id: str) -> list[str]:
    return [type_ for type_, _ in asyncio.run(audit_records(url, event_id))]


def _payment_records(url: str, event_id: str) -> list[tuple[str, dict[str, Any]]]:
    records = asyncio.run(audit_records(url, event_id))
    return [(t, p) for t, p in records if t.startswith(("payment.", "plan."))]


def _count(url: str, model: type[Payment] | type[StripeEvent]) -> int:
    async def count() -> int:
        engine = create_engine(url)
        async with create_sessionmaker(engine)() as session:
            found = await session.scalar(select(func.count()).select_from(model))
        await engine.dispose()
        return found or 0

    return asyncio.run(count())


# The webhook's signature check, without a database.


def test_the_webhook_is_the_one_path_exempt_from_the_client_header() -> None:
    assert frozenset({WEBHOOK_PATH}) == SIGNED_PATHS


def test_a_correctly_signed_delivery_is_accepted() -> None:
    body = event_body("checkout.session.completed", {"id": "cs_1"})
    event = verify_webhook(body, signature(body), WEBHOOK_SECRET)
    assert event["type"] == "checkout.session.completed"
    assert event["data"]["object"] == {"id": "cs_1"}


@pytest.mark.parametrize(
    "case",
    ["unsigned", "wrong secret", "altered body", "five minutes old", "garbage header"],
)
def test_forged_altered_and_replayed_deliveries_are_refused(case: str) -> None:
    body = event_body("checkout.session.completed", {"id": "cs_1"})
    header: str | None = {
        "unsigned": None,
        "wrong secret": signature(body, secret="whsec_someone_else"),
        "altered body": signature(body),
        "five minutes old": signature(body, at=int(time.time()) - 301),
        "garbage header": "nonsense",
    }[case]
    sent = body.replace(b"cs_1", b"cs_2") if case == "altered body" else body
    with pytest.raises(InvalidWebhookError):
        verify_webhook(sent, header, WEBHOOK_SECRET)


def test_without_a_webhook_secret_payments_are_unavailable() -> None:
    body = event_body("checkout.session.completed", {})
    with pytest.raises(PaymentsUnavailableError):
        verify_webhook(body, signature(body), None)


def test_without_stripe_settings_checkout_is_unavailable() -> None:
    request = CheckoutRequest(uuid.uuid4(), "https://a/ok", "https://a/no", FakeClock()())
    with pytest.raises(PaymentsUnavailableError):
        asyncio.run(NoGateway().create_checkout(request))
    with pytest.raises(PaymentsUnavailableError):
        asyncio.run(NoGateway().is_event_pass("pi_1"))


def test_a_server_without_stripe_settings_gets_no_gateway() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://u@localhost/db",
        log_emails=True,
        secure_cookies=False,
        _env_file=None,
    )
    assert isinstance(create_app(settings).state.payment_gateway, NoGateway)


# Starting a checkout.


@db
def test_the_owner_gets_stripes_payment_page_for_the_event(
    sign_in: SignIn, payment_gateway: FakeGateway, clock: FakeClock
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 1_500)

    response = ada.post(f"/events/{event_id}/checkout")

    assert response.status_code == 200, response.text
    assert response.json() == {"url": "https://checkout.stripe.test/c/pay/cs_test_1"}
    [request] = payment_gateway.requests
    back = f"http://localhost:5173/events/{event_id}/setup/check"
    assert request == CheckoutRequest(
        uuid.UUID(event_id),
        f"{back}?checkout=done",
        f"{back}?checkout=cancelled",
        clock() + timedelta(minutes=30),
    )
    assert _plan(ada, event_id) == "FREE"  # nothing changes until Stripe says it's paid


@db
def test_a_list_over_the_event_pass_is_offered_contact_not_checkout(
    sign_in: SignIn, payment_gateway: FakeGateway
) -> None:
    ada = sign_in("ada@example.com")
    assert ada.post(f"/events/{event_with(ada, 3_000)}/checkout").status_code == 200

    response = ada.post(f"/events/{event_with(ada, 3_001, 'Big fair')}/checkout")

    assert response.status_code == 402
    error = response.json()["error"]
    assert error["code"] == "plan_limit_exceeded"
    assert error["details"] == {
        "limit": "entries",
        "plan": "PASS",
        "lift": "contact",
        "allowed": 3_000,
        "requested": 3_001,
    }
    assert "hello@glassbowl.app" in error["message"]
    assert len(payment_gateway.requests) == 1


@db
def test_only_the_owner_of_a_free_unlocked_event_can_check_out(
    sign_in: SignIn, database_url: str, payment_gateway: FakeGateway
) -> None:
    ada = sign_in("ada@example.com")
    bob = sign_in("bob@example.com")
    free = ada.post("/events", json={"name": "Free fair"}).json()["id"]
    assert bob.post(f"/events/{free}/checkout").status_code == 404

    paid = paid_event(ada, database_url)
    assert ada.post(f"/events/{paid}/operators", json={"email": "bob@example.com"}).is_success
    assert bob.post(f"/events/{paid}/checkout").status_code == 403
    assert ada.post(f"/events/{paid}/checkout").status_code == 409  # already on the pass

    locked = frozen_event(ada, ada.post("/events", json={"name": "Locked"}).json()["id"])
    assert ada.post(f"/events/{locked}/checkout").status_code == 409
    assert payment_gateway.requests == []


@db
def test_checkout_needs_a_signed_in_account(client: TestClient) -> None:
    assert client.post(f"/events/{uuid.uuid4()}/checkout").status_code == 401


# The webhook.


@db
def test_a_paid_checkout_puts_the_event_on_the_event_pass(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 1_500)

    response = pay(client, event_id)

    assert response.status_code == 200, response.text
    assert response.json() == {"received": True}
    event = ada.get(f"/events/{event_id}").json()
    assert event["plan"] == "PASS"
    assert event["limits"]["entries"] == 3_000
    assert ada.post(f"/events/{event_id}/entries/freeze").status_code == 200
    # The amount and the pass, never card or billing details.
    assert _payment_records(database_url, event_id) == [
        (
            "payment.received",
            {"plan": "PASS", "amount": PASS_PRICE, "currency": "usd", "applied": True},
        ),
        ("plan.changed", {"plan": "PASS"}),
    ]


@db
def test_redelivered_and_doubly_reported_payments_count_once(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    data = checkout_session(event_id)
    body = event_body("checkout.session.completed", data, "evt_once")

    for _ in range(3):  # Stripe retrying one delivery
        assert post(client, body, signature(body)).status_code == 200
    # The same session reported again, as a delayed payment's success would.
    assert deliver(client, "checkout.session.async_payment_succeeded", data).status_code == 200

    assert _types(database_url, event_id).count("payment.received") == 1
    assert _types(database_url, event_id).count("plan.changed") == 1
    assert _count(database_url, Payment) == 1


@db
@pytest.mark.parametrize(
    ("body_of", "header_of"),
    [
        (lambda body: body, lambda body: signature(body, secret="whsec_forged")),
        (lambda body: body.replace(b'"paid"', b'"PAID"'), signature),
        (lambda body: body, lambda body: signature(body, at=int(time.time()) - 600)),
        (lambda body: body, lambda body: None),
    ],
    ids=["forged", "altered", "replayed late", "unsigned"],
)
def test_forged_or_stale_deliveries_change_nothing(
    sign_in: SignIn,
    client: TestClient,
    database_url: str,
    body_of: Any,
    header_of: Any,
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    body = event_body("checkout.session.completed", checkout_session(event_id))

    response = post(client, body_of(body), header_of(body))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_webhook"
    assert _plan(ada, event_id) == "FREE"
    assert _count(database_url, StripeEvent) == 0


@db
def test_a_delayed_payment_counts_when_it_clears(sign_in: SignIn, client: TestClient) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]

    assert pay(client, event_id, payment_status="unpaid").status_code == 200
    assert _plan(ada, event_id) == "FREE"

    data = checkout_session(event_id, payment_intent="pi_cs_test_1")
    assert deliver(client, "checkout.session.async_payment_succeeded", data).status_code == 200
    assert _plan(ada, event_id) == "PASS"


@db
def test_sessions_that_are_not_an_event_pass_are_ignored(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    other = checkout_session(event_id) | {"metadata": {}}
    mismatched = checkout_session(event_id) | {"client_reference_id": str(uuid.uuid4())}
    unknown_event = checkout_session(str(uuid.uuid4()))

    for data in (other, mismatched, unknown_event):
        assert deliver(client, "checkout.session.completed", data).status_code == 200
    assert deliver(client, "customer.created", {"id": "cus_1"}).status_code == 200

    assert _plan(ada, event_id) == "FREE"
    assert _count(database_url, Payment) == 0


@db
def test_a_malformed_event_is_refused_so_stripe_retries(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    data = checkout_session(event_id)
    del data["payment_status"]

    assert deliver(client, "checkout.session.completed", data).status_code == 400
    assert _count(database_url, StripeEvent) == 0  # rolled back with the rest
    body = json.dumps({"no": "event"}).encode()
    assert post(client, body, signature(body)).status_code == 400


@db
def test_a_payment_after_the_list_is_locked_in_is_logged_but_not_applied(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = frozen_event(ada)

    assert pay(client, event_id).status_code == 200

    assert _plan(ada, event_id) == "FREE"
    assert _payment_records(database_url, event_id) == [
        (
            "payment.received",
            {"plan": "PASS", "amount": PASS_PRICE, "currency": "usd", "applied": False},
        ),
    ]


@db
def test_a_full_refund_before_the_freeze_puts_the_event_back_on_free(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    pay(client, event_id, payment_intent="pi_1")

    assert deliver(client, "charge.refunded", charge_refunded("pi_1", 400)).status_code == 200
    assert _plan(ada, event_id) == "PASS"  # a partial refund keeps the pass
    assert deliver(client, "charge.refunded", charge_refunded("pi_1", PASS_PRICE)).is_success
    assert deliver(client, "charge.refunded", charge_refunded("pi_1", 400)).is_success  # late

    assert _plan(ada, event_id) == "FREE"
    assert _payment_records(database_url, event_id)[2:] == [
        ("payment.refunded", {"amount": 400, "currency": "usd", "full": False}),
        ("payment.refunded", {"amount": 500, "currency": "usd", "full": True}),
        ("plan.changed", {"plan": "FREE"}),
    ]


@db
def test_a_refund_after_the_freeze_is_logged_and_the_plan_stays(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 1_500)
    pay(client, event_id, payment_intent="pi_1")
    assert ada.post(f"/events/{event_id}/entries/freeze").status_code == 200

    assert deliver(client, "charge.refunded", charge_refunded("pi_1", PASS_PRICE)).is_success

    assert _plan(ada, event_id) == "PASS"
    assert _payment_records(database_url, event_id)[-1] == (
        "payment.refunded",
        {"amount": PASS_PRICE, "currency": "usd", "full": True},
    )


@db
def test_refunding_a_second_payment_keeps_the_pass_the_first_paid_for(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    pay(client, event_id, "cs_first", payment_intent="pi_first")
    pay(client, event_id, "cs_twice", payment_intent="pi_twice")  # paid in a second tab

    assert deliver(client, "charge.refunded", charge_refunded("pi_twice", PASS_PRICE)).is_success

    assert _plan(ada, event_id) == "PASS"
    records = _payment_records(database_url, event_id)
    assert [p.get("applied") for t, p in records if t == "payment.received"] == [True, False]


@db
def test_chargebacks_are_logged_and_unknown_payments_ignored(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    pay(client, event_id, payment_intent="pi_1")

    assert deliver(client, "charge.dispute.created", dispute("pi_1")).status_code == 200
    assert deliver(client, "charge.dispute.created", dispute("pi_elsewhere")).status_code == 200
    assert deliver(client, "charge.refunded", charge_refunded("pi_elsewhere", 1)).is_success

    assert _payment_records(database_url, event_id)[-1] == (
        "payment.disputed",
        {"amount": PASS_PRICE, "currency": "usd"},
    )
    assert _plan(ada, event_id) == "PASS"


@db
def test_the_audit_chain_still_verifies_with_payments_in_it(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    pay(client, event_id, payment_intent="pi_1")
    deliver(client, "charge.refunded", charge_refunded("pi_1", PASS_PRICE))

    async def records() -> list[AuditRecord]:
        engine = create_engine(database_url)
        async with create_sessionmaker(engine)() as session:
            found = await AuditRepository(session, uuid.UUID(event_id)).records()
        await engine.dispose()
        return found

    verify_chain(uuid.UUID(event_id), asyncio.run(records()))


@db
def test_a_payment_landing_during_the_freeze_waits_its_turn(
    sign_in: SignIn, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 1_500)  # over Free: it freezes only if the payment lands first
    stripe_event = json.loads(event_body("checkout.session.completed", checkout_session(event_id)))

    async def race() -> tuple[int, str]:
        engine = create_engine(database_url)
        make_session = create_sessionmaker(engine)
        async with make_session() as session:
            owner = await AccountRepository(session).get_or_create("ada@example.com")

        async def freeze() -> int:
            async with make_session() as session:
                events = EventService(session, owner, Outbox(), "http://app", FakeClock())
                try:
                    await EntryService(session, events, FakeClock()).freeze(uuid.UUID(event_id))
                except PlanLimitExceededError:
                    return 402
                return 200

        async def webhook() -> None:
            async with make_session() as session:
                await PaymentWebhooks(session, FakeClock(), FakeGateway()).handle(stripe_event)

        status, _ = await asyncio.wait_for(asyncio.gather(freeze(), webhook()), timeout=20)
        await engine.dispose()
        return status, _plan(ada, event_id)

    status, plan = asyncio.run(race())
    assert status in (200, 402)
    assert plan == "PASS"
    records = _payment_records(database_url, event_id)
    applied = [payload["applied"] for type_, payload in records if type_ == "payment.received"]
    assert applied == [True]  # either order, the pass applies: a 402 freeze froze nothing


@db
def test_buying_again_returns_to_the_open_payment_page(
    sign_in: SignIn, payment_gateway: FakeGateway, clock: FakeClock
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 1_500)
    first = ada.post(f"/events/{event_id}/checkout").json()["url"]

    clock.advance(timedelta(minutes=24))  # another tab, a reload: still payable
    assert ada.post(f"/events/{event_id}/checkout").json()["url"] == first
    assert len(payment_gateway.requests) == 1

    clock.advance(timedelta(minutes=2))  # under five minutes left: a fresh one
    second = ada.post(f"/events/{event_id}/checkout").json()["url"]
    assert second != first
    assert len(payment_gateway.requests) == 2


@db
def test_a_refund_arriving_before_its_payment_is_retried_after_it(
    sign_in: SignIn, client: TestClient, database_url: str, payment_gateway: FakeGateway
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    payment_gateway.event_passes.add("pi_1")
    refund = event_body("charge.refunded", charge_refunded("pi_1", PASS_PRICE), "evt_refund")

    early = post(client, refund, signature(refund))
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "payment_not_recorded"
    assert _count(database_url, StripeEvent) == 0  # so Stripe's retry is handled

    pay(client, event_id, payment_intent="pi_1")
    assert _plan(ada, event_id) == "PASS"
    assert post(client, refund, signature(refund)).status_code == 200  # the retry
    assert _plan(ada, event_id) == "FREE"


@db
def test_refunding_a_payment_that_wasnt_applied_leaves_a_granted_plan(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    set_plan(database_url, event_id)  # granted, say as a comp
    pay(client, event_id, payment_intent="pi_1")  # paid as well: logged, not applied

    assert deliver(client, "charge.refunded", charge_refunded("pi_1", PASS_PRICE)).is_success

    assert _plan(ada, event_id) == "PASS"
