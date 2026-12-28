"""R26 card pack 3, second part: The Emperor, The Hermit and The Moon.

Printed card text (Base Game V2, official card pages):
- IV. The Emperor: "Look at the top 5 cards of the monster deck. Put 1 on top and
  the rest on the bottom."
- IX. The Hermit: the same with the treasure deck.
- XVIII. The Moon: the same with the loot deck.

Declared interpretations. The extended rulebook, https://foursouls.com/rules/
extended-rulebook/, says that the order of a deck changes only when an ability says
so, and these texts do not say "in any order".
- The other cards keep the order that they had: the one that was nearest to the top
  stays above the others at the bottom.
- A deck with fewer than five cards shows the cards it has. With one card or none,
  the game asks nothing.
- To look at a card is not to draw, reveal or play it, so nothing else happens. An
  empty deck stays empty: the discard is not shuffled into it.
"""

import random

import pytest

from foursouls.cards.characters import CAIN, EVE, ISAAC
from foursouls.cards.loot import BUTTER_BEAN, DIME, TWO_CENTS
from foursouls.cards.names import pretty_name
from foursouls.cli.render import render_board, render_events
from foursouls.engine.events import PileObserved, StackItemCancelled
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonsterDeck,
    BuyTreasureDeck,
    ChooseTarget,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.refs import CardId
from foursouls.model.target import PileTarget, PlayerTarget, StackItemTarget
from foursouls.profiles import BASE_GAME_V2_TRIAL, build_game
from tests.acceptance.test_r26_card_pack_2 import (
    A,
    B,
    curse_tap,
    everything,
    let_b_play,
    offered,
    piles,
    refused,
    settle,
    settle_to_choice,
    step,
    table,
    top_down,
    until_action,
)
from tests.roll_support import choose_attack, choose_purchase

EMPEROR, HERMIT, MOON = map(
    CardId, ("IV_THE_EMPEROR", "IX_THE_HERMIT", "XVIII_THE_MOON")
)
CARDS = {EMPEROR: "monster", HERMIT: "treasure", MOON: "loot"}
each_card = pytest.mark.parametrize(("card", "deck"), CARDS.items())


@pytest.fixture(autouse=True)
def ordered_decks(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)


def start(card, seats=(CAIN, ISAAC), **options):
    """Go to A's action phase with ``card`` in A's hand."""
    return until_action(table(seats, own=[card], **options))


def play(game, card):
    (command,) = (c for c in offered(game, PlayLoot) if c.card_ref.card_id == card)
    return step(game, command)


def choose(game, deck, name):
    """Put on top the card that has this name."""
    (command,) = (
        c
        for c in offered(game, ChooseTarget)
        if str(c.target.card_ref.instance_id) == f"{deck}-{name}"
    )
    return step(game, command)


def looks(events):
    return [event for event in events if isinstance(event, PileObserved)]


# ── The cards ───────────────────────────────────────────────────────────────


@each_card
@pytest.mark.parametrize("pick", range(5))
def test_a_card_puts_one_of_the_top_five_on_top_and_the_rest_on_the_bottom(
    card, deck, pick
):
    game = start(card, size=9)
    before = piles(game)
    held = next(c for c in game.state.get_player(A).hand if c.card_id == card)
    play(game, card)
    assert held not in game.state.get_player(A).hand
    assert not offered(game, PlayLoot)  # the loot play of the turn is spent
    assert piles(game)[deck, "deck"] == before[deck, "deck"]
    settle_to_choice(game)
    (look,) = looks(game.log.events)
    top = before[deck, "deck"][:5]
    assert [str(c.instance_id) for c in look.cards] == [f"{deck}-{n}" for n in top]
    assert (look.deck, look.pile, look.viewer) == (deck, "deck", A)
    assert game.observe(A).decision.prompt == (
        f"{pretty_name(card)}: choose the card to put on top of the {deck} deck. "
        "The others go on the bottom, in the order they are in now"
    )
    events = [*choose(game, deck, top[pick]), *settle(game)]
    # No draw, no reveal, no second look: the card only goes to the discard.
    assert sorted(type(e).__name__ for e in events) == [
        "CardDiscarded",
        "DecisionCompleted",
        "StackItemResolved",
    ]
    after = piles(game)
    rest = [name for name in top if name != top[pick]]
    assert after.pop((deck, "deck")) == [top[pick], *before[deck, "deck"][5:], *rest]
    assert after.pop(("loot", "discard")) == ["own-0", *before["loot", "discard"]]
    assert after.items() <= before.items()


