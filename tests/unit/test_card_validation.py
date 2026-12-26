"""Production card ID validation and explicit synthetic fixture isolation."""

from copy import deepcopy
from dataclasses import replace

import pytest

from foursouls.cards.characters import _REGISTRY as characters
from foursouls.cards.characters import ISAAC, get_character_def
from foursouls.cards.loot import DIME, LOOT_COIN
from foursouls.cards.monsters import FLY, MONSTRO, get_monster_def, make_monster_in_play
from foursouls.cards.treasures import DRY_BABY, LUCKY_FOOT, THE_D6, TREASURE_REGISTRY
from foursouls.cards.validation import InvalidCardDefinition
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonsterDeck,
    BuyShop,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.combat import (
    place_monster_card,
    refill_vacant_monster_slot,
)
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, declare_purchase, reach_action


def _ref(name, card_id):
    return CardRef(InstanceId(name), card_id)


def _state():
    return GameState.from_players(
        [
            PlayerState(
                player_id=PlayerId("P1"),
                hp=2,
                max_hp=2,
                cents=10,
                character=ItemInPlay(_ref("char-1", ISAAC)),
            ),
            PlayerState(player_id=PlayerId("P2"), hp=2, max_hp=2),
        ]
    )


def _inputs():
    return dict(
        loot_cards=[_ref(f"loot-{i}", LOOT_COIN) for i in range(8)],
        treasure_cards=[_ref(f"treasure-{i}", DRY_BABY) for i in range(3)],
        monster_cards=[_ref(f"monster-{i}", FLY) for i in range(3)],
    )


@pytest.mark.parametrize(
    "key,category,wrong_id",
    [
        ("loot_cards", "loot", FLY),
        ("treasure_cards", "treasure", DIME),
        ("monster_cards", "monster", DRY_BABY),
    ],
)
@pytest.mark.parametrize("kind", ["typo", "missing", "empty", "wrong_category"])
def test_bad_deck_ref_rejected_before_setup_mutation(key, category, wrong_id, kind):
    state = _state()
    inputs = _inputs()
    bad_id = {
        "typo": CardId("NOT_REGISTERED"),
        "missing": None,
        "empty": CardId(""),
        "wrong_category": wrong_id,
    }[kind]
    inputs[key][-1] = _ref("bad-instance", bad_id)
    before = deepcopy(state)
    decks_before = deepcopy(inputs)
    rng = RNG(seed=42)
    rng_before = rng._r.getstate()

    with pytest.raises(InvalidCardDefinition) as exc:
        setup_game(state, **inputs, rng=rng, starter_id=PlayerId("P2"))

    assert f"{category}_deck[" in str(exc.value)
    assert "bad-instance" in str(exc.value)
    assert repr(bad_id) in str(exc.value)
    assert state == before and inputs == decks_before
    assert rng._r.getstate() == rng_before


@pytest.mark.parametrize(
    "zone,wrong_id",
    [
        ("character", DIME),
        ("items[0]", FLY),
        ("hand[0]", ISAAC),
    ],
)
@pytest.mark.parametrize("kind", ["typo", "missing", "wrong_category"])
def test_bad_supplied_player_ref_is_rejected(zone, wrong_id, kind):
    state = _state()
    player = state.get_player(PlayerId("P2"))
    bad_id = {
        "typo": CardId("NOT_REGISTERED"),
        "missing": None,
        "wrong_category": wrong_id,
    }[kind]
    bad = _ref("bad-player-card", bad_id)
    if zone == "character":
        player.character = ItemInPlay(bad)
    elif zone == "items[0]":
        player.items.append(ItemInPlay(bad, eternal=True))
    else:
        player.hand.append(bad)
    before = deepcopy(state)
    rng = RNG(seed=42)
    rng_before = rng._r.getstate()
    with pytest.raises(InvalidCardDefinition) as exc:
        setup_game(state, **_inputs(), rng=rng)
    assert f"P2.{zone}" in str(exc.value) and repr(bad_id) in str(exc.value)
    assert state == before and rng._r.getstate() == rng_before


@pytest.mark.parametrize("bad_id", [CardId("NOT_REGISTERED"), FLY])
def test_bad_configured_starting_eternal_rejected_before_dealing(monkeypatch, bad_id):
    monkeypatch.setitem(
        characters, ISAAC, replace(characters[ISAAC], starting_eternal=bad_id)
    )
    state = _state()
    before = deepcopy(state)
    rng = RNG(seed=42)
    rng_before = rng._r.getstate()
    with pytest.raises(InvalidCardDefinition, match="P1.starting_eternal"):
        setup_game(state, **_inputs(), rng=rng)
    assert state == before and rng._r.getstate() == rng_before


def test_registered_roll_control_card_is_loaded():
    inputs = _inputs()
    inputs["treasure_cards"] = [_ref("lucky", LUCKY_FOOT)]
    game = setup_game(_state(), **inputs, rng=RNG(seed=0))
    assert game.zones.shop_slots.get(0).card_id == LUCKY_FOOT
    assert TREASURE_REGISTRY[LUCKY_FOOT].make_tap_effect is not None
    assert game.state.get_player(PlayerId("P1")).items[0].card_ref.card_id == THE_D6
    assert not game.allow_synthetic_cards


