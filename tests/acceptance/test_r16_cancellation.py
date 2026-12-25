from dataclasses import replace
from pathlib import Path

import pytest

from foursouls.cards.loot import BLANK_RUNE, BUTTER_BEAN, DICE_SHARD, DIME
from foursouls.cards.monsters import CLOTTY, CURSED_PSY_HORF
from foursouls.cards.treasures import (
    NO,
    TREASURE_REGISTRY,
    YUM_HEART,
    _load_registry,
)
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import (
    CardDrawn,
    CardWouldBeDestroyed,
    DestructionCommitted,
    EffectFizzled,
    ItemActivated,
    ItemGiven,
    RollFinalized,
    StackItemCancelled,
)
from foursouls.engine.rng import RNG
from foursouls.engine.stack import Stack
from foursouls.model.abilities import AbilityDefinition, AbilityInstance
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    BuyShop,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import (
    ActivationMode,
    CancellationScope,
    StackKind,
    StackMetadata,
    StackSourceKind,
)
from foursouls.model.target import ItemTarget, PlayerTarget, RollTarget, StackItemTarget
from foursouls.rulesets.common.effects import CancelStackItemEffect, GainCentsEffect
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    place_die,
    reach_action,
)

PAID_FIXTURE = CardId("R16_PAID_TEST")


def ref(instance, card):
    return CardRef(InstanceId(instance), card)


def step(game, command):
    assert command in [action.command for action in game.get_legal_actions()]
    return game.step(command, actor=game.acting_seat).events


def resolve(game):
    return (*step(game, PassPriority()), *step(game, PassPriority()))


@pytest.fixture
def paid_card(tmp_path, monkeypatch):
    yaml_file = Path(tmp_path) / "paid.yaml"
    yaml_file.write_text(
        """
R16_PAID_TEST:
  name: Paid test
  abilities:
    - ability_id: charge_attack
      kind: static
      conditions:
        - {type: source_counter_at_least, counter: charge, amount: 1}
      effects:
        - {type: modify_controller_stats, attack_delta: 1}
  activations:
    - ability_id: flip
      costs:
        - type: pay_cents
          amount: 4
      target_type: roll
      effect:
        type: control_roll
        operation: flip
    - ability_id: counter_flip
      costs:
        - type: remove_source_counters
          counter: charge
          amount: 1
      target_type: roll
      effect:
        type: control_roll
        operation: flip
    - ability_id: tap_flip
      costs:
        - type: tap_source
      target_type: roll
      effect:
        type: control_roll
        operation: flip
    - ability_id: compound_flip
      costs:
        - type: tap_source
        - type: pay_cents
          amount: 4
        - type: remove_source_counters
          counter: charge
          amount: 1
        - type: remove_source_counters
          counter: charge
          amount: 1
      target_type: roll
      effect:
        type: control_roll
        operation: flip
    - ability_id: item_payment
      costs:
        - {type: pay_cents, amount: 4}
        - {type: destroy_items, amount: 2}
        - {type: give_items, amount: 1}
      target_type: roll
      effect:
        type: control_roll
        operation: flip
    - ability_id: bulk_payment
      costs:
        - {type: destroy_items, amount: 12}
      target_type: roll
      effect:
        type: control_roll
        operation: flip
""",
        encoding="utf8",
    )
    cards = _load_registry(yaml_file)
    monkeypatch.setitem(TREASURE_REGISTRY, PAID_FIXTURE, cards[PAID_FIXTURE])


