import pytest

from foursouls.cards.loot import DIME, LOOT_COIN
from foursouls.cards.monsters import FLY
from foursouls.cards.treasures import DRY_BABY, GODHEAD
from foursouls.cli.render import render_events
from foursouls.engine.events import (
    DestructionCommitted,
    EffectFizzled,
    HandObserved,
    ItemVoteCast,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    BuyShop,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import ItemVoteTarget, PlayerTarget, ShopItemTarget
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import declare_purchase, pass_cycle, reach_action

A, B, C = map(PlayerId, ("A", "B", "C"))


def ref(instance, card):
    return CardRef(InstanceId(instance), CardId(card))


def setup(card, *, seats=(A, B, C), controller=A, shop=False, response_card=None):
    players = {seat: PlayerState(seat, 5, 5) for seat in seats}
    players[controller].gain_treasure(ref("source", card))
    source = players[controller].items[0]
    for seat, player in players.items():
        player.gain_treasure(ref(f"item-{seat}", DRY_BABY))
        player.hand.append(ref(f"hand-{seat}", DIME))
    players[A].gain_treasure(ref("duplicate-A", DRY_BABY))
    if response_card is not None:
        players[C].gain_treasure(ref("response-item", response_card))
    game = setup_game(
        GameState.from_players(list(players.values())),
        loot_cards=[ref(f"loot-{i}", LOOT_COIN) for i in range(25)],
        treasure_cards=[ref(f"shop-{i}", GODHEAD) for i in range(4)] if shop else [],
        monster_cards=[ref("fly", FLY)],
        rng=RNG(0),
        check_conservation=True,
    )
    reach_action(game)
    return game, players, source


def offered(game, kind):
    return [
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, kind)
    ]


def activate(game, source, ability_id, target=lambda _: True):
    command = next(
        cmd
        for cmd in offered(game, ActivateItem)
        if cmd.instance_id == source.card_ref.instance_id
        and cmd.ability_id == ability_id
        and target(cmd.target)
    )
    game.step(command, actor=game.acting_seat)
    return pass_cycle(game)


def test_decoy_swaps_exact_items_and_preserves_charge_and_counters():
    game, players, source = setup("DECOY")
    source.eternal = True
    target = players[B].items[0]
    target.counters["test"] = 2
    players[C].items[0].eternal = True
    targets = [cmd.target for cmd in offered(game, ActivateItem)]
    assert [target.player_id for target in targets] == [B]
    activate(game, source, "swap")
    assert source in players[B].items and source.is_tapped and source.eternal
    assert target in players[A].items and target.counters == {"test": 2}
    assert not game.zones.treasure_discard.cards
    game.assert_card_conservation()


@pytest.mark.parametrize("decline", [True, False])
def test_incubus_inspects_and_can_exchange_exact_copies_privately(decline):
    game, players, source = setup("INCUBUS")
    assert source.eternal
    own, other = (tuple(players[seat].hand) for seat in (A, B))
    result = activate(game, source, "inspect_and_swap", lambda t: t == PlayerTarget(B))
    assert game.observe(B).decision is None and game.observe(C).decision is None
    assert any(
        e.cards == other
        for e in game.observe(A, events=result.events).events
        if isinstance(e, HandObserved)
    )
    assert not any(
        isinstance(e, HandObserved)
        for e in game.observe(C, events=result.events).events
    )
    choice = next(
        cmd for cmd in offered(game, ChooseTarget) if cmd.target.card_ref == other[0]
    )
    with pytest.raises(ValueError):
        game.step(choice, actor=B)
    if decline:
        game.step(offered(game, DeclineDecision)[0], actor=A)
        assert tuple(players[A].hand) == own and tuple(players[B].hand) == other
    else:
        game.step(choice, actor=A)
        assert tuple(players[A].hand) == own and tuple(players[B].hand) == other
        answer = next(
            cmd for cmd in offered(game, ChooseTarget) if cmd.target.card_ref == own[0]
        )
        game.step(answer, actor=A)
        assert tuple(players[A].hand) == (other[0], *own[1:])
        assert tuple(players[B].hand) == (own[0], *other[1:])
    game.assert_card_conservation()


def test_incubus_can_put_its_new_draw_back_on_top():
    game, players, source = setup("INCUBUS")
    top = game.zones.loot_deck.peek()
    before = tuple(players[A].hand)
    activate(game, source, "loot_and_return")
    assert tuple(players[A].hand) == (*before, top)
    command = next(
        cmd for cmd in offered(game, ChooseTarget) if cmd.target.card_ref == top
    )
    game.step(command, actor=A)
    assert tuple(players[A].hand) == before
    assert game.zones.loot_deck.peek() == top
    game.assert_card_conservation()


@pytest.mark.parametrize("seats", [(A, B), (A, B, C), (A, B, C, PlayerId("D"))])
def test_chaos_rotates_exact_hands_clockwise(seats):
    game, players, source = setup("CHAOS", seats=seats)
    before = [tuple(players[seat].hand) for seat in seats]
    activate(game, source, "rotate")
    assert [tuple(players[seat].hand) for seat in seats] == [before[-1], *before[:-1]]
    assert game.pending_decision is None
    game.assert_card_conservation()


