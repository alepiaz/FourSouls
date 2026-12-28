"""The scoring bot uses the cards, and decides from its own view alone."""

from dataclasses import replace

import pytest

from agents.scoring_bot import (
    NEVER,
    _blows,
    _damage_value,
    _death_cost,
    _fight_value,
    _hit_faces,
    _reward,
    _win_chance,
    scoring_policy,
)
from foursouls.batch import BatchConfig, play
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
from foursouls.cards.monsters import (
    CARRION_QUEEN,
    CLOTTY,
    DIP,
    FLY,
    MONSTRO,
    RED_HOST,
)
from foursouls.cards.treasures import (
    DRY_BABY,
    GODHEAD,
    MAMA_MEGA,
    MEAT_BANG,
    THE_D6,
    YUM_HEART,
)
from foursouls.diagnostics import first_divergence
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    ChooseTarget,
    DeclareAttack,
    DeclarePurchase,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import ItemTarget, MonsterTarget, PlayerTarget, SoulTarget
from foursouls.profiles import MIXED_EDITION_DEMO, build_game
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    declare_purchase,
    pass_cycle,
    place_die,
    reach_action,
)

A, B = PlayerId("A"), PlayerId("B")
SCORING = BatchConfig(master_seed=0, policies=("scoring", "scoring"))


def ref(name, card):
    return CardRef(InstanceId(name), card)


def refs(*cards):
    return [ref(f"{card}-{n}", card) for n, card in enumerate(cards)]


def setup(
    *, hand=(), items=(), rival=(), rival_hand=(), monsters=(CLOTTY,), hp=2, **has
):
    """Reach the action phase of A's turn, with these cards on the table."""
    a, b = PlayerState(A, hp, hp), PlayerState(B, hp, hp)
    a.cents = has.get("cents", 0)
    a.hand.extend(ref(f"a-{r.instance_id}", r.card_id) for r in refs(*hand))
    b.hand.extend(ref(f"b-{r.instance_id}", r.card_id) for r in refs(*rival_hand))
    for player, cards in ((a, items), (b, rival)):
        for card in refs(*cards):
            name = InstanceId(f"{player.player_id}-{card.instance_id}")
            player.gain_treasure(CardRef(name, card.card_id))
    if has.get("character"):
        a.character = ItemInPlay(ref("isaac", "ISAAC"), eternal=True)
        b.character = ItemInPlay(ref("eve", "EVE"), eternal=True)
    game = setup_game(
        GameState.from_players([a, b]),
        # A draws no useful card at the start of the turn.
        loot_cards=refs(*[BUTTER_BEAN] * 10),
        monster_cards=refs(*monsters),
        treasure_cards=refs(*has.get("shop", ())),
        rng=RNG(seed=0),
        monster_slot_count=has.get("slots", 1),
        shop_size=2,
        check_conservation=True,
    )
    reach_action(game)
    return game


def choice(game, seat=None, seed=0):
    return scoring_policy(RNG(seed=seed))(game.observe(seat or game.acting_seat))


def attack(game, monkeypatch, *faces):
    """Attack the first monster and stop while the die is on the stack."""
    dice = iter(faces)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(dice))
    choose_attack(game, AttackMonster(0))
    place_die(game)


# ── Whole games ─────────────────────────────────────────────────────────────


def test_bot_plays_whole_games_and_uses_the_cards():
    # run_seed ends a game with an error if a policy returns a command not offered.
    first, second = play(SCORING, 0), play(SCORING, 0)
    assert (first.summary["outcome"], first.summary["error"]) == ("win", None)
    assert first_divergence(first, second) is None
    for seat in MIXED_EDITION_DEMO.seats:
        used = {r["command"]["kind"] for r in first.trace[1:] if r["actor"] == seat}
        assert used >= {"BUY_SHOP", "ACTIVATE_ITEM", "PLAY_LOOT", "ATTACK_MONSTER"}


