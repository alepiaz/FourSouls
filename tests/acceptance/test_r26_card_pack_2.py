"""R26 card pack 2, first part: Eve, The Curse and Sleight of Hand.

Printed card text (Base Game V2, official card pages):
- The Curse (Eternal): "At the start of your turn, put the top card of a deck into
  discard." and "[Tap] Put the top card of any discard on top of its deck."
- Sleight of Hand (Eternal): "[Tap] Look at the top 5 cards of a deck. Put them
  back in any order."
- Eve (HP 2, ATK 1): "[Tap] Play an additional loot card this turn." She starts
  with The Curse.

Declared interpretations (extended rulebook, https://foursouls.com/rules/
extended-rulebook/): the deck or the discard is a target named before the first
period, so it is chosen, publicly, when the ability is put on the stack. Its top
card is the one on top when the ability resolves. An empty discard cannot be
chosen. A deck that gives its last card is made again at once from its discard,
which already holds that card. A deck with fewer than five cards shows the cards
it has.
"""

import random
from collections import Counter

import pytest

from agents.scoring_bot import scoring_policy
from foursouls.cards.characters import CAIN, EVE, ISAAC, get_character_def
from foursouls.cards.loot import BUTTER_BEAN, DIME, LOOT_COIN, NICKEL, TWO_CENTS
from foursouls.cards.monsters import CLOTTY, FLY
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import (
    DRY_BABY,
    SLEIGHT_OF_HAND,
    THE_CURSE,
    TREASURE_REGISTRY,
)
from foursouls.cli.render import render_board, render_events
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import (
    CardDrawn,
    EffectFizzled,
    PileObserved,
    PileTopMoved,
    StackItemCancelled,
)
from foursouls.engine.rng import RNG
from foursouls.gui.scene import draw
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    ChooseTarget,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.target import PileTarget, PlayerTarget, StackItemTarget
from foursouls.profiles import BASE_GAME_V2_TRIAL, MIXED_EDITION_DEMO_3C, build_game
from foursouls.rulesets.common.setup import setup_game

A, B = PlayerId("A"), PlayerId("B")
DECKS = ("loot", "treasure", "monster")
FILL = {"loot": LOOT_COIN, "treasure": DRY_BABY, "monster": FLY}
each_deck = pytest.mark.parametrize("deck", DECKS)


# ── Table ───────────────────────────────────────────────────────────────────


def table(
    seats=(EVE, ISAAC),
    *,
    size=8,
    sizes=None,
    discards=None,
    own=(),
    other=(),
    secret=None,
):
    """Start A's first turn, before anything is chosen, with unshuffled decks.

    A deck has ``size`` cards, or its own number in ``sizes``: "loot-0" is on top.
    ``discards`` gives the number of cards of a discard, with "loot-x0" on top.
    ``own`` and ``other`` are the hands of A and B. ``secret`` replaces the cards of
    the loot deck.
    """
    sizes = {**dict.fromkeys(DECKS, size), **(sizes or {})}
    discards = {**dict.fromkeys(DECKS, 0), **(discards or {})}

    def pile(kind, name, count):
        card = secret if secret and kind == "loot" else FILL[kind]
        return [
            CardRef(InstanceId(f"{kind}-{name}{n}"), card)
            for n in reversed(range(count))
        ]

    players = []
    for player_id, seat in zip((A, B), seats, strict=True):
        player = PlayerState(player_id, 5, 5)
        player.character = ItemInPlay(
            CardRef(InstanceId(f"seat-{player_id}"), seat), eternal=True
        )
        players.append(player)
    for player, name, held in zip(players, ("own", "hand"), (own, other), strict=True):
        player.hand.extend(
            CardRef(InstanceId(f"{name}-{n}"), card) for n, card in enumerate(held)
        )
    slots = {
        "loot": [],
        "treasure": [CardRef(InstanceId("shop"), DRY_BABY)],
        "monster": [CardRef(InstanceId("slot"), CLOTTY)],
    }
    game = setup_game(
        GameState.from_players(players),
        **{
            f"{kind}_cards": [
                *pile(kind, "x", discards[kind]),
                *pile(kind, "", sizes[kind]),
                *slots[kind],
            ]
            for kind in DECKS
        },
        rng=RNG(seed=0),
        starting_hand_size=0,
        shop_size=1,
        monster_slot_count=1,
        check_conservation=True,
    )
    for kind, count in discards.items():
        cards, discard = game.zones.piles(kind)
        discard.cards.extend(cards.cards[:count])
        del cards.cards[:count]
    # Each other character can respond, as if it had already had a turn.
    for player in players[1:]:
        player.character.untap()
    return game


