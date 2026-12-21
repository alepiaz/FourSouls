"""R26 ready designs pack B: six no-primitive monsters and events.

Printed card text (Base Game V2, official card pages):
- Hopper (Basic Monster; HP 2, DC 3, ATK 1; 3 cents): "This takes no combat
  damage on attack rolls of 6."
- Pin (Boss; HP 2, DC 4, ATK 1; 1 soul, 5 cents): "This takes no combat damage
  on attack rolls of 6."
- Shop Upgrade! (Good Event): "Expand shop slots by 2. The active player may
  attack an additional time this turn."
- XL Floor! (Good Event): "Expand monster slots by 1. The active player may
  attack an additional time this turn."
- Famine (Boss; HP 2, DC 3, ATK 1; Loot 3, 1 soul): "When this dies, the active
  player skips their next turn."
- Chest, coins printing (Good Event): "Roll- 1-2: Gain 1c. 3-4: Gain 3c. 5-6:
  Gain 6c."

Declared interpretations (extended rulebook, https://foursouls.com/rules/
extended-rulebook/): Hopper's and Pin's 6 is the final attack roll after
modifiers, since abilities check a roll as it resolves; only combat damage is
prevented, so ability damage still applies. Famine's skips accumulate per seat
and a pending skip consumes that seat's next turn, including an extra turn,
because a skip replaces the event with nothing once per event; "the active
player" is whoever's turn it is when Famine dies. The two slot events have a
printed dividing line, so the expansion and the extra attack are two abilities,
each its own event-entered trigger, ordered by the active player. Shop
Upgrade!'s "by 2" is two expand instructions; slots left vacant at the same
time refill by slot index, so the event's own slot comes before the new slots
when the expansion resolves last; the extra attack is optional and additive. A
chest roll belongs to the active player.
"""

from dataclasses import asdict

import pytest
from pydantic import ValidationError

from agents.combat_bot import choose_command
from foursouls.cards import monsters
from foursouls.cards.loot import BLANK_RUNE, BOMB_BANG, LOOT_COIN
from foursouls.cards.monsters import FLY, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY, GODHEAD, MAMA_MEGA, MEAT_BANG
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.dice import RollCategory
from foursouls.engine.events import (
    CardDrawn,
    CoinsGained,
    CombatRollResult,
    DamageDealt,
    DamageWouldBeDealt,
    EventEntered,
    MonsterDied,
    MonsterEnteredActiveSlot,
    MonsterRewardsGained,
    RollFinalized,
    StackItemPushed,
    StackItemResolved,
    TurnStarted,
)
from foursouls.engine.observation import HiddenDraw
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    ChooseTarget,
    DeclareAttack,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import RollTarget
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    choose_event_order,
    complete_turn,
    pass_cycle,
    reach_action,
)

A, B = PlayerId("P1"), PlayerId("P2")
HOPPER = CardId("HOPPER")
PIN = CardId("PIN")
SHOP_UPGRADE = CardId("SHOP_UPGRADE!")
XL_FLOOR = CardId("XL_FLOOR!")
FAMINE = CardId("FAMINE")
CHAMPION_BELT = CardId("CHAMPION_BELT")
CHEST = CardId("CHEST")
CHEST_2 = CardId("CHEST_2")
MONSTERS = (HOPPER, PIN, FAMINE)
EVENTS = (SHOP_UPGRADE, XL_FLOOR, CHEST)
PACK = (*MONSTERS, *EVENTS)
# The XL Floor! title keeps the existing capitalization of the name machinery.
NAMES = {
    HOPPER: "Hopper",
    PIN: "Pin",
    SHOP_UPGRADE: "Shop Upgrade!",
    XL_FLOOR: "Xl Floor!",
    FAMINE: "Famine",
    CHEST: "Chest",
}
PRINTED = {
    HOPPER: "hopper_prevent_six",
    PIN: "pin_prevent_six",
    FAMINE: "famine_skip_turn",
}
# Each printed ability of an event is its own event-entered trigger (the card's
# dividing line): the expansion first, the extra attack second.
SLOT_EVENTS = (SHOP_UPGRADE, XL_FLOOR)
EXPAND = {SHOP_UPGRADE: "shop_upgrade_expand", XL_FLOOR: "xl_floor_expand"}
ATTACK = {
    SHOP_UPGRADE: "shop_upgrade_additional_attack",
    XL_FLOOR: "xl_floor_additional_attack",
}
TRIGGERS = {card: sorted((EXPAND[card], ATTACK[card])) for card in SLOT_EVENTS}
# Printed HP, DC, ATK, cents, loot, soul and boss status.
STATS = {
    HOPPER: (2, 3, 1, 3, 0, False, False),
    PIN: (2, 4, 1, 5, 0, True, True),
    FAMINE: (2, 3, 1, 0, 3, True, True),
}
SUBSCRIBED_EVENTS = (DamageWouldBeDealt, MonsterDied, EventEntered)
# Chest faces and the cents each pays.
CHEST_CENTS = {1: 1, 2: 1, 3: 3, 4: 3, 5: 6, 6: 6}


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _subscriptions(game, card):
    return sorted(
        entry.ability.definition.ability_id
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
        tuple(sorted(game.pending_shop_refills)),
        game.zones.monster_slots.size,
        game.zones.shop_slots.size,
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


def _game(
    monkeypatch,
    deal,
    faces,
    *,
    slots=1,
    shop=2,
    treasures=8,
    a_hand=(),
    b_hand=(),
    items=None,
    seats=(A, B),
    seed=0,
):
    """Deal `deal` to the monster slots then the deck, in that order.

    Instances are monster-0, monster-1 and so on in deal order. `faces` script
    the die (None keeps the seeded RNG); every other random choice uses seed 0.
    """
    players = [PlayerState(seat, 10, 10) for seat in seats]
    players[0].hand.extend(a_hand)
    players[1].hand.extend(b_hand)
    for seat, owned in (items or {}).items():
        for instance, card in owned:
            players[seats.index(seat)].items.append(ItemInPlay(_ref(instance, card)))
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(24)],
        treasure_cards=[_ref(f"treasure-{n}", DRY_BABY) for n in range(treasures)],
        # The monster deck deals from its end, so the first card goes first.
        monster_cards=[
            _ref(f"monster-{n}", card) for n, card in reversed(list(enumerate(deal)))
        ],
        rng=RNG(seed=seed),
        starting_hand_size=0,
        monster_slot_count=slots,
        shop_size=shop,
        check_conservation=True,
    )
    if faces is not None:
        rolls = iter(faces)
        monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    return game


