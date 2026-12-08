"""R21.1 change of control through a declarative test item."""

import pytest

from foursouls.cards.loot import GOLD_BOMB_BANG_BANG, LOOT_COIN
from foursouls.cards.monsters import CLOTTY
from foursouls.cards.treasures import (
    DRY_BABY,
    GODHEAD,
    MEAT_BANG,
    TREASURE_REGISTRY,
    _load_registry,
)
from foursouls.engine.events import DamageDealt, ItemActivated, ItemGiven, RollFinalized
from foursouls.engine.rng import RNG
from foursouls.model.commands import ActivateItem, AttackMonster, ChooseTarget, PlayLoot
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import ItemTarget, PlayerTarget, RollTarget
from foursouls.rulesets.common.movement import TransferItemEffect
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, pass_cycle, place_die, reach_action

A, B = PlayerId("A"), PlayerId("B")
RELAY = CardId("R21_EXCHANGE_FIXTURE")
LISTENER = CardId("R21_LISTENER_FIXTURE")


def ref(instance, card):
    return CardRef(InstanceId(instance), card)


def setup(
    monkeypatch,
    tmp_path,
    *,
    trigger,
    first,
    second,
    loot=(),
    destination="chosen_item",
    listeners=False,
):
    path = tmp_path / "treasure.yaml"
    path.write_text(
        f"""R21_EXCHANGE_FIXTURE:
  name: Exchange fixture
  abilities:
    - ability_id: exchange
      kind: triggered
      trigger: {{event_type: {trigger}}}
      usage_limit: {{max_uses: 1, reset: each_turn}}
      targets:
        - {{type: source}}
        - {{type: {destination}}}
      effects:
        - {{type: transfer_item}}
R21_LISTENER_FIXTURE:
  name: Give listener fixture
  abilities:
    - ability_id: observe_give
      kind: triggered
      trigger: {{event_type: ItemGiven}}
      targets:
        - {{type: triggering_player}}
        - {{type: trigger_target}}
      effects:
        - {{type: heal, amount: 1}}
""",
        encoding="utf-8",
    )
    definitions = _load_registry(path)
    monkeypatch.setitem(TREASURE_REGISTRY, RELAY, definitions[RELAY])
    monkeypatch.setitem(TREASURE_REGISTRY, LISTENER, definitions[LISTENER])
    a, b = PlayerState(A, 6, 6), PlayerState(B, 6, 6)
    a.items.append(first)
    b.items.append(second)
    a.hand.extend(loot)
    if listeners:
        for player in (a, b):
            player.gain_treasure(ref(f"listener-{player.player_id}", LISTENER))
    game = setup_game(
        GameState.from_players([a, b]),
        loot_cards=[ref(f"cent-{i}", LOOT_COIN) for i in range(10)],
        treasure_cards=[],
        monster_cards=[ref("monster", CLOTTY)],
        rng=RNG(0),
        check_conservation=True,
    )
    return game, a, b


def submit(game, command):
    assert command in [action.command for action in game.get_legal_actions()]
    return game.step(command, actor=game.acting_seat)


def choose_item(game, card):
    choice = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, ChooseTarget)
        and isinstance(action.command.target, ItemTarget)
        and action.command.target.card_ref == card
    )
    submit(game, choice)
    return choice.target


def test_swap_keeps_activated_ability_with_original_controller(monkeypatch, tmp_path):
    godhead = ItemInPlay(ref("godhead", GODHEAD), counters={"charge": 4})
    relay = ItemInPlay(ref("relay", RELAY))
    game, a, b = setup(
        monkeypatch, tmp_path, trigger="ItemActivated", first=godhead, second=relay
    )
    reach_action(game)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 3)
    choose_attack(game, AttackMonster(0))
    place_die(game)
    (roll,) = game.pending_rolls()
    submit(game, ActivateItem(godhead.card_ref.instance_id, RollTarget(roll.stack_id)))
    old_target = choose_item(game, godhead.card_ref)
    events = pass_cycle(game).events
    assert [
        (e.card_ref, e.giver_id, e.recipient_id)
        for e in events
        if isinstance(e, ItemGiven)
    ] == [(relay.card_ref, B, A), (godhead.card_ref, A, B)]
    assert a.items[0] is relay
    assert b.items[0] is godhead
    assert godhead.is_tapped and godhead.counters == {"charge": 4}
    assert game.zone_identities.resolve(old_target.zone_entry_id) is None
    new_target = game.register_play_card("item", ItemTarget(B, godhead.card_ref))
    assert new_target.zone_entry_id != old_target.zone_entry_id
    (relay_listener,) = game.event_dispatcher.subscriptions_for(ItemActivated)
    assert relay_listener.ability.controller_id == A
    assert not relay_listener.ability.can_use(game.state.turn_number)
    pass_cycle(game)
    assert game.pending_decision.owner_id == A
    command = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, ChooseTarget)
    )
    submit(game, command)
    assert game.pending_rolls()[0].value != 3
    game.assert_card_conservation()


