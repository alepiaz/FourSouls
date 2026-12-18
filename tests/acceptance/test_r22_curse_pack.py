"""R22 curse pack: Base Game V2 curses through public commands.

Printed card text (Base Game V2, maintainer-supplied card images):
- Curse of Amnesia: "At the end of your turn, discard 2 loot cards."
- Curse of Pain: "At the start of your turn, take 1 damage."
- Curse of Loss: "When you die, destroy a soul you control."
Each curse also reads: "-Curse- (When this enters play, give this to a
player. When they die, they put this into discard.)"
"""

from dataclasses import asdict, replace

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import GOLD_BOMB_BANG_BANG, LOOT_COIN
from foursouls.cards.monsters import FLY, MONSTRO, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CardDiscarded,
    CardDrawn,
    DamageDealt,
    DeathPenaltyPaid,
    DestructionCommitted,
    EventEntered,
    PlayerDied,
    StackItemPushed,
    TurnEnded,
    TurnEnding,
    TurnStarted,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonsterDeck,
    ChooseTarget,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind, StackSourceKind
from foursouls.model.target import HandCardTarget, PlayerTarget, SoulTarget
from foursouls.rulesets.common.curses import CurseMovement
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import choose_attack, complete_turn, pass_cycle, reach_action

A, B = PlayerId("P1"), PlayerId("P2")
AMNESIA = CardId("CURSE_OF_AMNESIA")
PAIN = CardId("CURSE_OF_PAIN")
LOSS = CardId("CURSE_OF_LOSS")
PACK = (AMNESIA, PAIN, LOSS)
# The fallback title matches the official card-page headings ("Curse Of ...").
NAMES = {AMNESIA: "Curse Of Amnesia", PAIN: "Curse Of Pain", LOSS: "Curse Of Loss"}
PRINTED = {
    AMNESIA: "curse_of_amnesia_discard_loot",
    PAIN: "curse_of_pain_damage",
    LOSS: "curse_of_loss_destroy_soul",
}
# A physical ID shaped like the dealt cards', so the scan can catch a leak.
CURSE_INSTANCE = InstanceId("monster-90")


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _step(game, command, actor=None):
    actor = actor or game.acting_seat
    assert command in game.legal_commands(actor=actor)
    return game.step(command, actor=actor).events


def _snapshot(game):
    """Everything a rejected command must leave untouched."""
    zones = game.zones
    return (
        game.rng._r.getstate(),
        asdict(game.state),
        tuple(game.log.events),
        tuple((item.stack_id, item.label) for item in game.stack.items()),
        game.pending_decision,
        game.priority.current(),
        frozenset(game.priority.passed),
        game.zone_identities.active_bindings(),
        tuple(physical_locations(game)),
        tuple(
            (sub.subscription_id, sub.ability.instance_id)
            for event_type in (EventEntered, TurnStarted, TurnEnding, PlayerDied)
            for sub in game.event_dispatcher.subscriptions_for(event_type)
        ),
        len(zones.monster_discard.cards),
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _subscriptions(game, curse):
    return sorted(
        (entry.ability.definition.ability_id, entry.ability.controller_id)
        for event_type in (EventEntered, TurnStarted, TurnEnding, PlayerDied)
        for entry in game.event_dispatcher.subscriptions_for(event_type)
        if entry.ability.source.card_ref == curse
    )


def _locations(game, curse):
    return [where for where, ref in physical_locations(game) if ref == curse]


def _presentation(game, viewer, *, debug=False):
    view = game.observe(viewer)
    return "\n".join(
        (
            render_board(view, debug=debug),
            render_events(view.events, debug=debug),
            *menu_labels(build_menu(view, debug=debug)),
        )
    )


def _public(game, viewer):
    text = _presentation(game, viewer)
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    return text


def _reveal(card, *, hp=(2, 2), souls=0, loot=GOLD_BOMB_BANG_BANG, hand_size=3):
    """Reveal the curse from an attack on the monster deck.

    With seed 0 and this two-card monster deck, the curse is on top and the
    Fly fills the only slot, as in the R22.1 lifecycle acceptance.
    """
    first, second = PlayerState(A, hp[0], hp[0]), PlayerState(B, hp[1], hp[1])
    second.souls.extend(_ref(f"soul-{n}", MONSTRO) for n in range(souls))
    curse = CardRef(CURSE_INSTANCE, card)
    game = setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"loot-{n}", loot) for n in range(12)],
        treasure_cards=[],
        monster_cards=[_ref("monster-0", FLY), curse],
        rng=RNG(seed=0),
        starting_hand_size=hand_size,
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    choose_attack(game, AttackMonsterDeck())
    _step(game, PlaceRevealedMonster(0))
    assert game.stack.top().context.ability_id == "curse_entry"
    pass_cycle(game)
    return game, curse


