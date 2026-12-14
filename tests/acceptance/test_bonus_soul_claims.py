"""Full-engine acceptance candidates; run on the real repository."""

import pytest

from foursouls.cards.bonus_souls import (
    SOUL_OF_GLUTTONY,
    SOUL_OF_GREED,
    SOUL_OF_GUPPY,
)
from foursouls.cards.characters import ISAAC
from foursouls.cards.loot import BLANK_RUNE, LOOT_COIN
from foursouls.cards.monsters import MONSTRO
from foursouls.engine.events import CardDrawn, CoinsGained, GameWon, SoulGranted
from foursouls.engine.rng import RNG
from foursouls.model.commands import ActivateCharacterAbility, PassPriority, PlayLoot
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import complete_turn, pass_cycle, pass_die, reach_action


def _setup(cents, ordinary_souls=0):
    p1 = PlayerState(PlayerId("P1"), 2, 2, cents=cents)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    p1.souls.extend(
        CardRef(InstanceId(f"ordinary-{i}"), MONSTRO) for i in range(ordinary_souls)
    )
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p1.player_id),
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(15)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    reach_action(game)
    return game, p1, p2, bonus[0]


@pytest.mark.parametrize("ordinary_souls", [0, 3])
def test_greed_at_committed_coin_gain_through_public_commands(ordinary_souls):
    game, p1, p2, greed = _setup(24, ordinary_souls)
    command = PlayLoot(card_ref=p1.hand[0])
    assert any(action.command == command for action in game.get_legal_actions())
    game.step(command, actor=game.acting_seat)
    assert greed not in p1.souls
    events = pass_cycle(game).events
    assert p1.cents == 25
    assert greed in p1.souls and greed not in p2.souls
    assert greed not in game.zones.bonus_souls.active
    assert game.soul_total(p1.player_id) == ordinary_souls + 1
    assert sum(isinstance(e, SoulGranted) and e.card_ref == greed for e in events) == 1
    assert game.game_over == (ordinary_souls == 3)
    assert any(isinstance(e, GameWon) for e in events) == (ordinary_souls == 3)
    game.assert_card_conservation()


def test_start_loot_can_grant_gluttony_and_win_without_stack_resolution():
    p1 = PlayerState(PlayerId("P1"), 2, 2)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    p1.souls.extend(CardRef(InstanceId(f"soul-{i}"), MONSTRO) for i in range(3))
    p1.hand.extend(CardRef(InstanceId(f"hand-{i}"), LOOT_COIN) for i in range(6))
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p1.player_id),
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(10)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    assert len(p1.hand) == 9 and not game.game_over
    events = pass_cycle(game).events
    assert len(p1.hand) == 10
    assert bonus[1] in p1.souls
    assert game.game_over
    assert sum(isinstance(e, GameWon) for e in events) == 1
    game.assert_card_conservation()


def test_curse_of_loss_permanently_retires_claimed_bonus_soul():
    from foursouls.cards.loot import GOLD_BOMB_BANG_BANG
    from foursouls.engine.events import DestructionCommitted
    from foursouls.model.refs import CardId
    from foursouls.model.target import PlayerTarget
    from foursouls.rulesets.common.resources import gain_cents
    from tests.roll_support import choose_event_order, pass_death

    p1 = PlayerState(PlayerId("P1"), 2, 2, cents=25)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    p1.curses.append(CardRef(InstanceId("curse"), CardId("CURSE_OF_LOSS")))
    bomb = CardRef(InstanceId("bomb"), GOLD_BOMB_BANG_BANG)
    p1.hand.append(bomb)
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p1.player_id),
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(10)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    greed = bonus[0]
    assert p1.souls == [greed]
    reach_action(game)
    game.step(
        PlayLoot(card_ref=bomb, target=PlayerTarget(p1.player_id)), actor=p1.player_id
    )
    events = list(pass_cycle(game).events)
    events.extend(pass_cycle(game).events)
    events.extend(pass_death(game))
    if game.pending_decision is not None:
        events.extend(choose_event_order(game, first="curse_discard").events)
    if game.pending_decision is not None:
        command = next(
            a.command
            for a in game.get_legal_actions()
            if a.command.target.card_ref == greed
        )
        events.extend(game.step(command, actor=game.acting_seat).events)
    events.extend(pass_cycle(game).events)
    events.extend(pass_cycle(game).events)
    events.extend(pass_death(game))
    assert any(
        isinstance(e, DestructionCommitted) and e.card_ref == greed for e in events
    )
    assert greed not in p1.souls
    assert game.zones.bonus_souls.retired == (greed,)
    assert greed not in game.zones.monster_discard.cards
    assert game.observe(p2.player_id).retired_bonus_soul_count == 1
    assert not game.zones.can_hold(greed)
    gain_cents(game.state, p2.player_id, 25, "test", game.log.append, game=game)
    assert greed not in p2.souls
    game.assert_card_conservation()


