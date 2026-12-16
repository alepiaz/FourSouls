from collections.abc import Callable

import pytest

from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import PlayerId


@pytest.fixture
def make_two_player_state() -> Callable[[], GameState]:
    def make_state() -> GameState:
        p1 = PlayerState(player_id=PlayerId("P1"), max_hp=2, hp=2)
        p2 = PlayerState(player_id=PlayerId("P2"), max_hp=2, hp=2)
        return GameState.from_players([p1, p2], active_player_id=PlayerId("P1"))

    return make_state
