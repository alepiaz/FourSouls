"""R26 combat, death and rewards pack C: no-primitive events and treasures.

Printed card text (Base Game V2, official card pages):
- Troll Bombs (Bad Event Card): "Take 2 damage!"
- Dark Chest, first printing (Good Event Card): "Roll- 1-2: Loot 1. 3-4: Gain
  3 cents. 5-6: Take 2 damage."
- Suicide King (Passive Treasure Card): "Each time you die, before paying
  penalties, loot 3."
- Razor Blade (Active Treasure Card, 3+ player card): "[Tap] Deal 1 damage to a
  player."

Declared interpretations: an event's "you" is the active player; a dead seat
stays a legal target of "a player"; Suicide King's "loot 3" is three printed
loot instructions in one ability, equivalent to one loot-3 action because no
current replacement tells them apart; "Take N damage" on an event is sourced
from the event card, while the rulebook makes the game the source (the same
deviation as the R26 pack A events; no card reads that source yet). Razor Blade
is a 3+ player card, but the engine has no player-count setup filter, so a
custom two-player layout does not remove it.
"""

from dataclasses import asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import CLOTTY, FLY, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY, TREASURE_REGISTRY
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.dice import RollCategory
from foursouls.engine.events import (
    CardDrawn,
    CoinsGained,
    DamageDealt,
    DeathPenaltyPaid,
    EventEntered,
    ItemActivated,
    PlayerDied,
    RollFinalized,
    StackItemPushed,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    BuyShop,
    DeclareAttack,
    EndTurn,
    PassPriority,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import ItemTarget, PlayerTarget
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    pass_cycle,
    reach_action,
)

A, B, C = PlayerId("P1"), PlayerId("P2"), PlayerId("P3")
TROLL_BOMBS = CardId("TROLL_BOMBS")
DARK_CHEST = CardId("DARK_CHEST")
SUICIDE_KING = CardId("SUICIDE_KING")
RAZOR_BLADE = CardId("RAZOR_BLADE")
EVENTS = (TROLL_BOMBS, DARK_CHEST)
ITEMS = (SUICIDE_KING, RAZOR_BLADE)
PACK = (*EVENTS, *ITEMS)
NAMES = {
    TROLL_BOMBS: "Troll Bombs",
    DARK_CHEST: "Dark Chest",
    SUICIDE_KING: "Suicide King",
    RAZOR_BLADE: "Razor Blade",
}
BLADE_ABILITY = "razor_blade_damage"
KING_ABILITY = "suicide_king_loot"
EVENT_INSTANCE = InstanceId("monster-9")
SUBSCRIBED_EVENTS = (EventEntered, PlayerDied)


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _first(game, decision):
    return game.legal_commands(actor=decision.owner_id)[0]


def _subscriptions(game, card):
    return sorted(
        (entry.ability.definition.ability_id, entry.ability.controller_id)
        for event_type in SUBSCRIBED_EVENTS
        for entry in game.event_dispatcher.subscriptions_for(event_type)
        if entry.ability.source.card_ref.card_id == card
    )


