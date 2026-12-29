"""Purchase declaration: declare, let players respond, choose, then pay."""

import pytest

from agents.registry import POLICIES
from agents.scoring_bot import scoring_policy
from foursouls import saves
from foursouls.batch import BatchConfig, play
from foursouls.cards.loot import BLANK_RUNE, BOMB_BANG, BUTTER_BEAN, LOOT_COIN
from foursouls.cards.treasures import DRY_BABY, MEAT_BANG
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_events
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import (
    CoinsSpent,
    PlayerDied,
    PurchaseDeclared,
    PurchaseFailed,
    ShopBought,
)
from foursouls.engine.observation import _visible_events
from foursouls.engine.rng import RNG
from foursouls.gui.scene import draw
from foursouls.model.commands import (
    BuyShop,
    BuyTreasureDeck,
    DeclareAttack,
    DeclarePurchase,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import PlayerTarget
from foursouls.profiles import MIXED_EDITION_DEMO_3C, build_game
from foursouls.rulesets.common.items import acquire_treasure
from foursouls.rulesets.common.setup import setup_game
from foursouls.rulesets.common.turn import force_end_turn
from foursouls.scenario import as_scenario, replay
from tests.roll_support import (
    choose_purchase,
    complete_turn,
    declare_purchase,
    pass_cycle,
    reach_action,
)

A, B = PlayerId("A"), PlayerId("B")
STEAMY_SALE = CardId("STEAMY_SALE!")
FLY = CardId("ATTACK_FLY")
CURSED_KEEPER_HEAD = CardId("CURSED_KEEPER_HEAD")


def ref(name, card):
    return CardRef(InstanceId(name), card)


def world(
    *,
    cents=10,
    treasures=(DRY_BABY,) * 4,
    items=(),
    hand=(),
    rival_hand=(),
    monster=FLY,
):
    """Reach A's action phase. Two of the ``treasures`` are in the shop."""
    a, b = PlayerState(A, 2, 2, cents=cents), PlayerState(B, 2, 2)
    a.hand.extend(ref(f"a-hand-{n}", card) for n, card in enumerate(hand))
    b.hand.extend(ref(f"b-hand-{n}", card) for n, card in enumerate(rival_hand))
    for n, card in enumerate(items):
        a.gain_treasure(ref(f"a-item-{n}", card))
    game = setup_game(
        GameState.from_players([a, b]),
        loot_cards=[ref(f"loot-{n}", BUTTER_BEAN) for n in range(8)],
        treasure_cards=[ref(f"treasure-{n}", card) for n, card in enumerate(treasures)],
        monster_cards=[ref(f"monster-{n}", monster) for n in range(3)],
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=1,
        shop_size=2,
        check_conservation=True,
    )
    reach_action(game)
    return game


def kinds(game, actor=None):
    return {type(command) for command in game.legal_commands(actor=actor)}


def rejected(game, command, actor):
    before = _digest(_summary(game)), game.rng.get_state()
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert (_digest(_summary(game)), game.rng.get_state()) == before


def total_treasures(game):
    zones = game.zones
    return (
        len(zones.treasure_deck),
        len(zones.treasure_discard),
        len(zones.shop_slots.filled_indices()),
    )


# ── Declaration and choices ─────────────────────────────────────────────────


def test_shop_item_is_chosen_only_after_everyone_has_passed():
    game = world()
    rejected(game, BuyShop(0), A)
    rejected(game, BuyTreasureDeck(), A)

    events = game.step(DeclarePurchase(), actor=A).events
    assert events == (PurchaseDeclared(A),)
    # B is asked to respond, so B's view has to say to what.
    assert PurchaseDeclared(A) in game.observe(B).events
    # Only responses are possible now, from both players.
    for seat in (A, B):
        assert not kinds(game, seat) & {
            BuyShop,
            BuyTreasureDeck,
            DeclarePurchase,
            DeclareAttack,
            EndTurn,
        }
        game.step(PassPriority(), actor=seat)

    # The choice cannot be put off, and only the active player makes it.
    assert game.legal_commands() == [BuyShop(0), BuyShop(1), BuyTreasureDeck()]
    card, neighbour = game.zones.shop_slots.slots
    top = game.zones.treasure_deck.peek()
    events = game.step(BuyShop(0), actor=A).events
    assert events == (
        CoinsSpent(A, 10, "shop_buy"),
        ShopBought(A, card, str(DRY_BABY), 0, 10),
    )
    player = game.state.get_player(A)
    assert [item.card_ref for item in player.items] == [card]
    assert player.cents == 0
    assert game.zones.shop_slots.slots == [top, neighbour]
    assert DeclareAttack in kinds(game)  # the turn goes on
    assert DeclarePurchase not in kinds(game)
    rejected(game, DeclarePurchase(), A)


def test_state_summary_records_the_open_purchase_window():
    def windows():
        opened = _summary(game)["windows"]
        return {name for name in opened if name.startswith("purchase")}

    game = world()
    assert windows() == set()
    game.step(DeclarePurchase(), actor=A)
    assert windows() == {"purchase_declared"}
    pass_cycle(game)
    assert windows() == {"purchase_choice"}
    game.step(BuyShop(0), actor=A)
    assert windows() == set()


def test_top_of_the_treasure_deck_can_be_bought():
    game = world()
    shop = list(game.zones.shop_slots.slots)
    top = game.zones.treasure_deck.peek()
    events = choose_purchase(game, BuyTreasureDeck(), actor=A).events
    assert events == (
        CoinsSpent(A, 10, "treasure_deck_buy"),
        ShopBought(A, top, str(DRY_BABY), None, 10),
    )
    assert [item.card_ref for item in game.state.get_player(A).items] == [top]
    assert game.state.get_player(A).cents == 0
    assert game.zones.shop_slots.slots == shop  # no slot to refill
    assert total_treasures(game) == (1, 0, 2)
    game.assert_card_conservation()


def test_only_the_active_player_buys():
    game = world()
    game.state.get_player(B).cents = 20
    rejected(game, DeclarePurchase(), B)
    game.step(PassPriority(), actor=A)
    assert DeclarePurchase not in kinds(game, B)
    rejected(game, DeclarePurchase(), B)
    game.step(PassPriority(), actor=B)

    game.step(DeclarePurchase(), actor=A)
    rejected(game, PassPriority(), B)
    pass_cycle(game)
    for command in (BuyShop(0), BuyTreasureDeck(), PassPriority()):
        rejected(game, command, B)
    rejected(game, BuyShop(5), A)
    rejected(game, PassPriority(), A)


def test_purchase_is_available_again_on_the_next_turn():
    game = world(cents=20)
    choose_purchase(game, BuyTreasureDeck(), actor=A)
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    assert DeclarePurchase in kinds(game)
    complete_turn(game)
    reach_action(game)
    choose_purchase(game, BuyShop(0), actor=A)
    assert len(game.state.get_player(A).items) == 2


# ── Responses ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("items", "choice"), [([], BuyShop(0)), ([STEAMY_SALE], BuyTreasureDeck())]
)
def test_money_can_arrive_in_response(items, choice):
    game = world(cents=9, items=items, hand=[LOOT_COIN])
    game.step(DeclarePurchase(), actor=A)
    game.step(PlayLoot(ref("a-hand-0", LOOT_COIN)), actor=A)
    pass_cycle(game)
    assert game.purchase_declared and not game.purchase_choice_pending
    pass_cycle(game)
    choose_purchase(game, choice, actor=A)
    assert game.state.get_player(A).cents == 0
    assert len(game.state.get_player(A).items) == len(items) + 1


