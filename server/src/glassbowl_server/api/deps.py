"""Request dependencies: settings, the clock, email, the signed-in account and the services."""

from typing import Annotated

from fastapi import Cookie, Depends, Request

from glassbowl_server.clock import Clock
from glassbowl_server.config import Settings
from glassbowl_server.db import SessionDep
from glassbowl_server.email import EmailSender
from glassbowl_server.models import Account
from glassbowl_server.services.auth import AuthService
from glassbowl_server.services.events import EventService

SESSION_COOKIE = "glassbowl_session"


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def get_email_sender(request: Request) -> EmailSender:
    sender: EmailSender = request.app.state.email_sender
    return sender


SettingsDep = Annotated[Settings, Depends(get_settings)]
EmailDep = Annotated[EmailSender, Depends(get_email_sender)]
SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def get_auth_service(
    session: SessionDep,
    settings: SettingsDep,
    email: EmailDep,
    clock: Annotated[Clock, Depends(get_clock)],
) -> AuthService:
    return AuthService(session, settings, email, clock)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_account(auth: AuthServiceDep, session_token: SessionCookie = None) -> Account:
    return await auth.authenticate(session_token)


CurrentAccount = Annotated[Account, Depends(get_current_account)]


ClockDep = Annotated[Clock, Depends(get_clock)]


def get_event_service(
    session: SessionDep,
    account: CurrentAccount,
    email: EmailDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> EventService:
    return EventService(session, account, email, settings.app_url, clock)


EventServiceDep = Annotated[EventService, Depends(get_event_service)]
