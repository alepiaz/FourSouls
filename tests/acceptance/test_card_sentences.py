"""R27.3-5: the sentence of a card says what the engine does.

The demo cards, and the stats and rewards of the counted monsters. The packs test
the other cards of the trial deck, without their sentences.

Every test reads the sentence first, then plays the card through public commands,
on both sides of each number that the sentence names.
"""

import pytest

from foursouls.cards.characters import CAIN, EVE, ISAAC, MAGDALENE
from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    DIME,
    FOUR_CENTS,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
    NICKEL,
    SOUL_HEART,
    THREE_CENTS,
    TWO_CENTS,
)
from foursouls.cards.monsters import (
    BIG_SPIDER,
    BONY,
    CARRION_QUEEN,
    CLOTTY,
    CURSED_CHEST,
    CURSED_GAPER,
    DEATH,
    DIP,
    FLY,
    GAPER,
    HEADLESS_HORSEMAN,
    HOLY_DINGA,
    HORF,
    MEGA_FATTY,
    MONSTRO,
    PALE_FATTY,
    SPIDER,
    WE_NEED_TO_GO_DEEPER,
    WIZOOB,
)
from foursouls.cards.treasures import (
    DRY_BABY,
    MAMA_MEGA,
    MEAT_BANG,
    SLEIGHT_OF_HAND,
    THE_CURSE,
    THE_D6,
    YUM_HEART,
)
from foursouls.engine.events import CombatRollResult
from foursouls.engine.observation import _card
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import (
    MonsterTarget,
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.setup import setup_game
from foursouls.text.cards import card_sentences
from tests.roll_support import choose_attack, complete_turn, reach_action

A, B = PlayerId("A"), PlayerId("B")
CHUB, FAMINE, GREEDLING = map(CardId, ("CHUB", "FAMINE", "GREEDLING"))


def says(card_id):
    """Return the rules of a card, without the stats and the reward of a monster."""
    lines = card_sentences(_card(CardRef(InstanceId("card"), card_id)))
    return " ".join(
        line for line in lines if not line.startswith(("Base HP", "Reward preview"))
    )


def refs(prefix, cards):
    return [CardRef(InstanceId(f"{prefix}-{n}"), card) for n, card in enumerate(cards)]


def table(
    *,
    own=(),
    other=(),
    items=(),
    monsters=(FLY,),
    deck=(),
    discard=(),
    seat=None,
    treasures=(),
):
    """Start A's action phase. ``monsters`` are face up and ``deck`` has its top first.

    Decks are not shuffled here. ``seat`` gives A a character and its item.
    """
    a, b = PlayerState(A, 9, 9), PlayerState(B, 9, 9)
    a.hand.extend(refs("own", own))
    b.hand.extend(refs("other", other))
    for item in refs("item", items):
        a.gain_treasure(item)
    if seat is not None:
        a.character = ItemInPlay(CardRef(InstanceId("character"), seat), eternal=True)
    game = setup_game(
        GameState.from_players([a, b]),
        loot_cards=refs("loot", [LOOT_COIN] * 30),
        treasure_cards=refs("treasure", treasures),
        monster_cards=refs("monster", [*discard, *reversed((*monsters, *deck))]),
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=len(monsters),
        check_conservation=True,
    )
    pile = game.zones.monster_deck.cards
    game.zones.monster_discard.cards.extend(pile[: len(discard)])
    del pile[: len(discard)]
    if game.pending_decision is not None:  # The Curse asks at the start of the turn
        step(game, game.legal_commands()[0])
    reach_action(game)
    return game


@pytest.fixture(autouse=True)
def ordered_decks(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)


@pytest.fixture
def dice(monkeypatch):
    """Give the dice their next faces. A roll that no test asked for fails."""
    faces = []
    monkeypatch.setattr(RNG, "roll_d6", lambda _rng: faces.pop(0))
    return faces


def step(game, command):
    return list(game.step(command, actor=game.acting_seat).events)


def commands(game, kind):
    return [c for c in game.legal_commands() if isinstance(c, kind)]


def settle(game, answer=lambda options: options[0]):
    """Pass until nothing is left on the stack, answering what the game asks."""
    events = []
    for _ in range(60):
        if game.pending_decision is not None:
            events += step(game, answer(game.legal_commands()))
        elif not game.stack.empty():
            events += step(game, PassPriority())
        else:
            return events
    raise AssertionError("the stack did not become empty")


def plays(game, card_id):
    return [c for c in commands(game, PlayLoot) if c.card_ref.card_id == card_id]


def play(game, card_id, target=None):
    command = next(c for c in plays(game, card_id) if target in (None, c.target))
    return step(game, command)


def slot_of(game, card_id):
    slots = game.zones.monster_slots
    return next(
        i for i in slots.filled_indices() if slots.get(i).card_ref.card_id == card_id
    )


def monster(game, card_id):
    return game.zones.monster_slots.get(slot_of(game, card_id))


def attack_stat(game, card_id):
    found = monster(game, card_id)
    return found.attack + found.attack_bonus


def fight(game, card_id, dice, *faces):
    """Attack a monster and play exactly one round for each face."""
    dice[:] = faces
    if game.combat is None:
        choose_attack(game, AttackMonster(slot_of(game, card_id)))
    events = []
    for _ in range(80):
        if game.pending_decision is None and game.stack.empty() and not dice:
            return events
        if game.pending_decision is not None:
            events += step(game, game.legal_commands()[0])
        else:
            events += step(game, PassPriority())
    raise AssertionError("the fight did not stop")


def hp(game, player):
    return game.state.get_player(player).hp


# ── Loot ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("card", "cents"),
    [
        (LOOT_COIN, 1),
        (TWO_CENTS, 2),
        (THREE_CENTS, 3),
        (FOUR_CENTS, 4),
        (NICKEL, 5),
        (DIME, 10),
    ],
)
def test_a_coin_gives_its_cents_to_who_plays_it(card, cents):
    assert says(card) == f"Gain {cents}¢."
    game = table(own=[card])
    play(game, card)
    settle(game)
    assert [p.cents for p in game.state.players.values()] == [cents, 0]


