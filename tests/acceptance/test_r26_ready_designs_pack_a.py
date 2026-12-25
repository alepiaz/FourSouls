"""R26 ready designs pack A: seven no-primitive passive treasures.

Printed card text (Base Game V2, official card pages):
- Breakfast: "+1 HP"
- Dinner: "+1 HP"
- Synthoil: "You have +1 to attack rolls."
- Steamy Sale!: "Shop items you purchase cost 5 cents less."
- Empty Vessel: "When you have 0 loot cards in your hand, you have +1 ATK. While
  you have 0 cents, you have +1 to your attack rolls."
- Champion Belt: "You have +1 ATK for your first attack roll each turn. You may
  attack an additional time on your turn."
- Polydactyly: "You may play an additional loot card on your turn. You have +1
  ATK for your first attack roll each turn."

Declared interpretations: "+1 HP" is +1 maximum HP while the item is held, which
also raises current HP by 1 when gained and removes one marked damage, if any,
when lost (the rulebook's heart-container rule; neither is healing); "first
attack roll each turn" counts the controller's finalized attack rolls across
every attack that turn, so a miss uses the first roll; the extra attack and
extra loot play apply only on the controller's own turn; Steamy Sale's price
floor is 0, so two or more copies make shop items free and never pay the player.
The engine has no purchase of the top treasure deck card, so the discount cannot
reach it yet.
"""

from dataclasses import asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import FLY
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY, TREASURE_REGISTRY
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.controlled_effects import roll_modifier
from foursouls.engine.events import (
    CombatRollResult,
    PurchaseFailed,
    RollFinalized,
    ShopBought,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    BuyShop,
    DeclareAttack,
    DeclarePurchase,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    declare_purchase,
    pass_cycle,
    pass_die,
    place_die,
    reach_action,
)

A, B = PlayerId("P1"), PlayerId("P2")
BREAKFAST = CardId("BREAKFAST")
DINNER = CardId("DINNER")
SYNTHOIL = CardId("SYNTHOIL")
STEAMY_SALE = CardId("STEAMY_SALE!")
EMPTY_VESSEL = CardId("EMPTY_VESSEL")
CHAMPION_BELT = CardId("CHAMPION_BELT")
POLYDACTYLY = CardId("POLYDACTYLY")
DECOY = CardId("DECOY")
PACK = (
    BREAKFAST,
    DINNER,
    SYNTHOIL,
    STEAMY_SALE,
    EMPTY_VESSEL,
    CHAMPION_BELT,
    POLYDACTYLY,
)
NAMES = {
    BREAKFAST: "Breakfast",
    DINNER: "Dinner",
    SYNTHOIL: "Synthoil",
    STEAMY_SALE: "Steamy Sale!",
    EMPTY_VESSEL: "Empty Vessel",
    CHAMPION_BELT: "Champion Belt",
    POLYDACTYLY: "Polydactyly",
}


def _ref(instance, card):
    return CardRef(InstanceId(instance), card)


def _world(
    monkeypatch,
    *,
    items=None,
    hand=None,
    hp=None,
    cents=None,
    shop=(),
    faces=None,
    seed=0,
    seats=(A, B),
):
    """Two-seat game with Fly monsters (1 HP, evade 2, ATK 1).

    `items` maps a seat to (instance, card) pairs in play before setup, `hand`
    to a count of extra A Penny! cards, `shop` lists cards dealt face up and
    `faces` scripts the die (None keeps the seeded die).
    """
    players = [PlayerState(seat, 5, 5) for seat in seats]
    for seat, owned in (items or {}).items():
        for instance, card in owned:
            players[seats.index(seat)].items.append(ItemInPlay(_ref(instance, card)))
    for seat, value in (hp or {}).items():
        player = players[seats.index(seat)]
        player.max_hp = max(player.max_hp, value)
        player.hp = value
    for seat, value in (cents or {}).items():
        players[seats.index(seat)].cents = value
    for seat, count in (hand or {}).items():
        players[seats.index(seat)].hand.extend(
            _ref(f"hand-{seat}-{n}", LOOT_COIN) for n in range(count)
        )
    # The deck deals from its end, so the shop cards go last, slot 0 final.
    treasures = [_ref(f"filler-{n}", DRY_BABY) for n in range(6)]
    treasures += [
        _ref(f"shop-{n}", card) for n, card in reversed(list(enumerate(shop)))
    ]
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(30)],
        treasure_cards=treasures,
        monster_cards=[_ref(f"monster-{n}", FLY) for n in range(14)],
        rng=RNG(seed=seed),
        starting_hand_size=0,
        shop_size=max(len(shop), 1),
        monster_slot_count=3,
        check_conservation=True,
    )
    if faces is not None:
        rolls = iter(faces)
        monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    return game


