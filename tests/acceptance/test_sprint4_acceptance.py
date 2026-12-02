"""
Sprint 4 acceptance — combat: attack, roll, death, rewards, souls.
Includes R4.3 combat-roll loop tests (legality, hit/miss damage, events).

Named tests mirror the acceptance criteria and serve as a living spec.
The integration targets prove that every Sprint 4 sub-feature coexists:

  setup_game → reach ACTION → declare attack → deterministic rolls
  → monster death OR player death → cleanup → (win) refill + reward + soul
  → attack_used resets on next turn → end-to-end turn cycle repeatable

Determinism strategy
--------------------
Win path  : monster evade=1 → every roll is a hit; monster hp=1 → dies on roll 1.
            Player cannot miss, so player HP is irrelevant.
Death path: monster evade=7 → every roll is a miss (d6 gives 1–6); player hp=1
            → player dies on roll 1.

Both scenarios run through setup_game for realistic game context.  After setup,
the monster in slot 0 is replaced with a precisely crafted MonsterInPlay so that
the outcome is reproducible regardless of RNG seed.

Sprint 1–3 regression guard
----------------------------
No existing behavior changes in this release; the full suite must pass.
The guard is enforced by running `pytest` at the repository level.
"""

from __future__ import annotations

import agents.combat_bot as combat_bot
from agents.pass_bot import choose_command as pass_command
from foursouls.engine.events import (
    CoinsGained,
    CombatRollResult,
    MonsterDied,
    PlayerDied,
    SoulGranted,
)
from foursouls.engine.game_loop import Game
from foursouls.engine.game_zones import GameZones
from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone, SlotsZone
from foursouls.model.commands import (
    AttackMonster,
    DeclareAttack,
    EndTurn,
    PassPriority,
    RollCombat,
)
from foursouls.model.game_state import GameState
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.rulesets.common.legality import legal_commands
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, pass_death, place_die, roll_and_pass

# ---------------------------------------------------------------------------
# Shared helpers — integration path
# ---------------------------------------------------------------------------


def _make_loot_cards(n: int) -> list[CardRef]:
    return [CardRef(InstanceId(f"loot-{i}")) for i in range(n)]


def _make_treasure_cards(n: int) -> list[CardRef]:
    return [CardRef(InstanceId(f"treasure-{i}")) for i in range(n)]


def _make_monster_cards(n: int) -> list[CardRef]:
    return [CardRef(InstanceId(f"monster-{i}")) for i in range(n)]


def _setup(*, player_hp: int = 5, n_players: int = 1, seed: int = 0):
    """
    Minimal but realistic game via setup_game.

    Single monster slot so slot 0 always exists after injection.
    Enough loot/treasure cards to survive the full setup without emptying decks.
    """
    players = [
        PlayerState(player_id=PlayerId(f"P{i + 1}"), max_hp=player_hp, hp=player_hp)
        for i in range(n_players)
    ]
    state = GameState.from_players(players, active_player_id=PlayerId("P1"))
    g = setup_game(
        state,
        loot_cards=_make_loot_cards(40),
        treasure_cards=_make_treasure_cards(10),
        monster_cards=_make_monster_cards(6),
        rng=RNG(seed=seed),
        shop_size=3,
        monster_slot_count=1,  # single slot → clean slot-0 assertions,
        allow_synthetic_cards=True,
    )
    return g


def _inject_monster(
    g,
    *,
    hp: int,
    evade: int,
    reward_coin: int = 0,
    has_soul: bool = False,
    name: str = "m-injected",
) -> MonsterInPlay:
    """Replace the monster in slot 0 with a precisely defined one."""
    m = MonsterInPlay(
        card_ref=CardRef(InstanceId(name)),
        base_hp=hp,
        current_hp=hp,
        evade=evade,
        reward_coin=reward_coin,
        has_soul=has_soul,
    )
    g.zones.monster_slots.set(0, m)
    return m


def _advance_to_action(g) -> None:
    while g.state.phase != Phase.ACTION:
        g.step(pass_command(g.observe(g.acting_seat)))