def test_death_of_the_buyer_stops_the_declared_purchase():
    game = world(cents=12, rival_hand=[BOMB_BANG])
    game.state.get_player(A).hp = 1
    game.state.turn_flags.extra_loot_plays[B] = 1
    game.step(DeclarePurchase(), actor=A)
    game.step(PassPriority(), actor=A)
    bomb = PlayLoot(ref("b-hand-0", BOMB_BANG), PlayerTarget(A))
    game.step(bomb, actor=B)
    events = []
    for _ in range(40):
        if game.state.active_player_id == B:
            break
        assert not kinds(game) & {BuyShop, BuyTreasureDeck}
        events.extend(
            game.step(game.legal_commands()[0], actor=game.acting_seat).events
        )
    assert any(isinstance(event, PlayerDied) for event in events)
    assert not any(isinstance(e, (ShopBought, PurchaseFailed)) for e in events)
    assert game.state.active_player_id == B
    assert game.state.get_player(A).cents == 11  # only the death penalty
    assert not game.purchase_declared and not game.purchase_choice_pending
    assert total_treasures(game) == (2, 0, 2)
    game.assert_card_conservation()


def test_forced_end_of_turn_stops_the_declared_purchase():
    game = world()
    game.step(DeclarePurchase(), actor=A)
    # No registered card ends the turn yet, so end it by hand.
    force_end_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    assert {DeclareAttack, EndTurn} <= kinds(game)
    pass_cycle(game)
    assert not kinds(game) & {BuyShop, BuyTreasureDeck}


