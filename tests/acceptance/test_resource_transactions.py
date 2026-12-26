import pytest

from foursouls.cards.loot import LOOT_COIN
from foursouls.cli.app import build_demo_game
from foursouls.engine.events import CoinsGained
from foursouls.model.abilities import AbilityDefinition
from foursouls.model.commands import ChooseTarget, PassPriority, PlayLoot
from foursouls.model.phase import Phase
from foursouls.rulesets.common.combat import unregister_monster_abilities
from tests.roll_support import choose_purchase


@pytest.mark.parametrize("delta", [0, 2])
def test_coin_loot_emits_committed_gain_once(delta):
    game = build_demo_game(seed=42)
    while game.state.phase != Phase.ACTION or not game.stack.empty():
        game.step(PassPriority())
    player = game.state.get_player(game.state.active_player_id)
    card = next(card for card in player.hand if card.card_id == LOOT_COIN)
    if delta:
        slot = next(iter(game.zones.monster_slots.filled_indices()))
        monster = game.zones.monster_slots.get(slot)
        unregister_monster_abilities(game, monster)
        monster.abilities = (
            AbilityDefinition.model_validate(
                {
                    "ability_id": "coin_modifier",
                    "kind": "replacement",
                    "trigger": {"type": "event", "event_type": "CoinsWouldBeGained"},
                    "effects": [{"type": "modify_event_amount", "delta": delta}],
                }
            ),
        )
        game.sync_monster_abilities()
    before = player.cents
    assert not any(isinstance(e, CoinsGained) for e in game.step(PlayLoot(card)).events)
    events = []
    while not game.stack.empty():
        events.extend(game.step(PassPriority()).events)
    (gain,) = [event for event in events if isinstance(event, CoinsGained)]
    assert gain.player_id == player.player_id
    assert gain.cents == player.cents - before == 1 + delta