@pytest.mark.parametrize(("card", "damage"), [(BOMB_BANG, 1), (GOLD_BOMB_BANG_BANG, 3)])
def test_a_bomb_damages_a_monster_or_a_player(card, damage):
    assert says(card) == f"Deal {damage} damage to a monster or player."
    game = table(own=[card], monsters=[MONSTRO])
    targets = [c.target for c in plays(game, card)]
    assert {type(target) for target in targets} == {PlayerTarget, MonsterTarget}
    play(game, card, PlayerTarget(B))
    settle(game)
    assert (hp(game, A), hp(game, B)) == (9, 9 - damage)
    game = table(own=[card], monsters=[MONSTRO])
    play(game, card, game.monster_target(0))
    settle(game)
    assert monster(game, MONSTRO).current_hp == 4 - damage


def test_soul_heart_prevents_one_damage_only_this_turn():
    assert says(SOUL_HEART) == (
        "Choose a player. Prevent the next 1 damage they would take this turn."
    )
    game = table(own=[SOUL_HEART], other=[GOLD_BOMB_BANG_BANG], monsters=[MONSTRO])
    targets = [c.target for c in plays(game, SOUL_HEART)]
    assert targets == [PlayerTarget(A), PlayerTarget(B)]
    play(game, SOUL_HEART, PlayerTarget(A))
    settle(game)
    assert game.state.get_player(A).prevent_damage == 1
    complete_turn(game)
    assert game.state.get_player(A).prevent_damage == 0
    game = table(own=[SOUL_HEART, GOLD_BOMB_BANG_BANG], monsters=[MONSTRO])
    play(game, SOUL_HEART, PlayerTarget(A))
    settle(game)
    game.state.turn_flags.loot_plays_allowed = 2
    play(game, GOLD_BOMB_BANG_BANG, PlayerTarget(A))
    settle(game)
    assert hp(game, A) == 9 - 2


