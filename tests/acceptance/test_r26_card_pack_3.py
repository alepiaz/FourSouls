"""R26 card pack 3, first part: five new Base Game V2 cards.

Printed card text (Base Game V2, official card pages):
- Guppy's Head: "[Tap] Choose a player. That player gives you a loot card."
- Guppy's Paw: "[Tap] Pay 1 [HP]. If you do, choose a player. Prevent the next
  instance of up to 2 damage they would take this turn."
- V. The Hierophant: "Choose a player or monster. Prevent the next instance of up
  to 2 damage they would take this turn."
- Tarot Cloth: "Each time a player rolls a 4, they must give you a loot card."
- Boomerang: "[Tap] Choose another player. Steal a loot card from them at random."

Declared interpretations. The extended rulebook, https://foursouls.com/rules/
extended-rulebook/, says that the giver chooses what to give, that a choice named
after the first sentence is made on resolution, that a prevention applies once to
an event, and that the player who would take the damage orders several of them.
- A player may choose themself for Guppy's Head, and Tarot Cloth sees the rolls of
  its owner. A gift to oneself changes nothing, so the game asks nothing.
- A player without loot cards gives nothing.
- The HP of Guppy's Paw is paid on resolution. It is not damage and not a cost of
  the activation. A player may pay their last HP: they still choose a player, and
  then they die. A dead player cannot pay, so nothing is prevented.
- "The next instance of up to 2 damage" is any next instance: up to 2 of it is
  prevented and the rest is dealt. What the shield does not use is lost.
"""

import random
from dataclasses import replace

import pytest
from pydantic import ValidationError

from foursouls.batch import BatchConfig
from foursouls.batch import play as play_seeded
from foursouls.cards.bonus_souls import (
    SOUL_OF_GLUTTONY,
    SOUL_OF_GREED,
    SOUL_OF_GUPPY,
)
from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    DICE_SHARD,
    DIME,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
    SOUL_HEART,
    TWO_CENTS,
)
from foursouls.cards.monsters import FLY, MONSTRO
from foursouls.cards.names import pretty_name
from foursouls.cards.treasure_handlers import build_tap_effect
from foursouls.cards.treasures import DRY_BABY, YUM_HEART
from foursouls.cli.render import render_board, render_events
from foursouls.diagnostics import Watcher, _digest, _summary
from foursouls.engine.events import (
    CappedPreventionGranted,
    DamageDealt,
    DamageOutcome,
    DamageUse,
    HpPaid,
    ItemFound,
    LootTransferred,
    PlayerDied,
    StackItemCancelled,
)
from foursouls.engine.observation import HiddenLootTransfer
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, InstanceId, PlayerId
from foursouls.model.target import (
    HandCardTarget,
    MonsterTarget,
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)
from foursouls.profiles import BASE_GAME_V2_TRIAL
from foursouls.rulesets.common.setup import setup_game
from foursouls.scenario import as_scenario, replay
from tests.acceptance.test_card_sentences import (
    commands,
    hp,
    monster,
    plays,
    refs,
    settle,
    step,
)
from tests.roll_support import choose_attack, complete_turn, place_die, reach_action

A, B, C = map(PlayerId, "ABC")
HEAD, PAW, CLOTH, BOOMERANG, HIEROPHANT = map(
    CardId,
    ("GUPPYS_HEAD", "GUPPYS_PAW", "TAROT_CLOTH", "BOOMERANG", "V_THE_HIEROPHANT"),
)
SHIELD = "prevent up to 2 of the next damage instance"


@pytest.fixture(autouse=True)
def dice(monkeypatch):
    """Give the dice their next faces. A roll that no test asked for fails."""
    faces = []
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)
    monkeypatch.setattr(RNG, "roll_d6", lambda _rng: faces.pop(0))
    return faces


@pytest.fixture
def real_games(dice, monkeypatch):
    monkeypatch.undo()  # the seed shuffles the decks and rolls the dice


def table(
    *,
    hands=(),
    items=(),
    seats=(A, B),
    life=9,
    monsters=(MONSTRO,),
    deck=(),
    souls=(),
):
    """Start A's action phase. ``hands`` and ``items`` follow the seats.

    The card that A draws for the turn is taken away. Anyone may play many cards.
    """
    players = [PlayerState(seat, 9, 9) for seat in seats]
    for player, cards in zip(players, items, strict=False):
        for ref in refs(f"item-{player.player_id}", cards):
            player.gain_treasure(ref)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=refs("loot", [LOOT_COIN] * 30),
        treasure_cards=[],
        monster_cards=refs("monster", list(reversed((*monsters, *deck)))),
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=len(monsters),
        bonus_soul_cards=refs("soul", souls),
    )
    reach_action(game)
    game.zones.loot_deck.cards.append(players[0].hand.pop())
    for player, cards in zip(players, hands, strict=False):
        player.hand.extend(refs(f"hand-{player.player_id}", cards))
    for player in players:
        player.hp = life
        game.state.turn_flags.extra_loot_plays[str(player.player_id)] = 9
    return game