def test_secrets_do_not_change_a_choice():
    game = build_game(MIXED_EDITION_DEMO, seed=3)
    bots = {seat: scoring_policy(RNG(seed=1)) for seat in game.state.turn_order}
    other = RNG(seed=2)
    compared = 0
    for _ in range(400):
        seat = game.acting_seat
        command = choice(game)
        zones = game.zones
        rival = next(p for s, p in game.state.players.items() if s != seat)
        secrets = [rival.hand, zones.loot_deck.cards]
        hidden = [*secrets, zones.treasure_deck.cards, zones.monster_deck.cards]
        kept = [list(cards) for cards in hidden]
        # Deal the rival another hand from the deck, and shuffle every deck.
        pool = [card for cards in secrets for card in cards]
        other.shuffle(pool)
        size = len(rival.hand)
        rival.hand[:], zones.loot_deck.cards[:] = pool[:size], pool[size:]
        other.shuffle(zones.treasure_deck.cards)
        other.shuffle(zones.monster_deck.cards)
        compared += rival.hand != kept[0]
        assert choice(game) == command
        for cards, before in zip(hidden, kept, strict=True):
            cards[:] = before
        game.step(bots[seat](game.observe(seat)), actor=seat)
    assert compared > 100  # the rival often has a hand to change


def test_equal_offers_are_settled_by_the_seat_rng():
    game = setup(cents=10, shop=(DRY_BABY, MEAT_BANG))
    assert choice(game) == DeclarePurchase()
    declare_purchase(game)
    chosen = {choice(game, seed=seed) for seed in range(20)}
    assert chosen == {BuyShop(0), BuyShop(1)}
    assert choice(game, seed=5) == choice(game, seed=5)


# ── Its own turn ────────────────────────────────────────────────────────────


def test_turn_uses_every_play_before_the_attack():
    # The Dime pays for the item, so it must come first.
    game = setup(
        hand=(DIME, TWO_CENTS),
        shop=(DRY_BABY, DRY_BABY),
        character=True,
        monsters=[FLY],
    )
    kinds = []
    for _ in range(60):
        command = choice(game)
        kinds.append(type(command))
        if isinstance(command, DeclareAttack):
            break
        game.step(command, actor=game.acting_seat)
    order = [kind for kind in kinds if kind is not PassPriority]
    assert order == [
        PlayLoot,
        DeclarePurchase,
        # It goes on playing while the purchase waits for its responses.
        ActivateCharacterAbility,
        PlayLoot,
        BuyShop,
        DeclareAttack,
    ]


def test_most_valuable_play_comes_first():
    game = setup(cents=10, hand=(TWO_CENTS, BOMB_BANG), shop=(DRY_BABY, DRY_BABY))
    assert {type(choice(game, seed=seed)) for seed in range(20)} == {DeclarePurchase}
    game.state.get_player(A).cents = 0
    assert choice(game).card_ref.card_id == TWO_CENTS


def test_bot_ends_the_turn_when_nothing_is_left():
    game = setup()
    game.state.turn_flags.attacks_used = 1
    assert choice(game) == EndTurn()


def test_one_card_at_a_time():
    game = setup(hand=(DIME, TWO_CENTS))
    game.state.turn_flags.loot_plays_allowed = 2
    first = choice(game)
    assert first.card_ref.card_id == DIME
    game.step(first, actor=A)
    assert choice(game) == PassPriority()  # the Dime still waits on the stack
    pass_cycle(game)
    assert choice(game).card_ref.card_id == TWO_CENTS


def test_one_ability_at_a_time(monkeypatch):
    game = setup(items=(THE_D6,), hand=(DICE_SHARD,))
    attack(game, monkeypatch, 1, 1)
    offers = [action.command for action in game.observe(A).actions]
    game.step(next(c for c in offers if isinstance(c, ActivateItem)), actor=A)
    offered = {type(action.command) for action in game.observe(A).actions}
    assert PlayLoot in offered  # the Dice Shard could reroll the same miss
    assert choice(game) == PassPriority()