def _snapshot(game):
    """Everything a rejected command must leave untouched."""
    return (
        game.rng._r.getstate(),
        asdict(game.state),
        tuple(game.log.events),
        tuple((item.stack_id, item.label) for item in game.stack.items()),
        game.pending_decision,
        game.priority.current(),
        frozenset(game.priority.passed),
        game.zone_identities.active_bindings(),
        tuple(physical_locations(game)),
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _offered(game, kind, actor=None):
    return [c for c in game.legal_commands(actor=actor) if isinstance(c, kind)]


def _locations(game, card):
    return [where for where, ref in physical_locations(game) if ref == card]


def _bindings(game, card):
    return [
        target
        for source, target in game.zone_identities.active_bindings()
        if source.card_ref == card
    ]


def _buy_cost(game):
    """Declare a purchase if none waits for its choice, and read the shop prices."""
    if not game.purchase_choice_pending:
        declare_purchase(game)
    return {
        a.command.slot_index: a.metadata["cost"]
        for a in game.get_legal_actions()
        if isinstance(a.command, BuyShop)
    }


def _slot(game, card):
    return next(
        i
        for i in range(game.zones.shop_slots.size)
        if game.zones.shop_slots.get(i) is not None
        and game.zones.shop_slots.get(i).card_id == card
    )


def _attack(game, slot=0):
    """Declare, choose and roll one combat round; return (roll, hit, atk)."""
    choose_attack(game, AttackMonster(slot))
    return _round(game)


def _round(game):
    """Place and resolve one attack die, then settle its damage."""
    events = list(place_die(game).events)
    events += pass_die(game).events
    for _ in range(10):
        if game.stack.empty() and game.pending_decision is None:
            break
        events += pass_cycle(game).events
    (result,) = [e for e in events if isinstance(e, CombatRollResult)]
    (final,) = [e for e in events if isinstance(e, RollFinalized)]
    assert final.value == result.roll
    return result.roll, result.is_hit, result.attack_stat


def _steal(game, item, thief=B):
    """The thief's Decoy trades for `item` during the active player's turn."""
    owner = game.state.active_player_id
    game.step(PassPriority(), actor=game.acting_seat)
    swap = next(
        c
        for c in _offered(game, ActivateItem, actor=thief)
        if c.ability_id == "swap" and c.target.card_ref == item
    )
    game.step(swap, actor=thief)
    pass_cycle(game)
    for _ in range(3):
        if game.acting_seat == owner and game.stack.empty():
            break
        game.step(PassPriority(), actor=game.acting_seat)


def _presentation(game, viewer, *, debug=False):
    view = game.observe(viewer)
    return "\n".join(
        (
            render_board(view, debug=debug),
            render_events(view.events, debug=debug),
            *menu_labels(build_menu(view, debug=debug)),
        )
    )


def _public(game, viewer):
    text = _presentation(game, viewer)
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    return text


def _view(game, seat):
    return next(p for p in game.observe(A).players if p.seat == seat)


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


# ── Definitions ──────────────────────────────────────────────────────────────


def test_cards_are_registered_with_printed_names_outside_the_default_demo():
    for card in PACK:
        definition = TREASURE_REGISTRY[card]
        assert definition.name == NAMES[card] == pretty_name(card)
        assert definition.activations == ()
        assert not definition.eternal
        assert all(a.kind.value == "static" for a in definition.abilities)
        for seed in (0, 1):
            assert card not in _demo_card_ids(build_demo_game(seed=seed))
    shapes = {
        card: [
            (a.ability_id, [e.type for e in a.effects], [c.type for c in a.conditions])
            for a in TREASURE_REGISTRY[card].abilities
        ]
        for card in PACK
    }
    assert shapes[BREAKFAST] == [("breakfast_max_hp", ["modify_controller_stats"], [])]
    assert shapes[DINNER] == [("dinner_max_hp", ["modify_controller_stats"], [])]
    assert shapes[SYNTHOIL] == [("synthoil_attack_roll", ["modify_attack_roll"], [])]
    assert shapes[STEAMY_SALE] == [
        ("steamy_sale_shop_cost", ["modify_controller_limits"], [])
    ]
    assert shapes[EMPTY_VESSEL] == [
        (
            "empty_vessel_empty_hand",
            ["modify_controller_stats"],
            ["controller_resource_equals"],
        ),
        (
            "empty_vessel_no_cents",
            ["modify_attack_roll"],
            ["controller_resource_equals"],
        ),
    ]
    assert shapes[CHAMPION_BELT] == [
        (
            "champion_belt_first_attack",
            ["modify_controller_stats"],
            ["attack_roll_occurrence"],
        ),
        ("champion_belt_extra_attack", ["modify_controller_limits"], []),
    ]
    assert shapes[POLYDACTYLY] == [
        ("polydactyly_extra_loot", ["modify_controller_limits"], []),
        (
            "polydactyly_first_attack",
            ["modify_controller_stats"],
            ["attack_roll_occurrence"],
        ),
    ]
    limits = {
        card: TREASURE_REGISTRY[card].abilities[i].effects[0]
        for card, i in ((STEAMY_SALE, 0), (CHAMPION_BELT, 1), (POLYDACTYLY, 0))
    }
    assert limits[STEAMY_SALE].shop_cost_delta == -5
    assert limits[CHAMPION_BELT].attacks_delta == 1
    assert limits[POLYDACTYLY].loot_plays_delta == 1
    for card in (BREAKFAST, DINNER):
        assert TREASURE_REGISTRY[card].abilities[0].effects[0].max_hp_delta == 1


# ── Breakfast and Dinner ─────────────────────────────────────────────────────


@pytest.mark.parametrize("card", [BREAKFAST, DINNER])
def test_buying_the_card_raises_max_hp_and_hp_by_one(monkeypatch, card):
    game = _world(monkeypatch, shop=[card], cents={A: 10})
    slot = _slot(game, card)
    item = _ref("shop-0", card)
    assert (_view(game, A).hp, _view(game, A).max_hp) == (5, 5)
    assert _locations(game, item) == [f"shop_slots[{slot}]"]
    assert _bindings(game, item) == []
    _rejected(game, BuyShop(slot), B)  # not B's turn
    _rejected(game, BuyShop(slot + 5), A)  # no such slot
    choose_purchase(game, BuyShop(slot), actor=A)
    assert (_view(game, A).hp, _view(game, A).max_hp) == (6, 6)
    assert game.state.get_player(A).hp == 6
    assert _locations(game, item) == [f"{A}.items[0]"]
    assert len(_bindings(game, item)) == 1
    # No other seat changes, and nothing is bought a second time this turn.
    assert (_view(game, B).hp, _view(game, B).max_hp) == (5, 5)
    assert not _offered(game, BuyShop, actor=A)
    assert f"{NAMES[card]} [charged]" in _public(game, B)
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [BREAKFAST, DINNER])
def test_gaining_the_card_keeps_marked_damage_then_losing_it_removes_one(
    monkeypatch, card
):
    game = _world(
        monkeypatch, shop=[card], items={B: [("decoy", DECOY)]}, cents={A: 10}
    )
    game.state.get_player(A).hp = 3  # two damage marked
    choose_purchase(game, BuyShop(_slot(game, card)), actor=A)
    # Gaining adds an undamaged heart container; the two marked damage remain.
    assert (_view(game, A).hp, _view(game, A).max_hp) == (4, 6)
    _steal(game, _ref("shop-0", card))
    # Losing it removes the empty container: one damage goes with it.
    assert (_view(game, A).hp, _view(game, A).max_hp) == (4, 5)
    game.assert_card_conservation()