def hand(game, player):
    return [card.card_id for card in game.state.get_player(player).hand]


def everything(game):
    return _digest(_summary(game)), game.rng.get_state(), tuple(game.log.events)


def refused(game, command, actor):
    before = everything(game)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert everything(game) == before


def tap(game, target=None):
    """Tap the first item of A."""
    command = ActivateItem(
        InstanceId("item-A-0"),
        target,
        ability_id=commands(game, ActivateItem)[0].ability_id,
    )
    assert command in commands(game, ActivateItem)
    return step(game, command)


def item(game, player=A):
    return game.state.get_player(player).items[0]


def respond(game, player, card, target=None):
    """Pass until ``player`` can play a card, then play it."""
    for _ in range(4):
        if game.acting_seat == player:
            break
        step(game, PassPriority())
    options = plays(game, card)
    command = next(c for c in options if target in (None, c.target))
    return step(game, command)


def resolve_top(game):
    """Pass until the top entry resolves or asks something."""
    size = len(game.stack)
    events = []
    for _ in range(8):
        if len(game.stack) < size or game.pending_decision is not None:
            return events
        events += step(game, PassPriority())
    raise AssertionError("the top entry did not resolve")


def pass_until(game, ready):
    """Pass until ``ready`` holds. A game that never gets there fails."""
    events = []
    for _ in range(40):
        if ready():
            return events
        events += step(game, PassPriority())
    raise AssertionError("the game did not get there")


def asked(game):
    return pass_until(game, lambda: game.pending_decision is not None)


def cancel_with_bean(game):
    entry = game.stack.top().stack_id
    respond(game, B, BUTTER_BEAN, StackItemTarget(entry))
    events = settle(game)
    assert [e.stack_id for e in of_type(events, StackItemCancelled)] == [entry]
    return events


def of_type(events, kind):
    return [event for event in events if isinstance(event, kind)]


def choose(game, wanted):
    """Answer the open choice with the option whose target ``wanted`` accepts."""
    (command,) = [c for c in commands(game, ChooseTarget) if wanted(c.target)]
    return step(game, command)


def bomb(game, target, card=GOLD_BOMB_BANG_BANG):
    """A plays a bomb. Return the damage outcome once nothing is left to answer."""
    respond(game, A, card, target)
    events = settle(game)
    (outcome,) = of_type(events, DamageOutcome)
    return outcome


# ── Guppy's Head ────────────────────────────────────────────────────────────


def test_guppys_head_lets_the_chosen_player_choose_the_card_to_give():
    game = table(hands=([DIME], [TWO_CENTS, BOMB_BANG, DIME]), items=[[HEAD]])
    assert [c.target for c in commands(game, ActivateItem)] == [
        PlayerTarget(A),
        PlayerTarget(B),
    ]
    tap(game, PlayerTarget(B))
    assert item(game).is_tapped
    assert hand(game, A) == [DIME]  # the tap is the only cost
    resolve_top(game)
    decision = game.pending_decision
    assert (decision.owner_id, decision.optional) == (B, False)
    assert game.observe(B).decision.prompt == (
        "Guppy's Head: choose a loot card from your hand to give to A"
    )
    events = choose(game, lambda t: t.card_ref.card_id == BOMB_BANG)
    assert hand(game, A) == [DIME, BOMB_BANG]
    assert hand(game, B) == [TWO_CENTS, DIME]
    (moved,) = of_type(events, LootTransferred)
    assert (moved.giver_id, moved.recipient_id, moved.stolen) == (B, A, False)
    assert game.stack.empty()
    game.assert_card_conservation()


@pytest.mark.parametrize(("source", "chosen"), [(HEAD, True), (BOOMERANG, False)])
def test_only_the_two_players_see_the_card_that_moves(source, chosen):
    game = table(hands=([], [DIME, DIME]), items=[[source]], seats=(A, B, C))
    tap(game, PlayerTarget(B))
    events = resolve_top(game)
    if chosen:
        for viewer in (A, C):
            view = game.observe(viewer)
            assert view.decision is None and "hand-B" not in repr(view)
        events += step(game, commands(game, ChooseTarget)[1])
    name = pretty_name(DIME)
    for viewer in (A, B):
        shown = game.observe(viewer, events=events).events
        assert len(of_type(shown, LootTransferred)) == 1
        assert name in render_events(shown)
    view = game.observe(C, events=events)
    assert of_type(view.events, LootTransferred) == []
    assert of_type(view.events, HiddenLootTransfer) == [
        HiddenLootTransfer(B, A, not chosen)
    ]
    told = render_events(view.events)
    line = "B gives a loot card to A" if chosen else "A steals a loot card from B"
    assert line in told and name not in told
    assert "hand-B" not in repr(view)


