"""Custom plans (#50): the service operator grants one with ``glassbowl-admin`` once its quote is
paid; organisers can't grant or change a plan."""

import asyncio
import io
import uuid
from collections.abc import Callable
from importlib.metadata import entry_points
from types import SimpleNamespace

import pytest
from fakes import FakeClock, SignIn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from paid import event_with
from sqlalchemy import make_url
from stripe_events import PASS_PRICE, charge_refunded, deliver, pay

from glassbowl_server import admin
from glassbowl_server.audit.chain import AuditRecord, verify_chain
from glassbowl_server.config import Settings
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.payments import StripeGateway
from glassbowl_server.repositories.audit import AuditRepository

REFERENCE = "in_1QxYzAbCdEfGhIjK"


def _admin(database_url: str, *argv: str, answer: str = "y") -> tuple[int, str, list[str]]:
    """Run ``glassbowl-admin argv``: its exit code, its output and the questions it asked."""
    out = io.StringIO()
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return answer

    settings = Settings(database_url=database_url, _env_file=None)
    code = asyncio.run(admin.run(list(argv), settings, out, ask=ask, clock=FakeClock()))
    return code, out.getvalue(), asked


def _records(database_url: str, event_id: str) -> list[AuditRecord]:
    async def read() -> list[AuditRecord]:
        engine = create_engine(database_url)
        async with create_sessionmaker(engine)() as session:
            found = await AuditRepository(session, uuid.UUID(event_id)).records()
        await engine.dispose()
        return found

    return asyncio.run(read())


@pytest.mark.db
def test_a_granted_custom_plan_lifts_the_limits_and_is_logged(
    sign_in: SignIn, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 3_500)  # over the Event Pass: contact, not checkout
    refused = ada.post(f"/events/{event_id}/entries/freeze")
    assert refused.status_code == 402
    assert refused.json()["error"]["details"]["lift"] == "contact"
    assert "we reply with a quote within one working day" in refused.json()["error"]["message"]

    code, out, asked = _admin(
        database_url, "grant", event_id, "--entries", "5000", "--reference", REFERENCE
    )
    assert code == 0, out
    assert "Owner:   ada@example.com" in out
    assert "Plan:    FREE" in out
    assert "Entries: 3,500, not locked in" in out
    assert asked == [f"Grant a custom plan of 5,000 entries, paid with {REFERENCE}? [y/N] "]
    assert "Granted: CUSTOM, 5,000 entries." in out

    event = ada.get(f"/events/{event_id}").json()
    assert (event["plan"], event["limits"]["entries"], event["limits"]["rounds"]) == (
        "CUSTOM",
        5000,
        None,
    )
    assert event["limits"]["logo"] and event["limits"]["operators"]

    records = _records(database_url, event_id)
    granted = [r for r in records if r.type == "plan.granted"]
    assert [r.payload for r in granted] == [
        {"plan": "CUSTOM", "entryLimit": 5000, "reference": REFERENCE}
    ]
    assert not [r for r in records if r.type == "plan.changed"]
    verify_chain(uuid.UUID(event_id), records)

    assert ada.post(f"/events/{event_id}/entries/freeze").status_code == 200


@pytest.mark.db
def test_granting_again_changes_the_limit(sign_in: SignIn, database_url: str) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 10)
    grant = ("grant", event_id, "--reference", REFERENCE, "--yes")
    assert _admin(database_url, *grant, "--entries", "5000")[0] == 0
    code, out, asked = _admin(database_url, *grant, "--entries", "8000")
    assert (code, asked) == (0, [])  # --yes: no question
    assert "Plan:    CUSTOM (5,000 entries)" in out
    assert ada.get(f"/events/{event_id}").json()["limits"]["entries"] == 8000
    # The same limit again, for a second payment: nothing changes but the payment is logged.
    other = "pi_3QxYzAbCdEfGhIjK"
    assert (
        _admin(database_url, "grant", event_id, "--reference", other, "--yes", "--entries", "8000")[
            0
        ]
        == 0
    )
    granted = [r.payload for r in _records(database_url, event_id) if r.type == "plan.granted"]
    assert granted == [
        {"plan": "CUSTOM", "entryLimit": 5000, "reference": REFERENCE},
        {"plan": "CUSTOM", "entryLimit": 8000, "reference": REFERENCE},
        {"plan": "CUSTOM", "entryLimit": 8000, "reference": other},
    ]