def setup(
    *,
    cards=(NO, NO),
    seed=9,
    shop=(),
    loot=(BUTTER_BEAN,) * 6,
    monster=CLOTTY,
    extra_items=(),
):
    players = [
        PlayerState(
            PlayerId(f"P{i}"),
            max_hp=2,
            hp=2,
            cents=20,
            items=[ItemInPlay(ref(f"item{i}", card))] if card else [],
        )
        for i, card in enumerate(cards, 1)
    ]
    players[0].items.extend(
        ItemInPlay(ref(f"extra{i}", card)) for i, card in enumerate(extra_items)
    )
    game = setup_game(
        GameState.from_players(players),
        loot_cards=[ref(f"loot{i}", card) for i, card in enumerate(loot)],
        treasure_cards=[ref(f"shop{i}", card) for i, card in enumerate(shop)],
        monster_cards=[ref("monster", monster)],
        monster_slot_count=1,
        rng=RNG(seed=seed),
        check_conservation=True,
    )
    reach_action(game)
    return game, *players


@pytest.mark.parametrize(
    "kind,source,mode,no,bean",
    [
        (StackKind.LOOT_PLAY, StackSourceKind.LOOT, None, False, True),
        (
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.ITEM,
            ActivationMode.TAP,
            True,
            True,
        ),
        (
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.ITEM,
            ActivationMode.PAID,
            True,
            True,
        ),
        (StackKind.ACTIVATED_ABILITY, StackSourceKind.ITEM, None, False, False),
        (
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.CHARACTER,
            ActivationMode.TAP,
            False,
            False,
        ),
        (StackKind.TRIGGERED_ABILITY, StackSourceKind.ITEM, None, False, False),
        (StackKind.TRIGGERED_ABILITY, StackSourceKind.MONSTER, None, False, False),
        (StackKind.MONSTER_EVENT, StackSourceKind.MONSTER, None, False, False),
        (StackKind.DIE_ROLL, StackSourceKind.RULES, None, False, False),
        (StackKind.COMBAT_DAMAGE, StackSourceKind.RULES, None, False, False),
        (StackKind.DEATH, StackSourceKind.RULES, None, False, False),
        (StackKind.SYSTEM, StackSourceKind.RULES, None, False, False),
        (StackKind.SYNTHETIC_TEST, StackSourceKind.RULES, None, False, False),
    ],
)
def test_scope_matrix(kind, source, mode, no, bean):
    metadata = StackMetadata(
        kind,
        source,
        None if source is StackSourceKind.RULES else ref("irrelevant", DIME),
        ability_id="identifier"
        if kind
        in (
            StackKind.ACTIVATED_ABILITY,
            StackKind.TRIGGERED_ABILITY,
            StackKind.MONSTER_EVENT,
        )
        else None,
        activation_mode=mode,
    )
    stack = Stack()
    entry = stack.push(
        controller_id=PlayerId("P1"),
        metadata=metadata,
        effect=GainCentsEffect(PlayerId("P1"), 1),
        label="Misleading item name",
    )
    assert stack.can_cancel(entry.stack_id, CancellationScope.ITEM_ACTIVATION) is no
    assert (
        stack.can_cancel(entry.stack_id, CancellationScope.ITEM_ACTIVATION_OR_LOOT)
        is bean
    )


def no_command(item, entry):
    return ActivateItem(
        item.card_ref.instance_id, StackItemTarget(entry.stack_id), ability_id="cancel"
    )


