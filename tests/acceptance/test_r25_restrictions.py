import pytest

from foursouls.cards import monsters
from foursouls.cards.treasures import TREASURE_REGISTRY, _load_registry
from foursouls.engine.controlled_effects import roll_modifier
from foursouls.engine.rng import RNG
from foursouls.model.abilities import AbilityDefinition
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    DeclareAttack,
    EndTurn,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import declare_attack, pass_cycle, reach_action


def _setup(
    monkeypatch, tmp_path, minimum, copies=1, loot_id="LOOT_COIN", *, extra_abilities=""
):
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
{extra_abilities}""",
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
    game = _setup(
        monkeypatch,
        tmp_path,
        minimum=4,
        extra_abilities="""
    - ability_id: choose_required_target
      kind: triggered
      trigger: {type: event, event_type: TurnStarted}
      targets:
        - {type: chosen_monster}
      effects:
        - {type: force_attack}
""",
    )
    for _ in range(10):
        if game.state.phase is Phase.ACTION:
            break
        if game.pending_decision is not None:
            (action,) = game.get_legal_actions()
            assert isinstance(action.command, ChooseTarget)
            game.step(action.command, actor=game.acting_seat)
        else:
            pass_cycle(game)
    assert game.state.phase is Phase.ACTION
    assert game.state.turn_flags.forced_attack_slot == 0
    before = [action.command for action in game.get_legal_actions()]
    assert DeclareAttack() not in before
    assert EndTurn() in before
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(DeclareAttack(), actor=game.acting_seat)
    loot = next(command for command in before if isinstance(command, PlayLoot))
    game.step(loot, actor=game.acting_seat)
    pass_cycle(game)
    assert EndTurn() not in [action.command for action in game.get_legal_actions()]
    declare_attack(game)
    assert AttackMonster(0) in [action.command for action in game.get_legal_actions()]
    game.step(AttackMonster(0), actor=game.acting_seat)
    assert game.combat is not None
    assert game.state.turn_flags.forced_attack_slot is None
    game.assert_card_conservation()


def test_attack_target_refreshes_after_declaration_trigger(monkeypatch, tmp_path):
    game = _setup(
        monkeypatch,
        tmp_path,
        minimum=5,
        extra_abilities="""
    - ability_id: loot_after_declaration
      kind: triggered
      trigger: {type: event, event_type: AttackDeclared}
      effects:
        - {type: draw_controller_loot}
""",
    )
    reach_action(game)
    declare_attack(game)
    pass_cycle(game)
    assert not game.attack_target_pending
    assert game.combat is None
    assert game.state.turn_flags.attacks_used == 0
    assert EndTurn() in [action.command for action in game.get_legal_actions()]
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


def test_continuous_condition_follows_current_controller_and_hand(
    monkeypatch, tmp_path
):
    fixture = tmp_path / "treasures.yaml"
    fixture.write_text(
        """R25_CONDITIONAL:
  name: Conditional attack fixture
  abilities:
    - ability_id: attack_bonus
      kind: static
      conditions:
        - {type: controller_resource_equals, resource: hand_size, value: 0}
      effects:
        - {type: modify_controller_stats, attack_delta: 1}
    - ability_id: attack_roll_bonus
      kind: static
      conditions:
        - {type: controller_resource_equals, resource: cents, value: 0}
      effects:
        - {type: modify_attack_roll, amount: 1}
""",
        encoding="utf-8",
    )
    conditional = CardId("R25_CONDITIONAL")
    monkeypatch.setitem(
        TREASURE_REGISTRY, conditional, _load_registry(fixture)[conditional]
    )
    p1 = PlayerState(PlayerId("P1"), 2, 2)
    p2 = PlayerState(PlayerId("P2"), 2, 2)
    decoy = CardRef(InstanceId("decoy"), CardId("DECOY"))
    item = CardRef(InstanceId("conditional"), conditional)
    p1.gain_treasure(decoy)
    p2.gain_treasure(item)
    game = setup_game(
        GameState.from_players([p1, p2]),
        starting_hand_size=0,
        loot_cards=[CardRef(InstanceId("loot"), CardId("LOOT_COIN"))],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    before = game.observe(p1.player_id)
    assert [player.attack_bonus for player in before.players] == [0, 1]
    assert roll_modifier(p2, RollCategory.ATTACK) == 1
    assert roll_modifier(p2, RollCategory.NON_ATTACK) == 0

    swap = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, ActivateItem)
        and action.command.instance_id == decoy.instance_id
        and action.command.ability_id == "swap"
        and action.command.target.card_ref == item
    )
    game.step(swap, actor=game.acting_seat)
    pass_cycle(game)
    after_swap = game.observe(p1.player_id)
    assert [player.attack_bonus for player in after_swap.players] == [0, 0]
    assert roll_modifier(p1, RollCategory.ATTACK) == 1
    assert roll_modifier(p2, RollCategory.ATTACK) == 0

    loot = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, PlayLoot)
    )
    game.step(loot, actor=game.acting_seat)
    pass_cycle(game)
    after_loot = game.observe(p1.player_id)
    assert [player.attack_bonus for player in after_loot.players] == [1, 0]
    assert after_loot == game.observe(p1.player_id)
    assert roll_modifier(p1, RollCategory.ATTACK) == 0
    game.assert_card_conservation()


def test_resource_condition_rejects_conditional_loot_allowance():
    with pytest.raises(ValueError, match="unsupported continuous condition or effect"):
        AbilityDefinition.model_validate(
            {
                "ability_id": "extra_loot",
                "kind": "static",
                "conditions": [
                    {
                        "type": "controller_resource_equals",
                        "resource": "hand_size",
                        "value": 2,
                    }
                ],
                "effects": [
                    {"type": "modify_controller_limits", "loot_plays_delta": 1}
                ],
            }
        )
