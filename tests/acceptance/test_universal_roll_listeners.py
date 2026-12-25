"""Public command coverage for final-roll listeners and temporary beneficiaries."""

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import BLANK_RUNE, BOMB_BANG, GOLD_BOMB_BANG_BANG, LOOT_COIN
from foursouls.cards.monsters import CLOTTY, CURSED_CHEST, CURSED_GAPER, FLY, SPIDER
from foursouls.cards.treasures import (
    LUCKY_FOOT,
    THE_D6,
    TREASURE_REGISTRY,
    TreasureDef,
    _load_registry,
)
from foursouls.engine.dice import RollBranches
from foursouls.engine.events import CombatRollResult, RollCancelled, RollFinalized
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    ChooseTarget,
    DeclareAttack,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.model.target import (
    ItemTarget,
    PlayerTarget,
    RollTarget,
    TriggerOrderTarget,
)
from foursouls.rulesets.common.combat import place_monster_card
from foursouls.rulesets.common.effects import GainCentsEffect
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    pass_death,
    place_die,
    reach_action,
)

A, B, C = map(PlayerId, ("A", "B", "C"))


def ref(name, card):
    return CardRef(InstanceId(name), card)


def submit(game, command):
    actor = game.acting_seat
    assert command in [action.command for action in game.get_legal_actions(actor=actor)]
    return game.step(command, actor=actor).events


def cycle(game):
    return tuple(
        event for _ in game.state.turn_order for event in submit(game, PassPriority())
    )


def setup(monkeypatch, faces, players, monsters, *, slots=3, shop=(), active=None):
    game = setup_game(
        GameState.from_players(players, active_player_id=active),
        loot_cards=[ref(f"coin-{n}", LOOT_COIN) for n in range(12)],
        monster_cards=monsters,
        monster_slot_count=slots,
        treasure_cards=shop,
        rng=RNG(seed=0),
        check_conservation=True,
    )
    rolls = iter(faces)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    return game


def place_from_deck(game, slot, *, cover=False):
    # The referee has no general move-to-slot command. Exercise the production
    # placement and cover hooks, moving the actual physical card out of supply.
    card = game.zones.monster_deck.draw(1)[0]
    place_monster_card(game, slot, card, cover=cover)
    game.assert_card_conservation()
    return game.zones.monster_slots.get(slot)


def play_rune(game, card):
    submit(game, PlayLoot(card))
    assert not any(isinstance(event, RollFinalized) for event in cycle(game))
    (die,) = game.pending_rolls()
    return die


def test_gaper_off_turn_modified_roll_binds_current_group_and_expires(monkeypatch):
    a, b, c = [PlayerState(seat, 5, 5) for seat in (A, B, C)]
    first, second = [ref(f"rune-{i}", BLANK_RUNE) for i in range(2)]
    bomb = ref("bomb", GOLD_BOMB_BANG_BANG)
    foot = ref("foot", LUCKY_FOOT)
    b.hand.extend((first, second))
    b.gain_treasure(foot)
    a.hand.append(bomb)
    # Keep each card in the physical manifest. Preserve deck order only in
    # this fixture so later entrants can be staged at precise boundaries.
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup(
        monkeypatch,
        [3, 4],
        [a, b, c],
        [ref("later", SPIDER), ref("cover", FLY), ref("gaper", CURSED_GAPER)],
        slots=1,
    )
    # Expand the existing slot list for the scenario. The engine has no slot
    # creation command yet.
    from foursouls.engine.zones import SlotsZone

    slots = SlotsZone(size=3)
    gaper = game.zones.monster_slots.get(0)
    slots.set(0, gaper)
    game.zones.monster_slots = slots
    game.sync_monster_abilities()
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 1

    game.state.turn_flags.extra_loot_plays[str(B)] = 2
    submit(game, PassPriority())
    initial = play_rune(game, first)
    assert (initial.value, initial.roller, initial.category) == (
        3,
        B,
        RollCategory.NON_ATTACK,
    )
    submit(game, ActivateItem(foot.instance_id, RollTarget(initial.stack_id)))
    cycle(game)
    choice = game.pending_decision
    submit(game, ChooseTarget(choice.decision_id, RollTarget(initial.stack_id, 1)))
    assert game.durations.active_count() == 0
    (event,) = [e for e in cycle(game) if isinstance(e, RollFinalized)]
    assert (event.stack_id, event.roller, event.value) == (initial.stack_id, B, 4)
    ability = game.stack.top()
    assert ability.context.triggering_event is event
    assert ability.context.active_player_id == A
    assert ability.context.controller_id == A
    assert ability.context.selected_targets == ()
    assert first in game.zones.loot_discard.cards

    entered = place_from_deck(game, 1)
    cycle(game)
    assert (gaper.attack_bonus, entered.attack_bonus) == (1, 1)
    late = place_from_deck(game, 2)
    assert late.attack_bonus == 0
    submit(game, PassPriority())
    play_rune(game, second)
    cycle(game)
    cycle(game)
    assert (gaper.attack_bonus, entered.attack_bonus, late.attack_bonus) == (2, 2, 1)
    assert game.durations.active_count() == 5

    submit(game, PlayLoot(bomb, game.monster_target(0)))
    cycle(game)
    cycle(game)
    pass_death(game)
    replacement = game.zones.monster_slots.get(0)
    assert replacement is not gaper
    assert replacement.card_ref == gaper.card_ref
    assert replacement.attack_bonus == 0
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 1
    assert (entered.attack_bonus, late.attack_bonus) == (2, 1)
    assert game.durations.active_count() == 3
    complete_turn(game)
    assert game.durations.active_count() == 0
    assert (entered.attack_bonus, late.attack_bonus) == (0, 0)
    assert game.durations.expire_end_of_turn(game.state.turn_number) == 0