@pytest.mark.parametrize("card", [BREAKFAST, DINNER])
@pytest.mark.parametrize(("hp", "expected"), [(6, (5, 5)), (4, (4, 5))])
def test_losing_the_card_lowers_max_hp_and_any_marked_damage(
    monkeypatch, card, hp, expected
):
    game = _world(
        monkeypatch,
        items={A: [("food", card)], B: [("decoy", DECOY)]},
    )
    item = _ref("food", card)
    # Setup registered the item: 5/5 became 6/6. Mark damage down to `hp`.
    game.state.get_player(A).hp = hp
    assert (_view(game, A).hp, _view(game, A).max_hp) == (hp, 6)
    _steal(game, item)
    assert game.state.get_player(A).items[0].card_ref == _ref("decoy", DECOY)
    assert (_view(game, A).hp, _view(game, A).max_hp) == expected
    assert (_view(game, B).hp, _view(game, B).max_hp) == (6, 6)
    assert _locations(game, item) == [f"{B}.items[0]"]
    assert [t.player_id for t in _bindings(game, item)] == [B]
    game.assert_card_conservation()


def test_breakfast_and_dinner_stack(monkeypatch):
    game = _world(monkeypatch, items={A: [("b", BREAKFAST), ("d", DINNER)]})
    assert (_view(game, A).hp, _view(game, A).max_hp) == (7, 7)
    assert (_view(game, B).hp, _view(game, B).max_hp) == (5, 5)


