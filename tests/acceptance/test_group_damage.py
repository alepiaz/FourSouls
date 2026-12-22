"""R24 and R17.3: group damage from Blank Rune (3) and Mama Mega.

Expected values come from the extended rulebook,
https://foursouls.com/rules/extended-rulebook/. The rulebook does not say which
half of Mama Mega's damage comes first. The maintainer ruled that the monsters
take it before the players.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import pytest
import yaml

from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    LOOT_COIN,
    SOUL_HEART,
)
from foursouls.cards.monsters import (
    CLOTTY,
    CURSED_CHEST,
    MONSTRO,
    THE_DUKE_OF_FLIES,
)
from foursouls.cards.treasures import (
    DRY_BABY,
    MAMA_MEGA,
    YUM_HEART,
    _load_registry,
)
from foursouls.engine.events import (
    DamageDealt,
    DamageOutcome,
    DamageWouldBeDealt,
    DeathPenaltyPaid,
    MonsterDied,
    MonsterRewardsGained,
    PlayerDied,
)
from foursouls.engine.rng import RNG
from foursouls.model.abilities import ModifyEventAmountEffect
from foursouls.model.commands import (
    ActivateItem,
    AttackMonsterDeck,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import PlayerTarget, StackItemTarget
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    complete_turn,
    pass_cycle,
    pass_die,
    reach_action,
)

A, B, C = (PlayerId(name) for name in "ABC")
RUNE = CardRef(InstanceId("rune"), BLANK_RUNE)
MAMA = CardRef(InstanceId("mama"), MAMA_MEGA)
SEATS = pytest.mark.parametrize("seats", [(A, B), (A, B, C)], ids=["two", "three"])
PRODUCERS = pytest.mark.parametrize("producer", [RUNE, MAMA], ids=["rune", "mama"])


def ref(name, card):
    return CardRef(InstanceId(name), card)


def make_game(
    monkeypatch,
    *,
    seats=(A, B, C),
    hp=5,
    hands=(),
    items=(),
    monsters=(MONSTRO,),
    spare=CLOTTY,
):
    """Seat B controls the producer, so controller order differs from seat order."""
    players = {seat: PlayerState(seat, hp, hp) for seat in seats}
    players[B].hand.append(RUNE)
    players[B].gain_treasure(MAMA)
    for seat, card in hands:
        players[seat].hand.append(card)
    for seat, card in items:
        players[seat].gain_treasure(card)
    monkeypatch.setattr(RNG, "shuffle", lambda self, cards: None)
    game = setup_game(
        GameState.from_players(list(players.values())),
        loot_cards=[ref(f"coin-{n}", LOOT_COIN) for n in range(20)],
        monster_cards=[
            *(ref(f"spare-{n}", spare) for n in range(3)),
            *(ref(f"monster-{n}", card) for n, card in enumerate(monsters)),
        ],
        treasure_cards=[],
        rng=RNG(seed=0),
        monster_slot_count=len(monsters),
        check_conservation=True,
    )
    assert set(in_slots(game)) == set(monsters)
    reach_action(game)
    return game


def in_slots(game):
    return [monster.card_ref.card_id for monster in game.zones.monster_slots.slots]


def hit_points(game):
    return {seat: game.state.get_player(seat).hp for seat in game.state.turn_order}


def offer(game, actor, command):
    """Pass priority to ``actor`` and step the exact command the game offers."""
    while game.acting_seat != actor:
        game.step(PassPriority(), actor=game.acting_seat)
    (action,) = (a for a in game.get_legal_actions(actor=actor) if a.command == command)
    return list(game.step(action.command, actor=actor).events)


def use(game, producer):
    """Put the producer on the stack: the rune on B's turn, Mama Mega on A's."""
    if producer is RUNE:
        complete_turn(game)
        reach_action(game)
        assert (game.state.active_player_id, game.state.phase) == (B, Phase.ACTION)
        return offer(game, B, PlayLoot(RUNE))
    assert game.state.active_player_id == A
    return offer(game, B, ActivateItem(MAMA.instance_id))


def allow_loot_play(game, seat):
    plays = game.state.turn_flags.extra_loot_plays
    plays[seat] = plays.get(seat, 0) + 1


def resolve(game, producer, monkeypatch, face=3):
    """Resolve the producer up to the end of its group-damage instruction."""
    if producer is RUNE:
        monkeypatch.setattr(RNG, "roll_d6", lambda self: face)
        pass_cycle(game)
        return list(pass_die(game).events)
    return list(pass_cycle(game).events)


def settle(game):
    """Pass priority, taking the first offered choice, until the stack is empty."""
    events = []
    for _ in range(60):
        decision = game.pending_decision
        if decision is not None:
            command = game.legal_commands(actor=decision.owner_id)[0]
            events.extend(game.step(command, actor=decision.owner_id).events)
        elif game.stack.empty():
            game.assert_card_conservation()
            return events
        else:
            events.extend(pass_cycle(game).events)
    raise AssertionError("the stack did not settle")


def run(game, producer, monkeypatch, face=3):
    use(game, producer)
    return resolve(game, producer, monkeypatch, face) + settle(game)


def of_type(events, kind):
    return [event for event in events if isinstance(event, kind)]


# ── Both cards follow the rule ───────────────────────────────────────────────


@SEATS
@PRODUCERS
def test_group_damage_waits_on_the_stack(monkeypatch, producer, seats):
    """Damage: that much damage is put on the stack targeting that object."""
    game = make_game(monkeypatch, seats=seats)
    monster = game.zones.monster_slots.get(0)
    use(game, producer)
    before = (hit_points(game), monster.current_hp)
    resolve(game, producer, monkeypatch)
    assert (hit_points(game), monster.current_hp) == before
    waiting = len(game.stack.matching(kind=StackKind.ABILITY_DAMAGE))
    assert waiting == len(seats) + (producer is MAMA)


@PRODUCERS
def test_soul_heart_answers_group_damage(monkeypatch, producer):
    """Damage: players can respond, and Prevent removes damage from the stack."""
    heart = ref("heart", SOUL_HEART)
    game = make_game(monkeypatch, hands=[(B, heart)])
    use(game, producer)
    allow_loot_play(game, B)  # the rune used B's loot play for the turn
    resolve(game, producer, monkeypatch)
    assert hit_points(game)[B] == 5
    offer(game, B, PlayLoot(heart, PlayerTarget(B)))
    settle(game)
    assert hit_points(game) == {A: 2, B: 3, C: 2}


@SEATS
@PRODUCERS
def test_group_deaths_start_with_the_controller(monkeypatch, producer, seats):
    """Each: players die in turn order, starting with the ability's controller."""
    game = make_game(monkeypatch, seats=seats, hp=3)
    events = run(game, producer, monkeypatch)
    died = [event.player_id for event in of_type(events, PlayerDied)]
    assert died == ([B, C, A] if C in seats else [B, A])
    assert len(of_type(events, DeathPenaltyPaid)) == len(seats)


