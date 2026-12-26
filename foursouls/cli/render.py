"""Pure terminal rendering from an entitled seat's snapshot."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING

from foursouls.cards.names import display_name, stack_label_name
from foursouls.cards.names import pretty_name as pretty_name
from foursouls.cli.menus import group_cards
from foursouls.engine.observation import (
    DAMAGE_KINDS,
    CardView,
    CombatPreviewView,
    DecisionView,
    HiddenDraw,
    MonsterView,
    Observation,
    PileView,
    PlayerView,
    ShieldView,
    StackView,
    coin_reward_text,
)
from foursouls.model.target import (
    MonsterTarget,
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)

if TYPE_CHECKING:
    from foursouls.engine.events import (
        CardDiscarded,
        CardDrawn,
        DamageOutcome,
        Event,
        HandObserved,
        ItemVoteCast,
        LootPlayed,
        PileObserved,
        PurchaseDeclared,
        PurchaseFailed,
        ShopBought,
    )
    from foursouls.model.refs import CardRef
    from foursouls.model.rolls import RollView
    from foursouls.model.target import AnyTarget


RollNames = dict[int, str]


def render_event(
    event: Event, *, debug: bool = False, rolls: RollNames | None = None
) -> str:
    """Format one engine event as a short narrative line.

    Internal identifiers appear only with ``debug``. ``rolls`` names pending
    dice seen earlier in the same narrative.
    """
    from foursouls.engine.events import (
        AllPlayersPassed,
        AttackDeclared,
        CardDiscarded,
        CardDrawn,
        CharacterActivated,
        CoinsGained,
        CoinsLost,
        CoinsSpent,
        CombatEntered,
        CombatRollResult,
        DamageDealt,
        EffectFizzled,
        GameWon,
        ItemActivated,
        LootPlayed,
        PhaseChanged,
        PlayerDied,
        PriorityPassed,
        PurchaseDeclared,
        PurchaseFailed,
        RollCancelled,
        RollFinalized,
        RollModified,
        RollPlaced,
        ShopBought,
        SoulGranted,
        StackItemPushed,
        StackItemResolved,
        TurnEnded,
        TurnStarted,
    )

    e = event
    rolls = {} if rolls is None else rolls

    if isinstance(e, TurnStarted):
        return f"  > Turn {e.turn_number} begins for {e.player_id}"
    if isinstance(e, TurnEnded):
        return f"  > {e.player_id} ends their turn"
    if isinstance(e, PhaseChanged):
        return f"  > Phase: {e.old_phase.value} -> {e.new_phase.value}"
    if isinstance(e, PriorityPassed):
        return f"  > {e.player_id} passes priority"
    if isinstance(e, AllPlayersPassed):
        return "  > All players passed"
    if isinstance(e, StackItemPushed):
        return f"  > [{_entry(e.stack_id, e.label, debug)}] pushed to stack"
    if isinstance(e, StackItemResolved):
        if e.label == "GrantExtraLootPlay" and not debug:
            return "  > +1 loot play granted"
        return f"  > [{_entry(e.stack_id, e.label, debug)}] resolves"
    if isinstance(e, EffectFizzled):
        reason = e.reason.replace("_", " ")
        return f"  > [{_entry(e.stack_id, e.label, debug)}] fizzles ({reason})"
    if isinstance(e, LootPlayed):
        return f"  > {e.player_id} plays {_event_card_name(e)}"
    if isinstance(e, HiddenDraw):
        return f"  > {e.player_id} " + (
            "gains 1 loot as a reward" if e.loot_reward else "draws a card"
        )
    if isinstance(e, CardDrawn):
        return _render_draw(e)
    if isinstance(e, CardDiscarded):
        return f"  > {e.player_id} discards {_event_card_name(e)}"
    if isinstance(e, CoinsGained):
        return f"  > {e.player_id} gains {e.cents}c"
    if isinstance(e, (CoinsLost, CoinsSpent)):
        verb = {CoinsLost: "loses", CoinsSpent: "spends"}[type(e)]
        return f"  > {e.player_id} {verb} {e.amount}c"
    if isinstance(e, (PurchaseDeclared, PurchaseFailed, ShopBought)):
        return f"  > {e.player_id} {_purchase_phrase(e)}"
    if isinstance(e, (ItemActivated, CharacterActivated)):
        if e.source == "character:tap_ability":
            return f"  > {e.player_id} taps character (+1 loot play queued)"
        return f"  > {e.player_id} activates ability"
    if isinstance(e, AttackDeclared):
        return f"  > {e.player_id} declares an attack"
    if isinstance(e, CombatEntered):
        return (
            f"  > Combat: {e.attacker_id} vs {display_name(e.monster_name)}"
            f" (HP {e.monster_hp}, evade {e.monster_evade})"
        )
    if isinstance(e, RollPlaced):
        kind = e.category.value.replace("_", "-")
        return (
            f"{e.roller} rolled {e.value} ({kind} roll){_roll_id(e.stack_id, debug)}."
        )
    if isinstance(e, RollModified):
        name = rolls.get(e.stack_id, "a roll")
        operation = e.operation.value.replace("_", " ")
        return (
            f"{e.actor} changed {name} from {e.before} to {e.value}"
            f" ({operation}){_roll_id(e.stack_id, debug)}."
        )
    if isinstance(e, RollFinalized):
        name = _roll_name(e.roller, e.category.value)
        return f"{name[0].upper()}{name[1:]} resolved to {e.value}{_roll_id(e.stack_id, debug)}."
    if isinstance(e, RollCancelled):
        name = rolls.get(e.stack_id, "a roll")
        return (
            f"{name[0].upper()}{name[1:]} was cancelled{_roll_id(e.stack_id, debug)}."
        )
    if isinstance(e, CombatRollResult):
        result = "HIT!" if e.is_hit else "miss"
        return f"  > Rolled {e.roll} vs evade {e.evade} -- {result}"
    if isinstance(e, DamageDealt):
        if e.target_player_id:
            return f"  > {e.target_player_id} takes {e.amount} damage"
        if e.target_monster_slot is not None:
            ref = e.target_card_ref
            name = pretty_name(ref.card_id) if ref is not None else "A monster"
            slot = f", slot {e.target_monster_slot}" if debug else ""
            where = f" (position {e.target_monster_slot + 1}{slot})"
            return f"  > {name}{where} takes {e.amount} damage"
        return f"  > {e.amount} damage dealt"
    if isinstance(e, SoulGranted):
        return f"  > {e.player_id} claims a soul!"
    if isinstance(e, PlayerDied):
        return f"  > {e.player_id} is killed by {display_name(e.monster_name)}!"
    if isinstance(e, GameWon):
        return f"  > {e.player_id} reached {e.soul_count} soul value."

    return _render_result_event(e, debug)


def _purchase_phrase(event: PurchaseDeclared | PurchaseFailed | ShopBought) -> str:
    from foursouls.engine.events import PurchaseDeclared, ShopBought

    if isinstance(event, ShopBought):
        deck = " from the top of the treasure deck" if event.slot_index is None else ""
        return f"buys {pretty_name(event.card_ref.card_id)}{deck} ({event.cost}c)"
    if isinstance(event, PurchaseDeclared):
        return "declares a purchase"
    if event.cost is None:
        return "buys nothing: nothing is left"
    return f"buys nothing: cannot pay {event.cost}c"


def _entry(stack_id: int, label: str, debug: bool) -> str:
    name = stack_label_name(label)
    if not debug:
        return name
    return f"#{stack_id} {name}" + (f" ({label})" if label and label != name else "")


def _roll_name(roller: object, category: str) -> str:
    return f"{roller}'s {category.replace('_', '-')} roll"


def _roll_id(stack_id: int, debug: bool) -> str:
    return f" [roll #{stack_id}]" if debug else ""


def _event_card_name(event: LootPlayed | CardDiscarded) -> str:
    # Events keep their recorded payload; presentation names come from the card ID.
    return pretty_name(event.card_id) if event.card_id else event.card_name


def _render_draw(event: CardDrawn) -> str:
    name = pretty_name(event.card_ref.card_id)
    if event.source == "monster_kill_treasure":
        return f"  > {event.player_id} gains {name} as a treasure reward"
    if event.source == "monster_kill_loot":
        return f"  > {event.player_id} gains {name} as a loot reward"
    return f"  > {event.player_id} draws {name}"


def _render_result_event(event: Event, debug: bool = False) -> str:
    from foursouls.engine.events import (
        DamageOutcome,
        HandObserved,
        ItemVoteCast,
        MonsterDied,
        PileObserved,
        RewardDrawShortfall,
        StackItemCancelled,
    )

    if isinstance(event, MonsterDied):
        return f"  > {display_name(event.monster_name)} dies"
    if isinstance(event, DamageOutcome):
        return _render_damage_outcome(event, debug)
    if isinstance(event, (HandObserved, ItemVoteCast, PileObserved)):
        return _render_observed_cards(event)
    if isinstance(event, RewardDrawShortfall):
        return f"  > {event.player_id} drew {event.drawn} of {event.requested} from {event.deck}"
    if isinstance(event, StackItemCancelled):
        return f"  > [{_entry(event.stack_id, event.label, debug)}] was cancelled"
    return f"  > {event.name}"


def _render_damage_outcome(event: DamageOutcome, debug: bool) -> str:
    """Name source and target from the payload, so a departed target keeps its name."""
    added = event.committed + event.prevented - event.attempted
    values = (
        f"{event.attempted} attempted, "
        + (f"{added} added, " if added > 0 else "")
        + f"{event.prevented} prevented, {event.committed} dealt"
    )
    used = "; ".join(
        _shield_phrase(use.kind, use.amount, pretty_name(_card_id(use.source)))
        for use in event.used
    )
    return (
        f"  > Damage from {_damage_source(event, debug)}"
        f" to {_damage_target(event, debug)}: {values}" + (f" ({used})" if used else "")
    )


def _card_id(ref: CardRef | None) -> str | None:
    return ref.card_id if ref is not None else None


def _damage_source(event: DamageOutcome, debug: bool) -> str:
    ref = event.source_card_ref
    name = pretty_name(ref.card_id) if ref is not None and ref.card_id else None
    if event.source_monster_slot is not None:
        return _board_place(name or "A monster", event.source_monster_slot, ref, debug)
    if event.source_player_id is None or (name and event.source_zone == "monster_slot"):
        # A monster's ability belongs to the monster, not its controller.
        return name or "an effect"
    player = str(event.source_player_id)
    return f"{player}'s {name}" if name else player


def _damage_target(event: DamageOutcome, debug: bool) -> str:
    if event.target_player_id is not None:
        return str(event.target_player_id)
    ref = event.target_card_ref
    name = pretty_name(ref.card_id) if ref is not None and ref.card_id else "A monster"
    if event.target_monster_slot is None:
        return name
    return _board_place(name, event.target_monster_slot, ref, debug)


def _board_place(name: str, slot: int, ref: CardRef | None, debug: bool) -> str:
    """Name a monster by its 1-based board position; debug adds slot and copy."""
    extra = f", slot {slot}" + (f", copy {ref.instance_id}" if ref else "")
    return f"{name} (position {slot + 1}{extra if debug else ''})"


def _render_observed_cards(event: HandObserved | ItemVoteCast | PileObserved) -> str:
    from foursouls.engine.events import HandObserved, ItemVoteCast
    from foursouls.model.target import ShopItemTarget

    if isinstance(event, ItemVoteCast):
        item = event.item
        location = (
            f"shop slot {item.slot_index + 1}"
            if isinstance(item, ShopItemTarget)
            else str(item.player_id)
        )
        if event.copy_number is not None:
            location += f", copy {event.copy_number}"
        return f"  > {event.voter} votes for {pretty_name(item.card_ref.card_id)} ({location})"
    names = ", ".join(pretty_name(card.card_id) for card in event.cards) or "empty"
    if isinstance(event, HandObserved):
        return f"  > Looked at {event.player_id}'s hand: {names}"
    label = "Revealed" if event.viewer is None else "Looked at"
    return f"  > {label} {event.deck} {event.pile}: {names}"


def render_events(
    events: Sequence[Event],
    *,
    debug: bool = False,
    pending: Sequence[RollView] = (),
) -> str:
    """Format a sequence of events as a multi-line narrative.

    ``pending`` names dice placed before this narrative, such as the
    observation's current rolls.
    """
    from foursouls.engine.events import RollPlaced

    rolls: RollNames = {
        die.stack_id: _roll_name(die.roller, die.category.value) for die in pending
    }
    lines = []
    for event in events:
        lines.append(render_event(event, debug=debug, rolls=rolls))
        if isinstance(event, RollPlaced):
            rolls[event.stack_id] = _roll_name(event.roller, event.category.value)
    return "\n".join(lines)


# ─── Full board ───────────────────────────────────────────────────────────────


def card_status(card: CardView) -> str:
    parts = []
    if card.charged is not None:
        parts.append("charged" if card.charged else "exhausted")
    if card.eternal:
        parts.append("Eternal")
    parts.extend(f"{name} {count}" for name, count in card.counters)
    return f" [{', '.join(parts)}]" if parts else ""


def _card_row(view: Observation, cards: tuple[CardView, ...]) -> str:
    names = []
    for group in group_cards(view.actions, cards):
        card = group[0]
        count = f" \u00d7{len(group)}" if len(group) > 1 else ""
        names.append(f"{card.name}{count}{card_status(card)}")
    return ", ".join(names) or "—"


def _player_row(view: Observation, player: PlayerView) -> str:
    character = player.character
    name = f"{character.name}{card_status(character)}" if character else "—"
    attack = player.attack + player.attack_bonus
    resources = f"{player.cents}¢ | Souls {player.soul_total} | Loot {player.hand_size}"
    stats = f"HP {player.hp}/{player.max_hp} | ATK {attack}"
    if player.prevent_damage:
        stats += f" | Shield {player.prevent_damage}"
    if player.prevent_damage_instances:
        stats += f" | Whole damage shields {player.prevent_damage_instances}"
    if player.damage_cap:
        stats += f" | Damage cap {player.damage_cap}"
    return (
        f"{player.seat} · {name} | {stats} | {resources}\n"
        f"  Items: {_card_row(view, player.items)}\n"
        f"  Souls: {_card_row(view, player.souls)}"
        + (f"\n  Curses: {_card_row(view, player.curses)}" if player.curses else "")
    )


def _monster_row(monster: MonsterView) -> str:
    name = f"{monster.slot + 1}. {monster.card.name}"
    if monster.is_event:
        return f"{name} [event]"
    coins, loot, treasure, soul = monster.reward
    coin_reward = coin_reward_text(coins, monster.reward_coin_roll)
    attack = monster.attack + monster.attack_bonus
    evade = monster.evade + monster.evade_bonus
    covered = ", ".join(card.name for card in monster.covered)
    duration = "; ".join(
        f"ATK {item.attack_delta:+d}, evasion {item.evade_delta:+d} until turn {item.expires_turn} ends"
        for item in monster.modifiers
    )
    extras = (
        ("Covered", covered),
        ("Temporary", duration),
        ("Shield", str(monster.prevent_damage) if monster.prevent_damage else ""),
        (
            "Whole damage shields",
            str(monster.prevent_damage_instances)
            if monster.prevent_damage_instances
            else "",
        ),
    )
    lines = [
        f"{name} | HP {monster.hp}/{monster.max_hp} | ATK {attack} | Evasion {evade}",
        f"   Reward preview: {coin_reward}, {loot} loot, {treasure} treasure, {int(soul)} soul",
    ]
    lines.extend(f"   {label}: {value}" for label, value in extras if value)
    return "\n".join(lines)


def _pile_label(pile: PileView) -> str:
    label = f"{pile.name} {pile.size} ({len(pile.discard)} discarded)"
    return label + (f" — top: {pile.private_top.name}" if pile.private_top else "")


def render_board(view: Observation, *, debug: bool = False) -> str:
    lines = [
        f"Turn {view.turn} · {view.phase.value} · Active {view.active}",
        f"You are {view.viewer} · Priority {view.priority} · Acting {view.acting}",
        *(_player_row(view, player) for player in view.players),
        f"Your loot: {_card_row(view, view.hand)}",
        "Monsters",
        *(_monster_row(monster) for monster in view.monsters),
        "Shop",
        *(f"  {slot + 1}. {card.name}" for slot, card in view.shop),
        "Piles: " + " | ".join(_pile_label(pile) for pile in view.piles),
        *_stack_rows(view, debug),
        *combat_preview_rows(view.combat_preview, debug),
        *map(_render_observed_cards, view.item_ballots),
    ]
    if view.revealed_monster is not None:
        lines.append(f"Revealed monster: {view.revealed_monster.name}")
    if view.retired:
        lines.append(f"Outside the game: {_card_row(view, view.retired)}")
    lines.extend(_bonus_soul_rows(view))
    if view.decision is not None:
        lines.append(_decision_row(view.decision, debug))
    return "\n".join(lines)


def _decision_row(decision: DecisionView, debug: bool) -> str:
    decline = "can be declined" if decision.optional else "cannot be declined"
    number = f" #{decision.decision_id}" if debug else ""
    stage = f" · {decision.stage.value}" if debug else ""
    limit = f"choose {decision.max_choices} of {decision.options}"
    return f"Decision{number} · {limit} · {decline}{stage}\n  {decision.prompt}"


def _bonus_soul_rows(view: Observation) -> list[str]:
    lines: list[str] = []
    if view.bonus_souls:
        lines.append(f"Bonus souls: {_card_row(view, view.bonus_souls)}")
    if view.retired_bonus_soul_count:
        lines.append(f"Retired bonus souls: {view.retired_bonus_soul_count}")
    return lines


def _stack_rows(view: Observation, debug: bool = False) -> tuple[str, ...]:
    return (
        "Stack (top first)",
        *(_stack_label(view, entry, debug) for entry in reversed(view.stack)),
        *(
            (f"  Roll #{die.stack_id} · " if debug else "  ")
            + f"{_roll_name(die.roller, die.category.value)}: {die.value}"
            + (f" (initially {die.initial_value})" if die.changes else "")
            for die in view.rolls
        ),
    )


def combat_preview_rows(
    preview: CombatPreviewView | None, debug: bool = False
) -> tuple[str, ...]:
    if preview is None:
        return ()
    slot = f", slot {preview.slot}" if debug else ""
    monster = f"{preview.monster.name} (position {preview.slot + 1}{slot})"
    rows = [
        "Combat preview",
        f"  {preview.attacker} attacks {monster} · hits on {preview.required_roll}+",
    ]
    if preview.roll is None or preview.is_hit is None:
        rows.append("  Waiting for the attack roll")
        return tuple(rows)
    rows.append(_preview_outcome_row(preview, debug))
    if preview.shields:
        rows.append(
            "  Shields and replacements: "
            + "; ".join(map(_shield_text, preview.shields))
        )
    return tuple(rows)


def _preview_outcome_row(preview: CombatPreviewView, debug: bool) -> str:
    roll_id = (
        _roll_id(preview.roll_stack_id, debug)
        if preview.roll_stack_id is not None
        else ""
    )
    outcome = "hit" if preview.is_hit else "miss"
    status = "final" if preview.finalized else "provisional"
    recipient = (
        preview.monster.name
        if preview.recipient_player is None
        else str(preview.recipient_player)
    )
    damage = (
        f"{preview.damage} damage to {recipient} before replacement"
        if preview.damage
        else "no damage"
    )
    return f"  Attack roll {preview.roll}{roll_id}: {status} {outcome}, {damage}"


def _shield_text(shield: ShieldView) -> str:
    source = shield.source.name if shield.source else ""
    return _shield_phrase(shield.kind, shield.amount, source)


def _shield_phrase(kind: str, amount: int, source: str) -> str:
    """Describe a preview shield, or its use in a damage outcome."""
    texts = {
        "whole_damage_shield": f"prevent the next damage \u00d7{amount}",
        "prevent": f"{source} prevents this damage",
        "prevent_on_roll": f"{source} prevents it on a roll of {amount}",
        "modify": f"{source} {amount:+d} damage",
        "damage_cap": f"damage cap {amount}",
        "shield": f"shield {amount}",
    }
    return texts.get(kind, kind.replace("_", " "))


def stack_entry_name(entry: StackView) -> str:
    return stack_label_name(entry.label, entry.source.name if entry.source else None)


def _stack_label(view: Observation, entry: StackView, debug: bool = False) -> str:
    resolving = " · resolving" if entry.resolving else ""
    targets = ", ".join(stack_target(view, target, debug) for target in entry.targets)
    if not targets and entry.kind in DAMAGE_KINDS:
        targets = "no one, it no longer applies"
    target_text = f" → {targets}" if targets else ""
    mode = f"\n    Chosen: {entry.mode}" if entry.mode else ""
    kind = entry.kind.value.replace("_", " ")
    identity = f"#{entry.stack_id} " if debug else ""
    name = stack_entry_name(entry)
    internal = f" ({entry.label})" if debug and entry.label != name else ""
    return (
        f"  {identity}{name}{internal} · {entry.controller} [{kind}]"
        f"{resolving}{target_text}{mode}"
    )


def stack_target(view: Observation, target: AnyTarget, debug: bool = False) -> str:
    if isinstance(target, PlayerTarget):
        return str(target.player_id)
    if isinstance(target, MonsterTarget):
        name = pretty_name(target.card_ref.card_id) if target.card_ref else "monster"
        slot = f", slot {target.slot_index}" if debug else ""
        return f"{name} (position {target.slot_index + 1}{slot})"
    if isinstance(target, (RollTarget, StackItemTarget)):
        return _pending_target(view, target, debug)
    return f"{pretty_name(target.card_ref.card_id)} ({target.player_id})"


def _pending_target(
    view: Observation, target: RollTarget | StackItemTarget, debug: bool
) -> str:
    if isinstance(target, RollTarget):
        die = next((die for die in view.rolls if die.stack_id == target.stack_id), None)
        name = _roll_name(die.roller, die.category.value) if die else "a roll"
        return name + _roll_id(target.stack_id, debug)
    entry = next((e for e in view.stack if e.stack_id == target.stack_id), None)
    name = stack_entry_name(entry) if entry else "a stack entry"
    return name + (f" [#{target.stack_id}]" if debug else "")


def render_inspection(card: CardView, current: str = "", *, debug: bool = False) -> str:
    identity = f"Physical copy {card.ref.instance_id}" if debug else ""
    if debug and card.zone_entry_id:
        identity += f" · {card.zone_entry_id}"
    rules = (_instruction_text(line) for line in card.instructions if line)
    text = (f"{card.name}{card_status(card)}", identity, current, *rules)
    return "\n".join(line for line in text if line)


def _instruction_text(line: str) -> str:
    if not line.startswith("{"):
        return line
    return _describe_value(json.loads(line))


def _describe_value(value: object) -> str:
    if isinstance(value, dict):
        return ", ".join(
            f"{key.replace('_', ' ')} {_describe_value(part)}"
            for key, part in value.items()
        )
    if isinstance(value, list):
        return "; ".join(map(_describe_value, value))
    if isinstance(value, str):
        return value.replace("_", " ")
    return str(value)


def current_card_state(view: Observation, card: CardView) -> str:
    for monster in view.monsters:
        if monster.card == card:
            return _monster_row(monster)
    for player in view.players:
        if player.character == card:
            return _player_row(view, player)
    return ""
