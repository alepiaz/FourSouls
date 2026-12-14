from __future__ import annotations

from typing import TYPE_CHECKING

from foursouls.engine.continuation import Complete, Stop, StopReason, WaitForDecision
from foursouls.engine.events import HandObserved
from foursouls.model.decisions import DecisionResult
from foursouls.model.target import HandCardTarget, PlayerTarget
from foursouls.rulesets.common.bonus_souls import claim_bonus_souls_for_seats

if TYPE_CHECKING:
    from foursouls.engine.continuation import ExecutionFrame, InterruptionResult
    from foursouls.engine.game_loop import Game
    from foursouls.model.abilities import HandOperationDefinition
    from foursouls.model.refs import PlayerId
    from foursouls.model.target import AnyTarget


def resolve_hand_operation(
    definition: HandOperationDefinition,
    frame: ExecutionFrame,
    targets: tuple[AnyTarget, ...],
    response: InterruptionResult | None,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    controller = frame.context.controller_id
    if definition.operation == "rotate_left":
        state = game.state
        hands = tuple(
            (seat, tuple(state.get_player(seat).hand)) for seat in state.turn_order
        )
        for seat, cards in hands:
            state.get_player(state.next_player_id(seat)).hand[:] = cards
        claim_bonus_souls_for_seats(game, tuple(state.turn_order))
        return Complete(True)
    if definition.operation == "put_on_deck":
        return _put_on_deck(frame, controller, response, game)
    selected = targets[0] if targets else None
    if not isinstance(selected, PlayerTarget):
        return Stop(StopReason.INVALID)
    return _look_and_swap(frame, controller, selected.player_id, response, game)


def _hand_choice(
    frame: ExecutionFrame,
    chooser: PlayerId,
    hand_owner: PlayerId,
    game: Game,
    *,
    optional: bool = False,
) -> Complete | WaitForDecision:
    hand = game.state.get_player(hand_owner).hand
    if not hand:
        return Complete(False)
    return WaitForDecision(
        game.ability_engine.resolution_options(
            frame.context,
            chooser,
            frame.stack_id,
            tuple(HandCardTarget(hand_owner, card) for card in hand),
            optional=optional,
        )
    )


def _put_on_deck(
    frame: ExecutionFrame,
    controller: PlayerId,
    response: InterruptionResult | None,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    if game.zones is None:
        return Stop(StopReason.INVALID)
    if response is None:
        return _hand_choice(frame, controller, controller, game)
    if not isinstance(response, DecisionResult) or not isinstance(
        response.target, HandCardTarget
    ):
        return Complete(False)
    card = response.target.card_ref
    game.state.get_player(controller).hand.remove(card)
    game.zones.loot_deck.put_on_top(card)
    return Complete(True)


def _look_and_swap(
    frame: ExecutionFrame,
    controller: PlayerId,
    other: PlayerId,
    response: InterruptionResult | None,
    game: Game,
) -> Complete | WaitForDecision:
    own_hand = game.state.get_player(controller).hand
    other_hand = game.state.get_player(other).hand
    if response is None:
        game.log.append(HandObserved(other, tuple(other_hand), controller))
        if not own_hand or not other_hand or controller == other:
            return Complete(False)
        return _hand_choice(frame, controller, other, game, optional=True)
    if not isinstance(response, DecisionResult) or not isinstance(
        response.target, HandCardTarget
    ):
        return Complete(False)
    if response.target.player_id == other:
        return _hand_choice(frame, controller, controller, game)
    first = frame.received[-2].result
    if not isinstance(first, DecisionResult) or not isinstance(
        first.target, HandCardTarget
    ):
        return Complete(False)
    own_index = own_hand.index(response.target.card_ref)
    other_index = other_hand.index(first.target.card_ref)
    own_hand[own_index], other_hand[other_index] = (
        other_hand[other_index],
        own_hand[own_index],
    )
    claim_bonus_souls_for_seats(game, (controller, other))
    return Complete(True)