def test_blank_rune_does_what_the_face_says(dice):
    assert says(BLANK_RUNE).splitlines() == [
        "Roll a die:",
        "1: Each player gains 1¢.",
        "2: Each player draws 2 loot cards.",
        "3: Each player takes 3 damage.",
        "4: Each player gains 4¢.",
        "5: Each player draws 5 loot cards.",
        "6: Each player gains 6¢.",
    ]
    outcomes = {1: (1, 0, 0), 2: (0, 2, 0), 3: (0, 0, 3), 4: (4, 0, 0), 5: (0, 5, 0)}
    for face, (cents, cards, damage) in {**outcomes, 6: (6, 0, 0)}.items():
        game = table(own=[BLANK_RUNE])
        dice[:] = [face]
        play(game, BLANK_RUNE)
        settle(game)
        for player in game.state.players.values():
            drawn = len(player.hand) - (player.player_id == A)  # A's turn began
            assert (player.cents, drawn, player.hp) == (cents, cards, 9 - damage)


def test_butter_bean_cancels_loot_and_activations_but_not_triggers_or_dice(dice):
    assert says(BUTTER_BEAN) == (
        "Cancel a loot card being played, or an activated ability of an item."
    )
    game = table(own=[DIME], other=[BUTTER_BEAN])
    game.state.turn_flags.extra_loot_plays[str(B)] = 1
    play(game, DIME)
    step(game, PassPriority())
    (cancel,) = plays(game, BUTTER_BEAN)
    assert isinstance(cancel.target, StackItemTarget)
    step(game, cancel)
    settle(game)
    assert game.state.get_player(A).cents == 0

    game = table(own=[BUTTER_BEAN], items=[YUM_HEART], monsters=[CURSED_GAPER, FLY])
    step(game, ActivateItem(InstanceId("item-0"), PlayerTarget(A)))
    assert len(plays(game, BUTTER_BEAN)) == 1  # the item

    # A die, then the trigger of Cursed Gaper on its 4: neither can be cancelled.
    game = table(own=[BUTTER_BEAN], monsters=[CURSED_GAPER, MONSTRO])
    dice[:] = [4]
    choose_attack(game, AttackMonster(slot_of(game, MONSTRO)))
    seen = set()
    for _ in range(12):
        if (top := game.stack.top()) is not None:
            seen.add(top.metadata.kind.value)
            assert not plays(game, BUTTER_BEAN)
        elif not dice:
            break
        step(game, PassPriority())
    assert {"die_roll", "triggered_ability"} <= seen


# ── Treasures and characters ────────────────────────────────────────────────


@pytest.mark.parametrize("damage_card", [BOMB_BANG, GOLD_BOMB_BANG_BANG])
def test_dry_baby_reduces_damage_to_one(damage_card):
    assert says(DRY_BABY) == "Damage you would take is reduced to 1."
    game = table(own=[damage_card], items=[DRY_BABY])
    play(game, damage_card, PlayerTarget(A))
    settle(game)
    assert hp(game, A) == 8


@pytest.mark.parametrize(("face", "hit"), [(2, False), (3, True)])
def test_meat_adds_one_to_attack_rolls(dice, face, hit):
    assert says(MEAT_BANG) == "You have +1 to attack rolls."
    game = table(items=[MEAT_BANG], monsters=[MONSTRO])  # evasion 4
    (result,) = [
        e for e in fight(game, MONSTRO, dice, face) if isinstance(e, CombatRollResult)
    ]
    assert (result.roll, result.is_hit) == (face + 1, hit)


def test_mama_mega_destroys_itself_and_hits_everyone():
    assert says(MAMA_MEGA) == (
        "Tap: Destroy this. If you do, deal 3 damage to each monster and player."
    )
    game = table(items=[MAMA_MEGA], monsters=[MONSTRO, PALE_FATTY])
    step(game, ActivateItem(InstanceId("item-0")))
    settle(game)
    assert not game.state.get_player(A).items
    assert (hp(game, A), hp(game, B)) == (6, 6)
    assert monster(game, MONSTRO).current_hp == 1
    assert monster(game, PALE_FATTY).current_hp == 1


