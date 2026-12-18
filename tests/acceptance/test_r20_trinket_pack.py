"""R20 Trinket pack: Base Game V2 Trinkets through public commands.

Card text (Base Game V2):
- Cain's Eye, Golden Horseshoe, Purple Heart: "At the start of your turn, look
  at the top card of the loot / treasure / monster deck. You may put it on the
  bottom."
- Curved Horn: "You have +1 ATK for your first attack roll each turn."
- Bloody Penny: "Each time a player dies, before paying penalties, loot 1."
"""

from dataclasses import asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards import loot
from foursouls.cards.loot import BOMB_BANG, BUTTER_BEAN, LOOT_COIN
from foursouls.cards.monsters import CLOTTY, FLY, MONSTRO, SPIDER
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY, GODHEAD, LUCKY_FOOT, MEAT_BANG
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.events import (
    CardDrawn,
    CombatRollResult,
    DamageDealt,
    DeathPenaltyPaid,
    PileObserved,
    PlayerDied,
    StackItemCancelled,
    TurnStarted,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import PileCardTarget, PlayerTarget, StackItemTarget
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    complete_turn,
    pass_cycle,
    place_die,
    reach_action,
)

A, B = PlayerId("A"), PlayerId("B")
CAINS_EYE = CardId("CAINS_EYE")
GOLDEN_HORSESHOE = CardId("GOLDEN_HORSESHOE")
PURPLE_HEART = CardId("PURPLE_HEART")
CURVED_HORN = CardId("CURVED_HORN")
BLOODY_PENNY = CardId("BLOODY_PENNY")
PACK = (CAINS_EYE, GOLDEN_HORSESHOE, PURPLE_HEART, CURVED_HORN, BLOODY_PENNY)
LOOKS = {CAINS_EYE: "loot", GOLDEN_HORSESHOE: "treasure", PURPLE_HEART: "monster"}
NAMES = {
    CAINS_EYE: "Cain's Eye",
    GOLDEN_HORSESHOE: "Golden Horseshoe",
    PURPLE_HEART: "Purple Heart",
    CURVED_HORN: "Curved Horn",
    BLOODY_PENNY: "Bloody Penny",
}


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _game(
    *,
    hand=(),
    opponent=(),
    treasures=(GODHEAD, LUCKY_FOOT, MEAT_BANG, DRY_BABY),
    monsters=(FLY, CLOTTY, SPIDER),
    hp=3,
    seed=20,
):
    first, second = PlayerState(A, hp, hp), PlayerState(B, hp, hp)
    first.hand.extend(hand)
    second.hand.extend(opponent)
    game = setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"deck-{n}", LOOT_COIN) for n in range(8)],
        treasure_cards=[_ref(f"treasure-{n}", c) for n, c in enumerate(treasures)],
        monster_cards=[_ref(f"monster-{n}", c) for n, c in enumerate(monsters)],
        rng=RNG(seed),
        starting_hand_size=0,
        shop_size=1,
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    return game


def _step(game, command, actor=None):
    actor = actor or game.acting_seat
    assert command in game.legal_commands(actor=actor)
    return game.step(command, actor=actor).events


def _enter(game, card):
    _step(game, PlayLoot(card), A)
    return pass_cycle(game).events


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
        tuple(
            tuple(pile.cards)
            for pile in (
                zones.loot_deck,
                zones.loot_discard,
                zones.treasure_deck,
                zones.treasure_discard,
                zones.monster_deck,
                zones.monster_discard,
            )
        ),
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _subscribed(game, card):
    return [
        entry.ability.definition.ability_id
        for event_type in (TurnStarted, PlayerDied)
        for entry in game.event_dispatcher.subscriptions_for(event_type)
        if entry.ability.source.card_ref == card
    ]


def _finish_death(game):
    """Pass priority and answer penalty choices until a death penalty is paid."""
    events = []
    for _ in range(12):
        decision = game.pending_decision
        if decision is not None:
            assert decision.kind is DecisionKind.DEATH_PENALTY
            command = game.legal_commands(actor=decision.owner_id)[0]
            events += game.step(command, actor=decision.owner_id).events
        elif game.stack.empty():
            break
        else:
            events += pass_cycle(game).events
        if any(isinstance(e, DeathPenaltyPaid) for e in events) and game.stack.empty():
            break
    return events