def _drive_p1_turn(g, *, max_steps: int = 30) -> list:
    """
    Run combat_bot until P1's turn ends; collect all logged events.

    Termination: a turn ends when turn_number increments (on_end_turn fires),
    regardless of whether there are 1 or 2 players.
    """
    all_events: list = []
    turn_before = g.state.turn_number
    for _ in range(max_steps):
        if g.state.turn_number != turn_before:
            break
        actor = g.acting_seat
        all_events.extend(
            g.step(combat_bot.choose_command(g.observe(actor)), actor=actor).events
        )
    else:
        raise AssertionError("combat_bot did not finish P1's turn within step limit")
    return all_events


# ---------------------------------------------------------------------------
# Win path — monster dies
# ---------------------------------------------------------------------------


def test_win_combat_ends_after_kill():
    """Monster hp=1, evade=1 → dies on the first roll; combat is cleared."""
    g = _setup()
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert g.combat is None


def test_win_monster_slot_refills_from_discard_after_kill():
    """The defeated non-soul card can refill its slot."""
    g = _setup()
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)
    original = g.zones.monster_slots.get(0)
    # Exhaust the deck so the defeated card is the only refill supply.
    while not g.zones.monster_deck.empty():
        g.zones.monster_deck.draw(1)

    _drive_p1_turn(g)

    assert g.zones.monster_slots.get(0) is not original
    assert g.zones.monster_slots.get(0).card_ref == original.card_ref


def test_win_slot_refills_from_deck():
    """Slot 0 is occupied after the kill when the monster deck still has cards."""
    g = _setup()  # setup_game fills monster_deck with leftover monster refs
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)
    assert not g.zones.monster_deck.empty()  # precondition

    _drive_p1_turn(g)

    assert g.zones.monster_slots.is_occupied(0)


def test_win_reward_coin_granted():
    """Attacker gains reward_coin on kill."""
    g = _setup()
    _inject_monster(g, hp=1, evade=1, reward_coin=7)
    p1 = g.state.get_player(PlayerId("P1"))
    p1.cents = 0
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert p1.cents == 7


def test_win_soul_granted_for_soul_monster():
    """Attacker receives the monster's card_ref in their souls list."""
    g = _setup()
    m = _inject_monster(g, hp=1, evade=1, has_soul=True)
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert m.card_ref in g.state.get_player(PlayerId("P1")).souls


def test_win_no_soul_for_non_soul_monster():
    """No soul entry when the killed monster has has_soul=False."""
    g = _setup()
    _inject_monster(g, hp=1, evade=1, has_soul=False)
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert g.state.get_player(PlayerId("P1")).souls == []


def test_win_monster_died_event_in_log():
    g = _setup()
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)

    events = _drive_p1_turn(g)

    assert any(isinstance(e, MonsterDied) for e in events)


def test_win_reward_granted_event_in_log():
    g = _setup()
    _inject_monster(g, hp=1, evade=1, reward_coin=5)
    _advance_to_action(g)

    events = _drive_p1_turn(g)

    reward_evts = [e for e in events if isinstance(e, CoinsGained)]
    assert len(reward_evts) == 1
    assert reward_evts[0].cents == 5


def test_win_soul_granted_event_in_log():
    g = _setup()
    _inject_monster(g, hp=1, evade=1, has_soul=True)
    _advance_to_action(g)

    events = _drive_p1_turn(g)

    soul_evts = [e for e in events if isinstance(e, SoulGranted)]
    assert len(soul_evts) == 1
    assert soul_evts[0].player_id == PlayerId("P1")


def test_win_attack_used_true_after_kill():
    # Check attack_used mid-turn, before EndTurn resets it.
    g = _setup()
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)
    assert not g.state.turn_flags.attack_used  # precondition

    choose_attack(g, AttackMonster(slot_index=0))
    roll_and_pass(g)  # monster dies

    assert g.state.turn_flags.attack_used


def test_win_turn_advances_after_kill():
    """After bot issues EndTurn, the active player changes."""
    g = _setup(n_players=2)
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert g.state.active_player_id == PlayerId("P2")


# ---------------------------------------------------------------------------
# Death path — player dies
# ---------------------------------------------------------------------------


def test_death_combat_cleared_on_player_death():
    """evade=7 → always miss; player hp=1 → dead on first roll."""
    # Check hp before EndTurn heals the player back to max.
    g = _setup(player_hp=1)
    _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)

    choose_attack(g, AttackMonster(slot_index=0))
    roll_and_pass(g)  # miss → CombatMissDamageEffect on stack
    g.step(PassPriority())  # resolves → hp 1→0 → player dies

    pass_death(g)
    assert g.combat is None
    assert g.state.get_player(PlayerId("P1")).hp == 0