@pytest.mark.parametrize("ability_id", ["flip", "counter_flip", "tap_flip"])
@pytest.mark.parametrize("use_bean", [False, True])
def test_cost_is_committed_when_item_roll_modifier_is_cancelled(
    paid_card, ability_id, use_bean
):
    game, player, other = setup(cards=(PAID_FIXTURE, NO))
    item = player.items[0]
    item.counters["charge"] = 1
    if ability_id != "tap_flip":
        item.tap()
    choose_attack(game, AttackMonster(0))
    place_die(game)
    roll = game.pending_rolls()[0]
    modifier = ActivateItem(
        item.card_ref.instance_id, RollTarget(roll.stack_id), ability_id=ability_id
    )
    actions = game.get_legal_actions()
    assert actions == game.get_legal_actions()
    assert len({action.key for action in actions}) == len(actions)
    with pytest.raises(ValueError, match="authorized"):
        game.step(modifier, actor=other.player_id)
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(
            ActivateItem(
                item.card_ref.instance_id, RollTarget(999), ability_id=ability_id
            )
        )
    assert (player.cents, item.counters["charge"]) == (20, 1)
    assert game.observe(player.player_id).players[0].attack_bonus == 1
    step(game, modifier)
    assert game.observe(player.player_id).players[0].attack_bonus == (
        0 if ability_id == "counter_flip" else 1
    )
    entry = game.stack.top()
    assert entry.metadata.activation_mode is (
        ActivationMode.TAP if ability_id == "tap_flip" else ActivationMode.PAID
    )
    assert entry.context.ability_id == entry.metadata.ability_id == ability_id
    if ability_id == "flip":
        # Paid abilities can be repeated on the same roll from the same tapped source.
        step(game, modifier)
        second = game.stack.top()
        assert second.stack_id != entry.stack_id
        assert second.context.ability_instance_id == entry.context.ability_instance_id
        entry = second
    step(game, PassPriority())
    target = StackItemTarget(entry.stack_id)
    if use_bean:
        game.state.turn_flags.extra_loot_plays[str(other.player_id)] = 1
        bean = other.hand[0]
        cancel_command = PlayLoot(bean, target)
    else:
        cancel_command = no_command(other.items[0], entry)
    illegal_roll = StackItemTarget(roll.stack_id)
    assert all(
        getattr(a.command, "target", None) != illegal_roll
        for a in game.get_legal_actions()
    )
    step(game, cancel_command)
    events = resolve(game)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemCancelled)
    ] == [entry.stack_id]
    assert game.pending_rolls()[0] == roll
    assert player.cents == (12 if ability_id == "flip" else 20)
    assert item.counters["charge"] == (0 if ability_id == "counter_flip" else 1)
    assert item.is_tapped and item in player.items
    assert item.card_ref not in game.zones.treasure_discard.cards
    if ability_id == "flip":
        assert len(game.stack.items()) == 2
        resolve(game)
        assert game.pending_rolls()[0].value == 7 - roll.value
    events = resolve(game)
    assert len([event for event in events if isinstance(event, RollFinalized)]) == 1
    game.assert_card_conservation()


def test_no_is_available_from_shop_and_can_cancel_another_no():
    game, player, other = setup(cards=(None, NO), shop=(NO,))
    choose_purchase(game, BuyShop(0))
    original = other.items[0]
    root = game.push_to_stack(
        controller_id=other.player_id,
        metadata=StackMetadata(
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.ITEM,
            original.card_ref,
            ability_id="fixture",
            activation_mode=ActivationMode.TAP,
        ),
        effect=GainCentsEffect(other.player_id, 1),
    )
    step(game, PassPriority())
    step(game, no_command(player.items[0], root))
    pending = game.stack.top()
    step(game, PassPriority())
    step(game, no_command(original, pending))
    events = resolve(game)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemCancelled)
    ] == [pending.stack_id]
    assert game.stack.items() == (root,)
    assert all(item.is_tapped for item in (player.items[0], original))
    resolve(game)
    assert other.cents == 21


def test_stale_target_fizzles_and_cancelled_virtual_loot_does_not_discard():
    game, player, other = setup()
    virtual = game.push_to_stack(
        controller_id=other.player_id,
        metadata=StackMetadata(
            StackKind.LOOT_PLAY,
            StackSourceKind.LOOT,
            ref("virtual", DIME),
            virtual_loot=True,
        ),
        effect=GainCentsEffect(other.player_id, 10),
    )
    game.assert_card_conservation()
    step(game, PassPriority())
    step(game, PlayLoot(player.hand[0], StackItemTarget(virtual.stack_id)))
    cancellation = game.stack.top()
    # Simulate another cancellation before this response resolves.
    effect = CancelStackItemEffect(
        virtual.stack_id,
        game.stack,
        game.log,
        CancellationScope.ITEM_ACTIVATION_OR_LOOT,
    )
    effect.apply(game.state)
    effect.apply(game.state)
    assert (
        len(
            [
                event
                for event in game.log.events
                if isinstance(event, StackItemCancelled)
            ]
        )
        == 1
    )
    events = resolve(game)
    assert [event.stack_id for event in events if isinstance(event, EffectFizzled)] == [
        cancellation.stack_id
    ]
    assert len(game.zones.loot_discard.cards) == 1
    assert other.cents == 20
    game.assert_card_conservation()