def test_the_d6_lets_the_roller_roll_again_and_recharges_at_the_end(dice):
    assert says(THE_D6) == (
        "Tap: Choose a dice roll. Its controller rerolls it. "
        "It recharges at the end of your turn."
    )
    game = table(own=[BLANK_RUNE], seat=ISAAC)
    assert not commands(game, ActivateItem)  # there is no roll to choose
    dice[:] = [1, 6]
    play(game, BLANK_RUNE)
    while not game.pending_rolls():
        step(game, PassPriority())
    while game.acting_seat != A:
        step(game, PassPriority())
    (reroll,) = commands(game, ActivateItem)
    assert isinstance(reroll.target, RollTarget)
    step(game, reroll)
    settle(game)
    assert game.state.get_player(A).cents == 6
    assert game.state.get_player(A).items[0].is_tapped
    complete_turn(game)
    assert not game.state.get_player(A).items[0].is_tapped


def test_yum_heart_prevents_a_whole_instance_of_damage():
    assert says(YUM_HEART) == (
        "Tap: Choose a player or monster. "
        "Prevent the next instance of damage they would take this turn. "
        "It recharges at the end of your turn."
    )
    game = table(own=[GOLD_BOMB_BANG_BANG], seat=MAGDALENE, monsters=[MONSTRO])
    taps = commands(game, ActivateItem)
    assert {type(tap.target) for tap in taps} == {PlayerTarget, MonsterTarget}
    step(game, next(c for c in taps if c.target == PlayerTarget(B)))
    settle(game)
    play(game, GOLD_BOMB_BANG_BANG, PlayerTarget(B))
    settle(game)
    assert hp(game, B) == 9
    assert game.state.get_player(A).items[0].is_tapped
    complete_turn(game)
    assert not game.state.get_player(A).items[0].is_tapped


def test_the_curse_moves_a_card_between_a_deck_and_its_discard():
    assert says(THE_CURSE) == (
        "Tap: Put the top card of any discard on top of its deck. "
        "At the start of your turn, put the top card of a deck into discard."
    )
    game = table(items=[THE_CURSE], deck=[FLY], discard=[DIP])
    (tap,) = (c for c in commands(game, ActivateItem) if c.target.deck == "monster")
    step(game, tap)
    settle(game)
    assert game.zones.monster_deck.peek().card_id == DIP
    assert game.zones.monster_discard.empty()


def test_sleight_of_hand_orders_five_cards_of_one_deck():
    assert says(SLEIGHT_OF_HAND) == " ".join(
        f"Tap: Look at the top 5 cards of the {deck} deck. Put them back in any order."
        for deck in ("loot", "monster", "treasure")
    )
    game = table(items=[SLEIGHT_OF_HAND], deck=[FLY, DIP, HORF, CLOTTY, SPIDER, FLY])
    tap = next(c for c in commands(game, ActivateItem) if "monster" in c.ability_id)
    step(game, tap)
    settle(game, lambda options: options[-1])
    order = [card.card_id for card in reversed(game.zones.monster_deck.cards)]
    assert order == [SPIDER, CLOTTY, HORF, DIP, FLY, FLY]


@pytest.mark.parametrize("seat", [ISAAC, MAGDALENE, CAIN, EVE])
def test_a_character_gives_one_more_loot_play_this_turn(seat):
    game = table(own=[LOOT_COIN] * 3, seat=seat)
    shown = game.observe(A).players[0].character
    assert card_sentences(shown) == (
        "Tap: you can play an additional loot card this turn.",
    )
    play(game, LOOT_COIN)
    settle(game)
    assert not commands(game, PlayLoot)
    step(game, ActivateCharacterAbility())
    settle(game)
    play(game, LOOT_COIN)
    settle(game)
    assert game.state.get_player(A).cents == 2
    assert not commands(game, PlayLoot)


# ── Monsters ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("attacked", [BONY, MONSTRO])
def test_bony_grows_on_every_attack_roll_of_one(dice, attacked):
    assert says(BONY) == (
        "Each time an attack roll is 1, this gets +2 attack until the end of the turn."
    )
    game = table(monsters=[BONY, MONSTRO])
    fight(game, attacked, dice, 2)
    assert attack_stat(game, BONY) == 1
    fight(game, attacked, dice, 1)
    assert attack_stat(game, BONY) == 3
    fight(game, attacked, dice, 1)
    assert attack_stat(game, BONY) == 5


def test_bony_loses_its_bonus_when_the_turn_ends(dice):
    game = table(monsters=[BONY, FLY])
    fight(game, FLY, dice, 1)
    assert attack_stat(game, BONY) == 3
    fight(game, FLY, dice, 6)
    complete_turn(game)
    assert attack_stat(game, BONY) == 1


