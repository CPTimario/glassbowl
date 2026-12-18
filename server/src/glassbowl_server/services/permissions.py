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
    MANAGE_ENTRIES = "upload or replace the entry list"
    LOCK_LIST = "lock the entry list"
    DRAW = "draw"
    REDRAW = "redraw a single winner"
    VOID = "void"
    DELETE_PRIVATE = "delete the list's private columns"


# Operators run the event with the owner (#90): everything but the event's details, its people,
# its plan, its logo and its private data, which stay the owner's.
_OPERATOR = frozenset(
    {
        Action.VIEW,
        Action.CONFIGURE_ROUNDS,
        Action.MANAGE_ENTRIES,
        Action.LOCK_LIST,
        Action.DRAW,
        Action.REDRAW,
        Action.VOID,
    }
)
ALLOWED: dict[Role, frozenset[Action]] = {
    Role.OWNER: frozenset(Action),
    Role.OPERATOR: _OPERATOR,
}


def require(role: Role, action: Action) -> None:
    if action not in ALLOWED[role]:
        raise ForbiddenError(f"an event {role.value} can't {action.value}")
