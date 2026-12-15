"""Live modifiers supplied by a player's controlled items."""

from collections.abc import Iterator
from typing import TypeVar

from foursouls.cards.loot import item_abilities
from foursouls.model.abilities import (
    LimitDamageTakenEffect,
    ModifyAttackRollEffect,
    ModifyControllerStatsEffect,
)
from foursouls.model.player_state import PlayerState

Effect = TypeVar(
    "Effect",
    LimitDamageTakenEffect,
    ModifyAttackRollEffect,
    ModifyControllerStatsEffect,
)


def _effects(player: PlayerState, effect_type: type[Effect]) -> Iterator[Effect]:
    for item in player.items:
        if item.card_ref.card_id is not None:
            for ability in item_abilities(item.card_ref.card_id):
                yield from (
                    effect
                    for effect in ability.effects
                    if isinstance(effect, effect_type)
                )


def attack_roll_modifier(player: PlayerState) -> int:
    return sum(effect.amount for effect in _effects(player, ModifyAttackRollEffect))


def player_attack(player: PlayerState) -> int:
    return (
        player.attack
        + player.attack_bonus
        + sum(
            effect.attack_delta
            for effect in _effects(player, ModifyControllerStatsEffect)
        )
    )


def player_max_hp(player: PlayerState) -> int:
    return player.max_hp + sum(
        effect.max_hp_delta for effect in _effects(player, ModifyControllerStatsEffect)
    )


def reconcile_player_max_hp(player: PlayerState) -> None:
    """Preserve marked damage when gaining capacity and discard excess on loss."""
    maximum = player_max_hp(player)
    previous = player.max_hp + player.applied_max_hp_delta
    if player.hp > 0:
        player.hp = min(maximum, player.hp + max(0, maximum - previous))
    player.applied_max_hp_delta = maximum - player.max_hp


def damage_cap(player: PlayerState) -> int:
    caps = [effect.maximum for effect in _effects(player, LimitDamageTakenEffect)]
    if player.damage_cap > 0:
        caps.append(player.damage_cap)
    return min(caps, default=0)
