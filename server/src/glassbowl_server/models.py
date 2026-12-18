"""Database tables. Migrations in ``server/migrations`` must match these."""

import datetime as dt
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from glassbowl_server.db import Base


class Role(StrEnum):
    OWNER = "owner"
    OPERATOR = "operator"


class Plan(StrEnum):
    """An event's plan; what each allows is in ``rules/plans.py``."""

    FREE = "FREE"
    PASS = "PASS"
    CUSTOM = "CUSTOM"


def _timestamp() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Account(Base):
    """An organiser or operator, identified by email. Created on first sign-in or invitation."""

    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    created_at: Mapped[datetime] = _timestamp()
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When it first used a sign-in link, proving it owns ``email``; unset for an invited
    account that hasn't signed in yet."""


class SignInToken(Base):
    """One sign-in request: a one-time link and a one-time code, sent in the same email. Only
    hashes of the two are stored. Using either sets ``used_at``, which spends both."""

    __tablename__ = "sign_in_tokens"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    code_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    """SHA-256 of the code, salted with ``token_hash`` (``services/auth.py``)."""
    code_attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    """Codes tried against this row, right or wrong; at the limit, the row is spent."""


class Session(Base):
    """A signed-in browser. Only the SHA-256 of the cookie value is stored."""

    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _timestamp()


class Event(Base):
    """An organiser's raffle event: the tenant boundary for everything drawn in it."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("(frozen_at IS NULL) = (pool_root IS NULL)", name="frozen_with_root"),
        CheckConstraint("plan IN ('FREE', 'PASS', 'CUSTOM')", name="plan_known"),
        CheckConstraint(
            "(plan = 'CUSTOM') = (entry_limit IS NOT NULL)"
            " AND (entry_limit IS NULL OR entry_limit BETWEEN 1 AND 20000)",
            name="entry_limit_for_custom",
        ),
        CheckConstraint(
            "(frozen_at IS NULL) = (live_until IS NULL)", name="frozen_with_live_until"
        ),
        CheckConstraint("retention_days BETWEEN 0 AND 365", name="retention_days_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    date: Mapped[dt.date | None] = mapped_column(Date)
    """The day the event happens, in its time zone."""
    time_zone: Mapped[str | None] = mapped_column(String(64))
    """IANA name, e.g. ``Asia/Manila``."""
    organiser: Mapped[str | None] = mapped_column(String(200))
    """Who runs the draw, as shown publicly on the audit page."""
    created_at: Mapped[datetime] = _timestamp()
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the entry list was frozen; after that it can't change (enforced by a trigger)."""
    pool_root: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    """Merkle root of the frozen list, set together with ``frozen_at``."""
    plan: Mapped[Plan] = mapped_column(
        Enum(
            Plan,
            native_enum=False,
            length=6,
            values_callable=lambda plans: [p.value for p in plans],
        ),
        server_default=Plan.FREE.value,
    )
    """Bound to the event; it can't change once the list is frozen (enforced by a trigger)."""
    entry_limit: Mapped[int | None] = mapped_column(Integer)
    """A custom plan's entry limit; set only for ``CUSTOM``."""
    live_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Until when it counts as a live event, for Free's live events per account; fixed at the
    freeze, set with ``frozen_at`` (see ``plans.live_until``)."""
    retention_days: Mapped[int] = mapped_column(Integer, server_default="30")
    """How many days after the event its entries' private columns are kept (see
    ``rules/retention.py``)."""
    private_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the retention sweep cleared the private columns; reset by a new import."""


class EventMember(Base):
    """An account's role on one event. Every event has at most one owner (none once the owner
    deletes their account)."""

    __tablename__ = "event_members"
    __table_args__ = (
        Index(
            "uq_event_members_one_owner",
            "event_id",
            unique=True,
            postgresql_where=text("role = 'owner'"),
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="event_role", values_callable=lambda roles: [r.value for r in roles])
    )
    created_at: Mapped[datetime] = _timestamp()
    invite_email_failed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """Whether the latest invite email to this operator failed to send; the invite stands."""


