import pytest

from foursouls.cards import loot, monsters
from foursouls.cards.treasures import TREASURE_REGISTRY, _load_registry
from foursouls.engine.events import DamageDealt
from foursouls.engine.rng import RNG
from foursouls.model.commands import ActivateItem, AttackMonster
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, pass_cycle, place_die, reach_action


@pytest.mark.parametrize("initial_hp", [1, 2])
def test_controller_stats_follow_public_item_transfer(
    monkeypatch, tmp_path, initial_hp
):
    fixture = tmp_path / "treasures.yaml"
    fixture.write_text(
        """R25_STATS:
  name: Stats fixture
  abilities:
    - ability_id: stats
      kind: static
      effects:
        - {type: modify_controller_stats, attack_delta: 2, max_hp_delta: 1}
""",
        encoding="utf-8",
    )
    stats = CardId("R25_STATS")
    monkeypatch.setitem(TREASURE_REGISTRY, stats, _load_registry(fixture)[stats])
    p1 = PlayerState(PlayerId("P1"), 2, 2)
    p2 = PlayerState(PlayerId("P2"), 2, initial_hp)
    decoy = CardRef(InstanceId("decoy"), CardId("DECOY"))
    item = CardRef(InstanceId("stats"), stats)
    p1.gain_treasure(decoy)
    p2.gain_treasure(item)
    game = setup_game(
        GameState.from_players([p1, p2]),
        loot_cards=[],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    before = game.observe(p1.player_id)
    assert before == game.observe(p1.player_id)
    assert [(p.hp, p.max_hp, p.attack_bonus) for p in before.players] == [
        (2, 2, 0),
        (initial_hp + 1, 3, 2),
    ]

    command = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, ActivateItem)
        and action.command.instance_id == decoy.instance_id
        and action.command.ability_id == "swap"
        and action.command.target.card_ref == item
    )
    game.step(command, actor=game.acting_seat)
    pass_cycle(game)
    after = game.observe(p1.player_id)
    assert after == game.observe(p1.player_id)
    assert [(p.hp, p.max_hp, p.attack_bonus) for p in after.players] == [
        (3, 3, 2),
        (2, 2, 0),
    ]
    assert (p1.max_hp, p2.max_hp) == (2, 2)
    game.assert_card_conservation()


def test_monster_stats_change_public_combat_damage(monkeypatch, tmp_path):
    fixture = tmp_path / "monsters.yaml"
    fixture.write_text(
        """R25_MONSTER:
  base_hp: 2
  evade: 3
  attack: 1
  abilities:
    - ability_id: stats
      kind: static
      effects:
        - {type: modify_monster_stats_static, max_hp_delta: 1, attack_delta: 1, evade_delta: 1}
""",
        encoding="utf-8",
    )
    card_id = CardId("R25_MONSTER")
    definition = monsters._load_registry(fixture)[card_id]
    monkeypatch.setitem(monsters._REGISTRY, card_id, definition)
    p1 = PlayerState(PlayerId("P1"), 5, 5)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    ref = CardRef(InstanceId("monster"), card_id)
    game = setup_game(
        GameState.from_players([p1, p2]),
        loot_cards=[],
        treasure_cards=[],
        monster_cards=[ref],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    (monster,) = game.observe(p1.player_id).monsters
    assert (monster.hp, monster.max_hp) == (definition.base_hp + 1,) * 2
    assert monster.evade + monster.evade_bonus == definition.evade + 1
    monkeypatch.setattr(RNG, "roll_d6", lambda _: definition.evade)
    choose_attack(game, AttackMonster(0))
    place_die(game)
    pass_cycle(game)
    damage = next(
        event for event in pass_cycle(game).events if isinstance(event, DamageDealt)
    )
    assert damage.amount == definition.attack + 1
    assert p1.hp == 5 - damage.amount
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("loader", "fields", "effect"),
    [
        (_load_registry, "  name: Invalid item", "modify_monster_stats_static"),
        (loot._load_registry, "  is_trinket: true", "modify_monster_stats_static"),
        (monsters._load_registry, "  base_hp: 2", "modify_controller_stats"),
        (monsters._load_registry, "  is_event: true", "modify_monster_stats_static"),
    ],
    ids=[
        "treasure-with-monster-stats",
        "trinket-with-monster-stats",
        "monster-with-controller-stats",
        "event-with-monster-stats",
    ],
)
def test_stat_definition_rejects_the_wrong_source(tmp_path, loader, fields, effect):
    fixture = tmp_path / "invalid.yaml"
    fixture.write_text(
        f"""R25_INVALID:
{fields}
  abilities:
    - ability_id: stats
      kind: static
      effects:
        - {{type: {effect}, attack_delta: 1}}
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="different source zone"):
        loader(fixture)
