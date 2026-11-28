"""V2 Demo Pack: printed card behavior through public game commands."""
from __future__ import annotations

import pytest

from foursouls.cards.characters import ISAAC, MAGDALENE
from foursouls.cards.loot import BUTTER_BEAN, DIME, LOOT_COIN
from foursouls.cards.monsters import CLOTTY, DIP, PALE_FATTY, RED_HOST
from foursouls.engine.events import (
    CoinsGained, MonsterDied, SoulGranted, StackItemCancelled,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility, AttackMonster, PassPriority, PlayLoot, RollCombat,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.target import StackItemTarget
from foursouls.rulesets.common.setup import setup_game


def _step(game, command):
    """Select the requested command from the referee's public legal actions."""
    return game.step(next(a.command for a in game.get_legal_actions()
                          if a.command == command))


def _card_game(monster_id=CLOTTY, *, loot_ids=(LOOT_COIN,) * 7):
    players = [
        PlayerState(
            player_id=PlayerId(f"P{i}"),
            max_hp=2,
            hp=2,
            character=ItemInPlay(CardRef(InstanceId(f"char-{i}"), card_id)),
        )
        for i, card_id in enumerate((ISAAC, MAGDALENE), start=1)
    ]
    state = GameState.from_players(players)
    game = setup_game(
        state,
        loot_cards=[
            CardRef(InstanceId(f"loot-{i}"), card_id)
            for i, card_id in enumerate(loot_ids)
        ],
        treasure_cards=[],
        monster_cards=[
            CardRef(InstanceId(f"monster-{i}"), monster_id) for i in range(2)
        ],
        rng=RNG(seed=0),
        monster_slot_count=1,
    )
    assert game.state.phase == Phase.START
    for _ in players:
        _step(game, PassPriority())
    assert game.state.phase == Phase.ACTION
    assert game.stack.empty()
    return game, players[0], players[1]


def test_clotty_takes_two_hits_and_pays_four_cents_once(monkeypatch):
    game, attacker, opponent = _card_game()
    monster = game.zones.monster_slots.get(0)
    assert monster is not None and monster.card_ref.card_id == CLOTTY
    assert monster.current_hp == 2
    replacement_ref = game.zones.monster_deck.cards[-1]
    rolls = iter((3, 6))  # Exact evasion threshold, then another ordinary hit.
    monkeypatch.setattr(RNG, "roll_d6", lambda self: next(rolls))
    assert attacker.attack == 1 and attacker.attack_bonus == 0
    cents_before = attacker.cents
    opponent_cents = opponent.cents

    _step(game, AttackMonster(slot_index=0))
    first = _step(game, RollCombat()).events
    assert monster.current_hp == 1
    assert game.combat is not None
    assert game.zones.monster_slots.get(0) is monster
    assert attacker.cents == cents_before
    assert monster.card_ref not in game.zones.monster_discard.cards
    assert not any(isinstance(e, (MonsterDied, CoinsGained, SoulGranted))
                   for e in first)

    second = _step(game, RollCombat()).events
    assert game.combat is None
    assert RollCombat() not in game.legal_commands()
    assert attacker.cents == cents_before + 4
    assert opponent.cents == opponent_cents
    assert not attacker.souls and not opponent.souls
    assert game.zones.monster_discard.cards == [monster.card_ref]
    assert not any(isinstance(e, SoulGranted) for e in second)
    deaths = [e for e in second if isinstance(e, MonsterDied)]
    rewards = [e for e in second if isinstance(e, CoinsGained)]
    assert len(deaths) == len(rewards) == 1
    assert deaths[0].card_ref == monster.card_ref
    assert deaths[0].reward_coin == 4 and not deaths[0].had_soul
    assert rewards[0].player_id == attacker.player_id
    assert rewards[0].cents == 4 and rewards[0].reason == "monster_kill"
    replacement = game.zones.monster_slots.get(0)
    assert replacement is not None and replacement.card_ref == replacement_ref
    assert replacement.current_hp == 2
    assert game.zones.monster_deck.empty()


def test_clotty_miss_deals_one_damage_after_priority_passes(monkeypatch):
    game, attacker, opponent = _card_game()
    monster = game.zones.monster_slots.get(0)
    assert monster is not None
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 2)
    _step(game, AttackMonster(slot_index=0))
    _step(game, RollCombat())
    assert attacker.hp == 2
    assert monster.current_hp == 2
    assert not game.stack.empty()

    _step(game, PassPriority())
    assert attacker.hp == 2
    _step(game, PassPriority())
    assert attacker.hp == 1
    assert opponent.hp == 2
    assert monster.current_hp == 2
    assert game.combat is not None
    assert game.stack.empty()
    assert not game.zones.monster_discard.cards