@pytest.mark.parametrize(("face", "forced"), [(5, False), (6, True)])
def test_gaper_forces_an_attack_only_when_it_dies_on_a_six(dice, face, forced):
    assert says(GAPER) == (
        "When this dies on an attack roll of 6, "
        "the active player must attack the monster deck an additional time."
    )
    game = table(monsters=[GAPER], deck=[FLY, FLY])
    fight(game, GAPER, dice, 6, face)
    assert bool(commands(game, EndTurn)) != forced
    if forced:
        choose_attack(game, AttackMonsterDeck())
        assert commands(game, PlaceRevealedMonster) or game.combat


def test_gaper_forces_nothing_when_a_bomb_kills_it():
    game = table(own=[GOLD_BOMB_BANG_BANG], monsters=[GAPER], deck=[FLY, FLY])
    play(game, GOLD_BOMB_BANG_BANG, game.monster_target(0))
    settle(game)
    assert commands(game, EndTurn)


@pytest.mark.parametrize(("face", "attack"), [(3, 1), (4, 2), (5, 1)])
def test_cursed_gaper_strengthens_every_monster_on_a_four(dice, face, attack):
    assert says(CURSED_GAPER) == (
        "Each time a dice roll is 4, "
        "each monster gets +1 attack until the end of the turn."
    )
    game = table(own=[BLANK_RUNE], monsters=[CURSED_GAPER, MONSTRO])
    dice[:] = [face]
    play(game, BLANK_RUNE)  # not an attack roll
    settle(game)
    assert attack_stat(game, CURSED_GAPER) == attack_stat(game, MONSTRO) == attack
    complete_turn(game)
    assert attack_stat(game, CURSED_GAPER) == attack_stat(game, MONSTRO) == 1


def test_cursed_gaper_counts_attack_rolls_too(dice):
    game = table(monsters=[CURSED_GAPER, MONSTRO])
    fight(game, MONSTRO, dice, 4)
    assert attack_stat(game, CURSED_GAPER) == attack_stat(game, MONSTRO) == 2


def test_holy_dinga_heals_who_rolls_a_six_by_one(dice):
    game = table(monsters=[HOLY_DINGA, PALE_FATTY])
    fight(game, PALE_FATTY, dice, 1, 1)
    assert hp(game, A) == 7
    fight(game, PALE_FATTY, dice, 5)
    assert hp(game, A) == 7
    fight(game, PALE_FATTY, dice, 6)
    assert hp(game, A) == 8


def test_chub_heals_two_on_an_attack_roll_of_one(dice):
    game = table(monsters=[CHUB])
    fight(game, CHUB, dice, 6, 6, 6)
    assert monster(game, CHUB).current_hp == 1
    fight(game, CHUB, dice, 1)
    assert monster(game, CHUB).current_hp == 3


@pytest.mark.parametrize(("face", "damage"), [(1, 1), (2, 2), (3, 1)])
def test_horf_deals_one_more_on_a_two(dice, face, damage):
    assert says(HORF) == "On an attack roll of 2, this deals +1 combat damage."
    game = table(monsters=[HORF])
    fight(game, HORF, dice, face)
    assert hp(game, A) == 9 - damage


def test_horf_strengthens_only_its_own_damage(dice):
    game = table(monsters=[HORF, PALE_FATTY])
    fight(game, PALE_FATTY, dice, 2)
    assert hp(game, A) == 8


@pytest.mark.parametrize("again", [False, True])
def test_big_spider_offers_an_attack_that_can_be_skipped(dice, again):
    assert says(BIG_SPIDER) == (
        "When this dies, the active player may attack the monster deck "
        "an additional time."
    )
    game = table(monsters=[BIG_SPIDER], deck=[FLY, FLY])
    fight(game, BIG_SPIDER, dice, 6, 6, 6)
    assert commands(game, EndTurn)
    if again:
        choose_attack(game, AttackMonsterDeck())


