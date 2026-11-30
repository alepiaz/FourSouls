from __future__ import annotations

from agents.policy import choose
from foursouls.engine.observation import Observation
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    Command,
    EndTurn,
    RollCombat,
)


def choose_command(view: Observation) -> Command:
    """Combat-focused policy."""
    return choose(
        view,
        (
            RollCombat,
            AttackMonster,
            EndTurn,
            AttackMonsterDeck,
        ),
        roll_deck_combat=False,
    )