def _give(game, curse, recipient):
    decision = game.pending_decision
    assert decision.owner_id == A
    command = ChooseTarget(decision.decision_id, PlayerTarget(recipient))
    assert command in game.legal_commands(actor=A)
    _step(game, command, A)
    assert game.state.get_player(recipient).curses == [curse]


def _curse_game(card, recipient=B, **kwargs):
    game, curse = _reveal(card, **kwargs)
    _give(game, curse, recipient)
    return game, curse


def _settle(game):
    """Pass priority and answer the remaining choices until the stack is empty."""
    events = []
    for _ in range(30):
        decision = game.pending_decision
        if decision is not None:
            command = game.legal_commands(actor=decision.owner_id)[0]
            events += game.step(command, actor=decision.owner_id).events
        elif game.stack.empty():
            break
        else:
            events += pass_cycle(game).events
    assert game.stack.empty() and game.pending_decision is None
    return events


def _kill(game, victim):
    """The active player bombs the victim, then every window is passed."""
    bomb = next(
        card
        for card in game.state.get_player(A).hand
        if card.card_id == GOLD_BOMB_BANG_BANG
    )
    events = list(_step(game, PlayLoot(card_ref=bomb, target=PlayerTarget(victim)), A))
    return events + _settle(game)


def _pushed(events, ability_id):
    return [
        e for e in events if isinstance(e, StackItemPushed) and ability_id in e.label
    ]


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


@pytest.mark.parametrize("card", PACK)
def test_pack_card_is_a_registered_curse_outside_the_default_demo(card):
    definition = get_monster_def(card)
    assert definition.is_curse and definition.is_event
    assert [ability.ability_id for ability in definition.abilities] == [PRINTED[card]]
    assert pretty_name(card) == NAMES[card]
    for seed in (0, 1):
        assert card not in _demo_card_ids(build_demo_game(seed=seed))


@pytest.mark.parametrize("recipient", [A, B])
@pytest.mark.parametrize("card", PACK)
def test_entry_gives_the_curse_to_the_chosen_player_once(card, recipient):
    game, curse = _reveal(card)
    decision = game.pending_decision
    assert decision.owner_id == A
    assert _locations(game, curse) == ["monster_slots[0]"]
    # Only curse entry listens while the curse waits in the slot.
    assert _subscriptions(game, curse) == [("curse_entry", A)]
    text = _public(game, A)
    assert f"1. {NAMES[card]} [event]" in text  # 1-based slot position
    debug = _presentation(game, A, debug=True)
    assert str(card) in debug and RAW_IDENTIFIER.findall(debug)

    command = ChooseTarget(decision.decision_id, PlayerTarget(recipient))
    assert game.legal_commands(actor=B) == []
    _rejected(game, command, B)
    _rejected(game, replace(command, decision_id=decision.decision_id + 1), A)

    _step(game, command, A)
    other = B if recipient == A else A
    assert game.state.get_player(recipient).curses == [curse]
    assert game.state.get_player(other).curses == []
    assert _locations(game, curse) == [f"{recipient}.curses[0]"]
    assert game.zones.monster_slots.get(0).card_ref.card_id == FLY
    assert curse not in game.zones.monster_discard.cards
    assert _subscriptions(game, curse) == sorted(
        [(PRINTED[card], recipient), ("curse_discard", recipient)]
    )
    assert game.zone_identities.active_source(curse, zone="curse") is not None
    for viewer in (A, B):
        text = _public(game, viewer)
        assert f"Curses: {NAMES[card]}" in text
    game.assert_card_conservation()