def _to_own_start(game):
    """Finish A's turn and B's turn; stop in A's start phase."""
    complete_turn(game)
    reach_action(game)
    complete_turn(game)
    assert game.state.active_player_id == A
    assert game.state.phase is Phase.START


def _presentation(game, viewer, *, debug=False):
    view = game.observe(viewer)
    return "\n".join(
        (
            render_board(view, debug=debug),
            render_events(view.events, debug=debug),
            *menu_labels(build_menu(view, debug=debug)),
        )
    )


def _all_card_ids(game):
    zones = game.zones
    cards = [
        card
        for kind in ("loot", "treasure", "monster")
        for pile in zones.piles(kind)
        for card in pile.cards
    ]
    cards += [zones.shop_slots.get(i) for i in zones.shop_slots.filled_indices()]
    cards += [
        zones.monster_slots.get(i).card_ref
        for i in zones.monster_slots.filled_indices()
    ]
    for player in game.state.players.values():
        cards += [*player.hand, *(item.card_ref for item in player.items)]
    return {card.card_id for card in cards}


@pytest.mark.parametrize("card", PACK)
def test_pack_card_is_a_registered_trinket_outside_the_default_demo(card):
    definition = loot._LOOT_REGISTRY[card]
    assert definition.is_trinket
    assert definition.make_effect is None
    assert len(definition.abilities) == 1
    assert pretty_name(card) == NAMES[card]
    for seed in (0, 1):
        assert card not in _all_card_ids(build_demo_game(seed=seed))


@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("card", PACK)
def test_trinket_resolves_into_play_or_is_cancelled_to_loot(card, cancelled):
    trinket = _ref("trinket", card)
    bean = _ref("bean", BUTTER_BEAN)
    game = _game(hand=(trinket,), opponent=(bean,))
    game.state.turn_flags.extra_loot_plays[str(B)] = 1

    _step(game, PlayLoot(trinket), A)
    pending = game.stack.top()
    events = list(_step(game, PassPriority(), A))
    if cancelled:
        events += _step(game, PlayLoot(bean, StackItemTarget(pending.stack_id)), B)
        events += pass_cycle(game).events
    else:
        events += _step(game, PassPriority(), B)

    player = game.state.get_player(A)
    assert game.stack.empty()
    if cancelled:
        assert any(isinstance(e, StackItemCancelled) for e in events)
        assert player.items == []
        assert trinket in game.zones.loot_discard.cards
        assert game.zone_identities.active_source(trinket, zone="item") is None
        assert _subscribed(game, trinket) == []
    else:
        assert [item.card_ref for item in player.items] == [trinket]
        assert trinket not in game.zones.loot_discard.cards
        assert game.zones.origins[trinket.instance_id] == "loot"
        assert game.zone_identities.active_source(trinket, zone="item") is not None
        abilities = [a.ability_id for a in loot._LOOT_REGISTRY[card].abilities]
        triggered = [a for a in abilities if not a.startswith("curved_horn")]
        assert _subscribed(game, trinket) == triggered
        opponent_view = game.observe(B)
        assert [c.ref for c in opponent_view.players[0].items] == [trinket]
        text = _presentation(game, B)
        assert NAMES[card] in text
        assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    game.assert_card_conservation()


@pytest.mark.parametrize("card", PACK)
def test_other_seat_and_invalid_target_cannot_play_the_trinket(card):
    # A physical ID shaped like the dealt cards', so the scan can catch a leak.
    trinket = _ref("loot-90", card)
    game = _game(hand=(trinket,))
    text = _presentation(game, A)
    assert NAMES[card] in text
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    assert "loot-90" in _presentation(game, A, debug=True)
    _rejected(game, PlayLoot(trinket), B)
    _rejected(game, PlayLoot(trinket, PlayerTarget(B)), A)
    assert trinket in game.state.get_player(A).hand
    game.assert_card_conservation()


@pytest.mark.parametrize("card", PACK)
def test_destroyed_trinket_returns_to_loot_discard_and_unsubscribes(card):
    trinket, bomb = _ref("trinket", card), _ref("bomb", BOMB_BANG)
    game = _game(hand=(trinket, bomb))
    game.state.turn_flags.loot_plays_allowed = 2
    _enter(game, trinket)
    game.state.get_player(A).hp = 1

    events = list(_step(game, PlayLoot(bomb, PlayerTarget(A)), A))
    events += _finish_death(game)

    (penalty,) = [e for e in events if isinstance(e, DeathPenaltyPaid)]
    assert penalty.item_destroyed == trinket
    assert game.state.get_player(A).items == []
    assert trinket in game.zones.loot_discard.cards
    assert trinket not in game.zones.treasure_discard.cards
    assert game.zone_identities.active_source(trinket, zone="item") is None
    assert _subscribed(game, trinket) == []
    if card == BLOODY_PENNY:
        # Its own controller's death still loots before the penalty.
        kinds = [
            type(e) for e in events if isinstance(e, (CardDrawn, DeathPenaltyPaid))
        ]
        assert kinds == [CardDrawn, DeathPenaltyPaid]
    game.assert_card_conservation()


