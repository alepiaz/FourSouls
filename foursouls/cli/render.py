"""Pure terminal rendering from an entitled seat's snapshot."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from foursouls.cards.names import display_name, stack_label_name
from foursouls.cards.names import pretty_name as pretty_name
from foursouls.cli.menus import group_cards
from foursouls.engine import events as ev
from foursouls.engine.observation import (
    DAMAGE_KINDS,
    CardView,
    CombatPreviewView,
    DecisionView,
    HiddenDraw,
    HiddenLootTransfer,
    HiddenPileLook,
    MonsterSurvived,
    MonsterView,
    Observation,
    PileView,
    PlayerView,
    ShieldView,
    StackView,
)
from foursouls.model.target import (
    MonsterTarget,
    PileTarget,
    PlayerTarget,
    RollTarget,
    ShopItemTarget,
    StackItemTarget,
)
from foursouls.text import catalog, text, word
from foursouls.text.cards import card_sentences, coin_reward

if TYPE_CHECKING:
    from foursouls.model.refs import CardRef
    from foursouls.model.rolls import RollView
    from foursouls.model.target import AnyTarget


RollNames = dict[int, str]


def render_event(
    event: ev.Event, *, debug: bool = False, rolls: RollNames | None = None
) -> str:
    """Format one engine event as a short narrative line.

    Internal identifiers appear only with ``debug``. ``rolls`` names pending
    dice seen earlier in the same narrative.
    """
    e = event
    rolls = {} if rolls is None else rolls

    if isinstance(e, ev.StackItemPushed):
        return _line("event.pushed", entry=_entry(e.stack_id, e.label, debug))
    if isinstance(e, ev.StackItemResolved):
        if e.label == "GrantExtraLootPlay" and not debug:
            return _line("event.extra_loot")
        return _line("event.resolves", entry=_entry(e.stack_id, e.label, debug))
    if isinstance(e, ev.EffectFizzled):
        entry = _entry(e.stack_id, e.label, debug)
        return _line("event.fizzles", entry=entry, reason=word("fizzle", e.reason))
    if isinstance(e, ev.CardDrawn):
        return _render_draw(e)
    if isinstance(e, (ev.PurchaseDeclared, ev.PurchaseFailed, ev.ShopBought)):
        return _render_purchase(e)
    if isinstance(e, (ev.ItemActivated, ev.CharacterActivated)):
        tapped = e.source == "character:tap_ability"
        key = "event.character_tapped" if tapped else "event.ability_activated"
        return _line(key, player=e.player_id)
    if isinstance(e, ev.RollPlaced):
        return text(
            "event.roll_placed",
            player=e.roller,
            n=e.value,
            roll=word("roll", e.category.value),
            id=_roll_id(e.stack_id, debug),
        )
    if isinstance(e, ev.RollModified):
        return text(
            "event.roll_changed",
            player=e.actor,
            roll=rolls.get(e.stack_id, text("roll.unknown")),
            before=e.before,
            after=e.value,
            operation=word("operation", e.operation.value),
            id=_roll_id(e.stack_id, debug),
        )
    if isinstance(e, ev.RollFinalized):
        name = _roll_name(e.roller, e.category.value)
        return text(
            "event.roll_final",
            roll=name[0].upper() + name[1:],
            n=e.value,
            id=_roll_id(e.stack_id, debug),
        )
    if isinstance(e, ev.RollCancelled):
        name = rolls.get(e.stack_id, text("roll.unknown"))
        return text(
            "event.roll_cancelled",
            roll=name[0].upper() + name[1:],
            id=_roll_id(e.stack_id, debug),
        )
    if isinstance(e, ev.DamageDealt):
        return _render_damage(e, debug)
    if type(e) in _PLAIN_EVENTS:
        key, values = _PLAIN_EVENTS[type(e)]
        return _line(key, **values(e))
    return _render_result_event(e, debug)


def _line(key: str, **values: object) -> str:
    return f"  > {text(key, **values)}"


# Events told by one sentence, whatever happened before them.
_PLAIN_EVENTS: dict[type[ev.Event], tuple[str, Callable[..., dict[str, object]]]] = {
    ev.GameSetupCompleted: ("event.game_begins", lambda e: {}),
    ev.TurnStarted: (
        "event.turn_begins",
        lambda e: {"n": e.turn_number, "player": e.player_id},
    ),
    ev.TurnEnded: ("event.turn_ends", lambda e: {"player": e.player_id}),
    ev.ActivePlayerChanged: (
        "event.active_player",
        lambda e: {"player": e.new_player_id},
    ),
    ev.PhaseChanged: (
        "event.phase",
        lambda e: {
            "before": word("phase", e.old_phase.value),
            "after": word("phase", e.new_phase.value),
        },
    ),
    ev.PriorityPassed: ("event.pass", lambda e: {"player": e.player_id}),
    ev.AllPlayersPassed: ("event.all_passed", lambda e: {}),
    ev.DecisionCompleted: ("event.decision", lambda e: {"player": e.result.owner_id}),
    ev.LootPlayed: (
        "event.plays",
        lambda e: {"player": e.player_id, "card": _event_card_name(e)},
    ),
    ev.CardDiscarded: (
        "event.discards",
        lambda e: {"player": e.player_id, "card": _event_card_name(e)},
    ),
    ev.ItemGiven: (
        "event.item_given",
        lambda e: {
            "player": e.giver_id,
            "card": pretty_name(e.card_ref.card_id),
            "recipient": e.recipient_id,
        },
    ),
    ev.DestructionCommitted: (
        "event.destroyed",
        lambda e: {"card": pretty_name(e.card_ref.card_id)},
    ),
    MonsterSurvived: (
        "event.monster_survives",
        lambda e: {"card": pretty_name(e.card_ref.card_id)},
    ),
    ev.CoinsGained: (
        "event.gains_cents",
        lambda e: {"player": e.player_id, "n": e.cents},
    ),
    ev.CoinsLost: (
        "event.loses_cents",
        lambda e: {"player": e.player_id, "n": e.amount},
    ),
    ev.HpPaid: (
        "event.pays_hp",
        lambda e: {"player": e.player_id, "n": e.amount},
    ),
    ev.CoinsSpent: (
        "event.spends_cents",
        lambda e: {"player": e.player_id, "n": e.amount},
    ),
    ev.AttackDeclared: ("event.attack_declared", lambda e: {"player": e.player_id}),
    ev.CombatEntered: (
        "event.combat",
        lambda e: {
            "player": e.attacker_id,
            "monster": display_name(e.monster_name),
            "hp": e.monster_hp,
            "evasion": e.monster_evade,
        },
    ),
    ev.MonsterEnteredActiveSlot: (
        "event.monster_enters",
        lambda e: {"monster": _place(pretty_name(e.card_ref.card_id), e.slot_index)},
    ),
    ev.EventEntered: (
        "event.event_entered",
        lambda e: {"card": pretty_name(e.card_ref.card_id)},
    ),
    ev.MonsterDied: (
        "event.monster_dies",
        lambda e: {"monster": display_name(e.monster_name)},
    ),
    ev.MonsterRewardsGained: (
        "event.rewards",
        lambda e: {
            "player": e.attacker_id,
            "monster": pretty_name(e.card_ref.card_id),
        },
    ),
    ev.SoulGranted: ("event.soul", lambda e: {"player": e.player_id}),
    ev.GameWon: (
        "event.won",
        lambda e: {"player": e.player_id, "n": e.soul_count},
    ),
}


def _render_damage(event: ev.DamageDealt, debug: bool) -> str:
    if event.target_player_id:
        return _line(
            "event.damage_player", player=event.target_player_id, n=event.amount
        )
    if event.target_monster_slot is None:
        return _line("event.damage", n=event.amount)
    ref = event.target_card_ref
    name = pretty_name(ref.card_id) if ref is not None else text("place.a_monster")
    slot = f", slot {event.target_monster_slot}" if debug else ""
    monster = _place(name, event.target_monster_slot, slot)
    return _line("event.damage_monster", monster=monster, n=event.amount)


def _place(name: str, slot: int, extra: str = "") -> str:
    """Name a monster by its 1-based board position."""
    return text("place.board", name=name, position=f"{slot + 1}{extra}")


def _render_purchase(
    event: ev.PurchaseDeclared | ev.PurchaseFailed | ev.ShopBought,
) -> str:
    player = event.player_id
    if isinstance(event, ev.ShopBought):
        deck = event.slot_index is None
        key = "event.bought_from_deck" if deck else "event.bought"
        card = pretty_name(event.card_ref.card_id)
        return _line(key, player=player, card=card, n=event.cost)
    if isinstance(event, ev.PurchaseDeclared):
        return _line("event.purchase_declared", player=player)
    if event.cost is None:
        return _line("event.buys_nothing_left", player=player)
    return _line("event.buys_nothing_poor", player=player, n=event.cost)


def _entry(stack_id: int, label: str, debug: bool) -> str:
    name = _label_name(label)
    if not debug:
        return name
    return f"#{stack_id} {name}" + (f" ({label})" if label and label != name else "")


def _label_name(label: str, source: str | None = None) -> str:
    """Name a stack entry. Only names of cards and abilities come from the label."""
    kind, _, rest = label.partition(":")
    # A triggered entry is "Ability:<ability_id>:<index>" or "<CARD_ID>: <ability_id>".
    ability = rest.strip().split(":")[0]
    keys = (
        f"roll.{rest}" if kind == "Roll" else f"stack.{label}",
        f"ability_name.{ability}",
    )
    found = next((key for key in keys if key in catalog()), None)
    return text(found) if found else stack_label_name(label, source)


def _roll_name(roller: object, category: str) -> str:
    return text(f"roll.owned.{category}", player=roller)


def _roll_id(stack_id: int, debug: bool) -> str:
    return f" [roll #{stack_id}]" if debug else ""


def _event_card_name(event: ev.LootPlayed | ev.CardDiscarded) -> str:
    # Events keep their recorded payload; presentation names come from the card ID.
    return pretty_name(event.card_id) if event.card_id else event.card_name


def _render_draw(event: ev.CardDrawn) -> str:
    keys = {
        "monster_kill_treasure": "event.gains_treasure",
        "monster_kill_loot": "event.gains_loot",
    }
    return _line(
        keys.get(event.source, "event.draws"),
        player=event.player_id,
        card=pretty_name(event.card_ref.card_id),
    )


def _render_result_event(event: ev.Event, debug: bool = False) -> str:
    if isinstance(event, ev.DamageOutcome):
        return _render_damage_outcome(event, debug)
    if isinstance(event, ev.StackItemCancelled):
        entry = _entry(event.stack_id, event.label, debug)
        return _line("event.cancelled", entry=entry)
    if type(event) in _TOLD_BY:
        return _TOLD_BY[type(event)](event)
    return f"  > {event.name}"


def _render_hidden_draw(event: HiddenDraw) -> str:
    key = "event.gains_loot_hidden" if event.loot_reward else "event.draws_hidden"
    return _line(key, player=event.player_id)


def _render_hidden_look(event: HiddenPileLook) -> str:
    return _line(
        "event.pile_seen_hidden",
        player=event.player_id,
        n=event.count,
        deck=word("deck_name", event.deck),
        pile=word("pile", event.pile),
    )


def _render_roll_result(event: ev.CombatRollResult) -> str:
    key = "event.roll_result_hit" if event.is_hit else "event.roll_result_miss"
    return _line(key, n=event.roll, evasion=event.evade)


def _render_player_death(event: ev.PlayerDied) -> str:
    if event.monster_name == "unknown":  # not in a fight
        return _line("event.player_dies", player=event.player_id)
    monster = display_name(event.monster_name)
    return _line("event.killed_by", player=event.player_id, monster=monster)


def _render_shortfall(event: ev.RewardDrawShortfall) -> str:
    return _line(
        "event.drew_short",
        player=event.player_id,
        drawn=event.drawn,
        requested=event.requested,
        deck=word("deck_name", event.deck),
    )


def _render_transfer(event: ev.LootTransferred | HiddenLootTransfer) -> str:
    card = event.card_ref.card_id if isinstance(event, ev.LootTransferred) else None
    return _line(
        "event.loot_stolen" if event.stolen else "event.loot_given",
        giver=event.giver_id,
        recipient=event.recipient_id,
        card=text("cards.a_loot_card") if card is None else pretty_name(card),
    )


def _render_prevention(
    event: ev.PreventionGranted | ev.CappedPreventionGranted,
) -> str:
    target = event.target
    if isinstance(target, PlayerTarget):
        name = str(target.player_id)
    else:
        card = pretty_name(_card_id(target.card_ref))
        name = _place(card, target.slot_index)
    if isinstance(event, ev.CappedPreventionGranted):
        return _line("event.prevention_capped", target=name, n=event.limit)
    if event.entire_instance:
        return _line("event.prevention_instance", target=name)
    return _line("event.prevention", target=name, n=event.amount)


def _render_death_penalty(event: ev.DeathPenaltyPaid) -> str:
    cards = (
        ("penalty.item", event.item_destroyed),
        ("penalty.loot", event.loot_discarded),
    )
    numbers = (
        ("penalty.cents", event.cents_lost),
        ("penalty.exhausted", event.items_deactivated),
    )
    costs = (
        *(text(key, card=pretty_name(ref.card_id)) for key, ref in cards if ref),
        *(text(key, n=number) for key, number in numbers if number),
    )
    if not costs:
        return _line("event.death_penalty_nothing", player=event.player_id)
    return _line("event.death_penalty", player=event.player_id, costs=", ".join(costs))


def _render_damage_outcome(event: ev.DamageOutcome, debug: bool) -> str:
    """Name source and target from the payload, so a departed target keeps its name."""
    added = event.committed + event.prevented - event.attempted
    values = text(
        "event.damage_values_added" if added > 0 else "event.damage_values",
        attempted=event.attempted,
        added=added,
        prevented=event.prevented,
        dealt=event.committed,
    )
    used = "; ".join(
        _shield_phrase(use.kind, use.amount, pretty_name(_card_id(use.source)))
        for use in event.used
    )
    line = _line(
        "event.damage_outcome",
        source=_damage_source(event, debug),
        target=_damage_target(event, debug),
        values=values,
    )
    return line + (f" ({used})" if used else "")


def _card_id(ref: CardRef | None) -> str | None:
    return ref.card_id if ref is not None else None


def _damage_source(event: ev.DamageOutcome, debug: bool) -> str:
    ref = event.source_card_ref
    name = pretty_name(ref.card_id) if ref is not None and ref.card_id else None
    if event.source_monster_slot is not None:
        return _board_place(
            name or text("place.a_monster"), event.source_monster_slot, ref, debug
        )
    if event.source_player_id is None or (name and event.source_zone == "monster_slot"):
        # A monster's ability belongs to the monster, not its controller.
        return name or text("place.an_effect")
    player = str(event.source_player_id)
    return text("place.owned", player=player, name=name) if name else player


def _damage_target(event: ev.DamageOutcome, debug: bool) -> str:
    if event.target_player_id is not None:
        return str(event.target_player_id)
    ref = event.target_card_ref
    name = (
        pretty_name(ref.card_id)
        if ref is not None and ref.card_id
        else text("place.a_monster")
    )
    if event.target_monster_slot is None:
        return name
    return _board_place(name, event.target_monster_slot, ref, debug)


def _board_place(name: str, slot: int, ref: CardRef | None, debug: bool) -> str:
    """Name a monster by its 1-based board position; debug adds slot and copy."""
    extra = f", slot {slot}" + (f", copy {ref.instance_id}" if ref else "")
    return _place(name, slot, extra if debug else "")


def _render_observed_cards(
    event: ev.HandObserved | ev.ItemVoteCast | ev.PileObserved,
) -> str:
    if isinstance(event, ev.ItemVoteCast):
        item = event.item
        place = (
            text("place.shop", slot=item.slot_index + 1)
            if isinstance(item, ShopItemTarget)
            else str(item.player_id)
        )
        if event.copy_number is not None:
            place = text("place.copy", place=place, n=event.copy_number)
        card = pretty_name(item.card_ref.card_id)
        return _line("event.vote", player=event.voter, card=card, place=place)
    cards = ", ".join(pretty_name(card.card_id) for card in event.cards)
    cards = cards or text("cards.empty")
    if isinstance(event, ev.HandObserved):
        return _line("event.hand_seen", player=event.player_id, cards=cards)
    key = "event.pile_revealed" if event.viewer is None else "event.pile_seen"
    return _line(
        key,
        deck=word("deck_name", event.deck),
        pile=word("pile", event.pile),
        cards=cards,
    )


def _render_moved_top(event: ev.PileTopMoved) -> str:
    return _line(
        "event.top_discarded" if event.pile == "deck" else "event.top_returned",
        deck=word("deck_name", event.deck),
        card=pretty_name(event.card_ref.card_id),
    )


def _render_found_item(event: ev.ItemFound) -> str:
    return _line(
        "event.item_found",
        player=event.player_id,
        deck=word("deck_name", event.deck),
        card=pretty_name(event.card_ref.card_id),
    )


# Events whose sentence depends on what they hold.
_TOLD_BY: dict[type[ev.Event], Callable[..., str]] = {
    HiddenDraw: _render_hidden_draw,
    HiddenLootTransfer: _render_transfer,
    HiddenPileLook: _render_hidden_look,
    ev.LootTransferred: _render_transfer,
    ev.CombatRollResult: _render_roll_result,
    ev.DeathPenaltyPaid: _render_death_penalty,
    ev.HandObserved: _render_observed_cards,
    ev.ItemFound: _render_found_item,
    ev.ItemVoteCast: _render_observed_cards,
    ev.PileObserved: _render_observed_cards,
    ev.PileTopMoved: _render_moved_top,
    ev.PlayerDied: _render_player_death,
    ev.PreventionGranted: _render_prevention,
    ev.CappedPreventionGranted: _render_prevention,
    ev.RewardDrawShortfall: _render_shortfall,
}


def render_events(
    events: Sequence[ev.Event],
    *,
    debug: bool = False,
    pending: Sequence[RollView] = (),
) -> str:
    """Format a sequence of events as a multi-line narrative.

    ``pending`` names dice placed before this narrative, such as the
    observation's current rolls.
    """
    rolls: RollNames = {
        die.stack_id: _roll_name(die.roller, die.category.value) for die in pending
    }
    lines = []
    for event in events:
        lines.append(render_event(event, debug=debug, rolls=rolls))
        if isinstance(event, ev.RollPlaced):
            rolls[event.stack_id] = _roll_name(event.roller, event.category.value)
    return "\n".join(lines)


# ─── Full board ───────────────────────────────────────────────────────────────


def card_status(card: CardView) -> str:
    parts = []
    if card.charged is not None:
        parts.append(text("card.charged" if card.charged else "card.exhausted"))
    if card.eternal:
        parts.append(text("card.eternal"))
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
    stats = text(
        "player.stats",
        hp=player.hp,
        max_hp=player.max_hp,
        attack=player.attack + player.attack_bonus,
    )
    resources = text(
        "player.resources",
        cents=player.cents,
        souls=player.soul_total,
        loot=player.hand_size,
    )
    shields = (
        ("player.shield", player.prevent_damage),
        ("player.whole_shields", player.prevent_damage_instances),
        ("player.damage_cap", player.damage_cap),
    )
    stats += "".join(f" | {text(key, n=n)}" for key, n in shields if n)
    stats += "".join(
        f" | {text('player.capped_shield', n=n)}" for n in player.capped_shields
    )
    zones = [("player.items", player.items), ("player.souls", player.souls)]
    if player.curses:
        zones.append(("player.curses", player.curses))
    return "\n".join(
        (
            f"{player.seat} · {name} | {stats} | {resources}",
            *(f"  {text(key, cards=_card_row(view, zone))}" for key, zone in zones),
        )
    )


def _monster_row(monster: MonsterView) -> str:
    name = f"{monster.slot + 1}. {monster.card.name}"
    if monster.is_event:
        return text("monster.event", name=name)
    coins, loot, treasure, soul = monster.reward
    modifiers = "; ".join(
        text(
            "monster.modifier",
            attack=f"{item.attack_delta:+d}",
            evasion=f"{item.evade_delta:+d}",
            turn=item.expires_turn,
        )
        for item in monster.modifiers
    )
    covered = ", ".join(card.name for card in monster.covered)
    shields = (
        ("monster.shield", monster.prevent_damage),
        ("monster.whole_shields", monster.prevent_damage_instances),
    )
    extras = (
        *((text("monster.covered", cards=covered),) if covered else ()),
        *((text("monster.temporary", modifiers=modifiers),) if modifiers else ()),
        *(text(key, n=n) for key, n in shields if n),
        *(text("monster.capped_shield", n=n) for n in monster.capped_shields),
    )
    stats = text(
        "monster.stats",
        name=name,
        hp=monster.hp,
        max_hp=monster.max_hp,
        attack=monster.attack + monster.attack_bonus,
        evasion=monster.evade + monster.evade_bonus,
    )
    reward = text(
        "monster.reward",
        coins=coin_reward(coins, monster.reward_coin_roll),
        loot=loot,
        treasure=treasure,
        souls=int(soul),
    )
    return "\n".join((stats, *(f"   {line}" for line in (reward, *extras))))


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
    monster = _place(preview.monster.name, preview.slot, slot)
    attack = text(
        "preview.attack",
        player=preview.attacker,
        monster=monster,
        n=preview.required_roll,
    )
    rows = [text("preview.title"), f"  {attack}"]
    if preview.roll is None or preview.is_hit is None:
        return (*rows, f"  {text('preview.waiting')}")
    rows.append(f"  {_preview_outcome(preview, debug)}")
    if preview.shields:
        shields = "; ".join(map(_shield_text, preview.shields))
        rows.append(f"  {text('preview.shields', shields=shields)}")
    return tuple(rows)


def _preview_outcome(preview: CombatPreviewView, debug: bool) -> str:
    roll_id = (
        _roll_id(preview.roll_stack_id, debug)
        if preview.roll_stack_id is not None
        else ""
    )
    recipient = (
        preview.monster.name
        if preview.recipient_player is None
        else str(preview.recipient_player)
    )
    damage = (
        text("preview.damage", n=preview.damage, target=recipient)
        if preview.damage
        else text("preview.no_damage")
    )
    status = "final" if preview.finalized else "provisional"
    key = f"preview.{status}_{'hit' if preview.is_hit else 'miss'}"
    return text(key, n=preview.roll, id=roll_id, damage=damage)


def _shield_text(shield: ShieldView) -> str:
    source = shield.source.name if shield.source else ""
    return _shield_phrase(shield.kind, shield.amount, source)


def _shield_phrase(kind: str, amount: int, source: str) -> str:
    """Describe a preview shield, or its use in a damage outcome."""
    number = f"{amount:+d}" if kind == "modify" else amount
    key = f"shield.{kind}"
    if key not in catalog():
        return kind.replace("_", " ")
    return text(key, source=source, n=number)


def stack_entry_name(entry: StackView) -> str:
    return _label_name(entry.label, entry.source.name if entry.source else None)


def _stack_label(view: Observation, entry: StackView, debug: bool = False) -> str:
    resolving = " · resolving" if entry.resolving else ""
    targets = ", ".join(stack_target(view, target, debug) for target in entry.targets)
    if not targets and entry.kind in DAMAGE_KINDS:
        targets = text("stack.no_target")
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
        card = target.card_ref
        name = pretty_name(card.card_id) if card else text("place.monster")
        slot = f", slot {target.slot_index}" if debug else ""
        return _place(name, target.slot_index, slot)
    if isinstance(target, (RollTarget, StackItemTarget)):
        return _pending_target(view, target, debug)
    if isinstance(target, PileTarget):
        return f"{word('deck_name', target.deck)} {word('pile', target.pile)}"
    return f"{pretty_name(target.card_ref.card_id)} ({target.player_id})"


def _pending_target(
    view: Observation, target: RollTarget | StackItemTarget, debug: bool
) -> str:
    if isinstance(target, RollTarget):
        die = next((die for die in view.rolls if die.stack_id == target.stack_id), None)
        name = (
            _roll_name(die.roller, die.category.value) if die else text("roll.unknown")
        )
        return name + _roll_id(target.stack_id, debug)
    entry = next((e for e in view.stack if e.stack_id == target.stack_id), None)
    name = stack_entry_name(entry) if entry else text("stack.unknown")
    return name + (f" [#{target.stack_id}]" if debug else "")


def render_inspection(card: CardView, current: str = "", *, debug: bool = False) -> str:
    identity = f"Physical copy {card.ref.instance_id}" if debug else ""
    if debug and card.zone_entry_id:
        identity += f" · {card.zone_entry_id}"
    lines = (
        f"{card.name}{card_status(card)}",
        identity,
        current,
        *card_sentences(card),
    )
    return "\n".join(line for line in lines if line)


def current_card_state(view: Observation, card: CardView) -> str:
    for monster in view.monsters:
        if monster.card == card:
            return _monster_row(monster)
    for player in view.players:
        if player.character == card:
            return _player_row(view, player)
    return ""
