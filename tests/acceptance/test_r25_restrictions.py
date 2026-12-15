import pytest

from foursouls.cards import monsters
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    DeclareAttack,
    EndTurn,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import declare_attack, pass_cycle, reach_action


def _setup(monkeypatch, tmp_path, minimum, copies=1, loot_id="LOOT_COIN"):
    fixture = tmp_path / "monster.yaml"
    fixture.write_text(
        f"""R25_RESTRICTED:
  base_hp: 2
  evade: 3
  attack: 1
  abilities:
    - ability_id: attack_restriction
      kind: static
      effects:
        - type: restrict_monster_attack
          minimum_attacker_hand_size: {minimum}
""",
        encoding="utf-8",
    )
    monster_id = CardId("R25_RESTRICTED")
    definition = monsters._load_registry(fixture)[monster_id]
    monkeypatch.setitem(monsters._REGISTRY, monster_id, definition)
    return setup_game(
        GameState.from_players(
            [PlayerState(PlayerId("P1"), 2, 2), PlayerState(PlayerId("P2"), 2, 2)]
        ),
        monster_slot_count=1,
        loot_cards=[
            CardRef(InstanceId(f"loot-{index}"), CardId(loot_id)) for index in range(10)
        ],
        treasure_cards=[],
        monster_cards=[
            CardRef(InstanceId(f"monster-{index}"), monster_id)
            for index in range(copies)
        ],
        rng=RNG(42),
        check_conservation=True,
    )


def test_face_up_attack_restriction_refreshes_after_loot_play(monkeypatch, tmp_path):
    game = _setup(monkeypatch, tmp_path, minimum=4)
    reach_action(game)
    before = [action.command for action in game.get_legal_actions()]
    assert DeclareAttack() not in before
    assert EndTurn() in before
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(DeclareAttack(), actor=game.acting_seat)
    loot = next(command for command in before if isinstance(command, PlayLoot))
    game.step(loot, actor=game.acting_seat)
    pass_cycle(game)
    declare_attack(game)
    assert AttackMonster(0) in [action.command for action in game.get_legal_actions()]
    game.step(AttackMonster(0), actor=game.acting_seat)
    assert game.combat is not None
    game.assert_card_conservation()


def test_restricted_deck_reveal_is_placed_without_combat(monkeypatch, tmp_path):
    game = _setup(monkeypatch, tmp_path, minimum=0, copies=2, loot_id="BOMB!")
    reach_action(game)
    declare_attack(game)
    assert [action.command for action in game.get_legal_actions()] == [
        AttackMonsterDeck()
    ]
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(AttackMonster(0), actor=game.acting_seat)
    game.step(AttackMonsterDeck(), actor=game.acting_seat)
    revealed = game.pending_deck_attack
    assert revealed is not None
    game.step(PlaceRevealedMonster(0), actor=game.acting_seat)
    assert game.zones.monster_slots.get(0).card_ref == revealed
    assert game.pending_deck_attack is None
    assert game.combat is None
    assert game.state.turn_flags.attacks_used == 1

    loot = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, PlayLoot)
        and action.command.target == game.monster_target(0)
    )
    game.step(loot, actor=game.acting_seat)
    pass_cycle(game)
    pass_cycle(game)
    assert game.zones.monster_slots.get(0).current_hp == 1
    game.assert_card_conservation()
