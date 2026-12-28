"""R26 card pack 2, second part: six demo cards follow their official text.

Printed card text (Base Game V2, official card pages):
- Mega Fatty: "Each time this deals combat damage, it heals 1 HP."
- Keeper Head: "Each time this deals combat damage to a player, they lose 2¢."
- Scolex: "Each time this deals combat damage to a player, they discard a loot
  card."
"""

from dataclasses import replace

import pytest

from foursouls.cards.loot import BOMB_BANG, LOOT_COIN
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import FLY, MEGA_FATTY, PALE_FATTY
from foursouls.engine.events import DamageDealt
from foursouls.engine.rng import RNG
from foursouls.model.abilities import AbilityDefinition
from foursouls.model.refs import CardId
from tests.acceptance.test_card_sentences import (
    A,
    fight,
    hp,
    monster,
    play,
    settle,
    table,
)

KEEPER_HEAD, SCOLEX = CardId("KEEPER_HEAD"), CardId("SCOLEX")


@pytest.fixture(autouse=True)
def ordered_decks(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)


@pytest.fixture
def dice(monkeypatch):
    """Give the dice their next faces. A roll that no test asked for fails."""
    faces = []
    monkeypatch.setattr(RNG, "roll_d6", lambda _rng: faces.pop(0))
    return faces


# ── Combat damage ───────────────────────────────────────────────────────────

# No registered card makes these monsters deal other damage, so the test adds it.
STING = AbilityDefinition.model_validate(
    {
        "ability_id": "fixture_sting",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "RollFinalized"},
        "conditions": [{"type": "roll_equals", "value": 6}],
        "targets": [{"type": "active_player"}],
        "effects": [{"type": "deal_damage", "amount": 1}],
    }
)


@pytest.mark.parametrize("card", [MEGA_FATTY, KEEPER_HEAD, SCOLEX])
def test_a_monster_reacts_to_its_combat_damage_and_not_to_other_damage(
    monkeypatch, dice, card
):
    printed = MONSTERS[card]
    changed = replace(printed, abilities=(*printed.abilities, STING))
    monkeypatch.setitem(MONSTERS, card, changed)
    game = table(
        own=[BOMB_BANG, LOOT_COIN, LOOT_COIN], monsters=[card, PALE_FATTY], deck=[FLY]
    )
    player = game.state.get_player(A)
    player.cents = 5
    play(game, BOMB_BANG, game.monster_target(0))
    settle(game)

    def state():
        return monster(game, card).current_hp, player.cents, len(player.hand)

    before = state()
    # The 6 hits Pale Fatty. The added ability makes this monster hurt the player.
    events = fight(game, PALE_FATTY, dice, 6)
    dealt = [e for e in events if isinstance(e, DamageDealt) and e.target_player_id]
    assert [(e.source_card_ref.card_id, e.damage_type) for e in dealt] == [
        (card, "ability")
    ]
    assert hp(game, A) == 8
    assert state() == before

    game = table(own=[LOOT_COIN], monsters=[card])
    player = game.state.get_player(A)
    player.cents = 5
    monster(game, card).current_hp -= 1
    before = state()
    fight(game, card, dice, 1)  # a miss is combat damage
    change = {MEGA_FATTY: (1, 0, 0), KEEPER_HEAD: (0, -2, 0), SCOLEX: (0, 0, -1)}
    assert tuple(b - a for a, b in zip(before, state(), strict=True)) == change[card]
