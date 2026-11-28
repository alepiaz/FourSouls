"""V2 Demo Pack: printed Clotty behavior through public game commands."""
from __future__ import annotations

from foursouls.cards.characters import ISAAC, MAGDALENE
from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import CLOTTY
from foursouls.engine.events import CoinsGained, MonsterDied, SoulGranted
from foursouls.engine.rng import RNG
from foursouls.model.commands import AttackMonster, PassPriority, RollCombat
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game


def _step(game, command):
    """Select the requested command from the referee's public legal actions."""
    return game.step(next(a.command for a in game.get_legal_actions()
                          if a.command == command))


def _clotty_game():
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
            CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(7)
        ],
        treasure_cards=[],
        monster_cards=[
            CardRef(InstanceId(f"clotty-{i}"), CLOTTY) for i in range(2)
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
    game, attacker, opponent = _clotty_game()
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
    game, attacker, opponent = _clotty_game()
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