# ── Cost ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("items", "cheapest"),
    [([], 10), ([STEAMY_SALE], 5), ([STEAMY_SALE] * 2, 0)],
)
def test_money_is_needed_for_the_choice_and_not_for_the_declaration(items, cheapest):
    if cheapest:
        game = world(cents=cheapest - 1, items=items)
        game.step(DeclarePurchase(), actor=A)
        assert pass_cycle(game).events[-1] == PurchaseFailed(A, cheapest)
        assert game.state.get_player(A).cents == cheapest - 1
        assert len(game.state.get_player(A).items) == len(items)
        rejected(game, DeclarePurchase(), A)
    game = world(cents=cheapest, items=items)
    choose_purchase(game, BuyShop(0), actor=A)
    assert game.state.get_player(A).cents == 0


@pytest.mark.parametrize(("cents", "choices"), [(9, []), (10, [BuyTreasureDeck()])])
def test_shop_discount_does_not_help_if_only_the_deck_is_left(cents, choices):
    game = world(
        cents=cents, items=[STEAMY_SALE], treasures=[DRY_BABY, DRY_BABY, MEAT_BANG]
    )
    slots = game.zones.shop_slots
    for index in slots.filled_indices():
        card = slots.get(index)
        slots.clear(index)
        acquire_treasure(game, B, card)
    assert _costs(game) == {"declare_purchase": 10}
    game.step(DeclarePurchase(), actor=A)
    events = pass_cycle(game).events
    assert (PurchaseFailed(A, 10) in events) == (not choices)
    if choices:
        assert game.legal_commands() == choices


def lose_a_cent_in_response(game, monkeypatch):
    """Blank Rune with a 1 gives A one cent, and Cursed Keeper Head takes two."""
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 1)
    game.step(DeclarePurchase(), actor=A)
    game.step(PlayLoot(ref("a-hand-0", BLANK_RUNE)), actor=A)
    events = []
    while game.purchase_declared:
        events.extend(pass_cycle(game).events)
    assert game.state.get_player(A).cents == 9
    return events


def test_purchase_ends_and_is_used_up_if_no_choice_can_be_paid(monkeypatch):
    game = world(cents=10, hand=[BLANK_RUNE], monster=CURSED_KEEPER_HEAD)
    before = list(game.zones.shop_slots.slots), list(game.zones.treasure_deck.cards)
    assert lose_a_cent_in_response(game, monkeypatch)[-1] == PurchaseFailed(A, 10)
    # No choice opens, and the turn goes on.
    assert {DeclareAttack, EndTurn} <= kinds(game)
    for command in (BuyShop(0), BuyTreasureDeck()):
        rejected(game, command, A)
    assert game.state.get_player(A).items == []
    after = list(game.zones.shop_slots.slots), list(game.zones.treasure_deck.cards)
    assert after == before
    game.state.get_player(A).cents = 20  # so only the used purchase stands in the way
    rejected(game, DeclarePurchase(), A)


def test_choice_that_a_response_made_too_dear_is_not_offered(monkeypatch):
    game = world(
        cents=10, items=[STEAMY_SALE], hand=[BLANK_RUNE], monster=CURSED_KEEPER_HEAD
    )
    lose_a_cent_in_response(game, monkeypatch)
    assert game.legal_commands() == [BuyShop(0), BuyShop(1)]
    rejected(game, BuyTreasureDeck(), A)


@pytest.mark.parametrize(
    ("cents", "costs"),
    [
        (9, {"buy:0": 5, "buy:1": 5}),
        (10, {"buy:0": 5, "buy:1": 5, "buy_deck": 10}),
    ],
)
def test_steamy_sale_does_not_apply_to_the_deck(cents, costs):
    game = world(cents=cents, items=[STEAMY_SALE])
    assert _costs(game) == {"declare_purchase": 5}
    declare_purchase(game)
    assert _costs(game) == costs
    if cents == 9:
        rejected(game, BuyTreasureDeck(), A)
        game.step(BuyShop(0), actor=A)
        assert game.state.get_player(A).cents == 4
    else:
        game.step(BuyTreasureDeck(), actor=A)
        assert game.state.get_player(A).cents == 0


