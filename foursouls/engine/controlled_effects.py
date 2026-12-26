"""Live modifiers supplied by a player's controlled items."""

from collections.abc import Iterator
from typing import TypeVar

from foursouls.cards.loot import item_abilities
from foursouls.model.abilities import (
    AttackRollOccurrenceCondition,
    ConditionDefinition,
    ControllerResourceEqualsCondition,
    LimitDamageTakenEffect,
    ModifyAttackRollEffect,
    ModifyControllerLimitsEffect,
    ModifyControllerStatsEffect,
    ModifyRollEffect,
    SourceCounterAtLeastCondition,
)
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.rolls import RollCategory

TREASURE_COST = 10

Effect = TypeVar(
    "Effect",
    LimitDamageTakenEffect,
    ModifyAttackRollEffect,
    ModifyControllerLimitsEffect,
    ModifyControllerStatsEffect,
    ModifyRollEffect,
)


def _effects(
    player: PlayerState,
    effect_type: type[Effect],
    *,
    attack_roll_ordinal: int | None = None,
) -> Iterator[Effect]:
    for item in player.items:
        if item.card_ref.card_id is not None:
            for ability in item_abilities(item.card_ref.card_id):
                if not all(
                    _continuous_condition_matches(
                        player, item, condition, attack_roll_ordinal
                    )
                    for condition in ability.conditions
                ):
                    continue
                yield from (
                    effect
                    for effect in ability.effects
                    if isinstance(effect, effect_type)
                )


def _continuous_condition_matches(
    player: PlayerState,
    item: ItemInPlay,
    condition: ConditionDefinition,
    attack_roll_ordinal: int | None,
) -> bool:
    if isinstance(condition, AttackRollOccurrenceCondition):
        if attack_roll_ordinal is None:
            return False
        if condition.every is None:
            return attack_roll_ordinal == 1
        return attack_roll_ordinal % condition.every == 0
    if isinstance(condition, SourceCounterAtLeastCondition):
        return item.counters.get(condition.counter, 0) >= condition.amount
    if not isinstance(condition, ControllerResourceEqualsCondition):
        return False
    current = len(player.hand) if condition.resource == "hand_size" else player.cents
    return current == condition.value


def attack_roll_modifier(player: PlayerState) -> int:
    return sum(effect.amount for effect in _effects(player, ModifyAttackRollEffect))


def roll_modifier(player: PlayerState, category: RollCategory) -> int:
    amount = sum(effect.amount for effect in _effects(player, ModifyRollEffect))
    if category is RollCategory.ATTACK:
        amount += attack_roll_modifier(player)
    return amount


def hand_limit(player: PlayerState) -> int:
    return max(
        0,
        10
        + sum(
            effect.hand_limit_delta
            for effect in _effects(player, ModifyControllerLimitsEffect)
        ),
    )


def loot_play_modifier(player: PlayerState) -> int:
    return sum(
        effect.loot_plays_delta
        for effect in _effects(player, ModifyControllerLimitsEffect)
    )


def attack_modifier(player: PlayerState) -> int:
    return sum(
        effect.attacks_delta
        for effect in _effects(player, ModifyControllerLimitsEffect)
    )


def purchase_limit(player: PlayerState) -> int:
    return max(
        0,
        1
        + sum(
            effect.purchases_delta
            for effect in _effects(player, ModifyControllerLimitsEffect)
        ),
    )


def shop_cost(player: PlayerState) -> int:
    """Price a shop item. The top card of the treasure deck costs TREASURE_COST."""
    return max(
        0,
        TREASURE_COST
        + sum(
            effect.shop_cost_delta
            for effect in _effects(player, ModifyControllerLimitsEffect)
        ),
    )


def player_attack(
    player: PlayerState, *, attack_roll_ordinal: int | None = None
) -> int:
    return (
        player.attack
        + player.attack_bonus
        + sum(
            effect.attack_delta
            for effect in _effects(
                player,
                ModifyControllerStatsEffect,
                attack_roll_ordinal=attack_roll_ordinal,
            )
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
