"""V2 Demo Pack: printed card behavior through public game commands."""

from __future__ import annotations

from dataclasses import replace

import pytest

from foursouls.cards.characters import ISAAC, MAGDALENE
from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    DIME,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
    TWO_CENTS,
)
from foursouls.cards.monsters import (
    BONY,
    CLOTTY,
    CURSED_CHEST,
    DEATH,
    DINGA_V1,
    DIP,
    FLY,
    GAPER,
    HEADLESS_HORSEMAN,
    HOLY_DINGA,
    MEGA_FATTY,
    MONSTRO,
    PALE_FATTY,
    RED_HOST,
    THE_DUKE_OF_FLIES,
    WE_NEED_TO_GO_DEEPER,
    WIZOOB,
)
from foursouls.cards.treasures import DRY_BABY, MAMA_MEGA, THE_D6, YUM_HEART
from foursouls.cli.menus import build_menu
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CardDiscarded,
    CardDrawn,
    CardsWouldBeDrawn,
    CardWouldBeDestroyed,
    CoinsGained,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    CombatEntered,
    CombatRollResult,
    DamageDealt,
    DamageWouldBeDealt,
    DeathPenaltyPaid,
    DestructionCommitted,
    EffectFizzled,
    EventEntered,
    LootPlayed,
    MonsterDeathWouldOccur,
    MonsterDied,
    MonsterEnteredActiveSlot,
    MonsterRewardsGained,
    PlayerDied,
    PreventionGranted,
    PreventionWouldBeGranted,
    PriorityPassed,
    RewardDrawShortfall,
    RollFinalized,
    SoulGranted,
    StackItemCancelled,
    StackItemPushed,
    StackItemResolved,
    TreasureWouldBeAcquired,
)
from foursouls.engine.rng import RNG
from foursouls.model.abilities import AbilityDefinition, PreventEventEffect
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    DeclareAttack,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
    RollCombat,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.model.stack_metadata import (
    ActivationMode,
    StackKind,
    StackMetadata,
    StackSourceKind,
)
from foursouls.model.target import (
    HandCardTarget,
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.effects import CancelStackItemEffect
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_event_order,
    complete_turn,
    decline_pile_choice,
    pass_death,
    pass_die,
    reach_action,
    roll_and_pass,
)


def _step(game, command):
    """Select the requested command from the referee's public legal actions."""
    return game.step(
        next(a.command for a in game.get_legal_actions() if a.command == command)
    )


def _card_game(
    monster_id=CLOTTY, *, loot_ids=(LOOT_COIN,) * 7, monster_ids=None, treasure_ids=()
):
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
        treasure_cards=[
            CardRef(InstanceId(f"treasure-{i}"), card_id)
            for i, card_id in enumerate(treasure_ids)
        ],
        monster_cards=[
            CardRef(InstanceId(f"monster-{i}"), card_id)
            for i, card_id in enumerate(
                monster_ids if monster_ids is not None else (monster_id,) * 2
            )
        ],
        rng=RNG(seed=0),
        monster_slot_count=1,
        check_conservation=True,
    )
    assert game.state.phase == Phase.START
    assert game.stack.empty()
    reach_action(game)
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

    choose_attack(game, AttackMonster(slot_index=0))
    first = roll_and_pass(game).events
    assert monster.current_hp == 1
    assert game.combat is not None
    assert game.zones.monster_slots.get(0) is monster
    assert attacker.cents == cents_before
    assert monster.card_ref not in game.zones.monster_discard.cards
    assert not any(
        isinstance(e, (MonsterDied, CoinsGained, SoulGranted)) for e in first
    )

    second = roll_and_pass(game).events
    assert game.combat is None
    assert RollCombat() not in game.legal_commands()
    assert attacker.cents == cents_before + 4
    assert opponent.cents == opponent_cents
    assert not attacker.souls and not opponent.souls
    assert game.zones.monster_discard.empty()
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
    assert game.zones.monster_deck.cards == [monster.card_ref]


def test_clotty_miss_deals_one_damage_after_priority_passes(monkeypatch):
    game, attacker, opponent = _card_game()
    monster = game.zones.monster_slots.get(0)
    assert monster is not None
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 2)
    choose_attack(game, AttackMonster(slot_index=0))
    roll_and_pass(game)
    assert attacker.hp == 2
    assert monster.current_hp == 2
    assert not game.stack.empty()
    miss = game.stack.top()
    assert miss.controller_id == attacker.player_id
    assert miss.metadata == StackMetadata(
        StackKind.COMBAT_DAMAGE,
        StackSourceKind.MONSTER,
        monster.card_ref,
        zone_entry_id=monster.zone_entry_id,
    )

    _step(game, PassPriority())
    assert attacker.hp == 2
    _step(game, PassPriority())
    assert attacker.hp == 1
    assert opponent.hp == 2
    assert monster.current_hp == 2
    assert game.combat is not None
    assert game.stack.empty()
    assert not game.zones.monster_discard.cards


@pytest.mark.parametrize(
    "card_id,hp,evade,attack,reward",
    [
        (DIP, 1, 4, 1, 1),
        (PALE_FATTY, 4, 3, 1, 6),
        (RED_HOST, 2, 3, 2, 5),
    ],
)
def test_basic_monster_threshold_kill_and_reward(
    monkeypatch,
    card_id,
    hp,
    evade,
    attack,
    reward,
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

    choose_attack(game, AttackMonster(slot_index=0))
    for remaining in range(hp - 1, -1, -1):
        events = roll_and_pass(game).events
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
    assert game.zones.monster_discard.empty()
    replacement = game.zones.monster_slots.get(0)
    assert replacement is not None and replacement.card_ref == next_ref
    assert replacement.current_hp == hp
    assert game.zones.monster_deck.cards == [monster.card_ref]


@pytest.mark.parametrize(
    "card_id,evade,attack",
    [
        (DIP, 4, 1),
        (PALE_FATTY, 3, 1),
        (RED_HOST, 3, 2),
    ],
)
def test_basic_monster_miss_damage(monkeypatch, card_id, evade, attack):
    game, attacker, opponent = _card_game(card_id)
    monster = game.zones.monster_slots.get(0)
    assert monster is not None
    initial_hp = monster.current_hp
    monkeypatch.setattr(RNG, "roll_d6", lambda self: evade - 1)
    choose_attack(game, AttackMonster(slot_index=0))
    roll_and_pass(game)
    assert attacker.hp == 2
    assert monster.current_hp == initial_hp
    _step(game, PassPriority())
    assert attacker.hp == 2
    _step(game, PassPriority())
    assert attacker.hp == 2 - attack
    assert opponent.hp == 2
    assert monster.current_hp == initial_hp
    assert not game.zones.monster_discard.cards
    pass_death(game)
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
        loot_ids=(BUTTER_BEAN, LOOT_COIN, LOOT_COIN, DIME, LOOT_COIN, DIME, DIME),
    )
    dime = next(ref for ref in player.hand if ref.card_id == DIME)
    bean = next(ref for ref in opponent.hand if ref.card_id == BUTTER_BEAN)
    before = player.cents
    other_before = opponent.cents
    _step(game, PlayLoot(card_ref=dime))
    target = StackItemTarget(stack_id=game.stack.top().stack_id)
    _step(game, PassPriority())
    opponent.character.untap()  # Charged during an earlier turn in this fixture.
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
    opponent.character.untap()  # Charged during an earlier turn in this fixture.
    _step(game, ActivateCharacterAbility())
    character_entry = game.stack.top()
    assert character_entry.controller_id == opponent.player_id
    assert character_entry.metadata == StackMetadata(
        StackKind.ACTIVATED_ABILITY,
        StackSourceKind.CHARACTER,
        opponent.character.card_ref,
        zone_entry_id="char-2:character:1",
        ability_id="tap",
        ability_instance_id="char-2:character:1:tap",
        activation_mode=ActivationMode.TAP,
    )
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