def test_a_monster_without_an_ability_offers_no_more_attacks(dice):
    game = table(monsters=[PALE_FATTY], deck=[FLY, FLY])
    fight(game, PALE_FATTY, dice, 6, 6, 6, 6)
    assert not [c for c in game.legal_commands() if c.kind == "DECLARE_ATTACK"]


def test_mega_fatty_heals_one_when_it_deals_damage(dice):
    assert says(MEGA_FATTY) == "Each time this deals combat damage, it heals 1 HP."
    game = table(monsters=[MEGA_FATTY])
    fight(game, MEGA_FATTY, dice, 6, 6)
    assert monster(game, MEGA_FATTY).current_hp == 1
    fight(game, MEGA_FATTY, dice, 1)
    assert monster(game, MEGA_FATTY).current_hp == 2


def test_mega_fatty_heals_only_for_its_own_damage(dice):
    game = table(own=[BOMB_BANG], monsters=[MEGA_FATTY, PALE_FATTY])
    play(game, BOMB_BANG, game.monster_target(0))
    settle(game)
    fight(game, PALE_FATTY, dice, 1)
    assert hp(game, A) == 8
    assert monster(game, MEGA_FATTY).current_hp == 2


@pytest.mark.parametrize(("face", "damage"), [(4, 0), (5, 0), (6, 1)])
def test_carrion_queen_takes_no_combat_damage_on_four_or_five(dice, face, damage):
    assert says(CARRION_QUEEN) == (
        "This takes no combat damage on attack rolls of 4 or 5."
    )
    game = table(monsters=[CARRION_QUEEN])
    fight(game, CARRION_QUEEN, dice, face)
    assert monster(game, CARRION_QUEEN).current_hp == 3 - damage


def test_carrion_queen_takes_other_damage():
    game = table(own=[BOMB_BANG], monsters=[CARRION_QUEEN])
    play(game, BOMB_BANG, game.monster_target(0))
    settle(game)
    assert monster(game, CARRION_QUEEN).current_hp == 2


def test_carrion_queen_protects_only_itself(dice):
    game = table(monsters=[CARRION_QUEEN, FLY], deck=[PALE_FATTY] * 2)
    fight(game, FLY, dice, 4)
    assert [ref.card_id for ref in game.zones.monster_discard.cards] == [FLY]


def test_headless_horseman_survives_its_first_death_of_the_turn(dice):
    assert says(HEADLESS_HORSEMAN) == (
        "The first time this would die each turn, it does not die. "
        "It heals 2 HP and gets +1 evasion and -1 attack until the end of the turn."
    )
    game = table(own=[GOLD_BOMB_BANG_BANG], monsters=[HEADLESS_HORSEMAN])
    play(game, GOLD_BOMB_BANG_BANG, game.monster_target(0))
    settle(game)
    horseman = monster(game, HEADLESS_HORSEMAN)
    assert horseman.current_hp == 2
    assert (horseman.attack_bonus, horseman.evade_bonus) == (-1, 1)
    fight(game, HEADLESS_HORSEMAN, dice, 6, 6)
    assert not game.zones.monster_slots.filled_indices()  # it died the second time


def test_cursed_chest_hurts_only_the_active_player(dice):
    assert says(CURSED_CHEST).splitlines() == [
        "Roll a die:",
        "1-3: The active player takes 1 damage.",
        "4-5: The active player takes 2 damage.",
        "6: The active player searches the treasure deck for a Guppy item, gains it, "
        "then shuffles the deck.",
    ]
    for face, damage in {1: 1, 2: 1, 3: 1, 4: 2, 5: 2, 6: 0}.items():
        game = table(deck=[CURSED_CHEST])
        enter_from_deck(game)
        dice[:] = [face]
        settle(game)
        assert not dice
        assert (hp(game, A), hp(game, B)) == (9 - damage, 9)


def enter_from_deck(game):
    choose_attack(game, AttackMonsterDeck())
    if places := commands(game, PlaceRevealedMonster):
        step(game, places[0])