@pytest.mark.parametrize("ordinary_souls", [0, 3])
def test_guppy_grant_on_shop_acquisition_with_tagged_fixture(
    monkeypatch, ordinary_souls
):
    from dataclasses import replace

    from foursouls.cards.treasures import TREASURE_REGISTRY
    from foursouls.model.commands import BuyShop
    from foursouls.model.item_in_play import ItemInPlay
    from foursouls.model.refs import CardId

    # These are test-only tags, not assertions about the printed cards.
    first_id, second_id = CardId("DRY_BABY"), CardId("MEAT!")
    for card_id in (first_id, second_id):
        monkeypatch.setitem(
            TREASURE_REGISTRY,
            card_id,
            replace(TREASURE_REGISTRY[card_id], is_guppy=True),
        )
    p1 = PlayerState(PlayerId("P1"), 2, 2, cents=10)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    p1.souls.extend(
        CardRef(InstanceId(f"ordinary-{i}"), MONSTRO) for i in range(ordinary_souls)
    )
    p1.items.append(ItemInPlay(CardRef(InstanceId("first-item"), first_id)))
    second = CardRef(InstanceId("second-item"), second_id)
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p1.player_id),
        loot_cards=[],
        treasure_cards=[second],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    reach_action(game)
    assert bonus[2] not in p1.souls
    command = BuyShop(0)
    assert any(a.command == command for a in game.get_legal_actions())
    result = game.step(command, actor=game.acting_seat)
    assert bonus[2] in p1.souls
    assert p1.cents == 0
    grants = [e for e in result.events if isinstance(e, SoulGranted)]
    assert sum(e.card_ref == bonus[2] for e in grants) == 1
    assert game.game_over == (ordinary_souls == 3)
    assert any(isinstance(e, GameWon) for e in result.events) == (ordinary_souls == 3)
    game.assert_card_conservation()


def test_incubus_claims_gluttony_before_returning_loot():
    from foursouls.model.commands import ActivateItem, ChooseTarget
    from foursouls.model.refs import CardId

    p1 = PlayerState(PlayerId("P1"), 2, 2)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    p1.hand.extend(CardRef(InstanceId(f"hand-{i}"), LOOT_COIN) for i in range(5))
    source = CardRef(InstanceId("incubus"), CardId("INCUBUS"))
    p1.gain_treasure(source)
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p1.player_id),
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(15)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    reach_action(game)
    assert len(p1.hand) == 9
    command = next(
        a.command
        for a in game.get_legal_actions()
        if isinstance(a.command, ActivateItem)
        and a.command.instance_id == source.instance_id
        and a.command.ability_id == "loot_and_return"
    )
    game.step(command, actor=game.acting_seat)
    result = pass_cycle(game)
    assert len(p1.hand) == 10
    assert p1.souls == [bonus[1]]
    assert sum(isinstance(e, SoulGranted) for e in result.events) == 1
    assert game.pending_decision is not None
    actions = game.get_legal_actions()
    response = next(a.command for a in actions if isinstance(a.command, ChooseTarget))
    result = game.step(response, actor=game.acting_seat)
    assert len(p1.hand) == 9
    assert p1.souls == [bonus[1]]
    assert not any(isinstance(e, SoulGranted) for e in result.events)
    game.assert_card_conservation()


