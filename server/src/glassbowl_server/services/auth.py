"""Sign-in by an emailed link or code, and sessions."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.clock import Clock
from glassbowl_server.config import Settings
from glassbowl_server.errors import (
    InvalidSignInLinkError,
    RateLimitedError,
    SignInCodeExpiredError,
    SignInCodeSpentError,
    UnauthenticatedError,
    WrongSignInCodeError,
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


CODE_DIGITS = 6
CODE_ATTEMPTS = 5
"""Tries each code gets, right or wrong, before it's spent. The link sent with it still works."""


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _code_hash(key: bytes, token_hash: bytes, code: str) -> bytes:
    """The stored form of a code: an HMAC keyed with ``GB_AUTH_SIGN_IN_CODE_KEY``, which isn't in
    the database, so reading the table doesn't let anyone try the million codes offline. The row's
    token hash goes in too, so the same code in two rows hashes differently."""
    message = b"glassbowl sign-in code\x00" + token_hash + code.encode()
    return hmac.new(key, message, hashlib.sha256).digest()


def new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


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
        self.code_key = settings.auth.code_key()
        self.accounts = AccountRepository(session)
        self.tokens = SignInTokenRepository(session)
        self.sessions = SessionRepository(session)

    async def request_sign_in(self, email: str, ip: str) -> None:
        """Email a one-time sign-in link and code, either of which signs in once. Behaves the same
        whether or not the account exists. The new pair replaces any the address had.

        An inbox sent its share of emails lately gets no more, silently, since the recent ones
        are there (and its live code stays the one that works). Raises ``RateLimitedError`` once
        ``ip``, or everyone together, has asked too often."""
        email = normalise_email(email)
        self.limits.sign_in_per_ip.hit(ip)  # first, so a refused IP can't use up an inbox's share
        try:
            self.limits.sign_in_per_email.hit(email_key(email))
        except RateLimitedError:
            return
        self.limits.sign_in_overall.hit("all")
        token, code = secrets.token_urlsafe(32), new_code()
        token_hash = _hash(token)
        now = self.clock()
        await self.tokens.lock_email(email)  # concurrent requests take turns: one live row
        await self.tokens.cancel_for(email, now)
        expires_at = now + self.settings.auth.sign_in_link_lifetime
        code_hash = _code_hash(self.code_key, token_hash, code)
        await self.tokens.add(token_hash, code_hash, email, expires_at)
        await self.session.commit()
        link = f"{self.settings.app.url}/sign-in?{urlencode({'token': token})}"
        minutes = int(self.settings.auth.sign_in_link_lifetime.total_seconds() // 60)
        message = email_templates.sign_in_link(
            email_templates.SignInLink(email, link, code, minutes), self.settings.app.url
        )
        await self.email.send(message)

    async def complete(self, token: str) -> SignedIn:
        """Redeem a sign-in link: the account (created on first sign-in) and a new session."""
        now = self.clock()
        invalid = InvalidSignInLinkError("this sign-in link is invalid, used or expired")
        email = await self.tokens.email_for(_hash(token), now)
        if email is None:
            raise invalid
        return await self._sign_in(email, _hash(token), now, invalid)

    async def complete_with_code(self, email: str, code: str, ip: str) -> SignedIn:
        """Redeem a sign-in code, looked up by address and code together, never by code alone.

        Every try counts against the code's ``CODE_ATTEMPTS`` in its row; the last wrong one
        spends the code, though not the link emailed with it, which works until it's used or
        expires (guessing the code says nothing about the link). The answer depends only on
        whether the address has a live code, which asking for one gives any address, so it
        doesn't say whether an account exists. Raises ``RateLimitedError`` once ``ip`` has tried
        too many codes."""
        self.limits.sign_in_codes_per_ip.hit(ip)
        email = normalise_email(email)
        now = self.clock()
        expired = SignInCodeExpiredError("this code has expired or was replaced; ask for a new one")
        tries = await self.tokens.try_code(email, now, CODE_ATTEMPTS)
        if not tries:
            if await self.tokens.out_of_attempts(email, now, CODE_ATTEMPTS):
                raise self._spent()
            raise expired
        # Compare with every live row, in constant time, without stopping at a match.
        matched = [t.token_hash for t in tries if self._matches(t.code_hash, t.token_hash, code)]
        if not matched:
            attempts_left = CODE_ATTEMPTS - max(t.attempts for t in tries)
            await self.session.commit()  # the try counts; at the limit, try_code skips the row
            if attempts_left == 0:
                raise self._spent()
            raise WrongSignInCodeError(
                "that code isn't right; check the email and try again",
                {"attempts_left": attempts_left},
            )
        # The try is counted and the row's lock released before the account's is taken, the
        # order deleting an account takes them.
        await self.session.commit()
        return await self._sign_in(email, matched[0], now, expired)

    def _matches(self, code_hash: bytes, token_hash: bytes, code: str) -> bool:
        return hmac.compare_digest(code_hash, _code_hash(self.code_key, token_hash, code))

    @staticmethod
    def _spent() -> SignInCodeSpentError:
        return SignInCodeSpentError("too many wrong codes; ask for a new one")

    async def _sign_in(
        self, email: str, token_hash: bytes, now: datetime, invalid: UnauthenticatedError
    ) -> SignedIn:
        """Spend the row's link and code and open a session for ``email``'s account."""
        # The account's lock before the link's, the order deleting the account takes them: a
        # deletion that commits first has removed the link, so using it below finds nothing.
        account = await self.accounts.get_or_create(email)
        await self.accounts.lock(account.id)
        if await self.tokens.use(token_hash, now) is None:
            raise invalid
        await self.accounts.mark_verified(account.id, now)  # the email reached that inbox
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