@pytest.mark.parametrize("destination", ["other_player", "discard"])
def test_pending_activation_keeps_its_category_and_controller_after_source_moves(
    destination,
):
    game, player, opponent = setup(cards=(YUM_HEART, NO))
    item = player.items[0]
    step(game, ActivateItem(item.card_ref.instance_id, PlayerTarget(player.player_id)))
    entry = game.stack.top()
    player.items.remove(item)
    game.retire_play_card(item.card_ref, "item")
    if destination == "other_player":
        opponent.items.append(item)
        game.register_play_card("item", ItemTarget(opponent.player_id, item.card_ref))
    else:
        game.zones.treasure_discard.add(item.card_ref)
    assert entry.controller_id == entry.context.controller_id == player.player_id
    step(game, PassPriority())
    step(game, no_command(opponent.items[0], entry))
    assert [e.stack_id for e in resolve(game) if isinstance(e, StackItemCancelled)] == [
        entry.stack_id
    ]
    assert player.prevent_damage == 0
    assert game.zones.treasure_discard.cards.count(item.card_ref) == (
        destination == "discard"
    )
    game.assert_card_conservation()


def test_unaffordable_activations_and_ambiguous_command_preserve_state(paid_card):
    game, player, _ = setup(cards=(PAID_FIXTURE, NO))
    item = player.items[0]
    player.cents = 3
    choose_attack(game, AttackMonster(0))
    place_die(game)
    target = RollTarget(game.pending_rolls()[0].stack_id)
    legal = game.legal_commands()
    stack = game.stack.items()
    for ability_id in ("flip", "counter_flip", None, "missing", ""):
        request = ActivateItem(item.card_ref.instance_id, target, ability_id=ability_id)
        assert request not in legal
        with pytest.raises(ValueError, match="Illegal command"):
            game.step(request)
        assert game.stack.items() == stack
        assert player.cents == 3 and not item.counters and not item.is_tapped


@pytest.mark.parametrize(
    "cents,counters,tapped", [(3, 2, False), (20, 1, False), (20, 2, True)]
)
def test_compound_activation_prechecks_all_costs_before_payment(
    paid_card, cents, counters, tapped
):
    game, player, opponent = setup(cards=(PAID_FIXTURE, NO))
    item = player.items[0]
    player.cents = cents
    item.counters["charge"] = counters
    if tapped:
        item.tap()
    choose_attack(game, AttackMonster(0))
    place_die(game)
    target = RollTarget(game.pending_rolls()[0].stack_id)
    activate = ActivateItem(
        item.card_ref.instance_id, target, ability_id="compound_flip"
    )

    actions = game.get_legal_actions()
    stack = game.stack.items()
    priority = game.priority.snapshot()
    events = tuple(game.log.events)
    assert activate not in [action.command for action in actions]
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(activate, actor=player.player_id)

    assert (player.cents, item.counters, item.is_tapped) == (
        cents,
        {"charge": counters},
        tapped,
    )
    assert game.stack.items() == stack
    assert game.priority.snapshot() == priority
    assert tuple(game.log.events) == events
    assert game.get_legal_actions() == actions
    game.assert_card_conservation()

    player.cents = 4
    item.counters["charge"] = 2
    item.untap()
    step(game, activate)
    entry = game.stack.top()
    assert (player.cents, item.counters, item.is_tapped) == (0, {"charge": 0}, True)
    step(game, PassPriority())
    step(game, no_command(opponent.items[0], entry))
    cancelled = [
        event.stack_id
        for event in resolve(game)
        if isinstance(event, StackItemCancelled)
    ]
    assert cancelled == [entry.stack_id]
    assert (player.cents, item.counters, item.is_tapped) == (0, {"charge": 0}, True)
    game.assert_card_conservation()


