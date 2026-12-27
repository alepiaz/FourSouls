import pytest

from foursouls.cards.treasures import TREASURE_REGISTRY, _load_registry
from foursouls.engine.events import PurchaseFailed, RollFinalized, ShopBought
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    BuyShop,
    DeclareAttack,
    DeclarePurchase,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    declare_purchase,
    discard_to_limit,
    pass_cycle,
    reach_action,
    roll_and_pass,
)


def card(instance, definition):
    return CardRef(InstanceId(instance), CardId(definition))


@pytest.fixture
def limits(monkeypatch, tmp_path):
    fixture = tmp_path / "treasures.yaml"
    fixture.write_text(
        """R25_LIMITS:
  name: Limits fixture
  abilities:
    - ability_id: limits
      kind: static
      effects:
        - type: modify_controller_limits
          hand_limit_delta: -2
          loot_plays_delta: 1
          attacks_delta: 1
          purchases_delta: 1
          shop_cost_delta: -4
        - {type: modify_attack_roll, amount: 1}
        - {type: modify_roll, amount: 1}
R25_NO_LOOT:
  name: Loot allowance fixture
  abilities:
    - ability_id: reduce_loot
      kind: static
      effects: [{type: modify_controller_limits, loot_plays_delta: -1}]
""",
        encoding="utf-8",
    )
    ref = card("limits", "R25_LIMITS")
    for card_id, definition in _load_registry(fixture).items():
        monkeypatch.setitem(TREASURE_REGISTRY, card_id, definition)
    return ref


def offer(game, command_type):
    return [
        action
        for action in game.get_legal_actions()
        if isinstance(action.command, command_type)
    ]


def step(game, command):
    return game.step(command, actor=game.acting_seat)


def steal_limits(game):
    step(game, PassPriority())
    (swap,) = offer(game, ActivateItem)
    step(game, swap.command)
    pass_cycle(game)
    # The Decoy controller gets priority after its ability resolves.
    if game.acting_seat != game.state.active_player_id:
        step(game, PassPriority())


@pytest.mark.parametrize("transfer", [False, True])
def test_allowances_and_shop_price_follow_the_current_controller(
    monkeypatch, limits, transfer
):
    active = PlayerState(PlayerId("P1"), 5, 5, cents=20)
    other = PlayerState(PlayerId("P2"), 2, 2)
    other.gain_treasure(card("decoy", "DECOY"))
    game = setup_game(
        GameState.from_players([active, other]),
        loot_cards=[card(f"coin-{i}", "LOOT_COIN") for i in range(5)],
        treasure_cards=[limits, card("meat", "MEAT!")],
        monster_cards=[card(f"fly-{i}", "ATTACK_FLY") for i in range(2)],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    step(game, offer(game, PlayLoot)[0].command)
    pass_cycle(game)
    choose_attack(game, AttackMonster(0))
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 2)
    assert (
        next(
            event.value
            for event in roll_and_pass(game).events
            if isinstance(event, RollFinalized)
        )
        == 2
    )

    assert not offer(game, PlayLoot)
    assert not offer(game, DeclareAttack)
    declare_purchase(game)
    buy = next(
        action
        for action in offer(game, BuyShop)
        if game.zones.shop_slots.get(action.command.slot_index) == limits
    )
    assert buy.metadata["cost"] == 10
    assert (
        next(
            event.cost
            for event in step(game, buy.command).events
            if isinstance(event, ShopBought)
        )
        == 10
    )

    assert offer(game, PlayLoot)
    assert offer(game, DeclareAttack)
    (discounted,) = offer(game, DeclarePurchase)
    assert discounted.metadata["cost"] == 6

    if transfer:
        step(game, DeclareAttack())
        steal_limits(game)
        pass_cycle(game)
        assert offer(game, EndTurn)
        assert not offer(game, AttackMonster)
        assert not offer(game, PlayLoot)
        assert not offer(game, DeclareAttack)
        assert not offer(game, DeclarePurchase)
        with pytest.raises(ValueError, match="Illegal command"):
            step(game, discounted.command)
    else:
        step(game, offer(game, PlayLoot)[0].command)
        pass_cycle(game)
        assert not offer(game, PlayLoot)
        choose_attack(game, AttackMonster(1))
        assert (
            next(
                event.value
                for event in roll_and_pass(game).events
                if isinstance(event, RollFinalized)
            )
            == 4
        )
        assert not offer(game, DeclareAttack)
        before = active.cents
        (left,) = game.zones.shop_slots.filled_indices()
        assert (
            next(
                event.cost
                for event in choose_purchase(game, BuyShop(left)).events
                if isinstance(event, ShopBought)
            )
            == 6
        )
        assert active.cents == before - 6
        assert not offer(game, DeclarePurchase)
    game.assert_card_conservation()