def _first(game, decision):
    return game.legal_commands(actor=decision.owner_id)[0]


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


def _roll(game, answer=_first):
    """Place one attack roll and resolve everything it puts on the stack."""
    events = list(pass_cycle(game).events)
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    return events + _settle(game, answer)


def _kill(game, slot=0, answer=_first, *, rolls=12):
    """Attack until a monster dies and the stack is empty."""
    choose_attack(game, AttackMonster(slot))
    events = []
    for _ in range(rolls):
        events += _roll(game, answer)
        if any(isinstance(e, MonsterDied) for e in events):
            return events
    raise AssertionError("no monster died")


def _top_label(game):
    top = game.stack.top()
    return top.label if top is not None else ""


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


def _pushed(events, fragment):
    return [e for e in events if isinstance(e, StackItemPushed) and fragment in e.label]


def _damage(events, *, monster=None, player=None):
    return [
        (e.amount, e.damage_type)
        for e in events
        if isinstance(e, DamageDealt)
        and e.target_player_id == player
        and e.target_monster_slot == monster
    ]


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


def _monster(game, slot=0):
    return game.zones.monster_slots.get(slot)


def _turns(game, count):
    """Complete `count` turns; the seats whose turn started, in order."""
    events = []
    for _ in range(count):
        events += complete_turn(game).events
        for _ in range(20):
            if game.state.phase is Phase.ACTION:
                break
            events += pass_cycle(game).events
        else:
            raise AssertionError("did not reach the action phase")
    return [e.player_id for e in events if isinstance(e, TurnStarted)]


# ── Definitions ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("card", MONSTERS)
def test_monsters_are_registered_with_printed_values_outside_the_default_demo(card):
    definition = get_monster_def(card)
    hp, dc, atk, cents, loot, soul, boss = STATS[card]
    assert (definition.base_hp, definition.evade, definition.attack) == (hp, dc, atk)
    assert (definition.reward_coin, definition.reward_loot) == (cents, loot)
    assert (definition.reward_treasure, definition.has_soul) == (0, soul)
    assert (definition.is_boss, definition.is_event) == (boss, False)
    (ability,) = definition.abilities
    assert ability.ability_id == PRINTED[card]
    assert pretty_name(card) == NAMES[card]


@pytest.mark.parametrize("card", EVENTS)
def test_events_are_registered_with_printed_values_outside_the_default_demo(card):
    definition = get_monster_def(card)
    assert definition.is_event
    assert (definition.base_hp, definition.attack, definition.evade) == (0, 0, 0)
    assert not (definition.is_boss or definition.has_soul)
    assert pretty_name(card) == NAMES[card]
    if card is CHEST:
        assert definition.abilities == ()
        assert definition.event_effect is not None
    else:
        assert definition.event_effect is None
        assert [a.ability_id for a in definition.abilities] == [
            EXPAND[card],
            ATTACK[card],
        ]
        assert [len(a.effects) for a in definition.abilities] == [
            2 if card == SHOP_UPGRADE else 1,
            1,
        ]


def test_the_default_demo_never_contains_a_pack_card():
    for seed in (0, 1):
        assert not set(PACK) & _demo_card_ids(build_demo_game(seed=seed))


# ── Hopper and Pin ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_a_natural_six_deals_no_combat_damage_and_a_five_hits(monkeypatch, card):
    game = _game(monkeypatch, [card, FLY, FLY], [6, 5, 5])
    monster = _monster(game)
    choose_attack(game, AttackMonster(0))
    first = _roll(game)
    assert [e.roll for e in first if isinstance(e, CombatRollResult)] == [6]
    assert any(isinstance(e, DamageWouldBeDealt) for e in first)
    assert _damage(first, monster=0) == []
    assert monster.current_hp == 2 and _monster(game) is monster
    second = _roll(game)
    assert _damage(second, monster=0) == [(1, "combat")]
    assert monster.current_hp == 1
    third = _roll(game)
    assert _damage(third, monster=0) == [(1, "combat")]
    assert any(isinstance(e, MonsterDied) for e in third)
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_a_miss_still_hurts_the_attacker_and_a_hit_threshold_roll_hits(
    monkeypatch, card
):
    dc = STATS[card][1]
    game = _game(monkeypatch, [card, FLY], [1, dc])
    monster = _monster(game)
    choose_attack(game, AttackMonster(0))
    miss = _roll(game)
    assert _damage(miss, player=A) == [(1, "combat")]
    assert monster.current_hp == 2
    hit = _roll(game)
    assert _damage(hit, monster=0) == [(1, "combat")]
    assert monster.current_hp == 1


