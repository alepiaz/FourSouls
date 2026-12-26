"""R26 ready designs pack C: seven no-primitive roll and pile cards.

Printed card text (Base Game V2, official card pages and card images):
- Spoon Bender (active treasure): "[Tap] Add 1 to a roll."
- Mini Mush (active treasure): "[Tap] Subtract up to 2 from a roll."
- The Compass, The Map, The Blue Map (passive treasures): "At the end of your
  turn, look at the top 4 cards of the loot / monster / treasure deck. Put them
  back in any order."
- I Can See Forever! (Good Event): "Look at the top 6 cards of the loot deck.
  Put them back in any order, then loot 1."
- Sack Head (active treasure): "[Tap] Look at the top card of a deck. You may
  put that card on the bottom of that deck."

Declared interpretations (extended rulebook, https://foursouls.com/rules/
extended-rulebook/): "a roll" is any player's pending roll, attack or not, and a
roll never leaves 1-6; "up to 2" includes 0. The reorder of The Compass and The
Map is mandatory; keeping the order is one of the legal orders. The Blue Map's
page says "You may put them back" while the printed card has no "may"; the
maintainer chose the page's wording, so its controller may also decline before
the first pick, which leaves the same order. Sack Head's deck is chosen,
publicly, when the ability is activated, because targets named before the first
period are chosen as an ability is put on the stack. A deck shorter than the
printed number shows the cards it has. An event's "you" is the active player.
"""

from dataclasses import asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import FLY, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import (
    DRY_BABY,
    GODHEAD,
    LUCKY_FOOT,
    MAMA_MEGA,
    TREASURE_REGISTRY,
)
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CardDrawn,
    CoinsGained,
    EventEntered,
    PileObserved,
    RollFinalized,
    RollModified,
    TurnEnding,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    BuyShop,
    ChooseTarget,
    DeclineDecision,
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
from foursouls.model.target import PileCardTarget
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    pass_cycle,
    place_die,
    reach_action,
)

A, B = PlayerId("P1"), PlayerId("P2")
SPOON_BENDER = CardId("SPOON_BENDER")
MINI_MUSH = CardId("MINI_MUSH")
THE_COMPASS = CardId("THE_COMPASS")
THE_MAP = CardId("THE_MAP")
THE_BLUE_MAP = CardId("THE_BLUE_MAP")
I_CAN_SEE = CardId("I_CAN_SEE_FOREVER!")
SACK_HEAD = CardId("SACK_HEAD")
CHEST = CardId("CHEST")
TROLL_BOMBS = CardId("TROLL_BOMBS")
DECOY = CardId("DECOY")
ROLL_ITEMS = (SPOON_BENDER, MINI_MUSH)
MAPS = {THE_COMPASS: "loot", THE_MAP: "monster", THE_BLUE_MAP: "treasure"}
DECKS = ("loot", "monster", "treasure")
TREASURES = (*ROLL_ITEMS, *MAPS, SACK_HEAD)
PACK = (*TREASURES, I_CAN_SEE)
NAMES = {
    SPOON_BENDER: "Spoon Bender",
    MINI_MUSH: "Mini Mush",
    THE_COMPASS: "The Compass",
    THE_MAP: "The Map",
    THE_BLUE_MAP: "The Blue Map",
    I_CAN_SEE: "I Can See Forever!",
    SACK_HEAD: "Sack Head",
}
SUBSCRIBED_EVENTS = (TurnEnding, EventEntered)


def _ref(instance, card):
    return CardRef(InstanceId(instance), card)


def _game(
    monkeypatch,
    *,
    items=None,
    faces=None,
    deal=(FLY,) * 9,
    loot=16,
    treasures=(DRY_BABY,) * 9,
    slots=1,
    hp=9,
    cents=0,
):
    """A two-seat game in P1's action phase, with unshuffled decks.

    `items` maps a seat to its items in play. `deal` and `treasures` list each
    deck from its top, before slots are filled. The loot deck is loot-0 (bottom)
    upwards; P1's turn draw takes the top one. `faces` script the die.
    """
    players = [PlayerState(seat, hp, hp) for seat in (A, B)]
    for player in players:
        player.cents = cents
        for n, card in enumerate((items or {}).get(player.player_id, ())):
            player.items.append(ItemInPlay(_ref(f"{player.player_id}-item-{n}", card)))
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)

    def deck(kind, cards):
        return [_ref(f"{kind}-{n}", c) for n, c in reversed(list(enumerate(cards)))]

    game = setup_game(
        GameState.from_players(players),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(loot)],
        treasure_cards=deck("treasure", treasures),
        monster_cards=deck("monster", deal),
        rng=RNG(seed=0),
        starting_hand_size=0,
        shop_size=1,
        monster_slot_count=slots,
        check_conservation=True,
    )
    if faces is not None:
        rolls = iter(faces)
        monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    return game