class AuditEvent(Base):
    """One record of an event's hash-chained audit log (see ``audit/chain.py``).

    Append-only: a trigger rejects UPDATE, DELETE and TRUNCATE for every database user, and the
    app's role has only SELECT and INSERT. The event can't be deleted while it has records.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("seq >= 1", name="seq_positive"),
        CheckConstraint("octet_length(prev_hash) = 32", name="prev_hash_32_bytes"),
        CheckConstraint("octet_length(hash) = 32", name="hash_32_bytes"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    type: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    prev_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)


class Entry(Base):
    """One row of an event's entry list, in list order.

    ``private`` holds every column but the ID (the label included) and ``private_hash`` its
    SHA-256 as used in the Merkle leaf, so the pool root can be recomputed even after the private
    columns are deleted under the retention rule. Once the event is frozen, a trigger rejects any
    change to its entries.
    """

    __tablename__ = "entries"
    __table_args__ = (
        UniqueConstraint("event_id", "public_id"),
        CheckConstraint("position >= 0", name="position_not_negative"),
        CheckConstraint("char_length(private_hash) = 64", name="private_hash_hex"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    public_id: Mapped[str] = mapped_column(String(200))
    label: Mapped[str | None] = mapped_column(String(500))
    private: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    private_hash: Mapped[str] = mapped_column(String(64))
    source_row: Mapped[int] = mapped_column(Integer)
    """The row (CSV, sheet) or line (TXT, paste) the entry came from, for the ID-to-row export."""


class Round(Base):
    """A round's settings. They can change until the round's first batch is committed."""

    __tablename__ = "rounds"
    __table_args__ = (
        CheckConstraint("number >= 1", name="number_positive"),
        CheckConstraint("winners >= 1", name="winners_positive"),
        CheckConstraint("batch_size >= 1", name="batch_size_positive"),
        CheckConstraint("alternates >= 0", name="alternates_not_negative"),
        CheckConstraint("prior_winners IN ('EXCLUDE', 'INCLUDE')", name="prior_winners_known"),
        CheckConstraint("reveal_mode IN ('batch', 'one')", name="reveal_mode_known"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), primary_key=True
    )
    number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    prize: Mapped[str] = mapped_column(String(200))
    winners: Mapped[int] = mapped_column(Integer)
    """How many winners the round draws in total, over as many batches as it takes."""
    batch_size: Mapped[int] = mapped_column(Integer)
    alternates: Mapped[int] = mapped_column(Integer)
    prior_winners: Mapped[str] = mapped_column(String(7))
    live_view: Mapped[bool] = mapped_column(Boolean)
    reveal_mode: Mapped[str] = mapped_column(String(5), server_default="batch")
    """How the presenter shows each batch unless the operator picks otherwise: ``batch`` (the
    whole batch, up to 10 a screen) or ``one`` (one winner at a time). Presenting only: it
    changes nothing about who wins, so it isn't in the audit log."""
    created_at: Mapped[datetime] = _timestamp()


class PendingBatch(Base):
    """A committed batch waiting for its drand round. The resolver removes the row in the same
    transaction that logs the reveal (or the void), which is what makes resolving exactly-once."""

    __tablename__ = "pending_batches"

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), primary_key=True
    )
    round: Mapped[int] = mapped_column(Integer)
    batch: Mapped[int] = mapped_column(Integer)
    beacon_round: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Payment(Base):
    """An Event Pass paid through Polar, one row per order: the webhook inserts it once, however
    often Polar delivers ``order.paid``. Private: the public audit log carries only the amount
    and the pass."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        CheckConstraint("refunded BETWEEN 0 AND amount", name="refunded_within_amount"),
    )

    order_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    """Polar's order: what its refund and dispute events name the payment by."""
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), index=True
    )
    checkout_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    """The checkout session the order came from."""
    amount: Mapped[int] = mapped_column(Integer)
    """What the organiser paid, tax included, in the currency's smallest unit (cents for US$)."""
    currency: Mapped[str] = mapped_column(String(3))
    refunded: Mapped[int] = mapped_column(Integer, server_default="0")
    """How much has been refunded so far, in the same unit."""
    applied: Mapped[bool] = mapped_column(Boolean)
    """Whether this payment put the event on the pass. Only a refund of one that did takes the
    pass away again."""
    created_at: Mapped[datetime] = _timestamp()


class OpenCheckout(Base):
    """The checkout session an event's owner was last sent to, while it can still be paid: a
    second "Buy" (another tab, a reload) goes back to it instead of opening a second payment."""

    __tablename__ = "open_checkouts"

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="RESTRICT"), primary_key=True
    )
    checkout_id: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(String(2048))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HandledWebhook(Base):
    """Polar webhook deliveries already handled, by ``webhook-id``, so a redelivery changes
    nothing. Inserted in the same transaction as the delivery's effects: if they fail, Polar's
    retry runs them again."""

    __tablename__ = "handled_webhooks"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = _timestamp()


class EventLogo(Base):
    """A paid event's logo for the presenter window, instead of the "Powered by Glassbowl"
    badge (see ``rules/logos.py``). Its own table, so loading an event never loads the bytes."""

    __tablename__ = "event_logos"
    __table_args__ = (
        CheckConstraint("content_type IN ('image/png', 'image/svg+xml')", name="type_known"),
        CheckConstraint("octet_length(digest) = 32", name="digest_32_bytes"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), primary_key=True
    )
    content_type: Mapped[str] = mapped_column(String(20))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    digest: Mapped[bytes] = mapped_column(LargeBinary(32))
    """SHA-256 of ``data``: the public URL names it, so a new logo is a new URL and each can be
    cached for good."""
    uploaded_at: Mapped[datetime] = _timestamp()