@PRODUCERS
def test_group_damage_reports_each_recipient(monkeypatch, producer):
    """Damage: each recipient takes damage when its own instance resolves."""
    game = make_game(monkeypatch)
    events = run(game, producer, monkeypatch)
    assert hit_points(game) == {A: 2, B: 2, C: 2}
    for kind in (DamageOutcome, DamageDealt):
        hits = of_type(events, kind)
        targets = [hit.target_player_id for hit in hits if hit.target_player_id]
        assert targets == [B, C, A]
        slots = [hit.target_monster_slot for hit in hits if not hit.target_player_id]
        assert slots == ([0] if producer is MAMA else [])
        for seat in game.state.turn_order:
            seen = of_type(game.observe(seat, events=events).events, kind)
            assert len(seen) == len(hits)
    if producer is RUNE:  # the log still names the card behind the damage
        outcomes = of_type(events, DamageOutcome)
        assert {hit.source_card_ref for hit in outcomes} == {RUNE}
    # "Takes" has the game as its source, "deal" the item or its controller.
    source = (B, MAMA) if producer is MAMA else (None, None)
    dealt = of_type(events, DamageDealt)
    assert {(hit.source_player_id, hit.source_card_ref) for hit in dealt} == {source}


def test_mama_mega_damage_can_be_replaced_by_the_duke(monkeypatch):
    """Replacement Effects: The Duke of Flies rolls to prevent any damage to it."""
    game = make_game(monkeypatch, monsters=(THE_DUKE_OF_FLIES,))
    duke = game.zones.monster_slots.get(0)
    use(game, MAMA)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    resolve(game, MAMA, monkeypatch)
    settle(game)
    assert hit_points(game) == {A: 2, B: 2, C: 2}
    assert duke.current_hp == 4


