from __future__ import annotations

from agents.policy import choose
from foursouls.engine.observation import Observation
from foursouls.model.commands import Command, EndTurn


def choose_command(view: Observation) -> Command:
    """Pass and end-turn policy."""
    return choose(view, (EndTurn,), roll_deck_combat=True)