@pytest.fixture(autouse=True)
def ordered_decks(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)


def top_down(game, kind, pile="deck"):
    """List the cards of a pile from its top, without the name of the deck."""
    cards = game.zones.pile_cards(kind, pile)
    return [str(c.instance_id).removeprefix(f"{kind}-") for c in reversed(cards)]


def piles(game):
    return {(d, p): top_down(game, d, p) for d in DECKS for p in ("deck", "discard")}


def step(game, command, actor=None):
    return list(game.step(command, actor=actor or game.acting_seat).events)


def offered(game, kind, actor=None):
    legal = game.legal_commands(actor=actor or game.acting_seat)
    return [command for command in legal if isinstance(command, kind)]


def choose_deck(game, deck, actor=A):
    """Answer the start-of-turn choice of The Curse."""
    decision = game.pending_decision
    command = ChooseTarget(decision.decision_id, PileTarget(deck, "deck"))
    assert command in offered(game, ChooseTarget, actor)
    return step(game, command, actor)


def settle(game, size=0, answer=lambda options: options[0]):
    """Pass, and answer what the game asks, until ``size`` entries are left."""
    events = []
    for _ in range(40):
        if game.pending_decision is not None:
            events += step(game, answer(game.legal_commands()))
        elif len(game.stack) > size:
            events += step(game, PassPriority())
        else:
            return events
    raise AssertionError("the stack did not get smaller")


def until_action(game, deck="monster"):
    """Choose ``deck`` for The Curse and go to the action phase."""
    for _ in range(20):
        if game.pending_decision is not None:
            choose_deck(game, deck, game.acting_seat)
        elif game.state.phase is Phase.ACTION:
            return game
        else:
            step(game, PassPriority())
    raise AssertionError("did not reach the action phase")


def item_of(game, player):
    (item,) = game.state.get_player(player).items
    return item


def curse_tap(game, deck, player=A):
    return ActivateItem(
        item_of(game, player).card_ref.instance_id,
        PileTarget(deck, "discard"),
        ability_id="the_curse_return",
    )


def sleight_tap(game, deck, player=A):
    return ActivateItem(
        item_of(game, player).card_ref.instance_id,
        ability_id=f"sleight_of_hand_{deck}",
    )


def everything(game):
    return _digest(_summary(game)), game.rng.get_state(), tuple(game.log.events)


def refused(game, command, actor):
    before = everything(game)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert everything(game) == before


def let_b_play(game, card, target=None):
    """A passes, B taps its character for a loot play, and B plays ``card``."""
    size = len(game.stack)
    step(game, PassPriority(), A)
    step(game, ActivateCharacterAbility(), B)
    settle(game, size)
    step(game, PassPriority(), A)
    ref = next(c for c in game.state.get_player(B).hand if c.card_id == card)
    return step(game, PlayLoot(ref, target), B)


# ── Data of the edition ─────────────────────────────────────────────────────


def test_eve_has_her_printed_stats_and_starts_with_the_curse():
    printed = get_character_def(EVE)
    assert (printed.base_hp, printed.attack) == (2, 1)
    game = table()
    item = item_of(game, A)
    assert item.card_ref.card_id == THE_CURSE and item.eternal
    view = game.observe(B).players[0]
    assert (view.character.name, view.items[0].name) == ("Eve", "The Curse")


@pytest.mark.parametrize(
    ("card", "title"), [(THE_CURSE, "The Curse"), (SLEIGHT_OF_HAND, "Sleight Of Hand")]
)
def test_the_items_are_eternal_and_have_their_official_title(card, title):
    assert TREASURE_REGISTRY[card].name == title == pretty_name(card)
    assert TREASURE_REGISTRY[card].eternal


# ── The Curse: the start of the turn ────────────────────────────────────────


