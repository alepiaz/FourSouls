"""Deterministic selection from referee-offered actions."""

from foursouls.engine.observation import Observation
from foursouls.model.commands import (
    AttackMonsterDeck,
    Command,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
    RollCombat,
)


def choose(
    view: Observation, preferred: tuple[type[Command], ...], *, roll_deck_combat: bool
) -> Command:
    commands = tuple(action.command for action in view.actions)
    if view.decision is not None and commands:
        return commands[0]
    order = _priority(view, roll_deck_combat)
    for kind in (*order, *preferred, PassPriority):
        for command in commands:
            if isinstance(command, kind) and _usable(command):
                return command
    raise ValueError("policy has no supported offered command")


def _priority(view: Observation, roll_deck_combat: bool) -> tuple[type[Command], ...]:
    forced = (AttackMonsterDeck,) if view.forced_deck_attack else ()
    roll = (RollCombat,) if roll_deck_combat and view.combat_from_deck else ()
    return (PlaceRevealedMonster, *forced, *roll)


def _usable(command: Command) -> bool:
    return not isinstance(command, PlayLoot) or command.card_ref.card_id is not None