def test_gaper_reroll_away_and_miss_use_single_final_value(monkeypatch):
    a, b = [PlayerState(seat, 5, 5) for seat in (A, B)]
    d6 = ref("d6", THE_D6)
    a.gain_treasure(d6, eternal=True)
    runner = setup(
        monkeypatch,
        [4, 1, 4],
        [a, b],
        [ref("gaper", CURSED_GAPER), ref("defender", CLOTTY)],
        slots=2,
    )
    # Make the combat fixture miss on a 4 while leaving the printed Gaper intact.
    gaper_slot = next(
        i
        for i in range(2)
        if runner.zones.monster_slots.get(i).card_ref.card_id == CURSED_GAPER
    )
    slot = 1 - gaper_slot
    defender = runner.zones.monster_slots.get(slot)
    defender.evade = 5
    choose_attack(runner, AttackMonster(slot))
    place_die(runner)
    (first,) = runner.pending_rolls()
    submit(runner, ActivateItem(d6.instance_id, RollTarget(first.stack_id)))
    assert not any(isinstance(e, RollFinalized) for e in cycle(runner))
    assert [e.value for e in cycle(runner) if isinstance(e, RollFinalized)] == [1]
    assert runner.stack.top().label == "CombatMissDamage"
    cycle(runner)
    assert a.hp == 4 and defender.attack_bonus == 0

    place_die(runner)
    events = cycle(runner)
    assert len([e for e in events if isinstance(e, RollFinalized)]) == 1
    (outcome,) = [e for e in events if isinstance(e, CombatRollResult)]
    assert not outcome.is_hit and outcome.attack_stat == 1
    assert runner.stack.top().label.startswith("Ability:cursed_gaper")
    cycle(runner)
    assert defender.attack_bonus == 1 and a.hp == 4
    cycle(runner)
    assert a.hp == 3


def test_item_listeners_capture_distinct_roles_and_follow_incarnations(
    monkeypatch, tmp_path
):
    card = CardId("ROLL_LISTENER_TEST")
    yaml = tmp_path / "treasure.yaml"
    yaml.write_text(
        """
ROLL_LISTENER_TEST:
  name: Roll listener fixture
  is_one_use: true
  tap_target_type: player_or_monster
  tap_effect: {type: prevent_damage_to_target, amount: 1}
  abilities:
    - ability_id: final_two
      kind: triggered
      trigger: {type: event, event_type: RollFinalized}
      conditions: [{type: roll_in, values: [2]}]
      targets: [{type: triggering_player}]
      effects: [{type: heal, amount: 1}]
""",
        encoding="utf-8",
    )
    monkeypatch.setitem(TREASURE_REGISTRY, card, _load_registry(yaml)[card])
    a, b, c = [PlayerState(seat, 5, 5) for seat in (A, B, C)]
    first, shop = ref("first", card), ref("shop", card)
    rune = ref("rune", BLANK_RUNE)
    a.cents = 20
    b.hand.append(rune)
    c.gain_treasure(first)
    game = setup(monkeypatch, [2], [a, b, c], [], shop=[shop])
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 1
    choose_purchase(game, BuyShop(0))
    if game.stack.top() is not None:
        cycle(game)
    for _ in range(2):
        game.register_play_card("item", ItemTarget(C, first))
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 2

    b.hp = 3
    game.state.turn_flags.extra_loot_plays[str(B)] = 1
    submit(game, PassPriority())
    play_rune(game, rune)
    (event,) = [e for e in cycle(game) if isinstance(e, RollFinalized)]
    ctx = game.stack.top().context
    assert (ctx.active_player_id, ctx.roller_id, ctx.controller_id) == (A, B, C)
    assert (ctx.triggering_player_id, ctx.source_controller_id) == (B, C)
    assert event.controller == B
    assert b.hp == 3

    submit(game, PassPriority())
    submit(game, PassPriority())
    submit(game, ActivateItem(first.instance_id, PlayerTarget(C)))
    assert game.stack.top().context.controller_id == C
    cycle(game)
    assert b.hp == 3
    assert not c.items
    assert first in game.zones.treasure_discard.cards
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 1
    assert game.stack.top().context == ctx
    cycle(game)
    assert b.hp == 4
    assert game.stack.top().context.controller_id == A
    cycle(game)
    assert b.hp == 5


