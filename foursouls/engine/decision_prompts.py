"""Readable text for a pending decision.

The text is read from the live decision and from the instruction that waits for
it. It is not stored on ``PendingDecision``, because traces record that object.
The only card it names is the source of the choice. The owner reads the offered
cards in the actions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.engine.controlled_effects import hand_limit
from foursouls.engine.dice import RollBranches, RollControl
from foursouls.engine.pile_operations import PileInstruction
from foursouls.engine.printed_sequence import PreparedInstruction
from foursouls.model.abilities import (
    AssignCurseDefinition,
    ChangeCentsDefinition,
    DealDamageEffect,
    DestroyItemEffect,
    DestroySoulEffect,
    DiscardLootFromHandDefinition,
    HandOperationDefinition,
    KillPlayerEffect,
    MovePileTopDefinition,
    PileOperationEffect,
    PreventDamageDefinition,
    VoteToDestroyItemDefinition,
)
from foursouls.model.decisions import DecisionKind, DecisionResult, PendingDecision
from foursouls.model.rolls import RollOperation
from foursouls.model.target import (
    HandCardTarget,
    ItemTarget,
    MonsterTarget,
    PileCardTarget,
    PileTarget,
    PlayerTarget,
    RollTarget,
    SoulTarget,
)

if TYPE_CHECKING:
    from foursouls.engine.continuation import ExecutionFrame
    from foursouls.engine.game_loop import Game
    from foursouls.model.refs import CardRef
    from foursouls.model.target import DecisionTarget

# Text for a target whose purpose this module does not know.
_PLAIN = {
    PlayerTarget: "choose a player",
    MonsterTarget: "choose a monster",
    ItemTarget: "choose an item",
    SoulTarget: "choose a soul",
    HandCardTarget: "choose a loot card",
    PileCardTarget: "choose a card",
    PileTarget: "choose a deck",
    RollTarget: "choose a value for the roll",
}

_PAYMENTS = (
    DecisionKind.DESTROY_PAYMENT_ITEM,
    DecisionKind.GIVE_PAYMENT_ITEM,
    DecisionKind.ITEM_PAYMENT_RECIPIENT,
)


def decision_prompt(game: Game, decision: PendingDecision) -> str:
    """Say what the owner of ``decision`` is asked to choose."""
    if decision.kind is DecisionKind.TRIGGER_ORDER:
        return (
            "Several abilities triggered together: "
            "choose which one goes on the stack next"
        )
    if decision.kind is DecisionKind.REPLACEMENT_ORDER:
        return "Several effects change the same event: choose which one applies next"
    if decision.kind is DecisionKind.DEATH_PENALTY:
        # The source of this context is one of the candidates, so do not name it.
        return "Death penalty: " + (
            "choose an item to destroy"
            if isinstance(decision.candidates[0], ItemTarget)
            else "choose a loot card to discard"
        )
    if decision.kind is DecisionKind.HAND_LIMIT:
        owner = game.state.get_player(decision.owner_id)
        limit = hand_limit(owner)
        return (
            f"End of turn, hand limit {limit}: choose a loot card to discard "
            f"({len(owner.hand) - limit} to go)"
        )
    text = (
        _target_text(game, decision)
        if decision.kind is DecisionKind.TARGET
        else _payment_text(game, decision.kind)
    )
    return f"{_card_name(decision.context.source.card_ref)}: {text}"


def decision_purpose(game: Game, decision: PendingDecision) -> str:
    """Name a choice whose buttons a client words itself, or return an empty text.

    It is the operation on a pile, ``swap`` or ``payment``.
    """
    if decision.kind in _PAYMENTS:
        return "payment"
    waiting = game.waiting_sequence()
    if (
        decision.kind is not DecisionKind.TARGET
        or waiting is None
        or waiting[0].stack_id != decision.stack_id
    ):
        return ""
    frame, sequence = waiting
    if isinstance(sequence, RollControl):
        return ""
    if isinstance(sequence, RollBranches):
        branch = sequence.rolled(frame)
        step = branch.definition if isinstance(branch, PileInstruction) else None
    else:
        step = sequence.definitions[frame.cursor]
    if isinstance(step, PileOperationEffect):
        return step.operation
    return "swap" if isinstance(step, HandOperationDefinition) else ""


def _card_name(ref: CardRef) -> str:
    treasure = TREASURE_REGISTRY.get(ref.card_id) if ref.card_id is not None else None
    return treasure.name if treasure is not None else pretty_name(ref.card_id)


def _payment_text(game: Game, kind: DecisionKind) -> str:
    payment = game.item_payment
    if kind is DecisionKind.ITEM_PAYMENT_RECIPIENT or payment is None:
        text = "choose the player who receives what you give"
    elif kind is DecisionKind.DESTROY_PAYMENT_ITEM:
        step = _step(len(payment.destroy), payment.destroy_count)
        text = f"choose an item to destroy{step}"
    else:
        step = _step(len(payment.give), payment.give_count)
        text = f"choose an item to give{step}"
    return f"pay the cost, {text}. Declining cancels the activation"


def _step(done: int, total: int) -> str:
    return f" ({done + 1} of {total})" if total > 1 else ""


def _target_text(game: Game, decision: PendingDecision) -> str:
    from foursouls.rulesets.common.effects import AoDamageEffect

    target = decision.candidates[0]
    waiting = game.waiting_sequence()
    if waiting is None or waiting[0].stack_id != decision.stack_id:
        pending = game.ability_engine.trigger_queue.peek()
        effects = pending.ability.definition.effects if pending is not None else ()
        return _selector_text(target, effects)
    frame, sequence = waiting
    if isinstance(sequence, (RollControl, RollBranches)):
        return _die_text(game, sequence, frame, decision)
    match sequence.definitions[frame.cursor]:
        case PileOperationEffect() as step:
            return _pile_text(step, frame, decision)
        case HandOperationDefinition() as step:
            return _hand_text(step, decision)
        case DiscardLootFromHandDefinition():
            return "choose a loot card to discard"
        case VoteToDestroyItemDefinition():
            return "vote for an item to destroy. A tie destroys nothing"
        case PreparedInstruction(effect=AoDamageEffect()):
            return "choose the next monster to take damage, before the players"
    return _selector_text(target, sequence.definitions)


def _die_text(
    game: Game,
    sequence: RollControl | RollBranches,
    frame: ExecutionFrame,
    decision: PendingDecision,
) -> str:
    if isinstance(sequence, RollControl):
        return _roll_text(game, sequence)
    branch = sequence.rolled(frame)
    if isinstance(branch, PileInstruction):
        return _pile_text(branch.definition, frame, decision)
    return _PLAIN.get(type(decision.candidates[0]), "choose one option")


def _selector_text(target: DecisionTarget, effects: tuple[object, ...]) -> str:
    if isinstance(target, PlayerTarget):
        for effect in effects:
            purpose = _player_purpose(effect, effects)
            if purpose:
                return f"choose {purpose}"
    if isinstance(target, PileTarget) and any(
        isinstance(effect, MovePileTopDefinition) for effect in effects
    ):
        return "choose a deck to put its top card into discard"
    destroyed = {SoulTarget: DestroySoulEffect, ItemTarget: DestroyItemEffect}
    effect_type = destroyed.get(type(target))
    plain = _PLAIN.get(type(target), "choose one option")
    if effect_type and any(isinstance(effect, effect_type) for effect in effects):
        return f"{plain} to destroy"
    return plain


def _player_purpose(effect: object, effects: tuple[object, ...]) -> str:
    match effect:
        case KillPlayerEffect():
            return "a player to kill"
        case DestroySoulEffect():
            return "the player who must destroy one of their souls"
        case PreventDamageDefinition(amount=amount):
            return f"the player to protect from up to {amount} damage, once"
        case DealDamageEffect(amount=amount):
            return f"the player who takes {amount} damage"
        case ChangeCentsDefinition(type=kind, amount=amount):
            return f"the player who {kind.partition('_')[0]}s {amount}¢"
        case AssignCurseDefinition():
            return "the player who gets this curse"
        case DiscardLootFromHandDefinition():
            count = sum(isinstance(e, DiscardLootFromHandDefinition) for e in effects)
            return f"the player who discards {count} loot card{'s' * (count > 1)}"
    return ""


def _roll_text(game: Game, control: RollControl) -> str:
    roll = next(
        die for die in game.pending_rolls() if die.stack_id == control.target.stack_id
    )
    name = f"{roll.roller}'s {roll.category.value.replace('_', '-')} roll"
    if control.operation is RollOperation.ADD:
        return f"choose the change to {name}, now {roll.value}"
    return f"choose the new value of {name}, now {roll.value}"


def _hand_text(step: HandOperationDefinition, decision: PendingDecision) -> str:
    target = decision.candidates[0]
    if step.operation == "give_to_controller":
        return f"choose a loot card from your hand to give to {decision.context.controller_id}"
    if step.operation == "put_on_deck":
        return "choose a loot card from your hand to put on top of the loot deck"
    if isinstance(target, HandCardTarget) and target.player_id != decision.owner_id:
        return (
            f"choose a loot card to take from {target.player_id}'s hand, "
            "in exchange for one of yours. Declining keeps both hands as they are"
        )
    return "choose the loot card from your hand to give in exchange"


def _pile_text(
    step: PileOperationEffect, frame: ExecutionFrame, decision: PendingDecision
) -> str:
    deck = f"the {step.deck} deck"
    if step.operation == "look_and_bottom":
        text = f"choose the top card of {deck} to put it on the bottom"
        declined = "leaves it on top"
    elif step.operation == "return_non_event_monsters":
        text = f"choose a monster from the discard to put on {deck}. The first one chosen ends on top"
        declined = "ends the choice"
    elif step.operation == "one_on_top":
        return (
            f"choose the card to put on top of {deck}. "
            "The others go on the bottom, in the order they are in now"
        )
    elif step.operation == "reorder":
        done = sum(
            entry.cursor == frame.cursor and isinstance(entry.result, DecisionResult)
            for entry in frame.received
        )
        position = _step(done, done + len(decision.candidates))
        text = f"put the cards back on {deck}, top card first{position}"
        declined = "leaves the order as it is"
    else:
        wanted = "Guppy item" if step.guppy else "card"
        text = f"choose a {wanted} from the {step.deck} {step.pile}"
        if step.destination == "gain":
            text += " to gain"
        declined = "takes no card"
    return f"{text}. Declining {declined}" if decision.optional else text