@pytest.mark.db
@pytest.mark.parametrize(
    "reference",
    [
        "in_1QxYzAbCdEfGhIjKlMnOpQrS",
        "pi_3QxYzAbCdEfGhIjK0aBcDeFg",
        "ch_3QxYzAbCdEfGhIjK0aBcDeFg",
        "py_3QxYzAbCdEfGhIjK0aBcDeFg",
        "cs_live_a1B2c3D4e5F6g7H8i9J0kLmNoPqRsTuVwXyZa1B2c3D4e5F6g7H8i9J0kLmNoPq",
        "cs_test_a11YYufWQzNY63zpQ6QSNRQhkUpVph4WRmzW0zWJO2znZKdVujZ0N0S22u",
    ],
)
def test_every_kind_of_stripe_payment_id_is_a_reference(
    sign_in: SignIn, database_url: str, reference: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 10)
    code, out, _ = _admin(
        database_url, "grant", event_id, "--entries", "5000", "--reference", reference, "--yes"
    )
    assert code == 0, out


@pytest.mark.db
def test_the_limit_cant_be_below_the_list(sign_in: SignIn, database_url: str) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 3_500)
    code, out, _ = _admin(
        database_url, "grant", event_id, "--entries", "3200", "--reference", REFERENCE, "--yes"
    )
    assert (code, "the list already has 3,500 entries" in out) == (1, True)


@pytest.mark.db
def test_refunding_an_earlier_pass_leaves_the_custom_plan(
    sign_in: SignIn, client: TestClient, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 10)
    assert pay(client, event_id, payment_intent="pi_pass").status_code == 200
    assert ada.get(f"/events/{event_id}").json()["plan"] == "PASS"
    grant = ("grant", event_id, "--entries", "5000", "--reference", REFERENCE, "--yes")
    assert _admin(database_url, *grant)[0] == 0

    refunded = deliver(client, "charge.refunded", charge_refunded("pi_pass", PASS_PRICE))
    assert refunded.status_code == 200
    assert ada.get(f"/events/{event_id}").json()["plan"] == "CUSTOM"
    types = [r.type for r in _records(database_url, event_id)]
    assert types[-2:] == ["plan.granted", "payment.refunded"]


@pytest.mark.db
def test_a_grant_is_refused_once_the_list_is_locked_in(sign_in: SignIn, database_url: str) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 10)
    assert ada.post(f"/events/{event_id}/entries/freeze").status_code == 200
    code, out, _ = _admin(
        database_url, "grant", event_id, "--entries", "5000", "--reference", REFERENCE
    )
    assert code == 1
    assert "locked in" in out
    assert "Refused: the entry list is frozen" in out
    assert ada.get(f"/events/{event_id}").json()["plan"] == "FREE"


@pytest.mark.db
@pytest.mark.parametrize(
    ("args", "says"),
    [
        (("--entries", "3000", "--reference", REFERENCE), "more than the Event Pass's 3,000"),
        (("--entries", "300", "--reference", REFERENCE), "more than the Event Pass's 3,000"),
        (("--entries", "20001", "--reference", REFERENCE), "entry limit of 1 to 20,000"),
        (("--entries", "5000", "--reference", "card 4242"), "Stripe invoice"),
        (("--entries", "5000", "--reference", "in_1"), "Stripe invoice"),
        (("--entries", "5000", "--reference", "cs_1234567890abc"), "Stripe invoice"),
    ],
)
def test_a_grant_with_a_bad_limit_or_reference_changes_nothing(
    sign_in: SignIn, database_url: str, args: tuple[str, ...], says: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 10)
    code, out, _ = _admin(database_url, "grant", event_id, *args, "--yes")
    assert code == 1
    assert says in out
    assert ada.get(f"/events/{event_id}").json()["plan"] == "FREE"
    assert not [r for r in _records(database_url, event_id) if r.type.startswith("plan.")]