@pytest.mark.parametrize("card_id,hp,evade,attack,reward", [
    (DIP, 1, 4, 1, 1),
    (PALE_FATTY, 4, 3, 1, 6),
    (RED_HOST, 2, 3, 2, 5),
])
def test_basic_monster_threshold_kill_and_reward(
    monkeypatch, card_id, hp, evade, attack, reward,
):
    game, attacker, opponent = _card_game(card_id)
    monster = game.zones.monster_slots.get(0)
    assert monster is not None
    assert monster.card_ref.card_id == card_id
    assert (monster.current_hp, monster.evade, monster.attack) == (hp, evade, attack)
    assert not monster.has_soul and monster.abilities == ()
    next_ref = game.zones.monster_deck.peek()
    rolls = iter([evade] * hp)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: next(rolls))
    before = attacker.cents
    other_before = opponent.cents

    _step(game, AttackMonster(slot_index=0))
    for remaining in range(hp - 1, -1, -1):
        events = _step(game, RollCombat()).events
        assert monster.current_hp == remaining
        if remaining:
            assert game.combat is not None
            assert attacker.cents == before
            assert not game.zones.monster_discard.cards
            assert not any(isinstance(e, (MonsterDied, CoinsGained)) for e in events)
        else:
            deaths = [e for e in events if isinstance(e, MonsterDied)]
            gains = [e for e in events if isinstance(e, CoinsGained)]
            assert len(deaths) == len(gains) == 1
            assert deaths[0].card_ref == monster.card_ref
            assert gains[0].player_id == attacker.player_id
            assert gains[0].cents == reward

    assert game.combat is None
    assert attacker.cents == before + reward
    assert opponent.cents == other_before
    assert not attacker.souls and not opponent.souls
    assert not any(isinstance(e, SoulGranted) for e in events)
    assert game.zones.monster_discard.cards == [monster.card_ref]
    replacement = game.zones.monster_slots.get(0)
    assert replacement is not None and replacement.card_ref == next_ref
    assert replacement.current_hp == hp
    assert game.zones.monster_deck.empty()


@pytest.mark.parametrize("card_id,evade,attack", [
    (DIP, 4, 1),
    (PALE_FATTY, 3, 1),
    (RED_HOST, 3, 2),
])
def test_basic_monster_miss_damage(monkeypatch, card_id, evade, attack):
    game, attacker, opponent = _card_game(card_id)
    monster = game.zones.monster_slots.get(0)
    assert monster is not None
    initial_hp = monster.current_hp
    monkeypatch.setattr(RNG, "roll_d6", lambda self: evade - 1)
    _step(game, AttackMonster(slot_index=0))
    _step(game, RollCombat())
    assert attacker.hp == 2
    assert monster.current_hp == initial_hp
    _step(game, PassPriority())
    assert attacker.hp == 2
    _step(game, PassPriority())
    assert attacker.hp == 2 - attack
    assert opponent.hp == 2
    assert monster.current_hp == initial_hp
    assert not game.zones.monster_discard.cards
    assert (game.combat is None) == (attack == 2)


def _pass_round(game):
    events = []
    for _ in game.state.turn_order:
        events.extend(_step(game, PassPriority()).events)
    return events


def test_dime_resolves_once_and_discards():
    game, player, opponent = _card_game(loot_ids=(DIME,) * 7)
    dime = player.hand[0]
    before = player.cents
    other_before = opponent.cents
    _step(game, PlayLoot(card_ref=dime))
    assert dime not in player.hand
    assert game.state.turn_flags.loot_plays_used == 1
    assert player.cents == before
    assert dime not in game.zones.loot_discard.cards
    _pass_round(game)
    assert player.cents == before + 10
    assert opponent.cents == other_before
    assert game.zones.loot_discard.cards == [dime]
    assert game.stack.empty()
    _pass_round(game)
    assert player.cents == before + 10
    assert game.zones.loot_discard.cards == [dime]


def test_cancelled_dime_pays_nothing_and_discards_once():
    # With seed 0, setup deals indices 6, 3, 5 to P1; 0, 1, 2 to P2.
    game, player, opponent = _card_game(
        loot_ids=(BUTTER_BEAN, LOOT_COIN, LOOT_COIN,
                  DIME, LOOT_COIN, DIME, DIME),
    )
    dime = next(ref for ref in player.hand if ref.card_id == DIME)
    bean = next(ref for ref in opponent.hand if ref.card_id == BUTTER_BEAN)
    before = player.cents
    other_before = opponent.cents
    _step(game, PlayLoot(card_ref=dime))
    target = StackItemTarget(stack_id=game.stack.top().stack_id)
    _step(game, PassPriority())
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    _step(game, PassPriority())
    assert game.priority.current() == opponent.player_id
    _step(game, PlayLoot(card_ref=bean, target=target))
    events = _pass_round(game)
    assert any(isinstance(e, StackItemCancelled) for e in events)
    assert game.stack.empty()
    assert player.cents == before
    assert opponent.cents == other_before
    assert game.state.turn_flags.loot_plays_used == 1
    assert game.state.turn_flags.extra_loot_plays[str(opponent.player_id)] == 0
    assert dime not in player.hand and bean not in opponent.hand
    assert game.zones.loot_discard.cards.count(dime) == 1
    assert game.zones.loot_discard.cards.count(bean) == 1
    assert len(game.zones.loot_discard.cards) == 2


def test_off_turn_dime_rewards_its_controller():
    game, player, opponent = _card_game(loot_ids=(DIME,) * 7)
    dime = opponent.hand[0]
    before = player.cents
    other_before = opponent.cents
    _step(game, PassPriority())
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    _step(game, PassPriority())
    assert game.priority.current() == opponent.player_id
    _step(game, PlayLoot(card_ref=dime))
    _pass_round(game)
    assert player.cents == before
    assert opponent.cents == other_before + 10
    assert game.state.turn_flags.loot_plays_used == 0
    assert game.state.turn_flags.extra_loot_plays[str(opponent.player_id)] == 0
    assert game.zones.loot_discard.cards == [dime]
