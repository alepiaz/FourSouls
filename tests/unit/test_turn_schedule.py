from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState


def test_extra_and_skipped_turns_preserve_normal_rotation():
    state = GameState.from_players(
        [PlayerState(seat, 2, 2) for seat in ("A", "B", "C")]
    )
    state.add_extra_turn("B")
    state.add_extra_turn("C")
    state.skip_next_turn("C")
    assert state.take_next_turn() == "B"
    state.reset_for_new_turn("B")
    assert state.take_next_turn() == "B"
    state.reset_for_new_turn("B")
    assert state.take_next_turn() == "C"


def test_extra_attacks_accumulate_and_expire_at_turn_end():
    from foursouls.rulesets.common.effects import ResetAttackEffect

    state = GameState.from_players([PlayerState("A", 2, 2)])
    flags = state.turn_flags
    ResetAttackEffect().apply(state)
    ResetAttackEffect().apply(state)
    for _ in range(3):
        assert not flags.attack_used
        flags.spend_attack()
    assert flags.attack_used
    ResetAttackEffect().apply(state)
    assert not flags.attack_used
    assert flags.additional_attacks == 1
    ResetAttackEffect().apply(state)
    flags.reset()
    flags.spend_attack()
    assert flags.attack_used