def test_covered_gaper_keeps_stacked_trigger_and_returns_with_new_identity(monkeypatch):
    a, b = [PlayerState(seat, 5, 5) for seat in (A, B)]
    first, second, third, bomb = (
        ref("first-rune", BLANK_RUNE),
        ref("second-rune", BLANK_RUNE),
        ref("third-rune", BLANK_RUNE),
        ref("bomb", BOMB_BANG),
    )
    a.hand.extend((first, second, third, bomb))
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup(
        monkeypatch,
        [4, 4, 4],
        [a, b],
        [ref("cover", FLY), ref("beneficiary", SPIDER), ref("gaper", CURSED_GAPER)],
        slots=2,
    )
    game.state.turn_flags.loot_plays_allowed = 4
    gaper = game.zones.monster_slots.get(0)
    beneficiary = game.zones.monster_slots.get(1)
    old = game.monster_target(0)

    play_rune(game, first)
    cycle(game)
    cycle(game)
    assert (gaper.attack_bonus, beneficiary.attack_bonus) == (1, 1)

    play_rune(game, second)
    cycle(game)
    stacked = game.stack.top().stack_id
    cover = place_from_deck(game, 0, cover=True)
    assert game.zone_identities.resolve(old.zone_entry_id) is None
    assert game.stack.top().stack_id == stacked
    assert not game.event_dispatcher.subscriptions_for(RollFinalized)
    assert (gaper.attack_bonus, beneficiary.attack_bonus, cover.attack_bonus) == (
        0,
        1,
        0,
    )

    cycle(game)
    assert (gaper.attack_bonus, beneficiary.attack_bonus, cover.attack_bonus) == (
        0,
        2,
        1,
    )
    play_rune(game, third)
    cycle(game)
    assert game.stack.empty()
    assert game.durations.active_count() == 3

    submit(game, PlayLoot(bomb, game.monster_target(0)))
    cycle(game)
    cycle(game)
    pass_death(game)
    assert game.zones.monster_slots.get(0) is gaper
    assert game.monster_target(0).zone_entry_id != old.zone_entry_id
    assert gaper.attack_bonus == 0
    assert game.durations.active_count() == 2
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 1


def test_off_turn_listener_panel_replays_command_events_and_modifier_identity(
    monkeypatch,
):
    def run():
        a, b = [PlayerState(seat, 5, 5) for seat in (A, B)]
        rune, foot = ref("rune", BLANK_RUNE), ref("foot", LUCKY_FOOT)
        b.hand.append(rune)
        b.gain_treasure(foot)
        game = setup(
            monkeypatch,
            [3, 4],
            [a, b],
            [
                ref("gaper-1", CURSED_GAPER),
                ref("gaper-2", CURSED_GAPER),
                ref("fly", FLY),
            ],
        )
        trace = []

        def record(command):
            trace.append((game.acting_seat, command, submit(game, command)))

        def pass_window():
            for _ in game.state.turn_order:
                record(PassPriority())

        def drain_listener_stack():
            while game.pending_decision is not None:
                options = game.observe(game.acting_seat).actions
                record(options[-1].command)
            for _ in range(5):
                if game.stack.empty():
                    return
                pass_window()
            pytest.fail("listener stack failed to drain")

        game.state.turn_flags.extra_loot_plays[str(B)] = 1
        record(PassPriority())
        record(PlayLoot(rune))
        pass_window()
        (die,) = game.pending_rolls()
        record(ActivateItem(foot.instance_id, RollTarget(die.stack_id)))
        pass_window()
        choice = game.pending_decision
        record(ChooseTarget(choice.decision_id, RollTarget(die.stack_id, 1)))
        pass_window()
        drain_listener_stack()
        assert game.durations.active_count() == 6

        fly_slot = next(
            index
            for index in range(3)
            if game.zones.monster_slots.get(index).card_ref.card_id == FLY
        )
        record(DeclareAttack())
        pass_window()
        record(AttackMonster(fly_slot))
        pass_window()
        pass_window()
        drain_listener_stack()
        assert game.durations.active_count() == 8
        modifiers = tuple(
            (item.modifier_id, item.zone_entry_id, item.source, item.execution_stack_id)
            for item in game.durations._monster_stats
        )
        assert len({modifier[0] for modifier in modifiers}) == 8
        assert len({modifier[3] for modifier in modifiers}) == 4

        record(EndTurn())
        pass_window()
        pass_window()
        assert game.durations.active_count() == 0
        final_rolls = [
            event
            for _, _, events in trace
            for event in events
            if isinstance(event, RollFinalized)
        ]
        assert [
            (event.roller, event.category, event.value) for event in final_rolls
        ] == [
            (B, RollCategory.NON_ATTACK, 4),
            (A, RollCategory.ATTACK, 4),
        ]
        return trace, modifiers, game.state.active_player_id

    assert run() == run()