@pytest.mark.parametrize("card", [HOPPER, PIN])
@pytest.mark.parametrize("item", [MEAT_BANG, CHAMPION_BELT])
def test_the_six_is_the_final_roll_after_attack_roll_modifiers(monkeypatch, card, item):
    # Meat! adds 1 to attack rolls, so a natural 5 resolves as 6. Champion Belt
    # adds to ATK, not to the roll, so a natural 5 stays a 5 and hits.
    game = _game(monkeypatch, [card, FLY], [5], items={A: [("it", item)]})
    monster = _monster(game)
    choose_attack(game, AttackMonster(0))
    events = _roll(game)
    (result,) = [e for e in events if isinstance(e, CombatRollResult)]
    if item == MEAT_BANG:
        assert result.roll == 6
        assert _damage(events, monster=0) == []
        assert monster.current_hp == 2
    else:
        assert result.roll == 5
        assert _damage(events, monster=0) == [(2, "combat")]
        assert monster.current_hp == 0


def _set_roll(game, holder, value):
    """`holder` changes the pending attack roll with Godhead."""
    (roll,) = game.pending_rolls()
    other = A if holder == B else B
    game.step(PassPriority(), actor=other)
    game.step(ActivateItem(InstanceId("god"), RollTarget(roll.stack_id)), actor=holder)
    pass_cycle(game)
    decision = game.pending_decision
    game.step(
        ChooseTarget(decision.decision_id, RollTarget(roll.stack_id, value)),
        actor=holder,
    )


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_a_natural_six_lowered_to_a_one_is_not_a_six(monkeypatch, card):
    game = _game(monkeypatch, [card, FLY], [6], items={B: [("god", GODHEAD)]})
    monster = _monster(game)
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    _set_roll(game, B, 1)
    events = _settle(game)
    (result,) = [e for e in events if isinstance(e, CombatRollResult)]
    assert (result.roll, result.is_hit) == (1, False)
    # A miss: the attacker takes damage and the monster's replacement is unused.
    assert _damage(events, player=A) == [(1, "combat")]
    assert not any(
        isinstance(e, DamageWouldBeDealt) and e.target_monster_slot == 0 for e in events
    )
    assert monster.current_hp == 2


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_a_natural_three_raised_to_a_six_is_prevented(monkeypatch, card):
    dc = STATS[card][1]
    game = _game(monkeypatch, [card, FLY], [dc], items={B: [("god", GODHEAD)]})
    monster = _monster(game)
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    _set_roll(game, B, 6)
    events = _settle(game)
    (result,) = [e for e in events if isinstance(e, CombatRollResult)]
    assert (result.roll, result.is_hit) == (6, True)
    assert _damage(events, monster=0) == []
    assert monster.current_hp == 2


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_ability_damage_after_a_prevented_six_still_applies(monkeypatch, card):
    bomb = _ref("bomb", BOMB_BANG)
    game = _game(monkeypatch, [card, FLY], [6], a_hand=[bomb])
    monster = _monster(game)
    choose_attack(game, AttackMonster(0))
    prevented = _roll(game)
    assert _damage(prevented, monster=0) == [] and monster.current_hp == 2
    events = list(game.step(PlayLoot(bomb, game.monster_target(0)), actor=A).events)
    events += _settle(game)
    assert _damage(events, monster=0) == [(1, "ability")]
    assert monster.current_hp == 1
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("card", "cents", "souls"), [(HOPPER, 3, 0), (PIN, 5, 1)], ids=["hopper", "pin"]
)
def test_death_pays_the_printed_reward_once_and_removes_the_listener(
    monkeypatch, card, cents, souls
):
    game = _game(monkeypatch, [FLY, card, FLY, FLY], [6, 6, 5, 5])
    monster_ref = _ref("monster-1", card)
    assert _subscriptions(game, card) == []  # still in the deck
    _kill(game)  # the Fly
    assert _monster(game).card_ref == monster_ref
    assert _subscriptions(game, card) == [PRINTED[card]]
    assert len(_locations(game, monster_ref)) == 1
    complete_turn(game)
    reach_action(game)
    complete_turn(game)
    reach_action(game)
    assert game.acting_seat == A
    before = game.state.get_player(A).cents
    events = _kill(game)
    events += _settle(game)
    # Rolls 6 (prevented), 5 and 5 (one damage each).
    assert [e.roll for e in events if isinstance(e, CombatRollResult)] == [6, 5, 5]
    assert game.state.get_player(A).cents == before + cents
    assert [e.cents for e in events if isinstance(e, CoinsGained)] == [cents]
    assert len([e for e in events if isinstance(e, MonsterRewardsGained)]) == 1
    assert list(game.state.get_player(A).souls) == ([monster_ref] if souls else [])
    assert _subscriptions(game, card) == []
    (where,) = _locations(game, monster_ref)
    assert ("souls" in where) == bool(souls)
    assert ("monster_discard" in where) == (not souls)
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_the_prevention_protects_only_the_card_itself(monkeypatch, card):
    """A natural 6 against another monster on the board still hurts it."""
    game = _game(monkeypatch, [card, FLY, FLY], [6], slots=2)
    assert _monster(game, 1).card_ref.card_id == FLY
    choose_attack(game, AttackMonster(1))
    events = _roll(game)
    assert [e.roll for e in events if isinstance(e, CombatRollResult)] == [6]
    assert _damage(events, monster=1) == [(1, "combat")]
    assert any(isinstance(e, MonsterDied) and e.slot_index == 1 for e in events)
    # The card in the other slot is untouched and keeps its listener.
    assert (
        _monster(game, 0).card_ref.card_id == card and _monster(game, 0).current_hp == 2
    )
    assert _subscriptions(game, card) == [PRINTED[card]]
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_wrong_actor_and_absent_slot_commands_change_nothing(monkeypatch, card):
    game = _game(monkeypatch, [card, FLY], [6])
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    _rejected(game, AttackMonster(0), B)
    _rejected(game, AttackMonster(3), A)
    _rejected(game, EndTurn(), A)
    _rejected(game, PlayLoot(_ref("nothing", BLANK_RUNE)), B)
    assert len(_locations(game, _ref("monster-0", card))) == 1
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [HOPPER, PIN])
def test_public_names_and_slots_without_raw_identifiers(monkeypatch, card):
    game = _game(monkeypatch, [card, FLY], [6])
    for viewer in (A, B):
        assert f"1. {NAMES[card]}" in _public(game, viewer)
    choose_attack(game, AttackMonster(0))
    assert RAW_IDENTIFIER.findall(_presentation(game, A, debug=True))


