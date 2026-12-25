"""Deterministic selection from referee-offered actions."""

from foursouls.engine.observation import Observation
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    BuyTreasureDeck,
    Command,
    DeclareAttack,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)


def choose(
    view: Observation,
    preferred: tuple[type[Command], ...],
) -> Command:
    commands = tuple(action.command for action in view.actions)
    if view.decision is not None and commands:
        return commands[0]
    # A declared attack or purchase offers nothing but its choices.
    choices = (AttackMonster, AttackMonsterDeck, BuyShop, BuyTreasureDeck)
    for kind in (*_priority(view), *preferred, *choices, PassPriority):
        for command in commands:
            if isinstance(command, kind) and _usable(command):
                return command
    raise ValueError("policy has no supported offered command")


def _priority(view: Observation) -> tuple[type[Command], ...]:
    forced = (AttackMonsterDeck,) if view.forced_deck_attack else ()
    declare = (DeclareAttack,) if view.forced_deck_attack else ()
    return (PlaceRevealedMonster, *forced, *declare)


def _usable(command: Command) -> bool:
    return not isinstance(command, PlayLoot) or command.card_ref.card_id is not None