@pytest.mark.parametrize(
    ("faces", "hits", "misses", "chance"),
    [(3, 1, 1, 0.5), (3, 4, 2, 0.1875), (6, 9, 1, 1), (0, 1, 9, 0), (4, 2, 1, 4 / 9)],
)
def test_chance_to_win_a_fight(faces, hits, misses, chance):
    assert _win_chance(faces, hits, misses) == pytest.approx(chance)


@pytest.mark.parametrize(
    ("monsters", "table", "target"),
    [
        # Monstro gives a soul, but needs 4 hits on a 4+ before the second miss.
        ((MONSTRO, FLY), {}, MONSTRO),  # with no item to lose, it is worth a try
        ((MONSTRO, FLY), {"items": (YUM_HEART,)}, MONSTRO),  # an eternal is safe
        ((MONSTRO, FLY), {"items": (DRY_BABY,)}, FLY),
        ((MONSTRO, FLY), {"items": (MEAT_BANG,), "hp": 6}, MONSTRO),
        # Both fights cost more than they give, so an unknown monster is better.
        ((RED_HOST,) * 3, {"items": (DRY_BABY,), "hp": 1}, None),
    ],
)
def test_attack_choice_weighs_the_reward_against_the_risk(monsters, table, target):
    game = setup(monsters=monsters, slots=2, **table)
    game.step(DeclareAttack(), actor=A)
    pass_cycle(game)
    names = {m.slot: m.card.ref.card_id for m in game.observe(A).monsters}
    command = choice(game)
    if target is None:
        assert command == AttackMonsterDeck()
    else:
        assert names[command.slot_index] == target


def test_bot_taps_its_character_only_when_that_gives_a_loot_play():
    game = setup(hand=(SOUL_HEART,), character=True)
    offered = [action.command for action in game.observe(A).actions]
    assert ActivateCharacterAbility() in offered
    assert choice(game) == DeclareAttack()  # a card can still be played
    game.state.turn_flags.loot_plays_used = 1
    assert choice(game) == ActivateCharacterAbility()
    empty = replace(game.observe(A), hand=())
    assert scoring_policy(RNG(seed=0))(empty) == DeclareAttack()
    game.state.get_player(B).character.untap()
    game.step(PassPriority(), actor=A)
    assert ActivateCharacterAbility() in game.legal_commands(actor=B)
    assert choice(game, B) == PassPriority()  # not on the turn of a rival


@pytest.mark.parametrize(
    ("table", "damage", "blows"),
    [
        ({}, 1, 3),
        ({}, 2, 2),
        ({}, 0, NEVER),
        ({"damage_cap": 1}, 2, 3),
        ({"prevent_damage": 1}, 2, 2),
        ({"prevent_damage": 2}, 2, 3),
        ({"prevent_damage_instances": 1}, 2, 3),
        ({"capped_shields": (2,)}, 1, 4),
        ({"capped_shields": (2, 2)}, 2, 4),
        ({"capped_shields": (2,)}, 6, 1),
    ],
)
def test_blows_that_kill_a_player_with_3_hp(table, damage, blows):
    player = replace(setup(hp=3).observe(A).players[0], **table)
    assert _blows(player, damage) == blows


@pytest.mark.parametrize("fighter", ["rival", "monster"])
def test_damage_that_a_shield_stops_is_worth_nothing(fighter):
    view = setup().observe(A)
    target = view.players[1] if fighter == "rival" else view.monsters[0]
    held = replace(target, capped_shields=(2,))
    assert _damage_value(view, target, 2) > 0
    assert _damage_value(view, held, 2) == 0
    assert _damage_value(view, held, 3) > 0


def test_bonuses_change_the_value_of_a_fight():
    view = setup().observe(A)
    clotty, (me, rival) = view.monsters[0], view.players
    value = _fight_value(view, clotty)
    assert _fight_value(view, replace(clotty, attack_bonus=1)) < value
    assert _fight_value(view, replace(clotty, evade_bonus=1)) < value
    stronger = replace(view, players=(replace(me, attack_bonus=1), rival))
    assert _fight_value(stronger, clotty) > value