# ── Famine ───────────────────────────────────────────────────────────────────


def _bomb_then_attack(game, bomb):
    """Hit Famine with Bomb! and then kill it with a rolled 6."""
    events = list(game.step(PlayLoot(bomb, game.monster_target(0)), actor=A).events)
    events += _settle(game)
    return events + _kill(game)


def test_famine_death_skips_the_killers_next_turn_and_pays_loot_and_a_soul(
    monkeypatch,
):
    bomb = _ref("bomb", BOMB_BANG)
    game = _game(
        monkeypatch,
        [FAMINE, FLY, FLY],
        [6],
        a_hand=[bomb],
        items={A: [("god", GODHEAD)]},
    )
    famine = _ref("monster-0", FAMINE)
    assert _subscriptions(game, FAMINE) == [PRINTED[FAMINE]]
    top3 = game.zones.loot_deck.cards[-3:][::-1]
    events = _bomb_then_attack(game, bomb)
    events += _settle(game)
    assert len(_pushed(events, PRINTED[FAMINE])) == 1
    assert game.state.skipped_turns == {A: 1}
    drawn = [e for e in events if isinstance(e, CardDrawn)]
    assert [(e.player_id, e.card_ref) for e in drawn] == [(A, r) for r in top3]
    assert game.state.get_player(A).souls == [famine]
    assert game.state.get_player(A).cents == 0
    assert sum(e.cents for e in events if isinstance(e, CoinsGained)) == 0
    assert len(_locations(game, famine)) == 1
    assert "souls" in _locations(game, famine)[0]
    assert _subscriptions(game, FAMINE) == []
    game.assert_card_conservation()
    # A, B, B, A: A's next turn is skipped, with no start, draw or recharge.
    game.state.get_player(A).items[0].is_tapped = True
    hand = len(game.state.get_player(A).hand)
    assert _turns(game, 1) == [B]
    assert game.state.get_player(A).items[0].is_tapped
    assert _turns(game, 1) == [B]
    assert game.state.skipped_turns == {}
    assert len(game.state.get_player(A).hand) == hand
    assert game.state.get_player(A).items[0].is_tapped
    assert _turns(game, 1) == [A]
    assert not game.state.get_player(A).items[0].is_tapped
    assert game.acting_seat == A
    game.assert_card_conservation()


def test_famine_off_turn_kill_skips_the_active_player_not_the_killer(monkeypatch):
    game = _game(
        monkeypatch,
        [FAMINE, FLY, FLY],
        [],
        items={B: [("mega", MAMA_MEGA)]},
    )
    # On A's turn B holds priority after A passes and blows the Famine up.
    game.step(PassPriority(), actor=A)
    assert game.state.active_player_id == A and game.acting_seat == B
    (blast,) = [c for c in game.legal_commands(actor=B) if isinstance(c, ActivateItem)]
    events = list(game.step(blast, actor=B).events)
    events += _settle(game)
    assert any(isinstance(e, MonsterDied) for e in events)
    assert game.state.skipped_turns == {A: 1}
    assert game.state.active_player_id == A
    # A finishes this turn, B plays twice, then A returns.
    assert _turns(game, 3) == [B, B, A]
    game.assert_card_conservation()


def test_famine_killed_on_a_later_turn_skips_that_turns_active_player(monkeypatch):
    bomb = _ref("bomb", BOMB_BANG)
    game = _game(monkeypatch, [FLY, FAMINE, FLY, FLY], [6, 6], b_hand=[bomb])
    _kill(game)
    complete_turn(game)
    reach_action(game)
    assert game.acting_seat == B
    # Bomb! marks the first damage, then B's attack roll finishes Famine.
    events = list(game.step(PlayLoot(bomb, game.monster_target(0)), actor=B).events)
    events += _settle(game)
    events += _kill(game)
    assert game.state.skipped_turns == {B: 1}
    assert game.state.get_player(B).souls == [_ref("monster-1", FAMINE)]
    assert _turns(game, 2) == [A, A]
    assert _turns(game, 1) == [B]


def test_two_pending_skips_on_one_seat_skip_two_consecutive_turns(monkeypatch):
    bomb = _ref("bomb", BOMB_BANG)
    game = _game(monkeypatch, [FAMINE, FAMINE, FLY, FLY, FLY], [6], a_hand=[bomb])
    first = _monster(game)
    first.current_hp = 1
    _kill(game)
    _settle(game)
    assert game.state.skipped_turns == {A: 1}
    second = _monster(game)
    assert second.card_ref.card_id == FAMINE
    second.current_hp = 1
    events = list(game.step(PlayLoot(bomb, game.monster_target(0)), actor=A).events)
    events += _settle(game)
    assert game.state.skipped_turns == {A: 2}
    assert _turns(game, 4) == [B, B, B, A]
    assert game.state.skipped_turns == {}
    game.assert_card_conservation()


