"""Sign-in routes. The session lives in an HttpOnly cookie, never in JavaScript."""

import uuid

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, EmailStr

from glassbowl_server.api.deps import (
    SESSION_COOKIE,
    AuthServiceDep,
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
async def request_sign_in(body: SignInRequest, auth: AuthServiceDep) -> None:
    """Email a sign-in link. Always 202, so the answer doesn't reveal who has an account."""
    await auth.request_link(body.email)


@router.post("/auth/sign-in/complete")
async def complete_sign_in(
    body: SignInCompletion, auth: AuthServiceDep, settings: SettingsDep, response: Response
) -> AccountOut:
    signed_in = await auth.complete(body.token)
    response.set_cookie(
        SESSION_COOKIE,
        signed_in.session_token,
        max_age=int(settings.session_lifetime.total_seconds()),
        httponly=True,
        secure=settings.secure_cookies,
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
