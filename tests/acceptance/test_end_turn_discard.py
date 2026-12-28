"""End of turn: the active player chooses each loot card over the hand limit."""

import pytest

from agents.registry import POLICIES
from agents.scoring_bot import scoring_policy
from foursouls import saves
from foursouls.batch import BatchConfig, play
from foursouls.cards.loot import (
    BOMB_BANG,
    BUTTER_BEAN,
    DIME,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
    NICKEL,
)
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_events
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import CardDiscarded, TurnEnded
from foursouls.engine.rng import RNG
from foursouls.gui.scene import draw
from foursouls.model.commands import (
    ChooseTarget,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import HandCardTarget, PlayerTarget
from foursouls.profiles import MIXED_EDITION_DEMO, build_game
from foursouls.rulesets.common.setup import setup_game
from foursouls.scenario import as_scenario, replay
from tests.roll_support import pass_cycle, pass_death, reach_action

A, B = PlayerId("A"), PlayerId("B")
FLY = CardId("ATTACK_FLY")


def ref(name, card):
    return CardRef(InstanceId(name), card)


def world(*hand, rival_hand=(LOOT_COIN,) * 12):
    """Reach A's action phase with ``hand``. B is over the limit all the time."""
    a, b = PlayerState(A, 2, 2), PlayerState(B, 2, 2)
    a.hand.extend(ref(f"a-hand-{n}", card) for n, card in enumerate(hand))
    b.hand.extend(ref(f"b-hand-{n}", card) for n, card in enumerate(rival_hand))
    game = setup_game(
        GameState.from_players([a, b]),
        loot_cards=[ref(f"loot-{n}", BUTTER_BEAN) for n in range(8)],
        treasure_cards=[],
        monster_cards=[ref(f"monster-{n}", FLY) for n in range(3)],
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    # The card drawn at the start of the turn is not part of the case.
    game.zones.loot_deck.put_on_top(a.hand.pop())
    return game


def end_turn(game):
    """Declare the end of the turn and pass through both response windows."""
    game.step(EndTurn(), actor=A)
    pass_cycle(game)
    return pass_cycle(game).events


def hand(game, seat=A):
    return list(game.state.get_player(seat).hand)


def discard(game, card, *, actor=A, owner=A, decision_id=None):
    if decision_id is None:
        decision_id = game.pending_decision.decision_id
    command = ChooseTarget(decision_id, HandCardTarget(owner, card))
    return game.step(command, actor=actor).events


def rejected(game, step):
    before = _digest(_summary(game)), game.rng.get_state()
    with pytest.raises(ValueError):
        step()
    assert (_digest(_summary(game)), game.rng.get_state()) == before


# ── The choice ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("position", [0, 4, 10])
def test_player_chooses_the_one_excess_card(position):
    game = world(*[LOOT_COIN] * 11)
    cards = hand(game)
    events = end_turn(game)
    assert not any(isinstance(e, (CardDiscarded, TurnEnded)) for e in events)
    assert game.pending_decision.kind is DecisionKind.HAND_LIMIT
    assert game.state.phase is Phase.END

    events = discard(game, cards[position])
    chosen = cards.pop(position)
    assert hand(game) == cards
    assert game.zones.loot_discard.cards == [chosen]
    kinds = [type(e) for e in events]
    assert kinds.index(CardDiscarded) < kinds.index(TurnEnded)
    assert game.state.active_player_id == B
    game.assert_card_conservation()


def test_player_chooses_every_excess_card_in_turn():
    game = world(*[LOOT_COIN] * 13)
    cards = hand(game)
    end_turn(game)
    for to_go, card in ((3, cards[12]), (2, cards[0]), (1, cards[5])):
        assert game.state.active_player_id == A
        view = game.observe(A).decision
        assert (view.options, view.optional) == (10 + to_go, False)
        assert view.prompt == (
            f"End of turn, hand limit 10: choose a loot card to discard ({to_go} to go)"
        )
        discard(game, card)
    assert game.pending_decision is None
    assert game.state.active_player_id == B
    assert hand(game) == [c for n, c in enumerate(cards) if n not in (0, 5, 12)]
    assert game.zones.loot_discard.cards == [cards[12], cards[0], cards[5]]


@pytest.mark.parametrize("size", [0, 10])
def test_hand_within_the_limit_is_kept(size):
    game = world(*[LOOT_COIN] * size)
    cards = hand(game)
    events = end_turn(game)
    assert any(isinstance(e, TurnEnded) for e in events)
    assert hand(game) == cards
    # The limit is only for the active player. B still has twelve cards.
    assert len(hand(game, B)) == 12
    assert game.zones.loot_discard.cards == []


def test_limit_applies_after_the_responses():
    game = world(*[LOOT_COIN] * 11)
    game.step(EndTurn(), actor=A)
    game.step(PlayLoot(hand(game)[0]), actor=A)
    pass_cycle(game)
    pass_cycle(game)
    pass_cycle(game)
    assert game.state.active_player_id == B
    assert len(hand(game)) == 10


def test_healing_and_the_next_turn_wait_for_the_last_discard():
    game = world(*[LOOT_COIN] * 12)
    game.state.get_player(B).hp = 1
    end_turn(game)
    discard(game, hand(game)[0])
    assert game.state.get_player(B).hp == 1
    assert game.state.turn_number == 1
    discard(game, hand(game)[0])
    assert game.state.get_player(B).hp == 2
    assert game.state.turn_number == 2


def test_dead_player_pays_the_penalty_and_then_the_limit():
    game = world(GOLD_BOMB_BANG_BANG, *[LOOT_COIN] * 12)
    game.step(PlayLoot(hand(game)[0], PlayerTarget(A)), actor=A)
    pass_cycle(game)
    pass_cycle(game)
    pass_death(game)  # the bomb and one coin are gone, so eleven cards are left
    assert game.state.phase is Phase.END
    pass_cycle(game)
    assert game.pending_decision.kind is DecisionKind.HAND_LIMIT
    discard(game, hand(game)[-1])
    assert len(hand(game)) == 10
    assert game.state.active_player_id == B
    game.assert_card_conservation()


# ── Refused answers ─────────────────────────────────────────────────────────


def test_only_a_card_of_the_hand_answers_the_choice():
    game = world(*[LOOT_COIN] * 12)
    first, second, *_ = hand(game)
    end_turn(game)
    number = game.pending_decision.decision_id
    rejected(game, lambda: discard(game, second, actor=B))
    rejected(game, lambda: discard(game, second, actor=None))
    rejected(game, lambda: discard(game, hand(game, B)[0], owner=B))
    rejected(game, lambda: discard(game, hand(game, B)[0]))
    rejected(game, lambda: discard(game, ref("nowhere", DIME)))
    for command in (DeclineDecision(number), PassPriority(), PlayLoot(second)):
        rejected(game, lambda command=command: game.step(command, actor=A))
    discard(game, first)
    rejected(game, lambda: discard(game, first))
    rejected(game, lambda: discard(game, second, decision_id=number))
    discard(game, second)
    assert game.zones.loot_discard.cards == [first, second]


# ── What each seat sees ─────────────────────────────────────────────────────


def test_other_seats_see_the_discard_and_not_the_offer():
    game = world(NICKEL, *[LOOT_COIN] * 10)
    nickel, *kept = hand(game)
    end_turn(game)
    rival = game.observe(B)
    assert rival.acting == A
    assert rival.decision is None
    assert rival.actions == ()
    assert not any(str(c.instance_id) in repr(rival) for c in (nickel, *kept))
    assert game.legal_commands(actor=B) == []

    discard(game, nickel)
    rival = game.observe(B)
    assert "A discards A Nickel!" in render_events(rival.events)
    assert not any(str(c.instance_id) in repr(rival) for c in kept)


def test_menu_and_page_offer_every_card_of_the_hand():
    game = world(NICKEL, *[LOOT_COIN] * 10)
    end_turn(game)
    view = game.observe(A)
    (answer,) = build_menu(view)
    labels = [option.label for option in answer.children]
    assert len(labels) == 11
    assert any("Nickel" in label for label in labels)
    scene = draw(view, 1)
    assert scene.question == f"{view.decision.prompt}. Choose 1 of 11."
    assert [offer.at for offer in scene.offers] == [f"hand:{n}" for n in range(11)]


# ── Bots, replay and saved games ────────────────────────────────────────────


@pytest.mark.parametrize("name", POLICIES)
def test_every_bot_discards_down_to_the_limit(name):
    game = world(*[LOOT_COIN] * 13)
    end_turn(game)
    policy = POLICIES[name](RNG(1))
    for _ in range(3):
        game.step(policy(game.observe(A)), actor=A)
    assert len(hand(game)) == 10
    assert game.state.active_player_id == B


def test_scoring_bot_gives_up_its_cheapest_card():
    game = world(*[DIME] * 5, LOOT_COIN, *[BOMB_BANG] * 5)
    end_turn(game)
    game.step(scoring_policy(RNG(1))(game.observe(A)), actor=A)
    assert [c.card_id for c in game.zones.loot_discard.cards] == [LOOT_COIN]


def test_game_with_hand_limit_choices_replays():
    config = BatchConfig(master_seed=0, policies=("combat", "combat"))
    run = play(config, 2)
    assert replay(as_scenario(run, config.profile_id)) is None


def test_game_saved_during_the_choice_continues(tmp_path):
    setup = saves.Setup(MIXED_EDITION_DEMO.profile_id, 2, ("P1", "P2"))

    def table():
        return saves.Table(build_game(MIXED_EDITION_DEMO, seed=2), {}, setup)

    saved = table()
    combat = POLICIES["combat"](RNG(1))
    for _ in range(4000):
        decision = saved.game.pending_decision
        if decision is not None and decision.kind is DecisionKind.HAND_LIMIT:
            break
        seat = saved.game.acting_seat
        saved.play(seat, combat(saved.game.observe(seat)))
    path = tmp_path / "game.json"
    saves.write_save(saved, path)
    again = table()
    for _ in saves.replay(saves.read_save(path), again):
        pass
    assert again.game.pending_decision == decision
    for game in (saved.game, again.game):
        game.step(game.legal_commands()[3], actor=game.acting_seat)
    assert _digest(_summary(again.game)) == _digest(_summary(saved.game))
