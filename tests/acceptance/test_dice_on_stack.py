"""Public-command acceptance for respondable D6 rolls."""

from dataclasses import FrozenInstanceError

import pytest

from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    DICE_SHARD,
    LOOT_COIN,
)
from foursouls.cards.monsters import CLOTTY, FLY
from foursouls.cards.treasures import GODHEAD, LUCKY_FOOT, THE_D6
from foursouls.engine.dice import modify_roll
from foursouls.engine.events import (
    CombatRollResult,
    DeathPenaltyPaid,
    EffectFizzled,
    RollCancelled,
    RollFinalized,
    RollModified,
)
from foursouls.engine.rng import RNG
from foursouls.model.abilities import AbilityDefinition, AbilityInstance
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    ChooseTarget,
    EndTurn,
    PassPriority,
    PlayLoot,
    RollCombat,
)
from foursouls.model.game_state import GameState
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory, RollOperation
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import ItemTarget, PlayerTarget, RollTarget, StackItemTarget
from foursouls.rulesets.common.combat import attack_roll_outcome
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, pass_death, place_die, reach_action

A, B = PlayerId("A"), PlayerId("B")


def ref(instance, card):
    return CardRef(InstanceId(instance), card)


def setup(monkeypatch, values, *, loot=(), a_items=(), b_items=(), monster=CLOTTY):
    a, b = PlayerState(A, 5, 5), PlayerState(B, 5, 5)
    a.hand.extend(loot)
    for player, items in ((a, a_items), (b, b_items)):
        for item in items:
            player.gain_treasure(item, eternal=item.card_id == THE_D6)
    game = setup_game(
        GameState.from_players([a, b]),
        loot_cards=[ref(f"coin-{n}", LOOT_COIN) for n in range(10)],
        monster_cards=[ref("defender", monster)],
        treasure_cards=[],
        rng=RNG(seed=0),
        check_conservation=True,
    )
    reach_action(game)
    if values is not None:
        faces = iter(values)
        monkeypatch.setattr(RNG, "roll_d6", lambda _: next(faces))
    return game, a, b


def cycle(game):
    return tuple(
        event
        for _ in game.state.turn_order
        for event in game.step(PassPriority(), actor=game.acting_seat).events
    )


def test_death_penalty_precedes_suspended_blank_rune(monkeypatch):
    rune, bomb = ref("rune", BLANK_RUNE), ref("bomb", BOMB_BANG)
    game, victim, _ = setup(monkeypatch, [6], loot=(rune, bomb))
    victim.hp = 1
    game.state.turn_flags.loot_plays_allowed = 2
    game.step(PlayLoot(rune), actor=A)
    cycle(game)
    game.step(PlayLoot(bomb, PlayerTarget(A)), actor=A)
    cycle(game)
    cycle(game)

    events = pass_death(game)
    (penalty,) = [event for event in events if isinstance(event, DeathPenaltyPaid)]
    assert penalty.cents_lost == 0
    assert game.pending_rolls()
    assert not any(isinstance(event, RollFinalized) for event in events)
    assert any(isinstance(event, RollFinalized) for event in cycle(game))
    assert victim.cents == 6
    game.assert_card_conservation()


def test_death_after_end_declaration_clears_it_before_penalty_choice(monkeypatch):
    bomb = ref("bomb", BOMB_BANG)
    game, victim, _ = setup(monkeypatch, None, loot=(bomb,))
    victim.hp = 1
    game.step(EndTurn(), actor=A)
    game.step(PlayLoot(bomb, PlayerTarget(A)), actor=A)
    cycle(game)
    cycle(game)
    cycle(game)

    assert game.pending_decision is not None
    assert not game.end_declared
    assert game.state.phase is Phase.ACTION
    assert sum(isinstance(event, DeathPenaltyPaid) for event in pass_death(game)) == 1
    assert game.state.phase is Phase.END


def test_diagnostic_digest_distinguishes_latched_death_penalty_items(monkeypatch):
    from foursouls.diagnostics import _digest, _summary

    bomb = ref("bomb", BOMB_BANG)
    items = (ref("foot", LUCKY_FOOT), ref("godhead", GODHEAD))
    digests = []
    for selected in items:
        game, victim, _ = setup(monkeypatch, None, loot=(bomb,), a_items=items)
        victim.hp = 1
        game.step(PlayLoot(bomb, PlayerTarget(A)), actor=A)
        cycle(game)
        cycle(game)
        cycle(game)
        choice = next(
            command
            for command in game.legal_commands(actor=A)
            if isinstance(command, ChooseTarget)
            and isinstance(command.target, ItemTarget)
            and command.target.card_ref == selected
        )
        game.step(choice, actor=A)
        assert game.pending_decision is not None
        assert not game.zones.treasure_discard.cards
        digests.append(_digest(_summary(game)))
    assert len(set(digests)) == 2