def _assert_unique_boss_destination(game, boss_ref, player, opponent, events, before):
    """A killed physical boss is a soul, never also a discarded monster."""
    assert player.souls == [boss_ref]
    soul_source = game.zone_identities.active_source(boss_ref, zone="soul")
    assert soul_source is not None
    assert game.zone_identities.active_source(boss_ref, zone="monster_slot") is None
    assert not opponent.souls
    assert boss_ref not in game.zones.monster_discard.cards
    assert boss_ref not in game.zones.monster_deck.cards
    assert all(
        m is None or m.card_ref != boss_ref for m in game.zones.monster_slots.slots
    )
    assert all(
        m.card_ref != boss_ref
        for pile in game.zones.monster_slots.covered
        for m in pile
    )
    assert player.cents == before + 6
    deaths = [e for e in events if isinstance(e, MonsterDied)]
    souls = [e for e in events if isinstance(e, SoulGranted)]
    rewards = [e for e in events if isinstance(e, CoinsGained)]
    assert len(deaths) == len(souls) == len(rewards) == 1
    assert deaths[0].card_ref == souls[0].card_ref == boss_ref
    assert deaths[0].had_soul
    assert souls[0].player_id == rewards[0].player_id == player.player_id
    assert rewards[0].cents == 6


@pytest.mark.parametrize("covered", [False, True])
def test_monstro_combat_kill_has_unique_soul_destination(monkeypatch, covered):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    game, player, opponent = _card_game(
        monster_ids=(FLY, MONSTRO, FLY) if covered else (FLY, MONSTRO),
    )
    if covered:
        previous = game.zones.monster_slots.get(0)
        choose_attack(game, AttackMonsterDeck())
        _step(game, PlaceRevealedMonster(0))
    else:
        previous = None
        choose_attack(game, AttackMonster(0))
    boss = game.zones.monster_slots.get(0)
    assert boss.card_ref.card_id == MONSTRO
    replacement_ref = game.zones.monster_deck.peek()
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 4)
    before, other_before = player.cents, opponent.cents
    for hp in (3, 2, 1):
        roll_and_pass(game)
        assert boss.current_hp == hp
        assert not player.souls and player.cents == before
    events = roll_and_pass(game).events
    _assert_unique_boss_destination(
        game, boss.card_ref, player, opponent, events, before
    )
    assert game.combat is None
    assert opponent.cents == other_before
    assert not game.zones.monster_discard.cards
    replacement = game.zones.monster_slots.get(0)
    assert replacement.card_ref.card_id == FLY
    assert [e.card_ref for e in events if isinstance(e, MonsterEnteredActiveSlot)] == [
        replacement.card_ref,
    ]
    if covered:
        assert replacement is previous
        assert game.zones.monster_deck.cards == [replacement_ref]
    else:
        assert replacement.card_ref == replacement_ref
        assert game.zones.monster_deck.empty()


