import pytest

from glassbowl_server.errors import ForbiddenError
from glassbowl_server.models import Role
from glassbowl_server.services.permissions import Action, require


@pytest.mark.parametrize("action", list(Action))
def test_the_owner_may_do_everything(action: Action) -> None:
    require(Role.OWNER, action)


@pytest.mark.parametrize("action", [Action.VIEW, Action.DRAW, Action.REDRAW])
def test_an_operator_views_draws_and_redraws(action: Action) -> None:
    require(Role.OPERATOR, action)


@pytest.mark.parametrize(
    "action",
    [Action.EDIT_EVENT, Action.INVITE_OPERATORS, Action.CONFIGURE_ROUNDS, Action.VOID],
)
def test_an_operator_may_not_set_up_or_void(action: Action) -> None:
    with pytest.raises(ForbiddenError):
        require(Role.OPERATOR, action)