@pytest.mark.parametrize("target", [A, B])
def test_guppys_head_asks_nothing_for_oneself_or_for_an_empty_hand(target):
    game = table(hands=([DIME, TWO_CENTS], []), items=[[HEAD]])
    tap(game, PlayerTarget(target))
    events = settle(game)
    assert (hand(game, A), hand(game, B)) == ([DIME, TWO_CENTS], [])
    assert of_type(events, LootTransferred) == []
    assert item(game).is_tapped


def test_the_card_played_in_response_to_guppys_head_cannot_be_given():
    game = table(hands=([], [TWO_CENTS]), items=[[HEAD]])
    tap(game, PlayerTarget(B))
    respond(game, B, TWO_CENTS)
    settle(game)
    assert game.state.get_player(B).cents == 2
    assert (hand(game, A), hand(game, B)) == ([], [])


@pytest.mark.parametrize("source", [HEAD, BOOMERANG])
def test_a_cancelled_item_moves_no_card_and_stays_tapped(source):
    game = table(hands=([], [BUTTER_BEAN, DIME]), items=[[source]])
    tap(game, PlayerTarget(B))
    cancel_with_bean(game)
    assert (hand(game, A), hand(game, B)) == ([], [DIME])
    assert item(game).is_tapped
    game.assert_card_conservation()


@pytest.mark.parametrize("source", [HEAD, BOOMERANG])
def test_a_bonus_soul_is_claimed_as_soon_as_the_card_arrives(source):
    game = table(
        hands=([DIME] * 9, [DIME]),
        items=[[source]],
        souls=[SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY],
    )
    tap(game, PlayerTarget(B))
    settle(game)
    assert len(hand(game, A)) == 10
    owned = [card.card_id for card in game.state.get_player(A).souls]
    assert owned == [SOUL_OF_GLUTTONY]


def test_wrong_uses_of_guppys_head_change_nothing():
    game = table(hands=([DIME], [DIME]), items=[[HEAD]])
    ready = commands(game, ActivateItem)[1]
    refused(game, ready, B)
    refused(game, replace(ready, target=None), A)
    refused(game, replace(ready, target=game.monster_target(0)), A)
    tap(game, PlayerTarget(B))
    refused(game, ready, A)  # a tapped item cannot pay again
    resolve_top(game)
    answer = commands(game, ChooseTarget)[0]
    refused(game, answer, A)
    refused(game, PassPriority(), B)
    foreign = HandCardTarget(A, game.state.get_player(A).hand[0])
    refused(game, replace(answer, target=foreign), B)


# ── Boomerang ───────────────────────────────────────────────────────────────


def test_boomerang_steals_a_random_card_from_another_player(monkeypatch):
    game = table(
        hands=([DIME], [TWO_CENTS, BOMB_BANG, SOUL_HEART]),
        items=[[BOOMERANG]],
        seats=(A, B, C),
    )
    targets = [c.target for c in commands(game, ActivateItem)]
    assert targets == [PlayerTarget(B), PlayerTarget(C)]
    drawn = []

    def choice(_rng, cards):
        drawn.append([card.card_id for card in cards])
        return cards[1]

    monkeypatch.setattr(RNG, "choice", choice)
    tap(game, PlayerTarget(B))
    assert item(game).is_tapped and drawn == []
    events = settle(game)
    assert drawn == [[TWO_CENTS, BOMB_BANG, SOUL_HEART]]  # each card has a chance
    assert hand(game, A) == [DIME, BOMB_BANG]
    assert hand(game, B) == [TWO_CENTS, SOUL_HEART]
    (moved,) = of_type(events, LootTransferred)
    assert (moved.giver_id, moved.recipient_id, moved.stolen) == (B, A, True)
    game.assert_card_conservation()


def test_the_seed_decides_the_card_that_boomerang_steals():
    def stolen(seed):
        game = table(hands=([], [DIME, BOMB_BANG, SOUL_HEART]), items=[[BOOMERANG]])
        game.rng = RNG(seed=seed)
        tap(game, PlayerTarget(B))
        settle(game)
        return hand(game, A)[0]

    first = [stolen(seed) for seed in range(12)]
    assert set(first) == {DIME, BOMB_BANG, SOUL_HEART}
    assert first == [stolen(seed) for seed in range(12)]