def _choose_payment_item(game, item, kind):
    decision = game.pending_decision
    assert decision.kind is kind
    target = next(
        option for option in decision.candidates if option.card_ref == item.card_ref
    )
    return step(game, ChooseTarget(decision.decision_id, target))


def test_item_payment_commits_exact_distinct_cards_and_survives_cancellation(paid_card):
    game, player, opponent = setup(
        cards=(PAID_FIXTURE, NO), extra_items=(NO, CardId("DECOY"), YUM_HEART)
    )
    source, other, gift, eternal = player.items
    gift.tap()
    gift.counters["charge"] = 2
    choose_attack(game, AttackMonster(0))
    place_die(game)
    target = RollTarget(game.pending_rolls()[0].stack_id)
    activate = ActivateItem(
        source.card_ref.instance_id, target, ability_id="item_payment"
    )
    stack = game.stack.items()
    priority = game.priority.snapshot()
    player.cents = 3
    assert activate not in [action.command for action in game.get_legal_actions()]
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(activate, actor=player.player_id)
    assert player.cents == 3 and player.items == [source, other, gift, eternal]
    assert not game.zones.treasure_discard.cards

    player.cents = 4
    step(game, activate)
    first = game.pending_decision
    assert game.get_legal_actions(actor=opponent.player_id) == []
    assert first.kind is DecisionKind.DESTROY_PAYMENT_ITEM
    assert {option.card_ref for option in first.candidates} == {
        source.card_ref,
        other.card_ref,
        gift.card_ref,
    }
    from foursouls.cards.names import pretty_name

    labels = [
        action.target_label
        for action in game.observe(player.player_id).actions
        if isinstance(action.command, ChooseTarget)
    ]
    names = {pretty_name(option.card_ref.card_id) for option in first.candidates}
    assert len(labels) == 3
    assert all(label.split(" (")[0] in names for label in labels)
    assert all(f"({player.player_id}" in label for label in labels)
    assert not any(
        str(option.card_ref.instance_id) in label
        for option in first.candidates
        for label in labels
    )
    source_target = next(
        option for option in first.candidates if option.card_ref == source.card_ref
    )
    with pytest.raises(ValueError, match="authorized"):
        game.step(
            ChooseTarget(first.decision_id, source_target), actor=opponent.player_id
        )

    _choose_payment_item(game, source, DecisionKind.DESTROY_PAYMENT_ITEM)
    decision = game.pending_decision
    other_target = next(
        option for option in decision.candidates if option.card_ref == other.card_ref
    )
    for invalid in (
        ChooseTarget(first.decision_id, other_target),
        ChooseTarget(decision.decision_id, source_target),
        ChooseTarget(decision.decision_id, replace(other_target, zone_entry_id=None)),
    ):
        before = tuple(game.log.events)
        with pytest.raises(ValueError, match="decision"):
            game.step(invalid, actor=player.player_id)
        assert tuple(game.log.events) == before
    step(game, DeclineDecision(decision.decision_id))
    assert game.pending_decision is None
    assert game.stack.items() == stack
    assert game.priority.snapshot() == priority
    assert player.cents == 4 and player.items == [source, other, gift, eternal]
    game.assert_card_conservation()

    step(game, activate)
    _choose_payment_item(game, source, DecisionKind.DESTROY_PAYMENT_ITEM)
    _choose_payment_item(game, other, DecisionKind.DESTROY_PAYMENT_ITEM)
    _choose_payment_item(game, gift, DecisionKind.GIVE_PAYMENT_ITEM)
    decision = game.pending_decision
    assert decision.kind is DecisionKind.ITEM_PAYMENT_RECIPIENT
    assert decision.candidates == (PlayerTarget(opponent.player_id),)
    assert player.cents == 4 and player.items == [source, other, gift, eternal]
    assert game.stack.items() == stack
    assert not game.zones.treasure_discard.cards

    events = step(
        game, ChooseTarget(decision.decision_id, PlayerTarget(opponent.player_id))
    )
    entry = game.stack.top()
    assert entry.controller_id == player.player_id
    assert entry.context.source.card_ref == source.card_ref
    assert player.cents == 0 and player.items == [eternal]
    assert game.zones.treasure_discard.cards == [source.card_ref, other.card_ref]
    assert opponent.items[-1] is gift
    assert gift.is_tapped and gift.counters == {"charge": 2}
    assert [
        event.card_ref for event in events if isinstance(event, DestructionCommitted)
    ] == [
        source.card_ref,
        other.card_ref,
    ]
    rebound = game.zone_identities.active_source(gift.card_ref, zone="item")
    assert rebound is not None
    assert [event for event in events if isinstance(event, ItemGiven)] == [
        ItemGiven(
            gift.card_ref, player.player_id, opponent.player_id, rebound.zone_entry_id
        )
    ]
    step(game, PassPriority())
    step(game, no_command(opponent.items[0], entry))
    assert any(isinstance(event, StackItemCancelled) for event in resolve(game))
    assert player.cents == 0 and player.items == [eternal]
    assert opponent.items[-1] is gift
    game.assert_card_conservation()