def _top_down(game, deck):
    cards = game.zones.pile_cards(deck, "deck")
    return [str(ref.instance_id) for ref in reversed(cards)]


def _hand(game, seat):
    return [str(ref.instance_id) for ref in game.state.get_player(seat).hand]


def _offered(game, kind, actor):
    return [c for c in game.legal_commands(actor=actor) if isinstance(c, kind)]


def _activations(game, card, actor):
    owned = {
        item.card_ref.instance_id
        for item in game.state.get_player(actor).items
        if item.card_ref.card_id == card
    }
    return [c for c in _offered(game, ActivateItem, actor) if c.instance_id in owned]


def _subscriptions(game, card):
    return [
        (entry.ability.definition.ability_id, entry.ability.controller_id)
        for event_type in SUBSCRIBED_EVENTS
        for entry in game.event_dispatcher.subscriptions_for(event_type)
        if entry.ability.source.card_ref.card_id == card
    ]


def _locations(game, card):
    return [
        where.split("[")[0]
        for where, ref in physical_locations(game)
        if ref.card_id == card
    ]


def _snapshot(game):
    """Everything a rejected command must leave untouched."""
    return (
        game.rng._r.getstate(),
        asdict(game.state),
        tuple(game.log.events),
        tuple((item.stack_id, item.label) for item in game.stack.items()),
        tuple((die.stack_id, die.value) for die in game.pending_rolls()),
        game.pending_decision,
        game.priority.current(),
        frozenset(game.priority.passed),
        game.zone_identities.active_bindings(),
        tuple(physical_locations(game)),
        tuple(tuple(_top_down(game, deck)) for deck in DECKS),
        tuple(
            (sub.subscription_id, sub.ability.instance_id)
            for event_type in SUBSCRIBED_EVENTS
            for sub in game.event_dispatcher.subscriptions_for(event_type)
        ),
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _looks(game, viewer):
    return [
        (e.deck, [str(ref.instance_id) for ref in e.cards])
        for e in game.observe(viewer).events
        if isinstance(e, PileObserved)
    ]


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


def _first(game, decision):
    return game.legal_commands(actor=decision.owner_id)[0]


def _settle(game):
    """Pass priority and take the first choice until the stack is empty."""
    events = []
    for _ in range(80):
        decision = game.pending_decision
        if decision is not None:
            events += game.step(_first(game, decision), actor=decision.owner_id).events
        elif game.stack.empty():
            return events
        else:
            events += pass_cycle(game).events
    raise AssertionError("the stack never emptied")


def _until(game, stop):
    """Pass priority until `stop(game)`, taking the first of any other choice."""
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


def _pile_choice(game):
    decision = game.pending_decision
    return decision is not None and isinstance(decision.candidates[0], PileCardTarget)


def _rolling(category):
    def stop(game):
        top = game.stack.top()
        return top is not None and top.label == f"Roll:{category}"

    return stop


def _end_turn(game):
    """End the turn and pass until a choice opens or the next turn starts."""
    turn = game.state.active_player_id
    events = list(game.step(EndTurn(), actor=game.acting_seat).events)
    for _ in range(20):
        if game.pending_decision is not None or game.state.active_player_id != turn:
            return events
        events += pass_cycle(game).events
    raise AssertionError("the turn never ended")


def _reorder(game, order, actor=A):
    """Pick the looked-at cards top first, by instance; the last is implied."""
    for instance in order[:-1]:
        (pick,) = [
            c
            for c in _offered(game, ChooseTarget, actor)
            if c.target.card_ref.instance_id == instance
        ]
        game.step(pick, actor=actor)


def _give_priority(game, actor):
    if game.acting_seat != actor:
        game.step(PassPriority(), actor=game.acting_seat)
    assert game.acting_seat == actor


def _steal(game, card, thief=B):
    """`thief`'s Decoy trades for `card`; the active player then acts again."""
    _give_priority(game, thief)
    (swap,) = [
        c for c in _activations(game, DECOY, thief) if c.target.card_ref.card_id == card
    ]
    game.step(swap, actor=thief)
    _settle(game)
    _give_priority(game, game.state.active_player_id)


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


# ── Definitions ──────────────────────────────────────────────────────────────


def test_cards_are_registered_with_printed_names_outside_the_default_demo():
    for card in PACK:
        assert pretty_name(card) == NAMES[card]
        for seed in (0, 1):
            assert card not in _demo_card_ids(build_demo_game(seed=seed))
    for card in TREASURES:
        definition = TREASURE_REGISTRY[card]
        assert definition.name == NAMES[card]
        assert not (definition.eternal or definition.is_one_use or definition.is_guppy)
        assert definition.recharge_on == "start_of_turn"
    for card in MAPS:
        assert TREASURE_REGISTRY[card].activation_options() == ()
    event = get_monster_def(I_CAN_SEE)
    assert event.is_event and not event.has_soul and not event.is_curse


# ── Spoon Bender and Mini Mush ───────────────────────────────────────────────


def _tap_on_roll(game, card, holder):
    """The holder taps `card` for the pending roll; the value choice is open."""
    _give_priority(game, holder)
    (tap,) = _activations(game, card, holder)
    assert tap.target.stack_id == game.stack.top().stack_id
    game.step(tap, actor=holder)
    pass_cycle(game)
    assert game.pending_decision.owner_id == holder


def _values(game, holder):
    return [c.target.value for c in _offered(game, ChooseTarget, holder)]


def _choose_value(game, holder, value):
    (choice,) = [
        c for c in _offered(game, ChooseTarget, holder) if c.target.value == value
    ]
    return list(game.step(choice, actor=holder).events)


CHANGES = [
    (SPOON_BENDER, 3, 1, 4),
    (SPOON_BENDER, 5, 1, 6),
    (SPOON_BENDER, 6, 1, 6),
    (MINI_MUSH, 5, 0, 5),
    (MINI_MUSH, 5, -1, 4),
    (MINI_MUSH, 5, -2, 3),
    (MINI_MUSH, 2, -2, 1),
    (MINI_MUSH, 1, -1, 1),
]


@pytest.mark.parametrize("holder", [A, B])
@pytest.mark.parametrize("card,face,value,final", CHANGES)
def test_an_attack_roll_changes_by_the_chosen_amount_within_one_and_six(
    monkeypatch, card, face, value, final, holder
):
    # P1 always attacks, so holder P2 changes another player's roll.
    game = _game(monkeypatch, items={holder: [card]}, faces=[face, 6, 6])
    choose_attack(game, AttackMonster(0))
    place_die(game)
    _tap_on_roll(game, card, holder)
    assert _values(game, holder) == ([1] if card == SPOON_BENDER else [0, -1, -2])
    events = _choose_value(game, holder, value)
    (change,) = [e for e in events if isinstance(e, RollModified)]
    assert (change.actor, change.before, change.value) == (holder, face, final)
    events += _until(game, lambda g: not _rolling("attack")(g))
    (result,) = [e for e in events if isinstance(e, RollFinalized)]
    assert (result.roller, result.value) == (A, final)
    game.assert_card_conservation()


@pytest.mark.parametrize("holder", [A, B])
@pytest.mark.parametrize(
    "card,face,value,cents",
    [(SPOON_BENDER, 2, 1, 3), (MINI_MUSH, 5, -1, 3), (MINI_MUSH, 3, -2, 1)],
)
def test_a_non_attack_roll_pays_the_changed_result(
    monkeypatch, card, face, value, cents, holder
):
    # Killing the Fly reveals Chest: 1-2 pays 1 cent, 3-4 pays 3, 5-6 pays 6.
    game = _game(
        monkeypatch,
        items={holder: [card]},
        deal=(FLY, CHEST, *[FLY] * 5),
        faces=[6, face],
    )
    choose_attack(game, AttackMonster(0))
    _until(game, _rolling("non_attack"))
    before = [game.state.get_player(seat).cents for seat in (A, B)]
    _tap_on_roll(game, card, holder)
    events = _choose_value(game, holder, value) + _settle(game)
    assert [e.cents for e in events if isinstance(e, CoinsGained)] == [cents]
    after = [game.state.get_player(seat).cents for seat in (A, B)]
    assert after == [before[0] + cents, before[1]]


@pytest.mark.parametrize("card", ROLL_ITEMS)
def test_roll_items_need_a_pending_roll_their_holder_and_a_charge(monkeypatch, card):
    game = _game(monkeypatch, items={A: [card]}, faces=[3, 6, 6])
    assert _activations(game, card, A) == []
    choose_attack(game, AttackMonster(0))
    place_die(game)
    (tap,) = _activations(game, card, A)
    _rejected(game, tap, B)
    game.step(tap, actor=A)
    # Tapping is the cost: the item is spent before the ability resolves.
    assert _activations(game, card, A) == []
    _rejected(game, tap, A)
    pass_cycle(game)
    choice = _offered(game, ChooseTarget, A)[0]
    _rejected(game, choice, B)
    _rejected(game, DeclineDecision(choice.decision_id), A)
    game.step(choice, actor=A)
    _until(game, lambda g: g.stack.empty() and g.combat is None)
    complete_turn(game)
    assert game.state.active_player_id == B
    assert game.state.get_player(A).items[0].is_tapped
    reach_action(game)
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == A
    assert not game.state.get_player(A).items[0].is_tapped


def test_both_roll_items_can_change_the_same_roll(monkeypatch):
    game = _game(
        monkeypatch, items={A: [SPOON_BENDER], B: [MINI_MUSH]}, faces=[6, 6, 6]
    )
    choose_attack(game, AttackMonster(0))
    place_die(game)
    _tap_on_roll(game, SPOON_BENDER, A)
    _choose_value(game, A, 1)
    # The 6 stayed a 6, so two less is a 4 rather than a 5.
    _tap_on_roll(game, MINI_MUSH, B)
    _choose_value(game, B, -2)
    assert [die.value for die in game.pending_rolls()] == [4]


def test_cli_shows_the_sign_of_a_subtracted_value(monkeypatch):
    game = _game(monkeypatch, items={B: [MINI_MUSH]}, faces=[5])
    choose_attack(game, AttackMonster(0))
    place_die(game)
    _give_priority(game, B)
    assert "Mini Mush" in _public(game, B)
    _tap_on_roll(game, MINI_MUSH, B)
    assert list(menu_labels(build_menu(game.observe(B)))) == [
        "Answer decision",
        "0 for P1's attack roll",
        "-1 for P1's attack roll",
        "-2 for P1's attack roll",
    ]
    _public(game, A)
    _public(game, B)


@pytest.mark.parametrize(
    "card,labels",
    [
        (GODHEAD, ["1 for P1's attack roll", "6 for P1's attack roll"]),
        (SPOON_BENDER, ["1 for P1's attack roll"]),
    ],
)
def test_cli_labels_of_positive_values_have_no_sign_or_arrow(monkeypatch, card, labels):
    game = _game(monkeypatch, items={A: [card]}, faces=[3])
    choose_attack(game, AttackMonster(0))
    place_die(game)
    (offer,) = [a for a in game.observe(A).actions if a.ability is not None]
    assert offer.target_label == "P1's attack roll (3)"
    _tap_on_roll(game, card, A)
    assert [a.target_label for a in game.observe(A).actions] == labels


def test_only_the_new_items_reach_an_attack_roll_lucky_foot_ignores(monkeypatch):
    items = [LUCKY_FOOT, SPOON_BENDER, MINI_MUSH]
    game = _game(monkeypatch, items={A: items}, faces=[3])
    choose_attack(game, AttackMonster(0))
    place_die(game)
    assert [len(_activations(game, card, A)) for card in items] == [0, 1, 1]


# ── The Compass, The Map and The Blue Map ────────────────────────────────────


@pytest.mark.parametrize("card", MAPS)
def test_a_map_reorders_the_top_four_of_its_own_deck(monkeypatch, card):
    game = _game(monkeypatch, items={A: [card]})
    before = {deck: _top_down(game, deck) for deck in DECKS}
    events = _end_turn(game)
    assert any(isinstance(e, TurnEnding) for e in events)
    assert game.state.phase is Phase.END and game.state.active_player_id == A
    assert game.pending_decision.owner_id == A
    deck = MAPS[card]
    one, two, three, four, *rest = before[deck]
    assert _looks(game, A) == [(deck, [one, two, three, four])]
    assert len(_offered(game, ChooseTarget, A)) == 4
    _reorder(game, [three, one, four, two])
    assert game.pending_decision is None
    after = {name: _top_down(game, name) for name in DECKS}
    assert after == {**before, deck: [three, one, four, two, *rest]}
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [THE_COMPASS, THE_MAP])
def test_a_map_reorder_is_mandatory_but_may_keep_the_order(monkeypatch, card):
    game = _game(monkeypatch, items={A: [card]})
    before = _top_down(game, MAPS[card])
    _end_turn(game)
    while game.pending_decision is not None:
        choices = _offered(game, ChooseTarget, A)
        assert _offered(game, DeclineDecision, A) == []
        _rejected(game, DeclineDecision(choices[0].decision_id), A)
        game.step(choices[0], actor=A)
    assert _top_down(game, MAPS[card]) == before


