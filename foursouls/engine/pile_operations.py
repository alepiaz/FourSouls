from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from foursouls.cards.loot import item_characteristics
from foursouls.cards.monsters import get_monster_def
from foursouls.engine.continuation import Complete, Stop, StopReason, WaitForDecision
from foursouls.engine.events import ItemFound, PileObserved, TreasureWouldBeAcquired
from foursouls.model.abilities import PileOperationEffect
from foursouls.model.decisions import DecisionResult
from foursouls.model.target import PileCardTarget

if TYPE_CHECKING:
    from foursouls.engine.continuation import (
        ExecutionFrame,
        InstructionOutcome,
        InterruptionResult,
    )
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState
    from foursouls.model.refs import CardRef, PlayerId


@dataclass(frozen=True, slots=True)
class PileInstruction:
    """Run a pile operation where a card has no printed sequence, as on a die face."""

    definition: PileOperationEffect
    game: Game

    def validate(self, ctx: GameState) -> bool:
        return ctx is self.game.state and self.game.zones is not None

    def run_instruction(
        self,
        frame: ExecutionFrame,
        key: str,
        response: InterruptionResult | None,
    ) -> InstructionOutcome:
        outcome = resolve_pile_operation(self.definition, frame, response, self.game)
        if isinstance(outcome, WaitForDecision):
            return replace(outcome, resume=self.run_instruction)
        return outcome