@pytest.mark.parametrize("recipient", [A, B])
def test_dry_baby_protection_follows_the_item_after_swap(
    monkeypatch, tmp_path, recipient
):
    dry = ItemInPlay(ref("dry-baby", DRY_BABY))
    relay = ItemInPlay(ref("relay", RELAY))
    bomb = ref("bomb", GOLD_BOMB_BANG_BANG)
    game, a, b = setup(
        monkeypatch,
        tmp_path,
        trigger="TurnStarted",
        first=relay,
        second=dry,
        loot=(bomb,),
    )
    choose_item(game, dry.card_ref)
    pass_cycle(game)
    reach_action(game)
    assert a.items[0] is dry and b.items[0] is relay
    submit(game, PlayLoot(bomb, PlayerTarget(recipient)))
    events = pass_cycle(game).events
    if not any(isinstance(event, DamageDealt) for event in events):
        events += pass_cycle(game).events
    (damage,) = [event for event in events if isinstance(event, DamageDealt)]
    assert damage.amount == (1 if recipient == A else 3)
    game.assert_card_conservation()


def test_meat_modifies_the_roll_at_resolution_after_swap(monkeypatch, tmp_path):
    meat = ItemInPlay(ref("meat", MEAT_BANG))
    relay = ItemInPlay(ref("relay", RELAY))
    game, a, b = setup(
        monkeypatch, tmp_path, trigger="TurnStarted", first=relay, second=meat
    )
    choose_item(game, meat.card_ref)
    pass_cycle(game)
    reach_action(game)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 3)
    choose_attack(game, AttackMonster(0))
    place_die(game)
    assert game.pending_rolls()[0].value == 3
    (final,) = [
        event for event in pass_cycle(game).events if isinstance(event, RollFinalized)
    ]
    assert final.value == 4 and a.attack + a.attack_bonus == 1
    assert a.items[0] is meat and b.items[0] is relay
    game.assert_card_conservation()


def test_swap_with_invalid_destination_leaves_both_items_untouched(
    monkeypatch, tmp_path
):
    meat = ItemInPlay(ref("meat", MEAT_BANG))
    dry = ItemInPlay(ref("dry-baby", DRY_BABY), eternal=True)
    game, a, b = setup(
        monkeypatch, tmp_path, trigger="TurnStarted", first=meat, second=dry
    )
    source = game.register_play_card("item", ItemTarget(A, meat.card_ref))
    destination = game.register_play_card("item", ItemTarget(B, dry.card_ref))
    swap = TransferItemEffect(game, source, destination)
    assert not swap.validate(game.state)
    swap.apply(game.state)
    assert a.items == [meat] and b.items == [dry]
    assert game.zone_identities.resolve(source.zone_entry_id) == source
    assert game.zone_identities.resolve(destination.zone_entry_id) == destination
    game.assert_card_conservation()


def test_give_rebinds_item_and_preserves_counters(monkeypatch, tmp_path):
    relay = ItemInPlay(ref("relay", RELAY), counters={"charge": 2})
    meat = ItemInPlay(ref("meat", MEAT_BANG))
    game, a, b = setup(
        monkeypatch,
        tmp_path,
        trigger="TurnStarted",
        first=relay,
        second=meat,
        destination="chosen_player",
    )
    command = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, ChooseTarget)
        and action.command.target == PlayerTarget(B)
    )
    submit(game, command)
    events = pass_cycle(game).events
    (given,) = [event for event in events if isinstance(event, ItemGiven)]
    assert (given.card_ref, given.giver_id, given.recipient_id) == (
        relay.card_ref,
        A,
        B,
    )
    assert a.items == [] and b.items == [meat, relay]
    assert relay.counters == {"charge": 2}
    game.assert_card_conservation()


def test_swap_groups_both_give_triggers_in_active_seat_order(monkeypatch, tmp_path):
    relay = ItemInPlay(ref("relay", RELAY))
    meat = ItemInPlay(ref("meat", MEAT_BANG))
    game, a, b = setup(
        monkeypatch,
        tmp_path,
        trigger="TurnStarted",
        first=relay,
        second=meat,
        listeners=True,
    )
    choose_item(game, meat.card_ref)
    pass_cycle(game)
    for seat in (A, B):
        decision = game.pending_decision
        assert decision.owner_id == seat
        assert decision.kind is DecisionKind.TRIGGER_ORDER
        assert len(decision.candidates) == 2
        command = next(
            action.command
            for action in game.get_legal_actions()
            if isinstance(action.command, ChooseTarget)
            and game.ability_engine.trigger_queue.get(
                action.command.target
            ).context.triggering_event.card_ref
            == meat.card_ref
        )
        submit(game, command)

    placements = [item.context for item in game.stack.items()]
    assert [context.controller_id for context in placements] == [A, A, B, B]
    assert [context.triggering_event.card_ref for context in placements] == [
        meat.card_ref,
        relay.card_ref,
        meat.card_ref,
        relay.card_ref,
    ]
    for context in placements:
        event = context.triggering_event
        assert context.selected_targets == (
            PlayerTarget(event.giver_id),
            ItemTarget(event.recipient_id, event.card_ref, event.zone_entry_id),
        )
    game.assert_card_conservation()
