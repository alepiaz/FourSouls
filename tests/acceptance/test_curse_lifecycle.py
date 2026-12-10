"""R22.1 curse entry and owner death through the public referee."""

import pytest

from foursouls.cards.loot import GOLD_BOMB_BANG_BANG
from foursouls.cards.monsters import FLY, MONSTRO
from foursouls.engine.events import DeathPenaltyPaid, DestructionCommitted, PlayerDied
from foursouls.engine.rng import RNG
from foursouls.model.commands import AttackMonsterDeck, PlaceRevealedMonster, PlayLoot
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import PlayerTarget
from foursouls.rulesets.common.curses import CurseMovement
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_event_order,
    pass_cycle,
    pass_death,
    reach_action,
)


def _step(game, command):
    action = next(a for a in game.get_legal_actions() if a.command == command)
    return game.step(action.command, actor=game.acting_seat)


def _grant_curse():
    active = PlayerState(PlayerId("P1"), 2, 2)
    opponent = PlayerState(PlayerId("P2"), 2, 2)
    soul = CardRef(InstanceId("soul"), MONSTRO)
    opponent.souls.append(soul)
    curse = CardRef(InstanceId("curse"), CardId("CURSE_OF_LOSS"))
    fly = CardRef(InstanceId("fly"), FLY)
    game = setup_game(
        GameState.from_players([active, opponent]),
        loot_cards=[
            CardRef(InstanceId(f"bomb-{i}"), GOLD_BOMB_BANG_BANG) for i in range(7)
        ],
        treasure_cards=[],
        monster_cards=[fly, curse],
        rng=RNG(seed=0),
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    choose_attack(game, AttackMonsterDeck())
    _step(game, PlaceRevealedMonster(0))
    assert game.stack.top().context.ability_id == "curse_entry"
    pass_cycle(game)
    assert game.pending_decision.owner_id == active.player_id
    command = next(
        action.command
        for action in game.get_legal_actions()
        if action.command.target == PlayerTarget(opponent.player_id)
    )
    decision = game.pending_decision
    assert game.get_legal_actions(actor=opponent.player_id) == []
    with pytest.raises(ValueError, match="authorized acting seat"):
        game.step(command, actor=opponent.player_id)
    assert game.pending_decision == decision
    game.step(command, actor=active.player_id)
    assert opponent.curses == [curse]
    assert game.zones.monster_slots.get(0).card_ref == fly
    assert curse not in game.zones.monster_discard.cards
    assert game.observe(active.player_id).players[1].curses[0].ref == curse
    return game, active, opponent, curse, soul


@pytest.mark.parametrize("top", ["curse_discard", "curse_of_loss_destroy_soul"])
def test_curse_of_loss_discards_and_destroys_soul_before_penalty(top):
    game, active, opponent, curse, soul = _grant_curse()
    events = list(
        _step(
            game,
            PlayLoot(card_ref=active.hand[0], target=PlayerTarget(opponent.player_id)),
        ).events
    )
    events.extend(pass_cycle(game).events)
    events.extend(pass_cycle(game).events)
    events.extend(pass_death(game))
    other = "curse_of_loss_destroy_soul" if top == "curse_discard" else "curse_discard"
    events.extend(choose_event_order(game, first=other).events)
    assert game.stack.top().context.ability_id == top
    events.extend(pass_cycle(game).events)
    if game.pending_decision is None:
        events.extend(pass_cycle(game).events)
    assert game.pending_decision.owner_id == opponent.player_id
    command = game.get_legal_actions()[0].command
    events.extend(game.step(command, actor=opponent.player_id).events)
    if game.stack.top() is not None:
        events.extend(pass_cycle(game).events)
    events.extend(pass_death(game))
    (destroyed,) = [
        i
        for i, ev in enumerate(events)
        if isinstance(ev, DestructionCommitted) and ev.card_ref == soul
    ]
    assert destroyed < next(
        i for i, ev in enumerate(events) if isinstance(ev, DeathPenaltyPaid)
    )
    assert opponent.curses == opponent.souls == []
    assert game.zones.monster_discard.cards.count(curse) == 1
    assert not game.event_dispatcher.subscriptions_for(PlayerDied)
    game.assert_card_conservation()


def test_transfer_rebinds_exact_curse_and_invalidates_old_incarnation():
    game, active, opponent, curse, _ = _grant_curse()
    old = game.zone_identities.active_source(curse, zone="curse")
    transfer = CurseMovement(game, old, active.player_id)
    assert transfer.validate(game.state)
    transfer.apply(game.state)
    assert active.curses == [curse]
    assert opponent.curses == []
    assert not transfer.validate(game.state)
    assert game.zone_identities.active_source(curse, zone="curse") != old
    subs = game.event_dispatcher.subscriptions_for(PlayerDied)
    assert len(subs) == 2
    assert all(sub.ability.controller_id == active.player_id for sub in subs)
    game.assert_card_conservation()