def test_death_monster_survives_with_unchanged_hp():
    g = _setup(player_hp=1)
    m = _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)
    hp_before = m.current_hp

    _drive_p1_turn(g)

    assert g.zones.monster_slots.get(0) is not None
    assert g.zones.monster_slots.get(0).current_hp == hp_before


def test_death_player_died_event_in_log():
    g = _setup(player_hp=1)
    _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)

    events = _drive_p1_turn(g)

    assert any(isinstance(e, PlayerDied) for e in events)


def test_death_no_reward_on_player_death():
    """When the player dies, no RewardGranted event is emitted."""
    g = _setup(player_hp=1)
    _inject_monster(g, hp=5, evade=7, reward_coin=10)
    p1 = g.state.get_player(PlayerId("P1"))
    cents_before = p1.cents
    _advance_to_action(g)

    events = _drive_p1_turn(g)

    assert not any(isinstance(e, CoinsGained) for e in events)
    assert p1.cents == cents_before


def test_death_no_soul_on_player_death():
    g = _setup(player_hp=1)
    _inject_monster(g, hp=5, evade=7, has_soul=True)
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert g.state.get_player(PlayerId("P1")).souls == []


def test_death_attack_used_true_after_death():
    # Check mid-turn, before EndTurn resets flags.
    g = _setup(player_hp=1)
    _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)

    choose_attack(g, AttackMonster(slot_index=0))
    roll_and_pass(g)  # player dies

    assert g.state.turn_flags.attack_used


def test_death_opens_end_window_without_end_turn_command():
    g = _setup(player_hp=1)
    _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)
    # Drive only through combat (AttackMonster + RollCombat), stop before EndTurn.
    choose_attack(g, AttackMonster(slot_index=0))
    roll_and_pass(g)  # miss → CombatMissDamageEffect on stack
    g.step(PassPriority())  # resolves → hp 1→0 → player dies

    assert PassPriority() in legal_commands(g)
    assert EndTurn() not in legal_commands(g)


def test_death_turn_advances_after_player_death():
    """Bot still issues EndTurn after player dies; turn advances normally."""
    g = _setup(player_hp=1, n_players=2)
    _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)

    _drive_p1_turn(g)

    assert g.state.active_player_id == PlayerId("P2")


# ---------------------------------------------------------------------------
# Attack-used resets on next turn
# ---------------------------------------------------------------------------


def test_attack_used_resets_on_next_turn_after_win():
    """After EndTurn, the new active player starts with attack_used=False."""
    g = _setup(n_players=2)
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)
    _drive_p1_turn(g)  # P1 wins combat, ends turn → P2 active

    assert g.state.active_player_id == PlayerId("P2")
    assert not g.state.turn_flags.attack_used


def test_attack_used_resets_on_p1_second_turn():
    """P1's attack_used is False again when P1's second turn reaches ACTION."""
    g = _setup(n_players=2)
    _inject_monster(g, hp=1, evade=1)
    _advance_to_action(g)
    _drive_p1_turn(g)  # P1 kills, ends turn

    # Drive P2's full turn with pass_bot
    while g.state.active_player_id == PlayerId("P2"):
        g.step(pass_command(g.observe(g.acting_seat)))

    # P1's second turn
    assert g.state.active_player_id == PlayerId("P1")
    _advance_to_action(g)
    assert not g.state.turn_flags.attack_used


def test_attack_used_resets_on_next_turn_after_death():
    g = _setup(player_hp=1, n_players=2)
    _inject_monster(g, hp=5, evade=7)
    _advance_to_action(g)
    _drive_p1_turn(g)  # P1 dies, ends turn → P2 active

    assert g.state.active_player_id == PlayerId("P2")
    assert not g.state.turn_flags.attack_used


# ---------------------------------------------------------------------------
# Full integration target — win path
# ---------------------------------------------------------------------------