# ── Synthoil ─────────────────────────────────────────────────────────────────


def test_synthoil_adds_one_to_each_attack_roll_of_its_controller(monkeypatch):
    game = _world(monkeypatch, items={A: [("oil", SYNTHOIL)]}, faces=[1])
    # A face of 1 misses a Fly (evade 2), but 1 + 1 hits it.
    assert _attack(game) == (2, True, 1)
    assert roll_modifier(game.state.get_player(A), RollCategory.ATTACK) == 1
    assert roll_modifier(game.state.get_player(A), RollCategory.NON_ATTACK) == 0
    assert roll_modifier(game.state.get_player(B), RollCategory.ATTACK) == 0
    game.assert_card_conservation()


def test_synthoil_changes_the_roll_not_the_atk_stat(monkeypatch):
    game = _world(monkeypatch, items={A: [("oil", SYNTHOIL)]}, faces=[4])
    assert _view(game, A).attack_bonus == 0
    assert _attack(game) == (5, True, 1)


def test_synthoil_roll_is_capped_at_six(monkeypatch):
    game = _world(monkeypatch, items={A: [("oil", SYNTHOIL)]}, faces=[6])
    assert _attack(game) == (6, True, 1)


def test_synthoil_does_not_help_another_seat_and_stops_when_lost(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("oil", SYNTHOIL)], B: [("decoy", DECOY)]},
        faces=[1],
    )
    item = _ref("oil", SYNTHOIL)
    _steal(game, item)
    assert roll_modifier(game.state.get_player(A), RollCategory.ATTACK) == 0
    assert roll_modifier(game.state.get_player(B), RollCategory.ATTACK) == 1
    assert _attack(game)[:2] == (1, False)
    assert [t.player_id for t in _bindings(game, item)] == [B]
    game.assert_card_conservation()


# ── Steamy Sale! ─────────────────────────────────────────────────────────────


def test_steamy_sale_makes_shop_items_cost_five_less(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("sale", STEAMY_SALE)]},
        shop=[DRY_BABY, DRY_BABY],
        cents={A: 5},
    )
    assert _buy_cost(game) == {0: 5, 1: 5}
    events = choose_purchase(game, BuyShop(0), actor=A).events
    (bought,) = [e for e in events if isinstance(e, ShopBought)]
    assert bought.cost == 5
    assert game.state.get_player(A).cents == 0
    game.assert_card_conservation()


