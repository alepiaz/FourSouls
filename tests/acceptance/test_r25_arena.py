import pytest

from foursouls.cards import monsters
from foursouls.engine.events import CombatEntered, CombatRollResult
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    declare_attack,
    pass_cycle,
    pass_death,
    place_die,
    reach_action,
)


def _setup(monkeypatch, tmp_path, *, extra_monster=False):
    fixture = tmp_path / "arena.yaml"
    fixture.write_text(
        """ARENA_ANCHOR:
  base_hp: 2
  evade: 5
  attack: 2
  abilities:
    - ability_id: arena_evasion
      kind: static
      effects:
        - {type: modify_arena_evasion, amount: 2}
    - ability_id: protected
      kind: static
      effects:
        - {type: restrict_monster_attack}
""",
        encoding="utf-8",
    )
    anchor_id = CardId("ARENA_ANCHOR")
    monkeypatch.setitem(
        monsters._REGISTRY, anchor_id, monsters._load_registry(fixture)[anchor_id]
    )
    anchor = CardRef(InstanceId("anchor"), anchor_id)
    defender = CardRef(InstanceId("defender"), CardId("CLOTTY"))
    bomb = CardRef(InstanceId("bomb"), CardId("GOLD_BOMB!!"))
    p1 = PlayerState(PlayerId("P1"), 5, 5)
    p1.hand.append(bomb)
    cards = [anchor, defender]
    if extra_monster:
        cards.append(CardRef(InstanceId("extra"), CardId("CLOTTY")))
    game = setup_game(
        GameState.from_players([p1, PlayerState(PlayerId("P2"), 5, 5)]),
        loot_cards=[],
        treasure_cards=[],
        monster_cards=cards,
        starting_hand_size=0,
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    return game, anchor, bomb


def _evasion(game):
    return {
        monster.card.ref: monster.evade + monster.evade_bonus
        for monster in game.observe(game.state.active_player_id).monsters
    }


def _anchor_slot(game, anchor):
    return next(
        i
        for i in game.zones.monster_slots.filled_indices()
        if game.zones.monster_slots.get(i).card_ref == anchor
    )


def test_arena_bonus_disappears_when_source_dies_during_roll(monkeypatch, tmp_path):
    game, anchor, bomb = _setup(monkeypatch, tmp_path, extra_monster=True)
    anchor_slot = _anchor_slot(game, anchor)
    assert set(_evasion(game).values()) == {5, 6}
    assert _evasion(game) == _evasion(game)
    declare_attack(game)
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(AttackMonster(anchor_slot), actor=game.acting_seat)
    (action,) = [
        action
        for action in game.get_legal_actions()
        if isinstance(action.command, AttackMonster)
    ]
    assert action.command == AttackMonster(1 - anchor_slot)
    assert action.metadata["monster_evade"] == 5
    started = game.step(action.command, actor=game.acting_seat)
    entered = next(e for e in started.events if isinstance(e, CombatEntered))
    assert entered.monster_evade == 5
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 3)
    place_die(game)
    command = PlayLoot(bomb, game.monster_target(anchor_slot))
    assert command in [action.command for action in game.get_legal_actions()]
    game.step(command, actor=game.acting_seat)
    pass_cycle(game)
    pass_cycle(game)
    pass_death(game)
    assert set(_evasion(game).values()) == {3}
    roll = next(
        event
        for event in pass_cycle(game).events
        if isinstance(event, CombatRollResult)
    )
    assert roll.is_hit and roll.evade == 3
    assert anchor not in _evasion(game)
    game.assert_card_conservation()


@pytest.mark.parametrize("cover_anchor", [False, True])
def test_arena_bonus_follows_new_defender_and_face_up_sources(
    monkeypatch, tmp_path, cover_anchor
):
    game, anchor, _ = _setup(monkeypatch, tmp_path, extra_monster=True)
    anchor_slot = _anchor_slot(game, anchor)
    choose_attack(game, AttackMonsterDeck())
    revealed = game.pending_deck_attack
    assert revealed is not None
    target_slot = anchor_slot if cover_anchor else 1 - anchor_slot
    game.step(PlaceRevealedMonster(target_slot), actor=game.acting_seat)
    expected = 3 if cover_anchor else 5
    assert _evasion(game)[revealed] == expected
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 3)
    place_die(game)
    roll = next(
        event
        for event in pass_cycle(game).events
        if isinstance(event, CombatRollResult)
    )
    assert roll.evade == expected
    assert roll.is_hit is cover_anchor
    game.assert_card_conservation()