def test_the_blue_map_may_be_declined_only_before_the_first_pick(monkeypatch):
    game = _game(monkeypatch, items={A: [THE_BLUE_MAP]})
    before = {deck: _top_down(game, deck) for deck in DECKS}
    _end_turn(game)
    # The look has already happened and stays private.
    assert _looks(game, A) == [("treasure", before["treasure"][:4])]
    assert _looks(game, B) == []
    (decline,) = _offered(game, DeclineDecision, A)
    _rejected(game, decline, B)
    game.step(decline, actor=A)
    assert game.pending_decision is None
    assert {deck: _top_down(game, deck) for deck in DECKS} == before
    game.assert_card_conservation()

    game = _game(monkeypatch, items={A: [THE_BLUE_MAP]})
    _end_turn(game)
    while game.pending_decision is not None:
        # Choosing every card in place keeps the order without declining.
        game.step(_offered(game, ChooseTarget, A)[0], actor=A)
        if game.pending_decision is not None:
            assert _offered(game, DeclineDecision, A) == []
            _rejected(game, DeclineDecision(game.pending_decision.decision_id), A)
    assert _top_down(game, "treasure") == before["treasure"]


@pytest.mark.parametrize("card", MAPS)
def test_a_map_triggers_once_at_the_end_of_only_its_controllers_turn(monkeypatch, card):
    game = _game(monkeypatch, items={B: [card]})
    # P1's turn ends without a look, P2's own turn ends with one.
    events = _end_turn(game)
    assert game.pending_decision is None and game.state.active_player_id == B
    assert not any(isinstance(e, PileObserved) for e in events)
    reach_action(game)
    events = _end_turn(game)
    assert game.pending_decision.owner_id == B
    events += _until(game, lambda g: g.state.active_player_id == A)
    assert len([e for e in events if isinstance(e, PileObserved)]) == 1


