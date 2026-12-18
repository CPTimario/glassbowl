"""Sign-in by emailed link, and sessions."""

import hashlib
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.clock import Clock
from glassbowl_server.config import Settings
from glassbowl_server.errors import (
    InvalidSignInLinkError,
    RateLimitedError,
    UnauthenticatedError,
)
from glassbowl_server.integrations import email_templates
from glassbowl_server.integrations.email import EmailSender
from glassbowl_server.models import Account
from glassbowl_server.rate_limits import RateLimits, email_key
from glassbowl_server.repositories.accounts import (
    AccountRepository,
    SessionRepository,
    SignInTokenRepository,
)


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


@dataclass(frozen=True)
class SignedIn:
    account: Account
    session_token: str
    """The cookie value; the database keeps only its hash."""


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        email: EmailSender,
        clock: Clock,
        limits: RateLimits,
    ) -> None:
        self.session = session
        self.settings = settings
        self.email = email
        self.clock = clock
        self.limits = limits
        self.accounts = AccountRepository(session)
        self.tokens = SignInTokenRepository(session)
        self.sessions = SessionRepository(session)

    async def request_link(self, email: str, ip: str) -> None:
        """Email a one-time sign-in link. Behaves the same whether or not the account exists.

        An inbox sent its share of links lately gets no more, silently, since the recent ones
        are there. Raises ``RateLimitedError`` once ``ip``, or everyone together, has asked too
        often."""
        email = normalise_email(email)
        self.limits.sign_in_per_ip.hit(ip)  # first, so a refused IP can't use up an inbox's share
        try:
            self.limits.sign_in_per_email.hit(email_key(email))
        except RateLimitedError:
            return
        self.limits.sign_in_overall.hit("all")
        token = secrets.token_urlsafe(32)
        expires_at = self.clock() + self.settings.auth.sign_in_link_lifetime
        await self.tokens.add(_hash(token), email, expires_at)
        await self.session.commit()
        link = f"{self.settings.app.url}/sign-in?{urlencode({'token': token})}"
        minutes = int(self.settings.auth.sign_in_link_lifetime.total_seconds() // 60)
        message = email_templates.sign_in_link(
            email_templates.SignInLink(email, link, minutes), self.settings.app.url
        )
        await self.email.send(message)

    async def complete(self, token: str) -> SignedIn:
        """Redeem a sign-in link: the account (created on first sign-in) and a new session."""
        now = self.clock()
        invalid = InvalidSignInLinkError("this sign-in link is invalid, used or expired")
        email = await self.tokens.email_for(_hash(token), now)
        if email is None:
            raise invalid
        # The account's lock before the link's, the order deleting the account takes them: a
        # deletion that commits first has removed the link, so using it below finds nothing.
        account = await self.accounts.get_or_create(email)
        await self.accounts.lock(account.id)
        if await self.tokens.use(_hash(token), now) is None:
            raise invalid
        await self.accounts.mark_verified(account.id, now)  # the link reached that inbox
        session_token = secrets.token_urlsafe(32)
        expires_at = now + self.settings.auth.session_lifetime
        await self.sessions.add(_hash(session_token), account.id, expires_at)
        await self.session.commit()
        return SignedIn(account, session_token)

    async def authenticate(self, session_token: str | None) -> Account:
        if session_token:
            account = await self.sessions.account_for(_hash(session_token), self.clock())
            if account is not None:
                return account
        raise UnauthenticatedError("sign in first")

    async def sign_out(self, session_token: str) -> None:
        await self.sessions.remove(_hash(session_token))
        await self.session.commit()