def test_sprint4_integration_full_win_flow():
    """
    Integration target (win path):
      setup_game → START → ACTION
      P1 attacks slot 0 (hp=1, evade=1 → guaranteed kill on first roll)
      → MonsterDied, RewardGranted(7), SoulGranted
      → slot refills from deck
      → attack_used = True
      → EndTurn: P2 active, turn_number advances, attack_used resets
      → P2 passes through their turn
      → P1's second turn: attack_used = False
    """
    g = _setup(n_players=2, seed=42)
    m = _inject_monster(g, hp=1, evade=1, reward_coin=7, has_soul=True, name="m-target")
    deck_size_before = len(g.zones.monster_deck)
    _advance_to_action(g)

    assert g.state.phase == Phase.ACTION
    assert not g.state.turn_flags.attack_used

    # Run P1's full turn
    p1_events = _drive_p1_turn(g)

    # Combat resolved cleanly
    assert g.combat is None

    # Slot refilled (deck had cards)
    assert g.zones.monster_slots.is_occupied(0)
    assert len(g.zones.monster_deck) == deck_size_before - 1

    # Rewards granted
    assert g.state.get_player(PlayerId("P1")).cents == 7
    assert m.card_ref in g.state.get_player(PlayerId("P1")).souls

    # Events fired exactly once each
    assert len([e for e in p1_events if isinstance(e, MonsterDied)]) == 1
    assert len([e for e in p1_events if isinstance(e, CoinsGained)]) == 1
    assert len([e for e in p1_events if isinstance(e, SoulGranted)]) == 1

    # Turn advanced
    assert g.state.active_player_id == PlayerId("P2")
    assert g.state.turn_number == 2
    assert not g.state.turn_flags.attack_used

    # Drive P2's full turn with pass_bot
    while g.state.active_player_id == PlayerId("P2"):
        g.step(pass_command(g.observe(g.acting_seat)))

    # P1's second turn — attack available again
    assert g.state.active_player_id == PlayerId("P1")
    _advance_to_action(g)
    assert not g.state.turn_flags.attack_used
    assert DeclareAttack() in legal_commands(g)


# ---------------------------------------------------------------------------
# Full integration target — death path
# ---------------------------------------------------------------------------


def test_sprint4_integration_full_death_flow():
    """
    Integration target (death path):
      setup_game → START → ACTION
      P1 attacks slot 0 (evade=7, player hp=1 → player dies on first roll)
      → PlayerDied; no RewardGranted, no SoulGranted
      → monster still in slot with full hp
      → attack_used = True
      → EndTurn: P2 active, attack_used resets
      → P2 passes through their turn
      → P1's second turn: attack_used = False, hp healed to max
    """
    g = _setup(player_hp=1, n_players=2, seed=0)
    m = _inject_monster(
        g, hp=5, evade=7, reward_coin=10, has_soul=True, name="m-unkillable"
    )
    _advance_to_action(g)

    p1_cents_before = g.state.get_player(PlayerId("P1")).cents

    # Drive only the combat (attack + one roll + resolve); stop before EndTurn.
    combat_events: list = []
    combat_events.extend(choose_attack(g, AttackMonster(slot_index=0)).events)
    combat_events.extend(
        roll_and_pass(g).events
    )  # miss → CombatMissDamageEffect on stack
    # Pass priority for both players to resolve the effect
    for _ in range(2):
        combat_events.extend(g.step(PassPriority()).events)

    # Player died; combat cleared — checked before EndTurn heals.
    combat_events.extend(pass_death(g))
    assert g.combat is None
    assert g.state.get_player(PlayerId("P1")).hp == 0

    # Monster untouched
    assert g.zones.monster_slots.get(0) is m
    assert m.current_hp == 5

    # No rewards
    assert not any(isinstance(e, CoinsGained) for e in combat_events)
    assert not any(isinstance(e, SoulGranted) for e in combat_events)
    assert g.state.get_player(PlayerId("P1")).cents == p1_cents_before
    assert g.state.get_player(PlayerId("P1")).souls == []

    # PlayerDied event present
    assert any(isinstance(e, PlayerDied) for e in combat_events)

    # Attack consumed
    assert g.state.turn_flags.attack_used

    # Now let the bot issue EndTurn and drive the rest of P1's turn.
    _drive_p1_turn(g)

    # Turn advanced
    assert g.state.active_player_id == PlayerId("P2")
    assert g.state.turn_number == 2
    assert not g.state.turn_flags.attack_used

    # Drive P2
    while g.state.active_player_id == PlayerId("P2"):
        g.step(pass_command(g.observe(g.acting_seat)))

    # P1's second turn — healed to max and attack available again
    assert g.state.active_player_id == PlayerId("P1")
    _advance_to_action(g)
    assert not g.state.turn_flags.attack_used
    assert (
        g.state.get_player(PlayerId("P1")).hp
        == g.state.get_player(PlayerId("P1")).max_hp
    )


