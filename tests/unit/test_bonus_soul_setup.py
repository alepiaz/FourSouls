"""Integration checks; run against the full engine, not the isolated zone fixture."""

import pytest

from foursouls.cards.bonus_souls import (
    SOUL_OF_GLUTTONY,
    SOUL_OF_GREED,
    SOUL_OF_GUPPY,
)
from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import MONSTRO
from foursouls.cards.validation import InvalidCardDefinition
from foursouls.engine.conservation import CardConservationError, physical_locations
from foursouls.engine.events import (
    GameSetupCompleted,
    GameWon,
    SoulGranted,
    TurnStarted,
)
from foursouls.engine.rng import RNG
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game


def _state():
    return GameState.from_players(
        [PlayerState(player_id=PlayerId(seat), max_hp=2, hp=2) for seat in ("P1", "P2")]
    )


def _supply():
    return [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]


def _setup(cards=(), *, rng=None, loot_cards=(), check_conservation=True):
    return setup_game(
        _state(),
        loot_cards=loot_cards,
        treasure_cards=[],
        monster_cards=[],
        rng=rng if rng is not None else RNG(42),
        check_conservation=check_conservation,
        bonus_soul_cards=cards,
    )


def test_active_bonus_souls_are_public_outside_decks_and_conserved():
    cards = _supply()
    game = _setup(cards)
    assert game.zones is not None
    assert set(game.zones.bonus_souls.active) == set(cards)
    assert all(card.instance_id not in game.zones.origins for card in cards)
    assert {ref for _, ref in physical_locations(game)} == set(cards)
    for seat in (PlayerId("P1"), PlayerId("P2")):
        view = game.observe(seat)
        assert {card.ref for card in view.bonus_souls} == set(cards)
        assert view.retired_bonus_soul_count == 0
        assert not game.state.get_player(seat).souls
    game.assert_card_conservation()


def test_disabled_mode_consumes_no_bonus_soul_rng():
    rng = RNG(42)
    game = _setup(rng=rng)
    assert game.zones is not None
    assert game.zones.bonus_souls.active == ()
    assert rng.randint(0, 100000) == RNG(42).randint(0, 100000)
    game.assert_card_conservation()


def test_wrong_deck_rejected_before_setup():
    with pytest.raises(InvalidCardDefinition, match="bonus_soul"):
        _setup(loot_cards=[_supply()[0]])


def test_bonus_instance_collision_rejected_even_without_boundary_checks():
    cards = _supply()
    with pytest.raises(CardConservationError, match="duplicate input instance"):
        _setup(
            cards,
            loot_cards=[CardRef(cards[0].instance_id, LOOT_COIN)],
            check_conservation=False,
        )


def test_initial_eligible_player_claims_before_start_turn():
    state = _state()
    player = state.get_player(PlayerId("P1"))
    player.cents = 25
    game = setup_game(
        state,
        loot_cards=[],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=_supply(),
    )
    assert player.souls == [_supply()[0]]
    game.assert_card_conservation()


def test_contested_initial_claim_rejected_before_dealing():
    state = _state()
    for player in state.players.values():
        player.cents = 25
    rng = RNG(42)
    with pytest.raises(ValueError, match="Contested bonus soul"):
        setup_game(
            state,
            loot_cards=[CardRef(InstanceId("coin"), LOOT_COIN)],
            treasure_cards=[],
            monster_cards=[],
            rng=rng,
            bonus_soul_cards=_supply(),
        )
    assert all(not p.hand and not p.souls for p in state.players.values())
    assert rng.randint(0, 100000) == RNG(42).randint(0, 100000)


@pytest.mark.parametrize(
    "first_count,second_count,winner", [(7, 10, "P2"), (6, 10, "P2"), (7, 7, "P1")]
)
def test_initial_qualification_precedes_sequential_deal(
    first_count, second_count, winner
):
    state = _state()
    for seat, count in zip(state.turn_order, (first_count, second_count), strict=True):
        player = state.get_player(seat)
        player.hand.extend(
            CardRef(InstanceId(f"{seat}-hand-{i}"), LOOT_COIN) for i in range(count)
        )
    supply = _supply()
    game = setup_game(
        state,
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(6)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        bonus_soul_cards=supply,
        check_conservation=True,
    )
    grants = [event for event in game.log.events if isinstance(event, SoulGranted)]
    assert [(event.player_id, event.card_ref) for event in grants] == [
        (PlayerId(winner), supply[1])
    ]
    game.assert_card_conservation()


@pytest.mark.parametrize("tie", [False, True])
def test_setup_victory_does_not_open_first_turn(tie):
    state = _state()
    p1, p2 = (state.get_player(seat) for seat in state.turn_order)
    p1.cents = 25
    if tie:
        p2.hand.extend(CardRef(InstanceId(f"hand-{i}"), LOOT_COIN) for i in range(10))
    winners = [p1, p2] if tie else [p1]
    for player in winners:
        player.souls.extend(
            CardRef(InstanceId(f"{player.player_id}-soul-{i}"), MONSTRO)
            for i in range(3)
        )
    game = setup_game(
        state,
        loot_cards=[],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=_supply(),
    )
    events = game.log.events
    assert any(isinstance(event, GameSetupCompleted) for event in events)
    assert [event.player_id for event in events if isinstance(event, GameWon)] == [
        player.player_id for player in winners
    ]
    assert not any(isinstance(event, TurnStarted) for event in events)
    assert game.game_over and not game.start_loot_pending
    assert game.setup_completion is None
    assert not game.get_legal_actions()
    game.assert_card_conservation()