def _snapshot(game):
    """Everything a rejected command must leave untouched."""
    return (
        game.rng._r.getstate(),
        asdict(game.state),
        tuple(game.log.events),
        tuple((item.stack_id, item.label) for item in game.stack.items()),
        game.pending_decision,
        game.priority.current(),
        frozenset(game.priority.passed),
        game.zone_identities.active_bindings(),
        tuple(physical_locations(game)),
        tuple(
            (sub.subscription_id, sub.ability.instance_id)
            for event_type in SUBSCRIBED_EVENTS
            for sub in game.event_dispatcher.subscriptions_for(event_type)
        ),
        tuple(sorted(game.pending_monster_refills)),
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _locations(game, card):
    return [where for where, ref in physical_locations(game) if ref == card]


def _presentation(game, viewer, *, debug=False):
    view = game.observe(viewer)
    return "\n".join(
        (
            render_board(view, debug=debug),
            render_events(view.events, debug=debug),
            *menu_labels(build_menu(view, debug=debug)),
        )
    )


def _public(game, viewer):
    text = _presentation(game, viewer)
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    return text


def _world(
    monkeypatch,
    *,
    event=None,
    faces=(),
    seats=(A, B),
    seed=0,
    items=None,
    hp=None,
    cents=None,
    treasure_top=None,
):
    """Deal Clotty to slot 1 and Fly to slot 2; `event` waits on the deck top.

    `items` maps a seat to (instance, card) pairs placed in play before setup,
    `faces` scripts the die, and every other random choice uses seed 0.
    """
    players = [PlayerState(seat, 10, 10) for seat in seats]
    for seat, owned in (items or {}).items():
        for instance, card in owned:
            players[seats.index(seat)].items.append(ItemInPlay(_ref(instance, card)))
    for seat, value in (hp or {}).items():
        players[seats.index(seat)].hp = value
    for seat, value in (cents or {}).items():
        players[seats.index(seat)].cents = value
    treasures = [_ref(f"treasure-{n}", DRY_BABY) for n in range(6)]
    if treasure_top is not None:
        treasures.append(_ref("treasure-top", treasure_top))
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(16)],
        treasure_cards=treasures,
        # The deck deals from its end: Clotty first, then Fly, then the event.
        monster_cards=[
            *(_ref(f"monster-{n + 2}", FLY) for n in range(4)),
            *([CardRef(EVENT_INSTANCE, event)] if event else []),
            _ref("monster-1", FLY),
            _ref("monster-0", CLOTTY),
        ],
        rng=RNG(seed=seed),
        starting_hand_size=0,
        monster_slot_count=2,
        check_conservation=True,
    )
    if faces is not None:
        rolls = iter(faces)
        monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    assert game.zones.monster_slots.get(0).card_ref.card_id == CLOTTY
    return game


def _settle(game, answer=_first):
    """Pass priority and answer choices until the stack is empty."""
    events = []
    for _ in range(60):
        decision = game.pending_decision
        if decision is not None:
            events += game.step(answer(game, decision), actor=decision.owner_id).events
        elif game.stack.empty():
            break
        else:
            events += pass_cycle(game).events
    assert game.stack.empty() and game.pending_decision is None
    return events


def _advance(game, stop):
    """Pass and answer until `stop(game)`; return the events so far."""
    events = []
    for _ in range(80):
        if stop(game):
            return events
        decision = game.pending_decision
        if decision is not None:
            events += game.step(_first(game, decision), actor=decision.owner_id).events
        else:
            events += pass_cycle(game).events
    raise AssertionError("never reached the wanted state")


def _top_label(game):
    top = game.stack.top()
    return top.label if top is not None else ""


def _clotty_gone(game):
    slot = game.zones.monster_slots.get(0)
    return slot is None or slot.card_ref.card_id != CLOTTY


def _reveal(game, *, active=A):
    """Kill Clotty so the deck-top event enters; settle everything."""
    if active != A:
        complete_turn(game)
        reach_action(game)
        assert game.acting_seat == active
    choose_attack(game, AttackMonster(0))
    events = _advance(game, _clotty_gone)
    return events + _settle(game)


def _reveal_to(game, label, *, active=A):
    """Kill Clotty and stop with the stack top carrying `label`."""
    if active != A:
        complete_turn(game)
        reach_action(game)
    choose_attack(game, AttackMonster(0))
    return _advance(game, lambda g: label in _top_label(g))


def _damage(events, *, player):
    return [
        (e.amount, e.damage_type, e.source_card_ref, e.source_player_id)
        for e in events
        if isinstance(e, DamageDealt) and e.target_player_id == player
    ]


def _pushed(events, fragment):
    return [e for e in events if isinstance(e, StackItemPushed) and fragment in e.label]


def _hp(game):
    return {seat: game.state.get_player(seat).hp for seat in game.state.turn_order}


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


# ── Definitions ──────────────────────────────────────────────────────────────


def test_events_are_registered_with_printed_data_outside_the_default_demo():
    troll = get_monster_def(TROLL_BOMBS)
    assert troll.is_event and troll.event_effect is None
    assert [a.ability_id for a in troll.abilities] == ["troll_bombs_damage"]
    chest = get_monster_def(DARK_CHEST)
    assert chest.is_event and chest.abilities == ()
    assert chest.event_effect is not None
    for definition in (troll, chest):
        assert (definition.base_hp, definition.attack, definition.evade) == (0, 0, 0)
        assert not (definition.is_boss or definition.has_soul)
    for card in PACK:
        assert pretty_name(card) == NAMES[card]
        for seed in (0, 1):
            assert card not in _demo_card_ids(build_demo_game(seed=seed))