@pytest.mark.parametrize("count", [0, 1, 2])
def test_we_need_to_go_deeper_returns_monsters_and_adds_an_attack(count):
    assert says(WE_NEED_TO_GO_DEEPER) == (
        "When this enters play, the active player puts any number of non-event "
        "monster cards from the monster discard on top of the monster deck. "
        "When this enters play, the active player may attack an additional time "
        "this turn."
    )
    game = table(
        monsters=[MONSTRO],
        deck=[WE_NEED_TO_GO_DEEPER, PALE_FATTY],
        discard=[FLY, CURSED_CHEST, GAPER],
    )
    enter_from_deck(game)
    picked = []

    def answer(options):
        cards = [c for c in options if isinstance(c, ChooseTarget)]
        names = [getattr(c.target, "card_ref", None) for c in cards]
        if None in names:  # the order of the two abilities
            return options[0]
        assert CURSED_CHEST not in [ref.card_id for ref in names]
        if len(picked) == count:
            return next(c for c in options if isinstance(c, DeclineDecision))
        picked.append(names[0])
        return cards[0]

    settle(game, answer)
    assert len(picked) == count
    below, *deck = game.zones.monster_deck.cards
    assert below.card_id == PALE_FATTY
    assert set(picked) == set(deck)
    declares = [c for c in game.legal_commands() if c.kind == "DECLARE_ATTACK"]
    assert len(declares) == 1  # A already used the attack that found this card


# ── Rewards ─────────────────────────────────────────────────────────────────


def sources_on_the_stack(game, answer=lambda options: options[0]):
    """Settle the game and return the cards whose abilities were on the stack."""
    found = set()
    for _ in range(60):
        contexts = [entry.context for entry in game.stack.items()]
        found |= {c.source.card_ref.card_id for c in contexts if c is not None}
        if game.pending_decision is None and game.stack.empty():
            return found
        asked = game.pending_decision is not None
        step(game, answer(game.legal_commands()) if asked else PassPriority())
    raise AssertionError("the stack did not become empty")


@pytest.mark.parametrize("card", [BIG_SPIDER, DEATH, FAMINE, GREEDLING, WIZOOB])
def test_a_monster_reacts_only_to_its_own_death(card):
    game = table(
        own=[BOMB_BANG, GOLD_BOMB_BANG_BANG],
        monsters=[card, FLY],
        deck=[PALE_FATTY] * 3,
        treasures=[DRY_BABY] * 4,
    )
    game.state.turn_flags.loot_plays_allowed = 2
    play(game, BOMB_BANG, game.monster_target(1))
    assert card not in sources_on_the_stack(game)
    assert [ref.card_id for ref in game.zones.monster_discard.cards] == [FLY]
    play(game, GOLD_BOMB_BANG_BANG, game.monster_target(0))
    assert card in sources_on_the_stack(game)