@pytest.mark.parametrize("bottom", [False, True])
@pytest.mark.parametrize("card", tuple(LOOKS))
def test_start_trinket_privately_offers_its_deck_top(card, bottom):
    deck_kind = LOOKS[card]
    trinket = _ref("trinket", card)
    game = _game(hand=(trinket,))
    _enter(game, trinket)
    _to_own_start(game)

    deck, discard = game.zones.piles(deck_kind)
    before, discarded = tuple(deck.cards), tuple(discard.cards)
    top = before[-1]
    pass_cycle(game)
    decision = game.pending_decision
    assert decision is not None and decision.owner_id == A
    assert game.observe(B).decision is None
    observed = [e for e in game.observe(A).events if isinstance(e, PileObserved)]
    assert [(e.deck, e.cards) for e in observed] == [(deck_kind, (top,))]
    assert not any(isinstance(e, PileObserved) for e in game.observe(B).events)

    choose = ChooseTarget(
        decision.decision_id, PileCardTarget(deck_kind, "deck", 0, top)
    )
    decline = DeclineDecision(decision.decision_id)
    assert set(game.legal_commands(actor=A)) == {choose, decline}
    _rejected(game, choose, B)
    _rejected(game, decline, B)
    if len(before) > 1:
        stale = PileCardTarget(deck_kind, "deck", 0, before[-2])
        _rejected(game, ChooseTarget(decision.decision_id, stale), A)

    text = _presentation(game, A)
    assert f"{pretty_name(top.card_id)} (position 1)" in text
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    assert RAW_IDENTIFIER.findall(_presentation(game, A, debug=True))

    _step(game, choose if bottom else decline, A)
    expected = (top, *before[:-1]) if bottom else before
    assert tuple(deck.cards) == expected
    assert tuple(discard.cards) == discarded
    reach_action(game)
    game.assert_card_conservation()


def test_three_start_trinkets_resolve_in_the_controllers_chosen_order():
    cards = [_ref(f"trinket-{n}", card) for n, card in enumerate(LOOKS)]
    game = _game(hand=cards)
    game.state.turn_flags.loot_plays_allowed = 3
    for card in cards:
        _enter(game, card)
    _to_own_start(game)

    decision = game.pending_decision
    assert decision.kind is DecisionKind.TRIGGER_ORDER and decision.owner_id == A
    assert game.legal_commands(actor=B) == []
    first = game.legal_commands(actor=A)[0]
    _rejected(game, first, B)
    # Stack Cain's Eye first and Golden Horseshoe second: Purple Heart resolves first.
    _step(game, first, A)
    _step(game, game.legal_commands(actor=A)[0], A)

    tops = {kind: game.zones.piles(kind)[0].cards[-1] for kind in LOOKS.values()}
    order = []
    for _ in range(12):
        if game.pending_decision is not None:
            (choose,) = [
                c for c in game.legal_commands(actor=A) if isinstance(c, ChooseTarget)
            ]
            _step(game, choose, A)
        elif game.stack.empty():
            break
        else:
            order += [
                e.deck for e in pass_cycle(game).events if isinstance(e, PileObserved)
            ]
    assert order == ["monster", "treasure", "loot"]
    for kind, top in tops.items():
        assert game.zones.piles(kind)[0].cards[0] == top
    reach_action(game)
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("card", "treasures", "monsters"),
    [
        (GOLDEN_HORSESHOE, (GODHEAD,), (FLY, CLOTTY)),
        (PURPLE_HEART, (GODHEAD, MEAT_BANG), (FLY,)),
    ],
)
def test_start_trinket_with_an_empty_deck_finishes_without_a_choice(
    card, treasures, monsters
):
    trinket = _ref("trinket", card)
    game = _game(hand=(trinket,), treasures=treasures, monsters=monsters)
    deck_kind = LOOKS[card]
    assert game.zones.piles(deck_kind)[0].cards == []
    _enter(game, trinket)
    _to_own_start(game)
    hand = len(game.state.get_player(A).hand)

    events = pass_cycle(game).events
    assert game.pending_decision is None
    observed = [e for e in events if isinstance(e, PileObserved)]
    assert [(e.deck, e.cards) for e in observed] == [(deck_kind, ())]
    reach_action(game)
    assert len(game.state.get_player(A).hand) == hand + 1
    game.assert_card_conservation()