@pytest.mark.parametrize("card", PACK)
def test_transfer_rebinds_the_curse_to_a_fresh_incarnation(card):
    game, curse = _curse_game(card, B)
    old = game.zone_identities.active_source(curse, zone="curse")
    transfer = CurseMovement(game, old, A)
    assert transfer.validate(game.state)
    transfer.apply(game.state)
    assert game.state.get_player(A).curses == [curse]
    assert game.state.get_player(B).curses == []
    assert len(_locations(game, curse)) == 1
    assert not transfer.validate(game.state)
    assert game.zone_identities.active_source(curse, zone="curse") != old
    assert _subscriptions(game, curse) == sorted(
        [(PRINTED[card], A), ("curse_discard", A)]
    )
    game.assert_card_conservation()


@pytest.mark.parametrize("recipient", [A, B])
@pytest.mark.parametrize("card", PACK)
def test_owner_death_discards_the_curse_once_and_unsubscribes(card, recipient):
    # Curse of Loss with an empty soul area destroys nothing and still leaves.
    game, curse = _curse_game(card, recipient)
    events = _kill(game, recipient)

    assert [e.player_id for e in events if isinstance(e, PlayerDied)] == [recipient]
    assert any(isinstance(e, DeathPenaltyPaid) for e in events)
    assert not any(isinstance(e, DestructionCommitted) for e in events)
    assert game.state.get_player(recipient).curses == []
    assert game.zones.monster_discard.cards.count(curse) == 1
    assert len(_locations(game, curse)) == 1
    assert _subscriptions(game, curse) == []
    assert game.zone_identities.active_source(curse, zone="curse") is None
    for viewer in (A, B):
        _public(game, viewer)
    game.assert_card_conservation()


def _to_owner_end(game):
    """Finish A's turn, then let B reach its action phase and declare the end."""
    complete_turn(game)
    reach_action(game)
    assert game.state.active_player_id == B
    return list(_step(game, EndTurn(), B))


def test_amnesia_discards_two_loot_cards_chosen_by_its_owner_at_their_end():
    game, curse = _curse_game(AMNESIA, B)
    owner = game.state.get_player(B)
    # A's own end phase does not trigger B's curse.
    events = list(complete_turn(game).events)
    assert not _pushed(events, PRINTED[AMNESIA])
    reach_action(game)
    events = list(_step(game, EndTurn(), B))
    for _ in range(4):
        if game.pending_decision is not None:
            break
        events += pass_cycle(game).events
    assert [type(e) for e in events if isinstance(e, (TurnEnding, TurnEnded))] == [
        TurnEnding
    ]
    (pushed,) = _pushed(events, PRINTED[AMNESIA])
    assert pushed.controller_id == B

    hand = tuple(owner.hand)
    assert len(hand) == 4
    discarded = []
    for remaining in (hand, tuple(c for c in hand if c != hand[1])):
        decision = game.pending_decision
        assert decision.owner_id == B
        assert game.observe(B).decision is not None
        assert game.observe(A).decision is None
        assert game.legal_commands(actor=A) == []
        offered = game.legal_commands(actor=B)
        assert offered == [
            ChooseTarget(decision.decision_id, HandCardTarget(B, card))
            for card in remaining
        ]
        choice = offered[1]
        _rejected(game, choice, A)
        _rejected(game, replace(choice, decision_id=decision.decision_id + 1), B)
        _public(game, B)
        _public(game, A)
        events += _step(game, choice, B)
        discarded.append(choice.target.card_ref)

    events += pass_cycle(game).events
    assert game.state.active_player_id == A
    assert tuple(owner.hand) == tuple(c for c in hand if c not in discarded)
    assert game.zones.loot_discard.cards[-2:] == discarded
    drops = [e for e in events if isinstance(e, CardDiscarded)]
    assert [(e.player_id, e.zone) for e in drops] == [(B, "loot_discard")] * 2
    ending = next(i for i, e in enumerate(events) if isinstance(e, TurnEnded))
    assert all(events.index(e) < ending for e in drops)
    assert owner.curses == [curse]
    game.assert_card_conservation()


