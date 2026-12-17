import pytest

from foursouls.cards.monsters import (
    CARRION_QUEEN,
    CURSED_PSY_HORF,
    FLY,
    get_monster_def,
    make_monster_in_play,
)
from foursouls.cli.app import build_demo_game
from foursouls.engine.events import (
    DamageWouldBeDealt,
    ItemActivated,
    MonsterDied,
)
from foursouls.engine.replacement import ReplacementPipeline
from foursouls.model.abilities import (
    AbilityDefinition,
    AbilityInstance,
)
from foursouls.model.commands import ChooseTarget, PassPriority
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import (
    MonsterTarget,
    PlayerTarget,
    ReplacementOrderTarget,
    SoulTarget,
)
from foursouls.rulesets.common.effects import DealDamageEffect
from tests.roll_support import pass_cycle, reach_action


def _register_monster_ability(game, card_ref, definition, slot=0):
    monster = make_monster_in_play(card_ref)
    game.zones.monster_slots.set(slot, monster)
    source = game.zone_identities.enter(
        card_ref,
        zone="monster_slot",
        target=MonsterTarget(slot),
    )
    ability = AbilityInstance(
        instance_id=f"{card_ref.instance_id}:{definition.ability_id}",
        definition=definition,
        source=source,
        controller_id=game.state.active_player_id,
    )
    event_type = {
        "ItemActivated": ItemActivated,
        "MonsterDied": MonsterDied,
        "DamageWouldBeDealt": DamageWouldBeDealt,
    }[definition.trigger.event_type]
    game.event_dispatcher.subscribe(event_type, ability)
    return monster, ability


def test_cursed_psy_horf_trigger_is_queued_then_put_on_stack():
    game = build_demo_game(["A", "B"], seed=42)
    card_ref = CardRef(InstanceId("psy-horf"), CURSED_PSY_HORF)
    definition = get_monster_def(CURSED_PSY_HORF).abilities[0]
    _, ability = _register_monster_ability(game, card_ref, definition)
    target_player = game.state.get_player(PlayerId("B"))
    hp_before = target_player.hp
    stack_before = len(game.stack)

    contexts = game.emit(ItemActivated(player_id=PlayerId("B"), source="item:test"))

    assert len(contexts) == 1
    assert len(game.ability_engine.trigger_queue) == 1
    assert target_player.hp == hp_before

    pending = game.ability_engine.resolve_next(game)
    assert pending is not None
    assert pending.ability is ability
    assert len(game.stack) == stack_before + 1
    assert target_player.hp == hp_before

    item = game.stack.pop()
    assert item.effect.validate(game.state)
    item.effect.apply(game.state)
    assert target_player.hp == hp_before
    game.stack.pop().effect.apply(game.state)
    assert target_player.hp == hp_before - 1


def test_two_pre_stack_selectors_have_independent_owners():
    game = build_demo_game(["A", "B"], seed=42)
    soul = CardRef(InstanceId("soul"), CARRION_QUEEN)
    game.state.get_player(PlayerId("B")).souls.append(soul)
    definition = AbilityDefinition.model_validate(
        {
            "ability_id": "fixture_destroy_soul",
            "kind": "triggered",
            "trigger": {"type": "event", "event_type": "MonsterDied"},
            "targets": [
                {"type": "chosen_player"},
                {"type": "chosen_soul", "player_target_index": 0},
            ],
            "effects": [{"type": "destroy_soul"}],
        }
    )
    card_ref = CardRef(InstanceId("delegated-choice"), FLY)
    _, ability = _register_monster_ability(game, card_ref, definition)
    event = MonsterDied(
        attacker_id=PlayerId("A"),
        slot_index=0,
        card_ref=card_ref,
        monster_name="delegated pre-stack fixture",
        had_soul=False,
    )

    game.emit(event)
    assert not game.activate_next_trigger()
    first = game.pending_decision
    assert first.owner_id == PlayerId("A")

    response = ChooseTarget(first.decision_id, PlayerTarget(PlayerId("B")))
    game.step(response, actor=PlayerId("A"))
    second = game.pending_decision
    assert second.owner_id == PlayerId("B")
    assert second.decision_id == first.decision_id + 1
    assert second.candidates == (SoulTarget(PlayerId("B"), soul, "soul:soul:1"),)

    with pytest.raises(ValueError, match="authorized acting seat"):
        game.step(
            ChooseTarget(second.decision_id, second.candidates[0]), actor=PlayerId("A")
        )
    with pytest.raises(ValueError, match="decision is no longer pending"):
        game.step(response, actor=PlayerId("B"))

    game.step(
        ChooseTarget(second.decision_id, second.candidates[0]), actor=PlayerId("B")
    )
    assert game.pending_decision is None
    assert game.stack.top().context.decision_results[0].owner_id == PlayerId("A")
    assert game.stack.top().context.decision_results[1].owner_id == PlayerId("B")
    for _ in game.state.turn_order:
        game.step(PassPriority())
    assert soul not in game.state.get_player(PlayerId("B")).souls
    assert ability.uses == 1