def test_attack_reroll_preserves_identity_owner_and_final_only_observer(monkeypatch):
    d6 = ref("d6", THE_D6)
    lucky = ref("foot", LUCKY_FOOT)
    game, a, _ = setup(monkeypatch, [1, 5], b_items=(d6, lucky))
    monster = game.zones.monster_slots.get(0)
    source = game.zone_identities.active_source(monster.card_ref, zone="monster_slot")
    observer = AbilityInstance(
        "final:fixture",
        AbilityDefinition.model_validate(
            {
                "ability_id": "final",
                "kind": "triggered",
                "trigger": {"type": "event", "event_type": "RollFinalized"},
                "conditions": [{"type": "roll_equals", "value": 5}],
                "effects": [{"type": "grant_deck_attack"}],
            }
        ),
        source,
        A,
    )
    game.event_dispatcher.subscribe(RollFinalized, observer)
    choose_attack(game, AttackMonster(0), actor=A)
    events = place_die(game).events
    (original,) = game.pending_rolls()
    assert original.category is RollCategory.ATTACK and original.value == 1
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    assert not any(isinstance(e, (RollFinalized, CombatRollResult)) for e in events)
    assert monster.current_hp == 2 and observer.uses == 0
    with pytest.raises(FrozenInstanceError):
        original.value = 4
    assert RollCombat() not in game.legal_commands()
    game.step(PassPriority(), actor=A)
    reroll = ActivateItem(d6.instance_id, RollTarget(original.stack_id))
    assert reroll in game.legal_commands(actor=B)
    assert ActivateItem(
        lucky.instance_id, RollTarget(original.stack_id)
    ) not in game.legal_commands(actor=B)
    game.step(reroll, actor=B)
    events = cycle(game)
    (changed,) = game.pending_rolls()
    assert (
        changed.stack_id,
        changed.controller,
        changed.initial_value,
        changed.value,
    ) == (
        original.stack_id,
        A,
        1,
        5,
    )
    assert any(isinstance(e, RollModified) and e.actor == B for e in events)
    assert not any(isinstance(e, RollFinalized) for e in events)
    assert game.priority.current() == A and observer.uses == 0
    events = cycle(game)
    (result,) = [e for e in events if isinstance(e, RollFinalized)]
    assert (result.stack_id, result.roller, result.value) == (original.stack_id, A, 5)
    assert monster.current_hp == 2 and a.hp == 5
    assert observer.uses == 1
    assert game.state.turn_flags.finalized_attack_rolls == {A: 1}
    assert game.stack.top().context.roller_id == A
    assert not modify_roll(game, original.stack_id, RollOperation.SET, A, 6)
    assert not game.pending_rolls()
    assert not any(isinstance(e, RollFinalized) for e in cycle(game))
    assert game.stack.top().metadata.kind is StackKind.COMBAT_DAMAGE
    assert monster.current_hp == 2
    cycle(game)
    assert monster.current_hp == 1
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("item_id", "value", "choices"), [(LUCKY_FOOT, 2, (0, 1, 2)), (GODHEAD, 6, (1, 6))]
)
def test_roll_control_chooses_value_on_resolution_and_resumes_physical_loot(
    monkeypatch,
    item_id,
    value,
    choices,
):
    rune, item = ref("rune", BLANK_RUNE), ref("controller", item_id)
    game, a, b = setup(monkeypatch, [5], loot=(rune,), a_items=(item,))
    game.step(PlayLoot(rune), actor=A)
    cause_id = game.stack.top().stack_id
    cycle(game)
    (die,) = game.pending_rolls()
    assert die.cause_stack_id == cause_id and die.category is RollCategory.NON_ATTACK
    assert rune not in a.hand and rune not in game.zones.loot_discard.cards
    game.assert_card_conservation()
    game.step(ActivateItem(item.instance_id, RollTarget(die.stack_id)), actor=A)
    assert game.pending_decision is None
    cycle(game)
    choice = game.pending_decision
    assert choice.owner_id == A
    assert choice.candidates == tuple(
        RollTarget(die.stack_id, number) for number in choices
    )
    snapshot = (game.execution_frames(), game.pending_rolls(), tuple(game.log.events))
    with pytest.raises(ValueError):
        game.step(
            ChooseTarget(choice.decision_id, RollTarget(die.stack_id, 9)), actor=A
        )
    assert snapshot == (
        game.execution_frames(),
        game.pending_rolls(),
        tuple(game.log.events),
    )
    game.step(
        ChooseTarget(choice.decision_id, RollTarget(die.stack_id, value)), actor=A
    )
    assert game.pending_rolls()[0].value == 6
    before = a.cents, b.cents
    events = cycle(game)
    assert [e.value for e in events if isinstance(e, RollFinalized)] == [6]
    assert (a.cents, b.cents) == (before[0] + 6, before[1] + 6)
    assert game.zones.loot_discard.cards.count(rune) == 1
    assert not game.pending_rolls() and not game.execution_frames()
    game.assert_card_conservation()


