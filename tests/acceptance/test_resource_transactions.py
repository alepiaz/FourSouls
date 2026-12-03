import pytest

from foursouls.cards.loot import LOOT_COIN
from foursouls.cli.app import build_demo_game
from foursouls.engine.events import CoinsGained
from foursouls.model.abilities import AbilityDefinition
from foursouls.model.commands import PassPriority, PlayLoot
from foursouls.model.phase import Phase
from foursouls.rulesets.common.combat import unregister_monster_abilities


@pytest.mark.parametrize("delta", [0, 2])
def test_coin_loot_emits_committed_gain_once(delta):
    game = build_demo_game(seed=42)
    while game.state.phase != Phase.ACTION or not game.stack.empty():
        game.step(PassPriority())
    player = game.state.get_player(game.state.active_player_id)
    card = next(card for card in player.hand if card.card_id == LOOT_COIN)
    if delta:
        slot = next(iter(game.zones.monster_slots.filled_indices()))
        monster = game.zones.monster_slots.get(slot)
        unregister_monster_abilities(game, monster)
        monster.abilities = (
            AbilityDefinition.model_validate(
                {
                    "ability_id": "coin_modifier",
                    "kind": "replacement",
                    "trigger": {"type": "event", "event_type": "CoinsWouldBeGained"},
                    "effects": [{"type": "modify_event_amount", "delta": delta}],
                }
            ),
        )
        game.sync_monster_abilities()
    before = player.cents
    assert not any(isinstance(e, CoinsGained) for e in game.step(PlayLoot(card)).events)
    events = []
    while not game.stack.empty():
        events.extend(game.step(PassPriority()).events)
    (gain,) = [event for event in events if isinstance(event, CoinsGained)]
    assert gain.player_id == player.player_id
    assert gain.cents == player.cents - before == 1 + delta


def test_coin_gain_replacement_reducing_to_zero_ends_the_proposal():
    game = build_demo_game(seed=42)
    while game.state.phase != Phase.ACTION or not game.stack.empty():
        game.step(PassPriority())
    player = game.state.get_player(game.state.active_player_id)
    card = next(card for card in player.hand if card.card_id == LOOT_COIN)
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = tuple(
        AbilityDefinition.model_validate(
            {
                "ability_id": ability_id,
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "CoinsWouldBeGained"},
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        for ability_id, delta in (("reduce_to_zero", -1), ("increase", 2))
    )
    game.sync_monster_abilities()
    before = player.cents
    game.step(PlayLoot(card))
    events = []
    while not game.stack.empty():
        events.extend(game.step(PassPriority()).events)
    assert player.cents == before
    assert not any(isinstance(event, CoinsGained) for event in events)
    game.assert_card_conservation()


def test_coin_loss_reports_only_available_cents():
    from foursouls.engine.events import CoinsLost
    from foursouls.rulesets.common.resources import lose_cents

    game = build_demo_game(seed=42)
    player = game.state.get_player(game.state.active_player_id)
    player.cents = 2
    assert lose_cents(game, player.player_id, 5, "fixture") == 2
    assert player.cents == 0
    assert lose_cents(game, player.player_id, 5, "fixture") == 0
    (loss,) = [event for event in game.log.events if isinstance(event, CoinsLost)]
    assert loss.amount == 2


def test_replaced_draw_leaves_top_card_available():
    from foursouls.engine.events import CardDrawn

    game = build_demo_game(seed=42)
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "prevent_loot",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "CardsWouldBeDrawn"},
                "effects": [{"type": "prevent_event"}],
            }
        ),
    )
    game.sync_monster_abilities()
    before = tuple(game.zones.loot_deck.cards)
    events = []
    while not game.stack.empty():
        events.extend(game.step(PassPriority()).events)
    assert tuple(game.zones.loot_deck.cards) == before
    assert not any(isinstance(event, CardDrawn) for event in events)


def test_prevented_shop_acquisition_preserves_card_and_payment():
    from foursouls.engine.events import CoinsSpent, ShopBought
    from foursouls.model.commands import BuyShop

    game = build_demo_game(seed=42)
    while game.state.phase != Phase.ACTION or not game.stack.empty():
        game.step(PassPriority())
    player = game.state.get_player(game.state.active_player_id)
    player.cents = 15
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "prevent_purchase",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "TreasureWouldBeAcquired"},
                "effects": [{"type": "prevent_event"}],
            }
        ),
    )
    game.sync_monster_abilities()
    shop_slot = next(iter(game.zones.shop_slots.filled_indices()))
    card = game.zones.shop_slots.get(shop_slot)
    events = game.step(BuyShop(shop_slot)).events
    assert player.cents == 15
    assert game.zones.shop_slots.get(shop_slot) == card
    assert not any(isinstance(event, (CoinsSpent, ShopBought)) for event in events)
    game.assert_card_conservation()