def test_the_card_played_in_response_to_boomerang_cannot_be_stolen():
    game = table(hands=([], [TWO_CENTS]), items=[[BOOMERANG]])
    tap(game, PlayerTarget(B))
    respond(game, B, TWO_CENTS)
    before = game.rng.get_state()
    events = settle(game)
    assert (hand(game, A), hand(game, B)) == ([], [])
    assert of_type(events, LootTransferred) == []
    assert game.rng.get_state() == before  # nothing was drawn


def test_boomerang_steals_from_the_active_player_on_their_turn():
    game = table(hands=([DIME], []), items=[[], [BOOMERANG]], seats=(A, B, C))
    step(game, PassPriority())
    options = commands(game, ActivateItem)
    assert [c.target for c in options] == [PlayerTarget(A), PlayerTarget(C)]
    step(game, options[0])
    settle(game)
    assert (hand(game, A), hand(game, B)) == ([], [DIME])


def test_wrong_uses_of_boomerang_change_nothing():
    game = table(hands=([DIME], [DIME]), items=[[BOOMERANG]])
    (ready,) = commands(game, ActivateItem)
    refused(game, replace(ready, target=PlayerTarget(A)), A)
    refused(game, replace(ready, target=game.monster_target(0)), A)
    refused(game, replace(ready, target=None), A)
    refused(game, ready, B)
    tap(game, PlayerTarget(B))
    refused(game, ready, A)


# ── Tarot Cloth ─────────────────────────────────────────────────────────────


def attack(game, dice, *faces):
    dice[:] = faces
    choose_attack(game, AttackMonster(0))
    place_die(game)
    return RollTarget(game.pending_rolls()[0].stack_id)


@pytest.mark.parametrize(("face", "given"), [(3, 0), (4, 1), (5, 0)])
def test_who_rolls_a_four_gives_a_card_to_the_owner_of_tarot_cloth(dice, face, given):
    game = table(hands=([DIME, TWO_CENTS], [BOMB_BANG]), items=[[], [CLOTH]])
    attack(game, dice, face, 6, 6, 6, 6, 6)
    events = resolve_top(game)
    if given:
        events += asked(game)
        assert game.pending_decision.owner_id == A  # the roller chooses
        assert "give to B" in game.observe(A).decision.prompt
        assert game.observe(B).decision is None
        events += choose(game, lambda t: t.card_ref.card_id == TWO_CENTS)
    assert hand(game, A) == ([DIME] if given else [DIME, TWO_CENTS])
    assert hand(game, B) == [BOMB_BANG, *([TWO_CENTS] if given else [])]
    assert len(of_type(events, LootTransferred)) == given
    game.assert_card_conservation()


def test_tarot_cloth_sees_a_roll_that_is_not_an_attack(dice):
    game = table(hands=([BLANK_RUNE, DIME], []), items=[[], [CLOTH]])
    dice[:] = [4]
    respond(game, A, BLANK_RUNE)
    settle(game)
    assert (hand(game, A), hand(game, B)) == ([], [DIME])


def test_the_roller_gives_the_card_also_on_the_turn_of_another_player(dice):
    game = table(hands=([TWO_CENTS], [BLANK_RUNE, DIME]), items=[[CLOTH]])
    dice[:] = [4]
    respond(game, B, BLANK_RUNE)
    settle(game)
    assert (hand(game, A), hand(game, B)) == ([TWO_CENTS, DIME], [])


@pytest.mark.parametrize("owner", [A, B])
def test_a_four_moves_nothing_for_oneself_or_from_an_empty_hand(dice, owner):
    own = [DIME] if owner == A else []
    items = [[CLOTH], []] if owner == A else [[], [CLOTH]]
    game = table(hands=([BLANK_RUNE, *own], [TWO_CENTS]), items=items)
    dice[:] = [4]
    respond(game, A, BLANK_RUNE)
    for _ in range(12):
        assert game.pending_decision is None
        if game.stack.empty():
            break
        step(game, PassPriority())
    assert (hand(game, A), hand(game, B)) == (own, [TWO_CENTS])


@pytest.mark.parametrize(("first", "then", "given"), [(4, 1, 0), (1, 4, 1)])
def test_tarot_cloth_reads_only_the_final_result(dice, first, then, given):
    game = table(hands=([BLANK_RUNE, DIME, DIME], [DICE_SHARD]), items=[[], [CLOTH]])
    dice[:] = [first, then]
    respond(game, A, BLANK_RUNE)
    pass_until(game, game.pending_rolls)
    respond(game, B, DICE_SHARD)
    settle(game)
    assert (len(hand(game, A)), hand(game, B)) == (2 - given, [DIME] * given)