def test_treasures_are_registered_with_printed_data():
    king = TREASURE_REGISTRY[SUICIDE_KING]
    assert (king.name, king.activations) == ("Suicide King", ())
    (ability,) = king.abilities
    assert ability.ability_id == KING_ABILITY
    assert ability.trigger.event_type == "PlayerDied"
    assert [effect.type for effect in ability.effects] == ["draw_controller_loot"] * 3
    blade = TREASURE_REGISTRY[RAZOR_BLADE]
    assert (blade.name, blade.abilities) == ("Razor Blade", ())
    (activation,) = blade.activations
    assert activation.ability_id == BLADE_ABILITY
    assert [cost.type for cost in activation.costs] == ["tap_source"]
    assert activation.target_type == "player"
    assert not blade.eternal and not king.eternal


# ── Troll Bombs ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("active", [A, B])
def test_troll_bombs_deals_two_damage_to_the_active_player_only(monkeypatch, active):
    game = _world(monkeypatch, event=TROLL_BOMBS, faces=[6, 6], seats=(A, B, C))
    events = _reveal(game, active=active)
    bombs = CardRef(EVENT_INSTANCE, TROLL_BOMBS)
    others = [seat for seat in (A, B, C) if seat != active]
    assert _damage(events, player=active) == [(2, "ability", bombs, active)]
    assert all(_damage(events, player=seat) == [] for seat in others)
    assert _hp(game)[active] == 8 and all(_hp(game)[s] == 10 for s in others)
    assert len(_pushed(events, "troll_bombs_damage")) == 1
    entered = next(i for i, e in enumerate(events) if isinstance(e, EventEntered))
    hit = next(
        i
        for i, e in enumerate(events)
        if isinstance(e, DamageDealt) and e.target_player_id == active
    )
    assert entered < hit
    # The event is discarded once its ability resolves; the slot refills.
    assert game.zones.monster_discard.cards[-1] == bombs
    assert _locations(game, bombs) == [
        f"monster_discard[{len(game.zones.monster_discard.cards) - 1}]"
    ]
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    assert _subscriptions(game, TROLL_BOMBS) == []
    game.assert_card_conservation()


def test_troll_bombs_listens_once_while_in_play_and_leaves_no_listener(monkeypatch):
    game = _world(monkeypatch, event=TROLL_BOMBS, faces=[6, 6])
    assert _subscriptions(game, TROLL_BOMBS) == []  # still in the deck
    _reveal_to(game, "troll_bombs_damage")
    assert _subscriptions(game, TROLL_BOMBS) == [("troll_bombs_damage", A)]
    # Everything off turn is rejected and nothing changes, die and RNG included.
    _rejected(game, PassPriority(), B)
    _rejected(game, EndTurn(), A)
    _rejected(game, DeclareAttack(), B)
    _rejected(game, AttackMonster(0), A)
    bombs = CardRef(EVENT_INSTANCE, TROLL_BOMBS)
    assert len(_locations(game, bombs)) == 1
    game.assert_card_conservation()
    _settle(game)
    assert _subscriptions(game, TROLL_BOMBS) == []
    assert len(_locations(game, bombs)) == 1


def test_troll_bombs_can_kill_the_active_player_through_the_death_steps(monkeypatch):
    game = _world(monkeypatch, event=TROLL_BOMBS, faces=[6, 6], hp={A: 2})
    events = _reveal(game)
    kinds = [type(e) for e in events]
    assert _hp(game)[A] == 0 and game.state.get_player(A).death_resolved
    (died,) = [e for e in events if isinstance(e, PlayerDied)]
    assert died.player_id == A
    assert kinds.index(DamageDealt) < kinds.index(PlayerDied)
    assert kinds.index(PlayerDied) < kinds.index(DeathPenaltyPaid)
    assert game.state.get_player(B).hp == 10
    game.assert_card_conservation()


