"""R17.3 damage outcome: attempted, prevented and committed damage."""

from __future__ import annotations

import pytest

from foursouls.cards.loot import BOMB_BANG, LOOT_COIN, SOUL_HEART, TWO_CENTS
from foursouls.cards.monsters import (
    CARRION_QUEEN,
    HEADLESS_HORSEMAN,
    HORF,
    THE_DUKE_OF_FLIES,
)
from foursouls.cards.treasures import DRY_BABY, YUM_HEART
from foursouls.cli.render import render_events
from foursouls.engine.event_dispatcher import _ABILITY_EVENT_TYPES
from foursouls.engine.events import DamageDealt, DamageOutcome, DamageUse
from foursouls.model.commands import AttackMonster, PassPriority
from tests.acceptance.test_combat_preview import A, B, cycle, ref
from tests.acceptance.test_combat_preview import setup as combat_setup
from tests.roll_support import choose_attack, place_die


def act(game, actor, key):
    """Pass priority to ``actor`` and step the exact command offered as ``key``."""
    if game.acting_seat != actor:
        game.step(PassPriority(), actor=game.acting_seat)
    assert game.acting_seat == actor
    (action,) = (a for a in game.get_legal_actions() if a.key == key)
    return list(game.step(action.command, actor=actor).events)


def attack(game):
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)


def settle(game, cycles=4):
    """Pass priority until the scripted dice run out or the stack settles."""
    events = []
    for _ in range(cycles):
        try:
            events.extend(cycle(game))
        except RuntimeError:  # the scripted dice ran out
            break
    return events


def outcome_lines(view, debug=False):
    lines = render_events(view.events, debug=debug).split("\n")
    return [line for line in lines if line.startswith("  > Damage from")]


def _yum_heart_on_hit(monkeypatch, secret=LOOT_COIN):
    game = combat_setup(
        monkeypatch,
        [6],
        loot=(ref("secret", secret),),
        b_items=(ref("yum", YUM_HEART),),
    )
    attack(game)
    events = list(cycle(game))  # the hit is final; its damage waits on the stack
    events += act(game, B, "item:yum:m:0:defender:monster_slot:1")
    return game, events + settle(game)


def test_whole_damage_shield_fully_prevents_a_hit(monkeypatch):
    game, events = _yum_heart_on_hit(monkeypatch)
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    assert (outcome.attempted, outcome.prevented, outcome.committed) == (1, 1, 0)
    assert outcome.used == (DamageUse("whole_damage_shield", 1),)
    assert not any(isinstance(e, DamageDealt) for e in events)
    assert game.zones.monster_slots.get(0).current_hp == 2
    assert outcome_lines(game.observe(A, events=events)) == [
        "  > Damage from A to Clotty (position 1): 1 attempted, 1 prevented,"
        " 0 dealt (prevent the next damage \u00d71)"
    ]
    game.assert_card_conservation()


def test_partial_prevention_commits_the_rest(monkeypatch):
    game = combat_setup(
        monkeypatch, [1], monster=HEADLESS_HORSEMAN, loot=(ref("heart", SOUL_HEART),)
    )
    attack(game)
    events = list(cycle(game))  # the miss deals the Horseman's 2 ATK to A
    events += act(game, A, "play:SOUL_HEART:heart:p:A")
    events += settle(game)
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    (dealt,) = (e for e in events if isinstance(e, DamageDealt))
    assert (outcome.attempted, outcome.prevented, outcome.committed) == (2, 1, 1)
    assert outcome.used == (DamageUse("shield", 1),)
    assert dealt.amount == outcome.committed
    assert events.index(outcome) < events.index(dealt)
    assert game.state.get_player(A).hp == 4
    assert outcome_lines(game.observe(B, events=events)) == [
        "  > Damage from Headless Horseman (position 1) to A: 2 attempted,"
        " 1 prevented, 1 dealt (shield 1)"
    ]


def test_outcome_names_a_target_that_has_left_play(monkeypatch):
    game = combat_setup(monkeypatch, [6])
    game.state.get_player(A).attack = 2  # lethal for Clotty's 2 HP
    attack(game)
    events = settle(game)
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    assert outcome.committed == 2
    # The killed incarnation left play; its copy may have returned as a new one.
    assert not game.zone_identities.is_active(outcome.target_zone_entry_id)
    view = game.observe(B, events=events)
    assert outcome_lines(view) == [
        "  > Damage from A to Clotty (position 1): 2 attempted, 0 prevented, 2 dealt"
    ]
    assert outcome_lines(view, debug=True) == [
        "  > Damage from A to Clotty (position 1, slot 0, copy defender):"
        " 2 attempted, 0 prevented, 2 dealt"
    ]