@pytest.mark.parametrize(
    ("items", "has", "cost"),
    [
        ((), {}, 1),
        ((), {"cents": 5}, 2),
        ((), {"hand_size": 2}, 4),
        ((DRY_BABY, DRY_BABY), {}, 11),
        ((YUM_HEART,), {}, 1),
    ],
)
def test_death_costs_a_wound_a_cent_a_loot_card_and_an_item(items, has, cost):
    rival = setup(rival=items).observe(A).players[1]
    assert _death_cost(replace(rival, **{"hand_size": 0, **has})) == cost


def test_reward_is_priced_in_cents():
    monster = setup().observe(A).monsters[0]
    prizes = replace(monster, reward=(2, 1, 1, True))
    assert _reward(prizes) == 2 + 3 + 10 + 20
    assert _reward(replace(prizes, reward_coin_roll=True)) == 35 + 3.5


def test_bonus_adds_a_face_but_never_beats_a_six():
    # Empty Vessel adds 1 only on a condition, so the bot does not count on it.
    player = setup(items=(MEAT_BANG, "EMPTY_VESSEL")).observe(A).players[0]
    assert [_hit_faces(player, roll) for roll in (7, 6, 3, 1)] == [0, 2, 5, 6]


def test_monster_without_attack_is_always_worth_a_fight():
    game = setup(monsters=(RED_HOST,) * 3, slots=2, items=(DRY_BABY,), hp=1)
    game.step(DeclareAttack(), actor=A)
    pass_cycle(game)
    view = game.observe(A)
    harmless = tuple(replace(monster, attack=0) for monster in view.monsters)
    chosen = scoring_policy(RNG(seed=0))(replace(view, monsters=harmless))
    assert isinstance(chosen, AttackMonster)


def test_revealed_monster_covers_the_worst_fight():
    game = setup(monsters=(MONSTRO, FLY, DIP), slots=2, items=(DRY_BABY,))
    game.step(DeclareAttack(), actor=A)
    pass_cycle(game)
    game.step(AttackMonsterDeck(), actor=A)
    while game.pending_deck_attack is None:
        pass_cycle(game)
    boss = next(
        m.slot for m in game.observe(A).monsters if m.card.ref.card_id == MONSTRO
    )
    assert choice(game) == PlaceRevealedMonster(boss)


# ── Loot and items ──────────────────────────────────────────────────────────


def test_bomb_kills_the_monster_whose_reward_it_gets():
    game = setup(hand=(BOMB_BANG,), monsters=(FLY,), rival=(DRY_BABY,))
    game.state.get_player(A).cents = 1
    # A Fly gives 1 cent. Only a wound for B is worth as much, never one for A.
    targets = {
        type(command.target)
        for seed in range(20)
        if (command := choice(game, seed=seed))
    }
    assert targets == {MonsterTarget, PlayerTarget}
    assert PlayerTarget(A) not in {choice(game, seed=s).target for s in range(20)}
    game.state.get_player(B).hp = 0  # nothing more to take from a dead player
    assert {type(choice(game, seed=s).target) for s in range(20)} == {MonsterTarget}


def test_gold_bomb_goes_where_it_is_worth_more():
    boss = setup(hand=(GOLD_BOMB_BANG_BANG,), monsters=(CARRION_QUEEN,))
    assert isinstance(choice(boss).target, MonsterTarget)
    rival = setup(hand=(GOLD_BOMB_BANG_BANG,), monsters=(FLY,), rival=(MEAT_BANG,))
    assert choice(rival).target == PlayerTarget(B)