def test_a_pending_skip_consumes_an_extra_turn_of_that_seat(monkeypatch):
    """No registered card grants an extra turn, so the fixture queues one."""
    game = _game(monkeypatch, [FAMINE, FLY, FLY], [6])
    _monster(game).current_hp = 1
    _kill(game)
    _settle(game)
    assert game.state.skipped_turns == {A: 1}
    game.state.add_extra_turn(A)
    # The extra turn is the one skipped: B follows, then A's regular turn.
    assert _turns(game, 2) == [B, A]
    assert game.state.skipped_turns == {} and game.state.extra_turns == []


def test_a_skip_on_one_seat_does_not_touch_the_other(monkeypatch):
    game = _game(monkeypatch, [FAMINE, FLY, FLY], [6], seats=(A, B, PlayerId("P3")))
    _monster(game).current_hp = 1
    _kill(game)
    _settle(game)
    assert game.state.skipped_turns == {A: 1}
    assert _turns(game, 4) == [B, PlayerId("P3"), B, PlayerId("P3")]


def test_another_monsters_death_does_not_trigger_famine(monkeypatch):
    game = _game(monkeypatch, [FAMINE, FLY, FLY], [6], slots=2)
    famine = _monster(game, 0)
    events = _kill(game, 1)
    assert any(isinstance(e, MonsterDied) and e.slot_index == 1 for e in events)
    events += _settle(game)
    assert not _pushed(events, PRINTED[FAMINE])
    assert game.state.skipped_turns == {}
    assert _monster(game, 0) is famine and _subscriptions(game, FAMINE) == [
        PRINTED[FAMINE]
    ]
    assert _turns(game, 2) == [B, A]
    game.assert_card_conservation()


def test_famine_rejects_wrong_actor_commands_with_no_state_change(monkeypatch):
    game = _game(monkeypatch, [FAMINE, FLY], [6])
    _rejected(game, AttackMonster(0), B)
    _rejected(game, EndTurn(), B)
    _rejected(game, AttackMonster(2), A)
    _rejected(game, DeclareAttack(), B)
    assert len(_locations(game, _ref("monster-0", FAMINE))) == 1


def test_famine_shows_its_public_name_and_slot(monkeypatch):
    game = _game(monkeypatch, [FAMINE, FLY], [6])
    for viewer in (A, B):
        assert "1. Famine" in _public(game, viewer)


# ── Shop Upgrade! and XL Floor! ──────────────────────────────────────────────


def _ordered(first):
    """Answer a trigger-order decision by putting `first` on the stack first."""

    def answer(game, decision):
        if decision.kind is DecisionKind.TRIGGER_ORDER:
            for action in game.get_legal_actions(actor=decision.owner_id):
                queued = game.ability_engine.trigger_queue.get(action.command.target)
                if queued.context.ability_id == first:
                    return action.command
        return _first(game, decision)

    return answer


def _reveal(game, first=None):
    """Kill the Fly in slot 1 so the deck-top event enters; settle everything.

    `first` names the event ability the active player puts on the stack first
    (it resolves last).
    """
    answer = _ordered(first) if first else _first
    return _kill(game, 0, answer) + _settle(game, answer)


@pytest.mark.parametrize("first", [None, "shop_upgrade_additional_attack"])
@pytest.mark.parametrize("treasures", [8, 1, 0])
def test_shop_upgrade_expands_the_shop_by_two_and_fills_from_the_treasure_deck(
    monkeypatch, treasures, first
):
    game = _game(
        monkeypatch,
        [FLY, SHOP_UPGRADE, FLY, FLY, FLY],
        [6],
        treasures=treasures + 2,
    )
    assert game.zones.shop_slots.size == 2 and len(game.zones.treasure_deck.cards) == (
        treasures
    )
    expected = game.zones.treasure_deck.cards[-2:][::-1]
    event = _ref("monster-1", SHOP_UPGRADE)
    assert _subscriptions(game, SHOP_UPGRADE) == []  # still in the deck
    events = _reveal(game, first)
    # Both printed abilities resolve, once each.
    assert len(_pushed(events, EXPAND[SHOP_UPGRADE])) == 1
    assert len(_pushed(events, ATTACK[SHOP_UPGRADE])) == 1
    assert game.zones.shop_slots.size == 4
    filled = [game.zones.shop_slots.get(2), game.zones.shop_slots.get(3)]
    assert filled == expected + [None] * (2 - len(expected))
    assert len(game.zones.treasure_deck.cards) == treasures - len(expected)
    assert not game.pending_shop_refills and not game.pending_monster_refills
    # The event is discarded once and its slot refilled.
    assert game.zones.monster_discard.cards[-1] == event
    assert len(_locations(game, event)) == 1
    assert game.zones.monster_slots.get(0).card_ref.instance_id == "monster-2"
    assert len([e for e in events if isinstance(e, EventEntered)]) == 1
    assert _subscriptions(game, SHOP_UPGRADE) == []
    assert game.state.turn_flags.additional_attacks == 1
    game.assert_card_conservation()


def _order_decision(monkeypatch, card, *, deal=None, faces=None):
    """Kill the Fly and stop at the active player's trigger-order decision."""
    deal = deal or [FLY, card, FLY, FLY, FLY]
    game = _game(monkeypatch, deal, [6] if faces is None else faces)
    choose_attack(game, AttackMonster(0))
    events = _advance(game, lambda g: g.pending_decision is not None)
    return game, events


