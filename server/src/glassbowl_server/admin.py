"""The service operator's commands: ``glassbowl-admin``. Never reachable from the API.

Granting a custom plan (#50) happens here rather than behind an admin route, so there is no
endpoint to protect or to get wrong: whoever can run this already holds the database's
credentials. It connects with ``GLASSBOWL_DATABASE_URL`` as the app does, as the
``glassbowl_app`` role, so it can't touch the audit log beyond appending to it.

    uv run --env-file .env.production glassbowl-admin show EVENT_ID
    uv run --env-file .env.production glassbowl-admin grant EVENT_ID --entries 8000 \\
        --reference in_1Abc...

Every grant shows the event and asks for confirmation first (``--yes`` skips it).
"""

import argparse
import asyncio
import sys
import uuid
from collections.abc import Callable, Sequence
from typing import TextIO

from sqlalchemy import make_url

from glassbowl_server import plans
from glassbowl_server.clock import Clock, system_clock
from glassbowl_server.config import Settings
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.errors import DomainError, NotFoundError
from glassbowl_server.repositories.admin import EventOverview, event_overview
from glassbowl_server.services.plans import PlanService

Ask = Callable[[str], str]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="glassbowl-admin", description="Glassbowl's service-operator commands."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("show", help="show an event's plan, owner and list size")
    show.add_argument("event_id", type=uuid.UUID)
    grant = commands.add_parser(
        "grant", help="put an event on a custom plan, once its quote is paid"
    )
    grant.add_argument("event_id", type=uuid.UUID)
    grant.add_argument(
        "--entries",
        type=int,
        required=True,
        help=f"the plan's entry limit, up to {plans.CUSTOM_MAX_ENTRIES:,}",
    )
    grant.add_argument(
        "--reference",
        required=True,
        help="the Stripe invoice, payment or Checkout Session ID it was paid with",
    )
    grant.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    return parser


def _describe(event: EventOverview) -> str:
    limit = f" ({event.entry_limit:,} entries)" if event.entry_limit else ""
    frozen = "not locked in"
    if event.frozen_at:
        frozen = f"locked in {event.frozen_at:%Y-%m-%d %H:%M} UTC"
    return "\n".join(
        [
            f"Event:   {event.name} ({event.id})",
            f"Owner:   {event.owner}",
            f"Plan:    {event.plan.value}{limit}",
            f"Entries: {event.entries:,}, {frozen}",
        ]
    )


async def run(
    argv: Sequence[str],
    settings: Settings,
    out: TextIO,
    *,
    ask: Ask = input,
    clock: Clock = system_clock,
) -> int:
    """Run one command; 0 if it did what it says, 1 if it was refused or not confirmed."""
    args = _parser().parse_args(argv)
    url = make_url(str(settings.database_url))
    print(f"Database: {url.host}/{url.database}", file=out)  # which one, without the password
    engine = create_engine(str(settings.database_url))
    try:
        async with create_sessionmaker(engine)() as session:
            event = await event_overview(session, args.event_id)
            # Nothing held open while the operator reads and answers: grant locks and re-reads.
            await session.rollback()
            if event is None:
                raise NotFoundError("no such event")
            print(_describe(event), file=out)
            if args.command == "show":
                return 0
            if not args.yes and not _confirmed(ask, args.entries, args.reference):
                print("Nothing changed.", file=out)
                return 1
            granted = await PlanService(session, clock).grant(
                args.event_id, args.entries, args.reference
            )
            print(f"Granted: {granted.plan.value}, {granted.entry_limit:,} entries.", file=out)
            return 0
    except DomainError as error:
        print(f"Refused: {error.message}", file=out)
        return 1
    finally:
        await engine.dispose()


def _confirmed(ask: Ask, entries: int, reference: str) -> bool:
    question = f"Grant a custom plan of {entries:,} entries, paid with {reference}? [y/N] "
    try:
        return ask(question).strip().lower() in {"y", "yes"}
    except (EOFError, KeyboardInterrupt):  # no terminal, or Ctrl-C: the answer is no
        return False


def main() -> None:
    sys.exit(asyncio.run(run(sys.argv[1:], Settings(), sys.stdout)))