@pytest.mark.parametrize("card", MAPS)
def test_a_map_keeps_the_look_and_the_picks_from_the_other_seat(monkeypatch, card):
    games = [_game(monkeypatch, items={A: [card]}) for _ in range(2)]
    # The second game hides another order on top of the same deck.
    games[1].zones.pile_cards(MAPS[card], "deck").reverse()
    for game in games:
        _end_turn(game)
    assert _looks(games[0], A) != _looks(games[1], A)
    assert _looks(games[0], B) == [] == _looks(games[1], B)
    for _ in range(4):
        assert games[0].observe(B) == games[1].observe(B)
        assert games[0].observe(B).actions == ()
        if games[0].pending_decision is None:
            break
        _rejected(games[0], _first(games[0], games[0].pending_decision), B)
        for game in games:
            game.step(_first(game, game.pending_decision), actor=A)
    assert games[0].pending_decision is None


@pytest.mark.parametrize("card", MAPS)
def test_a_map_shows_public_names_and_one_based_positions(monkeypatch, card):
    game = _game(monkeypatch, items={A: [card]})
    assert NAMES[card] in _public(game, A)
    _end_turn(game)
    name = {"loot": "A Penny!", "monster": "Fly", "treasure": "Dry Baby"}[MAPS[card]]
    text = _public(game, A)
    for position in (1, 2, 3, 4):
        assert f"{name} (position {position})" in text
    assert f"{name} (position 4)" not in _public(game, B)
    assert RAW_IDENTIFIER.findall(_presentation(game, A, debug=True))


