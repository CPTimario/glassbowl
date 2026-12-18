"""Accounts, sign-in links and sessions: identity, which sits above any one tenant."""

import uuid
from datetime import datetime

from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import Account, EventMember, Session, SignInToken


class AccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create(self, email: str) -> Account:
        """The account for ``email`` (already normalised), created if it's new. Safe under races."""
        await self.session.execute(
            insert(Account).values(id=uuid.uuid4(), email=email).on_conflict_do_nothing()
        )
        return (await self.session.scalars(select(Account).where(Account.email == email))).one()

    async def lock(self, account_id: uuid.UUID) -> None:
        """Lock the account's row (``FOR UPDATE``) until the transaction ends. Deleting the
        account takes it first, then events and sign-in links; a freeze takes it before the event
        and a sign-in before its link, so none of them deadlock with a deletion."""
        await self.session.execute(
            select(Account.id).where(Account.id == account_id).with_for_update()
        )

    async def delete_unused_invite(self, account_id: uuid.UUID) -> str | None:
        """Delete an account that was only ever invited: never signed in and on no event any
        more. Returns its email if it was deleted, so its sign-in links can go too."""
        unused = (
            delete(Account)
            .where(
                Account.id == account_id,
                Account.verified_at.is_(None),
                ~exists().where(EventMember.account_id == account_id),
            )
            .returning(Account.email)
        )
        return (await self.session.execute(unused)).scalar_one_or_none()

    async def delete(self, account_id: uuid.UUID) -> None:
        """Delete the account: its sessions and event memberships go with it (ON DELETE CASCADE)."""
        await self.session.execute(delete(Account).where(Account.id == account_id))

    async def mark_verified(self, account_id: uuid.UUID, now: datetime) -> None:
        """Record that the account used a sign-in link, the first time it does."""
        await self.session.execute(
            update(Account)
            .where(Account.id == account_id, Account.verified_at.is_(None))
            .values(verified_at=now)
        )


class SignInTokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, token_hash: bytes, email: str, expires_at: datetime) -> None:
        self.session.add(SignInToken(token_hash=token_hash, email=email, expires_at=expires_at))
        await self.session.flush()

    async def email_for(self, token_hash: bytes, now: datetime) -> str | None:
        """The email of an unused, unexpired token, without using it or locking it."""
        return (
            await self.session.scalars(
                select(SignInToken.email).where(
                    SignInToken.token_hash == token_hash,
                    SignInToken.used_at.is_(None),
                    SignInToken.expires_at > now,
                )
            )
        ).one_or_none()

    async def use(self, token_hash: bytes, now: datetime) -> str | None:
        """Mark an unused, unexpired token as used and return its email; None if there's none.

        One UPDATE does both, so the same link can't be redeemed twice even concurrently.
        """
        result = await self.session.execute(
            update(SignInToken)
            .where(
                SignInToken.token_hash == token_hash,
                SignInToken.used_at.is_(None),
                SignInToken.expires_at > now,
            )
            .values(used_at=now)
            .returning(SignInToken.email)
        )
        return result.scalar_one_or_none()

    async def purge(self, now: datetime) -> int:
        """Delete the links used or expired by ``now``: they hold an email address in plain text
        and can't sign anyone in any more. Returns how many."""
        result = await self.session.execute(
            delete(SignInToken).where(
                or_(SignInToken.expires_at <= now, SignInToken.used_at.is_not(None))
            )
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]

    async def remove_for(self, email: str) -> None:
        await self.session.execute(delete(SignInToken).where(SignInToken.email == email))


class SessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, token_hash: bytes, account_id: uuid.UUID, expires_at: datetime) -> None:
        self.session.add(
            Session(token_hash=token_hash, account_id=account_id, expires_at=expires_at)
        )
        await self.session.flush()

    async def account_for(self, token_hash: bytes, now: datetime) -> Account | None:
        query = (
            select(Account)
            .join(Session, Session.account_id == Account.id)
            .where(Session.token_hash == token_hash, Session.expires_at > now)
        )
        return (await self.session.scalars(query)).one_or_none()

    async def remove(self, token_hash: bytes) -> None:
        await self.session.execute(delete(Session).where(Session.token_hash == token_hash))

    async def purge(self, now: datetime) -> int:
        """Delete the sessions expired by ``now``. Returns how many."""
        result = await self.session.execute(delete(Session).where(Session.expires_at <= now))
        return result.rowcount  # type: ignore[attr-defined, no-any-return]
