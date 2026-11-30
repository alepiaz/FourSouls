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
