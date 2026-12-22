"""Regression tests for priority ownership, loot cleanup and demo decks."""

from collections import Counter

import pytest

from foursouls.cards.loot import _LOOT_REGISTRY, BUTTER_BEAN, DIME, LOOT_COIN
from foursouls.cards.monsters import (
    CARRION_QUEEN,
    CURSED_GAPER,
    DIP,
    FLY,
    GAPER,
    HEADLESS_HORSEMAN,
    MEGA_FATTY,
    MONSTRO,
    PALE_FATTY,
    RED_HOST,
    SPIDER,
    get_monster_def,
)
from foursouls.cards.treasures import MAMA_MEGA, TREASURE_REGISTRY
from foursouls.cli.app import build_demo_game
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    BuyShop,
    EndTurn,
    PassPriority,
    PlayLoot,
    RollCombat,
)
from foursouls.model.phase import Phase
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.target import StackItemTarget
from foursouls.profiles import MIXED_EDITION_DEMO


def _action_game():
    game = build_demo_game(["A", "B"], seed=42)
    while game.state.phase != Phase.ACTION:
        game.step(PassPriority())
    return game


def test_off_turn_actions_belong_to_priority_holder():
    game = _action_game()
    a = game.state.get_player(PlayerId("A"))
    b = game.state.get_player(PlayerId("B"))
    a.hand[:] = [CardRef(InstanceId("a-coin"), LOOT_COIN)]
    b.hand[:] = [CardRef(InstanceId("b-coin"), LOOT_COIN)]
    a.cents = 10
    a.gain_treasure(CardRef(InstanceId("a-item"), MAMA_MEGA))
    b.gain_treasure(CardRef(InstanceId("b-item"), MAMA_MEGA))
    game.state.turn_flags.extra_loot_plays["B"] = 1
    game.step(PassPriority())
    assert game.priority.current() == PlayerId("B")
    commands = game.legal_commands()
    assert not any(
        isinstance(c, (EndTurn, BuyShop, AttackMonster, RollCombat)) for c in commands
    )
    assert [c.card_ref for c in commands if isinstance(c, PlayLoot)] == b.hand
    assert not any(
        isinstance(c, ActivateItem) and c.instance_id == InstanceId("a-item")
        for c in commands
    )
    command = ActivateItem(instance_id=InstanceId("b-item"))
    assert command in commands
    game.step(command)
    assert b.items[-1].is_tapped
    assert not a.items[-1].is_tapped
    assert game.stack._items[-1].controller_id == PlayerId("B")


def test_cancelled_loot_is_discarded_once():
    game = _action_game()
    a = game.state.get_player(PlayerId("A"))
    coin = CardRef(InstanceId("cancelled-coin"), LOOT_COIN)
    bean = CardRef(InstanceId("cancelling-bean"), BUTTER_BEAN)
    a.hand[:] = [coin, bean]
    game.state.turn_flags.loot_plays_allowed = 2
    game.step(PlayLoot(card_ref=coin))
    target = StackItemTarget(stack_id=game.stack._items[-1].stack_id)
    game.step(PlayLoot(card_ref=bean, target=target))
    game.step(PassPriority())
    game.step(PassPriority())
    assert game.zones.loot_discard.cards.count(coin) == 1
    assert game.zones.loot_discard.cards.count(bean) == 1
    assert a.cents == 0
    assert game.state.turn_flags.loot_plays_used == 2


def test_demo_decks_are_populated():
    loot, monsters, treasures = (
        MIXED_EDITION_DEMO.deck("loot"),
        MIXED_EDITION_DEMO.deck("monster"),
        MIXED_EDITION_DEMO.deck("treasure"),
    )
    assert len(loot) == 40
    assert len(monsters) == 35
    assert len(treasures) == 12
    assert len({c.card_id for c in loot}) == 11
    assert len({c.card_id for c in monsters}) == 21
    assert all(c.card_id in _LOOT_REGISTRY for c in loot)
    assert all(get_monster_def(c.card_id).card_id == c.card_id for c in monsters)
    assert all(c.card_id in TREASURE_REGISTRY for c in treasures)
    assert all(not TREASURE_REGISTRY[c.card_id].eternal for c in treasures)
    assert len({c.instance_id for c in loot + monsters + treasures}) == len(
        loot + monsters + treasures
    )


def test_v2_demo_distribution_and_soul_supply():
    loot, monsters = MIXED_EDITION_DEMO.deck("loot"), MIXED_EDITION_DEMO.deck("monster")
    loot_counts = Counter(c.card_id for c in loot)
    monster_counts = Counter(c.card_id for c in monsters)
    assert loot_counts[DIME] == 1 and loot_counts[LOOT_COIN] == 11
    assert all(
        monster_counts[c] == 1 for c in (CURSED_GAPER, DIP, GAPER, PALE_FATTY, RED_HOST)
    )
    assert all(monster_counts[c] == 2 for c in (FLY, SPIDER))
    assert Counter(
        c.card_id for c in monsters if get_monster_def(c.card_id).has_soul
    ) == {
        MONSTRO: 2,
        MEGA_FATTY: 1,
        CARRION_QUEEN: 3,
        HEADLESS_HORSEMAN: 3,
    }
    # Stable pre-shuffle ordering and physical IDs across independent builds.
    assert loot == MIXED_EDITION_DEMO.deck("loot")
    assert monsters == MIXED_EDITION_DEMO.deck("monster")
    assert MIXED_EDITION_DEMO.deck("treasure") == MIXED_EDITION_DEMO.deck("treasure")


def _setup_snapshot(game):
    zones = game.zones
    return (
        tuple(tuple(game.state.get_player(pid).hand) for pid in game.state.turn_order),
        tuple(zones.loot_deck.cards),
        tuple(zones.treasure_deck.cards),
        tuple(zones.shop_slots.slots),
        tuple(zones.monster_deck.cards),
        tuple(m.card_ref if m is not None else None for m in zones.monster_slots.slots),
    )


@pytest.mark.parametrize("seed,card_id", [(22, DIP), (8, PALE_FATTY), (26, RED_HOST)])
def test_v2_monsters_reach_default_factory(seed, card_id):
    game = build_demo_game(seed=seed)
    assert _setup_snapshot(game) == _setup_snapshot(build_demo_game(seed=seed))
    assert any(
        m is not None and m.card_ref.card_id == card_id
        for m in game.zones.monster_slots.slots
    )


def test_dime_reaches_default_factory_and_can_be_played():
    game = build_demo_game(seed=13)
    assert _setup_snapshot(game) == _setup_snapshot(build_demo_game(seed=13))
    player = game.state.get_player(game.state.active_player_id)
    dime = next(c for c in player.hand if c.card_id == DIME)
    for _ in range(12):
        if game.state.phase == Phase.ACTION and game.stack.empty():
            break
        game.step(PassPriority())
    assert game.state.phase == Phase.ACTION and game.stack.empty()
    action = next(
        a for a in game.get_legal_actions() if a.command == PlayLoot(card_ref=dime)
    )
    assert action.metadata["card_name"] == "A Dime!!"
    before = player.cents
    game.step(action.command)
    for _ in game.state.turn_order:
        game.step(PassPriority())
    assert player.cents == before + 10
    assert game.zones.loot_discard.cards.count(dime) == 1
