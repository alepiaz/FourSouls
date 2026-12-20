"""R17.3 combat preview projected from the authoritative combat queries."""

from __future__ import annotations

import copy

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import LOOT_COIN, TWO_CENTS
from foursouls.cards.monsters import (
    CARRION_QUEEN,
    CLOTTY,
    HEADLESS_HORSEMAN,
    HORF,
    THE_DUKE_OF_FLIES,
)
from foursouls.cards.treasures import THE_D6
from foursouls.cli.app import build_demo_game
from foursouls.cli.render import render_board
from foursouls.engine.dice import attack_roll_is_live
from foursouls.engine.events import CombatRollResult
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    ChooseTarget,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import RollTarget
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, place_die, reach_action

A, B = PlayerId("A"), PlayerId("B")
# Base Game V2 monsters registered by R26 ready designs pack B.
HOPPER, PIN = CardId("HOPPER"), CardId("PIN")


def ref(name, card):
    return CardRef(InstanceId(name), card)


def setup(
    monkeypatch, faces, *, monster=CLOTTY, loot=(), other=(), items=(), b_items=()
):
    a, b = PlayerState(A, 5, 5), PlayerState(B, 5, 5)
    a.hand.extend(loot)
    b.hand.extend(other)
    for item in items:
        a.gain_treasure(item)
    for item in b_items:
        b.gain_treasure(item)
    game = setup_game(
        GameState.from_players([a, b]),
        loot_cards=[ref(f"coin-{n}", LOOT_COIN) for n in range(10)],
        monster_cards=[ref("defender", monster)],
        treasure_cards=[],
        rng=RNG(seed=0),
        check_conservation=True,
    )
    reach_action(game)
    rolls = iter(faces)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    return game


def cycle(game):
    return tuple(
        event
        for _ in game.state.turn_order
        for event in game.step(PassPriority(), actor=game.acting_seat).events
    )


def state_digest(game):
    """Everything an observation must leave untouched."""
    return (
        game.rng._r.getstate(),
        game.zone_identities.active_bindings(),
        tuple(item.stack_id for item in game.stack.items()),
        tuple(game.log.events),
        dict(game.state.turn_flags.finalized_attack_rolls),
        copy.deepcopy(
            [
                (m.current_hp, m.prevent_damage, m.prevent_damage_instances)
                for m in game.zones.monster_slots.slots
                if m is not None
            ]
        ),
        tuple(
            (p.hp, p.prevent_damage, p.prevent_damage_instances)
            for p in game.state.players.values()
        ),
    )


def preview_lines(view, debug=False):
    lines = render_board(view, debug=debug).split("\n")
    start = lines.index("Combat preview")
    return [line.strip() for line in lines[start + 1 :] if line.startswith("  ")][:3]


def test_preview_follows_a_pending_die_from_miss_to_hit(monkeypatch):
    magician = ref("magician", CardId("I_THE_MAGICIAN"))
    game = setup(monkeypatch, [2], loot=(magician,))
    assert game.observe(A).combat_preview is None

    choose_attack(game, AttackMonster(0), actor=A)
    waiting = game.observe(A).combat_preview
    assert (waiting.attacker, waiting.slot, waiting.monster.name) == (A, 0, "Clotty")
    assert (waiting.required_roll, waiting.roll, waiting.is_hit) == (3, None, None)
    assert preview_lines(game.observe(A))[:2] == [
        "A attacks Clotty (position 1) · hits on 3+",
        "Waiting for the attack roll",
    ]

    place_die(game)
    (die,) = game.pending_rolls()
    before = state_digest(game)
    miss = game.observe(A).combat_preview
    assert state_digest(game) == before
    assert (miss.roll, miss.roll_stack_id, miss.is_hit, miss.damage) == (
        2,
        die.stack_id,
        False,
        1,
    )
    assert preview_lines(game.observe(B))[1] == (
        "Attack roll 2: provisional miss, 1 damage to A before replacement"
    )

    game.step(PlayLoot(magician, RollTarget(die.stack_id)), actor=A)
    cycle(game)
    decision = game.pending_decision
    game.step(ChooseTarget(decision.decision_id, RollTarget(die.stack_id, 6)), actor=A)
    hit = game.observe(A).combat_preview
    assert (hit.roll, hit.is_hit, hit.damage) == (6, True, 1)
    assert preview_lines(game.observe(A))[1] == (
        "Attack roll 6: provisional hit, 1 damage to Clotty before replacement"
    )

    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert (result.roll, result.is_hit, result.attack_stat) == (6, True, hit.damage)
    game.assert_card_conservation()