def test_troll_bombs_is_prevented_by_damage_prevention(monkeypatch):
    """The 2 damage goes through the shared pipeline, so Dry Baby caps it at 1."""
    game = _world(
        monkeypatch,
        event=TROLL_BOMBS,
        faces=[6, 6],
        items={A: [("baby", DRY_BABY)]},
    )
    events = _reveal(game)
    (dealt,) = [
        e for e in events if isinstance(e, DamageDealt) and e.target_player_id == A
    ]
    assert dealt.amount == 1 and _hp(game)[A] == 9
    game.assert_card_conservation()


# ── Dark Chest ───────────────────────────────────────────────────────────────

# face -> (loot cards, cents, damage) gained by the active player
CHEST = {
    1: (1, 0, 0),
    2: (1, 0, 0),
    3: (0, 3, 0),
    4: (0, 3, 0),
    5: (0, 0, 2),
    6: (0, 0, 2),
}


@pytest.mark.parametrize("active", [A, B])
@pytest.mark.parametrize("face", sorted(CHEST))
def test_dark_chest_applies_the_rolled_branch_to_the_active_player_only(
    monkeypatch, face, active
):
    game = _world(monkeypatch, event=DARK_CHEST, faces=[6, 6, face])
    other = B if active == A else A
    if active != A:
        complete_turn(game)
        reach_action(game)
    before = {
        seat: (
            len(game.state.get_player(seat).hand),
            game.state.get_player(seat).cents,
            game.state.get_player(seat).hp,
        )
        for seat in (A, B)
    }
    loot_top = game.zones.loot_deck.cards[-1]
    choose_attack(game, AttackMonster(0))
    events = _advance(game, _clotty_gone)
    events += _settle(game)
    loot, cents, damage = CHEST[face]
    chest = CardRef(EVENT_INSTANCE, DARK_CHEST)
    # Like Cursed Chest, the inline branch damage records no source.
    # Clotty's own 4 cents go to the attacker, who is the active player.
    after = game.state.get_player(active)
    assert len(after.hand) == before[active][0] + loot
    assert after.cents == before[active][1] + 4 + cents
    assert after.hp == before[active][2] - damage
    # The other seat is untouched.
    assert (
        len(game.state.get_player(other).hand),
        game.state.get_player(other).cents,
        game.state.get_player(other).hp,
    ) == before[other]
    # The die is the active player's, and it is rolled after the chest enters.
    rolls = [
        e
        for e in events
        if isinstance(e, RollFinalized) and e.category is not RollCategory.ATTACK
    ]
    assert [(r.roller, r.value) for r in rolls] == [(active, face)]
    drawn = [e for e in events if isinstance(e, CardDrawn)]
    assert [(e.player_id, e.card_ref) for e in drawn] == (
        [(active, loot_top)] if loot else []
    )
    gains = [
        e for e in events if isinstance(e, CoinsGained) and e.reason != "monster_kill"
    ]
    assert [(e.player_id, e.cents) for e in gains] == ([(active, 3)] if cents else [])
    assert _damage(events, player=active) == (
        [(2, "ability", None, None)] if damage else []
    )
    assert _damage(events, player=other) == []
    kinds = [type(e) for e in events]
    assert kinds.index(EventEntered) < events.index(rolls[0])
    assert game.zones.monster_discard.cards[-1] == chest
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    assert _subscriptions(game, DARK_CHEST) == []
    assert len(_locations(game, chest)) == 1
    game.assert_card_conservation()


def test_dark_chest_waits_for_a_die_on_the_stack_and_rejects_off_turn_commands(
    monkeypatch,
):
    game = _world(monkeypatch, event=DARK_CHEST, faces=[6, 6, 4])
    choose_attack(game, AttackMonster(0))

    _advance(game, lambda g: "Roll:non_attack" in _top_label(g))
    # The die is on the stack but the chest has not paid anything yet.
    assert game.state.get_player(A).cents == 4
    assert game.zones.monster_slots.get(0) is not None
    holder = game.priority.current()
    other = B if holder == A else A
    _rejected(game, PassPriority(), other)
    _rejected(game, EndTurn(), A)
    _rejected(game, DeclareAttack(), B)
    chest = CardRef(EVENT_INSTANCE, DARK_CHEST)
    assert len(_locations(game, chest)) == 1
    game.assert_card_conservation()
    _settle(game)
    assert game.state.get_player(A).cents == 4 + 3