def test_monster_event_roll_triggers_gaper_after_the_event_consumer(monkeypatch):
    a, b = [PlayerState(seat, 5, 5) for seat in (A, B)]
    chest = ref("chest", CURSED_CHEST)
    game = setup(monkeypatch, [4], [a, b], [chest, ref("gaper", CURSED_GAPER)], slots=2)
    choose_attack(game, AttackMonsterDeck())
    game.step(PlaceRevealedMonster(1), actor=A)
    cycle(game)
    (die,) = game.pending_rolls()
    assert die.category is RollCategory.NON_ATTACK
    (event,) = [e for e in cycle(game) if isinstance(e, RollFinalized)]
    assert (event.source_ref, event.roller, event.value) == (chest, A, 4)
    assert chest in game.zones.monster_discard.cards
    assert a.hp == 5
    cycle(game)
    assert game.durations.active_count() == 1
    assert a.hp == 5
    cycle(game)
    assert a.hp == 3


def test_invalidated_attack_four_does_not_trigger_surviving_gaper(monkeypatch):
    a, b = [PlayerState(seat, 5, 5) for seat in (A, B)]
    bomb = ref("bomb", BOMB_BANG)
    a.hand.append(bomb)
    game = setup(
        monkeypatch, [4], [a, b], [ref("gaper", CURSED_GAPER), ref("fly", FLY)], slots=2
    )
    fly_slot = next(
        i for i in range(2) if game.zones.monster_slots.get(i).card_ref.card_id == FLY
    )
    choose_attack(game, AttackMonster(fly_slot))
    place_die(game)
    (die,) = game.pending_rolls()
    submit(game, PlayLoot(bomb, game.monster_target(fly_slot)))
    cycle(game)
    cycle(game)
    events = pass_death(game)
    assert [e.stack_id for e in events if isinstance(e, RollCancelled)] == [
        die.stack_id
    ]
    assert not any(isinstance(e, RollFinalized) for e in events)
    assert game.stack.empty() and game.durations.active_count() == 0
    assert len(game.event_dispatcher.subscriptions_for(RollFinalized)) == 1


def test_item_ability_roll_keeps_cause_and_controller_through_finalization(monkeypatch):
    card = CardId("ITEM_DICE_TEST")
    item = ref("item-dice", card)
    a, b = [PlayerState(seat, 5, 5) for seat in (A, B)]
    b.gain_treasure(item)
    # The item YAML factory has no roll-branch card. Use a fixture definition
    # with the production sequence to exercise public item activation.
    monkeypatch.setitem(
        TREASURE_REGISTRY,
        card,
        TreasureDef(
            card,
            "Item dice fixture",
            make_tap_effect=lambda *_: RollBranches((), {4: GainCentsEffect(B, 2)}),
        ),
    )
    game = setup(monkeypatch, [4], [a, b], [ref("gaper", CURSED_GAPER)], slots=1)

    submit(game, PassPriority())
    submit(game, ActivateItem(item.instance_id))
    cause = game.stack.top().stack_id
    cycle(game)
    (die,) = game.pending_rolls()
    assert (die.category, die.roller, die.cause_stack_id) == (
        RollCategory.NON_ATTACK,
        B,
        cause,
    )
    (event,) = [e for e in cycle(game) if isinstance(e, RollFinalized)]
    assert (event.stack_id, event.cause_stack_id, event.source_ref) == (
        die.stack_id,
        cause,
        item,
    )
    assert b.cents == 2 and game.durations.active_count() == 0
    assert game.stack.top().context.triggering_event == event
    cycle(game)
    assert game.durations.active_count() == 1


