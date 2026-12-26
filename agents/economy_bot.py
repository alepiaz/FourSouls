from __future__ import annotations

from agents.policy import choose
from foursouls.engine.observation import Observation
from foursouls.model.commands import Command, DeclarePurchase, EndTurn, PlayLoot


def choose_command(view: Observation) -> Command:
    """Shop and loot policy."""
    cents = next(player.cents for player in view.players if player.seat == view.viewer)
    can_pay = any(
        isinstance(action.command, DeclarePurchase)
        and action.cost is not None
        and action.cost <= cents
        for action in view.actions
    )
    return choose(view, (*((DeclarePurchase,) if can_pay else ()), PlayLoot, EndTurn))