@pytest.mark.parametrize(
    ("table", "used"),
    [
        ({"monsters": (CARRION_QUEEN,)}, True),
        ({"monsters": (FLY,)}, False),
        # With 6 HP nobody dies, so only the item and a wound are lost.
        ({"monsters": (CARRION_QUEEN,), "hp": 6, "items": (DRY_BABY,)}, True),
        ({"monsters": (CLOTTY,), "hp": 6}, False),
        # With 2 HP the death takes a second item, or the only one of the rival.
        ({"monsters": (FLY,), "items": (DRY_BABY,)}, False),
        ({"monsters": (DIP,), "items": (MEAT_BANG,), "rival": (MEAT_BANG,)}, False),
        ({"monsters": (DIP,), "rival": (MEAT_BANG,)}, True),
    ],
)
def test_mama_mega_waits_until_it_gives_more_than_it_takes(table, used):
    game = setup(**{**table, "items": (MAMA_MEGA, *table.get("items", ()))})
    assert isinstance(choice(game), ActivateItem) is used


def test_unknown_effect_is_used_only_without_a_target(monkeypatch):
    for card in (BLANK_RUNE, "CAINS_EYE"):
        game = setup(hand=(card,))
        assert choice(game).card_ref.card_id == card
    # Both cards could change the missed roll, but the bot cannot price them.
    game = setup(items=(GODHEAD,), hand=("I_THE_MAGICIAN",))
    attack(game, monkeypatch, 1)
    offered = {type(action.command) for action in game.observe(A).actions}
    assert offered == {PassPriority, ActivateItem, PlayLoot}
    assert choice(game) == PassPriority()


def test_item_ability_with_its_own_id_is_not_used():
    game = setup(items=("CHAOS",))
    offered = [action.command for action in game.observe(A).actions]
    assert any(isinstance(command, ActivateItem) for command in offered)
    assert choice(game) == DeclareAttack()


# ── Responses and decisions ─────────────────────────────────────────────────


@pytest.mark.parametrize("card", [THE_D6, DICE_SHARD])
@pytest.mark.parametrize(("face", "rerolls"), [(1, True), (6, False)])
def test_bot_rerolls_its_own_miss(monkeypatch, card, face, rerolls):
    in_play = {"items": (card,)} if card == THE_D6 else {"hand": (card,)}
    game = setup(**in_play)
    attack(game, monkeypatch, face)
    assert (choice(game) != PassPriority()) is rerolls


@pytest.mark.parametrize(("face", "rerolls"), [(1, True), (2, False)])
def test_bot_counts_its_bonus_before_a_reroll(monkeypatch, face, rerolls):
    # Clotty needs a 3, and Meat! adds 1 only when the roll becomes final.
    game = setup(items=(THE_D6, MEAT_BANG))
    attack(game, monkeypatch, face)
    assert game.observe(A).combat_preview.is_hit is False
    assert isinstance(choice(game), ActivateItem) is rerolls


def test_bot_rerolls_only_the_attack_roll(monkeypatch):
    game = setup(items=(THE_D6,))
    attack(game, monkeypatch, 1)
    view = game.observe(A)
    other = replace(view.combat_preview, roll_stack_id=99)
    chosen = scoring_policy(RNG(seed=0))(replace(view, combat_preview=other))
    assert chosen == PassPriority()


def test_bot_keeps_a_reroll_that_cannot_hit(monkeypatch):
    game = setup(items=(THE_D6,))
    attack(game, monkeypatch, 1)
    view = game.observe(A)
    hopeless = replace(view.combat_preview, required_roll=7)
    chosen = scoring_policy(RNG(seed=0))(replace(view, combat_preview=hopeless))
    assert chosen == PassPriority()


@pytest.mark.parametrize(("face", "rerolls"), [(1, False), (6, True)])
def test_bot_rerolls_the_hit_of_a_rival_off_turn(monkeypatch, face, rerolls):
    game = setup(rival=(THE_D6,))
    attack(game, monkeypatch, face)
    game.step(PassPriority(), actor=A)
    assert game.acting_seat == B
    assert isinstance(choice(game), ActivateItem) is rerolls