@PRODUCERS
def test_group_damage_to_players_can_be_replaced(monkeypatch, producer):
    """No registered replacement applies to this damage, so a fixture does."""
    bomb = ref("bomb", BOMB_BANG)
    game = make_game(monkeypatch, hands=[(A, bomb)], monsters=(THE_DUKE_OF_FLIES,))
    (duke,) = game.event_dispatcher.subscriptions_for(DamageWouldBeDealt)
    reduce = duke.ability.definition.model_copy(
        update={"conditions": (), "effects": (ModifyEventAmountEffect(delta=-1),)}
    )
    game.event_dispatcher.subscribe(
        DamageWouldBeDealt,
        replace(duke.ability, instance_id="reduce", definition=reduce),
    )
    offer(game, A, PlayLoot(bomb, PlayerTarget(C)))
    settle(game)
    assert hit_points(game)[C] == 5  # the fixture prevents Bomb!'s 1 damage
    run(game, producer, monkeypatch)
    assert hit_points(game) == {A: 3, B: 3, C: 3}


# ── Reference, shields, cancellation, rewards and replay ─────────────────────


def test_reference_damage_follows_the_same_expectations(monkeypatch):
    """Bomb! waits on the stack, can be replaced and logs its outcome."""
    bomb = ref("bomb", BOMB_BANG)
    game = make_game(monkeypatch, hands=[(A, bomb)], monsters=(THE_DUKE_OF_FLIES,))
    duke = game.zones.monster_slots.get(0)
    offer(game, A, PlayLoot(bomb, game.monster_target(0)))
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 1)
    pass_cycle(game)
    assert len(game.stack.matching(kind=StackKind.ABILITY_DAMAGE)) == 1
    events = settle(game)
    assert duke.current_hp == 4
    (outcome,) = of_type(events, DamageOutcome)
    assert (outcome.prevented, outcome.committed) == (outcome.attempted, 0)


@PRODUCERS
def test_shield_and_cap_reduce_only_their_owner(monkeypatch, producer):
    yum, baby = ref("yum", YUM_HEART), ref("baby", DRY_BABY)
    game = make_game(monkeypatch, items=[(A, yum), (C, baby)])
    use(game, producer)
    offer(game, A, ActivateItem(yum.instance_id, PlayerTarget(A)))
    pass_cycle(game)  # the shield resolves above the producer
    resolve(game, producer, monkeypatch)
    settle(game)
    assert hit_points(game) == {A: 5, B: 2, C: 4}


@PRODUCERS
def test_cancelled_producer_deals_no_damage(monkeypatch, producer):
    bean = ref("bean", BUTTER_BEAN)
    game = make_game(monkeypatch, hands=[(A, bean)])
    use(game, producer)
    allow_loot_play(game, A)
    source = game.stack.top()
    offer(game, A, PlayLoot(bean, StackItemTarget(source.stack_id)))
    events = settle(game)
    assert hit_points(game) == {A: 5, B: 5, C: 5}
    assert not of_type(events, DamageOutcome)
    # Mama Mega destroys itself on resolution, so a cancelled one stays, tapped.
    owned = [item for item in game.state.get_player(B).items if item.card_ref == MAMA]
    assert [item.is_tapped for item in owned] == [producer is MAMA]


def test_off_turn_mama_mega_kill_rewards_the_active_player_once(monkeypatch):
    game = make_game(monkeypatch, monsters=(CLOTTY,))
    killed = game.zones.monster_slots.get(0).card_ref
    cents = {seat: game.state.get_player(seat).cents for seat in (A, B, C)}
    events = run(game, MAMA, monkeypatch)
    assert [event.card_ref for event in of_type(events, MonsterDied)] == [killed]
    assert len(of_type(events, MonsterRewardsGained)) == 1
    gained = {s: game.state.get_player(s).cents - cents[s] for s in (A, B, C)}
    assert gained == {A: 4, B: 0, C: 0}
    refill = game.zones.monster_slots.get(0)
    assert refill.card_ref != killed and refill.current_hp == refill.base_hp


@PRODUCERS
def test_group_damage_replays_identically(monkeypatch, producer):
    runs = []
    for _ in range(2):
        with monkeypatch.context() as patch:
            game = make_game(patch, hp=3, monsters=(MONSTRO, CLOTTY))
            runs.append((run(game, producer, patch), hit_points(game)))
    assert runs[0] == runs[1]


# ── Blank Rune only ──────────────────────────────────────────────────────────