def test_ability_damage_names_its_source_card(monkeypatch):
    game = combat_setup(monkeypatch, [], loot=(ref("bomb", BOMB_BANG),))
    events = act(game, A, "play:BOMB!:bomb:p:B") + settle(game)
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    assert (outcome.damage_type, outcome.committed) == ("ability", 1)
    assert outcome_lines(game.observe(A, events=events)) == [
        "  > Damage from A's Bomb! to B: 1 attempted, 0 prevented, 1 dealt"
    ]


def test_outcome_is_public_log_only_and_debug_uses_the_seat_view(monkeypatch):
    assert DamageOutcome.__name__ not in _ABILITY_EVENT_TYPES  # never dispatched
    game, events = _yum_heart_on_hit(monkeypatch, secret=LOOT_COIN)
    other, other_events = _yum_heart_on_hit(monkeypatch, secret=TWO_CENTS)
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    for seat in (A, B):
        assert outcome in game.observe(seat, events=events).events
    # A's hidden hand differs; B's debug narrative does not.
    seen = game.observe(B, events=events)
    other_seen = other.observe(B, events=other_events)
    assert outcome_lines(seen, debug=True) == [
        "  > Damage from A to Clotty (position 1, slot 0, copy defender):"
        " 1 attempted, 1 prevented, 0 dealt (prevent the next damage \u00d71)"
    ]
    assert render_events(seen.events, debug=True) == render_events(
        other_seen.events, debug=True
    )
    assert "slot" not in "\n".join(outcome_lines(seen))


def test_event_damage_names_its_origin_without_changing_damage_dealt(monkeypatch):
    from foursouls.cards.monsters import CURSED_CHEST
    from foursouls.rulesets.common.effects import DealDamageEffect

    game = combat_setup(monkeypatch, [])
    chest = ref("chest", CURSED_CHEST)
    # The Cursed Chest's printed damage records no source in its proposal.
    DealDamageEffect(player_id=B, amount=1, game=game, origin_ref=chest).apply(
        game.state
    )
    events = list(game.log.events)
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    (dealt,) = (e for e in events if isinstance(e, DamageDealt))
    assert (outcome.source_card_ref, dealt.source_card_ref) == (chest, None)
    assert outcome_lines(game.observe(A, events=events)) == [
        "  > Damage from Cursed Chest to B: 1 attempted, 0 prevented, 1 dealt"
    ]


def test_monster_ability_damage_is_not_shown_as_the_active_players_card():
    from foursouls.cards.monsters import THE_BLOAT
    from foursouls.rulesets.common.combat import place_monster_card
    from tests.acceptance.test_sprint13_5_integration import (
        _game,
        _ref,
        _resolve_all,
    )

    game = _game(seed=73, player_names=("A", "B", "C"))
    place_monster_card(game, 0, _ref("bloat", THE_BLOAT))  # damages another player
    events = list(game.log.events) + list(_resolve_all(game))
    (outcome,) = (e for e in events if isinstance(e, DamageOutcome))
    assert (outcome.source_player_id, outcome.source_zone) == (A, "monster_slot")
    for seat in game.state.turn_order:
        (line,) = outcome_lines(game.observe(seat, events=events))
        assert line.startswith("  > Damage from The Bloat to "), line


@pytest.mark.parametrize(
    ("monster", "faces", "items", "expected"),
    [
        # A replacement adds damage: the increase is shown, not hidden.
        (
            HORF,
            [2],
            (),
            "Horf (position 1) to A: 1 attempted, 1 added, 0 prevented,"
            " 2 dealt (Horf +1 damage)",
        ),
        (
            THE_DUKE_OF_FLIES,
            [6, 1],
            (),
            "A to The Duke Of Flies (position 1):"
            " 1 attempted, 1 prevented, 0 dealt (The Duke Of Flies prevents it on a roll of 1)",
        ),
        (
            CARRION_QUEEN,
            [4],
            (),
            "A to Carrion Queen (position 1): 1 attempted,"
            " 1 prevented, 0 dealt (Carrion Queen prevents this damage)",
        ),
        (
            HEADLESS_HORSEMAN,
            [1],
            (DRY_BABY,),
            "Headless Horseman (position 1) to A:"
            " 2 attempted, 1 prevented, 1 dealt (damage cap 1)",
        ),
    ],
)
def test_outcome_lists_replacements_and_caps_used(
    monkeypatch, monster, faces, items, expected
):
    game = combat_setup(
        monkeypatch,
        faces,
        monster=monster,
        items=tuple(ref(f"item-{n}", card) for n, card in enumerate(items)),
    )
    attack(game)
    events = settle(game, cycles=6)
    (line,) = outcome_lines(game.observe(B, events=events))
    assert line == "  > Damage from " + expected