def test_destruction_payment_cannot_bypass_an_applicable_replacement(paid_card):
    game, player, _ = setup(
        cards=(PAID_FIXTURE, NO), extra_items=(NO, NO), monster=CURSED_PSY_HORF
    )
    original = game.event_dispatcher.subscriptions_for(ItemActivated)[0].ability
    definition = AbilityDefinition.model_validate(
        {
            "ability_id": "prevent_destruction",
            "kind": "replacement",
            "trigger": {"type": "event", "event_type": CardWouldBeDestroyed.__name__},
            "effects": [{"type": "prevent_event"}],
        }
    )
    game.event_dispatcher.subscribe(
        CardWouldBeDestroyed,
        replace(original, instance_id="prevent_destruction", definition=definition),
    )
    items = tuple(player.items)
    choose_attack(game, AttackMonster(0))
    place_die(game)
    target = RollTarget(game.pending_rolls()[0].stack_id)
    activate = ActivateItem(
        items[0].card_ref.instance_id, target, ability_id="item_payment"
    )
    events = tuple(game.log.events)
    stack = game.stack.items()

    assert activate not in [action.command for action in game.get_legal_actions()]
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(activate, actor=player.player_id)
    assert player.cents == 20 and tuple(player.items) == items
    assert game.stack.items() == stack
    assert tuple(game.log.events) == events
    assert not any(isinstance(event, CardWouldBeDestroyed) for event in events)
    game.assert_card_conservation()


def test_destruction_payment_checks_replacement_on_the_exact_copy(paid_card):
    game, player, _ = setup(cards=(PAID_FIXTURE, NO), extra_items=(NO, NO))
    item, protected, unprotected = player.items
    source = game.zone_identities.active_source(protected.card_ref, zone="item")
    assert source is not None
    definition = AbilityDefinition.model_validate(
        {
            "ability_id": "protect_this_item",
            "kind": "replacement",
            "trigger": {"type": "event", "event_type": CardWouldBeDestroyed.__name__},
            "conditions": [{"type": "event_target_is_ability_source"}],
            "effects": [{"type": "prevent_event"}],
        }
    )
    replacement = AbilityInstance(
        "protect_this_item", definition, source, player.player_id
    )
    game.event_dispatcher.subscribe(CardWouldBeDestroyed, replacement)
    choose_attack(game, AttackMonster(0))
    place_die(game)
    target = RollTarget(game.pending_rolls()[0].stack_id)
    step(
        game, ActivateItem(item.card_ref.instance_id, target, ability_id="item_payment")
    )
    decision = game.pending_decision
    assert {choice.card_ref for choice in decision.candidates} == {
        item.card_ref,
        unprotected.card_ref,
    }
    _choose_payment_item(game, unprotected, DecisionKind.DESTROY_PAYMENT_ITEM)
    _choose_payment_item(game, item, DecisionKind.DESTROY_PAYMENT_ITEM)
    assert [choice.card_ref for choice in game.pending_decision.candidates] == [
        protected.card_ref
    ]
    step(game, DeclineDecision(game.pending_decision.decision_id))
    assert player.items == [item, protected, unprotected]
    assert player.cents == 20 and replacement.uses == 0
    game.assert_card_conservation()