@pytest.mark.parametrize("card", SLOT_EVENTS)
@pytest.mark.parametrize("first", ["expand", "attack"])
def test_the_active_player_orders_the_two_event_abilities(monkeypatch, card, first):
    game, _ = _order_decision(monkeypatch, card)
    decision = game.pending_decision
    assert decision.kind is DecisionKind.TRIGGER_ORDER and decision.owner_id == A
    offered = sorted(
        game.ability_engine.trigger_queue.get(c.target).context.ability_id
        for c in game.legal_commands(actor=A)
    )
    assert offered == TRIGGERS[card]
    # Only the active player answers, and nothing else is legal meanwhile.
    for command in game.legal_commands(actor=A):
        _rejected(game, command, B)
    _rejected(game, EndTurn(), A)
    chosen = EXPAND[card] if first == "expand" else ATTACK[card]
    other = ATTACK[card] if first == "expand" else EXPAND[card]
    events = list(choose_event_order(game, first=chosen).events)
    events += _settle(game)
    pushed = [e.label for e in events if isinstance(e, StackItemPushed)]
    labels = [label for label in pushed if card in label]
    assert labels == [f"{card}: {chosen}", f"{card}: {other}"]
    resolved = [
        e.label
        for e in events
        if isinstance(e, StackItemResolved) and e.label in labels
    ]
    assert resolved == [labels[1], labels[0]]  # the stack resolves the last first
    assert game.state.turn_flags.additional_attacks == 1
    assert DeclareAttack() in game.legal_commands(actor=A)
    sizes = (game.zones.shop_slots.size, game.zones.monster_slots.size)
    assert sizes == ((4, 1) if card == SHOP_UPGRADE else (2, 2))
    game.assert_card_conservation()


def test_shop_upgrade_attack_is_optional_and_additive(monkeypatch):
    game = _game(
        monkeypatch,
        [FLY, SHOP_UPGRADE, FLY, FLY, FLY, FLY],
        [6, 6, 6],
        items={A: [("belt", CHAMPION_BELT)]},
    )
    _reveal(game)
    # One attack used of two printed plus Champion Belt's one and the event's.
    legal = game.legal_commands(actor=A)
    assert EndTurn() in legal and DeclareAttack() in legal
    assert game.state.turn_flags.attacks_used == 1
    _kill(game)
    legal = game.legal_commands(actor=A)
    assert EndTurn() in legal and DeclareAttack() in legal
    _kill(game)
    legal = game.legal_commands(actor=A)
    assert EndTurn() in legal and DeclareAttack() not in legal
    game.assert_card_conservation()


def test_shop_upgrade_extra_attack_can_be_declined_and_does_not_carry_over(
    monkeypatch,
):
    game = _game(monkeypatch, [FLY, SHOP_UPGRADE, FLY, FLY, FLY], [6])
    _reveal(game)
    assert DeclareAttack() in game.legal_commands(actor=A)
    complete_turn(game)
    reach_action(game)
    assert game.state.turn_flags.additional_attacks == 0
    assert game.acting_seat == B
    assert DeclareAttack() in game.legal_commands(actor=B)
    choose_attack(game, AttackMonster(0))
    assert game.state.turn_flags.attacks_used == 1


def _entered(events):
    return [
        (e.slot_index, e.card_ref.instance_id)
        for e in events
        if isinstance(e, MonsterEnteredActiveSlot)
    ]


def test_xl_floor_expands_the_monster_slots_and_refills_by_slot_index(monkeypatch):
    """The expansion resolves last, so both slots refill together by index."""
    game = _game(monkeypatch, [FLY, XL_FLOOR, FLY, FLY, FLY], [6])
    assert game.zones.monster_slots.size == 1
    event = _ref("monster-1", XL_FLOOR)
    events = _reveal(game, EXPAND[XL_FLOOR])
    assert len(_pushed(events, EXPAND[XL_FLOOR])) == 1
    assert len(_pushed(events, ATTACK[XL_FLOOR])) == 1
    assert game.zones.monster_slots.size == 2
    # Slot index ascending: the event's own slot, then the new slot.
    assert _entered(events) == [(0, "monster-2"), (1, "monster-3")]
    assert [game.zones.monster_slots.get(i).card_ref.instance_id for i in (0, 1)] == [
        "monster-2",
        "monster-3",
    ]
    assert [c.instance_id for c in game.zones.monster_deck.cards] == ["monster-4"]
    assert game.zones.monster_discard.cards[-1] == event
    assert len(_locations(game, event)) == 1
    assert game.state.turn_flags.additional_attacks == 1
    assert DeclareAttack() in game.legal_commands(actor=A)
    assert not game.pending_monster_refills
    assert _subscriptions(game, XL_FLOOR) == []
    assert "2. Fly" in _public(game, B)
    game.assert_card_conservation()


def test_xl_floor_expanding_first_fills_the_new_slot_before_the_event_slot(
    monkeypatch,
):
    """With the expansion resolving first, the new slot refills at the next
    priority (the Refilling Slots rule), and the event's own slot after the
    event leaves."""
    game = _game(monkeypatch, [FLY, XL_FLOOR, FLY, FLY, FLY], [6])
    events = _reveal(game, ATTACK[XL_FLOOR])
    assert _entered(events) == [(1, "monster-2"), (0, "monster-3")]
    assert [game.zones.monster_slots.get(i).card_ref.instance_id for i in (0, 1)] == [
        "monster-3",
        "monster-2",
    ]
    assert game.state.turn_flags.additional_attacks == 1
    assert not game.pending_monster_refills
    game.assert_card_conservation()


