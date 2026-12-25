from __future__ import annotations

from agents.policy import choose
from foursouls.engine.observation import Observation
from foursouls.model.commands import Command, DeclarePurchase, EndTurn, PlayLoot


def choose_command(view: Observation) -> Command:
    """Shop and loot policy."""
    return choose(
        view,
        (
            DeclarePurchase,
            PlayLoot,
            EndTurn,
        ),
    )