def test_nobody_can_refuse_or_cancel_tarot_cloth(dice):
    game = table(hands=([BUTTER_BEAN, DIME], []), items=[[], [CLOTH]])
    attack(game, dice, 4)
    pass_until(game, lambda: game.stack.top().metadata.ability_id == "tarot_cloth_give")
    assert plays(game, BUTTER_BEAN) == []  # it is not an activated ability
    entry = StackItemTarget(game.stack.top().stack_id)
    bean = next(c for c in game.state.get_player(A).hand if c.card_id == BUTTER_BEAN)
    refused(game, PlayLoot(bean, entry), A)
    resolve_top(game)
    legal = game.legal_commands()
    assert {type(command) for command in legal} == {ChooseTarget}
    refused(game, legal[0], B)


# ── The shield of The Hierophant ────────────────────────────────────────────


def shield(game, target):
    respond(game, A, HIEROPHANT, target)
    return settle(game)


@pytest.mark.parametrize("kind", ["player", "monster"])
@pytest.mark.parametrize(("card", "dealt"), [(BOMB_BANG, 0), (GOLD_BOMB_BANG_BANG, 1)])
def test_the_hierophant_prevents_up_to_two_of_the_next_damage_only(kind, card, dealt):
    game = table(hands=([HIEROPHANT, card, GOLD_BOMB_BANG_BANG], []))
    targets = [c.target for c in plays(game, HIEROPHANT)]
    assert targets == [PlayerTarget(A), PlayerTarget(B), game.monster_target(0)]
    target = targets[1] if kind == "player" else targets[2]

    found = monster(game, MONSTRO)

    def life():
        return hp(game, B) if kind == "player" else found.current_hp

    full = life()
    (granted,) = of_type(shield(game, target), CappedPreventionGranted)
    assert (granted.target, granted.limit) == (target, 2)
    outcome = bomb(game, target, card)
    assert life() == full - dealt
    assert outcome.used == (DamageUse("capped_shield", 2),)
    assert (outcome.committed, outcome.prevented) == (dealt, outcome.attempted - dealt)
    # What the first bomb did not use is lost, and the second one hits in full.
    assert bomb(game, target).used == ()
    assert life() == full - dealt - 3


def test_the_hierophant_stops_the_damage_of_a_fight(dice):
    game = table(hands=([HIEROPHANT], []))
    shield(game, PlayerTarget(A))
    attack(game, dice, 1, 1)
    events = pass_until(game, lambda: not dice and game.stack.empty())
    hits = of_type(events, DamageOutcome)
    assert [(e.attempted, e.committed) for e in hits] == [(1, 0), (1, 1)]


def test_the_preview_of_a_fight_lists_each_shield(dice):
    game = table(hands=([HIEROPHANT, HIEROPHANT], []))
    shield(game, PlayerTarget(A))
    shield(game, PlayerTarget(A))
    attack(game, dice, 1)
    shields = game.observe(A).combat_preview.shields
    assert [(s.kind, s.amount) for s in shields] == [("capped_shield", 2)] * 2


@pytest.mark.parametrize("kind", ["player", "monster"])
def test_the_shield_ends_with_the_turn_and_all_players_see_it(kind):
    game = table(hands=([HIEROPHANT], []))
    target = PlayerTarget(B) if kind == "player" else game.monster_target(0)
    events = shield(game, target)

    def seen():
        view = game.observe(B)
        found = view.players[1] if kind == "player" else view.monsters[0]
        return found.capped_shields, "Prevents up to 2 of the next damage" in (
            render_board(view)
        )

    assert seen() == ((2,), True)
    name = "B" if kind == "player" else "Monstro (position 1)"
    assert (
        f"{name} is protected from up to 2 of the next instance of damage this turn"
        in render_events(game.observe(B, events=events).events)
    )
    with_shield = _digest(_summary(game))
    holder = game.state.get_player(B) if kind == "player" else monster(game, MONSTRO)
    holder.capped_shields.append(1)
    assert _digest(_summary(game)) != with_shield
    complete_turn(game)
    assert seen() == ((), False)


def test_a_monster_that_is_covered_loses_the_shield():
    game = table(hands=([HIEROPHANT], []), deck=[FLY])
    shield(game, game.monster_target(0))
    covered = monster(game, MONSTRO)
    assert covered.capped_shields == [2]
    choose_attack(game, AttackMonsterDeck())
    pass_until(game, lambda: commands(game, PlaceRevealedMonster) or game.combat)
    if game.combat is None:
        step(game, PlaceRevealedMonster(0))
    assert monster(game, FLY).capped_shields == covered.capped_shields == []