@each_deck
def test_the_curse_discards_the_top_card_of_the_chosen_deck_before_the_draw(deck):
    game = table(discards={deck: 1})
    before = piles(game)
    decision = game.pending_decision
    assert game.state.phase is Phase.START and decision.owner_id == A
    assert decision.candidates == tuple(PileTarget(d, "deck") for d in DECKS)
    assert game.observe(A).decision.prompt == (
        "The Curse: choose a deck to put its top card into discard"
    )
    choose_deck(game, deck)
    assert piles(game) == before  # nothing moves until the ability resolves
    events = settle(game)
    (moved,) = [e for e in events if isinstance(e, PileTopMoved)]
    assert str(moved.card_ref.instance_id) == f"{deck}-0"
    assert not [e for e in events if isinstance(e, CardDrawn)]
    after = {**before}
    after[deck, "deck"] = before[deck, "deck"][1:]
    after[deck, "discard"] = ["0", "x0"]
    assert piles(game) == after
    until_action(game)
    # The loot step comes later, so it takes the new top card.
    drawn = [str(c.instance_id) for c in game.state.get_player(A).hand]
    assert drawn == ["loot-1" if deck == "loot" else "loot-0"]


def test_the_curse_works_once_on_each_turn_of_its_player_only():
    game = table()
    moved = Counter()
    for _ in range(200):
        if game.state.turn_number > 4:
            break
        if game.pending_decision is not None:
            assert game.state.active_player_id == game.acting_seat == A
        legal = offered(game, EndTurn) or game.legal_commands()
        turn = game.state.turn_number
        events = step(game, legal[0])
        moved[turn] += sum(isinstance(e, PileTopMoved) for e in events)
    assert [moved[turn] for turn in range(1, 5)] == [1, 0, 1, 0]


def test_the_curse_must_choose_a_deck_and_only_its_player_can():
    game = table(sizes={"treasure": 0})
    decision = game.pending_decision
    # A deck without cards, also in its discard, has nothing to give.
    assert decision.candidates == (
        PileTarget("loot", "deck"),
        PileTarget("monster", "deck"),
    )
    loot = ChooseTarget(decision.decision_id, PileTarget("loot", "deck"))
    refused(game, loot, B)
    refused(game, DeclineDecision(decision.decision_id), A)
    for wrong in (
        PileTarget("treasure", "deck"),
        PileTarget("loot", "discard"),
        PlayerTarget(A),
    ):
        refused(game, ChooseTarget(decision.decision_id, wrong), A)
    refused(game, ChooseTarget(decision.decision_id + 1, loot.target), A)
    step(game, loot, A)
    refused(game, loot, A)


def test_a_response_can_change_the_card_that_the_curse_discards():
    game = table((EVE, CAIN))
    choose_deck(game, "loot")
    step(game, PassPriority(), A)
    step(game, sleight_tap(game, "loot", B), B)
    settle(game, 1, lambda options: options[-1])  # turn the five cards over
    assert top_down(game, "loot") == ["4", "3", "2", "1", "0", "5", "6", "7"]
    settle(game)
    assert top_down(game, "loot", "discard") == ["4"]


def test_butter_bean_cannot_cancel_the_start_of_the_turn():
    game = table(other=[BUTTER_BEAN])
    choose_deck(game, "loot")
    size = len(game.stack)
    step(game, PassPriority(), A)
    step(game, ActivateCharacterAbility(), B)
    settle(game, size)
    step(game, PassPriority(), A)
    assert offered(game, PassPriority, B) and not offered(game, PlayLoot, B)


@each_deck
def test_a_deck_that_gives_its_last_card_is_made_again_with_it(deck):
    game = table(sizes={deck: 1}, discards={deck: 2})
    choose_deck(game, deck)
    settle(game)
    assert sorted(top_down(game, deck)) == ["0", "x0", "x1"]
    assert top_down(game, deck, "discard") == []


@each_deck
def test_the_curse_can_choose_an_empty_deck_that_has_a_discard(deck):
    game = table(sizes={deck: 0}, discards={deck: 3})
    choose_deck(game, deck)
    settle(game)
    assert top_down(game, deck) == ["x1", "x2"]
    assert top_down(game, deck, "discard") == ["x0"]


# ── The Curse: the tap ──────────────────────────────────────────────────────


