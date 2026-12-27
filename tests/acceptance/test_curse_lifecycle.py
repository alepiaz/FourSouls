"""R22.1 curse entry and owner death through the public referee."""

import pytest

from foursouls.cards.loot import GOLD_BOMB_BANG_BANG
from foursouls.cards.monsters import FLY, MONSTRO
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import DeathPenaltyPaid, DestructionCommitted, PlayerDied
from foursouls.engine.rng import RNG
from foursouls.model.commands import AttackMonsterDeck, PlaceRevealedMonster, PlayLoot
from foursouls.model.decisions import BindingStage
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


def _grant_curse(*, refill_from: CardId | None = None):
    active = PlayerState(PlayerId("P1"), 2, 2)
    opponent = PlayerState(PlayerId("P2"), 2, 2)
    soul = CardRef(InstanceId("soul"), MONSTRO)
    opponent.souls.extend([CardRef(InstanceId("other-soul"), MONSTRO), soul])
    curse = CardRef(InstanceId("curse"), CardId("CURSE_OF_LOSS"))
    first = CardRef(InstanceId("first"), refill_from or FLY)
    replacement = CardRef(InstanceId("replacement"), MONSTRO)
    monsters = [first, curse]
    if refill_from == FLY:
        monsters.append(replacement)
    game = setup_game(
        GameState.from_players([active, opponent]),
        loot_cards=[
            CardRef(InstanceId(f"bomb-{i}"), GOLD_BOMB_BANG_BANG) for i in range(7)
        ],
        treasure_cards=[],
        monster_cards=monsters,
        rng=RNG(seed=10 if refill_from else 0),
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    if refill_from is not None:
        _step(game, PlayLoot(card_ref=active.hand[0], target=game.monster_target(0)))
        pass_cycle(game)
        pass_cycle(game)
        pass_death(game)
    else:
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
    occupant = game.zones.monster_slots.get(0)
    if refill_from is None:
        assert occupant.card_ref == first
    elif refill_from == FLY:
        assert occupant.card_ref == replacement
    else:
        assert occupant is None
        assert first in active.souls
    assert curse not in game.zones.monster_discard.cards
    shown = game.observe(active.player_id).players[1].curses[0]
    assert shown.ref == curse
    assert shown.instructions[0].startswith("Curse:")
    assert not any("Base HP" in line for line in shown.instructions)
    return game, active, opponent, curse, soul


def test_curse_of_loss_ignores_the_death_of_another_player():
    game, active, opponent, curse, _ = _grant_curse()
    souls = list(opponent.souls)
    _step(game, PlayLoot(card_ref=active.hand[0], target=PlayerTarget(PlayerId("P1"))))
    events = [*pass_cycle(game).events, *pass_cycle(game).events, *pass_death(game)]
    assert [e.player_id for e in events if isinstance(e, PlayerDied)] == ["P1"]
    assert game.pending_decision is None and game.stack.empty()
    assert (opponent.souls, opponent.curses) == (souls, [curse])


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
    decision = game.pending_decision
    assert decision.owner_id == opponent.player_id
    assert decision.stage is BindingStage.PRE_STACK
    assert all(
        entry.context.ability_id != "curse_of_loss_destroy_soul"
        for entry in game.stack.items()
    )
    actions = game.get_legal_actions()
    assert len(actions) == 2
    command = next(a.command for a in actions if a.command.target.card_ref == soul)
    events.extend(game.step(command, actor=opponent.player_id).events)
    assert game.stack.top().context.ability_id == top
    assert soul in opponent.souls
    events.extend(pass_cycle(game).events)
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
    assert opponent.curses == []
    assert opponent.souls == [CardRef(InstanceId("other-soul"), MONSTRO)]
    assert game.zones.monster_discard.cards.count(curse) == 1
    assert not game.event_dispatcher.subscriptions_for(PlayerDied)
    game.assert_card_conservation()


@pytest.mark.parametrize("refill_from", [FLY, CardId("LITTLE_HORN")])
def test_curse_refill_replays_with_the_same_public_view_and_physical_locations(
    refill_from,
):
    def run():
        game, active, *_ = _grant_curse(refill_from=refill_from)
        game.assert_card_conservation()
        return game.observe(active.player_id), tuple(physical_locations(game))

    assert run() == run()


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