def test_preview_refreshes_after_an_opponent_rerolls_the_die(monkeypatch):
    d6 = ref("d6", THE_D6)
    game = setup(monkeypatch, [1, 5], b_items=(d6,))
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    (die,) = game.pending_rolls()
    assert game.observe(B).combat_preview.is_hit is False
    game.step(PassPriority(), actor=A)
    game.step(ActivateItem(d6.instance_id, RollTarget(die.stack_id)), actor=B)
    cycle(game)
    (rerolled,) = game.pending_rolls()
    assert (rerolled.stack_id, rerolled.value) == (die.stack_id, 5)
    preview = game.observe(A).combat_preview
    assert (preview.roll, preview.is_hit, preview.damage) == (5, True, 1)
    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert (result.roll, result.is_hit, result.attack_stat) == (5, True, 1)


def test_preview_follows_a_live_evasion_change_from_a_card(monkeypatch):
    # No production card changes evasion while an attack die is pending. The
    # Headless Horseman's death replacement raises it during the same attack.
    game = setup(monkeypatch, [6, 3], monster=HEADLESS_HORSEMAN)
    game.state.get_player(A).attack = 3  # lethal for the Horseman's 3 HP
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    assert game.observe(A).combat_preview.required_roll == 3
    cycle(game)  # the hit is final
    cycle(game)  # the lethal hit resolves; the replacement adds 1 evasion
    assert game.zones.monster_slots.get(0).current_hp == 2
    assert preview_lines(game.observe(A))[0].endswith("hits on 4+")
    place_die(game)
    miss = game.observe(A).combat_preview
    assert (miss.required_roll, miss.roll, miss.is_hit) == (4, 3, False)
    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert (result.evade, result.is_hit) == (4, False)


def test_final_row_keeps_the_evasion_its_roll_was_compared_with(monkeypatch):
    game = setup(monkeypatch, [3])
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert (result.evade, result.is_hit) == (3, True)
    # A later evasion change cannot undo the final hit waiting on the stack.
    game.zones.monster_slots.get(0).evade_bonus = 1
    final = game.observe(A).combat_preview
    assert (final.required_roll, final.is_hit, final.finalized) == (3, True, True)
    assert preview_lines(game.observe(A))[:2] == [
        "A attacks Clotty (position 1) · hits on 3+",
        "Attack roll 3: final hit, 1 damage to Clotty before replacement",
    ]


def test_final_miss_lists_the_monster_replacement(monkeypatch):
    game = setup(monkeypatch, [2], monster=HORF)
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert not result.is_hit
    final = game.observe(B).combat_preview
    assert (final.is_hit, final.finalized, final.recipient_player) == (False, True, A)
    assert preview_lines(game.observe(B))[1:] == [
        "Attack roll 2: final miss, 1 damage to A before replacement",
        "Shields and replacements: Horf +1 damage",
    ]


def test_final_row_stays_while_its_rolled_replacement_resolves(monkeypatch):
    game = setup(monkeypatch, [6, 1], monster=THE_DUKE_OF_FLIES)
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    cycle(game)  # the hit is final
    cycle(game)  # the damage starts resolving and rolls for the Duke's prevention
    (prevention,) = game.pending_rolls()
    assert prevention.category is RollCategory.NON_ATTACK
    resolving = game.observe(A).combat_preview
    assert (resolving.roll, resolving.is_hit, resolving.finalized) == (6, True, True)
    assert preview_lines(game.observe(A))[1:] == [
        "Attack roll 6: final hit, 1 damage to The Duke Of Flies before replacement",
        "Shields and replacements: The Duke Of Flies prevents it on a roll of 1",
    ]


@pytest.mark.parametrize(("faces", "expected_attack"), [([5], 2), ([1, 5], 1)])
def test_preview_uses_the_next_attack_roll_occurrence(
    monkeypatch, tmp_path, faces, expected_attack
):
    from foursouls.cards.treasures import TREASURE_REGISTRY, _load_registry

    fixture = tmp_path / "treasures.yaml"
    fixture.write_text(
        """R25_FIRST_ROLL:
  name: First roll fixture
  abilities:
    - ability_id: first_roll_attack
      kind: static
      conditions:
        - {type: attack_roll_occurrence}
      effects:
        - {type: modify_controller_stats, attack_delta: 1}
""",
        encoding="utf-8",
    )
    card_id = CardId("R25_FIRST_ROLL")
    monkeypatch.setitem(TREASURE_REGISTRY, card_id, _load_registry(fixture)[card_id])
    game = setup(monkeypatch, faces, items=(ref("first", card_id),))
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    if len(faces) == 2:
        assert game.observe(A).combat_preview.is_hit is False
        cycle(game)  # the first roll misses
        cycle(game)  # miss damage
        place_die(game)
    before = state_digest(game)
    preview = game.observe(A).combat_preview
    assert state_digest(game) == before
    # The bonus applies to the first finalized attack roll only.
    assert (preview.roll, preview.is_hit, preview.damage) == (5, True, expected_attack)
    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert result.attack_stat == preview.damage