def test_large_payment_offers_one_choice_per_item_and_preserves_chosen_order(paid_card):
    def run():
        game, player, _ = setup(cards=(PAID_FIXTURE, NO), extra_items=(NO,) * 11)
        items = tuple(player.items)
        choose_attack(game, AttackMonster(0))
        place_die(game)
        target = RollTarget(game.pending_rolls()[0].stack_id)
        activate = ActivateItem(
            items[0].card_ref.instance_id, target, ability_id="bulk_payment"
        )
        actions = game.get_legal_actions()
        assert sum(action.command == activate for action in actions) == 1
        assert any(isinstance(action.command, PassPriority) for action in actions)
        step(game, activate)
        trace = []
        for remaining, item in zip(range(12, 0, -1), reversed(items), strict=True):
            assert len(game.get_legal_actions()) == remaining + 1
            assert tuple(player.items) == items
            snapshot = _summary(game)
            assert [
                choice["card_ref"]["instance_id"]
                for choice in snapshot["item_payment"]["destroy"]
            ] == [
                selected.card_ref.instance_id
                for selected in reversed(items[remaining:])
            ]
            events = _choose_payment_item(game, item, DecisionKind.DESTROY_PAYMENT_ITEM)
            trace.append((_digest(snapshot), events))
        assert game.pending_decision is None
        assert not player.items
        assert game.zones.treasure_discard.cards == [
            item.card_ref for item in reversed(items)
        ]
        step(game, PassPriority())
        game.assert_card_conservation()
        return trace, _digest(_summary(game))

    assert run() == run()