@each_deck
def test_the_curse_returns_the_top_card_of_the_chosen_discard(deck):
    game = until_action(table(discards={deck: 2}))
    before, item = piles(game), item_of(game, A)
    command = curse_tap(game, deck)
    assert command in offered(game, ActivateItem)
    step(game, command)
    assert item.is_tapped and piles(game) == before
    refused(game, command, A)  # a tapped item cannot pay again
    events = settle(game)
    top, *rest = before[deck, "discard"]
    (moved,) = [e for e in events if isinstance(e, PileTopMoved)]
    assert (moved.deck, moved.pile) == (deck, "discard")
    after = {**before}
    after[deck, "deck"] = [top, *before[deck, "deck"]]
    after[deck, "discard"] = rest
    assert piles(game) == after


def test_the_curse_cannot_choose_an_empty_discard_and_only_its_player_can_use_it():
    game = until_action(table(discards={"loot": 1}), deck="monster")
    choices = [c.target for c in offered(game, ActivateItem)]
    assert choices == [PileTarget("loot", "discard"), PileTarget("monster", "discard")]
    refused(game, curse_tap(game, "treasure"), A)
    refused(game, curse_tap(game, "loot"), B)
    for wrong in (None, PileTarget("loot", "deck"), PlayerTarget(A)):
        item = item_of(game, A).card_ref.instance_id
        refused(game, ActivateItem(item, wrong, ability_id="the_curse_return"), A)


def test_a_loot_card_played_in_response_is_the_one_that_returns():
    game = until_action(table(discards={"loot": 1}, other=[NICKEL]))
    step(game, curse_tap(game, "loot"))
    let_b_play(game, NICKEL)
    settle(game, 1)
    assert game.state.get_player(B).cents == 5
    settle(game)
    assert game.zones.loot_deck.peek().card_id == NICKEL
    assert top_down(game, "loot", "discard") == ["x0"]


def test_a_cancelled_curse_stays_tapped_and_moves_nothing():
    game = until_action(table(discards={"treasure": 1}, other=[BUTTER_BEAN]))
    before = piles(game)
    step(game, curse_tap(game, "treasure"))
    entry = game.stack.top().stack_id
    let_b_play(game, BUTTER_BEAN, StackItemTarget(entry))
    events = settle(game)
    assert [e.stack_id for e in events if isinstance(e, StackItemCancelled)] == [entry]
    assert item_of(game, A).is_tapped
    assert not [e for e in events if isinstance(e, PileTopMoved)]
    before["loot", "discard"] = ["hand-0"]  # only the bean has moved
    assert piles(game) == before


def test_the_second_curse_on_a_discard_with_one_card_does_nothing():
    game = until_action(table((EVE, EVE), discards={"treasure": 1}))
    step(game, curse_tap(game, "treasure"))
    step(game, PassPriority(), A)
    step(game, curse_tap(game, "treasure", B), B)
    events = settle(game)
    assert sum(isinstance(e, PileTopMoved) for e in events) == 1
    assert sum(isinstance(e, EffectFizzled) for e in events) == 1
    assert top_down(game, "treasure")[:2] == ["x0", "0"]


@pytest.mark.parametrize(("seat", "tap"), [(EVE, "curse"), (CAIN, "sleight")])
def test_an_item_recharges_at_the_start_of_the_turn_of_its_player(seat, tap):
    game = until_action(table((seat, ISAAC), discards={"loot": 1}))
    step(game, {"curse": curse_tap, "sleight": sleight_tap}[tap](game, "loot"))
    settle(game)
    tapped = {}
    for _ in range(80):
        if game.state.turn_number == 3:
            break
        tapped[game.state.turn_number] = item_of(game, A).is_tapped
        step(game, (offered(game, EndTurn) or game.legal_commands())[0])
    assert tapped == {1: True, 2: True}
    assert not item_of(game, A).is_tapped


def test_each_pile_has_its_own_label_and_place():
    game = table(discards={"loot": 1, "treasure": 1})
    for pile in ("deck", "discard"):
        view = game.observe(A)
        moves = [n for n, a in enumerate(view.actions) if _names_a_pile(a.command)]
        labels = [f"{deck} {pile}" for deck in ("loot", "treasure", "monster")]
        assert [view.actions[n].target_label for n in moves] == labels
        assert len({view.actions[n].key for n in moves}) == 3
        offers = [o for o in draw(view, 1).offers if o.number in moves]
        assert [o.to or o.at for o in offers] == [
            "pile:loot",
            "pile:treasure",
            "pile:monster",
        ]
        until_action(game)


