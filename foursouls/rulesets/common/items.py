from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.cards.treasures import TREASURE_REGISTRY, ItemActivation, TreasureDef
from foursouls.cards.validation import validate_item_ref
from foursouls.engine.cost_engine import CostEngine
from foursouls.engine.events import ItemActivated
from foursouls.engine.printed_sequence import PreparedInstruction, PrintedSequence
from foursouls.engine.target_resolver import pile_targets
from foursouls.model.abilities import AbilityContext, ItemCost
from foursouls.model.commands import ActivateItem
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.rolls import RollCategory, RollView
from foursouls.model.stack_metadata import (
    StackKind,
    StackMetadata,
    StackSourceKind,
)
from foursouls.model.target import (
    AnyTarget,
    ItemTarget,
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.bonus_souls import claim_bonus_souls
from foursouls.rulesets.common.item_payment import (
    ItemPayment,
    advance_item_payment,
    can_select_items,
    commit_item_payment,
    item_cost_counts,
)

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState
    from foursouls.model.player_state import PlayerState
    from foursouls.model.refs import InstanceId


def acquire_treasure(game: Game, player_id: PlayerId, card: CardRef) -> None:
    player = game.state.get_player(player_id)
    player.gain_treasure(card)
    fire_on_enters_play(game, player_id, player.items[-1])


def acquire_trinket(game: Game, player_id: PlayerId, card: CardRef) -> None:
    """Move the resolving loot card into play without changing its physical ref."""
    from foursouls.cards.loot import is_trinket

    if not is_trinket(card.card_id):
        raise ValueError("only a registered trinket can enter from loot resolution")
    player = game.state.get_player(player_id)
    player.gain_treasure(card)
    fire_on_enters_play(game, player_id, player.items[-1])


def fire_on_enters_play(game: Game, player_id: PlayerId, item: ItemInPlay) -> None:
    """Call TreasureDef.on_enters_play for the given item, if defined."""
    from foursouls.cards.treasures import TREASURE_REGISTRY

    validate_item_ref(
        item.card_ref,
        location=f"{player_id}.item entry",
        allow_synthetic_cards=game.allow_synthetic_cards,
    )
    game.register_play_card("item", ItemTarget(player_id, item.card_ref))
    claim_bonus_souls(game, player_id)
    card_id = item.card_ref.card_id
    if card_id is None:
        return
    defn = TREASURE_REGISTRY.get(card_id)
    if defn is not None and defn.on_enters_play is not None:
        defn.on_enters_play(game, player_id)


def fire_on_start_of_turn(game: Game) -> None:
    """Call TreasureDef.on_start_of_turn for each item the active player controls."""
    from foursouls.cards.treasures import TREASURE_REGISTRY

    active_id = game.state.active_player_id
    for item in game.state.get_player(active_id).items:
        card_id = item.card_ref.card_id
        if card_id is None:
            continue
        defn = TREASURE_REGISTRY.get(card_id)
        if defn is not None and defn.on_start_of_turn is not None:
            defn.on_start_of_turn(game)


@dataclass(slots=True)
class EndRechargeEffect:
    player_id: PlayerId
    item: ItemInPlay

    def validate(self, ctx: GameState) -> bool:
        return any(item is self.item for item in ctx.get_player(self.player_id).items)

    def apply(self, ctx: GameState) -> None:
        self.item.untap()


def queue_end_recharges(game: Game) -> None:
    owner = game.state.active_player_id
    for item in game.state.get_player(owner).items:
        if item.recharge_on != "end_of_turn":
            continue
        source = game.register_play_card("item", ItemTarget(owner, item.card_ref))
        game.push_to_stack(
            controller_id=owner,
            metadata=StackMetadata(
                StackKind.TRIGGERED_ABILITY,
                StackSourceKind.ITEM,
                item.card_ref,
                zone_entry_id=source.zone_entry_id,
                ability_id="end_recharge",
            ),
            effect=EndRechargeEffect(owner, item),
            label="Recharge",
        )


_COSTS = CostEngine()


def _activation_targets(
    game: Game, activation: ItemActivation, rolls: tuple[RollView, ...]
) -> Iterator[AnyTarget | None]:
    if activation.cancellation_scope is not None:
        for item in game.stack.cancellable(activation.cancellation_scope):
            yield StackItemTarget(item.stack_id)
    elif activation.target_type in ("roll", "non_attack_roll"):
        for roll in rolls:
            if (
                activation.target_type == "roll"
                or roll.category is RollCategory.NON_ATTACK
            ):
                yield RollTarget(roll.stack_id)
    else:
        yield from _action_phase_targets(game, activation.target_type)


def _action_phase_targets(
    game: Game, target_type: str | None
) -> Iterator[AnyTarget | None]:
    others = {"opponent_item": _opponent_items, "other_player": _other_players}
    if target_type in others:
        yield from others[target_type](game)
        return
    if target_type == "discard":
        yield from pile_targets(game, "discard")
        return
    if target_type not in ("player", "player_or_monster"):
        yield None
        return
    yield from (PlayerTarget(pid) for pid in game.state.turn_order)
    if target_type == "player_or_monster" and game.zones is not None:
        for idx in game.zones.monster_slots.filled_indices():
            monster = game.zones.monster_slots.get(idx)
            if monster is not None and not monster.is_event:
                yield game.monster_target(idx)


def _other_players(game: Game) -> Iterator[PlayerTarget]:
    actor = game.priority.current()
    return (PlayerTarget(seat) for seat in game.state.turn_order if seat != actor)


def _opponent_items(game: Game) -> Iterator[ItemTarget]:
    actor = game.priority.current()
    for seat in game.state.turn_order:
        if seat == actor:
            continue
        for item in game.state.get_player(seat).items:
            source = game.zone_identities.active_source(item.card_ref, zone="item")
            if not item.eternal and source is not None:
                yield ItemTarget(seat, item.card_ref, source.zone_entry_id)


def item_activation_commands(
    game: Game, rolls: tuple[RollView, ...]
) -> Iterator[ActivateItem]:
    if game.zones is None:
        return
    player = game.state.get_player(game.priority.current())
    for item in player.items:
        definition = (
            TREASURE_REGISTRY.get(item.card_ref.card_id)
            if item.card_ref.card_id
            else None
        )
        if definition is not None:
            yield from _item_commands(game, player, item, definition, rolls)


def _scalar_costs(activation: ItemActivation):
    return tuple(cost for cost in activation.costs if not isinstance(cost, ItemCost))


def _item_commands(
    game: Game,
    player: PlayerState,
    item: ItemInPlay,
    definition: TreasureDef,
    rolls: tuple[RollView, ...],
) -> Iterator[ActivateItem]:
    for activation in definition.activation_options():
        if not _COSTS.can_pay(player, item, _scalar_costs(activation)):
            continue
        if not can_select_items(game, player, item_cost_counts(activation.costs)):
            continue
        ability_id = activation.ability_id if definition.activations else None
        for target in _activation_targets(game, activation, rolls):
            yield ActivateItem(item.card_ref.instance_id, target, ability_id=ability_id)


def _commit_payment(
    game: Game,
    player: PlayerState,
    item: ItemInPlay,
    activation: ItemActivation,
    payment: ItemPayment | None,
) -> None:
    _COSTS.pay(player, item, _scalar_costs(activation))
    if payment is not None:
        commit_item_payment(game, payment)


def _prepare_activation(
    game: Game,
    instance_id: InstanceId,
    target: AnyTarget | None,
    ability_id: str | None,
):
    player = game.state.get_player(game.priority.current())
    item = next(
        (item for item in player.items if item.card_ref.instance_id == instance_id),
        None,
    )
    if item is None or item.card_ref.card_id is None:
        return None
    definition = TREASURE_REGISTRY.get(item.card_ref.card_id)
    activation = definition.activation(ability_id) if definition is not None else None
    if definition is None or activation is None or game.zones is None:
        return None
    return player, item, definition, activation


def _begin_payment(
    game: Game,
    command: ActivateItem,
    activation: ItemActivation,
    context: AbilityContext,
) -> bool:
    counts = item_cost_counts(activation.costs)
    if not any(counts):
        return False
    advance_item_payment(game, ItemPayment(command, context, *counts))
    return True


def on_activate_item(
    game: Game,
    command: ActivateItem,
    *,
    payment: ItemPayment | None = None,
) -> None:
    """Commit an authorized activation and place its captured execution."""
    from foursouls.rulesets.common.effects import (
        DestroyItemEffect,
        TreasureActivateEffect,
    )
    from foursouls.rulesets.common.resources import Destruction

    acting_id = game.priority.current()
    instance_id, target = command.instance_id, command.target
    prepared = _prepare_activation(game, instance_id, target, command.ability_id)
    if prepared is None or game.zones is None:
        return
    player, item, defn, activation = prepared
    card_id = item.card_ref.card_id

    source_target = game.register_play_card(
        "item", ItemTarget(acting_id, item.card_ref)
    )
    item_source = game.zone_identities.active_source(item.card_ref, zone="item")
    assert item_source is not None
    context = game.capture_activation(
        item_source,
        controller=acting_id,
        target=source_target,
        selected_target=target,
        ability_id=activation.ability_id,
    )

    if payment is None and _begin_payment(game, command, activation, context):
        return

    inner = activation.make_effect(target, game)
    if isinstance(inner, PrintedSequence):
        effect = inner
    elif defn.tap_requires_source_destruction and activation.ability_id == "tap":
        destroy_source = DestroyItemEffect(
            acting_id,
            item.card_ref,
            game.zones.treasure_discard,
            zones=game.zones,
            target=source_target,
            zone_identities=game.zone_identities,
            on_remove=lambda ref: game.retire_play_card(ref, "item"),
            log=game.log,
        )
        effect = PrintedSequence(
            (
                PreparedInstruction(
                    "destroy_source",
                    Destruction(game, item.card_ref, destroy_source, acting_id),
                    invalid_is_noop=True,
                ),
                PreparedInstruction(
                    "tap_effect", inner, requires_previous_success=True
                ),
            )
        )
    else:
        effect = TreasureActivateEffect(
            player_id=acting_id,
            instance_id=instance_id,
            inner=inner,
            is_one_use=defn.is_one_use and activation.ability_id == "tap",
            treasure_discard=game.zones.treasure_discard,
            zones=game.zones,
            log=game.log,
            on_remove=lambda ref: game.retire_play_card(ref, "item"),
            source_entry_id=context.source.zone_entry_id,
            zone_identities=game.zone_identities,
        )

    _commit_payment(game, player, item, activation, payment)

    game.push_to_stack(
        controller_id=context.controller_id,
        metadata=StackMetadata(
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.ITEM,
            item.card_ref,
            zone_entry_id=context.source.zone_entry_id,
            ability_id=context.ability_id,
            ability_instance_id=context.ability_instance_id,
            activation_mode=activation.mode,
        ),
        effect=effect,
        context=context,
        label=defn.name,
    )
    game.emit(
        ItemActivated(
            player_id=acting_id,
            source=f"item:{card_id}",
        )
    )
    game.activate_next_trigger()
