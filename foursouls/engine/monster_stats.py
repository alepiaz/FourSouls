"""Effective characteristics of a monster in its current incarnation."""

from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING

from foursouls.model.abilities import (
    ModifyArenaEvasionEffect,
    ModifyMonsterStatsStaticEffect,
    RestrictMonsterAttackEffect,
)
from foursouls.model.monster_in_play import MonsterInPlay

if TYPE_CHECKING:
    from foursouls.model.player_state import PlayerState


def can_attack_monster(attacker: "PlayerState", monster: MonsterInPlay) -> bool:
    return (
        not monster.is_event
        and monster.is_alive()
        and not any(
            isinstance(effect, RestrictMonsterAttackEffect)
            and len(attacker.hand) >= effect.minimum_attacker_hand_size
            for ability in monster.abilities
            for effect in ability.effects
        )
    )


def _modifiers(monster: MonsterInPlay) -> Iterator[ModifyMonsterStatsStaticEffect]:
    for ability in monster.abilities:
        for effect in ability.effects:
            if isinstance(effect, ModifyMonsterStatsStaticEffect):
                yield effect


def monster_max_hp(monster: MonsterInPlay) -> int:
    return monster.base_hp + sum(effect.max_hp_delta for effect in _modifiers(monster))


def monster_attack(monster: MonsterInPlay) -> int:
    return (
        monster.attack
        + monster.attack_bonus
        + sum(effect.attack_delta for effect in _modifiers(monster))
    )


def arena_evasion_delta(slots: Iterable[MonsterInPlay | None]) -> int:
    """Sum continuous evasion modifiers from the current face-up monsters."""
    return sum(
        effect.amount
        for monster in slots
        if monster is not None and not monster.is_event
        for ability in monster.abilities
        for effect in ability.effects
        if isinstance(effect, ModifyArenaEvasionEffect)
    )


def monster_evasion(monster: MonsterInPlay, *, arena_delta: int = 0) -> int:
    value = (
        monster.evade
        + monster.evade_bonus
        + sum(effect.evade_delta for effect in _modifiers(monster))
    )
    if monster.is_event:
        return value
    value += arena_delta
    # Anonymous scenario monsters may use out-of-range values to force a miss.
    if monster.card_ref.card_id is None:
        return value
    return max(1, min(6, value))