def test_xl_floor_extra_attack_reaches_the_new_slot(monkeypatch):
    game = _game(monkeypatch, [FLY, XL_FLOOR, FLY, FLY, FLY], [6, 6])
    _reveal(game)
    declare = DeclareAttack()
    assert declare in game.legal_commands(actor=A)
    events = _kill(game, 1)
    assert [e.defender_slot for e in events if isinstance(e, CombatRollResult)] == [1]
    assert game.state.turn_flags.additional_attacks == 0
    assert declare not in game.legal_commands(actor=A)


@pytest.mark.parametrize("card", SLOT_EVENTS)
def test_event_window_rejects_off_turn_and_invalid_commands(monkeypatch, card):
    game, _ = _order_decision(monkeypatch, card)
    # Both printed abilities are registered while the event is in play.
    assert _subscriptions(game, card) == TRIGGERS[card]
    _rejected(game, EndTurn(), A)
    _rejected(game, DeclareAttack(), B)
    _rejected(game, AttackMonster(0), A)
    _rejected(game, PlayLoot(_ref("none", BLANK_RUNE)), B)
    event = _ref("monster-1", card)
    assert len(_locations(game, event)) == 1
    game.assert_card_conservation()
    _settle(game)
    assert _subscriptions(game, card) == []


@pytest.mark.parametrize("card", SLOT_EVENTS)
def test_events_show_public_names_while_resolving(monkeypatch, card):
    game, _ = _order_decision(monkeypatch, card)
    for viewer in (A, B):
        assert f"1. {NAMES[card]} [event]" in _public(game, viewer)
    assert RAW_IDENTIFIER.findall(_presentation(game, A, debug=True))
    _settle(game)
    assert f"{NAMES[card]} [event]" not in _public(game, A)


# ── Chest ────────────────────────────────────────────────────────────────────


def _chest_world(monkeypatch, face, active, card=CHEST):
    """Slot 1 holds a Fly, the chest waits on the deck top."""
    game = _game(monkeypatch, [FLY, card, FLY, FLY], [6, face])
    if active != A:
        complete_turn(game)
        reach_action(game)
        rolls = iter([6, face])
        monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    assert game.acting_seat == active
    return game


@pytest.mark.parametrize("active", [A, B])
@pytest.mark.parametrize("face", sorted(CHEST_CENTS))
def test_chest_face_pays_the_active_player_the_printed_amount(
    monkeypatch, face, active
):
    game = _chest_world(monkeypatch, face, active)
    other = B if active == A else A
    before = {seat: game.state.get_player(seat).cents for seat in (A, B)}
    chest = _ref("monster-1", CHEST)
    events = _reveal(game)
    assert not any(isinstance(event, CardDrawn) for event in events)
    gains = [
        (e.player_id, e.cents)
        for e in events
        if isinstance(e, CoinsGained) and e.reason != "monster_kill"
    ]
    assert gains == [(active, CHEST_CENTS[face])]
    # The Fly's own cent goes to the attacker, who is the active player.
    assert game.state.get_player(active).cents == (
        before[active] + 1 + CHEST_CENTS[face]
    )
    assert game.state.get_player(other).cents == before[other]
    rolls = [
        e
        for e in events
        if isinstance(e, RollFinalized) and e.category is not RollCategory.ATTACK
    ]
    assert [(r.roller, r.value) for r in rolls] == [(active, face)]
    kinds = [type(e) for e in events]
    assert kinds.index(EventEntered) < events.index(rolls[0])
    assert game.zones.monster_discard.cards[-1] == chest
    assert len(_locations(game, chest)) == 1
    assert game.zones.monster_slots.get(0).card_ref.instance_id == "monster-2"
    assert _subscriptions(game, CHEST) == []
    game.assert_card_conservation()


@pytest.mark.parametrize("active", [A, B])
@pytest.mark.parametrize(
    ("face", "count"), [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3)]
)
def test_chest_loot_uses_the_printed_count(monkeypatch, face, count, active):
    game = _chest_world(monkeypatch, face, active, CHEST_2)
    other = B if active == A else A
    player = game.state.get_player(active)
    before = len(player.hand)
    expected = game.zones.loot_deck.cards[-count:][::-1]

    events = _reveal(game)

    draws = [event for event in events if isinstance(event, CardDrawn)]
    assert [(event.player_id, event.card_ref) for event in draws] == [
        (active, card) for card in expected
    ]
    assert player.hand[before:] == expected
    assert not any(
        isinstance(event, CoinsGained) and event.reason != "monster_kill"
        for event in events
    )
    rolls = [
        event
        for event in events
        if isinstance(event, RollFinalized)
        and event.category is not RollCategory.ATTACK
    ]
    assert [(roll.roller, roll.value) for roll in rolls] == [(active, face)]
    assert (
        next(i for i, event in enumerate(events) if isinstance(event, EventEntered))
        < (events.index(rolls[0]))
        < events.index(draws[0])
    )
    opponent_view = game.observe(other, events=events)
    assert [
        event for event in opponent_view.events if isinstance(event, HiddenDraw)
    ] == [HiddenDraw(active, False)] * count
    assert all(
        event.card_ref not in expected
        for event in opponent_view.events
        if isinstance(event, CardDrawn)
    )
    assert (
        next(seat.hand_size for seat in opponent_view.players if seat.seat == active)
        == before + count
    )
    game.assert_card_conservation()