@pytest.mark.db
def test_a_grant_not_confirmed_changes_nothing(sign_in: SignIn, database_url: str) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 10)
    code, out, _ = _admin(
        database_url, "grant", event_id, "--entries", "5000", "--reference", REFERENCE, answer=""
    )
    assert (code, out.splitlines()[-1]) == (1, "Nothing changed.")
    assert ada.get(f"/events/{event_id}").json()["plan"] == "FREE"

    def no_terminal(_: str) -> str:
        raise EOFError

    out_ = io.StringIO()
    settings = Settings(database_url=database_url, _env_file=None)
    argv = ["grant", event_id, "--entries", "5000", "--reference", REFERENCE]
    assert asyncio.run(admin.run(argv, settings, out_, ask=no_terminal)) == 1
    assert out_.getvalue().splitlines()[-1] == "Nothing changed."


@pytest.mark.db
def test_show_describes_the_event_and_an_unknown_one_is_refused(
    sign_in: SignIn, database_url: str
) -> None:
    ada = sign_in("ada@example.com")
    event_id = event_with(ada, 1_234, "Gala")
    code, out, asked = _admin(database_url, "show", event_id)
    assert (code, asked) == (0, [])
    host = make_url(database_url)
    assert out.splitlines() == [
        f"Database: {host.host}/{host.database}",
        f"Event:   Gala ({event_id})",
        "Owner:   ada@example.com",
        "Plan:    FREE",
        "Entries: 1,234, not locked in",
    ]
    code, out, _ = _admin(database_url, "show", str(uuid.uuid4()))
    assert (code, out.splitlines()[-1]) == (1, "Refused: no such event")
    assert host.password is None or host.password not in out


@pytest.mark.db
def test_organisers_cant_grant_or_change_a_plan(
    sign_in: SignIn, make_app: Callable[[], FastAPI]
) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Gala"}).json()["id"]
    for sent in ({"plan": "CUSTOM"}, {"entry_limit": 20000}, {"limits": {"entries": 20000}}):
        assert ada.patch(f"/events/{event_id}", json=sent).status_code == 422
        created = ada.post("/events", json={"name": "Fair", **sent})
        assert created.status_code == 422
    assert ada.get(f"/events/{event_id}").json()["plan"] == "FREE"

    # No route reaches a plan change but the signed Stripe webhook.
    paths = {getattr(route, "path", "") for route in make_app().routes}
    assert not [p for p in paths if "grant" in p or "plan" in p or "admin" in p]


def test_the_admin_command_is_installed() -> None:
    (found,) = entry_points(group="console_scripts", name="glassbowl-admin")
    assert found.value == "glassbowl_server.admin:main"


def test_the_admin_command_needs_a_command() -> None:
    with pytest.raises(SystemExit):
        asyncio.run(
            admin.run(
                [],
                Settings(database_url="postgresql+asyncpg://x@y/z", _env_file=None),
                io.StringIO(),
            )
        )


def test_only_an_event_pass_checkout_counts_as_one() -> None:
    gateway = StripeGateway("rk_test_x", "price_x")

    def stub(metadata: dict[str, str]) -> None:
        found = SimpleNamespace(metadata=metadata)
        retrieve = lambda *_: found  # noqa: E731
        gateway.client = SimpleNamespace(  # type: ignore[assignment]
            v1=SimpleNamespace(payment_intents=SimpleNamespace(retrieve=retrieve))
        )

    stub({"event_id": "e1", "plan": "PASS"})
    assert asyncio.run(gateway.is_event_pass("pi_1"))
    stub({"event_id": "e1"})  # a custom plan's invoice tagged with the event
    assert not asyncio.run(gateway.is_event_pass("pi_1"))