def test_the_hierophant_can_answer_a_bomb_and_can_be_cancelled():
    game = table(hands=([GOLD_BOMB_BANG_BANG], [HIEROPHANT]))
    respond(game, A, GOLD_BOMB_BANG_BANG, PlayerTarget(B))
    respond(game, B, HIEROPHANT, PlayerTarget(B))
    settle(game)
    assert hp(game, B) == 9 - 1

    game = table(hands=([HIEROPHANT, GOLD_BOMB_BANG_BANG], [BUTTER_BEAN]))
    respond(game, A, HIEROPHANT, PlayerTarget(B))
    cancel_with_bean(game)
    assert game.zones.loot_discard.cards[0].card_id == HIEROPHANT
    assert bomb(game, PlayerTarget(B)).committed == 3


def test_wrong_plays_of_the_hierophant_change_nothing():
    game = table(hands=([HIEROPHANT], [HIEROPHANT]))
    ready = plays(game, HIEROPHANT)[0]
    refused(game, replace(ready, target=None), A)
    refused(game, replace(ready, target=MonsterTarget(5)), A)
    refused(game, ready, B)
    (other,) = game.state.get_player(B).hand
    refused(game, replace(ready, card_ref=other), A)


# ── Several preventions of the same damage ──────────────────────────────────


def orders(game):
    decision = game.pending_decision
    assert decision.kind is DecisionKind.REPLACEMENT_ORDER
    return [t.ability_instance_id for t in decision.candidates]


@pytest.mark.parametrize(
    ("first", "pool", "capped"),
    [(SHIELD, 1, []), ("prevent the next 1 damage", 0, [2])],
)
def test_who_takes_the_damage_orders_a_soul_heart_and_the_shield(first, pool, capped):
    game = table(hands=([SOUL_HEART, HIEROPHANT, BOMB_BANG], []))
    respond(game, A, SOUL_HEART, PlayerTarget(B))
    shield(game, PlayerTarget(B))
    respond(game, A, BOMB_BANG, PlayerTarget(B))
    asked(game)
    assert game.pending_decision.owner_id == B
    assert orders(game) == [SHIELD, "prevent the next 1 damage"]
    actions = game.get_legal_actions(actor=B)
    assert actions[0].description == f"B: apply {SHIELD} next"
    choose(game, lambda t: t.ability_instance_id == first)
    settle(game)
    player = game.state.get_player(B)
    assert (player.hp, player.prevent_damage) == (9, pool)
    assert player.capped_shields == capped


def test_two_soul_hearts_lose_only_what_they_stop():
    game = table(hands=([SOUL_HEART, SOUL_HEART, HIEROPHANT, BOMB_BANG], []))
    respond(game, A, SOUL_HEART, PlayerTarget(B))
    respond(game, A, SOUL_HEART, PlayerTarget(B))
    shield(game, PlayerTarget(B))
    respond(game, A, BOMB_BANG, PlayerTarget(B))
    asked(game)
    choose(game, lambda t: t.ability_instance_id == "prevent the next 2 damage")
    settle(game)
    player = game.state.get_player(B)
    assert (player.hp, player.prevent_damage, player.capped_shields) == (9, 1, [2])


def test_a_soul_heart_takes_what_the_shield_leaves():
    game = table(hands=([SOUL_HEART, HIEROPHANT, GOLD_BOMB_BANG_BANG], []))
    respond(game, A, SOUL_HEART, PlayerTarget(B))
    shield(game, PlayerTarget(B))
    outcome = bomb(game, PlayerTarget(B))
    assert (outcome.committed, outcome.prevented) == (0, 3)
    assert outcome.used == (DamageUse("capped_shield", 2), DamageUse("shield", 1))


@pytest.mark.parametrize(
    ("first", "left"), [(SHIELD, (0, 1)), ("prevent next damage instance", (1, 0))]
)
def test_yum_heart_and_the_shield_are_two_preventions(first, left):
    game = table(hands=([HIEROPHANT, BOMB_BANG], []), items=[[YUM_HEART]], seats=(A, B))
    step(
        game,
        next(c for c in commands(game, ActivateItem) if c.target == PlayerTarget(B)),
    )
    settle(game)
    shield(game, PlayerTarget(B))
    respond(game, A, BOMB_BANG, PlayerTarget(B))
    asked(game)
    choose(game, lambda t: t.ability_instance_id == first)
    settle(game)
    player = game.state.get_player(B)
    assert player.hp == 9
    assert (len(player.capped_shields), player.prevent_damage_instances) == left