def _costs(game):
    return {
        action.key: action.metadata["cost"]
        for action in game.get_legal_actions()
        if "cost" in action.metadata
    }


# ── Treasure supply ─────────────────────────────────────────────────────────


def test_empty_treasure_deck_leaves_only_the_shop():
    game = world(treasures=[DRY_BABY, DRY_BABY])
    assert total_treasures(game) == (0, 0, 2)
    declare_purchase(game)
    assert game.legal_commands() == [BuyShop(0), BuyShop(1)]
    rejected(game, BuyTreasureDeck(), A)
    game.step(BuyShop(1), actor=A)
    assert game.zones.shop_slots.get(1) is None


def test_empty_treasure_deck_is_made_again_from_its_discard():
    game = world(treasures=[DRY_BABY, DRY_BABY, MEAT_BANG])
    zones = game.zones
    (last,) = zones.treasure_deck.draw(1)
    zones.treasure_discard.add(last)
    assert total_treasures(game) == (0, 1, 2)
    choose_purchase(game, BuyTreasureDeck(), actor=A)
    assert [item.card_ref for item in game.state.get_player(A).items] == [last]
    assert total_treasures(game) == (0, 0, 2)
    game.assert_card_conservation()


def test_purchase_needs_something_to_buy():
    game = world(treasures=[])
    assert DeclarePurchase not in kinds(game)
    rejected(game, DeclarePurchase(), A)


def test_purchase_ends_if_the_last_treasure_leaves_in_response():
    game = world(treasures=[DRY_BABY])
    game.step(DeclarePurchase(), actor=A)
    # No card of the demo does this, so move the card by hand.
    slots = game.zones.shop_slots
    (index,) = slots.filled_indices()
    card = slots.get(index)
    slots.clear(index)
    acquire_treasure(game, B, card)
    events = pass_cycle(game).events
    assert events[-1] == PurchaseFailed(A, None)
    assert game.state.turn_flags.purchase_used
    assert "A buys nothing: nothing is left" in render_events(events)
    assert {DeclareAttack, EndTurn} <= kinds(game)
    assert DeclarePurchase not in kinds(game)


# ── What players see ────────────────────────────────────────────────────────


def test_nobody_learns_the_top_card_before_it_is_bought():
    treasures = [DRY_BABY, MEAT_BANG, STEAMY_SALE, CardId("SYNTHOIL")]
    first, second = world(treasures=treasures), world(treasures=treasures)
    second.zones.treasure_deck.cards.reverse()
    tops = [game.zones.treasure_deck.peek() for game in (first, second)]
    assert tops[0].card_id != tops[1].card_id

    def same(command, actor):
        for seat in (A, B):
            assert first.observe(seat) == second.observe(seat)
        events = [game.step(command, actor=actor).events for game in (first, second)]
        return events

    same(DeclarePurchase(), A)
    same(PassPriority(), A)
    same(PassPriority(), B)
    bought = same(BuyTreasureDeck(), A)
    for game, events, top in zip((first, second), bought, tops, strict=True):
        # Once bought, the card is an item in play and everyone sees it.
        assert _visible_events(events, B) == events
        assert game.observe(B).players[0].items[0].ref == top


def test_failed_purchase_of_the_deck_does_not_name_the_card():
    game = world(cents=9, treasures=[DRY_BABY, DRY_BABY, MEAT_BANG])
    game.step(DeclarePurchase(), actor=A)
    hidden = str(game.zones.treasure_deck.peek().instance_id)
    assert hidden not in repr(game.observe(A)) + repr(game.observe(B))
    events = pass_cycle(game).events
    assert PurchaseFailed(A, 10) in game.observe(B).events
    assert "A buys nothing: cannot pay 10c" in render_events(events)
    assert hidden not in repr(events)
    assert hidden not in repr(game.observe(A)) + repr(game.observe(B))