@pytest.mark.parametrize(
    ("first", "expected"), [("reduce_to_zero", 0), ("increase", 2)]
)
@pytest.mark.parametrize("roll_branch", [False, True])
def test_coin_recipient_orders_competing_replacements(first, expected, roll_branch):
    from foursouls.engine.dice import RollBranches
    from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
    from foursouls.rulesets.common.effects import GainCentsEffect

    game = build_demo_game(seed=42)
    while game.state.phase != Phase.ACTION or not game.stack.empty():
        game.step(PassPriority())
    player = game.state.get_player(game.state.active_player_id)
    card = next(card for card in player.hand if card.card_id == LOOT_COIN)
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = tuple(
        AbilityDefinition.model_validate(
            {
                "ability_id": ability_id,
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "CoinsWouldBeGained"},
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        for ability_id, delta in (("reduce_to_zero", -1), ("increase", 2))
    )
    game.sync_monster_abilities()
    before = player.cents
    if roll_branch:
        gain = GainCentsEffect(player.player_id, 1, game.log, game)
        game.push_to_stack(
            controller_id=player.player_id,
            metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
            context=game.capture_activation(
                game.zone_identities.active_source(
                    monster.card_ref, zone="monster_slot"
                ),
                controller=player.player_id,
                target=game.monster_target(slot),
            ),
            effect=RollBranches((), dict.fromkeys(range(1, 7), gain)),
        )
    else:
        game.step(PlayLoot(card))
    while game.pending_decision is None:
        assert not game.stack.empty()
        game.step(PassPriority())
    decision = game.pending_decision
    assert decision.owner_id == player.player_id
    target = next(
        candidate
        for candidate in decision.candidates
        if candidate.ability_instance_id.endswith(f":{first}")
    )
    choice = ChooseTarget(decision.decision_id, target)
    other = next(seat for seat in game.state.turn_order if seat != player.player_id)
    assert player.cents == before
    assert choice in game.legal_commands(actor=player.player_id)
    with pytest.raises(ValueError):
        game.step(choice, actor=other)
    result = game.step(choice, actor=player.player_id)
    assert game.pending_decision is None
    assert player.cents == before + expected
    assert [
        event.cents for event in result.events if isinstance(event, CoinsGained)
    ] == ([expected] if expected else [])
    assert (card in game.zones.loot_discard.cards) is not roll_branch
    game.assert_card_conservation()


def test_coin_loss_reports_only_available_cents():
    from foursouls.engine.events import CoinsLost
    from foursouls.rulesets.common.resources import lose_cents

    game = build_demo_game(seed=42)
    player = game.state.get_player(game.state.active_player_id)
    player.cents = 2
    assert lose_cents(game, player.player_id, 5, "fixture") == 2
    assert player.cents == 0
    assert lose_cents(game, player.player_id, 5, "fixture") == 0
    (loss,) = [event for event in game.log.events if isinstance(event, CoinsLost)]
    assert loss.amount == 2


@pytest.mark.parametrize("competing", [False, True])
@pytest.mark.parametrize("printed", [False, True])
def test_replaced_draw_leaves_top_card_available(competing, printed):
    from foursouls.engine.events import CardDrawn
    from foursouls.engine.printed_sequence import PreparedInstruction, PrintedSequence
    from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
    from foursouls.rulesets.common.effects import DrawLoot1Effect, GainCentsEffect

    game = build_demo_game(seed=42)
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "prevent_loot",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "CardsWouldBeDrawn"},
                "effects": [{"type": "prevent_event"}],
            }
        ),
    )
    if competing:
        monster.abilities += (
            AbilityDefinition.model_validate(
                {
                    "ability_id": "extra_loot",
                    "kind": "replacement",
                    "trigger": {"type": "event", "event_type": "CardsWouldBeDrawn"},
                    "effects": [{"type": "modify_event_amount", "delta": 1}],
                }
            ),
        )
    if competing and printed:
        monster.abilities += tuple(
            AbilityDefinition.model_validate(
                {
                    "ability_id": ability_id,
                    "kind": "replacement",
                    "trigger": {"type": "event", "event_type": "CoinsWouldBeGained"},
                    "effects": [{"type": "modify_event_amount", "delta": delta}],
                }
            )
            for ability_id, delta in (("coin_reduce", -1), ("coin_add", 2))
        )
    game.sync_monster_abilities()
    before = tuple(game.zones.loot_deck.cards)
    player_id = game.state.active_player_id
    coin_recipient = next(seat for seat in game.state.turn_order if seat != player_id)
    player = game.state.get_player(coin_recipient)
    cents_before = player.cents
    draw = DrawLoot1Effect(
        player_id, game.zones.draw_source("loot", game.rng), game.log, game
    )
    effect = (
        PrintedSequence(
            (
                PreparedInstruction("draw", draw),
                PreparedInstruction(
                    "gain", GainCentsEffect(coin_recipient, 1, game.log, game)
                ),
            )
        )
        if printed
        else draw
    )
    item = game.push_to_stack(
        controller_id=player_id,
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
        context=game.capture_activation(
            game.zone_identities.active_source(monster.card_ref, zone="monster_slot"),
            controller=player_id,
            target=game.monster_target(slot),
        ),
        effect=effect,
    )
    events = []
    while not game.stack.empty():
        events.extend(game.step(PassPriority()).events)
    if competing:
        decision = game.pending_decision
        assert decision is not None
        assert decision.owner_id == game.state.active_player_id
        assert tuple(game.zones.loot_deck.cards) == before
        assert player.cents == cents_before
        prevention = next(
            target
            for target in decision.candidates
            if target.ability_instance_id.endswith(":prevent_loot")
        )
        events.extend(
            game.step(
                ChooseTarget(decision.decision_id, prevention), actor=decision.owner_id
            ).events
        )
        if printed:
            coin_decision = game.pending_decision
            assert coin_decision is not None
            assert coin_decision.decision_id != decision.decision_id
            assert coin_decision.owner_id == coin_recipient
            assert coin_decision.stack_id == decision.stack_id == item.stack_id
            assert game.execution_frames()[0].cursor == 1
            assert player.cents == cents_before
            add = next(
                target
                for target in coin_decision.candidates
                if target.ability_instance_id.endswith(":coin_add")
            )
            events.extend(
                game.step(
                    ChooseTarget(coin_decision.decision_id, add), actor=coin_recipient
                ).events
            )
        assert game.pending_decision is None
    assert tuple(game.zones.loot_deck.cards) == before
    assert not any(isinstance(event, CardDrawn) for event in events)
    expected_cents = int(printed) + int(printed and competing)
    assert player.cents == cents_before + expected_cents
    assert [event.cents for event in events if isinstance(event, CoinsGained)] == (
        [expected_cents] if printed else []
    )
    game.assert_card_conservation()