def test_dice_shard_rerolls_loot_die_and_butter_bean_cannot_target_it(monkeypatch):
    rune, shard, bean = (
        ref("rune", BLANK_RUNE),
        ref("shard", DICE_SHARD),
        ref("bean", BUTTER_BEAN),
    )
    game, a, b = setup(monkeypatch, [1, 4], loot=(rune, shard, bean))
    game.state.turn_flags.loot_plays_allowed = 3
    game.step(PlayLoot(rune), actor=A)
    cycle(game)
    (roll,) = game.pending_rolls()
    assert PlayLoot(bean, StackItemTarget(roll.stack_id)) not in game.legal_commands(
        actor=A
    )
    game.step(PlayLoot(shard, RollTarget(roll.stack_id)), actor=A)
    cycle(game)
    assert game.pending_rolls()[0].value == 4
    before = a.cents, b.cents
    cycle(game)
    assert (a.cents, b.cents) == (before[0] + 4, before[1] + 4)
    assert (
        game.zones.loot_discard.cards.count(shard)
        == game.zones.loot_discard.cards.count(rune)
        == 1
    )
    game.assert_card_conservation()


def test_cancelled_source_never_rolls_and_defeated_attack_target_invalidates_die(
    monkeypatch,
):
    rune, bean, bomb = (
        ref("rune", BLANK_RUNE),
        ref("bean", BUTTER_BEAN),
        ref("bomb", BOMB_BANG),
    )
    d6 = ref("d6", THE_D6)
    game, _, _ = setup(
        monkeypatch, [4], loot=(rune, bean, bomb), a_items=(d6,), monster=FLY
    )
    game.state.turn_flags.loot_plays_allowed = 3
    game.step(PlayLoot(rune), actor=A)
    game.step(PlayLoot(bean, StackItemTarget(game.stack.top().stack_id)), actor=A)
    cycle(game)
    assert not game.pending_rolls()
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    (roll,) = game.pending_rolls()
    assert roll.value == 4
    game.step(ActivateItem(d6.instance_id, RollTarget(roll.stack_id)), actor=A)
    modifier_id = game.stack.top().stack_id
    game.step(PlayLoot(bomb, game.monster_target(0)), actor=A)
    cycle(game)
    cycle(game)
    assert not game.pending_rolls()
    events = pass_death(game)
    assert [e.stack_id for e in cycle(game) if isinstance(e, EffectFizzled)] == [
        modifier_id
    ]
    assert [e.stack_id for e in events if isinstance(e, RollCancelled)] == [
        roll.stack_id
    ]
    assert not any(isinstance(e, (CombatRollResult, RollFinalized)) for e in events)
    assert game.state.turn_flags.finalized_attack_rolls == {}
    assert any(
        isinstance(e, EffectFizzled) and e.stack_id == roll.stack_id for e in events
    )
    game.assert_card_conservation()


def test_shared_flip_and_signed_add_clamp_without_consuming_rng(monkeypatch):
    game, _, _ = setup(monkeypatch, [2])
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    (roll,) = game.pending_rolls()
    assert modify_roll(game, roll.stack_id, RollOperation.FLIP, B)
    assert game.pending_rolls()[0].value == 5
    assert modify_roll(game, roll.stack_id, RollOperation.ADD, B, -20)
    assert game.pending_rolls()[0].value == 1
    assert modify_roll(game, roll.stack_id, RollOperation.ADD, B, 20)
    assert game.pending_rolls()[0].value == 6
    events = cycle(game)
    assert [e.value for e in events if isinstance(e, RollFinalized)] == [6]


def test_recorded_seeded_roll_and_decision_replay(monkeypatch):
    from foursouls.diagnostics import _digest, _summary

    godhead = ref("godhead", GODHEAD)
    first, _, _ = setup(monkeypatch, None, a_items=(godhead,))
    commands = []
    trace = []

    def send(command):
        actor = first.acting_seat
        commands.append((actor, command))
        result = first.step(command, actor=actor)
        trace.append((result.events, _digest(_summary(first))))
        return result

    choose_attack(first, AttackMonster(0), submit=send)
    place_die(first, send)
    (die,) = first.pending_rolls()
    send(ActivateItem(godhead.instance_id, RollTarget(die.stack_id)))
    send(PassPriority())
    send(PassPriority())
    decision = first.pending_decision
    send(ChooseTarget(decision.decision_id, RollTarget(die.stack_id, 6)))
    send(PassPriority())
    send(PassPriority())

    replay, _, _ = setup(monkeypatch, None, a_items=(godhead,))
    for (actor, command), (events, digest) in zip(commands, trace, strict=True):
        assert replay.acting_seat == actor
        assert replay.step(command, actor=actor).events == events
        assert _digest(_summary(replay)) == digest
    assert not replay.pending_rolls() and not replay.execution_frames()