@pytest.mark.parametrize("left", [0, 1, 3])
def test_the_compass_on_a_short_deck_shows_only_the_cards_it_has(monkeypatch, left):
    # P1's turn draw takes one card first.
    game = _game(monkeypatch, items={A: [THE_COMPASS]}, loot=left + 1)
    before = _top_down(game, "loot")
    assert len(before) == left
    events = _end_turn(game)
    (look,) = [e for e in events if isinstance(e, PileObserved)]
    assert [str(ref.instance_id) for ref in look.cards] == before
    # With zero or one card there is nothing to order.
    assert (game.pending_decision is None) == (left < 2)
    if left == 3:
        _reorder(game, before[::-1])
        assert _top_down(game, "loot") == before[::-1]


def _play_only_loot_card(game, seat):
    (play,) = _offered(game, PlayLoot, seat)
    game.step(play, actor=seat)
    _settle(game)


def test_the_compass_sees_a_deck_recycled_by_its_last_draw(monkeypatch):
    game = _game(monkeypatch, items={B: [THE_COMPASS]}, loot=2)
    _play_only_loot_card(game, A)
    _end_turn(game)
    # P2's turn draw takes the last card, so the discard is the deck at once.
    reach_action(game)
    assert _hand(game, B) == ["loot-0"]
    assert _top_down(game, "loot") == ["loot-1"]
    events = _end_turn(game)
    (look,) = [e for e in events if isinstance(e, PileObserved)]
    assert [str(ref.instance_id) for ref in look.cards] == ["loot-1"]


def test_a_look_does_not_recycle_a_discard_made_after_both_piles_emptied(monkeypatch):
    game = _game(monkeypatch, items={A: [THE_COMPASS]}, loot=1)
    # P1 drew the only loot card with an empty discard, then plays it.
    _play_only_loot_card(game, A)
    assert _top_down(game, "loot") == [] and len(game.zones.loot_discard) == 1
    events = _end_turn(game)
    (look,) = [e for e in events if isinstance(e, PileObserved)]
    assert look.cards == () and game.state.active_player_id == B


def test_the_next_draw_follows_the_compass_order(monkeypatch):
    game = _game(monkeypatch, items={A: [THE_COMPASS]})
    _end_turn(game)
    one, two, three, four = _top_down(game, "loot")[:4]
    _reorder(game, [three, one, two, four])
    _until(game, lambda g: g.state.phase is Phase.ACTION)
    assert game.state.active_player_id == B
    assert [str(r.instance_id) for r in game.state.get_player(B).hand] == [three]


