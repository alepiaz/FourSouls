from __future__ import annotations

from typing import TYPE_CHECKING

from foursouls.cards.monsters import get_monster_def
from foursouls.engine.continuation import Complete, Stop, StopReason, WaitForDecision
from foursouls.engine.events import PileObserved
from foursouls.model.abilities import PileOperationEffect
from foursouls.model.decisions import DecisionResult
from foursouls.model.target import PileCardTarget

if TYPE_CHECKING:
    from foursouls.engine.continuation import ExecutionFrame, InterruptionResult
    from foursouls.engine.game_loop import Game
    from foursouls.model.refs import CardRef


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
            return _complete_search(definition, response, game)
        eligible = tuple(
            target
            for target in targets
            if not definition.card_ids or target.card_ref.card_id in definition.card_ids
        )
        return _choose(frame, eligible, definition.optional, game)

    return _reorder(cards, targets, frame, response, definition.optional, game)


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
    definition: PileOperationEffect, response: DecisionResult, game: Game
) -> Complete | Stop:
    zones = game.zones
    if zones is None:
        return Stop(StopReason.INVALID)
    target = response.target
    if isinstance(target, PileCardTarget):
        if not zones.take_into_holding(target, game.rng):
            return Stop(StopReason.INVALID)
        zones.move_held(target.card_ref.instance_id, definition.destination, game.rng)
    if definition.shuffle_after:
        zones.draw_source(definition.deck, game.rng).deck.shuffle(game.rng)
    return Complete(target is not None)