def test_dark_chest_loot_branch_refills_an_empty_deck_from_the_discard(monkeypatch):
    game = _world(monkeypatch, event=DARK_CHEST, faces=[6, 6, 1])
    game.zones.loot_discard.cards.extend(game.zones.loot_deck.cards)
    game.zones.loot_deck.cards.clear()
    game.assert_card_conservation()
    hand = len(game.state.get_player(A).hand)
    # The empty deck refills from the discard, so a card is still drawn.
    _reveal(game)
    assert len(game.state.get_player(A).hand) == hand + 1
    game.assert_card_conservation()


# ── Suicide King ─────────────────────────────────────────────────────────────


def _destroy(instance):
    """Answer a death-penalty item choice with `instance`, else the first offer."""

    def answer(game, decision):
        for command in game.legal_commands(actor=decision.owner_id):
            target = getattr(command, "target", None)
            if (
                isinstance(target, ItemTarget)
                and target.card_ref.instance_id == instance
            ):
                return command
        return _first(game, decision)

    return answer


def _blade(game, target, *, actor):
    command = ActivateItem(
        InstanceId("blade"), PlayerTarget(target), ability_id=BLADE_ABILITY
    )
    assert command in game.legal_commands(actor=actor)
    return list(game.step(command, actor=actor).events)


def test_suicide_king_loots_three_before_the_death_penalty_is_paid(monkeypatch):
    game = _world(
        monkeypatch,
        event=TROLL_BOMBS,
        faces=[6, 6],
        items={A: [("king", SUICIDE_KING)]},
        hp={A: 2},
    )
    assert _subscriptions(game, SUICIDE_KING) == [(KING_ABILITY, A)]
    top3 = game.zones.loot_deck.cards[-3:][::-1]
    events = _reveal(game)
    assert _hp(game)[A] == 0 and game.state.get_player(A).death_resolved
    kinds = [type(e) for e in events]
    # The trigger and its three draws come after the death, before the penalty.
    drawn = [e for e in events if isinstance(e, CardDrawn)]
    assert [e.card_ref for e in drawn] == top3
    assert {e.player_id for e in drawn} == {A}
    last_draw = max(i for i, e in enumerate(events) if isinstance(e, CardDrawn))
    assert kinds.index(PlayerDied) < kinds.index(CardDrawn) <= last_draw
    assert last_draw < kinds.index(DeathPenaltyPaid)
    assert len(_pushed(events, KING_ABILITY)) == 1
    (paid,) = [e for e in events if isinstance(e, DeathPenaltyPaid)]
    # The penalty then discards one loot card of the larger hand.
    assert paid.loot_discarded is not None and paid.item_destroyed is not None
    assert len(game.state.get_player(A).hand) == 1 + 3 - 1
    assert game.state.get_player(B).hp == 10
    game.assert_card_conservation()


def test_suicide_king_triggers_when_the_owner_dies_on_another_players_turn(
    monkeypatch,
):
    game = _world(
        monkeypatch,
        items={
            A: [("king", SUICIDE_KING), ("spare", DRY_BABY)],
            B: [("blade", RAZOR_BLADE)],
        },
    )
    complete_turn(game)
    reach_action(game)
    assert game.acting_seat == B
    game.state.get_player(A).hp = 1  # the end of turn restored it
    hand = len(game.state.get_player(A).hand)
    events = _blade(game, A, actor=B)
    events += _settle(game, _destroy("spare"))
    drawn = [e for e in events if isinstance(e, CardDrawn)]
    assert [e.player_id for e in drawn] == [A, A, A]
    assert game.state.get_player(B).hp == 10 and len(game.state.get_player(B).hand) == 1
    kinds = [type(e) for e in events]
    assert (
        kinds.index(PlayerDied) < kinds.index(CardDrawn) < kinds.index(DeathPenaltyPaid)
    )
    assert len(game.state.get_player(A).hand) == hand + 3 - 1
    # The owner keeps the king: the penalty destroyed the spare item instead.
    assert [i.card_ref.instance_id for i in game.state.get_player(A).items] == ["king"]
    assert _subscriptions(game, SUICIDE_KING) == [(KING_ABILITY, A)]
    game.assert_card_conservation()


