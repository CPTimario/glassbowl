"""Who may do what on an event. Services call ``require`` before acting; routes don't decide."""

from enum import StrEnum

from glassbowl_server.errors import ForbiddenError
from glassbowl_server.models import Role


class Action(StrEnum):
    VIEW = "view"
    EDIT_EVENT = "edit the event"
    INVITE_OPERATORS = "invite operators"
    REMOVE_OPERATORS = "remove operators"
    BUY_PASS = "buy an Event Pass"
    CONFIGURE_ROUNDS = "configure rounds"
    DRAW = "draw"
    REDRAW = "redraw a single winner"
    VOID = "void"
    DELETE_PRIVATE = "delete the list's private columns"


_OPERATOR = frozenset({Action.VIEW, Action.DRAW, Action.REDRAW})
ALLOWED: dict[Role, frozenset[Action]] = {
    Role.OWNER: frozenset(Action),
    Role.OPERATOR: _OPERATOR,
}


def require(role: Role, action: Action) -> None:
    if action not in ALLOWED[role]:
        raise ForbiddenError(f"an event {role.value} can't {action.value}")