def test_steamy_sale_requires_the_reduced_price_and_does_not_refund(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("sale", STEAMY_SALE)]},
        shop=[DRY_BABY],
        cents={A: 4},
    )
    # Off-turn seats cannot buy, before or after the declaration.
    _rejected(game, DeclarePurchase(), B)
    assert _buy_cost(game) == {0: 5}
    _rejected(game, BuyShop(0), B)
    events = game.step(BuyShop(0), actor=A).events
    assert PurchaseFailed(A, 5) in events
    assert game.state.get_player(A).cents == 4


def test_steamy_sale_discount_is_only_for_its_controller(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("sale", STEAMY_SALE)]},
        shop=[DRY_BABY],
        cents={B: 9},
    )
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    assert _buy_cost(game) == {0: 10}
    assert PurchaseFailed(B, 10) in game.step(BuyShop(0), actor=B).events
    assert game.state.get_player(B).cents == 9


@pytest.mark.parametrize("copies", [2, 3])
def test_two_or_more_copies_floor_the_price_at_zero(monkeypatch, copies):
    game = _world(
        monkeypatch,
        items={A: [(f"sale-{n}", STEAMY_SALE) for n in range(copies)]},
        shop=[DRY_BABY],
        cents={A: 0},
    )
    assert _buy_cost(game) == {0: 0}
    events = choose_purchase(game, BuyShop(0), actor=A).events
    (bought,) = [e for e in events if isinstance(e, ShopBought)]
    assert bought.cost == 0
    # The player never gains coins from a discount larger than the price.
    assert game.state.get_player(A).cents == 0
    game.assert_card_conservation()


def test_buying_steamy_sale_discounts_the_next_purchase(monkeypatch):
    game = _world(monkeypatch, shop=[STEAMY_SALE, DRY_BABY], cents={A: 15})
    slot = _slot(game, STEAMY_SALE)
    assert _buy_cost(game) == {0: 10, 1: 10}
    choose_purchase(game, BuyShop(slot), actor=A)
    assert game.state.get_player(A).cents == 5
    # One purchase each turn: the new discount waits for the next turn.
    assert not _offered(game, DeclarePurchase, actor=A)
    _rejected(game, DeclarePurchase(), A)
    _rejected(game, BuyShop(1 - slot), A)
    complete_turn(game)
    reach_action(game)
    assert _buy_cost(game) == {0: 10, 1: 10}  # B has no discount
    choose_purchase(game, BuyShop(0), actor=B)  # and no coins
    assert game.state.get_player(B).items == []
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == A
    assert _buy_cost(game) == {0: 5, 1: 5}
    assert "Steamy Sale! [charged]" in _public(game, B)
    game.assert_card_conservation()


def test_steamy_sale_stops_when_the_item_leaves_play(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("sale", STEAMY_SALE)], B: [("decoy", DECOY)]},
        shop=[DRY_BABY],
        cents={A: 5},
    )
    item = _ref("sale", STEAMY_SALE)
    (cost,) = [
        a.metadata["cost"]
        for a in game.get_legal_actions()
        if a.key == "declare_purchase"
    ]
    assert cost == 5
    _steal(game, item)
    assert _buy_cost(game) == {0: 10}
    assert PurchaseFailed(A, 10) in game.step(BuyShop(0), actor=A).events
    assert [t.player_id for t in _bindings(game, item)] == [B]
    assert len(_locations(game, item)) == 1
    game.assert_card_conservation()


# ── Empty Vessel ─────────────────────────────────────────────────────────────