def test_rune_damages_one_player_per_priority_round(monkeypatch):
    game = make_game(monkeypatch)
    use(game, RUNE)
    resolve(game, RUNE, monkeypatch)
    assert RUNE in game.zones.loot_discard.cards
    expected = {A: 5, B: 5, C: 5}
    for seat in (B, C, A):
        assert hit_points(game) == expected
        assert game.acting_seat == B  # the active player gets priority first
        events = pass_cycle(game).events
        (dealt,) = of_type(events, DamageDealt)
        assert (dealt.target_player_id, dealt.amount) == (seat, 3)
        expected[seat] = 2
    assert hit_points(game) == expected
    assert game.stack.empty()


def test_off_turn_rune_starts_with_its_controller(monkeypatch):
    game = make_game(monkeypatch)
    assert game.state.active_player_id == A
    allow_loot_play(game, B)
    offer(game, B, PlayLoot(RUNE))
    events = resolve(game, RUNE, monkeypatch) + settle(game)
    hits = [hit.target_player_id for hit in of_type(events, DamageDealt)]
    assert hits == [B, C, A]


def test_rune_does_not_kill_a_dead_player_again(monkeypatch):
    bomb = ref("bomb", BOMB_BANG)
    game = make_game(monkeypatch, hands=[(A, bomb)])
    complete_turn(game)
    reach_action(game)
    game.state.get_player(C).hp = 1
    allow_loot_play(game, A)
    offer(game, A, PlayLoot(bomb, PlayerTarget(C)))
    events = settle(game)
    assert [death.player_id for death in of_type(events, PlayerDied)] == [C]
    offer(game, B, PlayLoot(RUNE))
    events = resolve(game, RUNE, monkeypatch) + settle(game)
    assert not of_type(events, PlayerDied)
    assert hit_points(game) == {A: 2, B: 2, C: 0}


# ── Mama Mega only ───────────────────────────────────────────────────────────


def choose_monster(game, slot):
    """Answer the order decision with the monster in ``slot``."""
    decision = game.pending_decision
    command = ChooseTarget(decision.decision_id, game.monster_target(slot))
    return game.step(command, actor=decision.owner_id)


def test_mama_mega_controller_orders_the_monsters(monkeypatch):
    """Each: the ability's controller chooses the order of the monsters."""
    game = make_game(monkeypatch, monsters=(MONSTRO, CLOTTY, THE_DUKE_OF_FLIES))
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)  # the Duke prevents nothing
    use(game, MAMA)
    resolve(game, MAMA, monkeypatch, face=6)
    before = hit_points(game)
    choose_monster(game, 2)
    offered = [c.target.slot_index for c in game.legal_commands(actor=B)]
    assert offered == [0, 1]
    assert game.stack.empty()  # nothing is stacked until the order is complete
    choose_monster(game, 0)
    assert game.pending_decision is None  # the last monster needs no choice
    assert hit_points(game) == before
    assert len(game.stack.matching(kind=StackKind.ABILITY_DAMAGE)) == 6
    dealt = of_type(settle(game), DamageDealt)
    slots = [hit.target_monster_slot for hit in dealt[:3]]
    assert slots == [2, 0, 1]
    assert [hit.target_player_id for hit in dealt[3:]] == [B, C, A]


def test_monster_order_rejects_other_seats_and_invalid_choices(monkeypatch):
    game = make_game(monkeypatch, monsters=(MONSTRO, CLOTTY))
    use(game, MAMA)
    resolve(game, MAMA, monkeypatch)
    decision = game.pending_decision
    assert decision.owner_id == B
    assert not decision.optional
    for seat in (A, C):
        assert game.observe(seat).decision is None
        assert game.get_legal_actions(actor=seat) == []

    def snapshot():
        return deepcopy(
            (
                game.state,
                game.stack.items(),
                game.pending_decision,
                game.zones.monster_slots.slots,
                tuple(game.log.events),
                game.rng._r.getstate(),
            )
        )

    before = snapshot()
    choice = ChooseTarget(decision.decision_id, decision.candidates[0])
    target = choice.target
    stale = replace(target, zone_entry_id=f"{target.zone_entry_id}-gone")
    rejected = [
        (choice, A),
        (choice, C),
        (choice, None),
        (replace(choice, decision_id=decision.decision_id + 1), B),
        (replace(choice, target=PlayerTarget(A)), B),
        (replace(choice, target=stale), B),
        (DeclineDecision(decision.decision_id), B),
        (PassPriority(), B),
    ]
    for command, actor in rejected:
        with pytest.raises(ValueError):
            game.step(command, actor=actor)
        assert snapshot() == before
    game.step(choice, actor=B)
    with pytest.raises(ValueError):
        game.step(choice, actor=B)  # an answered decision cannot be reused
    settle(game)
    assert hit_points(game) == {A: 2, B: 2, C: 2}


