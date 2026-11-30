from __future__ import annotations

from agents.policy import choose
from foursouls.engine.observation import Observation
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    Command,
    DeclareAttack,
    EndTurn,
)


def choose_command(view: Observation) -> Command:
    """Combat-focused policy."""
    prefer_attack = any(action.face_up_target for action in view.actions)
    return choose(
        view,
        (
            *((DeclareAttack,) if prefer_attack else ()),
            AttackMonster,
            EndTurn,
            AttackMonsterDeck,
        ),
    )
