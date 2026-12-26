from __future__ import annotations

import pytest

from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import CARRION_QUEEN, FLY, WE_NEED_TO_GO_DEEPER
from foursouls.cards.treasures import DRY_BABY
from foursouls.engine.deck_draw import DeckDraw
from foursouls.engine.events import CardDrawn, RewardDrawShortfall
from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    PassPriority,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    declare_attack,
    reach_action,
    roll_and_pass,
)


def _ref(name, card_id):
    return CardRef(InstanceId(name), card_id)


@pytest.mark.parametrize(
    ("deck_count", "discard_count", "requested", "shortfall", "remaining"),
    [
        (3, 2, 2, 0, 1),
        (0, 2, 1, 0, 1),
        (1, 2, 1, 0, 2),
        (1, 3, 3, 0, 1),
        (0, 0, 3, 3, 0),
        (1, 1, 3, 1, 0),
        (0, 2, 0, 0, 0),
    ],
)
def test_bounded_draw(deck_count, discard_count, requested, shortfall, remaining):
    cards = [_ref(f"coin-{i}", LOOT_COIN) for i in range(deck_count + discard_count)]
    initial = cards[:deck_count]
    discarded = cards[deck_count:]
    expected_recycle = discarded.copy()
    RNG(7).shuffle(expected_recycle)

    def run():
        source = DeckDraw(
            DeckZone(initial.copy()), DiscardZone(discarded.copy()), RNG(7)
        )
        result = source.draw(requested)
        assert result.shortfall == shortfall
        assert len(result.cards) == requested - shortfall
        assert result.cards[:deck_count] == tuple(reversed(initial))[:requested]
        if requested and requested >= deck_count:
            from_discard = max(0, len(result.cards) - deck_count)
            assert (
                result.cards[deck_count:]
                == tuple(reversed(expected_recycle))[:from_discard]
            )
            assert source.deck.cards == expected_recycle[:remaining]
        assert len(source.deck) == remaining
        assert source.discard.cards == (
            discarded if requested < deck_count or not requested else []
        )
        assert {*result.cards, *source.deck.cards, *source.discard.cards} == set(cards)
        return result, source.deck.cards

    assert run() == run()


def _game(*, treasures=(), monsters=()):
    player = PlayerState(PlayerId("A"), 5, 5, cents=20)
    game = setup_game(
        GameState.from_players([player]),
        loot_cards=[_ref("coin", LOOT_COIN)],
        treasure_cards=list(treasures),
        monster_cards=list(monsters),
        starting_hand_size=0,
        shop_size=1,
        monster_slot_count=1,
        rng=RNG(7),
        check_conservation=True,
    )
    return game, player


def _step(game, command):
    action = next(
        action for action in game.get_legal_actions() if action.command == command
    )
    return game.step(action.command)


def test_empty_shop_deck_refills_from_its_own_discard():
    treasures = [_ref("shop", DRY_BABY), _ref("replacement", DRY_BABY)]
    monsters = [_ref("slot", FLY), _ref("reserve", FLY)]
    game, player = _game(treasures=treasures, monsters=monsters)
    reach_action(game)
    zones = game.zones
    purchased = zones.shop_slots.get(0)
    replacement = zones.treasure_deck.cards.pop()
    zones.treasure_discard.add(replacement)
    monster_discard = zones.monster_deck.cards.pop()
    zones.monster_discard.add(monster_discard)
    loot_discard = player.hand.pop()
    zones.loot_discard.add(loot_discard)

    choose_purchase(game, BuyShop(0))

    assert player.items[-1].card_ref == purchased
    assert zones.shop_slots.get(0) == replacement
    assert zones.treasure_discard.empty()
    assert zones.monster_discard.cards == [monster_discard]
    assert zones.loot_discard.cards == [loot_discard]
    game.assert_card_conservation()

    choose_attack(game, AttackMonsterDeck())
    assert game.pending_deck_attack == monster_discard
    assert zones.monster_discard.empty()
    assert zones.loot_discard.cards == [loot_discard]
    game.assert_card_conservation()


def test_event_only_supply_cannot_recursively_refill_a_vacant_slot():
    events = [_ref(f"event-{i}", WE_NEED_TO_GO_DEEPER) for i in range(2)]
    game, _ = _game(monsters=events)
    _step(game, PassPriority())  # Start-of-turn loot.
    _step(game, PassPriority())  # Initial monster-slot event.
    assert game.stack.empty()
    assert game.zones.monster_slots.get(0) is None
    declare_attack(game)
    assert game.legal_commands() == [AttackMonsterDeck()]
    game.assert_card_conservation()


def test_treasure_reward_draws_from_discard(monkeypatch):
    queen = _ref("queen", CARRION_QUEEN)
    game, player = _game(
        treasures=[_ref("first", DRY_BABY), _ref("second", DRY_BABY)],
        monsters=[queen],
    )
    reach_action(game)
    zones = game.zones
    reward = zones.treasure_deck.cards.pop()
    zones.treasure_discard.add(reward)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    player.attack = zones.monster_slots.get(0).current_hp

    choose_attack(game, AttackMonster(0))
    events = roll_and_pass(game).events

    assert [item.card_ref for item in player.items] == [reward]
    assert [event.card_ref for event in events if isinstance(event, CardDrawn)] == [
        reward
    ]
    assert not any(isinstance(event, RewardDrawShortfall) for event in events)
    assert player.souls == [queen]
    assert zones.treasure_discard.empty()
    game.assert_card_conservation()


def test_invalid_draw_preserves_both_piles():
    card = _ref("coin", LOOT_COIN)
    source = DeckDraw(DeckZone(), DiscardZone([card]), RNG(7))
    with pytest.raises(ValueError, match="nonnegative"):
        source.draw(-1)
    assert source.discard.cards == [card]
    assert source.deck.empty()