# ---------------------------------------------------------------------------
# R4.3 — Combat roll loop tests
# ---------------------------------------------------------------------------
# Strategy: evade=1 → guaranteed hit; evade=7 → guaranteed miss.


def _monster_stub(name: str, *, hp: int = 3, evade: int = 1) -> MonsterInPlay:
    return MonsterInPlay(
        card_ref=CardRef(InstanceId(name)),
        base_hp=hp,
        current_hp=hp,
        evade=evade,
        reward_coin=0,
        has_soul=False,
    )


def _make_zones(monsters: list) -> GameZones:
    ms: SlotsZone[MonsterInPlay] = SlotsZone(size=max(len(monsters), 1))
    for i, m in enumerate(monsters):
        if m is not None:
            ms.set(i, m)
    return GameZones(
        loot_deck=DeckZone(),
        loot_discard=DiscardZone(),
        treasure_deck=DeckZone(),
        treasure_discard=DiscardZone(),
        monster_deck=DeckZone(),
        monster_discard=DiscardZone(),
        shop_slots=SlotsZone(size=1),
        monster_slots=ms,
    )


def _combat_game(
    *,
    player_hp: int = 5,
    monster_hp: int = 3,
    evade: int = 1,
    n_players: int = 1,
) -> Game:
    """Return a Game already in combat against slot 0."""
    monsters = [_monster_stub("m-0", hp=monster_hp, evade=evade)]
    players = [
        PlayerState(player_id=PlayerId(f"P{i + 1}"), max_hp=player_hp, hp=player_hp)
        for i in range(n_players)
    ]
    gs = GameState.from_players(players, active_player_id=PlayerId("P1"))
    gs.phase = Phase.ACTION
    g = Game(
        state=gs,
        zones=_make_zones(monsters),
        rng=RNG(seed=0),
        allow_synthetic_cards=True,
    )
    choose_attack(g, AttackMonster(slot_index=0))
    return g


def test_first_roll_is_mandatory_while_combat_active():
    g = _combat_game()
    assert RollCombat() not in legal_commands(g)
    place_die(g)
    assert len(g.pending_rolls()) == 1


def test_roll_combat_illegal_before_attack():
    monsters = [_monster_stub("m-0")]
    p1 = PlayerState(player_id=PlayerId("P1"), max_hp=3, hp=3)
    gs = GameState.from_players([p1])
    gs.phase = Phase.ACTION
    g = Game(state=gs, zones=_make_zones(monsters))
    assert RollCombat() not in legal_commands(g)


def test_roll_combat_illegal_when_no_combat():
    p1 = PlayerState(player_id=PlayerId("P1"), max_hp=3, hp=3)
    gs = GameState.from_players([p1])
    gs.phase = Phase.ACTION
    g = Game(state=gs)
    assert RollCombat() not in legal_commands(g)


def test_roll_combat_illegal_outside_action_phase():
    g = _combat_game()
    g.state.phase = Phase.START
    assert RollCombat() not in legal_commands(g)


def test_roll_combat_illegal_when_stack_not_empty():
    from foursouls.model.effects import AppendMarkerEffect

    g = _combat_game()
    g.stack.push(
        controller_id=PlayerId("P1"),
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect=AppendMarkerEffect("x"),
    )
    assert RollCombat() not in legal_commands(g)


def test_hit_reduces_monster_hp_by_1():
    g = _combat_game(monster_hp=3, evade=1)
    hp_before = g.zones.monster_slots.get(0).current_hp
    roll_and_pass(g)
    assert g.zones.monster_slots.get(0).current_hp == hp_before - 1


def test_hit_does_not_damage_player():
    g = _combat_game(player_hp=5, evade=1)
    hp_before = g.state.get_player(PlayerId("P1")).hp
    roll_and_pass(g)
    assert g.state.get_player(PlayerId("P1")).hp == hp_before