def _names_a_pile(command):
    return isinstance(getattr(command, "target", None), PileTarget)


def test_everyone_sees_the_chosen_pile_and_the_card_that_moves():
    game = table(secret=DIME)
    choose_deck(game, "loot")
    for seat in (A, B):
        (entry,) = game.observe(seat).stack
        assert entry.targets == (PileTarget("loot", "deck"),)
    assert "→ loot deck" in render_board(game.observe(B))
    assert "A Dime!!" not in render_board(game.observe(B))
    events = settle(game)
    for seat in (A, B):
        shown = render_events(game.observe(seat, events=events).events)
        assert "The top card of the loot deck goes into discard: A Dime!!" in shown
    until_action(game)
    step(game, curse_tap(game, "loot"))
    assert "→ loot discard" in render_board(game.observe(B))
    shown = render_events(game.observe(B, events=settle(game)).events)
    assert "A Dime!! goes from the loot discard on top of its deck" in shown


# ── Sleight of Hand ─────────────────────────────────────────────────────────


@each_deck
def test_sleight_of_hand_puts_the_top_five_of_one_deck_in_any_order(deck):
    game = until_action(table((CAIN, ISAAC), size=9))
    before, item = piles(game), item_of(game, A)
    top = before[deck, "deck"]
    command = sleight_tap(game, deck)
    assert command in offered(game, ActivateItem)
    step(game, command)
    assert item.is_tapped and piles(game) == before
    refused(game, command, A)
    settle_to_choice(game)
    seen = [e for e in game.log.events if isinstance(e, PileObserved)]
    assert [str(c.instance_id) for c in seen[0].cards] == [
        f"{deck}-{name}" for name in top[:5]
    ]
    # Answer 2, 0, 3, 1: the last card needs no choice.
    for wanted in (top[2], top[0], top[3], top[1]):
        choice = next(
            c
            for c in offered(game, ChooseTarget)
            if str(c.target.card_ref.instance_id) == f"{deck}-{wanted}"
        )
        step(game, choice)
    assert game.pending_decision is None
    after = [top[2], top[0], top[3], top[1], top[4], *top[5:]]
    assert piles(game) == {**before, (deck, "deck"): after}


def settle_to_choice(game):
    for _ in range(40):
        if game.pending_decision is not None:
            return
        step(game, PassPriority())
    raise AssertionError("nothing was asked")


@pytest.mark.parametrize("size", [0, 1, 3])
def test_sleight_of_hand_uses_the_cards_that_a_short_deck_has(size):
    game = until_action(table((CAIN, ISAAC), sizes={"treasure": size}))
    step(game, sleight_tap(game, "treasure"))
    settle(game, answer=lambda options: options[-1])
    assert top_down(game, "treasure") == [str(n) for n in reversed(range(size))]


def test_sleight_of_hand_must_finish_the_order_and_only_its_player_can():
    game = until_action(table((CAIN, ISAAC)))
    refused(game, sleight_tap(game, "loot"), B)
    item = item_of(game, A).card_ref.instance_id
    refused(game, ActivateItem(item), A)
    refused(
        game, ActivateItem(item, PlayerTarget(B), ability_id="sleight_of_hand_loot"), A
    )
    step(game, sleight_tap(game, "loot"))
    settle_to_choice(game)
    choice = offered(game, ChooseTarget)[0]
    refused(game, choice, B)
    refused(game, DeclineDecision(choice.decision_id), A)
    step(game, choice)
    refused(game, choice, A)  # the same card cannot be placed twice


def test_a_response_changes_the_five_cards():
    # Eve puts a discarded card on top before Cain looks.
    game = until_action(table((CAIN, EVE), discards={"loot": 1}))
    before = top_down(game, "loot")
    step(game, sleight_tap(game, "loot"))
    step(game, PassPriority(), A)
    step(game, curse_tap(game, "loot", B), B)
    settle(game, 1)
    settle(game, answer=lambda options: options[-1])
    assert top_down(game, "loot") == [*reversed(["x0", *before[:4]]), *before[4:]]