def test_the_next_monster_follows_the_map_order(monkeypatch):
    game = _game(monkeypatch, items={A: [THE_MAP]}, faces=[6])
    _end_turn(game)
    one, two, three, four = _top_down(game, "monster")[:4]
    _reorder(game, [four, one, two, three])
    _until(game, lambda g: g.state.phase is Phase.ACTION)
    old = game.zones.monster_slots.get(0).card_ref
    choose_attack(game, AttackMonster(0))

    def replaced(game):
        monster = game.zones.monster_slots.get(0)
        return monster is not None and monster.card_ref != old

    _until(game, replaced)
    assert game.zones.monster_slots.get(0).card_ref.instance_id == four


@pytest.mark.parametrize("first", MAPS)
def test_the_controller_orders_several_maps(monkeypatch, first):
    game = _game(monkeypatch, items={A: list(MAPS)})
    _end_turn(game)
    decision = game.pending_decision
    assert decision.kind is DecisionKind.TRIGGER_ORDER and decision.owner_id == A

    def answer(decision):
        commands = game.legal_commands(actor=A)
        if decision.kind is DecisionKind.TRIGGER_ORDER:
            queue = game.ability_engine.trigger_queue
            for command in commands:
                source = queue.get(command.target).context.source
                if source.card_ref.card_id == first:
                    return command
        return commands[0]

    looked = []
    for _ in range(60):
        if game.state.active_player_id == B:
            break
        decision = game.pending_decision
        if decision is not None:
            events = game.step(answer(decision), actor=A).events
        else:
            events = pass_cycle(game).events
        looked += [e.deck for e in events if isinstance(e, PileObserved)]
    # The first trigger put on the stack resolves last.
    assert sorted(looked) == sorted(DECKS) and looked[-1] == MAPS[first]


@pytest.mark.parametrize("card", MAPS)
def test_a_stolen_map_works_for_its_new_controller(monkeypatch, card):
    game = _game(monkeypatch, items={A: [card], B: [DECOY]})
    ability = f"{card.lower()}_end"
    assert _subscriptions(game, card) == [(ability, A)]
    _steal(game, card)
    assert _subscriptions(game, card) == [(ability, B)]
    assert len(_locations(game, card)) == 1
    _end_turn(game)
    assert game.pending_decision is None and game.state.active_player_id == B
    reach_action(game)
    _end_turn(game)
    assert game.pending_decision.owner_id == B
    game.assert_card_conservation()


# ── I Can See Forever! ───────────────────────────────────────────────────────


def _reveal(monkeypatch, *, loot=16, play=False):
    """P1 attacks the only Fly, whose death reveals I Can See Forever!.

    With `play`, P1 first plays the loot card drawn this turn.
    """
    deal = (FLY, I_CAN_SEE, *[FLY] * 5)
    game = _game(monkeypatch, deal=deal, faces=[6, 6, 6], loot=loot)
    if play:
        _play_only_loot_card(game, A)
    choose_attack(game, AttackMonster(0))
    return game


def _slot_cards(game):
    slots = game.zones.monster_slots
    return [slots.get(i).card_ref.card_id for i in slots.filled_indices()]


def test_the_event_reorders_six_loot_cards_then_loots_the_chosen_top(monkeypatch):
    game = _reveal(monkeypatch)
    _until(game, _pile_choice)
    assert game.pending_decision.owner_id == A
    listeners = [ability for ability, _ in _subscriptions(game, I_CAN_SEE)]
    assert listeners == ["i_can_see_forever_look"]
    before, hand = _top_down(game, "loot"), _hand(game, A)
    assert _looks(game, A) == [("loot", before[:6])] and _looks(game, B) == []
    choice = _offered(game, ChooseTarget, A)[0]
    _rejected(game, choice, B)
    _rejected(game, DeclineDecision(choice.decision_id), A)
    order = [before[i] for i in (4, 0, 5, 1, 3, 2)]
    _reorder(game, order)
    _settle(game)
    assert _hand(game, A) == [*hand, order[0]] and _hand(game, B) == []
    assert _top_down(game, "loot") == [*order[1:], *before[6:]]
    assert _locations(game, I_CAN_SEE) == ["monster_discard"]
    assert _subscriptions(game, I_CAN_SEE) == []
    game.assert_card_conservation()