def test_miss_reduces_player_hp_by_1():
    g = _combat_game(player_hp=5, evade=7)
    hp_before = g.state.get_player(PlayerId("P1")).hp
    roll_and_pass(g)
    g.step(PassPriority())  # resolve CombatMissDamageEffect
    assert g.state.get_player(PlayerId("P1")).hp == hp_before - 1


def test_miss_does_not_damage_monster():
    g = _combat_game(monster_hp=3, evade=7)
    hp_before = g.zones.monster_slots.get(0).current_hp
    roll_and_pass(g)
    assert g.zones.monster_slots.get(0).current_hp == hp_before


def test_roll_emits_combat_roll_result_event():
    g = _combat_game(evade=1)
    events = roll_and_pass(g).events
    roll_events = [e for e in events if isinstance(e, CombatRollResult)]
    assert len(roll_events) == 1


def test_roll_result_event_hit_fields():
    g = _combat_game(evade=1)
    events = roll_and_pass(g).events
    ev = next(e for e in events if isinstance(e, CombatRollResult))
    assert ev.is_hit is True
    assert ev.attacker_id == PlayerId("P1")
    assert ev.defender_slot == 0
    assert 1 <= ev.roll <= 6
    assert ev.evade == 1


def test_roll_result_event_miss_fields():
    g = _combat_game(evade=7)
    events = roll_and_pass(g).events
    ev = next(e for e in events if isinstance(e, CombatRollResult))
    assert ev.is_hit is False
    assert 1 <= ev.roll <= 6
    assert ev.evade == 7


def test_two_hits_reduce_monster_hp_by_2():
    g = _combat_game(monster_hp=5, evade=1)
    roll_and_pass(g)
    roll_and_pass(g)
    assert g.zones.monster_slots.get(0).current_hp == 5 - 2


def test_two_misses_reduce_player_hp_by_2():
    g = _combat_game(player_hp=5, evade=7)
    roll_and_pass(g)
    g.step(PassPriority())  # resolve first miss
    roll_and_pass(g)
    g.step(PassPriority())  # resolve second miss
    assert g.state.get_player(PlayerId("P1")).hp == 5 - 2


def test_combat_state_persists_after_roll():
    g = _combat_game(monster_hp=5, evade=1)
    roll_and_pass(g)
    assert g.combat is not None
    assert g.combat.is_active


def test_next_roll_is_mandatory_after_previous_roll():
    g = _combat_game(monster_hp=5, evade=1)
    roll_and_pass(g)
    assert RollCombat() not in legal_commands(g)
    place_die(g)
    assert len(g.pending_rolls()) == 1


def test_alternating_hit_miss_sequence():
    """Mixed evade value: verify each exchange targets the right side."""
    g = _combat_game(player_hp=5, monster_hp=5, evade=4, n_players=1)
    player_hp_before = g.state.get_player(PlayerId("P1")).hp
    monster_hp_before = g.zones.monster_slots.get(0).current_hp

    for _ in range(4):
        events = roll_and_pass(g).events
        ev = next(e for e in events if isinstance(e, CombatRollResult))
        if not ev.is_hit:
            g.step(PassPriority())  # resolve CombatMissDamageEffect
        p_hp = g.state.get_player(PlayerId("P1")).hp
        m_hp = g.zones.monster_slots.get(0).current_hp
        if ev.is_hit:
            assert m_hp < monster_hp_before or p_hp == player_hp_before
        else:
            assert p_hp < player_hp_before or m_hp == monster_hp_before
        player_hp_before = p_hp
        monster_hp_before = m_hp


def test_priority_resets_to_attacker_after_roll():
    g = _combat_game(n_players=2)
    roll_and_pass(g)
    assert g.priority.current() == PlayerId("P1")


def test_player_hp_never_goes_below_zero():
    g = _combat_game(player_hp=1, evade=7)
    roll_and_pass(g)  # miss → CombatMissDamageEffect on stack
    g.step(PassPriority())  # resolves → hp 1 → 0, player dies, combat ends
    assert g.state.get_player(PlayerId("P1")).hp == 0
    pass_death(g)
    assert g.combat is None


def test_monster_hp_never_goes_below_zero():
    g = _combat_game(monster_hp=1, evade=1)
    defeated = g.zones.monster_slots.get(0)
    roll_and_pass(g)
    assert defeated.current_hp == 0
    assert g.zones.monster_slots.get(0) is not defeated