@pytest.mark.parametrize("seed", [0, 1, 9])
def test_noncombat_cancellation_replays_through_public_commands(paid_card, seed):
    def run():
        game, player, other = setup(
            cards=(PAID_FIXTURE, NO),
            seed=seed,
            loot=(BLANK_RUNE, DICE_SHARD, BUTTER_BEAN, BUTTER_BEAN, DIME, DIME),
        )
        # Arrange the loot with conservation enabled for a common script across seeds.
        for card in tuple(other.hand):
            if card.card_id != DIME:
                player.hand.append(card)
                other.hand.remove(card)
        rune = next(card for card in player.hand if card.card_id == BLANK_RUNE)
        shard = next(card for card in player.hand if card.card_id == DICE_SHARD)
        bean, second_bean = (
            card for card in player.hand if card.card_id == BUTTER_BEAN
        )
        game.state.turn_flags.loot_plays_allowed = 4
        transcript = []

        def submit(command):
            transcript.append((game.acting_seat, command, step(game, command)))

        def passes():
            submit(PassPriority())
            submit(PassPriority())

        submit(PlayLoot(rune))
        passes()
        (roll,) = game.pending_rolls()
        roll_target = RollTarget(roll.stack_id)
        assert (
            PlayLoot(bean, StackItemTarget(roll.stack_id)) not in game.legal_commands()
        )
        submit(
            ActivateItem(
                player.items[0].card_ref.instance_id, roll_target, ability_id="flip"
            )
        )
        paid_entry = game.stack.top()
        submit(PassPriority())
        assert (
            ActivateItem(
                other.items[0].card_ref.instance_id,
                StackItemTarget(roll.stack_id),
                ability_id="cancel",
            )
            not in game.legal_commands()
        )
        submit(no_command(other.items[0], paid_entry))
        passes()

        submit(PlayLoot(shard, roll_target))
        shard_entry = game.stack.top()
        target = StackItemTarget(shard_entry.stack_id)
        submit(PlayLoot(bean, target))
        stale_entry = game.stack.top()
        submit(PlayLoot(second_bean, target))
        passes()
        passes()
        assert game.pending_rolls() == (roll,)
        passes()

        events = [
            event for _, _, command_events in transcript for event in command_events
        ]
        assert [e.stack_id for e in events if isinstance(e, StackItemCancelled)] == [
            paid_entry.stack_id,
            shard_entry.stack_id,
        ]
        assert [e.stack_id for e in events if isinstance(e, EffectFizzled)] == [
            stale_entry.stack_id
        ]
        assert [e.value for e in events if isinstance(e, RollFinalized)] == [roll.value]
        assert not game.pending_rolls() and not game.execution_frames()
        if roll.value in (2, 5):
            assert game.zones.loot_discard.cards == [rune]
            assert {
                e.card_ref
                for e in events
                if isinstance(e, CardDrawn) and e.source == "loot_rune"
            } == {shard, second_bean, bean}
        else:
            assert game.zones.loot_discard.cards == [shard, second_bean, bean, rune]
        game.assert_card_conservation()
        return transcript, player.cents, other.cents

    assert run() == run()


def test_cursed_psy_horf_observes_each_committed_paid_activation(paid_card):
    game, active, roller_responder = setup(
        cards=(None, PAID_FIXTURE), monster=CURSED_PSY_HORF
    )
    roller_responder.max_hp = roller_responder.hp = 5
    item = roller_responder.items[0]
    choose_attack(game, AttackMonster(0))
    place_die(game)
    (roll,) = game.pending_rolls()
    step(game, PassPriority())

    activation = ActivateItem(
        item.card_ref.instance_id, RollTarget(roll.stack_id), ability_id="flip"
    )
    roller_responder.cents = 3
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(activation, actor=roller_responder.player_id)
    assert len(game.stack.items()) == 1

    roller_responder.cents = 8
    occurrences = []
    for _ in range(2):
        if game.acting_seat == active.player_id:
            step(game, PassPriority())
        events = step(game, activation)
        (event,) = [e for e in events if isinstance(e, ItemActivated)]
        trigger = game.stack.top()
        assert trigger.context.triggering_event is event
        assert trigger.controller_id == active.player_id
        assert trigger.context.triggering_player_id == roller_responder.player_id
        occurrences.append(trigger.stack_id)

    assert occurrences[0] != occurrences[1]
    assert roller_responder.cents == 0
    latest_activation = game.stack.items()[-2]
    bean = active.hand[0]
    events = step(game, PlayLoot(bean, StackItemTarget(latest_activation.stack_id)))
    assert not any(isinstance(event, ItemActivated) for event in events)
    assert [e.stack_id for e in resolve(game) if isinstance(e, StackItemCancelled)] == [
        latest_activation.stack_id
    ]
    resolve(game)
    resolve(game)
    assert roller_responder.hp == 4
    resolve(game)
    resolve(game)
    assert roller_responder.hp == 3
    assert active.hp == 2


def test_cursed_psy_horf_ignores_turn_recharge():
    game, _, next_player = setup(cards=(None, YUM_HEART), monster=CURSED_PSY_HORF)
    item = next_player.items[0]
    item.tap()

    events = complete_turn(game).events
    assert not item.is_tapped
    assert not any(isinstance(event, ItemActivated) for event in events)
    resolve(game)
    assert next_player.hp == 2 and game.stack.empty()