@each_card
def test_the_chosen_card_is_the_next_one_of_its_deck(card, deck):
    game = start(card)
    wanted = top_down(game, deck)[3]
    play(game, card)
    settle_to_choice(game)
    choose(game, deck, wanted)
    settle(game)
    if deck == "monster":
        choose_attack(game, AttackMonsterDeck())
        reached = [game.pending_deck_attack]
    elif deck == "treasure":
        game.state.get_player(A).cents = 10
        choose_purchase(game, BuyTreasureDeck())
        reached = [item.card_ref for item in game.state.get_player(A).items]
    else:
        step(game, EndTurn())
        for _ in range(9):
            if game.state.get_player(B).hand:
                break
            step(game, PassPriority())
        reached = game.state.get_player(B).hand
    assert f"{deck}-{wanted}" in [str(c.instance_id) for c in reached]


@each_card
@pytest.mark.parametrize("size", range(6))
def test_a_short_deck_shows_the_cards_that_it_has(card, deck, size):
    # A draws one loot card first. The last card of a deck makes it again at once.
    drawn = deck == "loot"
    old = 0 if drawn and not size else 2
    game = start(card, sizes={deck: size + drawn}, discards={deck: old})
    before = top_down(game, deck)
    discard = top_down(game, deck, "discard")
    assert len(before) == size
    play(game, card)
    if size > 1:
        settle_to_choice(game)
        (look,) = looks(game.log.events)
        assert len(offered(game, ChooseTarget)) == size
        choose(game, deck, before[-1])
        settle(game, answer=None)
    else:
        (look,) = looks(settle(game, answer=None))  # nothing is asked
    assert [str(c.instance_id) for c in look.cards] == [f"{deck}-{n}" for n in before]
    assert top_down(game, deck) == [*before[-1:], *before[:-1]]
    played = ["own-0"] if deck == "loot" else []
    assert top_down(game, deck, "discard") == [*played, *discard]


# ── Responses ───────────────────────────────────────────────────────────────


@each_card
def test_a_response_changes_the_five_cards(card, deck):
    # Eve puts a discarded card on top before Cain looks.
    game = start(card, (CAIN, EVE), discards={deck: 1})
    before = top_down(game, deck)
    play(game, card)
    step(game, PassPriority(), A)
    step(game, curse_tap(game, deck, B), B)
    settle(game, 1)
    settle_to_choice(game)
    choose(game, deck, before[0])
    settle(game)
    assert top_down(game, deck) == [before[0], *before[4:], "x0", *before[1:4]]


@each_card
def test_the_player_of_the_card_chooses_on_the_turn_of_another_player(card, deck):
    game = until_action(table((CAIN, ISAAC), other=[card]))
    before = top_down(game, deck)
    step(game, EndTurn(), A)
    let_b_play(game, card)
    settle_to_choice(game)
    assert game.state.active_player_id == A
    assert game.pending_decision.owner_id == B == looks(game.log.events)[0].viewer
    assert game.observe(A).decision is None
    refused(game, offered(game, ChooseTarget, B)[0], A)
    choose(game, deck, before[2])
    assert top_down(game, deck) == [
        before[2],
        *before[5:],
        *before[:2],
        *before[3:5],
    ]