@pytest.mark.parametrize("bad_id", [None, CardId("CLOTY"), DIME])
def test_definition_factories_are_strict_by_default(bad_id):
    with pytest.raises(InvalidCardDefinition):
        get_monster_def(bad_id)
    with pytest.raises(InvalidCardDefinition, match="bad-monster"):
        make_monster_in_play(_ref("bad-monster", bad_id))
    with pytest.raises(InvalidCardDefinition):
        get_character_def(bad_id)


def test_synthetic_fixtures_require_explicit_opt_in():
    missing = _ref("synthetic-monster", None)
    with pytest.raises(InvalidCardDefinition):
        make_monster_in_play(missing)
    monster = make_monster_in_play(missing, allow_synthetic_cards=True)
    assert monster.card_ref == missing and monster.base_hp == 1
    game = setup_game(
        _state(),
        loot_cards=[],
        treasure_cards=[],
        monster_cards=[missing],
        rng=RNG(seed=0),
        allow_synthetic_cards=True,
    )
    assert game.zones.monster_slots.get(0).card_ref == missing
    assert game.allow_synthetic_cards
    with pytest.raises(InvalidCardDefinition, match="registered as loot"):
        setup_game(
            _state(),
            loot_cards=[],
            treasure_cards=[],
            monster_cards=[_ref("wrong-category", DIME)],
            rng=RNG(seed=0),
            allow_synthetic_cards=True,
        )


def _action_game():
    game = setup_game(_state(), **_inputs(), rng=RNG(seed=0))
    reach_action(game)
    assert game.state.phase == Phase.ACTION
    return game


@pytest.mark.parametrize("bad_id", [None, CardId("TYPO"), DIME])
def test_invalid_monster_entry_does_not_replace_existing_occupant(bad_id):
    game = _action_game()
    zones = game.zones
    original = zones.monster_slots.get(0)
    with pytest.raises(InvalidCardDefinition, match="monster_slot"):
        place_monster_card(game, 0, _ref("bad", bad_id), cover=True)
    assert zones.monster_slots.get(0) is original
    assert zones.monster_slots.covered[0] == []


def test_invalid_refill_is_not_drawn():
    game = _action_game()
    zones = game.zones
    zones.monster_slots.clear(0)
    bad = _ref("bad-refill", CardId("TYPO"))
    zones.monster_deck.put_on_top(bad)
    with pytest.raises(InvalidCardDefinition, match="monster_deck refill"):
        refill_vacant_monster_slot(game, 0)
    assert zones.monster_deck.peek() == bad
    assert zones.monster_slots.get(0) is None


def test_invalid_reveal_does_not_consume_attack_or_draw():
    game = _action_game()
    bad = _ref("bad-reveal", DIME)
    game.zones.monster_deck.put_on_top(bad)
    with pytest.raises(InvalidCardDefinition, match="monster_deck reveal"):
        choose_attack(game, AttackMonsterDeck())
    assert not game.state.turn_flags.attack_used
    assert game.pending_deck_attack is None
    assert game.zones.monster_deck.peek() == bad


def test_invalid_pending_monster_not_consumed():
    game = _action_game()
    bad = _ref("bad-pending", None)
    game.pending_deck_attack = bad
    before = game.zones.monster_slots.get(0)
    with pytest.raises(InvalidCardDefinition, match="pending_deck_attack"):
        game.step(PlaceRevealedMonster(0))
    assert game.pending_deck_attack == bad
    assert game.zones.monster_slots.get(0) is before


@pytest.mark.parametrize("location", ["slot", "refill"])
def test_invalid_shop_ref_does_not_charge_or_move_cards(location):
    game = _action_game()
    player = game.state.get_player(PlayerId("P1"))
    bad = _ref("bad-shop", MONSTRO)
    if location == "slot":
        game.zones.shop_slots.set(0, bad)
    else:
        game.zones.treasure_deck.put_on_top(bad)
    before = (
        list(game.zones.shop_slots.slots),
        list(game.zones.treasure_deck.cards),
        list(player.items),
        player.cents,
    )
    declare_purchase(game)
    with pytest.raises(InvalidCardDefinition, match="shop"):
        game.step(BuyShop(0))
    assert (
        game.zones.shop_slots.slots,
        game.zones.treasure_deck.cards,
        player.items,
        player.cents,
    ) == before
    assert game.purchase_choice_pending


@pytest.mark.parametrize("bad_id", [None, CardId("TYPO"), FLY])
def test_invalid_loot_play_does_not_consume_card_or_quota(bad_id):
    game = _action_game()
    player = game.state.get_player(PlayerId("P1"))
    bad = _ref("bad-loot", bad_id)
    player.hand.append(bad)
    before = list(player.hand)
    # FLY / unknown / None have no target metadata, so the current legality
    # path offers the command. Ingress still rejects before paying the cost.
    with pytest.raises(InvalidCardDefinition, match="loot play"):
        game.step(PlayLoot(card_ref=bad))
    assert player.hand == before
    assert game.state.turn_flags.loot_plays_used == 0
    assert game.stack.empty()
    assert game.zones.loot_discard.empty()