def test_menu_and_page_offer_the_declaration_and_both_choices():
    game = world(cents=10, items=[STEAMY_SALE])
    labels = [option.label for option in build_menu(game.observe(A))]
    assert "Declare a purchase (from 5¢)" in labels
    text = render_events(game.step(DeclarePurchase(), actor=A).events)
    assert "A declares a purchase" in text
    pass_cycle(game)
    view = game.observe(A)
    (buy,) = build_menu(view)
    assert buy.label == "Buy"
    assert [child.label for child in buy.children] == [
        "Buy Dry Baby (5¢)",
        "Buy Dry Baby (5¢)",
        "Buy the top card of the treasure deck (10¢)",
    ]
    scene = draw(view, 1)
    assert [offer.at for offer in scene.offers] == ["shop:0", "shop:1", "pile:treasure"]
    assert "pile:treasure" in {pile.place for pile in scene.piles}


@pytest.mark.parametrize(
    ("cents", "items", "price"),
    [
        (8, [], "from 10¢, you still need 2¢"),
        (10, [], "from 10¢"),
        (3, [STEAMY_SALE], "from 5¢, you still need 2¢"),
        (8, [STEAMY_SALE], "from 5¢"),
    ],
)
def test_menu_and_page_warn_that_cents_are_missing(cents, items, price):
    view = world(cents=cents, items=items).observe(A)
    label = f"Declare a purchase ({price})"
    assert label in [option.label for option in build_menu(view)]
    if "need" in price:  # the page says what a declaration would then do
        label = (
            f"Declare a purchase: with {cents}¢ you can buy nothing, because the "
            f"lowest price is {price[5:].partition(',')[0]}. "
            "It still uses up a purchase"
        )
    assert label in [offer.text for offer in draw(view, 1).offers]


def test_text_says_that_the_card_came_from_the_deck():
    game = world()
    events = choose_purchase(game, BuyTreasureDeck(), actor=A).events
    assert "A buys Dry Baby from the top of the treasure deck (10c)" in render_events(
        events
    )


# ── Bots, replay and saved games ────────────────────────────────────────────


@pytest.mark.parametrize("name", POLICIES)
def test_every_bot_can_take_over_a_declared_purchase(name):
    game = world(cents=10)
    declare_purchase(game)
    command = POLICIES[name](RNG(1))(game.observe(A))
    game.step(command, actor=A)
    assert len(game.state.get_player(A).items) == 1


@pytest.mark.parametrize("name", ["economy", "scoring"])
def test_buying_bots_declare_when_they_can_pay(name):
    for cents, declares in ((9, False), (10, True)):
        choice = POLICIES[name](RNG(1))(world(cents=cents).observe(A))
        assert (choice == DeclarePurchase()) == declares


def test_scoring_bot_takes_the_cheapest_and_draws_between_equals():
    def choices(**table):
        game = world(**table)
        declare_purchase(game)
        view = game.observe(A)
        return {scoring_policy(RNG(seed))(view) for seed in range(30)}

    assert choices() == {BuyShop(0), BuyShop(1), BuyTreasureDeck()}
    assert choices(items=[STEAMY_SALE]) == {BuyShop(0), BuyShop(1)}


def test_game_with_both_kinds_of_purchase_replays():
    config = BatchConfig(master_seed=0, policies=("scoring", "scoring"))
    run = play(config, 0)
    used = {entry["command"]["kind"] for entry in run.trace[1:]}
    assert {"DECLARE_PURCHASE", "BUY_SHOP", "BUY_TREASURE_DECK"} <= used
    assert replay(as_scenario(run, config.profile_id)) is None


def test_game_saved_during_a_purchase_continues(tmp_path):
    setup = saves.Setup(MIXED_EDITION_DEMO_3C.profile_id, 5, ("P1", "P2"))

    def table():
        return saves.Table(build_game(MIXED_EDITION_DEMO_3C, seed=5), {}, setup)

    saved = table()
    earn = scoring_policy(RNG(1))
    for _ in range(500):
        seat = saved.game.acting_seat
        command = earn(saved.game.observe(seat))
        if command == DeclarePurchase():
            break
        saved.play(seat, command)
    path = tmp_path / "game.json"
    for command in (DeclarePurchase(), PassPriority(), PassPriority()):
        saved.play(saved.game.acting_seat, command)
        saves.write_save(saved, path)
        again = table()
        for _ in saves.replay(saves.read_save(path), again):
            pass
        assert again.game.legal_commands() == saved.game.legal_commands()
        assert again.game.purchase_declared == saved.game.purchase_declared
    assert BuyTreasureDeck() in again.game.legal_commands()