@each_card
def test_a_cancelled_card_shows_nothing_and_moves_nothing(card, deck):
    game = start(card, other=[BUTTER_BEAN])
    before = top_down(game, deck)
    play(game, card)
    let_b_play(game, BUTTER_BEAN, StackItemTarget(game.stack.items()[0].stack_id))
    events = settle(game)
    assert [e for e in events if isinstance(e, StackItemCancelled)]
    assert not looks(events) and top_down(game, deck) == before
    assert "own-0" in top_down(game, "loot", "discard")


@each_card
def test_wrong_plays_and_choices_change_nothing(card, deck):
    game = start(card)
    ref = next(c for c in game.state.get_player(A).hand if c.card_id == card)
    refused(game, PlayLoot(ref), B)
    refused(game, PlayLoot(ref, PlayerTarget(B)), A)
    refused(game, PlayLoot(ref, PileTarget(deck, "deck")), A)
    play(game, card)
    refused(game, PlayLoot(ref), A)
    settle_to_choice(game)
    choices = offered(game, ChooseTarget)
    assert len(choices) == 5
    refused(game, choices[0], B)
    refused(game, DeclineDecision(choices[0].decision_id), A)
    refused(game, PassPriority(), A)
    sixth = choices[0].target.__class__(
        deck, "deck", 5, game.zones.pile_cards(deck, "deck")[-6]
    )
    refused(game, ChooseTarget(choices[0].decision_id, sixth), A)
    step(game, choices[0])
    refused(game, choices[1], A)  # one card only goes on top


# ── Private information ─────────────────────────────────────────────────────


@each_card
def test_nobody_else_learns_the_cards_or_the_choice(card, deck):
    """Two games differ only in the choice, and for The Moon also in its deck."""
    screens = []
    for secret, answer in ((TWO_CENTS, 0), (DIME, -1)):
        game = start(card, secret=secret if deck == "loot" else None)
        name = pretty_name(game.zones.pile_cards(deck, "deck")[-1].card_id)
        game.log.events.clear()
        play(game, card)
        seen, mine, order = [], [], top_down(game, deck)
        while game.pending_decision is not None or not game.stack.empty():
            events = step(
                game, game.legal_commands()[answer if game.pending_decision else 0]
            )
            view = game.observe(B, events=events)
            assert view.decision is None
            seen.append((view, render_events(view.events), render_board(view)))
            mine.append(render_events(game.observe(A, events=events).events))
        assert any(name in text for text in mine)
        assert top_down(game, deck)[0] == order[answer if answer == 0 else 4]
        told = " ".join(text for _, text, _ in seen)
        assert name not in told and f"A looks at 5 cards of the {deck} deck" in told
        assert f"{deck}-" not in told
        screens.append(seen)
    assert screens[0] == screens[1]


# ── Whole games ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("seed", range(3))
def test_random_games_with_the_three_cards_replay_exactly(monkeypatch, seed):
    monkeypatch.undo()  # real shuffles

    def new_game():
        return build_game(BASE_GAME_V2_TRIAL, "ABC", seed=seed, check_conservation=True)

    choices, played, game, used = random.Random(seed), [], new_game(), set()
    for _ in range(3_000):
        if game.game_over or used == set(CARDS):
            break
        actor = game.acting_seat
        legal = game.legal_commands(actor=actor)
        wanted = [
            c for c in legal if isinstance(c, PlayLoot) and c.card_ref.card_id in CARDS
        ]
        command = choices.choice(wanted or legal)
        used |= {c.card_ref.card_id for c in wanted if c == command}
        game.step(command, actor=actor)
        played.append((actor, command, everything(game)[:2]))
    assert used
    again = new_game()
    for actor, command, state in played:
        again.step(command, actor=actor)
        assert everything(again)[:2] == state
    assert again.log.events == game.log.events


def test_the_trial_deck_has_one_copy_of_each_card():
    copies = dict(BASE_GAME_V2_TRIAL.loot)
    assert [copies[card] for card in CARDS] == [1, 1, 1]