@pytest.mark.parametrize("spend", [False, True])
def test_amnesia_discards_what_is_left_when_fewer_than_two(spend):
    # No starting hand: B holds only its start-of-turn loot draw.
    game, curse = _curse_game(AMNESIA, B, loot=LOOT_COIN, hand_size=0)
    owner = game.state.get_player(B)
    complete_turn(game)
    reach_action(game)
    assert len(owner.hand) == 1
    if spend:
        _step(game, PlayLoot(card_ref=owner.hand[0]), B)
        pass_cycle(game)
        assert owner.hand == []
    kept = tuple(owner.hand)
    events = list(_step(game, EndTurn(), B))
    decisions = 0
    for _ in range(8):
        decision = game.pending_decision
        if decision is not None:
            decisions += 1
            assert decision.owner_id == B
            events += _step(game, game.legal_commands(actor=B)[0], B)
        elif game.state.active_player_id == A:
            break
        else:
            events += pass_cycle(game).events
    assert _pushed(events, PRINTED[AMNESIA])
    assert decisions == len(kept)
    assert owner.hand == []
    assert [e.player_id for e in events if isinstance(e, CardDiscarded)] == [B] * len(
        kept
    )
    assert all(card in game.zones.loot_discard.cards for card in kept)
    game.assert_card_conservation()


def test_pain_damages_its_owner_at_the_start_of_their_turn_before_the_loot_draw():
    game, curse = _curse_game(PAIN, B, hp=(2, 3))
    owner = game.state.get_player(B)
    events = list(complete_turn(game).events)
    assert game.state.active_player_id == B and game.state.phase is Phase.START
    trigger = game.stack.top()
    assert trigger.context.ability_id == PRINTED[PAIN]
    assert trigger.controller_id == B
    assert trigger.metadata.source_ref == curse
    assert game.priority.current() == B
    _rejected(game, PassPriority(), A)
    text = _public(game, A)
    assert NAMES[PAIN] in text

    events += pass_cycle(game).events
    damage = game.stack.top()
    assert damage.metadata.kind is StackKind.ABILITY_DAMAGE
    assert damage.metadata.source_kind is StackSourceKind.MONSTER
    assert damage.metadata.source_ref == curse
    assert owner.hp == 3
    for _ in range(4):
        if game.state.phase is Phase.ACTION:
            break
        events += pass_cycle(game).events
    assert owner.hp == 2
    (dealt,) = [e for e in events if isinstance(e, DamageDealt)]
    assert dealt.source_card_ref == curse and dealt.amount == 1
    order = [
        type(e)
        for e in events
        if isinstance(e, (TurnStarted, DamageDealt))
        or (isinstance(e, CardDrawn) and e.player_id == B)
    ]
    assert order[-3:] == [TurnStarted, DamageDealt, CardDrawn]
    _public(game, A)
    _public(game, B)

    # B's own end and A's next start do not trigger the curse again.
    events = list(complete_turn(game).events)
    events += pass_cycle(game).events
    assert not _pushed(events, PRINTED[PAIN])
    assert owner.hp == 3
    game.assert_card_conservation()


def test_lethal_pain_kills_its_owner_at_start_and_the_curse_leaves_once():
    game, curse = _curse_game(PAIN, B, hp=(2, 1))
    complete_turn(game)
    assert game.stack.top().context.ability_id == PRINTED[PAIN]
    events = _settle(game)

    assert [e.player_id for e in events if isinstance(e, PlayerDied)] == [B]
    assert any(isinstance(e, DeathPenaltyPaid) for e in events)
    assert game.state.get_player(B).curses == []
    assert game.zones.monster_discard.cards.count(curse) == 1
    assert _subscriptions(game, curse) == []
    # The active player's death ends the turn instead of the action phase.
    for _ in range(6):
        if game.state.active_player_id == A:
            break
        events += pass_cycle(game).events
    assert game.state.active_player_id == A
    game.assert_card_conservation()


