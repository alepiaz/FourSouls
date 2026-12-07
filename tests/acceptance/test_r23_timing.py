"""R23.6 public acceptance for nested priority windows."""

import pytest

from foursouls.cards.characters import ISAAC
from foursouls.cards.loot import BLANK_RUNE, DIME, LOOT_COIN
from foursouls.cards.monsters import CURSED_GAPER
from foursouls.cards.treasures import LUCKY_FOOT
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import PriorityPassed, RollFinalized, StackItemResolved
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    ChooseTarget,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import RollTarget
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import complete_turn, reach_action


def _ref(name, card):
    return CardRef(InstanceId(name), card)


def _play_timing_scenario(seat_count):
    seats = tuple(PlayerId(str(index)) for index in range(seat_count))
    responder, active = seats[:2]
    active_first = (*seats[1:], responder)
    players = [PlayerState(seat, 5, 5) for seat in seats]
    rune, dime = _ref("rune", BLANK_RUNE), _ref("dime", DIME)
    foot = _ref("foot", LUCKY_FOOT)
    players[0].hand.append(rune)
    players[0].gain_treasure(foot)
    players[0].character = ItemInPlay(_ref("isaac", ISAAC), eternal=True)
    players[1].hand.append(dime)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=[
            _ref(f"penny-{index}", LOOT_COIN) for index in range(3 * seat_count + 2)
        ],
        treasure_cards=[],
        monster_cards=[_ref("gaper", CURSED_GAPER)],
        monster_slot_count=1,
        rng=RNG(seed=0),
        check_conservation=True,
    )
    reach_action(game)
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == active
    history = []

    def step(actor, command):
        assert game.acting_seat == actor
        assert command in [
            action.command for action in game.get_legal_actions(actor=actor)
        ]
        result = game.step(command, actor=actor)
        history.append((actor, command, result.events))
        return result.events

    def passes(order):
        events = []
        for actor in order:
            events.extend(step(actor, PassPriority()))
        assert [
            event.player_id for event in events if isinstance(event, PriorityPassed)
        ] == list(order)
        return events

    # Charge was earned on the responder's preceding turn.
    passes(active_first[:-1])
    step(responder, ActivateCharacterAbility())
    passes(seats)
    step(active, PlayLoot(dime))
    outer = game.stack.top().stack_id
    passes(active_first[:-1])
    assert game.priority.passed == set(active_first[:-1])
    step(responder, PlayLoot(rune))
    assert game.acting_seat == responder and not game.priority.passed
    passes(seats)
    (die,) = game.pending_rolls()
    assert die.roller == responder and die.value == 3
    assert game.acting_seat == responder and not game.priority.passed

    step(responder, ActivateItem(foot.instance_id, RollTarget(die.stack_id)))
    passes(seats)
    choice = game.pending_decision
    assert choice.owner_id == responder
    command = ChooseTarget(choice.decision_id, RollTarget(die.stack_id, 1))
    assert game.get_legal_actions(actor=active) == []
    rng_before = game.rng._r.getstate()
    priority_before = game.priority.snapshot()
    with pytest.raises(ValueError):
        game.step(command, actor=active)
    assert game.pending_decision == choice
    assert game.rng._r.getstate() == rng_before
    assert game.priority.snapshot() == priority_before
    step(responder, command)
    assert game.pending_decision is None
    assert game.pending_rolls()[0].value == 4
    after = _digest(_summary(game))
    with pytest.raises(ValueError):
        game.step(command, actor=responder)
    assert _digest(_summary(game)) == after

    events = passes(active_first)
    finals = [event for event in events if isinstance(event, RollFinalized)]
    assert [(event.stack_id, event.value, event.roller) for event in finals] == [
        (die.stack_id, 4, responder)
    ]
    trigger = game.stack.top()
    assert trigger.metadata.kind is StackKind.TRIGGERED_ABILITY
    assert trigger.context.triggering_event == finals[0]
    assert trigger.controller_id == active and not game.priority.passed
    assert game.zones.loot_discard.cards.count(rune) == 1

    events = passes(active_first)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [trigger.stack_id]
    assert game.zones.monster_slots.get(0).attack_bonus == 1
    assert game.stack.top().stack_id == outer
    events = passes(active_first)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [outer]
    assert game.zones.monster_slots.get(0).attack_bonus == 1
    assert game.zones.loot_discard.cards == [rune, dime]
    assert game.stack.empty() and not game.execution_frames()
    game.assert_card_conservation()
    return tuple(history), _digest(_summary(game))


@pytest.mark.parametrize("seat_count", [2, 3, 4])
def test_off_turn_response_resets_passes_and_resumes_once(monkeypatch, seat_count):
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 3)
    assert _play_timing_scenario(seat_count) == _play_timing_scenario(seat_count)