def test_simultaneous_roll_uses_game_group_then_active_first_seat_order(
    monkeypatch, tmp_path
):
    listener = CardId("ORDER_LISTENER_TEST")
    yaml = tmp_path / "treasure.yaml"
    yaml.write_text(
        """
ORDER_LISTENER_TEST:
  name: Trigger ordering fixture
  abilities:
    - ability_id: final_four
      kind: triggered
      trigger: {type: event, event_type: RollFinalized}
      conditions: [{type: roll_in, values: [4]}]
      targets: [{type: triggering_player}]
      effects: [{type: heal, amount: 1}]
""",
        encoding="utf-8",
    )
    monkeypatch.setitem(TREASURE_REGISTRY, listener, _load_registry(yaml)[listener])
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    a, b, c = (PlayerState(seat, 8, 8) for seat in (A, B, C))
    a_item, b_item, c_first, c_second, c_third = (
        ref(name, listener)
        for name in ("a-item", "b-item", "c-first", "c-second", "c-third")
    )
    for player, item in (
        (a, a_item),
        (b, b_item),
        (c, c_first),
        (c, c_second),
        (c, c_third),
    ):
        player.gain_treasure(item)
    rune = ref("ordered-rune", BLANK_RUNE)
    b.hand.append(rune)
    gaper_one, gaper_two = (
        ref(name, CURSED_GAPER) for name in ("gaper-one", "gaper-two")
    )
    game = setup(
        monkeypatch,
        [4],
        [a, b, c],
        [ref("cover", FLY), gaper_two, gaper_one],
        slots=2,
        active=B,
    )
    b.hp = 2
    play_rune(game, rune)
    (event,) = [event for event in cycle(game) if isinstance(event, RollFinalized)]
    assert game.stack.empty()
    assert game.pending_decision.kind is DecisionKind.TRIGGER_ORDER
    assert game.acting_seat == B
    assert game.observe(A).actions == ()
    assert game.observe(B).decision.kind is DecisionKind.TRIGGER_ORDER
    game_first, game_second = [action.command for action in game.observe(B).actions]
    assert isinstance(game_second, ChooseTarget)
    assert isinstance(game_second.target, TriggerOrderTarget)

    before = (game.pending_decision, game.stack.items(), tuple(game.log.events))
    for actor, command in (
        (None, game_second),
        (C, game_second),
        (B, PassPriority()),
        (B, DeclineDecision(game_second.decision_id)),
        (B, ChooseTarget(game_second.decision_id, TriggerOrderTarget(999))),
    ):
        with pytest.raises(ValueError):
            game.step(command, actor=actor)
        assert (
            game.pending_decision,
            game.stack.items(),
            tuple(game.log.events),
        ) == before

    # Retire a source while its trigger is pending. Its last-known identity and
    # eligibility to be ordered survive the cover.
    covered_slot = next(
        i for i in range(2) if game.zones.monster_slots.get(i).card_ref == gaper_two
    )
    place_from_deck(game, covered_slot, cover=True)
    assert [action.command for action in game.observe(B).actions] == [
        game_first,
        game_second,
    ]
    submit(game, game_second)
    assert game.acting_seat == C
    assert game.priority.current() == B
    options = game.observe(C).actions
    assert len(options) == 3
    submit(game, options[-1].command)
    remaining = game.observe(C).actions
    assert len(remaining) == 2
    with pytest.raises(ValueError, match="no longer pending"):
        game.step(options[-1].command, actor=C)
    choice = choose_command(game.observe(C))
    assert choice == remaining[0].command
    submit(game, choice)

    entries = game.stack.items()
    assert [entry.controller_id for entry in entries] == [B, B, B, C, C, C, A]
    assert [entry.metadata.source_ref for entry in entries] == [
        gaper_two,
        gaper_one,
        b_item,
        c_third,
        c_first,
        c_second,
        a_item,
    ]
    assert all(entry.context.triggering_event is event for entry in entries)
    assert all(entry.context.active_player_id == B for entry in entries)
    for entry in reversed(entries):
        assert game.stack.top() == entry
        cycle(game)
    assert b.hp == 7
    assert game.durations.active_count() == 4
    game.assert_card_conservation()
