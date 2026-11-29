"""R23.1 public decision and immutable context acceptance."""
from dataclasses import FrozenInstanceError, asdict

import pytest

from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import CURSED_PSY_HORF, FLY
from foursouls.cards.treasures import MAMA_MEGA
from foursouls.engine.events import CharacterActivated, DecisionCompleted, ItemActivated
from foursouls.engine.rng import RNG
from foursouls.rulesets.common.setup import setup_game
from foursouls.engine.target_resolver import TargetResolutionError, TargetResolver
from foursouls.model.abilities import AbilityDefinition, AbilityInstance, ChosenSoulSelector
from foursouls.model.commands import ActivateCharacterAbility, ActivateItem, ChooseTarget, DeclineDecision, PassPriority
from foursouls.model.decisions import BindingStage, DecisionOutcome
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.target import PlayerTarget, SoulTarget
from foursouls.rulesets.common.combat import place_monster_card, unregister_monster_abilities

A, B, C = map(PlayerId, ("A", "B", "C"))


def _ref(name, card_id):
    return CardRef(InstanceId(name), card_id)


def _round(game):
    for _ in game.state.turn_order:
        game.step(PassPriority(), actor=game.priority.current())


def _setup(monster_id=FLY):
    from foursouls.cards.characters import ISAAC
    a, b, c = (PlayerState(player_id=seat, hp=5, max_hp=5) for seat in (A, B, C))
    mama = _ref("mama", MAMA_MEGA)
    b.items.append(ItemInPlay(mama))
    b.character = ItemInPlay(_ref("isaac", ISAAC), eternal=True)
    source, other = _ref("source", monster_id), _ref("other", FLY)
    game = setup_game(
        GameState.from_players([a, b, c]),
        loot_cards=[_ref(f"loot-{i}", LOOT_COIN) for i in range(10)],
        treasure_cards=[], monster_cards=[source, other],
        rng=RNG(seed=4), check_conservation=True,
    )
    _round(game)
    slot = next(i for i in game.zones.monster_slots.filled_indices()
                if game.zones.monster_slots.get(i).card_ref == source)
    return game, mama, slot


def _install(game, slot, *, selectors, effect):
    """Attach a test-only definition to the existing physical monster."""
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (AbilityDefinition.model_validate({
        "ability_id": "decision_fixture",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "ItemActivated"},
        "targets": selectors,
        "effects": [effect],
    }),)
    game.sync_monster_abilities()
    return game.event_dispatcher.subscriptions_for(ItemActivated)[0].ability


def _activate_off_turn(game, mama):
    game.step(PassPriority(), actor=A)
    game.step(ActivateItem(mama.instance_id), actor=B)


def _snapshot(game):
    pending = game.ability_engine.trigger_queue.peek()
    return (
        game.pending_decision, pending.next_selector_index if pending else None,
        pending.ability.uses if pending else None, game.ability_engine._next_decision_id,
        tuple(game.log.events), game.rng._r.getstate(), game.stack.items(),
        game.priority.current(), frozenset(game.priority.passed),
        asdict(game.state),
    )