def _roll(game):
    place_die(game)
    for _ in range(3):
        results = [
            e for e in pass_cycle(game).events if isinstance(e, CombatRollResult)
        ]
        if results:
            return results[0]
    raise AssertionError("the attack roll did not resolve")


def _settle(game):
    events = []
    for _ in range(12):
        if game.stack.empty() and game.pending_decision is None:
            break
        events += pass_cycle(game).events
    return events


def _monster_damage(events):
    return [
        e.amount
        for e in events
        if isinstance(e, DamageDealt) and e.target_monster_slot == 0
    ]


def test_curved_horn_adds_atk_to_the_first_attack_roll_each_turn(monkeypatch):
    horn = _ref("horn", CURVED_HORN)
    game = _game(hand=(horn,), monsters=(FLY, FLY, FLY), hp=5)
    _enter(game, horn)
    text = _presentation(game, A)
    assert "Curved Horn" in text
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    faces = iter([1, 5, 5])
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(faces))

    choose_attack(game, AttackMonster(0), actor=A)
    # A miss consumes the first attack roll; its attack_stat is the monster's ATK.
    assert not _roll(game).is_hit
    _settle(game)
    second = _roll(game)
    assert second.is_hit and second.attack_stat == 1
    assert _monster_damage(_settle(game)) == [1]

    complete_turn(game)
    reach_action(game)
    complete_turn(game)
    reach_action(game)
    choose_attack(game, AttackMonster(0), actor=A)
    first = _roll(game)
    assert first.is_hit and first.attack_stat == 2
    assert _monster_damage(_settle(game)) == [2]
    game.assert_card_conservation()


def test_bloody_penny_loots_before_another_players_death_penalty():
    penny, bomb = _ref("penny", BLOODY_PENNY), _ref("bomb", BOMB_BANG)
    game = _game(hand=(penny, bomb))
    game.state.turn_flags.loot_plays_allowed = 2
    _enter(game, penny)
    game.state.get_player(B).hp = 1

    events = list(_step(game, PlayLoot(bomb, PlayerTarget(B)), A))
    events += _finish_death(game)

    sequence = [
        (type(e).__name__, getattr(e, "player_id", None))
        for e in events
        if isinstance(e, (PlayerDied, CardDrawn, DeathPenaltyPaid))
    ]
    assert sequence == [
        ("PlayerDied", B),
        ("CardDrawn", A),
        ("DeathPenaltyPaid", B),
    ]
    (drawn,) = [e.card_ref for e in events if isinstance(e, CardDrawn)]
    assert drawn in game.state.get_player(A).hand
    assert [item.card_ref for item in game.state.get_player(A).items] == [penny]
    text = _presentation(game, B)
    assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
    game.assert_card_conservation()


def _replay_run(card, recorded=None):
    """Play the trinket, then let the combat policy drive both seats."""
    trinket = _ref("trinket", card)
    game = _game(hand=(trinket,), monsters=(FLY, CLOTTY, SPIDER, MONSTRO), hp=2)
    commands = recorded or [(A, PlayLoot(trinket))]
    entered = False
    for index in range(400):
        if game.game_over or (recorded is not None and index == len(recorded)):
            break
        if index >= len(commands):
            actor = game.acting_seat
            commands.append((actor, choose_command(game.observe(actor))))
        actor, command = commands[index]
        game.step(command, actor=actor)
        game.assert_card_conservation()
        entered = entered or any(
            item.card_ref == trinket for item in game.state.get_player(A).items
        )
    fingerprint = (
        tuple(repr(e) for e in game.log.events),
        repr(asdict(game.state)),
        game.rng._r.getstate(),
        _snapshot(game)[-1],
    )
    return commands, fingerprint, entered


@pytest.mark.parametrize("card", PACK)
def test_trinket_games_replay_identically(card):
    commands, first, entered = _replay_run(card)
    assert entered and len(commands) > 50
    _, second, _ = _replay_run(card, list(commands))
    assert second == first