@pytest.mark.parametrize("left", [0, 1, 4])
def test_the_event_on_a_short_deck_looks_at_what_is_there_then_loots(monkeypatch, left):
    # P1's turn draw takes one card first; the Fly's cent reward takes none.
    # With nothing left, the card is played, so the loot recycles the discard.
    game = _reveal(monkeypatch, loot=left + 1, play=left == 0)
    before = _top_down(game, "loot")
    assert len(before) == left
    events = _until(game, lambda g: _locations(g, I_CAN_SEE) == ["monster_discard"])
    (look,) = [e for e in events if isinstance(e, PileObserved)]
    assert [str(ref.instance_id) for ref in look.cards] == before
    assert [e.player_id for e in events if isinstance(e, CardDrawn)] == [A]
    assert _hand(game, A)[-1] == (before[0] if before else "loot-0")
    assert len(_top_down(game, "loot")) == max(left - 1, 0)
    game.assert_card_conservation()


def test_an_off_turn_reveal_belongs_to_the_active_player(monkeypatch):
    deal = (FLY, I_CAN_SEE, *[FLY] * 5)
    game = _game(monkeypatch, deal=deal, items={B: [MAMA_MEGA]})
    _give_priority(game, B)
    (blast,) = _activations(game, MAMA_MEGA, B)
    game.step(blast, actor=B)
    _until(game, _pile_choice)
    assert game.pending_decision.owner_id == A and _looks(game, B) == []
    before = [len(_hand(game, seat)) for seat in (A, B)]
    _settle(game)
    after = [len(_hand(game, seat)) for seat in (A, B)]
    assert after == [before[0] + 1, before[1]]


def test_another_event_entering_does_not_trigger_the_card_again(monkeypatch):
    # P1 kills one Fly, revealing this event. While its ability waits on the
    # stack, P2's Mama Mega kills the other Fly and Troll Bombs enters beside it.
    game = _game(
        monkeypatch,
        deal=(FLY, FLY, I_CAN_SEE, TROLL_BOMBS, *[FLY] * 5),
        slots=2,
        items={B: [MAMA_MEGA]},
        faces=[6],
    )
    choose_attack(game, AttackMonster(0))
    events = _until(game, lambda g: I_CAN_SEE in _slot_cards(g) and not g.stack.empty())
    _give_priority(game, B)
    (blast,) = _activations(game, MAMA_MEGA, B)
    events += game.step(blast, actor=B).events
    events += _until(game, lambda g: TROLL_BOMBS in _slot_cards(g))
    assert I_CAN_SEE in _slot_cards(game)
    events += _until(game, lambda g: _locations(g, I_CAN_SEE) == ["monster_discard"])
    events += _settle(game)
    entered = [e.card_ref.card_id for e in events if isinstance(e, EventEntered)]
    assert entered == [I_CAN_SEE, TROLL_BOMBS]
    assert len([e for e in events if isinstance(e, PileObserved)]) == 1
    assert len([e for e in events if isinstance(e, CardDrawn)]) == 1


def test_the_event_shows_public_names_and_one_based_positions(monkeypatch):
    game = _reveal(monkeypatch)
    _until(game, _pile_choice)
    for viewer in (A, B):
        assert "1. I Can See Forever! [event]" in _public(game, viewer)
    assert "A Penny! (position 6)" in _public(game, A)
    assert "(position 6)" not in _public(game, B)


# ── Sack Head ────────────────────────────────────────────────────────────────


def _sack(game, deck, actor=A):
    (tap,) = [
        c
        for c in _activations(game, SACK_HEAD, actor)
        if c.ability_id == f"sack_head_{deck}"
    ]
    return tap


@pytest.mark.parametrize("bottom", [True, False])
@pytest.mark.parametrize("deck", DECKS)
def test_sack_head_looks_at_one_deck_and_may_bottom_the_card(monkeypatch, deck, bottom):
    game = _game(monkeypatch, items={A: [SACK_HEAD]})
    before = {name: _top_down(game, name) for name in DECKS}
    game.step(_sack(game, deck), actor=A)
    # Nothing is seen until the ability resolves.
    assert _looks(game, A) == []
    pass_cycle(game)
    top, *rest = before[deck]
    assert _looks(game, A) == [(deck, [top])] and _looks(game, B) == []
    (put,) = _offered(game, ChooseTarget, A)
    (keep,) = _offered(game, DeclineDecision, A)
    _rejected(game, put, B)
    _rejected(game, keep, B)
    game.step(put if bottom else keep, actor=A)
    after = {name: _top_down(game, name) for name in DECKS}
    expected = [*rest, top] if bottom else before[deck]
    assert after == {**before, deck: expected}
    assert game.stack.empty()
    game.assert_card_conservation()


def test_sack_head_is_one_tap_for_one_deck_each_turn(monkeypatch):
    game = _game(monkeypatch, items={A: [SACK_HEAD]})
    taps = [_sack(game, deck) for deck in DECKS]
    assert len(_activations(game, SACK_HEAD, A)) == 3
    _rejected(game, taps[0], B)
    game.step(taps[1], actor=A)
    for tap in taps:
        _rejected(game, tap, A)
    _settle(game)
    complete_turn(game)
    reach_action(game)
    assert game.state.get_player(A).items[0].is_tapped
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == A
    assert len(_activations(game, SACK_HEAD, A)) == 3