def test_suicide_king_ignores_another_players_death(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("king", SUICIDE_KING)], B: [("blade", RAZOR_BLADE)]},
    )
    complete_turn(game)
    reach_action(game)
    assert game.acting_seat == B
    game.state.get_player(B).hp = 1  # the end of turn restored it
    hand = len(game.state.get_player(A).hand)
    events = _blade(game, B, actor=B)
    events += _settle(game)
    assert [e.player_id for e in events if isinstance(e, PlayerDied)] == [B]
    assert not _pushed(events, KING_ABILITY)
    assert not any(isinstance(e, CardDrawn) and e.player_id == A for e in events)
    assert len(game.state.get_player(A).hand) == hand
    assert _subscriptions(game, SUICIDE_KING) == [(KING_ABILITY, A)]
    game.assert_card_conservation()


def test_suicide_king_registers_once_when_bought_and_leaves_with_the_item(
    monkeypatch,
):
    game = _world(
        monkeypatch,
        event=TROLL_BOMBS,
        faces=[6, 6],
        cents={A: 10},
        treasure_top=SUICIDE_KING,
    )
    assert _subscriptions(game, SUICIDE_KING) == []  # still in the shop
    slot = next(
        i
        for i in range(game.zones.shop_slots.size)
        if game.zones.shop_slots.get(i).card_id == SUICIDE_KING
    )
    assert "Suicide King" in _public(game, A)
    choose_purchase(game, BuyShop(slot), actor=A)
    king = _ref("treasure-top", SUICIDE_KING)
    assert _locations(game, king) == [f"{A}.items[0]"]
    assert _subscriptions(game, SUICIDE_KING) == [(KING_ABILITY, A)]
    assert "Suicide King [charged]" in _public(game, B)
    game.state.get_player(A).hp = 2
    events = _reveal(game)
    # The only item is the king: the penalty destroys it after it looted.
    assert len(_pushed(events, KING_ABILITY)) == 1
    kinds = [type(e) for e in events]
    assert kinds.index(CardDrawn) < kinds.index(DeathPenaltyPaid)
    assert _subscriptions(game, SUICIDE_KING) == []
    assert game.state.get_player(A).items == []
    assert len(_locations(game, king)) == 1 and "items" not in _locations(game, king)[0]
    game.assert_card_conservation()


# ── Razor Blade ──────────────────────────────────────────────────────────────


def _blade_world(monkeypatch, *, seats=(A, B, C), hp=None):
    return _world(monkeypatch, seats=seats, items={A: [("blade", RAZOR_BLADE)]}, hp=hp)


def test_razor_blade_offers_every_seat_and_its_activation_is_a_public_command(
    monkeypatch,
):
    game = _blade_world(monkeypatch)
    offers = [c for c in game.legal_commands(actor=A) if isinstance(c, ActivateItem)]
    assert [c.target for c in offers] == [PlayerTarget(s) for s in (A, B, C)]
    assert all(c.ability_id == BLADE_ABILITY for c in offers)
    # Another seat cannot use A's blade.
    assert not [c for c in game.legal_commands(actor=B) if isinstance(c, ActivateItem)]
    text = _public(game, A)
    assert "Razor Blade [charged]" in text
    assert "Razor Blade" in text and "Deal 1 damage to a player." in text
    debug = _presentation(game, A, debug=True)
    assert f"[item:blade:{BLADE_ABILITY}:p:P2]" in debug and RAW_IDENTIFIER.findall(
        debug
    )