def test_decoy_swap_claims_guppy_for_recipient_once(monkeypatch):
    from dataclasses import replace

    from foursouls.cards.treasures import TREASURE_REGISTRY
    from foursouls.model.commands import ActivateItem
    from foursouls.model.refs import CardId

    guppy = CardId("DRY_BABY")
    monkeypatch.setitem(
        TREASURE_REGISTRY, guppy, replace(TREASURE_REGISTRY[guppy], is_guppy=True)
    )
    p1 = PlayerState(PlayerId("P1"), 2, 2)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    source = CardRef(InstanceId("decoy"), CardId("DECOY"))
    first = CardRef(InstanceId("first"), guppy)
    second = CardRef(InstanceId("second"), guppy)
    for ref in (source, first):
        p1.gain_treasure(ref)
    p2.gain_treasure(second)
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p1.player_id),
        loot_cards=[],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    reach_action(game)
    command = next(
        a.command
        for a in game.get_legal_actions()
        if isinstance(a.command, ActivateItem)
        and a.command.instance_id == source.instance_id
        and a.command.ability_id == "swap"
        and a.command.target.card_ref == second
    )
    game.step(command, actor=game.acting_seat)
    result = pass_cycle(game)
    assert {item.card_ref for item in p1.items} == {first, second}
    assert {item.card_ref for item in p2.items} == {source}
    assert p1.souls == [bonus[2]] and not p2.souls
    assert sum(isinstance(e, SoulGranted) for e in result.events) == 1
    game.assert_card_conservation()


@pytest.mark.parametrize(
    "roll,seed,off_turn", [(1, 2, False), (2, 1, False), (1, 2, True)]
)
def test_blank_rune_claims_in_controller_order(roll, seed, off_turn):
    p1 = PlayerState(PlayerId("P1"), 2, 2, cents=24)
    p2 = PlayerState(PlayerId("P2"), 2, 2, cents=24)
    rune = CardRef(InstanceId("rune"), BLANK_RUNE)
    for player in (p1, p2):
        player.souls.extend(
            CardRef(InstanceId(f"{player.player_id}-soul-{i}"), MONSTRO)
            for i in range(3)
        )
    if roll == 2:
        p1.hand.extend(CardRef(InstanceId(f"p1-{i}"), LOOT_COIN) for i in range(8))
        p2.hand.extend(CardRef(InstanceId(f"p2-{i}"), LOOT_COIN) for i in range(7))
    p2.hand.append(rune)
    if off_turn:
        p2.character = ItemInPlay(CardRef(InstanceId("isaac"), ISAAC), eternal=True)
    bonus = [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate((SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY))
    ]
    game = setup_game(
        GameState.from_players([p1, p2], active_player_id=p2.player_id),
        loot_cards=[CardRef(InstanceId(f"deck-{i}"), LOOT_COIN) for i in range(15)],
        treasure_cards=[],
        monster_cards=[],
        starting_hand_size=0,
        rng=RNG(42),
        check_conservation=True,
        bonus_soul_cards=bonus,
    )
    reach_action(game)
    if off_turn:
        complete_turn(game)
        reach_action(game)
        assert game.state.active_player_id == p1.player_id
        game.step(PassPriority(), actor=p1.player_id)
        game.step(ActivateCharacterAbility(), actor=p2.player_id)
        pass_cycle(game)
        game.step(PassPriority(), actor=p1.player_id)
    game.rng = RNG(seed)
    game.step(PlayLoot(rune), actor=p2.player_id)
    pass_cycle(game)
    events = pass_die(game).events
    reward_type = CoinsGained if roll == 1 else CardDrawn
    count = 1 if roll == 1 else 2
    expected = [p2.player_id] * count + [p1.player_id] * count
    assert [e.player_id for e in events if isinstance(e, reward_type)] == expected
    soul = bonus[0] if roll == 1 else bonus[1]
    assert soul in p2.souls and soul not in p1.souls
    grants = [(e.player_id, e.card_ref) for e in events if isinstance(e, SoulGranted)]
    assert grants == [(p2.player_id, soul)]
    assert [e.player_id for e in events if isinstance(e, GameWon)] == [p2.player_id]
    assert game.game_over
    game.assert_card_conservation()