@pytest.mark.parametrize("by_attack", [True, False])
@pytest.mark.parametrize(
    ("first", "left"), [(SHIELD, (0, 1)), ("prevent next damage instance", (1, 0))]
)
def test_the_active_player_orders_the_shields_of_a_monster(
    dice, first, left, by_attack
):
    game = table(hands=([HIEROPHANT], [BOMB_BANG]), items=[[YUM_HEART]])
    monster = game.monster_target(0)
    tap(game, monster)
    settle(game)
    shield(game, monster)
    if by_attack:
        attack(game, dice, 6)
    else:
        respond(game, B, BOMB_BANG, monster)
    asked(game)
    assert game.pending_decision.owner_id == A
    assert set(orders(game)) == {SHIELD, "prevent next damage instance"}
    choose(game, lambda t: t.ability_instance_id == first)
    pass_until(game, game.stack.empty)
    slot = game.zones.monster_slots.get(0)
    assert (len(slot.capped_shields), slot.prevent_damage_instances) == left
    assert slot.current_hp == slot.base_hp


def test_two_equal_shields_both_apply_without_a_question():
    game = table(hands=([HIEROPHANT, HIEROPHANT, GOLD_BOMB_BANG_BANG], []))
    shield(game, PlayerTarget(B))
    shield(game, PlayerTarget(B))
    respond(game, A, GOLD_BOMB_BANG_BANG, PlayerTarget(B))
    events = pass_until(game, game.stack.empty)
    (outcome,) = of_type(events, DamageOutcome)
    assert (outcome.committed, outcome.used) == (
        0,
        (DamageUse("capped_shield", 2), DamageUse("capped_shield", 2)),
    )
    assert game.state.get_player(B).capped_shields == []


def test_the_cap_of_dry_baby_counts_before_the_shield():
    game = table(hands=([HIEROPHANT, GOLD_BOMB_BANG_BANG], []), items=[[], [DRY_BABY]])
    shield(game, PlayerTarget(B))
    outcome = bomb(game, PlayerTarget(B))
    assert (outcome.committed, outcome.prevented) == (0, 3)
    assert outcome.used == (DamageUse("damage_cap", 1), DamageUse("capped_shield", 2))


# ── Guppy's Paw ─────────────────────────────────────────────────────────────


def test_guppys_paw_pays_on_resolution_and_then_chooses_a_player():
    game = table(hands=([GOLD_BOMB_BANG_BANG], []), items=[[PAW]])
    (ready,) = commands(game, ActivateItem)
    assert ready.target is None
    tap(game)
    assert (item(game).is_tapped, hp(game, A)) == (True, 9)  # only the tap is paid
    events = resolve_top(game)
    assert hp(game, A) == 8
    assert of_type(events, HpPaid) == [HpPaid(A, 1)]
    assert "A pays 1 HP" in render_events(game.observe(B, events=events).events)
    decision = game.pending_decision
    assert (decision.owner_id, decision.optional) == (A, False)
    assert game.observe(A).decision.prompt == (
        "Guppy's Paw: choose the player to protect from up to 2 damage, once"
    )
    choices = [c.target for c in commands(game, ChooseTarget)]
    assert choices == [PlayerTarget(A), PlayerTarget(B)]
    events += choose(game, lambda t: t == PlayerTarget(B))
    assert of_type(events, DamageDealt) == of_type(events, DamageOutcome) == []
    assert game.state.get_player(B).capped_shields == [2]
    assert game.state.get_player(A).capped_shields == []
    assert bomb(game, PlayerTarget(B)).committed == 1


def test_the_owner_of_guppys_paw_pays_on_the_turn_of_another_player():
    game = table(items=[[], [PAW]])
    step(game, PassPriority())
    step(game, commands(game, ActivateItem)[0])
    asked(game)
    assert (hp(game, A), hp(game, B)) == (9, 8)
    assert game.pending_decision.owner_id == B


def test_paying_hp_is_not_damage_that_a_shield_can_prevent():
    game = table(hands=([SOUL_HEART, HIEROPHANT], []), items=[[PAW, YUM_HEART]])
    respond(game, A, SOUL_HEART, PlayerTarget(A))
    shield(game, PlayerTarget(A))
    tap(game)
    settle(game)
    player = game.state.get_player(A)
    assert (player.hp, player.prevent_damage, player.capped_shields) == (8, 1, [2, 2])


def test_the_last_hp_pays_for_the_shield_and_then_the_player_dies():
    game = table(items=[[PAW]], life=1)
    tap(game)
    events = resolve_top(game)
    assert hp(game, A) == 0 and of_type(events, PlayerDied) == []
    choose(game, lambda t: t == PlayerTarget(B))
    assert game.state.get_player(B).capped_shields == [2]
    assert [e.player_id for e in of_type(settle(game), PlayerDied)] == [A]