@pytest.mark.parametrize("target", [A, B, C], ids=["self", "other", "third"])
def test_razor_blade_deals_one_damage_to_the_chosen_player_and_taps(
    monkeypatch, target
):
    game = _blade_world(monkeypatch)
    blade = _ref("blade", RAZOR_BLADE)
    events = _blade(game, target, actor=A)
    # The activation is on the stack and the cost is already paid.
    assert game.state.get_player(A).items[0].is_tapped
    assert [e for e in events if isinstance(e, ItemActivated)]
    events += _settle(game)
    assert _damage(events, player=target) == [(1, "ability", blade, A)]
    assert _hp(game) == {s: 9 if s == target else 10 for s in (A, B, C)}
    assert len(_pushed(events, "Razor Blade")) == 1
    # Tapped: no second activation and a repeat is rejected without effect.
    assert not [c for c in game.legal_commands(actor=A) if isinstance(c, ActivateItem)]
    _rejected(
        game,
        ActivateItem(InstanceId("blade"), PlayerTarget(B), ability_id=BLADE_ABILITY),
        A,
    )
    assert "Razor Blade [exhausted]" in _public(game, B)
    game.assert_card_conservation()


def test_razor_blade_rejects_wrong_actor_target_and_ability_without_a_trace(
    monkeypatch,
):
    game = _blade_world(monkeypatch)
    ok = ActivateItem(InstanceId("blade"), PlayerTarget(B), ability_id=BLADE_ABILITY)
    assert ok in game.legal_commands(actor=A)
    _rejected(game, ok, B)
    _rejected(game, ok, C)
    _rejected(
        game,
        ActivateItem(
            InstanceId("blade"), PlayerTarget(PlayerId("P9")), ability_id=BLADE_ABILITY
        ),
        A,
    )
    _rejected(
        game, ActivateItem(InstanceId("blade"), None, ability_id=BLADE_ABILITY), A
    )
    _rejected(
        game, ActivateItem(InstanceId("blade"), PlayerTarget(B), ability_id="tap"), A
    )
    _rejected(
        game,
        ActivateItem(InstanceId("stranger"), PlayerTarget(B), ability_id=BLADE_ABILITY),
        A,
    )
    assert not game.state.get_player(A).items[0].is_tapped
    game.assert_card_conservation()


def test_razor_blade_may_target_a_dead_seat(monkeypatch):
    game = _blade_world(monkeypatch)
    dead = game.state.get_player(C)
    dead.hp, dead.death_resolved = 0, True
    command = ActivateItem(
        InstanceId("blade"), PlayerTarget(C), ability_id=BLADE_ABILITY
    )
    assert command in game.legal_commands(actor=A)
    events = _blade(game, C, actor=A)
    events += _settle(game)
    assert _damage(events, player=C) == [(1, "ability", _ref("blade", RAZOR_BLADE), A)]
    # The seat stays dead and does not die a second time.
    assert (dead.hp, dead.death_resolved) == (0, True)
    assert not any(isinstance(e, PlayerDied) for e in events)
    game.assert_card_conservation()


def test_razor_blade_lethal_damage_runs_the_death_steps_for_the_target(monkeypatch):
    game = _blade_world(monkeypatch, hp={B: 1})
    events = _blade(game, B, actor=A)
    events += _settle(game)
    kinds = [type(e) for e in events]
    assert [e.player_id for e in events if isinstance(e, PlayerDied)] == [B]
    assert (
        kinds.index(DamageDealt)
        < kinds.index(PlayerDied)
        < kinds.index(DeathPenaltyPaid)
    )
    assert game.state.get_player(B).death_resolved
    # The attacker keeps the turn and the other seats are untouched.
    assert game.acting_seat == A
    assert _hp(game) == {A: 10, B: 0, C: 10}
    game.assert_card_conservation()


def test_razor_blade_recharges_for_the_next_turn(monkeypatch):
    game = _blade_world(monkeypatch, seats=(A, B))
    _blade(game, B, actor=A)
    _settle(game)
    for _ in range(2):
        complete_turn(game)
        reach_action(game)
    assert game.acting_seat == A
    assert not game.state.get_player(A).items[0].is_tapped
    assert ActivateItem(
        InstanceId("blade"), PlayerTarget(B), ability_id=BLADE_ABILITY
    ) in game.legal_commands(actor=A)