def test_empty_vessel_bonuses_follow_hand_and_cents_live(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("vessel", EMPTY_VESSEL)]},
        shop=[DRY_BABY],
        cents={A: 9},
        faces=[1],
    )
    player = game.state.get_player(A)
    # One card in hand and 9 cents: neither bonus.
    assert len(player.hand) == 1 and player.cents == 9
    assert _view(game, A).attack_bonus == 0
    assert roll_modifier(player, RollCategory.ATTACK) == 0
    game.step(PlayLoot(player.hand[0]), actor=A)
    pass_cycle(game)
    # Empty hand: +1 ATK, but the penny left 10 cents in the purse.
    assert (len(player.hand), player.cents) == (0, 10)
    assert _view(game, A).attack_bonus == 1
    assert roll_modifier(player, RollCategory.ATTACK) == 0
    choose_purchase(game, BuyShop(0), actor=A)
    # Spending all 10 cents turns on the attack-roll bonus as well.
    assert (len(player.hand), player.cents) == (0, 0)
    assert _view(game, A).attack_bonus == 1
    assert roll_modifier(player, RollCategory.ATTACK) == 1
    # The die 1 becomes 2 and hits with ATK 1 + 1.
    assert _attack(game) == (2, True, 2)
    game.assert_card_conservation()


def test_empty_vessel_cents_bonus_is_on_with_a_card_in_hand(monkeypatch):
    game = _world(
        monkeypatch, items={A: [("vessel", EMPTY_VESSEL)]}, cents={A: 0}, faces=[1]
    )
    player = game.state.get_player(A)
    assert len(player.hand) == 1 and player.cents == 0
    assert _view(game, A).attack_bonus == 0
    assert roll_modifier(player, RollCategory.ATTACK) == 1
    assert _attack(game) == (2, True, 1)


def test_empty_vessel_atk_applies_with_cents_in_the_purse(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("vessel", EMPTY_VESSEL)]},
        cents={A: 3},
        faces=[1, 6],
    )
    player = game.state.get_player(A)
    game.step(PlayLoot(player.hand[0]), actor=A)
    pass_cycle(game)
    assert (len(player.hand), player.cents) == (0, 4)
    # No roll bonus: 1 misses. The next roll hits for ATK 1 + 1.
    choose_attack(game, AttackMonster(0))
    assert _round(game)[:2] == (1, False)
    assert _round(game) == (6, True, 2)


def test_empty_vessel_follows_the_current_controller(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("vessel", EMPTY_VESSEL)], B: [("decoy", DECOY)]},
        cents={A: 0, B: 3},
    )
    item = _ref("vessel", EMPTY_VESSEL)
    assert roll_modifier(game.state.get_player(A), RollCategory.ATTACK) == 1
    _steal(game, item)
    assert roll_modifier(game.state.get_player(A), RollCategory.ATTACK) == 0
    # B holds cents, so only the hand condition could apply to B.
    assert roll_modifier(game.state.get_player(B), RollCategory.ATTACK) == 0
    assert [t.player_id for t in _bindings(game, item)] == [B]
    assert game.state.get_player(B).hand == []
    assert _view(game, B).attack_bonus == 1
    game.assert_card_conservation()


# ── Champion Belt ────────────────────────────────────────────────────────────


def test_champion_belt_allows_exactly_two_attacks(monkeypatch):
    game = _world(monkeypatch, items={A: [("belt", CHAMPION_BELT)]}, faces=[4, 4, 4])
    assert _attack(game)[0] == 4
    assert _offered(game, DeclareAttack, actor=A)
    assert _attack(game, slot=1)[0] == 4
    assert not _offered(game, DeclareAttack, actor=A)
    _rejected(game, DeclareAttack(), A)
    game.assert_card_conservation()


def test_champion_belt_adds_atk_only_to_the_first_attack_roll(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("belt", CHAMPION_BELT)]},
        faces=[1, 4, 4, 4, 4, 4],
    )
    # The first roll misses and still uses the first-roll bonus.
    choose_attack(game, AttackMonster(0))
    roll, hit, atk = _round(game)
    assert (roll, hit) == (1, False)
    # Second roll of the same attack: no bonus.
    roll, hit, atk = _round(game)
    assert (roll, hit, atk) == (4, True, 1)
    # Second attack the same turn: no bonus.
    roll, hit, atk = _attack(game, slot=1)
    assert (roll, hit, atk) == (4, True, 1)