def test_a_player_who_died_in_response_cannot_pay_for_guppys_paw():
    game = table(hands=([], [BOMB_BANG]), items=[[PAW]], life=1)
    tap(game)
    respond(game, B, BOMB_BANG, PlayerTarget(A))
    kinds = set()

    def answer(options):
        kinds.add(game.pending_decision.kind)
        return options[0]

    events = settle(game, answer)
    assert kinds <= {DecisionKind.DEATH_PENALTY}  # nobody is asked for a player
    assert len(of_type(events, PlayerDied)) == 1
    assert of_type(events, HpPaid) == []
    assert [p.capped_shields for p in game.state.players.values()] == [[], []]


def test_a_cancelled_guppys_paw_pays_no_hp():
    game = table(hands=([], [BUTTER_BEAN]), items=[[PAW]])
    tap(game)
    events = cancel_with_bean(game)
    assert (hp(game, A), item(game).is_tapped) == (9, True)
    assert of_type(events, HpPaid) == []
    assert game.state.get_player(A).capped_shields == []


def test_wrong_uses_of_guppys_paw_change_nothing():
    game = table(items=[[PAW]])
    (ready,) = commands(game, ActivateItem)
    refused(game, replace(ready, target=PlayerTarget(B)), A)
    refused(game, ready, B)
    tap(game)
    refused(game, ready, A)
    resolve_top(game)
    answer = commands(game, ChooseTarget)[0]
    refused(game, answer, B)
    refused(game, replace(answer, target=game.monster_target(0)), A)


def test_the_choice_of_a_printed_sequence_is_made_on_resolution():
    steps = [
        {"type": "chosen_player", "stage": "pre_stack"},
        {"type": "prevent_next_instance", "amount": 2},
    ]
    with pytest.raises(ValueError, match="on resolution"):
        build_tap_effect({"type": "printed_sequence", "instructions": steps})
    for wrong in ({"type": "pay_hp", "hp": 0}, {**steps[1], "amount": 0}):
        with pytest.raises(ValidationError):
            build_tap_effect({"type": "printed_sequence", "instructions": [wrong]})


@pytest.mark.parametrize("seed", range(3))
def test_random_games_with_the_five_cards_replay_exactly(real_games, seed):
    def new_game():
        items = [[HEAD, CLOTH], [PAW, DRY_BABY], [BOOMERANG, YUM_HEART]]
        cards = [HIEROPHANT, SOUL_HEART, GOLD_BOMB_BANG_BANG, BLANK_RUNE, DICE_SHARD]
        game = table(hands=[cards] * 3, items=items, seats=(A, B, C))
        game.state.turn_flags.extra_loot_plays.clear()  # so the hands keep some cards
        game.rng = RNG(seed=seed)
        return game

    choices, played, game, seen = random.Random(seed), [], new_game(), set()
    for _ in range(500):
        if game.game_over:
            break
        actor = game.acting_seat
        legal = game.legal_commands(actor=actor)
        useful = [c for c in legal if not isinstance(c, (PassPriority, EndTurn))]
        command = choices.choice(useful if useful and choices.random() < 0.6 else legal)
        seen |= {type(event) for event in game.step(command, actor=actor).events}
        game.assert_card_conservation()
        played.append((actor, command, everything(game)[:2]))
    assert {LootTransferred, HpPaid, CappedPreventionGranted} <= seen
    again = new_game()
    for actor, command, state in played:
        again.step(command, actor=actor)
        assert everything(again)[:2] == state
    assert again.log.events == game.log.events


# ── The trial deck ──────────────────────────────────────────────────────────


def test_the_trial_deck_has_one_copy_of_each_new_card():
    copies = {**dict(BASE_GAME_V2_TRIAL.loot), **dict(BASE_GAME_V2_TRIAL.treasure)}
    cards = (HEAD, PAW, CLOTH, BOOMERANG, HIEROPHANT)
    assert [copies[card] for card in cards] == [1] * 5


class Found(Watcher):
    """Remember the items that a search of the treasure deck finds."""

    def __init__(self):
        self.items = []

    def after(self, game, events):
        for event in of_type(events, ItemFound):
            owned = [i.card_ref for i in game.state.get_player(event.player_id).items]
            self.items.append((event.card_ref, event.card_ref in owned))


def test_a_whole_trial_game_finds_a_guppy_item_in_a_cursed_chest(real_games):
    config = BatchConfig(0, ("scoring", "scoring"), BASE_GAME_V2_TRIAL.profile_id)
    found = Found()
    run = play_seeded(config, 20, watcher=found)
    assert (run.summary["outcome"], run.summary["error"]) == ("win", None)
    ((card, owned),) = found.items
    assert card.card_id == HEAD and owned
    assert replay(as_scenario(run, BASE_GAME_V2_TRIAL.profile_id)) is None
