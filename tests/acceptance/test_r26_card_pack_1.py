"""R26 card pack 1: twenty Base Game V2 cards, twelve loot cards and four seats.

Printed card text (Base Game V2, official card pages and card images):
- A Penny!, 2 Cents!, 3 Cents!, 4 Cents!, A Nickel!, A Dime!!: "Gain 1 / 2 / 3 /
  4 / 5 / 10 cents."
- Bomb!: "Deal 1 damage to a monster or player." Gold Bomb!!: the same with 3.
- Blank Rune: "Roll- 1: Each player gains 1 cent. 2: Each player loots 2. 3: Each
  player takes 3 damage. 4: Each player gains 4 cents. 5: Each player loots 5.
  6: Each player gains 6 cents."
- Butter Bean!: "Cancel the [Tap] or $ ability of an item or a loot being played."
- Dice Shard: "Choose a dice roll. Its controller rerolls it."
- Soul Heart: "Choose a player. Prevent the next 1 damage they would take this
  turn."
- Isaac, Maggy, Judas, Lilith (HP 2, ATK 1): "[Tap] Play an additional loot card
  this turn. This can be done on any player's turn in response to any action."
  They start with The D6, Yum Heart, Book of Belial and Incubus, all Eternal.
- The D6: "[Tap] Choose a dice roll. Its controller rerolls it."
- Yum Heart: "[Tap] Choose a player or monster. Prevent the next instance of
  damage they would take this turn."
- Book of Belial: "[Tap] Add or subtract 1 from a roll."
- These three also say "At the end of your turn, recharge this."
- Incubus: "[Tap] Choose one- Look at a player's hand. You may swap a card from
  your hand with one of theirs. / Loot 1, then put a card from your hand on top
  of the loot deck."

Declared interpretations: the page of Book of Belial leaves out the tap symbol
that the printed card shows, and the page of Dice Shard has no text, so both
follow the card image. "A roll" is any player's pending roll, and a roll never
leaves 1-6. The player of Book of Belial chooses between adding and subtracting
as the ability resolves. A character is not an item, so Butter Bean! cannot
cancel its ability.

Other tests of the same cards: ``test_card_sentences.py`` (every face of Blank
Rune), ``test_r21_interaction_pack.py`` (the choices and secrets of Incubus),
``test_r16_cancellation.py`` (everything that Butter Bean! can or cannot cancel)
and ``test_dice_on_stack.py`` (rolls that change more than once).
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, replace

import pytest

from foursouls.cards.characters import (
    ISAAC,
    JUDAS,
    LILITH,
    MAGDALENE,
    get_character_def,
)
from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    DICE_SHARD,
    DIME,
    FOUR_CENTS,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
    NICKEL,
    SOUL_HEART,
    THREE_CENTS,
    TWO_CENTS,
)
from foursouls.cards.monsters import CLOTTY, FLY
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import THE_D6, TREASURE_REGISTRY, YUM_HEART
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import (
    CombatRollResult,
    RollModified,
    StackItemCancelled,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.phase import Phase
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import PlayerTarget, RollTarget, StackItemTarget
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    complete_turn,
    pass_cycle,
    pass_death,
    place_die,
    reach_action,
)

A, B = PlayerId("A"), PlayerId("B")
BOOK_OF_BELIAL, INCUBUS = CardId("BOOK_OF_BELIAL"), CardId("INCUBUS")
COINS = {
    LOOT_COIN: ("A Penny!", 1),
    TWO_CENTS: ("2 Cents!", 2),
    THREE_CENTS: ("3 Cents!", 3),
    FOUR_CENTS: ("4 Cents!", 4),
    NICKEL: ("A Nickel!", 5),
    DIME: ("A Dime!!", 10),
}
SEATS = {
    ISAAC: ("Isaac", THE_D6, "The D6"),
    MAGDALENE: ("Maggy", YUM_HEART, "Yum Heart"),
    JUDAS: ("Judas", BOOK_OF_BELIAL, "Book Of Belial"),
    LILITH: ("Lilith", INCUBUS, "Incubus"),
}


# ── Table ───────────────────────────────────────────────────────────────────


def refs(prefix, cards):
    return [CardRef(InstanceId(f"{prefix}-{n}"), card) for n, card in enumerate(cards)]


def table(*, own=(), other=(), seats=(ISAAC, ISAAC), hp=5, monsters=(CLOTTY,)):
    """Start A's action phase, with the character of B ready to respond.

    A has drawn a penny for the turn, after the cards of ``own``.
    """
    players = []
    for player_id, seat, hand in zip((A, B), seats, (own, other), strict=True):
        player = PlayerState(player_id, hp, hp)
        player.character = ItemInPlay(
            CardRef(InstanceId(f"seat-{player_id}"), seat), eternal=True
        )
        player.hand.extend(refs(f"hand-{player_id}", hand))
        players.append(player)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=refs("loot", [LOOT_COIN] * 30),
        treasure_cards=[],
        monster_cards=refs("monster", monsters),
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    players[1].character.untap()  # as if B had already had a turn
    return game


@pytest.fixture(autouse=True)
def dice(monkeypatch):
    """Give the dice their next faces. A roll that no test asked for fails."""
    faces = []
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)
    monkeypatch.setattr(RNG, "roll_d6", lambda _rng: faces.pop(0))
    return faces


def step(game, command, actor=None):
    return list(game.step(command, actor=actor or game.acting_seat).events)


def offered(game, kind, actor=None):
    legal = game.legal_commands(actor=actor or game.acting_seat)
    return [command for command in legal if isinstance(command, kind)]


def in_hand(game, player, card):
    hand = game.state.get_player(player).hand
    return next(ref for ref in hand if ref.card_id == card)


def targets_of(game, card):
    plays = offered(game, PlayLoot)
    return [c.target for c in plays if c.card_ref.card_id == card]


def play(game, player, card, target=None):
    command = PlayLoot(in_hand(game, player, card), target)
    assert command in offered(game, PlayLoot, player)
    return step(game, command, player)


def down_to(game, size, answer=lambda options: options[0]):
    """Pass, and answer what the game asks, until ``size`` entries are left."""
    events = []
    for _ in range(40):
        if game.pending_decision is not None:
            events += step(game, answer(game.legal_commands()))
        elif len(game.stack) > size:
            events += step(game, PassPriority())
        else:
            return events
    raise AssertionError("the stack did not get smaller")


def let_b_play(game):
    """A passes, B taps its character, and the extra loot play resolves."""
    size = len(game.stack)
    step(game, PassPriority(), A)
    step(game, ActivateCharacterAbility(), B)
    assert game.stack.top().metadata.kind is StackKind.ACTIVATED_ABILITY
    down_to(game, size)
    step(game, PassPriority(), A)
    assert game.acting_seat == B


def plays_left(game, player):
    flags = game.state.turn_flags
    ordinary = flags.loot_plays_allowed - flags.loot_plays_used
    extra = flags.extra_loot_plays.get(str(player), 0)
    return extra + (ordinary if player == game.state.active_player_id else 0)


def everything(game):
    return _digest(_summary(game)), game.rng.get_state(), tuple(game.log.events)


def refused(game, command, actor):
    before = everything(game)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert everything(game) == before


def item_of(game, player):
    (item,) = game.state.get_player(player).items
    return item


def roll_waits(game, dice, *faces):
    """A attacks, and the first face waits on the stack for responses."""
    dice[:] = faces
    choose_attack(game, AttackMonster(0))
    place_die(game)
    return RollTarget(game.pending_rolls()[0].stack_id)


# ── Titles and data of the edition ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("card", "title"),
    [
        *((card, title) for card, (title, _) in COINS.items()),
        (BOMB_BANG, "Bomb!"),
        (GOLD_BOMB_BANG_BANG, "Gold Bomb!!"),
        (BLANK_RUNE, "Blank Rune"),
        (BUTTER_BEAN, "Butter Bean!"),
        (DICE_SHARD, "Dice Shard"),
        (SOUL_HEART, "Soul Heart"),
        *((card, title) for card, (title, *_) in SEATS.items()),
        *((item, title) for _, item, title in SEATS.values()),
    ],
)
def test_a_card_shows_its_official_title(card, title):
    assert pretty_name(card) == title


@pytest.mark.parametrize("seat", SEATS)
def test_a_character_has_its_printed_stats_and_starting_item(seat):
    printed = get_character_def(seat)
    assert (printed.base_hp, printed.attack) == (2, 1)
    game = table(seats=(seat, ISAAC))
    title, item_id, item_title = SEATS[seat]
    assert TREASURE_REGISTRY[item_id].eternal  # also when it is not a starting item
    item = item_of(game, A)
    assert item.card_ref.card_id == item_id
    assert item.eternal and not item.is_tapped
    view = game.observe(B).players[0]
    assert view.character.name == title
    assert [card.name for card in view.items] == [item_title]


# ── Loot ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Loot:
    """How to reach a play of the card, and what the card then changes."""

    card: CardId
    ready: Callable  # (game, dice) -> the target of the play
    measure: Callable  # (game) -> what the card changes
    before: object
    after: object
    wrong: Callable  # (game) -> a target that the card cannot have


def nothing(_game, _dice=None):
    return None


def rival(_game, _dice=None):
    return PlayerTarget(B)


def own_dime(game, _dice):
    """A plays a dime and then gets another loot play above it."""
    play(game, A, DIME)
    dime = game.stack.top().stack_id
    step(game, ActivateCharacterAbility(), A)
    down_to(game, 1)
    return StackItemTarget(dime)


def cents(game):
    return game.state.get_player(A).cents


def hp(game):
    return game.state.get_player(B).hp


def no_entry(_game):
    return StackItemTarget(999)


LOOT = [
    *(Loot(card, nothing, cents, 0, n, rival) for card, (_, n) in COINS.items()),
    Loot(BOMB_BANG, rival, hp, 5, 4, no_entry),
    Loot(GOLD_BOMB_BANG_BANG, rival, hp, 5, 2, no_entry),
    Loot(
        BLANK_RUNE,
        lambda _, dice: dice.append(4),
        lambda game: [p.cents for p in game.state.players.values()],
        [0, 0],
        [4, 4],
        rival,
    ),
    Loot(BUTTER_BEAN, own_dime, lambda game: len(game.stack), 1, 0, no_entry),
    Loot(
        DICE_SHARD,
        lambda game, dice: roll_waits(game, dice, 2, 5),
        lambda game: game.pending_rolls()[0].value,
        2,
        5,
        lambda _: RollTarget(999),
    ),
    Loot(
        SOUL_HEART,
        rival,
        lambda game: game.state.get_player(B).prevent_damage,
        0,
        1,
        lambda game: game.monster_target(0),
    ),
]
each_loot = pytest.mark.parametrize("loot", LOOT, ids=lambda loot: loot.card)


def loot_table(loot, dice, *, other=()):
    game = table(own=[loot.card, DIME, LOOT_COIN], other=other)
    target = loot.ready(game, dice)
    return game, PlayLoot(in_hand(game, A, loot.card), target)


@each_loot
def test_loot_costs_one_play_and_works_only_when_it_resolves(loot, dice):
    game, command = loot_table(loot, dice)
    waiting, left = len(game.stack), plays_left(game, A)
    assert left == 1
    step(game, command)
    assert plays_left(game, A) == 0
    assert command.card_ref not in game.state.get_player(A).hand
    assert command.card_ref not in game.zones.loot_discard.cards
    assert offered(game, PlayLoot) == []  # the other cards wait for a new play
    step(game, PassPriority(), A)  # B can still respond
    if loot.card != BUTTER_BEAN:
        assert loot.measure(game) == loot.before
    assert len(game.stack) == waiting + 1
    down_to(game, waiting)
    assert loot.measure(game) == loot.after
    assert command.card_ref in game.zones.loot_discard.cards
    game.assert_card_conservation()


@each_loot
def test_a_response_resolves_before_the_loot(loot, dice):
    game, command = loot_table(loot, dice, other=[SOUL_HEART])
    waiting = len(game.stack)
    step(game, command)
    let_b_play(game)
    play(game, B, SOUL_HEART, PlayerTarget(A))
    down_to(game, waiting + 1)
    assert game.state.get_player(A).prevent_damage == 1
    if loot.card != BUTTER_BEAN:
        assert loot.measure(game) == loot.before
    down_to(game, waiting)
    assert loot.measure(game) == loot.after


@each_loot
def test_a_cancelled_loot_does_nothing_and_is_not_given_back(loot, dice):
    game, command = loot_table(loot, dice, other=[BUTTER_BEAN])
    waiting = len(game.stack)
    step(game, command)
    entry = game.stack.top().stack_id
    let_b_play(game)
    play(game, B, BUTTER_BEAN, StackItemTarget(entry))
    events = down_to(game, waiting)
    cancelled = [e.stack_id for e in events if isinstance(e, StackItemCancelled)]
    assert cancelled == [entry]
    assert loot.measure(game) == loot.before
    assert command.card_ref in game.zones.loot_discard.cards
    assert plays_left(game, A) == 0
    game.assert_card_conservation()


@each_loot
def test_a_wrong_play_changes_nothing(loot, dice):
    game, command = loot_table(loot, dice)
    refused(game, command, B)
    refused(game, replace(command, target=loot.wrong(game)), A)
    stranger = CardRef(InstanceId("not-in-the-hand"), loot.card)
    refused(game, replace(command, card_ref=stranger), A)
    step(game, command)
    refused(game, command, A)  # the card has left the hand


@pytest.mark.parametrize("card", [BUTTER_BEAN, DICE_SHARD])
def test_a_card_with_nothing_to_choose_cannot_be_played(card):
    game = table(own=[card])
    assert targets_of(game, card) == [] and targets_of(game, LOOT_COIN) == [None]
    refused(game, PlayLoot(in_hand(game, A, card)), A)


@pytest.mark.parametrize(("bomb", "left"), [(BOMB_BANG, 1), (GOLD_BOMB_BANG_BANG, 0)])
def test_a_bomb_can_choose_the_monster_or_any_player(bomb, left):
    game = table(own=[bomb], monsters=(FLY, CLOTTY))
    monster = game.monster_target(0)
    assert targets_of(game, bomb) == [PlayerTarget(A), PlayerTarget(B), monster]
    clotty = game.zones.monster_slots.get(0)
    assert clotty.current_hp == 2
    play(game, A, bomb, monster)
    down_to(game, 0)
    assert max(0, clotty.current_hp) == left
    assert (clotty is game.zones.monster_slots.get(0)) is bool(left)


def test_soul_heart_chooses_a_player_and_stops_one_damage(dice):
    game = table(own=[GOLD_BOMB_BANG_BANG], other=[SOUL_HEART])
    play(game, A, GOLD_BOMB_BANG_BANG, PlayerTarget(B))
    let_b_play(game)
    # The monster is not a choice.
    assert targets_of(game, SOUL_HEART) == [PlayerTarget(A), PlayerTarget(B)]
    refused(game, PlayLoot(in_hand(game, B, SOUL_HEART), game.monster_target(0)), B)
    play(game, B, SOUL_HEART, PlayerTarget(B))
    down_to(game, 0)
    player = game.state.get_player(B)
    assert (player.hp, player.prevent_damage) == (5 - 2, 0)


def test_soul_heart_protects_only_for_the_turn():
    game = table(own=[SOUL_HEART])
    play(game, A, SOUL_HEART, PlayerTarget(B))
    down_to(game, 0)
    assert game.state.get_player(B).prevent_damage == 1
    complete_turn(game)
    assert game.state.get_player(B).prevent_damage == 0


def test_a_bean_can_cancel_a_bean_and_the_first_card_then_works():
    game = table(own=[DIME, BUTTER_BEAN], other=[BUTTER_BEAN])
    play(game, A, DIME)
    dime = game.stack.top().stack_id
    let_b_play(game)
    play(game, B, BUTTER_BEAN, StackItemTarget(dime))
    bean = game.stack.top().stack_id
    step(game, PassPriority(), B)
    step(game, ActivateCharacterAbility(), A)
    down_to(game, 2)
    play(game, A, BUTTER_BEAN, StackItemTarget(bean))
    down_to(game, 0)
    assert cents(game) == 10


def test_dice_shard_gives_the_new_roll_to_the_player_who_rolled(dice):
    game = table(other=[DICE_SHARD])
    roll = roll_waits(game, dice, 1, 6)
    let_b_play(game)
    play(game, B, DICE_SHARD, roll)
    events = down_to(game, 1)
    (change,) = [e for e in events if isinstance(e, RollModified)]
    assert (change.actor, change.before, change.value) == (B, 1, 6)
    (pending,) = game.pending_rolls()
    assert (pending.controller, pending.value) == (A, 6)


# ── Characters ──────────────────────────────────────────────────────────────

each_seat = pytest.mark.parametrize("seat", SEATS)


@each_seat
def test_a_character_taps_for_one_more_loot_card_this_turn(seat):
    game = table(own=[LOOT_COIN] * 3, seats=(seat, ISAAC))
    character = game.state.get_player(A).character
    refused(game, ActivateCharacterAbility(), B)
    step(game, ActivateCharacterAbility(), A)
    assert character.is_tapped  # the cost, before the ability resolves
    assert plays_left(game, A) == 1
    refused(game, ActivateCharacterAbility(), A)
    down_to(game, 0)
    for _ in range(2):
        play(game, A, LOOT_COIN)
        down_to(game, 0)
    assert offered(game, PlayLoot) == []
    assert cents(game) == 2
    game.assert_card_conservation()


@each_seat
def test_a_character_can_respond_on_the_turn_of_another_player(seat):
    game = table(own=[BOMB_BANG], other=[LOOT_COIN] * 2, seats=(ISAAC, seat))
    play(game, A, BOMB_BANG, PlayerTarget(B))
    step(game, PassPriority(), A)
    assert offered(game, PlayLoot, B) == []  # not without the ability
    step(game, ActivateCharacterAbility(), B)
    down_to(game, 1)
    step(game, PassPriority(), A)
    play(game, B, LOOT_COIN)
    assert offered(game, PlayLoot, B) == []  # one more card, not two
    down_to(game, 1)
    assert game.state.get_player(B).cents == 1
    assert hp(game) == 5  # the bomb is still waiting


@each_seat
def test_an_unused_loot_play_ends_with_the_turn(seat):
    game = table(own=[LOOT_COIN], other=[LOOT_COIN], seats=(ISAAC, seat))
    step(game, PassPriority(), A)
    step(game, ActivateCharacterAbility(), B)
    down_to(game, 0)
    assert plays_left(game, B) == 1
    complete_turn(game)
    assert game.state.active_player_id == B
    assert game.state.turn_flags.extra_loot_plays.get(str(B), 0) == 0


@each_seat
def test_butter_bean_cannot_cancel_a_character(seat):
    game = table(own=[BUTTER_BEAN], seats=(seat, ISAAC))
    step(game, ActivateCharacterAbility(), A)
    entry = game.stack.top().stack_id
    assert targets_of(game, BUTTER_BEAN) == []
    bean = in_hand(game, A, BUTTER_BEAN)
    refused(game, PlayLoot(bean, StackItemTarget(entry)), A)


@each_seat
def test_the_starting_item_is_not_lost_when_its_player_dies(seat):
    game = table(own=[GOLD_BOMB_BANG_BANG], seats=(seat, ISAAC), hp=2)
    item = item_of(game, A)
    play(game, A, GOLD_BOMB_BANG_BANG, PlayerTarget(A))
    while game.stack.top().metadata.kind is not StackKind.DEATH:
        step(game, PassPriority())
    pass_death(game)
    assert item_of(game, A) is item
    assert game.zones.treasure_discard.cards == []


# ── Starting items ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Item:
    """How to reach a use of the starting item, and what the item changes."""

    seat: CardId
    ready: Callable  # (game, dice) -> the target
    measure: Callable  # (game) -> what the item changes
    before: object
    after: object
    wrong: Callable  # (game) -> a target that the item cannot have
    ability_id: str | None = None
    answer: int = 0  # which of the offered choices to take


def attack_roll(game, dice):
    return roll_waits(game, dice, 2, 5)


def value(game):
    return game.pending_rolls()[0].value


def hands(game):
    return [[c.card_id for c in p.hand] for p in game.state.players.values()]


def hand_and_deck(game):
    return hands(game)[0], game.zones.loot_deck.peek().card_id


HANDS = [[DIME, LOOT_COIN], [BUTTER_BEAN]]
SWAPPED = [[BUTTER_BEAN, LOOT_COIN], [DIME]]
ITEMS = {
    "The D6": Item(ISAAC, attack_roll, value, 2, 5, no_entry),
    "Yum Heart": Item(
        MAGDALENE,
        rival,
        lambda game: game.state.get_player(B).prevent_damage_instances,
        0,
        1,
        no_entry,
    ),
    "Book of Belial +1": Item(JUDAS, attack_roll, value, 2, 3, rival),
    "Book of Belial -1": Item(JUDAS, attack_roll, value, 2, 1, rival, answer=1),
    "Incubus swap": Item(
        LILITH, rival, hands, HANDS, SWAPPED, no_entry, "inspect_and_swap"
    ),
    "Incubus loot": Item(
        LILITH,
        nothing,
        hand_and_deck,
        ([DIME, LOOT_COIN], LOOT_COIN),
        ([LOOT_COIN, LOOT_COIN], DIME),
        rival,
        "loot_and_return",
    ),
}
each_item = pytest.mark.parametrize("item", ITEMS.values(), ids=list(ITEMS))


def item_table(item, dice):
    """A has the item, and B holds the only Butter Bean!."""
    game = table(own=[DIME], other=[BUTTER_BEAN], seats=(item.seat, ISAAC))
    source = item_of(game, A)
    target = item.ready(game, dice)
    command = ActivateItem(
        source.card_ref.instance_id, target, ability_id=item.ability_id
    )
    assert command in offered(game, ActivateItem)
    assert item.measure(game) == item.before
    return game, source, command


@each_item
def test_an_item_taps_as_a_cost_and_works_when_it_resolves(item, dice):
    game, source, command = item_table(item, dice)
    waiting = len(game.stack)
    step(game, command)
    assert source.is_tapped
    assert item.measure(game) == item.before
    refused(game, command, A)  # a tapped item cannot pay again
    down_to(game, waiting, lambda options: options[item.answer])
    assert item.measure(game) == item.after
    game.assert_card_conservation()


@each_item
def test_a_response_resolves_before_the_item(item, dice):
    game, _, command = item_table(item, dice)
    waiting = len(game.stack)
    step(game, command)
    step(game, PassPriority(), A)
    step(game, ActivateCharacterAbility(), B)
    down_to(game, waiting + 1)
    assert plays_left(game, B) == 1
    assert item.measure(game) == item.before
    down_to(game, waiting, lambda options: options[item.answer])
    assert item.measure(game) == item.after


@each_item
def test_a_cancelled_item_stays_tapped_and_does_nothing(item, dice):
    game, source, command = item_table(item, dice)
    waiting = len(game.stack)
    step(game, command)
    entry = game.stack.top().stack_id
    let_b_play(game)
    play(game, B, BUTTER_BEAN, StackItemTarget(entry))
    events = down_to(game, waiting)
    cancelled = [e.stack_id for e in events if isinstance(e, StackItemCancelled)]
    assert cancelled == [entry]
    assert source.is_tapped
    if item.measure is hands:
        assert hands(game) == [HANDS[0], []]  # B has only spent the bean
    else:
        assert item.measure(game) == item.before
    game.assert_card_conservation()


@each_item
def test_a_wrong_use_of_an_item_changes_nothing(item, dice):
    game, _, command = item_table(item, dice)
    refused(game, command, B)
    refused(game, replace(command, target=item.wrong(game)), A)
    other = item_of(game, B).card_ref.instance_id
    refused(game, replace(command, instance_id=other), A)


@each_seat
def test_only_the_items_that_say_so_recharge_at_the_end_of_the_turn(seat):
    game = table(seats=(seat, ISAAC))
    source = item_of(game, A)
    source.tap()
    step(game, EndTurn())
    while game.state.phase is Phase.ACTION:
        step(game, PassPriority())
    if seat != LILITH:
        assert source.is_tapped  # the recharge waits on the stack
        assert game.stack.top().metadata.source_ref == source.card_ref
    while game.state.active_player_id == A:
        pass_cycle(game)
    assert source.is_tapped is (seat == LILITH)


@pytest.mark.parametrize(
    ("face", "answer", "after"), [(6, 0, 6), (1, 1, 1), (6, 1, 5), (1, 0, 2)]
)
def test_book_of_belial_keeps_a_roll_between_one_and_six(dice, face, answer, after):
    game = table(seats=(JUDAS, ISAAC))
    roll = roll_waits(game, dice, face)
    step(game, ActivateItem(item_of(game, A).card_ref.instance_id, roll))
    down_to(game, 1, lambda options: options[answer])
    assert value(game) == after


def test_book_of_belial_can_turn_the_hit_of_another_player_into_a_miss(dice):
    game = table(seats=(ISAAC, JUDAS))
    roll = roll_waits(game, dice, 3)
    assert game.zones.monster_slots.get(0).evade == 3
    step(game, PassPriority(), A)
    step(game, ActivateItem(item_of(game, B).card_ref.instance_id, roll), B)
    down_to(game, 1, lambda options: options[1])
    events = pass_cycle(game).events
    (result,) = [e for e in events if isinstance(e, CombatRollResult)]
    assert result.roll == 2 and not result.is_hit


def test_two_items_change_the_same_roll_one_after_the_other(dice):
    # The D6 of B is above and resolves first, so Book of Belial changes a 6.
    game = table(seats=(JUDAS, ISAAC))
    roll = roll_waits(game, dice, 2, 6)
    step(game, ActivateItem(item_of(game, A).card_ref.instance_id, roll))
    step(game, PassPriority(), A)
    step(game, ActivateItem(item_of(game, B).card_ref.instance_id, roll), B)
    events = down_to(game, 1, lambda options: options[1])
    changes = [(e.before, e.value) for e in events if isinstance(e, RollModified)]
    assert changes == [(2, 6), (6, 5)]


# ── Whole games ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("seed", range(4))
def test_random_games_with_the_whole_pack_replay_exactly(monkeypatch, seed):
    monkeypatch.undo()  # real dice and real shuffles
    seats = [*SEATS][seed:] + [*SEATS][:seed]

    def new_game():
        players = []
        for name, seat in zip("ABCD", seats, strict=True):
            player = PlayerState(PlayerId(name), 2, 2)
            player.character = ItemInPlay(CardRef(InstanceId(f"seat-{name}"), seat))
            players.append(player)
        return setup_game(
            GameState.from_players(players),
            loot_cards=refs("loot", [loot.card for loot in LOOT] * 4),
            treasure_cards=[],
            monster_cards=refs("monster", [CLOTTY, FLY] * 10),
            rng=RNG(seed=seed),
            starting_hand_size=9,
            check_conservation=True,
        )

    choices, played, game = random.Random(seed), [], new_game()
    unseen = {loot.card for loot in LOOT}
    for _ in range(600):
        if game.game_over:
            break
        actor = game.acting_seat
        legal = game.legal_commands(actor=actor)
        plays = [c for c in legal if isinstance(c, PlayLoot)]
        new = [c for c in plays if c.card_ref.card_id in unseen]
        if unseen:  # keep the loot plays for cards that the game has not seen yet
            legal = new or [c for c in legal if c not in plays]
        command = choices.choice(legal)
        if isinstance(command, PlayLoot):
            unseen.discard(command.card_ref.card_id)
        game.step(command, actor=actor)
        game.assert_card_conservation()
        played.append((actor, command, everything(game)[:2]))
    assert not unseen
    again = new_game()
    for actor, command, state in played:
        again.step(command, actor=actor)
        assert everything(again)[:2] == state
    assert again.log.events == game.log.events