def test_champion_belt_first_roll_hit_deals_two_and_resets_each_turn(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("belt", CHAMPION_BELT)]},
        faces=[4, 4, 4, 4],
    )
    assert _attack(game) == (4, True, 2)
    assert _attack(game, slot=1) == (4, True, 1)
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    # The belt gives B nothing on B's turn: one attack, plain ATK.
    assert not _offered(game, ActivateItem, actor=B)
    assert _attack(game) == (4, True, 1)
    assert not _offered(game, DeclareAttack, actor=B)
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == A
    assert _attack(game) == (4, True, 2)
    assert _offered(game, DeclareAttack, actor=A)
    game.assert_card_conservation()


def test_champion_belt_atk_is_not_a_static_stat_outside_attack_rolls(monkeypatch):
    game = _world(monkeypatch, items={A: [("belt", CHAMPION_BELT)]})
    assert _view(game, A).attack_bonus == 0
    assert roll_modifier(game.state.get_player(A), RollCategory.ATTACK) == 0


def test_champion_belt_extra_attack_requires_the_belt(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("belt", CHAMPION_BELT)], B: [("decoy", DECOY)]},
        faces=[4, 4],
    )
    item = _ref("belt", CHAMPION_BELT)
    assert _attack(game)[0] == 4
    assert _offered(game, DeclareAttack, actor=A)
    # Losing the belt after the first attack removes the second attack.
    _steal(game, item)
    assert not _offered(game, DeclareAttack, actor=A)
    _rejected(game, DeclareAttack(), A)
    assert [t.player_id for t in _bindings(game, item)] == [B]
    assert len(_locations(game, item)) == 1
    game.assert_card_conservation()


def test_champion_belt_does_not_give_the_active_player_an_extra_attack_to_others(
    monkeypatch,
):
    game = _world(monkeypatch, items={A: [("belt", CHAMPION_BELT)]}, faces=[4])
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    assert _attack(game)[0] == 4
    assert not _offered(game, DeclareAttack, actor=B)
    _rejected(game, DeclareAttack(), B)
    _rejected(game, DeclareAttack(), A)


# ── Polydactyly ──────────────────────────────────────────────────────────────


def test_polydactyly_allows_exactly_two_loot_plays_each_turn(monkeypatch):
    game = _world(monkeypatch, items={A: [("poly", POLYDACTYLY)]}, hand={A: 3})
    player = game.state.get_player(A)
    assert len(player.hand) == 4
    first = player.hand[0]
    game.step(PlayLoot(first), actor=A)
    pass_cycle(game)
    assert _offered(game, PlayLoot, actor=A)
    game.step(PlayLoot(player.hand[0]), actor=A)
    pass_cycle(game)
    assert len(player.hand) == 2 and player.cents == 2
    assert not _offered(game, PlayLoot, actor=A)
    _rejected(game, PlayLoot(player.hand[0]), A)
    # A new turn restores both plays.
    complete_turn(game)
    reach_action(game)
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == A
    assert len(_offered(game, PlayLoot, actor=A)) >= 1
    game.step(PlayLoot(player.hand[0]), actor=A)
    pass_cycle(game)
    game.step(PlayLoot(player.hand[0]), actor=A)
    pass_cycle(game)
    assert not _offered(game, PlayLoot, actor=A)
    game.assert_card_conservation()


def test_polydactyly_extra_play_is_not_available_on_another_players_turn(
    monkeypatch,
):
    game = _world(
        monkeypatch,
        items={A: [("poly", POLYDACTYLY)]},
        hand={A: 2, B: 3},
    )
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    player = game.state.get_player(B)
    game.step(PlayLoot(player.hand[0]), actor=B)
    pass_cycle(game)
    assert not _offered(game, PlayLoot, actor=B)
    _rejected(game, PlayLoot(player.hand[0]), B)
    # A cannot use its extra play off turn either: the ordinary play is not A's.
    assert not _offered(game, PlayLoot, actor=A)