def test_a_cancelled_sleight_of_hand_shows_nothing_and_stays_tapped():
    game = until_action(table((CAIN, ISAAC), other=[BUTTER_BEAN]))
    before = top_down(game, "loot")
    step(game, sleight_tap(game, "loot"))
    let_b_play(game, BUTTER_BEAN, StackItemTarget(game.stack.items()[0].stack_id))
    events = settle(game)
    assert [e for e in events if isinstance(e, StackItemCancelled)]
    assert not [e for e in events if isinstance(e, PileObserved)]
    assert item_of(game, A).is_tapped and top_down(game, "loot") == before


def test_nobody_else_learns_the_cards_or_their_order():
    """Two games differ only in the loot deck and in the order that Cain gives it."""
    screens = []
    for secret, answer in ((TWO_CENTS, 0), (DIME, -1)):
        game = until_action(table((CAIN, ISAAC), secret=secret))
        game.log.events.clear()
        step(game, sleight_tap(game, "loot"))
        seen, mine = [], []
        while game.pending_decision is not None or not game.stack.empty():
            events = step(
                game, game.legal_commands()[answer if game.pending_decision else 0]
            )
            view = game.observe(B, events=events)
            assert view.decision is None
            seen.append((view, render_events(view.events)))
            mine.append(render_events(game.observe(A, events=events).events))
        name = pretty_name(secret)
        assert any(name in text for text in mine)
        assert name not in repr(seen)
        screens.append(seen)
    assert screens[0] == screens[1]
    assert len(screens[0]) >= 5


# ── Eve ─────────────────────────────────────────────────────────────────────


def loot_plays(game, player):
    flags = game.state.turn_flags
    return flags.extra_loot_plays.get(str(player), 0)


def test_eve_taps_for_one_more_loot_card_on_any_turn():
    game = until_action(table((ISAAC, EVE), other=[DIME, NICKEL]))
    refused(game, ActivateCharacterAbility(), B)  # A has priority
    step(game, EndTurn(), A)
    let_b_play(game, DIME)
    settle(game)
    assert game.state.get_player(B).cents == 10
    assert loot_plays(game, B) == 0 and not offered(game, PlayLoot, B)
    assert game.state.get_player(B).character.is_tapped
    refused(game, ActivateCharacterAbility(), B)


def test_nothing_can_cancel_the_ability_of_eve():
    game = until_action(table((EVE, ISAAC), other=[BUTTER_BEAN]))
    step(game, ActivateCharacterAbility(), A)
    step(game, PassPriority(), A)
    step(game, ActivateCharacterAbility(), B)
    settle(game, 1)
    step(game, PassPriority(), A)
    assert offered(game, PassPriority, B) and not offered(game, PlayLoot, B)


# ── Whole games ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("seed", range(3))
def test_random_games_with_the_pack_replay_exactly(monkeypatch, seed):
    monkeypatch.undo()  # real shuffles

    def new_game():
        return build_game(
            MIXED_EDITION_DEMO_3C, "ABCD", seed=seed, check_conservation=True
        )

    choices, played, game = random.Random(seed), [], new_game()
    used = set()
    for _ in range(900):
        if game.game_over:
            break
        actor = game.acting_seat
        command = choices.choice(game.legal_commands(actor=actor))
        if isinstance(command, ActivateItem):
            used.add(command.ability_id)
        game.step(command, actor=actor)
        played.append((actor, command, everything(game)[:2]))
    assert "the_curse_return" in used
    assert any(str(name).startswith("sleight_of_hand") for name in used)
    again = new_game()
    for actor, command, state in played:
        again.step(command, actor=actor)
        assert everything(again)[:2] == state
    assert again.log.events == game.log.events


@pytest.mark.parametrize("seed", range(3))
def test_eve_plays_whole_games_of_the_trial_deck(monkeypatch, seed):
    monkeypatch.undo()
    ends = []
    for _ in range(2):
        game = build_game(
            BASE_GAME_V2_TRIAL,
            ("A", "B"),
            seed=seed,
            characters=(EVE, ISAAC),
            check_conservation=True,
        )
        policies = {A: scoring_policy(RNG(1)), B: scoring_policy(RNG(2))}
        moved = 0
        for _ in range(4_000):
            if game.game_over:
                break
            seat = game.acting_seat
            events = step(game, policies[seat](game.observe(seat)), seat)
            moved += sum(isinstance(e, PileTopMoved) for e in events)
        assert game.game_over and moved > 5
        ends.append(everything(game))
    assert ends[0] == ends[1]