def test_sack_head_works_on_another_players_turn(monkeypatch):
    game = _game(monkeypatch, items={B: [SACK_HEAD]})
    _give_priority(game, B)
    top = _top_down(game, "monster")[0]
    game.step(_sack(game, "monster", B), actor=B)
    pass_cycle(game)
    assert _looks(game, B) == [("monster", [top])] and _looks(game, A) == []
    (put,) = _offered(game, ChooseTarget, B)
    game.step(put, actor=B)
    assert _top_down(game, "monster")[-1] == top


def test_sack_head_on_an_empty_deck_shows_nothing_and_offers_no_choice(monkeypatch):
    game = _game(monkeypatch, items={A: [SACK_HEAD]}, loot=1)
    assert _top_down(game, "loot") == []
    game.step(_sack(game, "loot"), actor=A)
    events = pass_cycle(game).events
    assert [e.cards for e in events if isinstance(e, PileObserved)] == [()]
    assert _top_down(game, "loot") == [] and game.pending_decision is None


def test_sack_head_shows_its_deck_to_everyone_and_the_card_to_one(monkeypatch):
    game = _game(monkeypatch, items={A: [SACK_HEAD]})
    text = _public(game, A)
    for deck in DECKS:
        assert f"Look at the top card of the {deck} deck." in text
    game.step(_sack(game, "treasure"), actor=A)
    # Every seat's view carries the chosen activation. The CLI stack panel shows
    # only the item's name, as for any item with several activations.
    for viewer in (A, B):
        (entry,) = game.observe(viewer).stack
        assert entry.ability == "sack_head_treasure"
        assert "Sack Head" in _public(game, viewer)
    pass_cycle(game)
    assert "Dry Baby (position 1)" in _public(game, A)
    assert "Dry Baby (position 1)" not in _public(game, B)


# ── Lifecycle ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("card", TREASURES)
def test_a_bought_card_enters_once_and_leaves_with_its_listener(monkeypatch, card):
    # P1 buys the card, attacks with 1 HP, misses and pays it as the penalty.
    game = _game(
        monkeypatch,
        treasures=(card, *[DRY_BABY] * 6),
        faces=[1, 1],
        hp=1,
        cents=10,
    )
    listeners = [(f"{card.lower()}_end", A)] if card in MAPS else []
    assert len(_locations(game, card)) == 1 and _subscriptions(game, card) == []
    _rejected(game, BuyShop(0), B)
    choose_purchase(game, BuyShop(0), actor=A)
    _settle(game)
    assert [i.card_ref.card_id for i in game.state.get_player(A).items] == [card]
    assert len(_locations(game, card)) == 1
    assert _subscriptions(game, card) == listeners
    choose_attack(game, AttackMonster(0))
    events = _until(game, lambda g: g.state.active_player_id == B)
    assert game.state.get_player(A).items == []
    assert _locations(game, card) == ["treasure_discard"]
    assert _subscriptions(game, card) == []
    assert not any(isinstance(e, PileObserved) for e in events)
    game.assert_card_conservation()


# ── Policy games and replay ──────────────────────────────────────────────────


def _policy_game(card, seed):
    first, second = PlayerState(A, 4, 4), PlayerState(B, 4, 4)
    deal = [FLY] * 8
    if card == I_CAN_SEE:
        deal[2] = card
    else:
        for player in (first, second):
            player.items.append(ItemInPlay(_ref(f"{player.player_id}-item", card)))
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


def _policy_command(game, card, actor, turn):
    """The combat policy, but tap a pack card for a rotating option when offered."""
    taps = _activations(game, card, actor)
    return taps[turn % len(taps)] if taps else choose_command(game.observe(actor))


def _replay_run(card, seed, recorded=None):
    game = _policy_game(card, seed)
    commands, events = [], []

    def submit(command, actor):
        commands.append((actor, command))
        result = game.step(command, actor=actor)
        events.extend(result.events)
        game.assert_card_conservation()

    if recorded is None:
        for turn in range(300):
            if game.game_over:
                break
            actor = game.acting_seat
            submit(_policy_command(game, card, actor, turn), actor)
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


@pytest.mark.parametrize("card", PACK)
def test_policy_games_with_the_card_replay_identically(card):
    commands, first, events = _replay_run(card, 1)
    assert len(commands) > 30
    used = RollModified if card in ROLL_ITEMS else PileObserved
    assert any(isinstance(e, used) for e in events)
    _, second, _ = _replay_run(card, 1, list(commands))
    assert second == first