def test_polydactyly_adds_atk_only_to_the_first_attack_roll(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("poly", POLYDACTYLY)]},
        faces=[1, 4, 4, 4],
    )
    choose_attack(game, AttackMonster(0))
    assert _round(game)[:2] == (1, False)
    assert _round(game) == (4, True, 1)
    # Polydactyly gives no extra attack.
    assert not _offered(game, DeclareAttack, actor=A)
    complete_turn(game)
    reach_action(game)
    complete_turn(game)
    reach_action(game)
    assert _attack(game) == (4, True, 2)


def test_polydactyly_stops_when_the_item_leaves_play(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [("poly", POLYDACTYLY)], B: [("decoy", DECOY)]},
        hand={A: 2},
    )
    item = _ref("poly", POLYDACTYLY)
    player = game.state.get_player(A)
    game.step(PlayLoot(player.hand[0]), actor=A)
    pass_cycle(game)
    assert _offered(game, PlayLoot, actor=A)
    _steal(game, item)
    assert not _offered(game, PlayLoot, actor=A)
    assert [t.player_id for t in _bindings(game, item)] == [B]
    assert len(_locations(game, item)) == 1
    game.assert_card_conservation()


@pytest.mark.parametrize("card", PACK)
def test_passive_cards_offer_no_activation_and_reject_one(monkeypatch, card):
    game = _world(monkeypatch, items={A: [("item", card)]})
    assert not _offered(game, ActivateItem, actor=A)
    for ability in ("tap", TREASURE_REGISTRY[card].abilities[0].ability_id):
        _rejected(game, ActivateItem(InstanceId("item"), None, ability_id=ability), A)
    assert not game.state.get_player(A).items[0].is_tapped
    assert len(_locations(game, _ref("item", card))) == 1
    assert [t.player_id for t in _bindings(game, _ref("item", card))] == [A]
    game.assert_card_conservation()


# ── Public view ──────────────────────────────────────────────────────────────


def test_cli_shows_public_names_and_one_based_slots_and_ids_only_in_debug(
    monkeypatch,
):
    game = _world(
        monkeypatch,
        items={A: [("belt", CHAMPION_BELT)]},
        shop=[STEAMY_SALE, EMPTY_VESSEL],
        cents={A: 10},
    )
    for viewer in (A, B):
        text = _public(game, viewer)
        assert "Champion Belt [charged]" in text
        assert "1. Steamy Sale!" in text and "2. Empty Vessel" in text
    declare_purchase(game)
    labels = [a.description for a in game.get_legal_actions()]
    assert "Buy Steamy Sale! (10\u00a2)" in labels
    assert "Buy Empty Vessel (10\u00a2)" in labels
    debug = _presentation(game, A, debug=True)
    assert RAW_IDENTIFIER.findall(debug)
    assert "buy:0" in debug


# ── Policy games and replay ──────────────────────────────────────────────────


def _policy_run(card, seed, recorded=None):
    """Play a real-RNG game with the card in A's items; replay `recorded`."""
    monkeypatch = pytest.MonkeyPatch()
    try:
        game = _world(
            monkeypatch,
            items={A: [("item", card)]},
            shop=[DRY_BABY],
            cents={A: 3},
            seed=seed,
        )
    finally:
        monkeypatch.undo()
    commands, events = [], []

    def submit(command, actor):
        commands.append((actor, command))
        events.extend(game.step(command, actor=actor).events)
        game.assert_card_conservation()

    if recorded is None:
        for _ in range(400):
            if game.game_over:
                break
            actor = game.acting_seat
            submit(choose_command(game.observe(actor)), actor)
    else:
        for actor, command in recorded:
            submit(command, actor)
    fingerprint = (
        tuple(repr(e) for e in events),
        repr(asdict(game.state)),
        game.rng._r.getstate(),
        tuple(physical_locations(game)),
    )
    return commands, fingerprint


@pytest.mark.parametrize("card", PACK)
def test_policy_games_with_the_card_replay_identically(card):
    commands, first = _policy_run(card, 1)
    assert len(commands) > 50
    _, second = _policy_run(card, 1, list(commands))
    assert second == first