def test_item_activation_opens_authorized_public_choice_then_resolves():
    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "chosen_player"}],
                       effect={"type": "deal_damage", "amount": 1})
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    assert decision.decision_id == 1
    assert decision.stage is BindingStage.PRE_STACK
    assert decision.owner_id == A
    assert decision.candidates == tuple(map(PlayerTarget, (A, B, C)))
    assert decision.context.active_player_id == A
    assert decision.context.priority_holder_id == B
    assert decision.context.triggering_player_id == B
    assert decision.context.controller_id == A
    assert decision.context.source_controller_id is None
    assert game.stack.top().context.payer_id == B
    with pytest.raises(FrozenInstanceError):
        decision.context.controller_id = C
    with pytest.raises(FrozenInstanceError):
        decision.candidates += (PlayerTarget(A),)

    response = ChooseTarget(decision.decision_id, PlayerTarget(C))
    assert game.legal_commands(actor=B) == []
    assert game.get_legal_actions(actor=B) == []
    assert {a.command for a in game.get_legal_actions(actor=A)} == {
        ChooseTarget(1, target) for target in decision.candidates
    }
    assert all(a.decision is decision for a in game.get_legal_actions(actor=A))

    before = _snapshot(game)
    for command, actor in (
        (response, B), (response, None), (ChooseTarget(999, response.target), A),
        (ChooseTarget(1, PlayerTarget(PlayerId("unknown"))), A),
        (DeclineDecision(1), A), (PassPriority(), A),
    ):
        with pytest.raises(ValueError):
            game.step(command, actor=actor)
        assert _snapshot(game) == before

    # The original ability stays queued even after bookkeeping and source changes.
    ability.controller_id = C
    original_source = decision.context.source
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(slot)
    game.zones.monster_discard.add(monster.card_ref)
    game.step(response, actor=A)
    assert game.pending_decision is None
    entry = game.stack.top()
    assert entry.controller_id == entry.context.controller_id == A
    assert entry.metadata.source_ref == original_source.card_ref
    assert entry.metadata.zone_entry_id == original_source.zone_entry_id
    assert entry.metadata.ability_instance_id == entry.context.ability_instance_id
    assert entry.context.decision_results[0].target == PlayerTarget(C)
    assert entry.context.triggering_player_id == B
    before = _snapshot(game)
    with pytest.raises(ValueError):
        game.step(response, actor=A)
    assert _snapshot(game) == before
    _round(game)
    assert game.state.get_player(C).hp == 4


def test_optional_decline_and_empty_mandatory_choice_are_terminal():
    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "chosen_player", "optional": True}],
                       effect={"type": "deal_damage", "amount": 1})
    _activate_off_turn(game, mama)
    command = DeclineDecision(game.pending_decision.decision_id)
    assert command in game.legal_commands(actor=A)
    result = game.step(command, actor=A)
    assert result.events[0].result.outcome is DecisionOutcome.DECLINED
    assert game.pending_decision is None
    assert game.stack.top().metadata.source_ref == mama
    assert ability.uses == 0

    game, mama, slot = _setup()
    # Supply the selected player through a captured role without an extra prompt.
    ability = _install(game, slot,
                       selectors=[{"type": "triggering_player"}, {"type": "chosen_soul"}],
                       effect={"type": "destroy_soul"})
    _activate_off_turn(game, mama)
    completed = [e.result for e in game.log.events if isinstance(e, DecisionCompleted)]
    assert len(completed) == 1
    assert completed[0].owner_id == B
    assert completed[0].outcome is DecisionOutcome.NO_ELIGIBLE_TARGET
    assert game.pending_decision is None
    assert ability.uses == 0


@pytest.mark.parametrize("return_same_card", [False, True])
def test_covered_and_returned_monster_cannot_answer_old_choice(return_same_card):
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_monster"}], effect={"type": "force_attack"})
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target = next(t for t in decision.candidates if t.slot_index != slot)
    place_monster_card(game, target.slot_index, _ref("cover", FLY), cover=True)
    if return_same_card:
        unregister_monster_abilities(game, game.zones.monster_slots.get(target.slot_index))
        game.zones.monster_slots.remove_top(target.slot_index)
        game.sync_monster_abilities()
        assert game.monster_target(target.slot_index).card_ref == target.card_ref
        assert game.monster_target(target.slot_index).zone_entry_id != target.zone_entry_id

    before = _snapshot(game)
    with pytest.raises(ValueError):
        game.step(ChooseTarget(decision.decision_id, target), actor=A)
    assert _snapshot(game) == before


def test_cursed_psy_horf_distinguishes_item_from_character_activation():
    game, mama, slot = _setup(CURSED_PSY_HORF)
    game.step(PassPriority(), actor=A)
    result = game.step(ActivateCharacterAbility(), actor=B)
    assert any(isinstance(e, CharacterActivated) for e in result.events)
    assert game.stack.top().context.beneficiary_id == B
    assert len(game.stack) == 1
    _round(game)

    _activate_off_turn(game, mama)
    context = game.stack.top().context
    assert context.controller_id == A
    assert context.triggering_player_id == B
    assert context.source.card_ref == game.zones.monster_slots.get(slot).card_ref
    assert isinstance(context.triggering_event, ItemActivated)
    _round(game)
    assert game.state.get_player(B).hp == 4


