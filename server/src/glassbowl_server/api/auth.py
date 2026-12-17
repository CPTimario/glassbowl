"""Sign-in routes. The session lives in an HttpOnly cookie, never in JavaScript."""

import uuid

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, EmailStr

from glassbowl_server.api.deps import (
    SESSION_COOKIE,
    AuthServiceDep,
    ClientIp,
    CurrentAccount,
    RateLimitsDep,
    SessionCookie,
    SettingsDep,
)
from glassbowl_server.errors import RateLimitedError
from glassbowl_server.rate_limits import email_key
from glassbowl_server.services.auth import normalise_email

router = APIRouter(tags=["auth"])


class SignInRequest(BaseModel):
    email: EmailStr


class SignInCompletion(BaseModel):
    token: str


class AccountOut(BaseModel):
    id: uuid.UUID
    email: str


@router.post("/auth/sign-in", status_code=status.HTTP_202_ACCEPTED)
async def request_sign_in(
    body: SignInRequest, auth: AuthServiceDep, limits: RateLimitsDep, ip: ClientIp
) -> None:
    """Email a sign-in link. 202 whether or not the account exists. An inbox sent its share of
    links lately gets 202 without another, since the recent ones are there; 429 once the IP, or
    everyone together, has asked too often."""
    limits.sign_in_per_ip.hit(ip)  # first, so a refused IP can't use up an inbox's share
    try:
        limits.sign_in_per_email.hit(email_key(normalise_email(body.email)))
    except RateLimitedError:
        return
    limits.sign_in_overall.hit("all")
    await auth.request_link(body.email)


@router.post("/auth/sign-in/complete")
async def complete_sign_in(
    body: SignInCompletion, auth: AuthServiceDep, settings: SettingsDep, response: Response
) -> AccountOut:
    signed_in = await auth.complete(body.token)
    response.set_cookie(
        SESSION_COOKIE,
        signed_in.session_token,
        max_age=int(settings.auth.session_lifetime.total_seconds()),
        httponly=True,
        secure=settings.auth.secure_cookies,
        samesite="lax",
    )
    return AccountOut(id=signed_in.account.id, email=signed_in.account.email)


@router.post("/auth/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(
    auth: AuthServiceDep, response: Response, session_token: SessionCookie = None
) -> None:
    if session_token:
        await auth.sign_out(session_token)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me")
async def me(account: CurrentAccount) -> AccountOut:
    return AccountOut(id=account.id, email=account.email)