@pytest.mark.parametrize("competing", [False, True])
def test_prevented_shop_acquisition_replacements_preserve_card_and_payment(competing):
    from foursouls.engine.events import CoinsSpent, ShopBought
    from foursouls.model.commands import BuyShop

    game = build_demo_game(seed=42)
    while game.state.phase != Phase.ACTION or not game.stack.empty():
        game.step(PassPriority())
    player = game.state.get_player(game.state.active_player_id)
    player.cents = 15
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "prevent_purchase",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "TreasureWouldBeAcquired"},
                "effects": [{"type": "prevent_event"}],
            }
        ),
    )
    if competing:
        monster.abilities += (
            AbilityDefinition.model_validate(
                {
                    "ability_id": "extra_purchase",
                    "kind": "replacement",
                    "trigger": {
                        "type": "event",
                        "event_type": "TreasureWouldBeAcquired",
                    },
                    "effects": [{"type": "modify_event_amount", "delta": 1}],
                }
            ),
        )
    game.sync_monster_abilities()
    shop_slot = next(iter(game.zones.shop_slots.filled_indices()))
    card = game.zones.shop_slots.get(shop_slot)
    events = choose_purchase(game, BuyShop(shop_slot)).events
    if competing:
        decision = game.pending_decision
        assert decision is not None and decision.stack_id is None
        assert game.stack.empty()
        assert player.cents == 15
        assert game.zones.shop_slots.get(shop_slot) == card
        events += game.step(
            _replacement_choice(decision, "prevent_purchase"), actor=player.player_id
        ).events
        assert game.pending_decision is None
    assert player.cents == 15
    assert game.zones.shop_slots.get(shop_slot) == card
    assert not any(isinstance(event, (CoinsSpent, ShopBought)) for event in events)
    game.assert_card_conservation()


def _replacement_choice(decision, ability_id):
    return ChooseTarget(
        decision.decision_id,
        next(
            target
            for target in decision.candidates
            if target.ability_instance_id.endswith(f":{ability_id}")
        ),
    )


@pytest.mark.parametrize(("first", "drawn"), [("reduce", 0), ("add", 2)])
def test_start_loot_replacements_pause_the_phase_without_using_stack(first, drawn):
    from foursouls.engine.events import CardDrawn, StackItemPushed

    game = build_demo_game(seed=42)
    owner, other = game.state.turn_order
    player = game.state.get_player(owner)
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = tuple(
        AbilityDefinition.model_validate(
            {
                "ability_id": name,
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "CardsWouldBeDrawn"},
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        for name, delta in (("reduce", -1), ("add", 2))
    )
    game.sync_monster_abilities()
    before = len(player.hand)
    events = ()
    for _ in range(10):
        events += game.step(PassPriority()).events
        if game.pending_decision is not None:
            break
    decision = game.pending_decision
    assert decision is not None and decision.owner_id == owner
    assert decision.stack_id is None and game.stack.empty()
    assert game.state.phase is Phase.START and len(player.hand) == before
    choice = _replacement_choice(decision, first)
    assert choice in game.legal_commands(actor=owner)
    with pytest.raises(ValueError):
        game.step(choice, actor=other)
    events += game.step(choice, actor=owner).events
    assert game.pending_decision is None and game.state.phase is Phase.START
    assert game.stack.empty()
    assert len(player.hand) == before + drawn
    assert sum(isinstance(event, CardDrawn) for event in events) == drawn
    assert not any(isinstance(event, StackItemPushed) for event in events)
    game.assert_card_conservation()


def test_prevention_grant_replacements_belong_to_off_turn_beneficiary():
    from foursouls.engine.events import PreventionGranted
    from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
    from foursouls.rulesets.common.effects import PreventDamageEffect

    game = build_demo_game(seed=42)
    controller, beneficiary = game.state.turn_order
    slot = next(iter(game.zones.monster_slots.filled_indices()))
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = tuple(
        AbilityDefinition.model_validate(
            {
                "ability_id": name,
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "PreventionWouldBeGranted"},
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        for name, delta in (("reduce", -1), ("add", 2))
    )
    game.sync_monster_abilities()
    player = game.state.get_player(beneficiary)
    item = game.push_to_stack(
        controller_id=controller,
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
        effect=PreventDamageEffect(beneficiary, 1, game, entire_instance=True),
    )
    while not game.stack.empty():
        game.step(PassPriority())
    decision = game.pending_decision
    assert decision is not None and decision.owner_id == beneficiary
    assert decision.stack_id == item.stack_id and player.prevent_damage_instances == 0
    events = game.step(_replacement_choice(decision, "add"), actor=beneficiary).events
    (grant,) = [event for event in events if isinstance(event, PreventionGranted)]
    assert grant.amount == player.prevent_damage_instances == 2
    assert game.pending_decision is None