def resolve_pile_operation(
    definition: PileOperationEffect,
    frame: ExecutionFrame,
    response: InterruptionResult | None,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    zones = game.zones
    if zones is None:
        return Stop(StopReason.INVALID)
    cards = zones.pile_cards(definition.deck, definition.pile)
    count = min(len(cards), definition.count or len(cards))
    window = tuple(reversed(cards[-count:])) if count else ()
    if response is None:
        viewer = (
            None if definition.operation == "reveal" else frame.context.controller_id
        )
        game.log.append(PileObserved(definition.deck, definition.pile, window, viewer))
    if definition.operation in ("look", "reveal"):
        return Complete(True)

    if definition.operation == "look_and_bottom":
        return _look_and_bottom(definition, frame, response, game, cards)
    return _resolve_choice(definition, frame, response, game, cards, window)


def _look_and_bottom(
    definition: PileOperationEffect,
    frame: ExecutionFrame,
    response: InterruptionResult | None,
    game: Game,
    cards: list[CardRef],
) -> Complete | Stop | WaitForDecision:
    if isinstance(response, DecisionResult):
        if response.target is None:
            return Complete(False)
        if not cards or response.target != PileCardTarget(
            definition.deck, "deck", 0, cards[-1]
        ):
            return Stop(StopReason.INVALID)
        cards.insert(0, cards.pop())
        return Complete(True)
    if not cards:
        return Complete(False)
    target = PileCardTarget(definition.deck, "deck", 0, cards[-1])
    return _choose(frame, (target,), definition.optional, game)


def _resolve_choice(
    definition: PileOperationEffect,
    frame: ExecutionFrame,
    response: InterruptionResult | None,
    game: Game,
    cards: list[CardRef],
    window: tuple[CardRef, ...],
) -> Complete | Stop | WaitForDecision:
    targets = tuple(
        PileCardTarget(definition.deck, definition.pile, index, card)
        for index, card in enumerate(window)
    )
    if definition.operation == "return_non_event_monsters":
        return _return_non_event_monsters(targets, frame, response, game)
    if definition.operation == "search":
        if isinstance(response, DecisionResult):
            return _complete_search(
                definition, response, game, frame.context.controller_id
            )
        eligible = tuple(
            target for target in targets if _is_wanted(definition, target.card_ref)
        )
        return _choose(frame, eligible, definition.optional, game)

    if definition.operation == "one_on_top":
        return _one_on_top(cards, targets, frame, response, game)
    return _reorder(cards, targets, frame, response, definition.optional, game)


def _is_wanted(definition: PileOperationEffect, card: CardRef) -> bool:
    if definition.guppy and not item_characteristics(card.card_id).is_guppy:
        return False
    return not definition.card_ids or card.card_id in definition.card_ids


def _return_non_event_monsters(
    targets: tuple[PileCardTarget, ...],
    frame: ExecutionFrame,
    response: InterruptionResult | None,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    zones = game.zones
    if zones is None:
        return Stop(StopReason.INVALID)
    eligible = _non_event_targets(targets, game)
    selected = _prior_picks(frame)
    selected_set = set(selected)
    if not selected_set.issubset(eligible):
        return Stop(StopReason.INVALID)
    remaining = tuple(target for target in eligible if target not in selected_set)
    finished = isinstance(response, DecisionResult) and response.target is None
    if remaining and not finished:
        return _choose(frame, remaining, True, game)
    if not zones.return_discard_to_top("monster", selected):
        return Stop(StopReason.INVALID)
    return Complete(True)


def _non_event_targets(
    targets: tuple[PileCardTarget, ...], game: Game
) -> tuple[PileCardTarget, ...]:
    return tuple(
        target
        for target in targets
        if not get_monster_def(
            target.card_ref.card_id,
            allow_synthetic_cards=game.allow_synthetic_cards,
        ).is_event
    )


def _reorder(
    cards: list[CardRef],
    targets: tuple[PileCardTarget, ...],
    frame: ExecutionFrame,
    response: InterruptionResult | None,
    optional: bool,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    if isinstance(response, DecisionResult) and response.target is None:
        return Complete(False)
    selected = _prior_picks(frame)
    selected_set = set(selected)
    if not selected_set.issubset(targets):
        return Stop(StopReason.INVALID)
    remaining = tuple(target for target in targets if target not in selected_set)
    if len(remaining) > 1:
        return _choose(frame, remaining, optional and not selected, game)
    if targets:
        cards[-len(targets) :] = [
            target.card_ref for target in reversed(selected + remaining)
        ]
    return Complete(True)


def _one_on_top(
    cards: list[CardRef],
    targets: tuple[PileCardTarget, ...],
    frame: ExecutionFrame,
    response: InterruptionResult | None,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    """Keep one of the cards on top and move the others to the bottom.

    No text gives these cards a new order, so they keep the one that they had.
    """
    if len(targets) > 1 and response is None:
        return _choose(frame, targets, False, game)
    if len(targets) > 1:
        chosen = response.target if isinstance(response, DecisionResult) else None
        if chosen not in targets:
            return Stop(StopReason.INVALID)
        rest = [target.card_ref for target in reversed(targets) if target != chosen]
        cards[:] = [*rest, *cards[: -len(targets)], chosen.card_ref]
    return Complete(True)


def _prior_picks(frame: ExecutionFrame) -> tuple[PileCardTarget, ...]:
    return tuple(
        entry.result.target
        for entry in frame.received
        if entry.cursor == frame.cursor
        and isinstance(entry.result, DecisionResult)
        and isinstance(entry.result.target, PileCardTarget)
    )


def _choose(
    frame: ExecutionFrame,
    candidates: tuple[PileCardTarget, ...],
    optional: bool,
    game: Game,
) -> WaitForDecision:
    return WaitForDecision(
        game.ability_engine.pile_decision(
            frame.context, frame.stack_id, candidates, optional=optional
        )
    )


def _complete_search(
    definition: PileOperationEffect,
    response: DecisionResult,
    game: Game,
    searcher: PlayerId,
) -> Complete | Stop:
    zones = game.zones
    if zones is None:
        return Stop(StopReason.INVALID)
    target = response.target
    if isinstance(target, PileCardTarget):
        if not zones.matches_pile_card(target):
            return Stop(StopReason.INVALID)
        if definition.destination == "gain":
            _gain_found(target, definition, game, searcher)
            return Complete(True)
        if not zones.take_into_holding(target, game.rng):
            return Stop(StopReason.INVALID)
        zones.move_held(target.card_ref.instance_id, definition.destination, game.rng)
    _shuffle_after(definition, game)
    return Complete(target is not None)


def _shuffle_after(definition: PileOperationEffect, game: Game) -> None:
    if definition.shuffle_after and game.zones is not None:
        game.zones.piles(definition.deck)[0].shuffle(game.rng)


def _gain_found(
    target: PileCardTarget,
    definition: PileOperationEffect,
    game: Game,
    player: PlayerId,
) -> None:
    """Give the found card to who searched, then shuffle the deck it came from.

    An effect that stops the gain leaves the card in the deck. One that adds more
    treasures gives none, because the search finds one card.
    """
    from foursouls.engine.replacement import resolve_inline_amount
    from foursouls.rulesets.common.items import acquire_treasure

    def commit(amount: int) -> None:
        zones = game.zones
        if amount > 0 and zones is not None:
            zones.take_into_holding(target, game.rng)
            del zones.holding[target.card_ref.instance_id]
            game.log.append(ItemFound(player, target.deck, target.card_ref))
            acquire_treasure(game, player, target.card_ref)
        _shuffle_after(definition, game)

    proposal = TreasureWouldBeAcquired(player, 1, "search", target.card_ref)
    resolve_inline_amount(game, proposal, player, commit)