def test_off_turn_bomb_kills_monstro_and_rewards_active_player(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    game, player, opponent = _card_game(
        monster_ids=(FLY, MONSTRO),
        loot_ids=(
            LOOT_COIN,
            BOMB_BANG,
            LOOT_COIN,
            LOOT_COIN,
            GOLD_BOMB_BANG_BANG,
            LOOT_COIN,
            LOOT_COIN,
        ),
    )
    boss = game.zones.monster_slots.get(0)
    replacement_ref = game.zones.monster_deck.peek()
    assert boss.card_ref.card_id == MONSTRO
    gold_bomb = next(c for c in player.hand if c.card_id == GOLD_BOMB_BANG_BANG)
    bomb = next(c for c in opponent.hand if c.card_id == BOMB_BANG)
    before, other_before = player.cents, opponent.cents
    _step(game, PlayLoot(card_ref=gold_bomb, target=game.monster_target(0)))
    _pass_round(game)
    _pass_round(game)
    assert boss.current_hp == 1
    assert not player.souls and player.cents == before
    assert game.combat is None

    _step(game, PassPriority())
    opponent.character.untap()  # Charged during an earlier turn in this fixture.
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    _step(game, PassPriority())
    assert game.priority.current() == opponent.player_id
    _step(game, PlayLoot(card_ref=bomb, target=game.monster_target(0)))
    assert game.stack.top().metadata == StackMetadata(
        StackKind.LOOT_PLAY, StackSourceKind.LOOT, bomb
    )
    _pass_round(game)
    events = _pass_round(game)
    events.extend(pass_death(game))
    _assert_unique_boss_destination(
        game, boss.card_ref, player, opponent, events, before
    )
    assert opponent.cents == other_before
    assert game.combat is None
    assert not game.zones.monster_discard.cards
    assert game.zones.monster_slots.get(0).card_ref == replacement_ref
    assert game.zones.monster_deck.empty()
    assert [e.card_ref for e in events if isinstance(e, MonsterEnteredActiveSlot)] == [
        replacement_ref,
    ]
    assert game.zones.loot_discard.cards == [gold_bomb, bomb]


@pytest.mark.parametrize(
    ("choose_opponent", "loot_supply", "loot_reward"),
    [(True, 18, 3), (False, 18, 3), (True, 12, 2)],
)
def test_wizoob_death_choices_resolve_before_loot_and_refill(
    monkeypatch, choose_opponent, loot_supply, loot_reward
):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    game, active, opponent = _card_game(
        monster_ids=(FLY, FLY, WIZOOB, MONSTRO, MONSTRO),
        loot_ids=(GOLD_BOMB_BANG_BANG,) * loot_supply,
    )
    for _ in range(2):
        complete_turn(game)
        reach_action(game)
        assert game.state.active_player_id == opponent.player_id
        boss = game.zones.monster_slots.get(0)
        choose_attack(
            game, AttackMonster(0), submit=lambda command: _step(game, command)
        )
        for _ in range(boss.base_hp):
            roll_and_pass(game)
        assert boss.card_ref in opponent.souls
        assert game.pending_decision is None
        complete_turn(game)
        reach_action(game)

    wizoob = game.zones.monster_slots.get(0)
    refill = game.zones.monster_deck.peek()
    assert wizoob.card_ref.card_id == WIZOOB
    assert game.state.active_player_id == active.player_id
    hand = set(active.hand)
    bomb = next(ref for ref in opponent.hand if ref.card_id == GOLD_BOMB_BANG_BANG)
    opponent_hand = [ref for ref in opponent.hand if ref != bomb]
    _step(game, PassPriority())
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    _step(game, PassPriority())
    _step(game, PlayLoot(card_ref=bomb, target=game.monster_target(0)))
    events = _pass_round(game)
    events.extend(_pass_round(game))
    events.extend(pass_death(game))

    placement = game.pending_decision
    assert placement.owner_id == active.player_id
    assert game.get_legal_actions(actor=opponent.player_id) == []
    target = opponent if choose_opponent else active
    choose_player = ChooseTarget(placement.decision_id, PlayerTarget(target.player_id))
    assert choose_player in game.legal_commands(actor=active.player_id)
    game.step(choose_player, actor=active.player_id)
    events.extend(_pass_round(game))
    if choose_opponent:
        resolution = game.pending_decision
        assert resolution.owner_id == opponent.player_id
        assert game.get_legal_actions(actor=active.player_id) == []
        assert game.zones.monster_slots.get(0) is None
        assert set(active.hand) == hand
        assert len(resolution.candidates) == 2
        choice = resolution.candidates[-1]
        choose_soul = ChooseTarget(resolution.decision_id, choice)
        with pytest.raises(ValueError):
            game.step(choose_soul, actor=active.player_id)
        assert choose_soul in game.legal_commands(actor=opponent.player_id)
        events.extend(game.step(choose_soul, actor=opponent.player_id).events)
        assert choice.card_ref not in opponent.souls
        assert game.zones.monster_discard.cards.count(choice.card_ref) == 1
        with pytest.raises(ValueError):
            game.step(choose_soul, actor=opponent.player_id)
    else:
        assert len(opponent.souls) == 2

    assert game.pending_decision is None
    assert len(set(active.hand) - hand) == loot_reward
    shortfalls = [event for event in events if isinstance(event, RewardDrawShortfall)]
    if loot_reward < 3:
        assert shortfalls == [
            RewardDrawShortfall(
                player_id=active.player_id,
                source_card_ref=wizoob.card_ref,
                deck="loot",
                requested=3,
                drawn=loot_reward,
            )
        ]
    else:
        assert not shortfalls
    assert opponent.hand == opponent_hand
    assert game.zones.monster_discard.cards.count(wizoob.card_ref) == 1
    assert game.zones.monster_slots.get(0).card_ref == refill
    stages = [
        type(event)
        for event in events
        if isinstance(
            event,
            (
                MonsterDied,
                DestructionCommitted,
                MonsterRewardsGained,
                MonsterEnteredActiveSlot,
            ),
        )
    ]
    expected = [MonsterDied]
    if choose_opponent:
        expected.append(DestructionCommitted)
    assert stages == [*expected, MonsterRewardsGained, MonsterEnteredActiveSlot]


def test_bony_trigger_captures_source_incarnation_and_controller(monkeypatch):
    game, player, _ = _card_game(BONY)
    monster = game.zones.monster_slots.get(0)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    choose_attack(game, AttackMonster(0))
    roll_and_pass(game)

    (trigger,) = game.stack.matching(kind=StackKind.TRIGGERED_ABILITY)
    assert trigger.controller_id == player.player_id
    assert trigger.metadata == StackMetadata(
        StackKind.TRIGGERED_ABILITY,
        StackSourceKind.MONSTER,
        monster.card_ref,
        zone_entry_id=monster.zone_entry_id,
        ability_id="bony_attack_bonus",
        ability_instance_id=f"{monster.zone_entry_id}:0:bony_attack_bonus",
    )
    (miss,) = game.stack.matching(kind=StackKind.COMBAT_DAMAGE)
    assert miss.metadata.zone_entry_id == trigger.metadata.zone_entry_id
    assert miss.stack_id < trigger.stack_id
    assert game.stack.top() == trigger
    game.assert_card_conservation()


def test_bomb_fizzles_after_higher_stack_entry_replaces_monster(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    game, player, opponent = _card_game(
        monster_ids=(FLY, CLOTTY),
        loot_ids=(
            LOOT_COIN,
            GOLD_BOMB_BANG_BANG,
            LOOT_COIN,
            LOOT_COIN,
            BOMB_BANG,
            LOOT_COIN,
            BOMB_BANG,
        ),
    )
    old = game.monster_target(0)
    assert old.zone_entry_id is not None  # Clotty has no subscribed abilities.
    bomb, spare_bomb = (ref for ref in player.hand if ref.card_id == BOMB_BANG)
    gold = next(ref for ref in opponent.hand if ref.card_id == GOLD_BOMB_BANG_BANG)

    _step(game, PassPriority())
    opponent.character.untap()  # Charged during an earlier turn in this fixture.
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    push = _step(game, PlayLoot(bomb, old))
    bomb_stack_id = next(
        e.stack_id for e in push.events if isinstance(e, StackItemPushed)
    )
    _step(game, PassPriority())
    _step(game, PlayLoot(gold, old))
    _pass_round(game)

    _pass_round(game)
    pass_death(game)
    replacement = game.zones.monster_slots.get(0)
    assert replacement.card_ref.card_id == FLY
    assert not old.matches(replacement)
    assert game.zone_identities.resolve(old.zone_entry_id) is None
    result = _pass_round(game)
    assert any(
        isinstance(e, EffectFizzled) and e.stack_id == bomb_stack_id for e in result
    )
    assert replacement.current_hp == replacement.base_hp
    assert game.zones.loot_discard.cards == [gold, bomb]
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    fresh = PlayLoot(spare_bomb, game.monster_target(0))
    assert fresh in game.legal_commands()
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(PlayLoot(spare_bomb, old))
    assert spare_bomb in player.hand
    game.assert_card_conservation()


def test_deck_event_covers_and_uncover_reregisters_same_bony(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    game, _, _ = _card_game(monster_ids=(WE_NEED_TO_GO_DEEPER, BONY))
    bony = game.zones.monster_slots.get(0)
    old = game.monster_target(0)
    subscriptions = game.event_dispatcher.subscriptions_for(CombatRollResult)
    assert [sub.zone_entry_id for sub in subscriptions] == [old.zone_entry_id]

    choose_attack(game, AttackMonsterDeck())
    _step(game, PlaceRevealedMonster(0))
    event = game.zones.monster_slots.get(0)
    event_entry = event.zone_entry_id
    assert event_entry is not None
    assert game.zone_identities.resolve(old.zone_entry_id) is None
    assert not game.event_dispatcher.subscriptions_for(CombatRollResult)

    choose_event_order(game)
    _pass_round(game)
    _pass_round(game)
    restored = game.monster_target(0)
    assert restored.card_ref == old.card_ref
    assert restored.zone_entry_id != old.zone_entry_id
    assert not old.matches(bony)
    assert restored.matches(bony)
    assert game.zone_identities.resolve(event_entry) is None
    assert [
        sub.zone_entry_id
        for sub in game.event_dispatcher.subscriptions_for(CombatRollResult)
    ] == [
        restored.zone_entry_id,
    ]
    game.assert_card_conservation()


def _run_integrated_demo(monkeypatch):
    """Exercise the real rules through legal commands, not effect calls."""
    # Fixed fixture draw order (top is last); no mutation of game zones.
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    game, player, opponent = _card_game(
        loot_ids=(LOOT_COIN,) * 6 + (DIME,),
        monster_ids=(DIP, WE_NEED_TO_GO_DEEPER, CLOTTY),
    )
    rolls = iter((3, 6))
    monkeypatch.setattr(RNG, "roll_d6", lambda self: next(rolls))
    trace = []

    def act(actor, command):
        assert game.acting_seat == actor
        assert command in [a.command for a in game.get_legal_actions(actor=actor)]
        events = game.step(command, actor=actor).events
        stack = tuple(
            (item.stack_id, item.controller_id, item.metadata)
            for item in game.stack.items()
        )
        trace.append((actor, command, events, stack))
        return events

    p1, p2 = player.player_id, opponent.player_id
    before, other_before = player.cents, opponent.cents
    dime = next(ref for ref in player.hand if ref.card_id == DIME)
    clotty = game.zones.monster_slots.get(0)
    assert clotty.card_ref.card_id == CLOTTY
    assert clotty.current_hp == 2
    dip, event = game.zones.monster_deck.cards

    events = act(p1, PlayLoot(card_ref=dime))
    assert [type(e) for e in events] == [LootPlayed, StackItemPushed]
    assert events[0].player_id == events[1].controller_id == p1
    dime_stack = events[1].stack_id
    assert game.stack.top().metadata == StackMetadata(
        StackKind.LOOT_PLAY, StackSourceKind.LOOT, dime
    )
    assert game.stack.top().metadata.holds_physical_card
    assert player.cents == before
    assert dime not in player.hand
    assert (f"stack[{dime_stack}].physical_loot", dime) in list(
        physical_locations(game)
    )
    events = act(p1, PassPriority())
    assert events == (PriorityPassed(player_id=p1),)
    assert player.cents == before and game.stack.top().stack_id == dime_stack
    events = act(p2, PassPriority())
    assert [type(e) for e in events] == [
        PriorityPassed,
        CoinsGained,
        CardDiscarded,
        StackItemResolved,
    ]
    assert events[0].player_id == p2
    assert events[1].cents == 10 and events[1].player_id == p1
    assert events[2].card_id == DIME and events[2].player_id == p1
    assert events[3].stack_id == dime_stack
    assert player.cents == before + 10
    assert game.zones.loot_discard.cards == [dime]
    assert game.stack.empty()

    act(p1, DeclareAttack())
    act(p1, PassPriority())
    act(p2, PassPriority())
    events = act(p1, AttackMonster(0))
    assert any(isinstance(e, CombatEntered) and e.attacker_id == p1 for e in events)
    act(p1, PassPriority())
    first = act(p2, PassPriority())
    assert not any(isinstance(e, CombatRollResult) for e in first)
    act(p1, PassPriority())
    first = act(p2, PassPriority())
    result = next(e for e in first if isinstance(e, CombatRollResult))
    assert (result.attacker_id, result.roll, result.is_hit) == (p1, 3, True)
    assert clotty.current_hp == 2
    act(p1, PassPriority())
    act(p2, PassPriority())
    assert clotty.current_hp == 1 and game.combat is not None
    assert player.cents == before + 10
    assert not game.zones.monster_discard.cards
    act(p1, PassPriority())
    act(p2, PassPriority())
    act(p1, PassPriority())
    second = act(p2, PassPriority())
    roll = next(e for e in second if isinstance(e, CombatRollResult))
    assert clotty.current_hp == 1
    act(p1, PassPriority())
    act(p2, PassPriority())
    assert clotty.current_hp == 0
    act(p1, PassPriority())
    second = act(p2, PassPriority())
    relevant = [
        e
        for e in second
        if isinstance(
            e,
            (MonsterDied, CoinsGained, EventEntered),
        )
    ]
    assert [type(e) for e in relevant] == [
        MonsterDied,
        CoinsGained,
        EventEntered,
    ]
    death, gain, entered = relevant

    def submitted(command):
        return act(p1, command)

    pushes = [
        e
        for e in choose_event_order(game, submit=submitted)
        if isinstance(e, StackItemPushed)
    ]
    assert len(pushes) == 2
    pushed = pushes[-1]
    assert (roll.attacker_id, roll.roll, roll.is_hit) == (p1, 6, True)
    assert death.card_ref == clotty.card_ref and death.attacker_id == p1
    assert gain.player_id == p1 and gain.cents == 4
    assert entered.card_ref == event and pushed.controller_id == p1
    assert game.stack.top().metadata == StackMetadata(
        StackKind.MONSTER_EVENT,
        StackSourceKind.MONSTER,
        event,
        ability_id="return_monsters",
        ability_instance_id=game.stack.top().context.ability_instance_id,
        zone_entry_id=game.zones.monster_slots.get(0).zone_entry_id,
    )
    assert not game.stack.top().metadata.holds_physical_card
    assert game.combat is None
    assert player.cents == before + 14 and opponent.cents == other_before
    assert not player.souls and not opponent.souls
    assert game.zones.monster_discard.cards == [clotty.card_ref]
    assert game.zones.monster_slots.get(0).card_ref == event
    assert game.zones.monster_deck.cards == [dip]
    assert game.state.turn_flags.attack_used
    assert AttackMonster(0) not in game.legal_commands()

    assert act(p1, PassPriority()) == (PriorityPassed(player_id=p1),)
    assert game.zones.monster_slots.get(0).card_ref == event
    assert game.stack.top().stack_id == pushed.stack_id
    act(p2, PassPriority())
    events = decline_pile_choice(game, submit=submitted)
    assert any(
        isinstance(e, StackItemResolved) and e.stack_id == pushed.stack_id
        for e in events
    )
    assert game.zones.monster_slots.get(0).card_ref == event
    act(p1, PassPriority())
    events = act(p2, PassPriority())
    assert [type(e) for e in events] == [
        PriorityPassed,
        StackItemResolved,
        MonsterEnteredActiveSlot,
    ]
    assert events[0].player_id == p2
    assert events[1].stack_id == pushes[0].stack_id
    assert events[2].card_ref == dip
    assert player.cents == before + 14 and opponent.cents == other_before
    assert not player.souls and not opponent.souls
    assert game.zones.monster_discard.empty()
    assert set(game.zones.monster_deck.cards) == {clotty.card_ref, event}
    assert game.zones.monster_slots.get(0).card_ref == dip
    assert game.zones.monster_slots.get(0).current_hp == 1
    assert not game.state.turn_flags.attack_used
    act(p1, DeclareAttack())
    act(p1, PassPriority())
    act(p2, PassPriority())
    assert AttackMonster(0) in game.legal_commands()
    assert game.stack.empty() and not game.pending_monster_refills
    assert game.priority.current() == p1
    assert not any(isinstance(e, SoulGranted) for _, _, es, _ in trace for e in es)
    assert next(rolls, None) is None
    game.assert_card_conservation()

    # Compare complete event records, command actors and a stable final snapshot.
    return (
        tuple(trace),
        tuple(physical_locations(game)),
        tuple((p.player_id, p.hp, p.cents, tuple(p.souls)) for p in (player, opponent)),
        game.state.turn_number,
        game.state.phase,
        game.priority.current(),
        tuple(a.key for a in game.get_legal_actions()),
    )


def test_integrated_demo_pack_replays_dime_clotty_event_and_refill(monkeypatch):
    assert _run_integrated_demo(monkeypatch) == _run_integrated_demo(monkeypatch)


@pytest.mark.parametrize(
    ("available", "discard_count"), [(0, 0), (1, 0), (2, 0), (3, 0), (2, 1), (1, 1)]
)
def test_mega_fatty_reward_with_bounded_supply(monkeypatch, available, discard_count):
    """Real reward of two loot, including a nonempty but insufficient deck."""
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    game, player, opponent = _card_game(
        loot_ids=(LOOT_COIN,) * (7 + available),
        monster_ids=(FLY, MEGA_FATTY),
    )
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    boss = game.zones.monster_slots.get(0).card_ref
    zones = game.zones
    for _ in range(discard_count):
        zones.loot_discard.add(zones.loot_deck.cards.pop(0))
    expected = (zones.loot_deck.cards[::-1] + zones.loot_discard.cards[::-1])[:2]
    before = list(player.hand)
    choose_attack(game, AttackMonster(0))
    for _ in range(3):
        events = roll_and_pass(game).events
    assert player.hand == before + expected
    assert len(game.zones.loot_deck) == max(0, available - 2)
    assert player.souls == [boss] and not opponent.souls
    assert boss not in game.zones.monster_discard.cards
    assert game.combat is None
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    draws = [e for e in events if isinstance(e, CardDrawn)]
    assert [e.card_ref for e in draws] == expected
    assert all(e.player_id == player.player_id for e in draws)
    shortfalls = [e for e in events if isinstance(e, RewardDrawShortfall)]
    if available < 2:
        assert shortfalls == [
            RewardDrawShortfall(
                player_id=player.player_id,
                source_card_ref=boss,
                deck="loot",
                requested=2,
                drawn=available,
            )
        ]
    else:
        assert not shortfalls
    assert len([e for e in events if isinstance(e, SoulGranted)]) == 1
    game.assert_card_conservation()


@pytest.mark.parametrize("replacement_ids", [(), (FLY,), (FLY, CURSED_CHEST)])
def test_group_damage_deaths_preserve_refill_events(monkeypatch, replacement_ids):
    """The monster dies and refills before either player takes Mama Mega's damage."""
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    mama = CardRef(InstanceId("mama"), MAMA_MEGA)
    player = PlayerState(
        player_id=PlayerId("P1"), hp=2, max_hp=2, items=[ItemInPlay(mama)]
    )
    opponent = PlayerState(player_id=PlayerId("P2"), hp=2, max_hp=2)
    ids = (*replacement_ids, WE_NEED_TO_GO_DEEPER, DIP, PALE_FATTY)
    refs = [CardRef(InstanceId(f"monster-{i}"), cid) for i, cid in enumerate(ids)]
    game = setup_game(
        GameState.from_players([player, opponent]),
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(7)],
        treasure_cards=[],
        monster_cards=refs,
        rng=RNG(seed=0),
        check_conservation=True,
    )
    reach_action(game)
    assert game.state.phase == Phase.ACTION
    choose_attack(game, AttackMonster(0))
    _step(game, ActivateItem(instance_id=mama.instance_id))
    item_entry = game.stack.top()
    assert item_entry.controller_id == player.player_id
    assert item_entry.metadata == StackMetadata(
        StackKind.ACTIVATED_ABILITY,
        StackSourceKind.ITEM,
        mama,
        zone_entry_id="mama:item:1",
        ability_id="tap",
        ability_instance_id="mama:item:1:tap",
        activation_mode=ActivationMode.TAP,
    )
    _pass_round(game)
    decision = game.pending_decision
    survivor = ChooseTarget(decision.decision_id, game.monster_target(0))
    game.step(survivor, actor=player.player_id)
    damage = game.stack.items()
    assert [item.metadata.kind for item in damage] == [StackKind.ABILITY_DAMAGE] * 4
    _pass_round(game)
    assert game.stack.items() == damage[:3]
    _pass_round(game)
    assert game.stack.top().metadata.kind is StackKind.DEATH
    events = _pass_round(game)
    assert any(isinstance(event, MonsterDied) for event in events)
    choose_event_order(game)
    assert game.stack.top().metadata.source_ref == refs[len(replacement_ids)]
    assert game.zones.monster_slots.get(0).current_hp == 1
    _pass_round(game)
    if game.pending_decision is not None:
        decline_pile_choice(game)
    _pass_round(game)
    if replacement_ids == (FLY, CURSED_CHEST):
        assert game.stack.top().label == str(CURSED_CHEST)
        monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
        _pass_round(game)
        pass_die(game)
    assert game.stack.items() == damage[:2]
    assert player.hp == opponent.hp == 2
    events = []
    while not game.stack.empty():
        events += [*_pass_round(game), *pass_death(game)]
    assert [event.player_id for event in events if isinstance(event, PlayerDied)] == [
        player.player_id,
        opponent.player_id,
    ]
    assert game.combat is None and game.state.phase == Phase.END
    assert game.zones.treasure_discard.cards == [mama]
    assert game.zone_identities.resolve(item_entry.metadata.zone_entry_id) is None
    assert not game.pending_monster_refills and game.stack.empty()
    assert EndTurn() not in game.legal_commands()
    complete_turn(game)
    assert game.state.active_player_id == opponent.player_id
    game.assert_card_conservation()


def _subscribe_amount_replacements(game, original, event_type):
    for ability_id, delta in (("reduce", -1), ("increase", 2)):
        definition = AbilityDefinition.model_validate(
            {
                "ability_id": ability_id,
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": event_type.__name__},
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        game.event_dispatcher.subscribe(
            event_type, replace(original, instance_id=ability_id, definition=definition)
        )


def _choose_increase(game, owner, *, stack_id=None):
    decision = game.pending_decision
    assert decision is not None and decision.owner_id == owner
    assert decision.stack_id == stack_id
    action = next(
        action
        for action in game.get_legal_actions(actor=owner)
        if isinstance(action.command, ChooseTarget)
        and getattr(action.command.target, "ability_instance_id", None) == "increase"
    )
    return game.step(action.command, actor=owner).events


@pytest.mark.parametrize("second_seat", [False, True])
def test_blank_rune_replacements_are_ordered_by_each_recipient(
    monkeypatch, second_seat
):
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    game, player, opponent = _card_game(GAPER, loot_ids=(BLANK_RUNE,) * 7)
    if second_seat:
        complete_turn(game)
        reach_action(game)
        player, opponent = opponent, player
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    _subscribe_amount_replacements(game, original, CoinsWouldBeGained)
    card = player.hand[0]
    balances = (player.cents, opponent.cents)
    _step(game, PlayLoot(card))
    _pass_round(game)
    events = pass_die(game).events
    assert not any(isinstance(event, CoinsGained) for event in events)
    first = game.pending_decision
    assert first is not None and first.owner_id == player.player_id
    reduce = next(
        target for target in first.candidates if target.ability_instance_id == "reduce"
    )
    reduction = ChooseTarget(first.decision_id, reduce)
    events = game.step(reduction, actor=player.player_id).events
    assert not any(isinstance(event, CoinsGained) for event in events)
    second = game.pending_decision
    assert second is not None and second.owner_id == opponent.player_id
    assert second.stack_id == first.stack_id
    assert not game.get_legal_actions(actor=player.player_id)
    events = _choose_increase(game, opponent.player_id, stack_id=second.stack_id)
    (gain,) = [event for event in events if isinstance(event, CoinsGained)]
    assert gain.player_id == opponent.player_id and gain.cents == 2
    assert (player.cents, opponent.cents) == (balances[0], balances[1] + 2)
    assert card in game.zones.loot_discard.cards and game.pending_decision is None
    game.assert_card_conservation()


def test_headless_horseman_replacement_order_pauses_before_death_entry():
    game, player, _ = _card_game(HEADLESS_HORSEMAN, loot_ids=(BOMB_BANG,) * 7)
    monster = game.zones.monster_slots.get(0)
    original = game.event_dispatcher.subscriptions_for(MonsterDeathWouldOccur)[
        0
    ].ability
    other = AbilityDefinition.model_validate(
        {
            "ability_id": "other_prevention",
            "kind": "replacement",
            "trigger": {"type": "event", "event_type": "MonsterDeathWouldOccur"},
            "effects": [{"type": "prevent_event"}],
        }
    )
    game.event_dispatcher.subscribe(
        MonsterDeathWouldOccur,
        replace(original, instance_id="other_prevention", definition=other),
    )
    monster.current_hp = 1
    _step(game, PlayLoot(player.hand[0], game.monster_target(0)))
    events = _pass_round(game)
    if not game.stack.empty():
        events += _pass_round(game)
    assert sum(isinstance(event, MonsterDeathWouldOccur) for event in events) == 1
    assert game.stack.empty() and monster.current_hp == 0
    decision = game.pending_decision
    assert decision is not None and decision.owner_id == player.player_id
    assert decision.stack_id is None
    target = next(
        target
        for target in decision.candidates
        if target.ability_instance_id == original.instance_id
    )
    result = game.step(
        ChooseTarget(decision.decision_id, target), actor=player.player_id
    )
    assert game.pending_decision is None and game.stack.empty()
    assert monster.current_hp == 2
    assert not any(isinstance(event, MonsterDied) for event in result.events)
    assert game.zones.monster_slots.get(0) is monster
    game.assert_card_conservation()


def test_treasure_reward_replacements_finish_before_soul_and_refill():
    game, player, _ = _card_game(
        HEADLESS_HORSEMAN,
        loot_ids=(BOMB_BANG,) * 7,
        treasure_ids=(MAMA_MEGA,) * 4,
    )
    monster = game.zones.monster_slots.get(0)
    original = game.event_dispatcher.subscriptions_for(MonsterDeathWouldOccur)[
        0
    ].ability
    original.record_use(game.state.turn_number)
    source = game.zone_identities.active_source(
        player.character.card_ref, zone="character"
    )
    assert source is not None
    for event_type in (TreasureWouldBeAcquired, CardsWouldBeDrawn):
        _subscribe_amount_replacements(
            game, replace(original, source=source), event_type
        )
    monster.current_hp = 1
    _step(game, PlayLoot(player.hand[0], game.monster_target(0)))
    _pass_round(game)
    _pass_round(game)
    _pass_round(game)
    before = len(player.items)
    ref = monster.card_ref
    acquisition = game.pending_decision
    assert acquisition is not None and ref.instance_id in game.zones.holding
    assert isinstance(acquisition.context.triggering_event, TreasureWouldBeAcquired)
    first_events = _choose_increase(game, player.player_id)
    assert not any(isinstance(event, MonsterRewardsGained) for event in first_events)
    draw = game.pending_decision
    assert draw is not None and draw.decision_id != acquisition.decision_id
    assert isinstance(draw.context.triggering_event, CardsWouldBeDrawn)
    assert ref.instance_id in game.zones.holding and len(player.items) == before
    events = _choose_increase(game, player.player_id)
    assert sum(isinstance(event, MonsterRewardsGained) for event in events) == 1
    assert len(player.items) == before + 2
    (shortfall,) = [event for event in events if isinstance(event, RewardDrawShortfall)]
    assert (shortfall.requested, shortfall.drawn) == (3, 2)
    assert player.souls.count(ref) == 1 and ref.instance_id not in game.zones.holding
    assert game.zones.monster_slots.get(0).card_ref != ref
    game.assert_card_conservation()


def test_item_destruction_replacement_order_belongs_to_off_turn_owner():
    from foursouls.model.target import ItemTarget
    from foursouls.rulesets.common.effects import DestroyItemEffect
    from foursouls.rulesets.common.items import acquire_treasure
    from foursouls.rulesets.common.resources import Destruction

    game, active, owner = _card_game(GAPER, treasure_ids=(MAMA_MEGA,) * 3)
    (ref,) = game.zones.draw_source("treasure", game.rng).draw().cards
    acquire_treasure(game, owner.player_id, ref)
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    _subscribe_amount_replacements(game, original, CardWouldBeDestroyed)
    target = game.register_play_card("item", ItemTarget(owner.player_id, ref))
    operation = DestroyItemEffect(
        owner.player_id,
        ref,
        game.zones.treasure_discard,
        target=target,
        zone_identities=game.zone_identities,
        on_remove=lambda card: game.retire_play_card(card, "item"),
    )
    item = game.push_to_stack(
        controller_id=active.player_id,
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
        effect=Destruction(game, ref, operation, owner.player_id),
    )
    _pass_round(game)
    assert any(item.card_ref == ref for item in owner.items)
    events = _choose_increase(game, owner.player_id, stack_id=item.stack_id)
    (destroyed,) = [
        event for event in events if isinstance(event, DestructionCommitted)
    ]
    assert destroyed.card_ref == ref
    assert game.zones.treasure_discard.cards.count(ref) == 1
    assert not any(item.card_ref == ref for item in owner.items)
    game.assert_card_conservation()


def _give_treasure_from_deck(game, player):
    from foursouls.rulesets.common.items import acquire_treasure

    (ref,) = game.zones.draw_source("treasure", game.rng).draw().cards
    acquire_treasure(game, player.player_id, ref)
    return ref


def test_yum_heart_prevention_replacements_belong_to_target_player():
    game, active, target = _card_game(GAPER, treasure_ids=(YUM_HEART,) * 3)
    ref = _give_treasure_from_deck(game, active)
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    _subscribe_amount_replacements(game, original, PreventionWouldBeGranted)
    _step(game, ActivateItem(ref.instance_id, PlayerTarget(target.player_id)))
    entry = game.stack.top()
    _pass_round(game)
    events = _choose_increase(game, target.player_id, stack_id=entry.stack_id)
    (grant,) = [event for event in events if isinstance(event, PreventionGranted)]
    assert grant.amount == target.prevent_damage_instances == 2
    assert active.prevent_damage_instances == 0
    assert any(item.card_ref == ref and item.is_tapped for item in active.items)
    game.assert_card_conservation()


def _choose_destruction_reduction(game, owner, *, stack_id):
    decision = game.pending_decision
    assert decision is not None and decision.owner_id == owner
    assert decision.stack_id == stack_id
    target = next(
        target
        for target in decision.candidates
        if target.ability_instance_id == "reduce"
    )
    return game.step(ChooseTarget(decision.decision_id, target), actor=owner).events


@pytest.mark.parametrize("competing", [False, True])
def test_mama_mega_destruction_replacement_gates_printed_damage(competing):
    game, active, owner = _card_game(GAPER, treasure_ids=(MAMA_MEGA,) * 3)
    ref = _give_treasure_from_deck(game, owner)
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    _subscribe_amount_replacements(game, original, CardWouldBeDestroyed)
    if not competing:
        for subscription in game.event_dispatcher.subscriptions_for(
            CardWouldBeDestroyed
        ):
            if subscription.ability.instance_id == "increase":
                game.event_dispatcher.unsubscribe(subscription.subscription_id)
    monster = game.zones.monster_slots.get(0)
    hp = (active.hp, owner.hp, monster.current_hp)
    _step(game, PassPriority())
    _step(game, ActivateItem(ref.instance_id))
    entry = game.stack.top()
    _pass_round(game)
    if competing:
        _choose_destruction_reduction(game, owner.player_id, stack_id=entry.stack_id)
    assert (active.hp, owner.hp, monster.current_hp) == hp
    assert game.stack.empty() and game.pending_decision is None
    (item,) = [item for item in owner.items if item.card_ref == ref]
    assert item.is_tapped and ref not in game.zones.treasure_discard.cards
    game.assert_card_conservation()


def test_death_penalty_destruction_replacement_keeps_item_but_finishes_penalty(
    monkeypatch,
):
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    game, player, _ = _card_game(GAPER, treasure_ids=(MAMA_MEGA,) * 3)
    ref = _give_treasure_from_deck(game, player)
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    _subscribe_amount_replacements(game, original, CardWouldBeDestroyed)
    player.hp = 1
    player.cents = 2
    choose_attack(game, AttackMonster(0))
    roll_and_pass(game)
    _pass_round(game)
    _pass_round(game)
    loot = player.hand[-1]
    choice = next(
        action.command
        for action in game.get_legal_actions(actor=player.player_id)
        if isinstance(action.command, ChooseTarget)
        and action.command.target == HandCardTarget(player.player_id, loot)
    )
    events = game.step(choice, actor=player.player_id).events
    assert not any(isinstance(event, DeathPenaltyPaid) for event in events)
    assert loot in player.hand and player.cents == 2
    events = _choose_destruction_reduction(game, player.player_id, stack_id=None)
    (penalty,) = [event for event in events if isinstance(event, DeathPenaltyPaid)]
    assert penalty.item_destroyed is None and penalty.loot_discarded == loot
    assert penalty.cents_lost == player.cents == 1
    assert any(item.card_ref == ref for item in player.items)
    assert ref not in game.zones.treasure_discard.cards
    assert game.pending_decision is None
    game.assert_card_conservation()


@pytest.mark.parametrize("competing", [False, True])
def test_monster_stays_held_through_both_reward_replacement_windows(
    monkeypatch, competing
):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    game, player, _ = _card_game(monster_ids=(DIP, FLY, GAPER))
    monster = game.zones.monster_slots.get(0)
    monster.current_hp = 1
    ref = monster.card_ref
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    listener = AbilityDefinition.model_validate(
        {
            "ability_id": "after_rewards",
            "kind": "triggered",
            "trigger": {"type": "event", "event_type": "MonsterRewardsGained"},
            "conditions": [{"type": "event_source_is_ability_source"}],
            "effects": [{"type": "grant_deck_attack", "required": False}],
        }
    )
    game.event_dispatcher.subscribe(
        MonsterRewardsGained,
        replace(original, instance_id="after_rewards", definition=listener),
    )
    if competing:
        source = game.zone_identities.active_source(
            player.character.card_ref, zone="character"
        )
        assert source is not None
        _subscribe_amount_replacements(
            game, replace(original, source=source), CoinsWouldBeGained
        )
    before = player.cents
    choose_attack(game, AttackMonster(0))
    events = roll_and_pass(game).events
    assert sum(isinstance(event, MonsterDied) for event in events) == 1
    assert not any(isinstance(event, MonsterRewardsGained) for event in events)
    assert game.stack.top().metadata.kind is StackKind.TRIGGERED_ABILITY
    assert game.zones.monster_slots.get(0) is None
    assert ref.instance_id in game.zones.holding
    assert player.cents == before
    game.assert_card_conservation()

    events = _pass_round(game)
    if competing:
        assert game.stack.empty()
        assert ref.instance_id in game.zones.holding
        assert player.cents == before
        assert not any(isinstance(event, MonsterRewardsGained) for event in events)
        events += _choose_increase(game, player.player_id)
    assert sum(isinstance(event, MonsterRewardsGained) for event in events) == 1
    assert game.stack.top().metadata.ability_id == "after_rewards"
    assert game.zones.monster_slots.get(0) is None
    assert ref.instance_id in game.zones.holding
    assert player.cents == before + monster.reward_coin + int(competing)
    assert not game.event_dispatcher.subscriptions_for(MonsterRewardsGained)
    game.assert_card_conservation()

    events = _pass_round(game)
    assert not any(isinstance(event, MonsterRewardsGained) for event in events)
    assert ref.instance_id not in game.zones.holding
    assert game.zones.monster_discard.cards.count(ref) == 1
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    game.assert_card_conservation()


@pytest.mark.parametrize("competing", [False, True])
def test_active_death_waits_for_both_penalty_replacement_windows(
    monkeypatch, competing
):
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    game, player, _ = _card_game(GAPER)
    player.hp = 1
    player.cents = 2
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    if competing:
        _subscribe_amount_replacements(game, original, CoinsWouldBeLost)
    for event_type in (PlayerDied, DeathPenaltyPaid):
        ability_id = event_type.__name__
        definition = AbilityDefinition.model_validate(
            {
                "ability_id": ability_id,
                "kind": "triggered",
                "trigger": {"type": "event", "event_type": ability_id},
                "effects": [{"type": "grant_deck_attack", "required": False}],
            }
        )
        game.event_dispatcher.subscribe(
            event_type, replace(original, instance_id=ability_id, definition=definition)
        )
    choose_attack(game, AttackMonster(0))
    roll_and_pass(game)
    assert game.stack.top().label == "CombatMissDamage"
    _pass_round(game)
    events = _pass_round(game)
    assert sum(isinstance(event, PlayerDied) for event in events) == 1
    assert not any(isinstance(event, DeathPenaltyPaid) for event in events)
    assert game.stack.top().metadata.ability_id == "PlayerDied"
    assert player.cents == 2 and game.combat is None
    assert game.state.phase is Phase.ACTION

    assert not any(isinstance(event, DeathPenaltyPaid) for event in _pass_round(game))
    wanted = player.hand[-1]
    command = next(
        action.command
        for action in game.get_legal_actions(actor=player.player_id)
        if isinstance(action.command, ChooseTarget)
        and action.command.target == HandCardTarget(player.player_id, wanted)
    )
    other = next(seat for seat in game.state.turn_order if seat != player.player_id)
    assert not game.get_legal_actions(actor=other)
    with pytest.raises(ValueError, match="authorized acting seat"):
        game.step(command, actor=other)
    events = game.step(command, actor=player.player_id).events
    assert wanted not in player.hand and wanted in game.zones.loot_discard.cards
    if competing:
        assert game.stack.empty() and player.cents == 2
        assert game.state.phase is Phase.ACTION
        assert not any(isinstance(event, DeathPenaltyPaid) for event in events)
        events += _choose_increase(game, player.player_id)
    assert sum(isinstance(event, DeathPenaltyPaid) for event in events) == 1
    assert game.stack.top().metadata.ability_id == "DeathPenaltyPaid"
    assert player.cents == 1 - int(competing)
    assert game.state.phase is Phase.ACTION

    events = _pass_round(game)
    assert not any(isinstance(event, DeathPenaltyPaid) for event in events)
    assert game.state.phase is Phase.END
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("kill_face", "cancel", "coins"), [(5, False, 4), (6, False, 8), (6, True, 4)]
)
def test_dinga_v1_doubles_the_rolled_reward_only_on_a_lethal_six(
    monkeypatch, kill_face, cancel, coins
):
    game, active, _ = _card_game(DINGA_V1)
    faces = iter((6, 6, kill_face, 4))
    monkeypatch.setattr(RNG, "roll_d6", lambda self: next(faces))
    choose_attack(game, AttackMonster(0))
    before = active.cents
    for _ in range(3):
        roll_and_pass(game)
    assert active.cents == before
    if kill_face == 6:
        trigger = game.stack.top()
        assert trigger.context.ability_id == "dinga_double_rewards"
        assert not game.pending_rolls()
        if cancel:
            game.push_to_stack(
                controller_id=active.player_id,
                effect=CancelStackItemEffect(trigger.stack_id, game.stack, game.log),
                metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
            )
        events = _pass_round(game)
        if cancel:
            assert [
                event.stack_id
                for event in events
                if isinstance(event, StackItemCancelled)
            ] == [trigger.stack_id]
    (die,) = game.pending_rolls()
    assert die.category is RollCategory.NON_ATTACK and die.roller == active.player_id
    events = pass_die(game).events
    assert active.cents - before == coins
    assert [event.cents for event in events if isinstance(event, CoinsGained)] == [
        coins
    ]


def test_holy_dinga_rewards_the_final_face_of_a_separate_die(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    faces = iter((1, 5))
    monkeypatch.setattr(RNG, "roll_d6", lambda self: next(faces))
    game, active, opponent = _card_game(
        monster_ids=(FLY, FLY, HOLY_DINGA), loot_ids=(GOLD_BOMB_BANG_BANG,) * 7
    )
    monster = game.zones.monster_slots.get(0).card_ref
    before = active.cents
    _step(game, PlayLoot(card_ref=active.hand[0], target=game.monster_target(0)))
    _pass_round(game)
    _pass_round(game)
    pass_death(game)
    (die,) = game.pending_rolls()
    assert (die.roller, die.category, die.value) == (
        active.player_id,
        RollCategory.NON_ATTACK,
        1,
    )
    assert game.zones.monster_slots.get(0) is None and active.cents == before
    d6 = next(item for item in active.items if item.card_ref.card_id == THE_D6)
    _step(game, ActivateItem(d6.card_ref.instance_id, RollTarget(die.stack_id)))
    _pass_round(game)
    assert active.cents == before
    events = pass_die(game).events
    (final,) = (event for event in events if isinstance(event, RollFinalized))
    assert (final.stack_id, final.value, final.source_ref) == (die.stack_id, 5, monster)
    assert active.cents - before == 5 and opponent.cents == 0
    assert [event.cents for event in events if isinstance(event, CoinsGained)] == [5]
    assert (
        len([event for event in events if isinstance(event, MonsterRewardsGained)]) == 1
    )
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    assert game.zones.monster_discard.cards == [monster]


@pytest.mark.parametrize(("final_face", "damage"), [(1, 0), (5, 3)])
def test_duke_rolls_to_prevent_the_current_damage(monkeypatch, final_face, damage):
    game, active, _ = _card_game(THE_DUKE_OF_FLIES, loot_ids=(GOLD_BOMB_BANG_BANG,) * 7)
    initial_face = 5 if final_face == 1 else 1
    faces = iter((initial_face, final_face))
    monkeypatch.setattr(RNG, "roll_d6", lambda self: next(faces))
    duke = game.zones.monster_slots.get(0)
    _step(game, PlayLoot(card_ref=active.hand[0], target=game.monster_target(0)))
    _pass_round(game)
    entry = game.stack.top()
    assert entry.metadata.kind is StackKind.ABILITY_DAMAGE
    events = _pass_round(game)
    (die,) = game.pending_rolls()
    assert (die.roller, die.category, die.value) == (
        active.player_id,
        RollCategory.NON_ATTACK,
        initial_face,
    )
    assert die.cause_stack_id == entry.stack_id and duke.current_hp == 4
    d6 = next(item for item in active.items if item.card_ref.card_id == THE_D6)
    _step(game, ActivateItem(d6.card_ref.instance_id, RollTarget(die.stack_id)))
    events.extend(_pass_round(game))
    events.extend(pass_die(game).events)
    assert duke.current_hp == 4 - damage
    assert [event.amount for event in events if isinstance(event, DamageDealt)] == (
        [damage] if damage else []
    )
    assert [event.value for event in events if isinstance(event, RollFinalized)] == [
        final_face
    ]
    assert game.stack.empty() and game.pending_decision is None


def test_death_direct_kill_bypasses_damage_and_leaves_the_shield():
    game, active, opponent = _card_game(DEATH, loot_ids=(GOLD_BOMB_BANG_BANG,) * 7)
    yum_heart = next(
        item for item in opponent.items if item.card_ref.card_id == YUM_HEART
    )
    target = PlayerTarget(opponent.player_id)
    _step(game, PassPriority())
    _step(game, ActivateItem(yum_heart.card_ref.instance_id, target))
    _pass_round(game)
    assert opponent.prevent_damage_instances == 1

    _step(game, PlayLoot(card_ref=active.hand[0], target=game.monster_target(0)))
    _pass_round(game)
    _pass_round(game)
    pass_death(game)
    decision = game.pending_decision
    command = ChooseTarget(decision.decision_id, target)
    assert command in game.legal_commands(actor=active.player_id)
    game.step(command, actor=active.player_id)
    events = _pass_round(game)
    events.extend(pass_death(game))
    assert opponent.death_resolved and opponent.hp == 0
    assert opponent.prevent_damage_instances == 1
    assert not any(
        isinstance(event, (DamageWouldBeDealt, DamageDealt)) for event in events
    )
    assert [event.player_id for event in events if isinstance(event, PlayerDied)] == [
        opponent.player_id
    ]


def test_lethal_damage_to_non_attacker_runs_triggers_around_death_penalty():
    game, active, opponent = _card_game(GAPER, loot_ids=(GOLD_BOMB_BANG_BANG,) * 7)
    original = game.event_dispatcher.subscriptions_for(MonsterDied)[0].ability
    for ability_id, event_type in (
        ("before_penalty", PlayerDied),
        ("after_penalty", DeathPenaltyPaid),
    ):
        definition = AbilityDefinition.model_validate(
            {
                "ability_id": ability_id,
                "kind": "triggered",
                "trigger": {"type": "event", "event_type": event_type.__name__},
                "effects": [{"type": "grant_deck_attack", "required": False}],
            }
        )
        game.event_dispatcher.subscribe(
            event_type, replace(original, instance_id=ability_id, definition=definition)
        )
    choose_attack(game, AttackMonster(0))
    combat = game.combat
    hand_before = tuple(opponent.hand)
    _step(
        game, PlayLoot(card_ref=active.hand[0], target=PlayerTarget(opponent.player_id))
    )
    _pass_round(game)
    damage = _pass_round(game)
    assert [
        event.target_player_id for event in damage if isinstance(event, DamageDealt)
    ] == [opponent.player_id]

    death = pass_death(game)
    assert len([event for event in death if isinstance(event, PlayerDied)]) == 1
    assert not any(isinstance(event, DeathPenaltyPaid) for event in death)
    assert tuple(opponent.hand) == hand_before
    assert game.stack.top().context.ability_id == "before_penalty"
    before = _pass_round(game)
    assert not any(isinstance(event, DeathPenaltyPaid) for event in before)
    assert game.pending_decision.owner_id == opponent.player_id
    penalty = pass_death(game)
    assert [
        event.player_id for event in penalty if isinstance(event, DeathPenaltyPaid)
    ] == [opponent.player_id]
    assert len(opponent.hand) == len(hand_before) - 1
    assert game.stack.top().context.ability_id == "after_penalty"
    _pass_round(game)
    assert opponent.death_resolved and game.combat is combat and combat.is_active


def test_holy_dinga_heals_the_off_turn_roller_on_a_final_six(monkeypatch):
    game, active, opponent = _card_game(HOLY_DINGA, loot_ids=(BLANK_RUNE,) * 7)
    active.hp = opponent.hp = 1
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    _step(game, PassPriority())
    opponent.character.untap()
    _step(game, ActivateCharacterAbility())
    _pass_round(game)
    _step(game, PassPriority())
    _step(game, PlayLoot(card_ref=opponent.hand[0]))
    _pass_round(game)
    assert active.hp == opponent.hp == 1
    events = pass_die(game).events
    (final,) = (event for event in events if isinstance(event, RollFinalized))
    assert final.roller == opponent.player_id and final.value == 6
    _pass_round(game)
    assert opponent.hp == opponent.max_hp and active.hp == 1


@pytest.mark.parametrize("competing", [False, True])
def test_duke_orders_a_shield_granted_during_its_damage_prevention_roll(
    monkeypatch, competing
):
    game, active, opponent = _card_game(
        THE_DUKE_OF_FLIES, loot_ids=(GOLD_BOMB_BANG_BANG,) * 7
    )
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 5)
    duke = game.zones.monster_slots.get(0)
    target = game.monster_target(0)
    if competing:
        (subscription,) = game.event_dispatcher.subscriptions_for(DamageWouldBeDealt)
        original = subscription.ability
        reduction = original.definition.model_copy(
            update={"effects": (PreventEventEffect(),)}
        )
        game.event_dispatcher.subscribe(
            DamageWouldBeDealt,
            replace(
                original, instance_id="prevent_remaining_damage", definition=reduction
            ),
        )
    _step(game, PlayLoot(card_ref=active.hand[0], target=target))
    _pass_round(game)
    _pass_round(game)
    if competing:
        decision = game.pending_decision
        assert decision.owner_id == active.player_id
        rolled = next(
            candidate
            for candidate in decision.candidates
            if candidate.ability_instance_id != "prevent_remaining_damage"
        )
        game.step(ChooseTarget(decision.decision_id, rolled), actor=active.player_id)
    assert game.pending_rolls() and duke.current_hp == 4

    yum_heart = next(
        item for item in opponent.items if item.card_ref.card_id == YUM_HEART
    )
    _step(game, PassPriority())
    _step(game, ActivateItem(yum_heart.card_ref.instance_id, target))
    _pass_round(game)
    assert duke.prevent_damage_instances == 1
    events = pass_die(game).events
    if competing:
        decision = game.pending_decision
        assert decision.owner_id == active.player_id
        assert len(decision.candidates) == 2
        shield = next(
            candidate
            for candidate in decision.candidates
            if candidate.ability_instance_id != "prevent_remaining_damage"
        )
        result = game.step(
            ChooseTarget(decision.decision_id, shield), actor=active.player_id
        )
        events += result.events
    assert duke.current_hp == 4 and duke.prevent_damage_instances == 0
    assert not any(isinstance(event, DamageDealt) for event in events)


@pytest.mark.parametrize(
    ("card_id", "hp", "evade", "attack", "coins", "loot", "treasure", "soul"),
    [
        ("COD_WORM", 2, 5, 0, 3, 0, 0, False),
        ("CONJOINED_FATTY", 4, 3, 2, 0, 2, 0, False),
        ("FAT_BAT", 3, 5, 1, 0, 0, 1, False),
        ("FATTY", 4, 2, 1, 0, 1, 0, False),
        ("GURDY", 5, 4, 1, 7, 0, 0, True),
        ("LEECH", 1, 4, 2, 0, 1, 0, False),
        ("LITTLE_HORN", 2, 6, 1, 0, 2, 0, True),
        ("POOTER", 2, 3, 1, 0, 1, 0, False),
        ("SQUIRT", 2, 3, 1, 0, 1, 0, False),
        ("TRITE", 1, 5, 1, 0, 2, 0, False),
    ],
)
def test_r26_fixed_monster_reward_and_destination(
    monkeypatch, card_id, hp, evade, attack, coins, loot, treasure, soul
):
    monkeypatch.setattr(RNG, "shuffle", lambda self, items: None)
    card = CardId(card_id)
    game, active, opponent = _card_game(
        monster_ids=(FLY, FLY, card),
        loot_ids=(LOOT_COIN,) * 9,
        treasure_ids=(DRY_BABY,) * 3,
    )
    monster = game.zones.monster_slots.get(0)
    ref = monster.card_ref
    assert ref.card_id == card
    assert (monster.current_hp, monster.evade, monster.attack) == (hp, evade, attack)
    assert monster.has_soul == monster.is_boss == soul and not monster.abilities
    refill = game.zones.monster_deck.peek()
    expected_loot = list(reversed(game.zones.loot_deck.cards))[:loot]
    expected_items = list(reversed(game.zones.treasure_deck.cards))[:treasure]

    before = active.cents
    hand = list(active.hand)
    items = [item.card_ref for item in active.items]
    other = (opponent.cents, tuple(opponent.hand), tuple(opponent.items))
    choose_attack(game, AttackMonster(0), submit=lambda command: _step(game, command))
    if attack == 0:
        monkeypatch.setattr(RNG, "roll_d6", lambda self: evade - 1)
        miss = roll_and_pass(game).events
        assert game.stack.empty()
        assert active.hp == active.max_hp and monster.current_hp == hp
        assert not any(
            isinstance(event, (DamageWouldBeDealt, DamageDealt)) for event in miss
        )

    monkeypatch.setattr(RNG, "roll_d6", lambda self: evade)
    events = []
    for remaining in range(hp - 1, -1, -1):
        events.extend(roll_and_pass(game).events)
        assert monster.current_hp == remaining
        if remaining:
            assert not any(
                isinstance(event, (MonsterDied, MonsterRewardsGained))
                for event in events
            )

    assert [event.card_ref for event in events if isinstance(event, MonsterDied)] == [
        ref
    ]
    assert [event for event in events if isinstance(event, MonsterRewardsGained)] == [
        MonsterRewardsGained(active.player_id, 0, ref)
    ]
    assert active.cents == before + coins
    assert active.hand == hand + expected_loot
    assert [item.card_ref for item in active.items] == items + expected_items
    assert (opponent.cents, tuple(opponent.hand), tuple(opponent.items)) == other
    assert active.souls == ([ref] if soul else []) and not opponent.souls
    assert game.zones.monster_discard.cards == ([] if soul else [ref])
    assert game.zones.monster_slots.get(0).card_ref == refill
    assert game.combat is None and game.stack.empty()
    game.assert_card_conservation()


def test_death_penalty_loot_choice_menu_shows_coin_titles(monkeypatch):
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    game, player, _ = _card_game(GAPER, loot_ids=(LOOT_COIN, TWO_CENTS) * 4)
    player.hp = 1
    player.cents = 2
    choose_attack(game, AttackMonster(0))
    roll_and_pass(game)
    _pass_round(game)
    _pass_round(game)
    assert game.pending_decision is not None
    view = game.observe(player.player_id)
    seat = player.player_id
    choices = {
        action.command.target.card_ref: action.target_label
        for action in view.actions
        if isinstance(action.command, ChooseTarget)
        and isinstance(action.command.target, HandCardTarget)
    }
    assert set(choices) == set(player.hand)
    expected = {LOOT_COIN: f"A Penny! ({seat})", TWO_CENTS: f"2 Cents! ({seat})"}
    assert {ref: expected[ref.card_id] for ref in player.hand} == choices
    labels = [leaf.label for menu in build_menu(view) for leaf in menu.children]
    assert "LOOT_COIN" not in " ".join(labels) and "TWO_CENTS" not in " ".join(labels)
    assert any("A Penny!" in label for label in labels)
    assert any("2 Cents!" in label for label in labels)
    game.assert_card_conservation()
