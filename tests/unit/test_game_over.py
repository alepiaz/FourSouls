"""
R6.2 — game_over flag
R6.3 — game_over triggered by soul win condition

R6.2: When game.game_over is True:
- legal_commands() returns []
- get_legal_actions() returns []
- game.step() raises ValueError for any command

R6.3: When a player kills their 4th soul monster:
- GameWon event is emitted
- game.game_over is set to True
"""

from __future__ import annotations

from dataclasses import replace

from foursouls.cards.monsters import _REGISTRY
from foursouls.cli.app import _finish
from foursouls.cli.render import render_board
from foursouls.engine.events import GameWon, StackItemResolved
from foursouls.engine.rng import RNG
from foursouls.model.commands import AttackMonster, PassPriority
from foursouls.model.game_state import GameState
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.rulesets.common.combat import SOULS_TO_WIN
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, reach_action, roll_and_pass


def _make_cards(prefix: str, n: int) -> list[CardRef]:
    return [CardRef(InstanceId(f"{prefix}-{i}")) for i in range(n)]


def _game():
    p1 = PlayerState(player_id=PlayerId("P1"), max_hp=4, hp=4)
    p2 = PlayerState(player_id=PlayerId("P2"), max_hp=4, hp=4)
    state = GameState.from_players([p1, p2], active_player_id=PlayerId("P1"))
    return setup_game(
        state,
        loot_cards=_make_cards("loot", 20),
        treasure_cards=_make_cards("treasure", 10),
        monster_cards=_make_cards("monster", 10),
        rng=RNG(seed=0),
        allow_synthetic_cards=True,
    )


def test_game_over_empties_legal_commands():
    g = _game()
    assert len(g.legal_commands()) > 0  # sanity: game has legal moves

    g.game_over = True
    assert g.legal_commands() == []


def test_game_over_empties_get_legal_actions():
    g = _game()
    g.game_over = True
    assert g.get_legal_actions() == []


def test_game_over_rejects_any_step():
    g = _game()
    g.game_over = True

    try:
        g.step(PassPriority())
        assert False, "expected ValueError"
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# R6.3 — win condition sets game_over
# ---------------------------------------------------------------------------


def _game_at_action():
    """Game in ACTION phase with P1 as active player."""
    g = _game()
    reach_action(g)
    return g


def test_killing_4th_soul_sets_game_over():
    """Killing the 4th soul monster emits GameWon and sets game.game_over."""
    g = _game_at_action()
    p1 = g.state.get_player(PlayerId("P1"))

    # Pre-load 3 souls so the next kill wins
    for i in range(SOULS_TO_WIN - 1):
        p1.souls.append(CardRef(InstanceId(f"soul-{i}")))

    # Place a guaranteed-kill soul monster in slot 0 (hp=1, evade=1 → always hit)
    g.zones.monster_slots.set(
        0,
        MonsterInPlay(
            card_ref=CardRef(InstanceId("boss")),
            base_hp=1,
            current_hp=1,
            evade=1,
            reward_coin=0,
            has_soul=True,
        ),
    )

    result = choose_attack(g, AttackMonster(slot_index=0))
    result = roll_and_pass(g)  # evade=1, always hits → monster dies

    assert game_won_in(result), "GameWon not emitted"
    assert g.game_over is True


def test_killing_non_winning_soul_does_not_set_game_over():
    """Killing a soul monster when below the threshold does not end the game."""
    g = _game_at_action()

    # No pre-loaded souls — first kill gives 1 soul, not enough to win
    g.zones.monster_slots.set(
        0,
        MonsterInPlay(
            card_ref=CardRef(InstanceId("boss")),
            base_hp=1,
            current_hp=1,
            evade=1,
            reward_coin=0,
            has_soul=True,
        ),
    )

    choose_attack(g, AttackMonster(slot_index=0))
    roll_and_pass(g)

    assert g.game_over is False
    assert len(g.state.get_player(PlayerId("P1")).souls) == 1


def test_killing_non_soul_monster_never_sets_game_over():
    """Killing a monster without has_soul never triggers game_over."""
    g = _game_at_action()
    p1 = g.state.get_player(PlayerId("P1"))
    for i in range(SOULS_TO_WIN - 1):
        p1.souls.append(CardRef(InstanceId(f"soul-{i}")))

    # Non-soul monster — killing it should not win even with 3 existing souls
    g.zones.monster_slots.set(
        0,
        MonsterInPlay(
            card_ref=CardRef(InstanceId("fly")),
            base_hp=1,
            current_hp=1,
            evade=1,
            reward_coin=0,
            has_soul=False,
        ),
    )

    choose_attack(g, AttackMonster(slot_index=0))
    roll_and_pass(g)

    assert g.game_over is False


def test_two_value_soul_wins_with_three_physical_cards(monkeypatch):
    game = _game_at_action()
    player = game.state.get_player(PlayerId("P1"))
    card_id = CardId("MONSTRO")
    monkeypatch.setitem(_REGISTRY, card_id, replace(_REGISTRY[card_id], soul_value=2))
    player.souls.extend(_make_cards("owned-soul", 2))
    boss = CardRef(InstanceId("double-soul-boss"), card_id)
    game.zones.monster_slots.set(
        0,
        MonsterInPlay(card_ref=boss, base_hp=1, current_hp=1, evade=1, has_soul=True),
    )

    choose_attack(game, AttackMonster(slot_index=0))
    result = roll_and_pass(game)

    assert [event for event in result.events if isinstance(event, GameWon)] == [
        GameWon(player_id=player.player_id, soul_count=4)
    ]
    assert player.souls[-1] == boss
    assert len(player.souls) == 3
    view = game.observe(PlayerId("P2"))
    assert view.players[0].soul_total == 4
    assert "Souls 4" in render_board(view)
    assert game.zones.monster_slots.get(0).card_ref != boss
    assert not game.get_legal_actions()


def test_simultaneous_winners_are_reported_after_the_same_resolution(capsys):
    game = _game_at_action()
    players = game.state.turn_order
    for player_id in players:
        game.state.get_player(player_id).souls.extend(_make_cards(str(player_id), 3))

    class GrantBothSouls:
        def validate(self, state: GameState) -> bool:
            return True

        def apply(self, state: GameState) -> None:
            for player_id in players:
                state.get_player(player_id).souls.append(
                    CardRef(InstanceId(f"{player_id}-fourth-soul"))
                )

    metadata = StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES)
    lower = game.push_to_stack(
        controller_id=players[0], metadata=metadata, effect=GrantBothSouls()
    )
    game.push_to_stack(
        controller_id=players[0], metadata=metadata, effect=GrantBothSouls()
    )
    game.step(PassPriority(), actor=players[0])
    assert not game.game_over
    result = game.step(PassPriority(), actor=players[1])

    assert isinstance(result.events[-3], StackItemResolved)
    assert result.events[-2:] == tuple(
        GameWon(player_id=player_id, soul_count=4) for player_id in players
    )
    assert not game.get_legal_actions()
    assert tuple(game.stack.items()) == (lower,)
    _finish(game, players[0], list(result.events))
    output = capsys.readouterr().out
    assert "Game over. Tie between P1, P2." in output
    assert "wins!" not in output.lower()


def game_won_in(result) -> bool:
    return any(isinstance(e, GameWon) for e in result.events)