def test_carrion_queen_prevents_only_matching_roll_damage_to_itself():
    game = build_demo_game(["A", "B"], seed=42)
    card_ref = CardRef(InstanceId("queen"), CARRION_QUEEN)
    definition = AbilityDefinition.model_validate(
        {
            "ability_id": "queen_prevention",
            "kind": "replacement",
            "trigger": {
                "type": "event",
                "event_type": "DamageWouldBeDealt",
            },
            "conditions": [
                {"type": "source_in_zone", "zone": "monster_slot"},
                {"type": "event_target_is_ability_source"},
                {"type": "roll_in", "values": [4, 5]},
            ],
            "effects": [{"type": "prevent_event"}],
        }
    )
    _, ability = _register_monster_ability(game, card_ref, definition)
    pipeline = ReplacementPipeline()

    prevented = pipeline.apply_damage(
        DamageWouldBeDealt(
            source_player_id=PlayerId("A"),
            source_monster_slot=None,
            target_player_id=None,
            target_monster_slot=0,
            amount=1,
            reason="combat_hit",
            roll=4,
            target_card_ref=card_ref,
        ),
        game,
    )
    assert prevented.prevented
    assert prevented.amount == 0
    assert prevented.applied_ability_ids == (ability.instance_id,)

    wrong_roll = pipeline.apply_damage(
        DamageWouldBeDealt(
            source_player_id=PlayerId("A"),
            source_monster_slot=None,
            target_player_id=None,
            target_monster_slot=0,
            amount=1,
            reason="combat_hit",
            roll=6,
            target_card_ref=card_ref,
        ),
        game,
    )
    assert not wrong_roll.prevented
    assert wrong_roll.amount == 1

    other_target = pipeline.apply_damage(
        DamageWouldBeDealt(
            source_player_id=PlayerId("A"),
            source_monster_slot=None,
            target_player_id=None,
            target_monster_slot=1,
            amount=1,
            reason="combat_hit",
            roll=4,
            target_card_ref=CardRef(InstanceId("fly"), FLY),
        ),
        game,
    )
    assert not other_target.prevented
    assert other_target.amount == 1


def test_damage_replacements_stop_when_the_modified_event_reaches_zero():
    game = build_demo_game(["A", "B"], seed=42)
    zones = game.zones
    assert zones is not None
    zones.monster_slots.expand()
    abilities = []
    for slot, delta in enumerate((1, -2, 4)):
        definition = AbilityDefinition.model_validate(
            {
                "ability_id": f"adjust_{slot}",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "DamageWouldBeDealt"},
                "conditions": [{"type": "positive_damage"}],
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        _, ability = _register_monster_ability(
            game, CardRef(InstanceId(f"replacement-{slot}"), FLY), definition, slot
        )
        abilities.append(ability)
    event = DamageWouldBeDealt(
        source_player_id=PlayerId("A"),
        source_monster_slot=None,
        target_player_id=PlayerId("B"),
        target_monster_slot=None,
        amount=1,
        reason="test_damage",
    )
    result = game.replacements.apply_damage(event, game)
    assert result.amount == 0
    assert result.applied_ability_ids == tuple(a.instance_id for a in abilities[:2])
    assert [ability.uses for ability in abilities] == [1, 1, 0]


@pytest.mark.parametrize(
    ("shield", "first", "damage", "uses", "shield_after"),
    [
        (0, 0, 1, [1, 1], 0),
        (0, 1, 0, [0, 1], 0),
        (1, 1, 0, [0, 1], 1),
        (1, 2, 0, [0, 0], 0),
    ],
)
def test_affected_player_orders_damage_replacements(
    shield, first, damage, uses, shield_after
):
    a, b = PlayerId("A"), PlayerId("B")
    game = build_demo_game([a, b], seed=42)
    reach_action(game)
    abilities = []
    for slot, delta in enumerate((1, -1)):
        definition = AbilityDefinition.model_validate(
            {
                "ability_id": f"order_{slot}",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "DamageWouldBeDealt"},
                "conditions": [{"type": "positive_damage"}],
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        _, ability = _register_monster_ability(
            game, CardRef(InstanceId(f"order-{slot}"), FLY), definition, slot
        )
        abilities.append(ability)
    target = game.state.get_player(b)
    target.prevent_damage_instances = shield
    hp = target.hp
    game.push_to_stack(
        controller_id=a,
        metadata=StackMetadata(StackKind.ABILITY_DAMAGE, StackSourceKind.RULES),
        effect=DealDamageEffect(b, 1, game=game, controller_id=a),
    )
    pass_cycle(game)

    decision = game.pending_decision
    assert decision is not None and decision.owner_id == b
    selected = decision.candidates[first]
    assert isinstance(selected, ReplacementOrderTarget)
    choice = ChooseTarget(decision.decision_id, selected)
    assert choice in game.legal_commands(actor=b)
    labels = {
        action.command.target: action.target_label
        for action in game.observe(b).actions
        if isinstance(action.command, ChooseTarget)
    }
    expected = ["Fly: order 0", "Fly: order 1"] + (
        ["prevent next damage instance"] if shield else []
    )
    assert sorted(labels.values()) == sorted(expected)
    assert not any(a.instance_id in str(labels.values()) for a in abilities)
    assert target.hp == hp
    with pytest.raises(ValueError):
        game.step(choice, actor=a)
    assert game.pending_decision == decision

    game.step(choice, actor=b)
    assert game.pending_decision is None
    assert target.hp == hp - damage
    assert target.prevent_damage_instances == shield_after
    assert [ability.uses for ability in abilities] == uses
    with pytest.raises(ValueError):
        game.step(choice, actor=b)