def test_resolution_stage_enumerates_then_current_souls_for_selected_player():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_player"}],
             effect={"type": "deal_damage", "amount": 1})
    _activate_off_turn(game, mama)
    game.step(ChooseTarget(1, PlayerTarget(C)), actor=A)
    context = game.stack.top().context
    selector = ChosenSoulSelector(stage=BindingStage.RESOLUTION)
    resolver = TargetResolver(game.zone_identities)
    with pytest.raises(TargetResolutionError, match="binds at resolution"):
        resolver.resolve(selector, context, game)
    assert resolver.resolve(selector, context, game, stage=BindingStage.RESOLUTION).candidates == ()
    soul = _ref("new-soul", FLY)
    game.state.get_player(C).souls.append(soul)
    choice = resolver.resolve(selector, context, game, stage=BindingStage.RESOLUTION)
    assert choice.chooser_id == C
    assert choice.candidates[0].card_ref == soul
    assert choice.candidates[0].zone_entry_id is not None


def test_observation_on_later_turn_does_not_change_earlier_captured_roles():
    game, _, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "controller"}],
                       effect={"type": "deal_damage", "amount": 1})
    first, = game.emit(ItemActivated(B, "item:first"))
    game.state.reset_for_new_turn(C)
    second, = game.emit(ItemActivated(A, "item:second"))
    assert first.active_player_id == first.controller_id == A
    assert first.triggering_player_id == B
    assert second.active_player_id == second.controller_id == C
    assert second.triggering_player_id == A
    assert ability.controller_id == A
    assert game.activate_next_trigger()
    entry = game.stack.top()
    assert entry.controller_id == A
    assert entry.context.selected_targets == (PlayerTarget(A),)
    _round(game)
    assert game.state.get_player(A).hp == 4
    assert game.stack.top().controller_id == C


def test_removed_item_target_is_rejected_without_consuming_decision():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_item"}], effect={"type": "destroy_item"})
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target, = decision.candidates
    items = game.state.get_player(B).items
    items[:] = [item for item in items if item.card_ref != mama]
    game.retire_play_card(mama, "item")
    game.zones.treasure_discard.add(mama)
    game.assert_card_conservation()
    before = _snapshot(game)
    with pytest.raises(ValueError, match="no longer legal"):
        game.step(ChooseTarget(decision.decision_id, target), actor=A)
    assert _snapshot(game) == before


def test_delegated_decision_owner_is_independent_of_controller_and_priority():
    game, mama, _ = _setup()
    source = game.zone_identities.active_source(mama, zone="item")
    definition = AbilityDefinition.model_validate({
        "ability_id": "delegated",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "ItemActivated"},
        "targets": [{"type": "triggering_player"}, {"type": "chosen_soul"}],
        "effects": [{"type": "destroy_soul"}],
    })
    ability = AbilityInstance("delegated:instance", definition, source, B)
    game.event_dispatcher.subscribe(ItemActivated, ability)
    # Move a real physical monster card to the soul area for this contract fixture.
    slot = game.zones.monster_slots.filled_indices()[0]
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(slot)
    game.state.get_player(C).souls.append(monster.card_ref)
    game.register_play_card("soul", SoulTarget(C, monster.card_ref))
    game.assert_card_conservation()

    game.emit(ItemActivated(C, "item:fixture"))
    assert not game.activate_next_trigger()
    decision = game.pending_decision
    assert decision.owner_id == C
    assert decision.context.controller_id == decision.context.source_controller_id == B
    assert decision.context.active_player_id == game.priority.current() == A
    target, = decision.candidates
    command = ChooseTarget(decision.decision_id, target)
    assert game.legal_commands(actor=C) == [command]
    game.step(command, actor=C)
    assert game.priority.current() == A
    assert game.stack.top().controller_id == B
    _round(game)
    assert monster.card_ref in game.zones.monster_discard.cards