@pytest.mark.parametrize(
    ("monster", "face", "shields"),
    [
        (CARRION_QUEEN, 4, ["{name} prevents this damage"]),
        (CARRION_QUEEN, 6, []),
        (THE_DUKE_OF_FLIES, 6, ["{name} prevents it on a roll of 1"]),
        (HORF, 2, ["{name} +1 damage"]),
        (HORF, 3, []),
        (HOPPER, 6, ["{name} prevents this damage"]),
        (HOPPER, 5, []),
        (PIN, 6, ["{name} prevents this damage"]),
        (PIN, 5, []),
    ],
)
def test_preview_lists_matching_replacements_separately(
    monkeypatch, monster, face, shields
):
    game = setup(monkeypatch, [face], monster=monster)
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    before = state_digest(game)
    view = game.observe(A)
    assert state_digest(game) == before
    preview = view.combat_preview
    assert preview.damage == 1  # before replacement
    lines = preview_lines(view)
    if shields:
        expected = "; ".join(s.format(name=preview.monster.name) for s in shields)
        assert lines[2] == "Shields and replacements: " + expected
    else:
        assert not any(line.startswith("Shields") for line in lines)


def _shielded_hit(monkeypatch, secret):
    game = setup(monkeypatch, [6], other=(ref("secret", secret),))
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    monster = game.zones.monster_slots.get(0)
    monster.prevent_damage, monster.prevent_damage_instances = 1, 1
    game.state.get_player(A).prevent_damage = 2  # applies to miss damage only
    return game


def test_preview_lists_recipient_shields_and_keeps_debug_ids_out_of_normal_view(
    monkeypatch,
):
    game = _shielded_hit(monkeypatch, LOOT_COIN)
    view = game.observe(A)
    assert [(s.kind, s.amount) for s in view.combat_preview.shields] == [
        ("whole_damage_shield", 1),
        ("shield", 1),
    ]
    assert preview_lines(view)[2] == (
        "Shields and replacements: prevent the next damage \u00d71; shield 1"
    )
    normal = "\n".join(preview_lines(view))
    debug = "\n".join(preview_lines(view, debug=True))
    (die,) = game.pending_rolls()
    assert "slot" not in normal and "#" not in normal
    assert "(position 1, slot 0)" in debug and f"[roll #{die.stack_id}]" in debug

    # Debug renders the same seat observation: B's hidden hand does not change it.
    other = _shielded_hit(monkeypatch, TWO_CENTS)
    assert render_board(game.observe(A), debug=True) == render_board(
        other.observe(A), debug=True
    )


def test_miss_preview_lists_the_attacker_shield(monkeypatch):
    game = setup(monkeypatch, [1])
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    game.state.get_player(A).prevent_damage = 2
    game.state.get_player(A).damage_cap = 1
    lines = preview_lines(game.observe(B))
    assert (
        lines[1] == "Attack roll 1: provisional miss, 1 damage to A before replacement"
    )
    assert lines[2] == "Shields and replacements: damage cap 1; shield 2"


def test_finalized_damage_is_shown_until_the_killed_monster_ends_the_preview(
    monkeypatch,
):
    game = setup(monkeypatch, [6], monster=HORF)
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    result = next(e for e in cycle(game) if isinstance(e, CombatRollResult))
    assert result.is_hit
    assert game.stack.top().metadata.kind is StackKind.COMBAT_DAMAGE
    final = game.observe(B).combat_preview
    assert (final.roll, final.is_hit, final.damage, final.finalized) == (
        6,
        True,
        1,
        True,
    )
    assert (final.roll_stack_id, final.recipient_player) == (None, None)
    assert preview_lines(game.observe(B))[1] == (
        "Attack roll 6: final hit, 1 damage to Horf before replacement"
    )
    cycle(game)  # the hit kills Horf; its death waits on the stack
    assert game.zones.monster_slots.get(0).current_hp == 0
    view = game.observe(A)
    assert view.combat_preview is None
    assert "Combat preview" not in render_board(view)


@pytest.mark.parametrize("seed", [0, 1])
def test_seeded_previews_match_the_finalized_combat_result(seed):
    game = build_demo_game(seed=seed, check_conservation=False)
    checked = 0
    for _ in range(4000):
        if game.game_over:
            break
        actor = game.acting_seat
        view = game.observe(actor)
        preview = view.combat_preview
        # A preview is shown only while the attack can still roll or deal damage.
        assert preview is None or attack_roll_is_live(game, game.combat)
        events = game.step(choose_command(view), actor=actor).events
        for event in events:
            if (
                isinstance(event, CombatRollResult)
                and preview is not None
                and preview.roll == event.roll
            ):
                assert (preview.is_hit, preview.damage) == (
                    event.is_hit,
                    max(0, event.attack_stat),
                )
                assert preview.required_roll == event.evade
                checked += 1
    assert checked