def test_mama_mega_monsters_die_and_pay_before_players_take_damage(monkeypatch):
    """Maintainer ruling: the monster half resolves before the player half."""
    game = make_game(monkeypatch, hp=3, monsters=(CLOTTY,))
    events = run(game, MAMA, monkeypatch)
    paid = next(
        n for n, event in enumerate(events) if isinstance(event, MonsterRewardsGained)
    )
    player_hits = [
        n
        for n, event in enumerate(events)
        if isinstance(event, DamageDealt) and event.target_player_id
    ]
    assert len(player_hits) == 3
    assert paid < player_hits[0]


def test_mama_mega_damages_one_recipient_per_priority_round(monkeypatch):
    game = make_game(monkeypatch)
    monster = game.zones.monster_slots.get(0)
    use(game, MAMA)
    resolve(game, MAMA, monkeypatch)
    expected = {A: 5, B: 5, C: 5}
    monster_hp = monster.current_hp
    for seat in (None, B, C, A):
        assert (hit_points(game), monster.current_hp) == (expected, monster_hp)
        assert game.acting_seat == A  # the active player gets priority first
        (dealt,) = of_type(pass_cycle(game).events, DamageDealt)
        assert (dealt.target_player_id, dealt.amount) == (seat, 3)
        if seat is None:
            monster_hp -= 3
        else:
            expected[seat] = 2
    assert (hit_points(game), monster.current_hp) == (expected, monster_hp)
    assert game.stack.empty()


def test_mama_mega_skips_a_monster_that_is_already_dying(monkeypatch):
    bomb = ref("bomb", BOMB_BANG)
    game = make_game(monkeypatch, hands=[(A, bomb)], monsters=(MONSTRO, CLOTTY))
    dying, other = (game.zones.monster_slots.get(slot) for slot in (0, 1))
    dying.current_hp = 1
    offer(game, A, PlayLoot(bomb, game.monster_target(0)))
    pass_cycle(game)
    pass_cycle(game)
    assert game.stack.top().metadata.kind is StackKind.DEATH
    offer(game, B, ActivateItem(MAMA.instance_id))
    events = list(pass_cycle(game).events)
    assert game.pending_decision is None  # only one living monster is left
    events += settle(game)
    hits = [hit for hit in of_type(events, DamageDealt) if not hit.target_player_id]
    assert [hit.target_card_ref for hit in hits] == [other.card_ref]
    died = [event.card_ref for event in of_type(events, MonsterDied)]
    assert died.count(dying.card_ref) == 1


@pytest.mark.parametrize("field", ["tap_effect", "activations"])
def test_group_damage_without_source_destruction_is_rejected_at_load(tmp_path, field):
    effect = {"type": "aoe_damage", "amount": 3}
    entry = {"name": "Broken", "tap_effect": effect}
    if field == "activations":
        costs = [{"type": "tap_source"}]
        ability = {"ability_id": "blast", "costs": costs, "effect": effect}
        entry = {"name": "Broken", "activations": [ability]}
    path = tmp_path / "treasures.yaml"
    path.write_text(yaml.safe_dump({"BROKEN": entry}), encoding="utf-8")
    with pytest.raises(ValueError, match="destroys its source"):
        _load_registry(path)


def test_mama_mega_skips_an_event_and_the_monster_it_covers(monkeypatch):
    game = make_game(monkeypatch, monsters=(MONSTRO, CLOTTY), spare=CURSED_CHEST)
    covered, other = (game.zones.monster_slots.get(slot) for slot in (0, 1))
    choose_attack(game, AttackMonsterDeck())
    game.step(PlaceRevealedMonster(0), actor=A)
    assert game.zones.monster_slots.get(0).is_event
    offer(game, B, ActivateItem(MAMA.instance_id))
    events = list(pass_cycle(game).events)
    assert game.pending_decision is None  # only one monster is left to order
    monkeypatch.setattr(RNG, "roll_d6", lambda self: 6)
    while game.stack.matching(kind=StackKind.ABILITY_DAMAGE):
        events += pass_cycle(game).events
    hits = [hit for hit in of_type(events, DamageDealt) if not hit.target_player_id]
    assert [hit.target_card_ref for hit in hits] == [other.card_ref]
    assert covered.current_hp == covered.base_hp