@pytest.mark.parametrize(("recyclable", "expected"), [(2, 3), (0, 1)])
def test_chest_loot_recycles_and_completes_when_supply_runs_out(
    monkeypatch, recyclable, expected
):
    game = _chest_world(monkeypatch, 5, A, CHEST_2)
    loot = game.zones.loot_deck.cards
    game.state.get_player(B).hand.extend(loot[: -(1 + recyclable)])
    game.zones.loot_discard.cards.extend(loot[-(1 + recyclable) : -1])
    del loot[:-1]
    expected_cards = loot + game.zones.loot_discard.cards[::-1]
    chest = _ref("monster-1", CHEST_2)

    events = _reveal(game)

    assert len(expected_cards) == expected
    assert [
        event.card_ref for event in events if isinstance(event, CardDrawn)
    ] == expected_cards
    assert loot == game.zones.loot_discard.cards == []
    assert game.zones.monster_discard.cards.count(chest) == 1
    assert game.zones.monster_slots.get(0).card_ref == _ref("monster-2", FLY)
    assert len(_locations(game, chest)) == 1
    game.assert_card_conservation()


def test_both_chest_printings_keep_their_own_card_identity(monkeypatch):
    game = _game(monkeypatch, [FLY, CHEST, CHEST_2, FLY, FLY], [6, 5, 4])
    coins = _ref("monster-1", CHEST)
    loot = _ref("monster-2", CHEST_2)
    assert (
        pretty_name(get_monster_def(CHEST).card_id)
        == pretty_name(get_monster_def(CHEST_2).card_id)
        == "Chest"
    )

    events = _reveal(game)

    assert [event.card_ref for event in events if isinstance(event, EventEntered)] == [
        coins,
        loot,
    ]
    assert [
        event.cents
        for event in events
        if isinstance(event, CoinsGained) and event.reason != "monster_kill"
    ] == [6]
    assert len([event for event in events if isinstance(event, CardDrawn)]) == 2
    assert game.zones.monster_discard.cards[-2:] == [coins, loot]
    assert game.zones.monster_slots.get(0).card_ref == _ref("monster-3", FLY)
    game.assert_card_conservation()


@pytest.mark.parametrize("count", ["0", "-1", "x", "2.5", "true", "'2'", "null"])
def test_chest_inline_draw_count_is_validated_when_loading(tmp_path, count):
    fixture = tmp_path / "chest.yaml"
    fixture.write_text(
        "CHEST_2:\n"
        "  is_event: true\n"
        "  event_effect:\n"
        "    type: roll_branches\n"
        "    branches:\n"
        f"      5: {{type: draw_loot, count: {count}}}\n",
        encoding="utf-8",
    )
    with pytest.raises(
        ValidationError, match="draw_loot count for face 5 must be a positive integer"
    ):
        monsters._load_registry(fixture)


@pytest.mark.parametrize("card", [CHEST, CHEST_2])
def test_chest_waits_for_its_die_and_rejects_off_turn_commands(monkeypatch, card):
    game = _chest_world(monkeypatch, 4, A, card)
    choose_attack(game, AttackMonster(0))
    _advance(game, lambda g: "Roll:non_attack" in _top_label(g))
    # The die is on the stack but the chest has not paid anything yet.
    player = game.state.get_player(A)
    cents, hand_size = player.cents, len(player.hand)
    holder = game.priority.current()
    other = B if holder == A else A
    _rejected(game, PassPriority(), other)
    _rejected(game, EndTurn(), A)
    _rejected(game, DeclareAttack(), B)
    chest = _ref("monster-1", card)
    assert len(_locations(game, chest)) == 1
    game.assert_card_conservation()
    _settle(game)
    assert player.cents == cents + (3 if card == CHEST else 0)
    assert len(player.hand) == hand_size + (2 if card == CHEST_2 else 0)


@pytest.mark.parametrize("card", [CHEST, CHEST_2])
def test_chest_shows_its_public_name_and_slot(monkeypatch, card):
    game = _chest_world(monkeypatch, 4, A, card)
    choose_attack(game, AttackMonster(0))
    _advance(game, lambda g: "Roll:non_attack" in _top_label(g))
    for viewer in (A, B):
        assert "1. Chest [event]" in _public(game, viewer)
    assert RAW_IDENTIFIER.findall(_presentation(game, A, debug=True))


# ── Policy games and replay ──────────────────────────────────────────────────


def _policy_game(card, seed):
    first, second = PlayerState(A, 4, 4), PlayerState(B, 4, 4)
    deal = [card, *[FLY] * 6] if card in MONSTERS else [FLY, card, *[FLY] * 6]
    return setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(24)],
        treasure_cards=[_ref(f"treasure-{n}", DRY_BABY) for n in range(12)],
        monster_cards=[
            _ref(f"monster-{n}", c) for n, c in reversed(list(enumerate(deal)))
        ],
        rng=RNG(seed=seed),
        monster_slot_count=2,
        check_conservation=True,
    )


def _replay_run(card, seed, recorded=None):
    game = _policy_game(card, seed)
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
            submit(choose_command(game.observe(actor)), actor)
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


@pytest.mark.parametrize("card", (*PACK, CHEST_2))
def test_policy_games_with_the_card_replay_identically(card):
    commands, first, events = _replay_run(card, 1)
    assert len(commands) > 30
    seen = {
        e.card_ref.card_id
        for e in events
        if isinstance(e, (EventEntered, MonsterEnteredActiveSlot))
    }
    assert card in seen
    _, second, _ = _replay_run(card, 1, list(commands))
    assert second == first
