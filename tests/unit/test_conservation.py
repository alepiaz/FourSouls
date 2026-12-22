"""Physical card invariants for real demo profiles and fault injection."""

from dataclasses import replace

import pytest

from foursouls.cards.characters import ISAAC
from foursouls.cards.loot import DIME, LOOT_COIN
from foursouls.cli.app import build_demo_game
from foursouls.engine.conservation import CardConservationError, physical_locations
from foursouls.engine.rng import RNG
from foursouls.model.commands import PassPriority
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.profiles import MIXED_EDITION_DEMO
from foursouls.rulesets.common.setup import setup_game


@pytest.mark.parametrize("n_players", [2, 4])
def test_manifest_matches_real_demo_profile(n_players):
    game = build_demo_game([f"P{i}" for i in range(n_players)], check_conservation=True)
    expected = (
        MIXED_EDITION_DEMO.deck("loot")
        + MIXED_EDITION_DEMO.deck("monster")
        + MIXED_EDITION_DEMO.deck("treasure")
    )
    manifest = game.physical_manifest
    assert manifest is not None
    assert len(manifest.cards) == len(expected) + 2 * n_players
    assert set(expected).issubset(manifest.cards)
    assert len(list(physical_locations(game))) == len(manifest.cards)
    assert {str(ref.instance_id) for ref in manifest.cards} >= {
        f"{prefix}-{i}" for prefix in ("char", "eternal") for i in range(n_players)
    }
    game.assert_card_conservation()


def test_duplicate_initial_instance_rejected_before_dealing():
    player = PlayerState(player_id=PlayerId("P1"), max_hp=2, hp=2)
    state = GameState.from_players([player])
    loot = MIXED_EDITION_DEMO.deck("loot")
    with pytest.raises(CardConservationError, match="duplicate input instance.*loot-0"):
        setup_game(
            state,
            loot_cards=loot + [loot[0]],
            treasure_cards=[],
            monster_cards=[],
            rng=RNG(seed=0),
            check_conservation=True,
        )
    assert not player.hand and not player.items


def test_generated_eternal_collision_rejected_before_dealing():
    player = PlayerState(
        player_id=PlayerId("P1"),
        max_hp=2,
        hp=2,
        character=ItemInPlay(CardRef(InstanceId("char"), ISAAC)),
    )
    state = GameState.from_players([player])
    with pytest.raises(CardConservationError, match="eternal-0.*generated_eternal"):
        setup_game(
            state,
            loot_cards=[CardRef(InstanceId("eternal-0"), LOOT_COIN)],
            treasure_cards=[],
            monster_cards=[],
            rng=RNG(seed=0),
            check_conservation=True,
        )
    assert not player.hand and not player.items


def test_post_setup_snapshot_checked_against_input_not_itself(monkeypatch):
    # Simulate a lost card during setup, rather than silently blessing the output.
    monkeypatch.setattr(
        RNG, "shuffle", lambda self, items: items.pop() if items else None
    )
    with pytest.raises(CardConservationError, match="missing"):
        build_demo_game(check_conservation=True)


@pytest.mark.parametrize(
    "fault,diagnostic",
    [
        ("duplicate", "duplicate"),
        ("missing", "missing"),
        ("unexpected", "unexpected"),
        ("changed", "changed definition"),
    ],
)
def test_boundary_checker_reports_corruption(fault, diagnostic):
    game = build_demo_game(check_conservation=True)
    ref = game.zones.loot_deck.cards[0]
    if fault == "duplicate":
        game.zones.loot_discard.add(ref)
    elif fault == "missing":
        game.zones.loot_deck.cards.remove(ref)
    elif fault == "unexpected":
        game.zones.loot_discard.add(CardRef(InstanceId("injected"), LOOT_COIN))
    else:
        game.zones.loot_deck.cards[0] = replace(
            ref,
            card_id=DIME if ref.card_id != DIME else LOOT_COIN,
        )
    with pytest.raises(CardConservationError, match=diagnostic):
        game.step(PassPriority())


def test_default_factory_does_not_enable_debug_assertions():
    assert build_demo_game().physical_manifest is None
