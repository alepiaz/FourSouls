"""
Legal-action query API.

Usage::

    from foursouls.engine.actions import get_legal_actions

    actions = get_legal_actions(game)
    for a in actions:
        print(a.key, "-", a.description)

    # The user picks one; submit the ready-made command:
    game.step(actions[chosen_index].command, actor=seat)

The engine remains the single source of truth for what is legal.
``get_legal_actions`` delegates directly to ``game.legal_commands()`` and
adds display context — it never re-implements legality logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, List, Optional

from foursouls.cards.names import pretty_name, stack_label_name
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.engine.controlled_effects import TREASURE_COST, shop_cost
from foursouls.engine.monster_stats import arena_evasion_delta, monster_evasion
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    BuyTreasureDeck,
    ChooseTarget,
    Command,
    DeclareAttack,
    DeclarePurchase,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind, PendingDecision
from foursouls.model.refs import PlayerId
from foursouls.model.target import (
    AnyTarget,
    DecisionTarget,
    HandCardTarget,
    ItemTarget,
    ItemVoteTarget,
    MonsterTarget,
    PileCardTarget,
    PlayerTarget,
    ReplacementOrderTarget,
    RollTarget,
    ShopItemTarget,
    SoulTarget,
    StackItemTarget,
    TriggerOrderTarget,
)

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.stack import StackItem


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class LegalAction:
    """
    A legal action for the acting seat, including any pending decision.

    Fields
    ------
    key
        Short stable identifier for CLI selection, e.g. ``"pass"``,
        ``"play:LOOT_COIN_1:i3"``, ``"attack:0"``.
    kind
        The command type; mirrors ``command.kind``.
    description
        Human-readable sentence a UI can display verbatim.
    command
        The fully constructed command.  Submit directly to ``game.step()``.
    metadata
        Supplementary display data (card names, HP, costs …).  The CLI should
        render these; the engine does not guarantee which keys are present for
        every kind, but the documented keys below are always set when relevant.

        Common keys by kind:
        - ``PLAY_LOOT``   → card_id, card_name, instance_id, target
        - ``DECLARE_PURCHASE`` → cost, of the cheapest choice now
        - ``BUY_SHOP``    → slot_index, item_id, item_name, cost
        - ``BUY_TREASURE_DECK`` → cost
        - ``ATTACK_MONSTER`` → slot_index, monster_id, monster_name,
                               monster_hp, monster_evade
        - ``ACTIVATE_CHARACTER_ABILITY`` → character_card_id, character_name
        - ``ACTIVATE_ITEM`` → instance_id, item_name, target
    """

    key: str
    kind: str
    description: str
    command: Command
    metadata: Dict[str, object] = field(default_factory=dict)
    decision: PendingDecision | None = None


# ---------------------------------------------------------------------------
# Public function
# ---------------------------------------------------------------------------


def get_legal_actions(
    game: Game, *, actor: PlayerId | None = None
) -> List[LegalAction]:
    """
    Return legal actions for the acting seat, in the order the
    engine generates them.

    Never re-implements legality — delegates entirely to
    ``game.legal_commands()`` then enriches each command with display context
    drawn from the current game state and zones.
    """
    result: List[LegalAction] = []
    for cmd in game.legal_commands(actor=actor):
        result.append(_build_action(game, cmd))
    return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _target_label(game: Game, target: DecisionTarget | None) -> str:
    """Return a short human-readable suffix for a target, e.g. ' → P1'."""
    if target is None:
        return ""
    if isinstance(target, PlayerTarget):
        return f" \u2192 {target.player_id}"
    if isinstance(target, (TriggerOrderTarget, ReplacementOrderTarget)):
        return f" → {_order_name(game, target)}"
    if isinstance(target, PileCardTarget):
        return (
            f" → {pretty_name(target.card_ref.card_id)} (position {target.offset + 1})"
        )
    if isinstance(target, StackItemTarget):
        return _stack_target_label(game, target)
    if isinstance(target, RollTarget):
        return _roll_target_label(game, target)
    if isinstance(target, (ItemTarget, SoulTarget, HandCardTarget, ItemVoteTarget)):
        return _card_target_label(game, target)
    if isinstance(target, MonsterTarget):
        position = f"position {target.slot_index + 1}"
        monster_name = f"monster in {position}"
        if game.zones is not None:
            m = game.zones.monster_slots.get(target.slot_index)
            if m is not None and m.card_ref.card_id is not None:
                monster_name = f"{pretty_name(str(m.card_ref.card_id))} ({position})"
        return f" \u2192 {monster_name}"
    return ""


def _card_target_label(
    game: Game,
    target: ItemTarget | SoulTarget | HandCardTarget | ItemVoteTarget,
) -> str:
    if isinstance(target, ItemVoteTarget):
        item = target.item
        if isinstance(item, ShopItemTarget):
            return f" → {pretty_name(item.card_ref.card_id)} (shop slot {item.slot_index + 1})"
        target = item
    if isinstance(target, ItemTarget):
        copy_number = game.state.item_copy_number(target.player_id, target.card_ref)
        if copy_number is not None:
            return f" → {pretty_name(target.card_ref.card_id)} ({target.player_id}, copy {copy_number})"
    return f" → {pretty_name(target.card_ref.card_id)} ({target.player_id})"


def _order_name(game: Game, target: TriggerOrderTarget | ReplacementOrderTarget) -> str:
    if isinstance(target, ReplacementOrderTarget):
        return _replacement_name(game, target)
    name = _trigger_name(game, target)
    decision = game.pending_decision
    same = [
        other
        for other in (decision.candidates if decision is not None else ())
        if isinstance(other, TriggerOrderTarget) and _trigger_name(game, other) == name
    ]
    if len(same) < 2 or target not in same:
        return name
    return f"{name} ({same.index(target) + 1} of {len(same)})"


def _trigger_name(game: Game, target: TriggerOrderTarget) -> str:
    pending = game.ability_engine.trigger_queue.get(target)
    ability = (pending.context.ability_id or "ability").replace("_", " ")
    return f"{pretty_name(pending.context.source.card_ref.card_id)}: {ability}"


def _replacement_name(game: Game, target: ReplacementOrderTarget) -> str:
    ability = game.event_dispatcher.ability_instance(target.ability_instance_id)
    if ability is None:
        # The built-in whole-instance shield is keyed by its readable rule text.
        return target.ability_instance_id
    words = ability.definition.ability_id.replace("_", " ")
    return f"{pretty_name(ability.source.card_ref.card_id)}: {words}"


def _stack_entry_name(item: StackItem) -> str:
    source = item.metadata.source_ref
    return stack_label_name(
        item.label, pretty_name(source.card_id) if source is not None else None
    )


def _stack_target_label(game: Game, target: StackItemTarget) -> str:
    entries = tuple(reversed(game.stack.items()))
    item = next((entry for entry in entries if entry.stack_id == target.stack_id), None)
    if item is None:
        return " → stack entry"
    name = _stack_entry_name(item)
    same = [
        entry
        for entry in entries
        if entry.controller_id == item.controller_id
        and _stack_entry_name(entry) == name
    ]
    where = f", {entries.index(item) + 1} from top" if len(same) > 1 else ""
    return f" → {name} ({item.controller_id}{where})"


def _roll_target_label(game: Game, target: RollTarget) -> str:
    roll = next(
        (die for die in game.pending_rolls() if die.stack_id == target.stack_id),
        None,
    )
    if roll is None:
        return (
            f" {target.value} for the roll" if target.value is not None else " → roll"
        )
    name = f"{roll.roller}'s {roll.category.value.replace('_', '-')} roll"
    if target.value is not None:
        return f" {target.value} for {name}"
    return f" → {name} ({roll.value})"


def _target_key_suffix(target: Optional[AnyTarget]) -> str:
    """Return a key fragment that uniquely identifies the target."""
    if target is None:
        return ""
    if isinstance(target, PlayerTarget):
        return f":p:{target.player_id}"
    if isinstance(target, StackItemTarget):
        return f":stack:{target.stack_id}"
    if isinstance(target, RollTarget):
        return f":roll:{target.stack_id}"
    if isinstance(target, (ItemTarget, SoulTarget)):
        return (
            f":{target.player_id}:{target.zone_entry_id or target.card_ref.instance_id}"
        )
    if isinstance(target, MonsterTarget):
        return f":m:{target.slot_index}:{target.zone_entry_id}"
    return ""


# ---------------------------------------------------------------------------
# Internal builders — one per command type
# ---------------------------------------------------------------------------


_PAYMENT_VERBS = {
    DecisionKind.DESTROY_PAYMENT_ITEM: "pay by destroying",
    DecisionKind.GIVE_PAYMENT_ITEM: "pay by giving",
    DecisionKind.ITEM_PAYMENT_RECIPIENT: "give to",
}


def _decision_action(game: Game, cmd: ChooseTarget | DeclineDecision) -> LegalAction:
    decision = game.pending_decision
    assert decision is not None
    if isinstance(cmd, ChooseTarget):
        index = decision.candidates.index(cmd.target)
        key = f"decision:{decision.decision_id}:{index}"
        verb = (
            "stack next"
            if isinstance(cmd.target, TriggerOrderTarget)
            else _PAYMENT_VERBS.get(decision.kind, "choose")
        )
        description = f"{decision.owner_id}: {verb}{_target_label(game, cmd.target)}"
        if isinstance(cmd.target, ReplacementOrderTarget):
            name = _replacement_name(game, cmd.target)
            description = f"{decision.owner_id}: apply {name} next"
    else:
        key = f"decision:{decision.decision_id}:decline"
        description = f"{decision.owner_id}: decline"
    return LegalAction(key, cmd.kind, description, cmd, decision=decision)


def _build_action(game: Game, cmd: Command) -> LegalAction:
    if isinstance(cmd, (ChooseTarget, DeclineDecision)):
        return _decision_action(game, cmd)
    if isinstance(cmd, PassPriority):
        return _pass(game, cmd)
    if isinstance(cmd, EndTurn):
        return _end_turn(cmd)
    if isinstance(cmd, PlayLoot):
        return _play_loot(game, cmd)
    if isinstance(cmd, ActivateCharacterAbility):
        return _activate_character(game, cmd)
    if isinstance(cmd, ActivateItem):
        return _activate_item(game, cmd)
    if isinstance(cmd, (DeclarePurchase, BuyShop, BuyTreasureDeck)):
        return _purchase(game, cmd)
    if isinstance(cmd, AttackMonsterDeck):
        return LegalAction(
            key="attack_deck",
            kind=cmd.kind,
            description="Attack the top of the monster deck",
            command=cmd,
        )
    if isinstance(cmd, PlaceRevealedMonster):
        name = str(game.pending_deck_attack.card_id or "unknown")
        return LegalAction(
            key=f"place_revealed:{cmd.slot_index}",
            kind=cmd.kind,
            description=f"Place {pretty_name(name)} in monster slot {cmd.slot_index + 1}",
            command=cmd,
            metadata={"slot_index": cmd.slot_index, "card_id": name},
        )
    if isinstance(cmd, AttackMonster):
        return _attack_monster(game, cmd)
    if isinstance(cmd, DeclareAttack):
        from foursouls.rulesets.common.legality import attack_targets

        targets, _ = attack_targets(game)
        return LegalAction(
            key="declare_attack",
            kind=cmd.kind,
            description="Declare an attack",
            command=cmd,
            metadata={
                "face_up_target": any(isinstance(t, AttackMonster) for t in targets)
            },
        )
    # Fallback for unknown future commands — still usable, just sparse
    return LegalAction(
        key=cmd.kind.lower(),
        kind=cmd.kind,
        description=cmd.kind.replace("_", " ").title(),
        command=cmd,
    )


def _pass(game: Game, cmd: PassPriority) -> LegalAction:
    if not game.stack.empty():
        description = "Pass (let stack resolve)"
    else:
        description = "Pass priority"
    return LegalAction(
        key="pass",
        kind=cmd.kind,
        description=description,
        command=cmd,
    )


def _end_turn(cmd: EndTurn) -> LegalAction:
    return LegalAction(
        key="end_turn",
        kind=cmd.kind,
        description="End turn",
        command=cmd,
    )


def _play_loot(game: Game, cmd: PlayLoot) -> LegalAction:
    card_id = str(cmd.card_ref.card_id) if cmd.card_ref.card_id else "unknown"
    instance_id = str(cmd.card_ref.instance_id)
    display_name = pretty_name(card_id)
    target_label = _target_label(game, cmd.target)
    target_key = _target_key_suffix(cmd.target)
    return LegalAction(
        key=f"play:{card_id}:{instance_id}{target_key}",
        kind=cmd.kind,
        description=f"Play {display_name} from hand{target_label}",
        command=cmd,
        metadata={
            "card_id": card_id,
            "card_name": display_name,
            "instance_id": instance_id,
            "target": str(cmd.target) if cmd.target is not None else None,
        },
    )


def _activate_character(game: Game, cmd: ActivateCharacterAbility) -> LegalAction:
    acting_id = game.priority.current()
    character = game.state.get_player(acting_id).character
    char_card_id: Optional[str] = None
    if character is not None and character.card_ref.card_id is not None:
        char_card_id = str(character.card_ref.card_id)
    char_name = pretty_name(char_card_id)
    return LegalAction(
        key="activate_character",
        kind=cmd.kind,
        description=f"Tap {char_name} (+1 loot play this turn)",
        command=cmd,
        metadata={
            "character_card_id": char_card_id,
            "character_name": char_name,
        },
    )


def _cost_label(cost: dict) -> str:
    match cost["type"]:
        case "pay_cents":
            return f"Pay {cost['amount']}¢"
        case "remove_source_counters":
            return f"Remove {cost['amount']} {cost['counter']} counter(s)"
        case "destroy_items":
            return f"Destroy {cost['amount']} item(s) you control"
        case "give_items":
            return f"Give {cost['amount']} item(s) you control"
        case _:
            return "Tap"


def _activate_item(game: Game, cmd: ActivateItem) -> LegalAction:
    player = game.state.get_player(game.priority.current())
    card_id = next(
        item.card_ref.card_id
        for item in player.items
        if item.card_ref.instance_id == cmd.instance_id
        and item.card_ref.card_id is not None
    )
    definition = TREASURE_REGISTRY[card_id]
    activation = definition.activation(cmd.ability_id)
    if activation is None:
        raise ValueError("missing definition for legal item activation")
    item_name = definition.name
    costs = tuple(cost.model_dump() for cost in activation.costs)
    mode = activation.mode
    cost_label = ", ".join(map(_cost_label, costs))
    ability_label = (
        f"{cost_label}: {activation.description}"
        if activation.description
        else cost_label
    )
    target_label = _target_label(game, cmd.target)
    target_key = _target_key_suffix(cmd.target)
    iid = str(cmd.instance_id)
    return LegalAction(
        key=f"item:{iid}{':' + cmd.ability_id if cmd.ability_id else ''}{target_key}",
        kind=cmd.kind,
        description=f"Use {item_name} ({ability_label}){target_label}",
        command=cmd,
        metadata={
            "instance_id": iid,
            "item_name": item_name,
            "ability_id": activation.ability_id,
            "activation_mode": mode,
            "ability_label": ability_label,
            "costs": costs,
            "target": str(cmd.target) if cmd.target is not None else None,
        },
    )


def _purchase(
    game: Game, cmd: DeclarePurchase | BuyShop | BuyTreasureDeck
) -> LegalAction:
    if isinstance(cmd, BuyShop):
        return _buy_shop(game, cmd)
    if isinstance(cmd, BuyTreasureDeck):
        # The card is unknown to every player, so nothing here may name it.
        key, cost = "buy_deck", TREASURE_COST
        price = _price_label(game, cost)
        description = f"Buy the top card of the treasure deck {price}"
    else:
        key, cost = "declare_purchase", _cheapest_purchase(game)
        description = f"Declare a purchase (from {cost}\u00a2)"
    return LegalAction(key, cmd.kind, description, cmd, {"cost": cost})


def _cheapest_purchase(game: Game) -> int:
    from foursouls.rulesets.common.legality import purchase_choices

    in_shop = shop_cost(game.state.get_player(game.state.active_player_id))
    return min(
        in_shop if isinstance(choice, BuyShop) else TREASURE_COST
        for choice in purchase_choices(game)
    )


def _price_label(game: Game, cost: int) -> str:
    """Show a price, and warn that a choice the player cannot pay buys nothing."""
    short = game.state.get_player(game.state.active_player_id).cents < cost
    return f"({cost}\u00a2" + (
        ", you cannot pay: the purchase fails)" if short else ")"
    )


def _buy_shop(game: Game, cmd: BuyShop) -> LegalAction:
    cost = shop_cost(game.state.get_player(game.state.active_player_id))
    item_id: Optional[str] = None
    if game.zones is not None:
        card_ref = game.zones.shop_slots.get(cmd.slot_index)
        if card_ref is not None and card_ref.card_id is not None:
            item_id = str(card_ref.card_id)
    item_name = pretty_name(item_id) if item_id else None
    if item_name:
        description = f"Buy {item_name} {_price_label(game, cost)}"
    else:
        description = f"Buy ? [slot {cmd.slot_index}] {_price_label(game, cost)}"
    return LegalAction(
        key=f"buy:{cmd.slot_index}",
        kind=cmd.kind,
        description=description,
        metadata={
            "slot_index": cmd.slot_index,
            "item_id": item_id,
            "item_name": item_name,
            "cost": cost,
        },
        command=cmd,
    )


def _attack_monster(game: Game, cmd: AttackMonster) -> LegalAction:
    monster_name = "unknown"
    monster_id: Optional[str] = None
    monster_hp = 0
    monster_evade = 0
    if game.zones is not None:
        monster = game.zones.monster_slots.get(cmd.slot_index)
        if monster is not None:
            if monster.card_ref.card_id is not None:
                monster_id = str(monster.card_ref.card_id)
                monster_name = pretty_name(monster_id)
            monster_hp = monster.current_hp
            monster_evade = monster_evasion(
                monster, arena_delta=arena_evasion_delta(game.zones.monster_slots.slots)
            )
    return LegalAction(
        key=f"attack:{cmd.slot_index}",
        kind=cmd.kind,
        description=f"Attack {monster_name} (HP: {monster_hp}, evade: {monster_evade})",
        command=cmd,
        metadata={
            "slot_index": cmd.slot_index,
            "monster_id": monster_id,
            "monster_name": monster_name,
            "monster_hp": monster_hp,
            "monster_evade": monster_evade,
        },
    )
