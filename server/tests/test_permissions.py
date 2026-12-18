import pytest

from glassbowl_server.errors import ForbiddenError
from glassbowl_server.models import Role
from glassbowl_server.services.permissions import Action, require


@pytest.mark.parametrize("action", list(Action))
def test_the_owner_may_do_everything(action: Action) -> None:
    require(Role.OWNER, action)


@pytest.mark.parametrize(
    "action",
    [
        Action.VIEW,
        Action.CONFIGURE_ROUNDS,
        Action.MANAGE_ENTRIES,
        Action.LOCK_LIST,
        Action.DRAW,
        Action.REDRAW,
        Action.VOID,
    ],
)
def test_an_operator_helps_run_the_event(action: Action) -> None:
    require(Role.OPERATOR, action)


@pytest.mark.parametrize(
    "action",
    [
        Action.EDIT_EVENT,
        Action.INVITE_OPERATORS,
        Action.REMOVE_OPERATORS,
        Action.BUY_PASS,
        Action.DELETE_PRIVATE,
    ],
)
def test_the_details_people_plan_and_private_data_stay_the_owners(action: Action) -> None:
    with pytest.raises(ForbiddenError):
        require(Role.OPERATOR, action)