@pytest.mark.parametrize(("transfer", "expected"), [(False, 8), (True, 10)])
def test_end_phase_uses_live_hand_limit(limits, transfer, expected):
    active = PlayerState(PlayerId("P1"), 2, 2)
    other = PlayerState(PlayerId("P2"), 2, 2)
    active.gain_treasure(limits)
    other.gain_treasure(card("decoy", "DECOY"))
    game = setup_game(
        GameState.from_players([active, other]),
        loot_cards=[card(f"coin-{i}", "LOOT_COIN") for i in range(11)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        starting_hand_size=11,
        check_conservation=True,
    )
    reach_action(game)
    assert len(active.hand) == 11
    if transfer:
        steal_limits(game)
    step(game, EndTurn())
    pass_cycle(game)
    pass_cycle(game)
    prompt = game.observe(active.player_id).decision.prompt
    assert f"hand limit {expected}: " in prompt
    assert f"({11 - expected} to go)" in prompt
    discard_to_limit(game)
    assert len(active.hand) == expected
    assert game.state.active_player_id == other.player_id
    game.assert_card_conservation()


@pytest.mark.parametrize(("transfer", "expected"), [(False, 6), (True, 5)])
def test_non_attack_roll_reads_current_items_at_finalization(
    monkeypatch, limits, transfer, expected
):
    active = PlayerState(PlayerId("P1"), 2, 2)
    other = PlayerState(PlayerId("P2"), 2, 2)
    active.gain_treasure(limits)
    other.gain_treasure(card("decoy", "DECOY"))
    game = setup_game(
        GameState.from_players([active, other]),
        loot_cards=[card("rune", "BLANK_RUNE")],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 5)
    (play,) = offer(game, PlayLoot)
    step(game, play.command)
    pass_cycle(game)
    assert len(game.pending_rolls()) == 1
    if transfer:
        steal_limits(game)
    (roll,) = [
        event for event in pass_cycle(game).events if isinstance(event, RollFinalized)
    ]
    assert roll.value == expected
    game.assert_card_conservation()


@pytest.mark.parametrize("cents", [9, 10])
def test_shop_reprices_when_discount_leaves_in_response(limits, cents):
    active = PlayerState(PlayerId("P1"), 2, 2, cents=cents)
    other = PlayerState(PlayerId("P2"), 2, 2)
    active.gain_treasure(limits)
    other.gain_treasure(card("decoy", "DECOY"))
    game = setup_game(
        GameState.from_players([active, other]),
        loot_cards=[],
        treasure_cards=[card("meat", "MEAT!")],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    (discounted,) = offer(game, DeclarePurchase)
    assert discounted.metadata["cost"] == 6
    step(game, discounted.command)
    steal_limits(game)
    events = pass_cycle(game).events
    if cents == 9:
        assert PurchaseFailed(active.player_id, 10) in events
        assert not offer(game, BuyShop)
        assert active.cents == 9
        assert game.zones.shop_slots.get(0) is not None
    else:
        (repriced,) = offer(game, BuyShop)
        assert repriced.metadata["cost"] == 10
        events = step(game, repriced.command).events
        assert any(isinstance(event, ShopBought) for event in events)
        assert active.cents == 0
    assert not offer(game, DeclarePurchase)
    game.assert_card_conservation()


def test_character_grant_survives_a_reduced_ordinary_loot_allowance(limits):
    active = PlayerState(
        PlayerId("P1"), 2, 2, character=ItemInPlay(card("isaac", "ISAAC"), eternal=True)
    )
    other = PlayerState(PlayerId("P2"), 2, 2)
    active.gain_treasure(card("no-loot", "R25_NO_LOOT"))
    game = setup_game(
        GameState.from_players([active, other]),
        loot_cards=[card(f"coin-{i}", "LOOT_COIN") for i in range(5)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    assert not offer(game, PlayLoot)
    (tap,) = offer(game, ActivateCharacterAbility)
    step(game, tap.command)
    pass_cycle(game)
    step(game, offer(game, PlayLoot)[0].command)
    pass_cycle(game)
    assert active.cents == 1
    assert not offer(game, PlayLoot)
    game.assert_card_conservation()