@pytest.mark.parametrize("outcome", ["tie", "destroy", "eternal", "shop"])
def test_remote_detonator_votes_in_controller_order_and_tallies(outcome):
    game, players, source = setup("REMOTE_DETONATOR", controller=B, shop=True)
    if outcome == "eternal":
        players[A].items[0].eternal = True
    game.step(PassPriority(), actor=A)
    activate(game, source, "vote")
    target_ref = (
        game.zones.shop_slots.get(0)
        if outcome == "shop"
        else players[A].items[0].card_ref
    )
    end_events = []
    for ballot_count, voter in enumerate((B, C, A)):
        assert game.acting_seat == voter
        assert game.pending_decision.owner_id == voter
        view = game.observe(voter)
        assert [event.voter for event in view.item_ballots] == [B, C][:ballot_count]
        if ballot_count:
            assert [
                event.voter for event in view.events if isinstance(event, ItemVoteCast)
            ] == [[B, C][ballot_count - 1]]
            empty = game.observe(voter, events=())
            assert empty.events == () and empty.item_ballots == view.item_ballots
        labels = [action.target_label for action in view.actions]
        assert len(set(labels)) == len(labels)
        commands = offered(game, ChooseTarget)
        assert all(isinstance(cmd.target, ItemVoteTarget) for cmd in commands)
        selected = players[voter].items[0].card_ref if outcome == "tie" else target_ref
        command = next(cmd for cmd in commands if cmd.target.item.card_ref == selected)
        if outcome == "shop":
            assert isinstance(command.target.item, ShopItemTarget)
        first_a_copy = selected == players[A].items[0].card_ref
        wrong = A if voter != A else B
        with pytest.raises(ValueError):
            game.step(command, actor=wrong)
        result = game.step(command, actor=voter)
        end_events.extend(result.events)
        assert any(
            isinstance(e, ItemVoteCast) and e.voter == voter for e in result.events
        )
        if first_a_copy:
            assert "(A, copy 1)" in render_events(result.events)
    assert game.pending_decision is None
    destroyed = [e.card_ref for e in end_events if isinstance(e, DestructionCommitted)]
    assert destroyed == ([target_ref] if outcome in {"destroy", "shop"} else [])
    if outcome == "shop":
        assert game.zones.shop_slots.get(0) != target_ref
    game.assert_card_conservation()


def test_setup_and_shop_acquisition_apply_printed_eternal():
    player = PlayerState(A, 5, 5, cents=20)
    card = ref("shop-incubus", "INCUBUS")
    game = setup_game(
        GameState.from_players([player]),
        loot_cards=[],
        treasure_cards=[card],
        monster_cards=[ref("fly", FLY)],
        rng=RNG(0),
        check_conservation=True,
    )
    reach_action(game)
    declare_purchase(game)
    command = offered(game, BuyShop)[0]
    game.step(command, actor=A)
    assert any(item.card_ref == card and item.eternal for item in player.items)
    game.assert_card_conservation()


def test_decoy_follows_a_target_that_stays_in_play_under_another_opponent():
    game, players, source = setup("DECOY", response_card="DECOY")
    target = players[B].items[0]
    responder = players[C].items[-1]

    def swap_command(item):
        return next(
            cmd
            for cmd in offered(game, ActivateItem)
            if cmd.instance_id == item.card_ref.instance_id
            and cmd.target.card_ref == target.card_ref
        )

    game.step(swap_command(source), actor=A)
    game.step(PassPriority(), actor=A)
    game.step(PassPriority(), actor=B)
    game.step(swap_command(responder), actor=C)
    pass_cycle(game)
    assert target in players[C].items and responder in players[B].items
    pass_cycle(game)
    assert target in players[A].items and source in players[C].items
    assert source.is_tapped and responder.is_tapped
    game.assert_card_conservation()


def test_decoy_fizzles_if_the_target_leaves_play():
    game, players, source = setup("DECOY", response_card="REMOTE_DETONATOR")
    target = players[B].items[0].card_ref
    original = next(
        cmd
        for cmd in offered(game, ActivateItem)
        if cmd.instance_id == source.card_ref.instance_id
        and cmd.target.card_ref == target
    )
    game.step(original, actor=A)
    game.step(PassPriority(), actor=A)
    game.step(PassPriority(), actor=B)
    activate(game, players[C].items[-1], "vote")
    for voter in (C, A, B):
        cmd = next(
            cmd
            for cmd in offered(game, ChooseTarget)
            if cmd.target.item.card_ref == target
        )
        game.step(cmd, actor=voter)
    outcome = pass_cycle(game)
    assert any(isinstance(event, EffectFizzled) for event in outcome.events)
    assert source in players[A].items and source.is_tapped
    assert target in game.zones.treasure_discard.cards
    game.assert_card_conservation()
