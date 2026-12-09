from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.engine.continuation import Complete, WaitForDecision
from foursouls.engine.events import ItemVoteCast
from foursouls.engine.printed_sequence import apply_printed_instruction
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.abilities import DestroyItemEffect as DestroyItemDefinition
from foursouls.model.decisions import DecisionResult
from foursouls.model.target import ItemTarget, ItemVoteTarget, ShopItemTarget
from foursouls.rulesets.common.resources import Destruction

if TYPE_CHECKING:
    from foursouls.engine.continuation import (
        ExecutionFrame,
        InstructionOutcome,
        InterruptionResult,
    )
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState
    from foursouls.model.refs import PlayerId


def live_vote_item(item: ItemTarget | ShopItemTarget, game: Game) -> bool:
    if isinstance(item, ItemTarget):
        return TargetResolver(game.zone_identities).is_live_item(
            item, game, allow_eternal=True
        )
    return (
        game.zones is not None
        and 0 <= item.slot_index < len(game.zones.shop_slots)
        and game.zones.shop_slots.get(item.slot_index) == item.card_ref
    )


def _options(game: Game) -> tuple[ItemVoteTarget, ...]:
    choices = []
    for seat in game.state.turn_order:
        for item in game.state.get_player(seat).items:
            source = game.zone_identities.active_source(item.card_ref, zone="item")
            if source is not None:
                choices.append(
                    ItemVoteTarget(
                        ItemTarget(seat, item.card_ref, source.zone_entry_id)
                    )
                )
    if game.zones is not None:
        for index in game.zones.shop_slots.filled_indices():
            card = game.zones.shop_slots.get(index)
            if card is not None:
                choices.append(ItemVoteTarget(ShopItemTarget(index, card)))
    return tuple(choices)


def _recorded_ballots(frame: ExecutionFrame, game: Game) -> tuple[ItemVoteCast, ...]:
    return tuple(
        _ballot(frame.stack_id, entry.result.owner_id, entry.result.target.item, game)
        for entry in frame.received
        if entry.cursor == frame.cursor
        and isinstance(entry.result, DecisionResult)
        and isinstance(entry.result.target, ItemVoteTarget)
    )


def _ballot(
    stack_id: int, voter: PlayerId, item: ItemTarget | ShopItemTarget, game: Game
) -> ItemVoteCast:
    copy_number = (
        game.state.item_copy_number(item.player_id, item.card_ref)
        if isinstance(item, ItemTarget)
        else None
    )
    return ItemVoteCast(stack_id, voter, item, copy_number)


def pending_ballots(game: Game) -> tuple[ItemVoteCast, ...]:
    decision = game.pending_decision
    if decision is None or not any(
        isinstance(option, ItemVoteTarget) for option in decision.candidates
    ):
        return ()
    frame = next(
        (
            frame
            for frame in game.execution_frames()
            if frame.stack_id == decision.stack_id
        ),
        None,
    )
    return _recorded_ballots(frame, game) if frame is not None else ()


def resolve_item_vote(
    frame: ExecutionFrame, response: InterruptionResult | None, game: Game
) -> InstructionOutcome:
    ballots = _recorded_ballots(frame, game)
    if response is not None and ballots:
        game.log.append(ballots[-1])
    order = game.state.turn_order
    if len(ballots) < len(order):
        candidates = _options(game)
        if not candidates:
            return Complete(False)
        voter = order[
            (order.index(frame.context.controller_id) + len(ballots)) % len(order)
        ]
        decision = game.ability_engine.resolution_options(
            frame.context, voter, frame.stack_id, candidates
        )
        return WaitForDecision(decision)
    rankings = Counter(ballot.item for ballot in ballots).most_common(2)
    if len(rankings) == 2 and rankings[0][1] == rankings[1][1]:
        return Complete(False)
    winner = rankings[0][0]
    if isinstance(winner, ShopItemTarget):
        effect = Destruction(
            game,
            winner.card_ref,
            DestroyShopItem(game, winner),
            frame.context.controller_id,
        )
    else:
        effect = game.ability_engine.effect_registry.build(
            DestroyItemDefinition(),
            replace(frame.context, selected_targets=(winner,)),
            game,
        )
    if not effect.validate(game.state):
        return Complete(False)
    return apply_printed_instruction(effect, frame, game)


@dataclass(frozen=True, slots=True)
class DestroyShopItem:
    game: Game
    target: ShopItemTarget

    def validate(self, ctx: GameState) -> bool:
        card_id = self.target.card_ref.card_id
        definition = TREASURE_REGISTRY.get(card_id) if card_id is not None else None
        return live_vote_item(self.target, self.game) and not (
            definition and definition.eternal
        )

    def apply(self, ctx: GameState) -> None:
        zones = self.game.zones
        if zones is None:
            return
        index = self.target.slot_index
        exposed = zones.shop_slots.remove_top(index)
        zones.treasure_discard.add(self.target.card_ref)
        if exposed is None:
            self.game.pending_shop_refills.add(index)
