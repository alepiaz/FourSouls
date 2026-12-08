"""
Sprint 9 acceptance test — Event cards in monster deck.

Scenarios
---------
1. Event card in slot cannot be attacked (no AttackMonster legal action for it).

2. Event card triggers on slot-fill: EventEntered is emitted and the triggered
   ability is pushed onto the stack.

3. When all players pass, the event effect resolves: the inner effect fires and
   the event card is moved to monster discard (slot is cleared).

4. On resolution, uncover a previous occupant or refill the vacant slot.
   Empty supply leaves it vacant; consecutive events each get a priority round.
"""

from __future__ import annotations

import pytest

from agents.pass_bot import choose_command as pass_command
from foursouls.cards.loot import BUTTER_BEAN, LOOT_COIN
from foursouls.cards.monsters import (
    BONY,
    CURSED_CHEST,
    FLY,
    WE_NEED_TO_GO_DEEPER,
    make_monster_in_play,
)
from foursouls.cli.app import build_demo_game
from foursouls.engine.events import (
    CombatRollResult,
    EventEntered,
    MonsterEnteredActiveSlot,
    StackItemCancelled,
    StackItemPushed,
    StackItemResolved,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.target import PileCardTarget, StackItemTarget
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_event_order,
    declare_attack,
    decline_pile_choice,
    pass_die,
    reach_action,
    roll_and_pass,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _advance_to_action(g) -> None:
    while g.state.phase != Phase.ACTION:
        g.step(pass_command(g.observe(g.acting_seat)))


def _plant_event(g, card_id, slot=0) -> CardRef:
    """Directly place an event card in a slot via make_monster_in_play."""
    ref = CardRef(InstanceId(f"evt-{card_id}"), card_id)
    monster = make_monster_in_play(ref)
    assert monster.is_event
    g.zones.monster_slots.set(slot, monster)
    return ref


def _collect_all_events(g, *, steps=200):
    """Run the game (pass-bot) for up to `steps` steps, collecting all events."""
    all_events = []
    for _ in range(steps):
        if g.game_over:
            break
        actions = g.legal_commands()
        if not actions:
            break
        result = g.step(actions[0])
        all_events.extend(result.events)
    return all_events


# ---------------------------------------------------------------------------
# R9.1: event slots are not legal attack targets
# ---------------------------------------------------------------------------


def test_event_slot_not_attackable():
    """AttackMonster is not offered for a slot containing an event card."""
    g = build_demo_game(["P1", "P2"], seed=0)
    _advance_to_action(g)

    _plant_event(g, CURSED_CHEST, slot=0)

    legal = g.legal_commands()
    attack_slots = {cmd.slot_index for cmd in legal if isinstance(cmd, AttackMonster)}
    assert 0 not in attack_slots, "Event slot must not be a legal attack target"


# ---------------------------------------------------------------------------
# R9.2: EventEntered + stack push when event enters via place_monster_card
# ---------------------------------------------------------------------------


def test_event_entered_emitted_on_refill():
    """
    When a monster dies and the replacement draw is an event card,
    EventEntered is emitted and the triggered ability is pushed onto the stack.
    """

    g = build_demo_game(["P1", "P2"], seed=0)
    _advance_to_action(g)

    # Put a CURSED_CHEST card on top of the monster deck
    event_ref = CardRef(InstanceId("event-top"), CURSED_CHEST)
    g.zones.monster_deck.cards.append(event_ref)  # drawn next (draw pops from end)

    # Plant a 1-HP, evade-1 monster in slot 0 (guaranteed kill)
    g.zones.monster_slots.set(
        0,
        MonsterInPlay(
            card_ref=CardRef(InstanceId("easy-kill")),
            base_hp=1,
            current_hp=1,
            evade=1,
            reward_coin=0,
            has_soul=False,
        ),
    )

    # Kill it: attack + repeated rolls until dead
    from foursouls.model.commands import AttackMonster

    choose_attack(g, AttackMonster(slot_index=0))

    all_events = []
    for _ in range(20):
        result = roll_and_pass(g)
        all_events.extend(result.events)
        from foursouls.engine.events import MonsterDied

        if any(isinstance(e, MonsterDied) for e in result.events):
            break

    entered = [e for e in all_events if isinstance(e, EventEntered)]
    assert entered, "EventEntered not emitted after refill with event card"
    assert entered[0].slot_index == 0
    assert entered[0].card_ref.card_id == CURSED_CHEST

    pushed = [e for e in all_events if isinstance(e, StackItemPushed)]
    assert any("CURSED_CHEST" in e.label for e in pushed), (
        "Event trigger not pushed to stack"
    )


# ---------------------------------------------------------------------------
# R9.2: Restore or refill after event resolution
# ---------------------------------------------------------------------------


def _ordered_game(monkeypatch, card_ids, *, start=True):
    """One-slot fixture, using real YAML cards and setup, in explicit draw order."""
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    refs = [
        CardRef(InstanceId(f"monster-{i}"), card_id)
        for i, card_id in enumerate(card_ids)
    ]
    players = [
        PlayerState(player_id=PlayerId(pid), max_hp=2, hp=2) for pid in ("P1", "P2")
    ]
    g = setup_game(
        GameState.from_players(players),
        loot_cards=[
            CardRef(InstanceId(f"loot-{i}"), card_id)
            for i, card_id in enumerate([LOOT_COIN] * 6 + [BUTTER_BEAN])
        ],
        treasure_cards=[],
        monster_cards=list(reversed(refs)),
        rng=RNG(seed=0),
        monster_slot_count=1,
        check_conservation=True,
    )
    if start:
        reach_action(g)
        assert g.state.phase == Phase.ACTION and g.stack.empty()
    return g, refs


def _kill_fly(g, monkeypatch):
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    choose_attack(g, AttackMonster(0))
    return roll_and_pass(g).events


def _pass_round(g):
    g.step(PassPriority())
    return g.step(PassPriority()).events


def test_event_slot_refills_from_discard(monkeypatch):
    g, (fly, event) = _ordered_game(monkeypatch, [FLY, CURSED_CHEST])
    _kill_fly(g, monkeypatch)
    assert g.zones.monster_slots.get(0).card_ref == event
    _pass_round(g)
    assert g.zones.monster_slots.get(0).card_ref == event
    pass_die(g)
    assert g.zones.monster_slots.get(0).card_ref == fly
    assert not g.pending_monster_refills and g.stack.empty()
    g.assert_card_conservation()


def test_event_slot_refilled_after_resolution_available_supply(monkeypatch):
    g, (fly, event, replacement) = _ordered_game(
        monkeypatch,
        [FLY, WE_NEED_TO_GO_DEEPER, BONY],
    )
    _kill_fly(g, monkeypatch)
    assert g.zones.monster_slots.get(0).card_ref == event
    assert g.zones.monster_deck.cards == [replacement]
    choose_event_order(g)
    g.step(PassPriority())
    assert g.zones.monster_slots.get(0).card_ref == event
    assert g.zones.monster_deck.cards == [replacement]
    g.step(PassPriority())
    events = decline_pile_choice(g).events + _pass_round(g)
    assert g.zones.monster_discard.empty()
    assert set(g.zones.monster_deck.cards) == {fly, event}
    monster = g.zones.monster_slots.get(0)
    assert monster.card_ref == replacement
    assert g.zone_identities.is_active(monster.zone_entry_id)
    assert (
        len(
            [
                e
                for e in events
                if isinstance(e, MonsterEnteredActiveSlot) and e.card_ref == replacement
            ]
        )
        == 1
    )
    declare_attack(g)
    if not g.attack_target_pending:
        declare_attack(g)
    assert AttackMonster(0) in g.legal_commands()
    assert g.stack.empty() and not g.pending_monster_refills


@pytest.mark.parametrize("pick_all", [False, True])
def test_deeper_returns_exact_discarded_copies_in_chosen_order(monkeypatch, pick_all):
    game, (occupant, event, bottom, first, excluded, second, third) = _ordered_game(
        monkeypatch, [FLY, WE_NEED_TO_GO_DEEPER, BONY, FLY, CURSED_CHEST, FLY, BONY]
    )
    deck = game.zones.monster_deck.cards
    discard = game.zones.monster_discard.cards
    for card in (first, excluded, second, third):
        deck.remove(card)
        discard.append(card)
    choose_attack(game, AttackMonsterDeck())
    game.step(PlaceRevealedMonster(0), actor=game.acting_seat)
    choose_event_order(game, first="return_monsters")
    _pass_round(game)
    assert not game.state.turn_flags.attack_used
    assert game.zones.monster_slots.get(0).card_ref == event
    _pass_round(game)
    owner = game.acting_seat
    opponent = next(seat for seat in game.state.turn_order if seat != owner)

    def options():
        return {
            action.command.target.card_ref: action.command
            for action in game.get_legal_actions(actor=owner)
            if isinstance(action.command, ChooseTarget)
            and isinstance(action.command.target, PileCardTarget)
        }

    assert set(options()) == {first, second, third}
    saved = options()[second]
    with pytest.raises(ValueError, match="authorized acting seat"):
        game.step(saved, actor=opponent)
    assert game.get_legal_actions(actor=opponent) == []
    game.step(saved, actor=owner)
    assert discard == [first, excluded, second, third] and deck == [bottom]
    assert set(options()) == {first, third}
    with pytest.raises(ValueError):
        game.step(saved, actor=owner)
    game.step(options()[first], actor=owner)
    if pick_all:
        game.step(options()[third], actor=owner)
        assert deck == [bottom, third, first, second] and discard == [excluded, event]
    else:
        decline_pile_choice(game)
        assert deck == [bottom, first, second] and discard == [excluded, third, event]
    assert game.zones.monster_slots.get(0).card_ref == occupant
    assert game.stack.empty()
    game.assert_card_conservation()


def test_consecutive_events_have_separate_priority_windows(monkeypatch):
    g, (fly, first, second, replacement) = _ordered_game(
        monkeypatch,
        [FLY, WE_NEED_TO_GO_DEEPER, CURSED_CHEST, BONY],
    )
    initial = _kill_fly(g, monkeypatch)
    assert [e.card_ref for e in initial if isinstance(e, EventEntered)] == [first]
    choose_event_order(g)
    first_stack_id = g.stack.top().stack_id
    g.step(PassPriority())
    assert g.stack.top().stack_id == first_stack_id
    g.step(PassPriority())
    events = decline_pile_choice(g).events
    assert [e.stack_id for e in events if isinstance(e, StackItemResolved)] == [
        first_stack_id
    ]
    assert g.zones.monster_slots.get(0).card_ref == first
    events = _pass_round(g)
    assert [e.card_ref for e in events if isinstance(e, EventEntered)] == [second]
    assert g.zones.monster_slots.get(0).card_ref == second
    assert g.zones.monster_discard.cards == [fly, first]
    assert g.zones.monster_deck.cards == [replacement]
    second_stack_id = g.stack.top().stack_id
    assert second_stack_id != first_stack_id
    assert g.priority.current() == g.state.active_player_id
    assert not g.priority.passed
    assert AttackMonster(0) not in g.legal_commands()
    g.step(PassPriority())
    assert g.stack.top().stack_id == second_stack_id
    g.step(PassPriority())
    die_id = g.stack.top().stack_id
    events = pass_die(g).events
    assert [e.stack_id for e in events if isinstance(e, StackItemResolved)] == [
        die_id,
        second_stack_id,
    ]
    assert g.zones.monster_slots.get(0).card_ref == replacement
    assert g.zones.monster_discard.empty()
    assert set(g.zones.monster_deck.cards) == {fly, first, second}
    assert g.stack.empty() and not g.pending_monster_refills
    if not g.attack_target_pending:
        declare_attack(g)
    assert AttackMonster(0) in g.legal_commands()


def test_covered_event_restores_occupant_without_drawing(monkeypatch):
    g, (bony, event, replacement) = _ordered_game(
        monkeypatch,
        [BONY, CURSED_CHEST, FLY],
    )
    covered = g.zones.monster_slots.get(0)
    old_entry = covered.zone_entry_id

    def subscriptions():
        return [
            item.zone_entry_id
            for item in g.event_dispatcher.subscriptions_for(CombatRollResult)
            if item.ability.source.card_ref == bony
        ]

    assert subscriptions() == [old_entry]
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    choose_attack(g, AttackMonsterDeck())
    g.step(PlaceRevealedMonster(0))
    assert g.zones.monster_slots.get(0).card_ref == event
    assert not g.zone_identities.is_active(old_entry)
    assert subscriptions() == []
    _pass_round(g)
    events = pass_die(g).events
    assert g.zones.monster_slots.get(0) is covered
    assert covered.card_ref == bony
    assert covered.zone_entry_id != old_entry
    assert g.zone_identities.is_active(covered.zone_entry_id)
    assert subscriptions() == [covered.zone_entry_id]
    g.assert_card_conservation()
    assert g.zones.monster_deck.cards == [replacement]
    assert g.zones.monster_discard.cards == [event]
    assert [e.card_ref for e in events if isinstance(e, MonsterEnteredActiveSlot)] == [
        bony
    ]
    assert not g.pending_monster_refills


def test_setup_event_refills_before_action(monkeypatch):
    g, (event, replacement) = _ordered_game(
        monkeypatch,
        [WE_NEED_TO_GO_DEEPER, FLY],
        start=False,
    )
    assert g.state.phase == Phase.START
    assert g.zones.monster_slots.get(0).card_ref == replacement
    reach_action(g)
    assert g.state.phase == Phase.ACTION
    assert g.zones.monster_slots.get(0).card_ref == replacement
    assert g.zones.monster_deck.cards == [event]
    assert g.zones.monster_discard.empty()
    if not g.attack_target_pending:
        declare_attack(g)
    assert AttackMonster(0) in g.legal_commands()


def test_cancelled_event_refills_without_resolving_inner_effect(monkeypatch):
    from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
    from foursouls.rulesets.common.effects import CancelStackItemEffect

    g, (fly, event, replacement) = _ordered_game(
        monkeypatch,
        [FLY, WE_NEED_TO_GO_DEEPER, BONY],
    )
    _kill_fly(g, monkeypatch)
    choose_event_order(g, first="return_monsters")
    p1 = g.state.get_player(PlayerId("P1"))
    bean = next(c for c in p1.hand if c.card_id == BUTTER_BEAN)
    target = StackItemTarget(stack_id=g.stack.top().stack_id)
    command = PlayLoot(card_ref=bean, target=target)
    assert command not in [action.command for action in g.get_legal_actions()]
    with pytest.raises(ValueError, match="Illegal command"):
        g.step(command)
    assert bean in p1.hand
    g.push_to_stack(
        controller_id=p1.player_id,
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect=CancelStackItemEffect(target.stack_id, g.stack, g.log),
    )
    events = _pass_round(g)
    assert any(isinstance(e, StackItemCancelled) for e in events)
    assert g.state.turn_flags.attack_used
    assert g.zones.monster_slots.get(0).card_ref == event
    assert g.stack.top().metadata.ability_id == "return_monsters"
    _pass_round(g)
    decline_pile_choice(g)
    assert g.zones.monster_slots.get(0).card_ref == replacement
    assert g.zones.monster_discard.empty()
    assert set(g.zones.monster_deck.cards) == {fly, event}
    assert bean not in g.zones.loot_discard.cards
    assert g.stack.empty() and not g.pending_monster_refills


# ---------------------------------------------------------------------------
# R9.4: Events in the real deck don't break the game
# ---------------------------------------------------------------------------


def test_game_with_event_cards_completes():
    """
    A full game with event cards in the monster deck runs without error.
    combat_bot drives to win; game terminates normally.
    """
    import agents.combat_bot as combat_bot
    from foursouls.rulesets.common.combat import SOULS_TO_WIN

    g = build_demo_game(["P1", "P2"], seed=7)

    # Pre-load souls so we don't need too many turns
    p1 = g.state.get_player(PlayerId("P1"))
    for i in range(SOULS_TO_WIN - 1):
        p1.souls.append(CardRef(InstanceId(f"pre-{i}")))

    # Drain the stack first — event cards from setup may hold EventCardEffect items
    # that will clear a slot when they resolve. Plant the monster only after the
    # stack is empty to avoid having the plant overwritten by event resolution.
    while g.state.phase != Phase.ACTION:
        g.step(pass_command(g.observe(g.acting_seat)))

    # Plant a guaranteed-kill soul monster into whichever slot is empty (or slot 0).
    target_slot = next(
        (i for i in range(2) if g.zones.monster_slots.get(i) is None),
        0,
    )
    g.zones.monster_slots.set(
        target_slot,
        MonsterInPlay(
            card_ref=CardRef(InstanceId("boss")),
            base_hp=1,
            current_hp=1,
            evade=1,
            has_soul=True,
        ),
    )

    for _ in range(2000):
        if g.game_over:
            break
        g.step(combat_bot.choose_command(g.observe(g.acting_seat)))
    else:
        raise AssertionError("Game did not terminate within step limit")

    assert g.game_over