@pytest.mark.parametrize(
    ("face", "seat", "target"),
    [(1, A, PlayerTarget), (6, A, None), (1, B, None), (6, B, MonsterTarget)],
)
def test_shield_answers_the_damage_on_the_stack(monkeypatch, face, seat, target):
    owner = "items" if seat == A else "rival"
    game = setup(**{owner: (YUM_HEART,)})
    assert not isinstance(choice(game), ActivateItem)  # nothing threatens yet
    attack(game, monkeypatch, face)
    assert choice(game) == PassPriority()  # the roll can still change
    pass_cycle(game)
    if seat == B:
        game.step(PassPriority(), actor=A)
    command = choice(game, seat)
    if target is None:
        assert command == PassPriority()
    else:
        assert isinstance(command.target, target)


def test_shield_too_small_to_help_is_kept(monkeypatch):
    # Red Host deals 2 to a player with 1 HP. Soul Heart stops 1, Yum Heart all.
    game = setup(hand=(SOUL_HEART,), monsters=(RED_HOST,), hp=1)
    attack(game, monkeypatch, 1)
    pass_cycle(game)
    assert choice(game) == PassPriority()
    game = setup(items=(YUM_HEART,), monsters=(RED_HOST,), hp=1)
    attack(game, monkeypatch, 1)
    pass_cycle(game)
    assert isinstance(choice(game), ActivateItem)


@pytest.mark.parametrize("first", [YUM_HEART, SOUL_HEART])
def test_second_shield_is_kept_while_the_first_one_holds(monkeypatch, first):
    held = {"items": (first,)} if first == YUM_HEART else {}
    game = setup(hand=(SOUL_HEART, SOUL_HEART), **held)
    game.state.turn_flags.loot_plays_allowed = 2
    attack(game, monkeypatch, 1)
    pass_cycle(game)
    shield = choice(game)
    assert shield.target == PlayerTarget(A)
    game.step(shield, actor=A)
    pass_cycle(game)
    preview = game.observe(A).combat_preview
    assert (preview.damage, preview.finalized) == (1, True)  # still to be dealt
    assert choice(game) == PassPriority()


def test_bean_cancels_a_rival_and_never_itself(monkeypatch):
    game = setup(rival=(THE_D6,), hand=(BUTTER_BEAN,))
    attack(game, monkeypatch, 6)
    game.step(PassPriority(), actor=A)
    game.step(choice(game), actor=B)
    while game.acting_seat != A:
        game.step(PassPriority(), actor=game.acting_seat)
    command = choice(game)
    assert command.card_ref.card_id == BUTTER_BEAN
    view = game.observe(A)
    mine = tuple(
        replace(entry, controller=A, kind=StackKind.TRIGGERED_ABILITY)
        for entry in view.stack
    )
    own = replace(view, stack=mine)
    assert scoring_policy(RNG(seed=0))(own) == PassPriority()


def test_death_takes_the_cheapest_loot_card(monkeypatch):
    game = setup(hand=(DIME, LOOT_COIN, BOMB_BANG), hp=1)
    attack(game, monkeypatch, 1)
    while game.pending_decision is None:
        pass_cycle(game)
    assert choice(game).target.card_ref.card_id == LOOT_COIN


def test_choice_between_cards_takes_from_rivals():
    game = setup(items=(DRY_BABY,), rival=(DRY_BABY,))
    view = game.observe(A)
    mine, theirs = (player.items[0].ref for player in view.players)

    def chosen(*commands):
        actions = tuple(replace(view.actions[0], command=item) for item in commands)
        offers = replace(view, actions=actions)
        return {scoring_policy(RNG(seed=seed))(offers) for seed in range(20)}

    decline = DeclineDecision(1)
    for kind in (ItemTarget, SoulTarget):
        own, other = ChooseTarget(1, kind(A, mine)), ChooseTarget(1, kind(B, theirs))
        assert chosen(own, other, decline) == {other}
        assert chosen(own, decline) == {decline}
    # It cannot tell what the choice of a player does, so it may pick itself.
    unknown = [ChooseTarget(1, PlayerTarget(seat)) for seat in (A, B)]
    assert chosen(*unknown, decline) == {*unknown, decline}
