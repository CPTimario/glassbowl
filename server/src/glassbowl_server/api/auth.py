"""Sign-in routes. The session lives in an HttpOnly cookie, never in JavaScript."""

import uuid

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, EmailStr

from glassbowl_server.api.deps import (
    SESSION_COOKIE,
    AccountServiceDep,
    AuthServiceDep,
    ClientIp,
    CurrentAccount,
    SessionCookie,
    SettingsDep,
)

router = APIRouter(tags=["auth"])


class SignInRequest(BaseModel):
    email: EmailStr


class SignInCompletion(BaseModel):
    token: str


class AccountOut(BaseModel):
    id: uuid.UUID
    email: str


@router.post("/auth/sign-in", status_code=status.HTTP_202_ACCEPTED)
async def request_sign_in(body: SignInRequest, auth: AuthServiceDep, ip: ClientIp) -> None:
    """Email a sign-in link. 202 whether or not the account exists. An inbox sent its share of
    links lately gets 202 without another, since the recent ones are there; 429 once the IP, or
    everyone together, has asked too often."""
    await auth.request_link(body.email, ip)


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


class AccountDeletion(BaseModel):
    confirm: str
    """The account's email address, typed again."""


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    body: AccountDeletion, accounts: AccountServiceDep, response: Response
) -> None:
    """Delete the signed-in account. Events it owns stay as public records, without their
    private columns or operators. 422 unless ``confirm`` is the account's email address."""
    await accounts.delete(body.confirm)
    response.delete_cookie(SESSION_COOKIE)