@pytest.mark.parametrize("category", [RollCategory.ATTACK, RollCategory.NON_ATTACK])
def test_r26_magician_sets_the_bound_die_without_rerolling(monkeypatch, category):
    rune, magician = ref("rune", BLANK_RUNE), ref("magician", CardId("I_THE_MAGICIAN"))
    game, a, b = setup(monkeypatch, [2], loot=(rune, magician))
    if category is RollCategory.ATTACK:
        choose_attack(game, AttackMonster(0))
        place_die(game)
    else:
        game.state.turn_flags.loot_plays_allowed = 2
        game.step(PlayLoot(rune), actor=A)
        cycle(game)
    (die,) = game.pending_rolls()
    assert die.category is category and die.value == 2
    if category is RollCategory.ATTACK:
        defender = game.zones.monster_slots.get(0)
        assert defender is not None
        miss = attack_roll_outcome(a, defender, die.value)
        assert miss.required_roll == defender.evade
        assert not miss.is_hit
        assert miss.attack_stat == defender.attack

    command = PlayLoot(magician, RollTarget(die.stack_id))
    assert command in [action.command for action in game.get_legal_actions(actor=A)]
    game.step(command, actor=A)
    assert game.pending_decision is None
    cycle(game)
    decision = game.pending_decision
    assert decision.owner_id == A
    assert [action.command for action in game.get_legal_actions(actor=A)] == [
        ChooseTarget(decision.decision_id, RollTarget(die.stack_id, face))
        for face in range(1, 7)
    ]
    assert game.get_legal_actions(actor=B) == []
    choose = ChooseTarget(decision.decision_id, RollTarget(die.stack_id, 6))
    with pytest.raises(ValueError):
        game.step(choose, actor=B)
    game.step(choose, actor=A)
    (modified,) = game.pending_rolls()
    assert (modified.stack_id, modified.roller, modified.value) == (die.stack_id, A, 6)
    assert game.zones.loot_discard.cards.count(magician) == 1
    if category is RollCategory.ATTACK:
        hit = attack_roll_outcome(a, defender, modified.value)
        assert hit.is_hit
        assert hit.attack_stat == a.attack

    events = cycle(game)
    finals = [event for event in events if isinstance(event, RollFinalized)]
    assert [(event.stack_id, event.value) for event in finals] == [(die.stack_id, 6)]
    if category is RollCategory.ATTACK:
        assert game.stack.top().metadata.kind is StackKind.COMBAT_DAMAGE
        cycle(game)
        assert game.zones.monster_slots.get(0).current_hp == 1
    else:
        assert (a.cents, b.cents) == (6, 6)
        assert game.zones.loot_discard.cards == [magician, rune]
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("every", "faces", "expected_attack"),
    [(None, [5], 2), (None, [1, 5], 1), (2, [1, 5], 2)],
)
def test_attack_occurrence_counts_finalized_rolls(
    monkeypatch, tmp_path, every, faces, expected_attack
):
    from foursouls.cards.treasures import TREASURE_REGISTRY, _load_registry

    fixture = tmp_path / "treasures.yaml"
    interval = "" if every is None else f", every: {every}"
    fixture.write_text(
        f"""R25_OCCURRENCE:
  name: Attack occurrence fixture
  abilities:
    - ability_id: occurrence_attack
      kind: static
      conditions:
        - {{type: attack_roll_occurrence{interval}}}
      effects:
        - {{type: modify_controller_stats, attack_delta: 1}}
""",
        encoding="utf-8",
    )
    card_id = CardId("R25_OCCURRENCE")
    monkeypatch.setitem(TREASURE_REGISTRY, card_id, _load_registry(fixture)[card_id])
    game, _, _ = setup(monkeypatch, faces, a_items=(ref("occurrence", card_id),))
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    assert game.state.turn_flags.finalized_attack_rolls == {}
    if len(faces) == 2:
        miss = next(
            event for event in cycle(game) if isinstance(event, CombatRollResult)
        )
        assert not miss.is_hit
        cycle(game)
        place_die(game)
    hit = next(event for event in cycle(game) if isinstance(event, CombatRollResult))
    assert hit.is_hit and hit.attack_stat == expected_attack
    assert game.state.turn_flags.finalized_attack_rolls == {A: len(faces)}
    game.assert_card_conservation()