# HP, DC and ATK, then cents, loot, treasures and souls, from the official pages.
# The page of Famine leaves out the soul that its printed card shows.
ROLL = 5  # the cents of a reward that is rolled, with this face
MONSTERS = [
    ("BIG_SPIDER", (3, 4, 1), 0, 1, 0, 0),
    ("BOOM_FLY", (1, 4, 1), 4, 0, 0, 0),
    ("CARRION_QUEEN", (3, 4, 1), 0, 0, 1, 1),
    ("CHUB", (4, 3, 1), 7, 0, 0, 1),
    ("CLOTTY", (2, 3, 1), 4, 0, 0, 0),
    ("COD_WORM", (2, 5, 0), 3, 0, 0, 0),
    ("CONJOINED_FATTY", (4, 3, 2), 0, 2, 0, 0),
    ("CURSED_GAPER", (2, 4, 1), 3, 0, 0, 0),
    ("CURSED_HORF", (1, 4, 1), 3, 0, 0, 0),
    ("CURSED_KEEPER_HEAD", (2, 4, 1), ROLL, 0, 0, 0),
    ("CURSED_PSY_HORF", (1, 5, 1), 0, 2, 0, 0),
    ("DADDY_LONG_LEGS", (4, 4, 1), 7, 0, 0, 1),
    ("DANK_GLOBIN", (2, 4, 2), 0, 2, 0, 0),
    ("DEATH", (3, 4, 2), 0, 0, 1, 1),
    ("DINGA", (3, 3, 1), ROLL, 0, 0, 0),
    ("DIP", (1, 4, 1), 1, 0, 0, 0),
    ("FAMINE", (2, 3, 1), 0, 3, 0, 1),
    ("FAT_BAT", (3, 5, 1), 0, 0, 1, 0),
    ("FATTY", (4, 2, 1), 0, 1, 0, 0),
    ("FLY", (1, 2, 1), 1, 0, 0, 0),
    ("GREEDLING", (2, 5, 1), 7, 0, 0, 0),
    ("GURDY", (5, 4, 1), 7, 0, 0, 1),
    ("HANGER", (2, 4, 2), 7, 0, 0, 0),
    ("HOLY_DINGA", (3, 3, 1), ROLL, 0, 0, 0),
    ("HOLY_DIP", (1, 4, 1), 1, 0, 0, 0),
    ("HOLY_KEEPER_HEAD", (2, 4, 1), ROLL, 0, 0, 0),
    ("HOPPER", (2, 3, 1), 3, 0, 0, 0),
    ("HORF", (1, 4, 1), 3, 0, 0, 0),
    ("KEEPER_HEAD", (2, 4, 1), ROLL, 0, 0, 0),
    ("LEECH", (1, 4, 2), 0, 1, 0, 0),
    ("LITTLE_HORN", (2, 6, 1), 0, 2, 0, 1),
    ("MEGA_FATTY", (3, 3, 1), 0, 2, 0, 1),
    ("MONSTRO", (4, 4, 1), 6, 0, 0, 1),
    ("MULLIBOOM", (1, 2, 4), 6, 0, 0, 0),
    ("MULLIGAN", (1, 3, 1), 3, 0, 0, 0),
    ("PALE_FATTY", (4, 3, 1), 6, 0, 0, 0),
    ("PIN", (2, 4, 1), 5, 0, 0, 1),
    ("POOTER", (2, 3, 1), 0, 1, 0, 0),
    ("RED_HOST", (2, 3, 2), 5, 0, 0, 0),
    ("SCOLEX", (3, 5, 1), 0, 0, 1, 1),
    ("SPIDER", (1, 4, 1), 0, 1, 0, 0),
    ("SQUIRT", (2, 3, 1), 0, 1, 0, 0),
    ("STONEY", (3, 0, 0), 0, 1, 0, 0),
    ("SWARM_OF_FLIES", (5, 2, 1), 5, 0, 0, 0),
    ("THE_DUKE_OF_FLIES", (4, 3, 1), 0, 2, 0, 1),
    ("TRITE", (1, 5, 1), 0, 2, 0, 0),
    ("WIZOOB", (3, 5, 1), 0, 3, 0, 0),
]


@pytest.mark.parametrize(
    ("card", "stats", "cents", "loot", "treasures", "souls"),
    MONSTERS,
    ids=[row[0] for row in MONSTERS],
)
def test_a_monster_gives_its_printed_reward_when_it_dies(
    monkeypatch, card, stats, cents, loot, treasures, souls
):
    game = table(
        own=[GOLD_BOMB_BANG_BANG] * 2,
        other=[LOOT_COIN] * 3,
        monsters=[card],
        deck=[PALE_FATTY] * 3,
        treasures=[DRY_BABY] * 4,
    )
    monkeypatch.setattr(RNG, "roll_d6", lambda _rng: ROLL)
    game.state.turn_flags.loot_plays_allowed = 2
    found = monster(game, card)
    assert (found.current_hp, found.evade, found.attack) == stats
    bombs = 2 if stats[0] > 3 else 1
    player = game.state.get_player(A)
    before = (player.cents, len(player.hand) - bombs, len(player.items))

    def choose_b(options):  # the ability of a dying monster can ask for a player
        targeted = [c for c in options if getattr(c, "target", None) == PlayerTarget(B)]
        return (targeted or options)[0]

    for _ in range(bombs):
        play(game, GOLD_BOMB_BANG_BANG, game.monster_target(0))
        settle(game, choose_b)
    after = (player.cents, len(player.hand), len(player.items))
    gained = tuple(now - then for now, then in zip(after, before, strict=True))
    assert (*gained, len(player.souls)) == (cents, loot, treasures, souls)
    assert not game.state.get_player(B).souls
    in_discard = [ref.card_id for ref in game.zones.monster_discard.cards]
    assert in_discard == ([] if souls else [card])
