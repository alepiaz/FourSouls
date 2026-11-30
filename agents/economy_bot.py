from __future__ import annotations

from agents.policy import choose
from foursouls.engine.observation import Observation
from foursouls.model.commands import BuyShop, Command, EndTurn, PlayLoot


def choose_command(view: Observation) -> Command:
    """Shop and loot policy."""
    return choose(
        view,
        (
            BuyShop,
            PlayLoot,
            EndTurn,
        ),
        roll_deck_combat=True,
    )