def test_razor_blade_leaves_play_when_the_death_penalty_destroys_it(monkeypatch):
    game = _blade_world(monkeypatch, seats=(A, B), hp={A: 1})
    events = _blade(game, A, actor=A)
    events += _settle(game, _destroy("blade"))
    blade = _ref("blade", RAZOR_BLADE)
    assert game.state.get_player(A).items == []
    assert [e.item_destroyed for e in events if isinstance(e, DeathPenaltyPaid)] == [
        blade
    ]
    (where,) = _locations(game, blade)
    assert "items" not in where
    assert not [c for c in game.legal_commands(actor=A) if isinstance(c, ActivateItem)]
    game.assert_card_conservation()


def test_razor_blade_may_be_used_when_holding_priority_off_turn(monkeypatch):
    game = _world(monkeypatch, items={B: [("blade-b", RAZOR_BLADE)]})
    # On A's turn B holds priority after A passes.
    game.step(PassPriority(), actor=A)
    offers = [c for c in game.legal_commands(actor=B) if isinstance(c, ActivateItem)]
    assert [c.target for c in offers] == [PlayerTarget(A), PlayerTarget(B)]
    events = list(game.step(offers[0], actor=B).events)
    events += _settle(game)
    assert _damage(events, player=A) == [
        (1, "ability", _ref("blade-b", RAZOR_BLADE), B)
    ]
    assert game.acting_seat == A
    assert game.state.get_player(B).items[0].is_tapped
    game.assert_card_conservation()


# ── Public view ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("card", EVENTS)
def test_events_show_public_names_and_one_based_slots(monkeypatch, card):
    game = _world(monkeypatch, event=card, faces=[6, 6, 4])
    label = "troll_bombs_damage" if card == TROLL_BOMBS else "Roll:non_attack"
    _reveal_to(game, label)
    for viewer in (A, B):
        text = _public(game, viewer)
        assert f"1. {NAMES[card]} [event]" in text
    debug = _presentation(game, A, debug=True)
    assert RAW_IDENTIFIER.findall(debug)
    _settle(game)
    assert f"{NAMES[card]} [event]" not in _public(game, A)


# ── Policy games and replay ──────────────────────────────────────────────────


def _policy_command(game, actor):
    """The combat bot, except that a charged blade always hits another seat."""
    for command in game.legal_commands(actor=actor):
        if isinstance(command, ActivateItem) and command.target != PlayerTarget(actor):
            return command
    return choose_command(game.observe(actor))


def _policy_run(card, seed, recorded=None):
    """Play a real-RNG game with the card in it; replay `recorded` if given."""
    owned = {
        SUICIDE_KING: {
            A: [("king", card), ("spare", DRY_BABY)],
            B: [("blade", RAZOR_BLADE)],
        },
        RAZOR_BLADE: {A: [("blade", card)]},
    }
    monkeypatch = pytest.MonkeyPatch()
    try:
        game = _world(
            monkeypatch,
            event=card if card in EVENTS else None,
            faces=None,
            seed=seed,
            items=owned.get(card),
            hp={A: 3, B: 3},
        )
    finally:
        monkeypatch.undo()
    commands, events = [], []

    def submit(command, actor):
        commands.append((actor, command))
        result = game.step(command, actor=actor)
        events.extend(result.events)
        game.assert_card_conservation()

    if recorded is None:
        for _ in range(400):
            if game.game_over:
                break
            actor = game.acting_seat
            submit(_policy_command(game, actor), actor)
    else:
        for actor, command in recorded:
            submit(command, actor)
    fingerprint = (
        tuple(repr(e) for e in events),
        repr(asdict(game.state)),
        game.rng._r.getstate(),
        tuple(physical_locations(game)),
    )
    return commands, fingerprint, events


TRIGGER_LABEL = {
    TROLL_BOMBS: "troll_bombs_damage",
    DARK_CHEST: "DARK_CHEST",
    SUICIDE_KING: KING_ABILITY,
    RAZOR_BLADE: "Razor Blade",
}


@pytest.mark.parametrize("card", PACK)
def test_policy_games_with_the_card_replay_identically(card):
    # Seed 1 reaches each printed trigger within the 400-command bound.
    seed = 1
    commands, first, events = _policy_run(card, seed)
    assert len(commands) > 50
    assert _pushed(events, TRIGGER_LABEL[card])
    _, second, _ = _policy_run(card, seed, list(commands))
    assert second == first