def test_loss_soul_choice_rejects_another_seat_and_a_stale_decision():
    game, curse = _curse_game(LOSS, B, souls=2)
    owner = game.state.get_player(B)
    souls = tuple(owner.souls)
    bomb = next(c for c in game.state.get_player(A).hand)
    _step(game, PlayLoot(card_ref=bomb, target=PlayerTarget(B)), A)
    for _ in range(12):
        decision = game.pending_decision
        if decision is not None and decision.kind is not DecisionKind.TRIGGER_ORDER:
            break
        if decision is not None:
            _step(game, game.legal_commands(actor=decision.owner_id)[0], B)
        else:
            pass_cycle(game)
    decision = game.pending_decision
    assert decision.owner_id == B
    offered = game.legal_commands(actor=B)
    assert all(isinstance(c.target, SoulTarget) for c in offered)
    assert [(c.target.player_id, c.target.card_ref) for c in offered] == [
        (B, soul) for soul in souls
    ]
    assert game.legal_commands(actor=A) == []
    _rejected(game, offered[1], A)
    _rejected(game, replace(offered[1], decision_id=decision.decision_id + 1), B)
    _public(game, A)
    _public(game, B)

    events = list(_step(game, offered[1], B))
    events += _settle(game)
    destroyed = [e.card_ref for e in events if isinstance(e, DestructionCommitted)]
    assert destroyed == [souls[1]]
    assert owner.souls == [souls[0]]
    assert game.zones.monster_discard.cards.count(curse) == 1
    assert _subscriptions(game, curse) == []
    game.assert_card_conservation()


def _replay_run(card, recorded=None):
    """Grant the curse to B, then let the combat policy drive both seats."""
    game, curse = _fresh(card)
    commands, events = [], []

    def submit(command, actor=None):
        actor = actor or game.acting_seat
        commands.append((actor, command))
        result = game.step(command, actor=actor)
        events.extend(result.events)
        game.assert_card_conservation()
        return result

    if recorded is None:
        _drive_entry(game, curse, submit)
        for _ in range(400):
            if game.game_over:
                break
            actor = game.acting_seat
            submit(choose_command(game.observe(actor)), actor)
    else:
        for actor, command in recorded:
            submit(command, actor)
    fingerprint = (
        tuple(repr(e) for e in events),
        repr(asdict(game.state)),
        game.rng._r.getstate(),
        tuple(physical_locations(game)),
    )
    return commands, fingerprint, events


def _fresh(card):
    # B starts at 1 HP so that the policy game also reaches its death.
    first, second = PlayerState(A, 2, 2), PlayerState(B, 1, 1)
    second.souls.append(_ref("soul-0", MONSTRO))
    curse = CardRef(CURSE_INSTANCE, card)
    game = setup_game(
        GameState.from_players([first, second]),
        loot_cards=[
            _ref(f"loot-{n}", GOLD_BOMB_BANG_BANG if n % 2 else LOOT_COIN)
            for n in range(16)
        ],
        treasure_cards=[],
        monster_cards=[_ref("monster-0", FLY), curse],
        rng=RNG(seed=0),
        monster_slot_count=1,
        check_conservation=True,
    )
    return game, curse


def _drive_entry(game, curse, submit):
    for _ in range(20):
        if game.state.phase is Phase.ACTION:
            break
        pass_cycle(game, submit)
    choose_attack(game, AttackMonsterDeck(), submit=submit)
    submit(PlaceRevealedMonster(0))
    pass_cycle(game, submit)
    decision = game.pending_decision
    assert decision.owner_id == A
    submit(ChooseTarget(decision.decision_id, PlayerTarget(B)), A)
    assert game.state.get_player(B).curses == [curse]


@pytest.mark.parametrize("card", PACK)
def test_curse_games_replay_identically(card):
    commands, first, events = _replay_run(card)
    assert len(commands) > 50
    assert _pushed(events, PRINTED[card])
    _, second, _ = _replay_run(card, list(commands))
    assert second == first
