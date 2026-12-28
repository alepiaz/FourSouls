"""R26 card pack 2, second part: six demo cards follow their official text.

Printed card text (Base Game V2, official card pages):
- Mega Fatty: "Each time this deals combat damage, it heals 1 HP."
- Keeper Head: "Each time this deals combat damage to a player, they lose 2¢."
- Scolex: "Each time this deals combat damage to a player, they discard a loot
  card."
- Boom Fly (HP 1, DC 4, ATK 1, 4¢): "When this dies, it deals 1 damage to each
  player."
- Dinga (HP 3, DC 3, ATK 1, reward "Roll- gain x ¢"): "When this dies on an attack
  roll of 6, double its rewards."
- Cursed Chest: "Roll- 1-3: Take 1 Damage. 4-5: Take 2 Damage. 6: Search the
  treasure deck for a Guppy item, gain it, then shuffle the treasure deck."

Declared interpretations. The extended rulebook, https://foursouls.com/rules/
extended-rulebook/, gives the turn order of an effect on each player, and says
nothing about a search. Only the searcher sees the deck. A Guppy item that is
there must be gained, and all players see which one it is. Without one, the deck
is only shuffled.
"""

from dataclasses import replace

import pytest
from pydantic import ValidationError

from foursouls.cards import monsters
from foursouls.cards.loot import (
    BOMB_BANG,
    BUTTER_BEAN,
    DICE_SHARD,
    LOOT_COIN,
    SOUL_HEART,
)
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import (
    BOOM_FLY,
    CURSED_CHEST,
    DINGA,
    FLY,
    MEGA_FATTY,
    PALE_FATTY,
)
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY, MEAT_BANG, YUM_HEART
from foursouls.cli.render import render_events
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.events import (
    DamageDealt,
    ItemFound,
    MonsterRewardsGained,
    PlayerDied,
)
from foursouls.engine.rng import RNG
from foursouls.model.abilities import (
    AbilityDefinition,
    DamageEachPlayerDefinition,
)
from foursouls.model.commands import (
    AttackMonster,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    PlayLoot,
)
from foursouls.model.refs import CardId
from foursouls.model.target import PlayerTarget, StackItemTarget
from tests.acceptance.test_card_sentences import (
    A,
    B,
    commands,
    enter_from_deck,
    fight,
    hp,
    monster,
    play,
    plays,
    settle,
    slot_of,
    sources_on_the_stack,
    step,
    table,
)
from tests.roll_support import choose_attack, complete_turn, reach_action

KEEPER_HEAD, SCOLEX = CardId("KEEPER_HEAD"), CardId("SCOLEX")


@pytest.fixture(autouse=True)
def ordered_decks(monkeypatch):
    monkeypatch.setattr(RNG, "shuffle", lambda _rng, _cards: None)


@pytest.fixture
def dice(monkeypatch):
    """Give the dice their next faces. A roll that no test asked for fails."""
    faces = []
    monkeypatch.setattr(RNG, "roll_d6", lambda _rng: faces.pop(0))
    return faces


# ── Combat damage ───────────────────────────────────────────────────────────

# No registered card makes these monsters deal other damage, so the test adds it.
STING = AbilityDefinition.model_validate(
    {
        "ability_id": "fixture_sting",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "RollFinalized"},
        "conditions": [{"type": "roll_equals", "value": 6}],
        "targets": [{"type": "active_player"}],
        "effects": [{"type": "deal_damage", "amount": 1}],
    }
)


@pytest.mark.parametrize("card", [MEGA_FATTY, KEEPER_HEAD, SCOLEX])
def test_a_monster_reacts_to_its_combat_damage_and_not_to_other_damage(
    monkeypatch, dice, card
):
    printed = MONSTERS[card]
    changed = replace(printed, abilities=(*printed.abilities, STING))
    monkeypatch.setitem(MONSTERS, card, changed)
    game = table(
        own=[BOMB_BANG, LOOT_COIN, LOOT_COIN], monsters=[card, PALE_FATTY], deck=[FLY]
    )
    player = game.state.get_player(A)
    player.cents = 5
    play(game, BOMB_BANG, game.monster_target(0))
    settle(game)

    def state():
        return monster(game, card).current_hp, player.cents, len(player.hand)

    before = state()
    # The 6 hits Pale Fatty. The added ability makes this monster hurt the player.
    events = fight(game, PALE_FATTY, dice, 6)
    dealt = [e for e in events if isinstance(e, DamageDealt) and e.target_player_id]
    assert [(e.source_card_ref.card_id, e.damage_type) for e in dealt] == [
        (card, "ability")
    ]
    assert hp(game, A) == 8
    assert state() == before

    game = table(own=[LOOT_COIN], monsters=[card])
    player = game.state.get_player(A)
    player.cents = 5
    monster(game, card).current_hp -= 1
    before = state()
    fight(game, card, dice, 1)  # a miss is combat damage
    change = {MEGA_FATTY: (1, 0, 0), KEEPER_HEAD: (0, -2, 0), SCOLEX: (0, 0, -1)}
    assert tuple(b - a for a, b in zip(before, state(), strict=True)) == change[card]


# ── Helpers ─────────────────────────────────────────────────────────────────


def of_type(events, kind):
    return [event for event in events if isinstance(event, kind)]


def everything(game):
    return _digest(_summary(game)), game.rng.get_state(), tuple(game.log.events)


def refused(game, command, actor):
    before = everything(game)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert everything(game) == before


def pass_until(game, ready):
    """Pass priority until ``ready`` is true, and return the events."""
    events = []
    for _ in range(60):
        if ready():
            return events
        events += step(game, PassPriority())
    raise AssertionError("the awaited moment did not come")


def allow_loot(game, player, plays=1):
    game.state.turn_flags.extra_loot_plays[str(player)] = plays


def let_b_play(game, card, target=None):
    """Pass to B, who answers with ``card``."""
    allow_loot(game, B)
    pass_until(game, lambda: game.acting_seat == B)
    return play(game, card, target)


def hits(events):
    """List who took damage, how much, and the card that dealt it, in order."""
    return [
        (e.target_player_id, e.amount, e.source_card_ref and e.source_card_ref.card_id)
        for e in of_type(events, DamageDealt)
        if e.target_player_id
    ]


# ── Boom Fly ────────────────────────────────────────────────────────────────


def test_boom_fly_deals_one_damage_to_each_player_and_then_gives_four_cents(dice):
    game = table(monsters=[BOOM_FLY], deck=[FLY])
    fly = monster(game, BOOM_FLY)
    assert (fly.current_hp, fly.evade, fly.attack) == (1, 4, 1)
    events = fight(game, BOOM_FLY, dice, 3, 4)  # a miss, then the hit that kills it
    assert hits(events) == [(A, 1, BOOM_FLY), (A, 1, BOOM_FLY), (B, 1, BOOM_FLY)]
    kinds = [e.damage_type for e in of_type(events, DamageDealt) if e.target_player_id]
    assert kinds == ["combat", "ability", "ability"]
    last_hit = max(n for n, e in enumerate(events) if isinstance(e, DamageDealt))
    (paid,) = [n for n, e in enumerate(events) if isinstance(e, MonsterRewardsGained)]
    assert last_hit < paid
    assert [p.cents for p in game.state.players.values()] == [4, 0]
    game.assert_card_conservation()


def test_the_log_names_boom_fly_as_the_source_of_its_damage():
    game = table(own=[BOMB_BANG], monsters=[BOOM_FLY], deck=[FLY])
    play(game, BOMB_BANG, game.monster_target(0))
    events = settle(game)
    told = render_events(events)
    assert "Damage from Boom Fly to A" in told and "Damage from Boom Fly to B" in told
    hurt = [e for e in of_type(events, DamageDealt) if e.target_player_id]
    assert [e.source_player_id for e in hurt] == [A, A]


def test_boom_fly_starts_with_the_active_player_when_another_player_kills_it():
    game = table(other=[BOMB_BANG], monsters=[BOOM_FLY], deck=[FLY])
    let_b_play(game, BOMB_BANG, game.monster_target(0))
    events = settle(game)
    assert hits(events) == [(A, 1, BOOM_FLY), (B, 1, BOOM_FLY)]
    assert [p.cents for p in game.state.players.values()] == [4, 0]


def test_boom_fly_can_kill_each_player_in_turn_order():
    game = table(own=[BOMB_BANG], monsters=[BOOM_FLY], deck=[FLY])
    for player in game.state.players.values():
        player.hp = 1
    play(game, BOMB_BANG, game.monster_target(0))
    events = settle(game)
    assert [e.player_id for e in of_type(events, PlayerDied)] == [A, B]
    game.assert_card_conservation()


def test_a_player_can_prevent_the_damage_of_boom_fly():
    game = table(own=[BOMB_BANG], other=[SOUL_HEART], monsters=[BOOM_FLY], deck=[FLY])
    play(game, BOMB_BANG, game.monster_target(0))
    pass_until(game, lambda: not game.zones.monster_slots.filled_indices())
    let_b_play(game, SOUL_HEART, PlayerTarget(B))
    settle(game)
    assert (hp(game, A), hp(game, B)) == (8, 9)


def test_boom_fly_does_nothing_when_the_bomb_is_cancelled():
    game = table(own=[BOMB_BANG], other=[BUTTER_BEAN], monsters=[BOOM_FLY], deck=[FLY])
    play(game, BOMB_BANG, game.monster_target(0))
    let_b_play(game, BUTTER_BEAN)
    events = settle(game)
    assert monster(game, BOOM_FLY).current_hp == 1
    assert hits(events) == []


def test_the_ability_of_boom_fly_cannot_be_cancelled():
    game = table(own=[BOMB_BANG], other=[BUTTER_BEAN], monsters=[BOOM_FLY], deck=[FLY])
    allow_loot(game, B)
    play(game, BOMB_BANG, game.monster_target(0))
    top = game.stack.top
    pass_until(
        game,
        lambda: (
            top() is not None
            and top().context is not None
            and top().context.ability_id == "boom_fly_death_damage"
            and game.acting_seat == B
        ),
    )
    (bean,) = game.state.get_player(B).hand
    assert plays(game, BUTTER_BEAN) == []
    refused(game, PlayLoot(bean, StackItemTarget(top().stack_id)), B)
    settle(game)
    assert (hp(game, A), hp(game, B)) == (8, 8)


def test_only_its_own_death_makes_boom_fly_explode():
    game = table(own=[BOMB_BANG], monsters=[BOOM_FLY, FLY], deck=[PALE_FATTY])
    play(game, BOMB_BANG, game.monster_target(slot_of(game, FLY)))
    assert hits(settle(game)) == []


# ── Dinga ───────────────────────────────────────────────────────────────────


def cents_of(game, player=A):
    return game.state.get_player(player).cents


@pytest.mark.parametrize(
    ("last", "cents"), [(3, 4), (5, 4), (6, 8)], ids=["three", "five", "six"]
)
def test_dinga_doubles_its_rolled_reward_only_on_a_final_six(dice, last, cents):
    game = table(monsters=[DINGA], deck=[FLY])
    found = monster(game, DINGA)
    assert (found.current_hp, found.evade, found.attack) == (3, 3, 1)
    # Two sixes that do not kill it, the last attack roll, then the reward roll.
    fight(game, DINGA, dice, 6, 6, last, 4)
    assert cents_of(game) == cents
    assert cents_of(game, B) == 0
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("rolled", "cents"), [(4, 4), (5, 8), (6, 8)], ids=["four", "five", "six"]
)
def test_dinga_counts_what_changes_the_attack_roll(dice, rolled, cents):
    game = table(items=[MEAT_BANG], monsters=[DINGA], deck=[FLY])  # +1 to attack rolls
    fight(game, DINGA, dice, 4, 4, rolled, 4)
    assert cents_of(game) == cents


def last_attack_roll(game, dice, face):
    """Stop while the third attack roll on Dinga waits, with B to act."""
    dice[:] = [3, 3, face]
    choose_attack(game, AttackMonster(slot_of(game, DINGA)))
    pass_until(game, lambda: not dice and game.acting_seat == B)


@pytest.mark.parametrize(("face", "new", "cents"), [(6, 5, 4), (5, 6, 8)])
def test_a_new_roll_decides_the_reward_of_dinga(dice, face, new, cents):
    game = table(other=[DICE_SHARD], monsters=[DINGA], deck=[FLY])
    allow_loot(game, B)
    last_attack_roll(game, dice, face)
    dice[:] = [new, 4]
    play(game, DICE_SHARD)
    settle(game)
    assert cents_of(game) == cents


def test_dinga_doubles_when_the_new_roll_is_cancelled(dice):
    game = table(own=[BUTTER_BEAN], other=[DICE_SHARD], monsters=[DINGA], deck=[FLY])
    allow_loot(game, B)
    last_attack_roll(game, dice, 6)
    play(game, DICE_SHARD)
    dice[:] = [4]  # only the reward is still rolled
    pass_until(game, lambda: game.acting_seat == A)
    play(game, BUTTER_BEAN)
    settle(game)
    assert cents_of(game) == 8


def test_dinga_is_not_doubled_by_a_bomb_after_a_six(dice):
    game = table(own=[BOMB_BANG], monsters=[DINGA], deck=[FLY])
    fight(game, DINGA, dice, 6, 6)
    play(game, BOMB_BANG, game.monster_target(0))
    dice[:] = [6]  # the reward roll is not an attack roll
    settle(game)
    assert cents_of(game) == 6


def test_dinga_ignores_the_death_of_another_monster(dice):
    game = table(monsters=[DINGA, FLY], deck=[PALE_FATTY])
    dice[:] = [6]
    choose_attack(game, AttackMonster(slot_of(game, FLY)))
    pass_until(game, lambda: not dice)
    assert DINGA not in sources_on_the_stack(game)
    assert cents_of(game) == 1


def test_the_ability_of_dinga_cannot_be_cancelled(dice):
    game = table(other=[BUTTER_BEAN], monsters=[DINGA], deck=[FLY])
    allow_loot(game, B)
    dice[:] = [3, 3, 6]
    choose_attack(game, AttackMonster(0))
    top = game.stack.top
    pass_until(
        game,
        lambda: (
            top() is not None
            and top().context is not None
            and top().context.ability_id == "dinga_double_rewards"
            and game.acting_seat == B
        ),
    )
    (bean,) = game.state.get_player(B).hand
    refused(game, PlayLoot(bean, StackItemTarget(top().stack_id)), B)
    dice[:] = [4]
    settle(game)
    assert cents_of(game) == 8


# ── Cursed Chest ────────────────────────────────────────────────────────────

GUPPYS_HEAD, GUPPYS_PAW = CardId("GUPPYS_HEAD"), CardId("GUPPYS_PAW")
DECK = (DRY_BABY, GUPPYS_HEAD, YUM_HEART, GUPPYS_PAW)
SHOP = (MEAT_BANG, MEAT_BANG)  # the two cards on top fill the shop


@pytest.fixture
def shuffles(monkeypatch):
    """Turn each shuffled pile over, and note the cards that it had."""
    seen = []

    def shuffle(_rng, cards):
        seen.append([card.card_id for card in cards])
        cards.reverse()

    def start():
        monkeypatch.setattr(RNG, "shuffle", shuffle)
        return seen

    return start


def open_chest(dice, face, treasures=DECK, **hands):
    """Reveal Cursed Chest, and stop while its die waits on the stack."""
    game = table(deck=[CURSED_CHEST], treasures=(*treasures, *SHOP), **hands)
    enter_from_deck(game)
    dice[:] = [face]
    pass_until(game, lambda: not dice)
    return game


def search(dice, treasures=DECK, **cards):
    """Let a 6 resolve, and stop at the choice of the searcher."""
    game = open_chest(dice, 6, treasures, **cards)
    pass_until(game, lambda: game.pending_decision is not None)
    return game


def treasure_ids(game):
    return [card.card_id for card in game.zones.treasure_deck.cards]


def items_of(game, player):
    return [item.card_ref.card_id for item in game.state.get_player(player).items]


def test_a_six_of_cursed_chest_finds_a_guppy_item_and_shuffles_the_deck(dice, shuffles):
    game = search(dice)
    seen = shuffles()
    decision = game.pending_decision
    offered = [c.target.card_ref.card_id for c in commands(game, ChooseTarget)]
    assert decision.owner_id == A
    assert sorted(offered) == [GUPPYS_HEAD, GUPPYS_PAW]
    paw = next(
        c
        for c in commands(game, ChooseTarget)
        if c.target.card_ref.card_id == GUPPYS_PAW
    )
    events = step(game, paw)
    events += settle(game)
    (found,) = of_type(events, ItemFound)
    assert (found.player_id, found.deck, found.card_ref) == (
        A,
        "treasure",
        paw.target.card_ref,
    )
    assert (items_of(game, A), items_of(game, B)) == ([GUPPYS_PAW], [])
    # The deck is shuffled once, without the card that left it.
    assert seen == [[DRY_BABY, GUPPYS_HEAD, YUM_HEART]]
    assert treasure_ids(game) == [YUM_HEART, GUPPYS_HEAD, DRY_BABY]
    assert (hp(game, A), hp(game, B)) == (9, 9)
    assert [c.card_id for c in game.zones.monster_discard.cards] == [CURSED_CHEST]
    game.assert_card_conservation()


def test_only_the_searcher_sees_the_treasure_deck(dice):
    game = search(dice)
    mine, other = game.observe(A), game.observe(B)
    assert mine.decision.prompt == (
        "Cursed Chest: choose a Guppy item from the treasure deck to gain"
    )
    hidden = [str(card.instance_id) for card in game.zones.treasure_deck.cards]
    assert all(name in repr(mine) for name in hidden)
    assert not [name for name in hidden if name in repr(other)]
    events = settle(game)
    shown = game.observe(B, events=events).events
    assert [e.card_ref.card_id for e in of_type(shown, ItemFound)] == [GUPPYS_PAW]
    told = render_events(shown)
    assert pretty_name(GUPPYS_PAW) in told
    assert pretty_name(GUPPYS_HEAD) not in told and "Dry Baby" not in told


def test_a_six_without_a_guppy_item_only_shuffles_the_deck(dice, shuffles):
    game = open_chest(dice, 6, (DRY_BABY, YUM_HEART))
    seen = shuffles()
    events = settle(game)
    assert seen == [[DRY_BABY, YUM_HEART]]
    assert treasure_ids(game) == [YUM_HEART, DRY_BABY]
    assert of_type(events, ItemFound) == []
    assert (items_of(game, A), hp(game, A)) == ([], 9)


@pytest.mark.parametrize("face", range(1, 6))
def test_the_other_faces_of_cursed_chest_do_not_touch_the_deck(dice, shuffles, face):
    game = open_chest(dice, face)
    seen = shuffles()
    events = settle(game)
    assert seen == [] and items_of(game, A) == []
    assert hits(events) == [(A, 1 if face < 4 else 2, None)]


@pytest.mark.parametrize(("face", "new", "found"), [(6, 1, []), (1, 6, [GUPPYS_PAW])])
def test_a_new_roll_decides_what_cursed_chest_does(dice, face, new, found):
    game = open_chest(dice, face, other=[DICE_SHARD])
    allow_loot(game, B)
    pass_until(game, lambda: game.acting_seat == B)
    dice[:] = [new]
    play(game, DICE_SHARD)
    settle(game)
    assert items_of(game, A) == found
    assert hp(game, A) == (9 if found else 8)


def test_cursed_chest_searches_when_the_new_roll_is_cancelled(dice):
    game = open_chest(dice, 6, own=[BUTTER_BEAN], other=[DICE_SHARD])
    allow_loot(game, B)
    pass_until(game, lambda: game.acting_seat == B)
    assert plays(game, BUTTER_BEAN) == []  # the die itself cannot be cancelled
    play(game, DICE_SHARD)
    pass_until(game, lambda: game.acting_seat == A)
    play(game, BUTTER_BEAN)
    settle(game)
    assert items_of(game, A) == [GUPPYS_PAW]


def test_the_search_accepts_only_a_guppy_item_from_the_searcher(dice):
    game = search(dice)
    decision = game.pending_decision
    good = commands(game, ChooseTarget)[0]
    index = treasure_ids(game).index(DRY_BABY)
    dry_baby = replace(
        good.target,
        card_ref=game.zones.treasure_deck.cards[index],
        offset=len(DECK) - 1 - index,
    )
    refused(game, ChooseTarget(decision.decision_id, dry_baby), A)
    refused(game, ChooseTarget(decision.decision_id, PlayerTarget(A)), A)
    refused(game, ChooseTarget(decision.decision_id + 1, good.target), A)
    refused(game, DeclineDecision(decision.decision_id), A)
    refused(game, PassPriority(), A)
    refused(game, good, B)
    step(game, good)
    refused(game, good, A)


# No registered card changes the gain of a treasure, so the test adds one.
GAIN_CHANGES = {
    "stop": {"type": "prevent_event"},
    "more": {"type": "modify_event_amount", "delta": 1},
}


@pytest.mark.parametrize("names", [["stop"], ["more"], ["stop", "more"]])
def test_a_replaced_gain_moves_at_most_the_found_card(
    monkeypatch, dice, shuffles, names
):
    added = [
        AbilityDefinition.model_validate(
            {
                "ability_id": name,
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": "TreasureWouldBeAcquired"},
                "effects": [GAIN_CHANGES[name]],
            }
        )
        for name in names
    ]
    changed = replace(MONSTERS[PALE_FATTY], abilities=tuple(added))
    monkeypatch.setitem(MONSTERS, PALE_FATTY, changed)
    game = search(dice, monsters=[FLY, PALE_FATTY])  # the chest covers Fly
    seen = shuffles()

    def stop_first(options):
        targets = [
            getattr(option.target, "ability_instance_id", "") for option in options
        ]
        return next(
            (o for o, t in zip(options, targets, strict=True) if t.endswith(":stop")),
            options[0],
        )

    settle(game, stop_first)
    stopped = "stop" in names
    assert items_of(game, A) == ([] if stopped else [GUPPYS_PAW])
    left = [card for card in DECK if stopped or card != GUPPYS_PAW]
    assert seen == [left]
    assert treasure_ids(game) == left[::-1]
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("effect", "reason"),
    [
        (
            "{type: pile_operation, operation: search, deck: loot, destination: gain}",
            "only a treasure can be gained as an item",
        ),
        (
            "{type: pile_operation, operation: look, count: 1, deck: loot, guppy: true}",
            "search options require a search operation",
        ),
    ],
)
def test_a_wrong_search_on_a_die_face_is_refused_when_loading(tmp_path, effect, reason):
    fixture = tmp_path / "chest.yaml"
    fixture.write_text(
        "CURSED_CHEST:\n"
        "  is_event: true\n"
        "  event_effect:\n"
        "    type: roll_branches\n"
        "    branches:\n"
        f"      6: {effect}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match=reason):
        monsters._load_registry(fixture)


def test_damage_to_each_player_must_be_positive():
    effect = {"type": "damage_each_player", "amount": 1}
    assert DamageEachPlayerDefinition.model_validate(effect).amount == 1
    with pytest.raises(ValidationError, match="greater than 0"):
        DamageEachPlayerDefinition.model_validate({**effect, "amount": 0})


def test_the_corrected_cards_replay_identically(dice):
    def run():
        game = table(
            own=[BOMB_BANG],
            monsters=[BOOM_FLY, DINGA],
            deck=[FLY, CURSED_CHEST, FLY, FLY],
            treasures=(*DECK, *SHOP),
        )
        play(game, BOMB_BANG, game.monster_target(slot_of(game, BOOM_FLY)))
        events = settle(game)
        enter_from_deck(game)
        dice[:] = [6]
        events += settle(game)
        events += complete_turn(game).events
        reach_action(game)
        events += fight(game, DINGA, dice, 3, 3, 6, 5)
        assert items_of(game, A) == [GUPPYS_PAW]
        assert cents_of(game, B) == 10
        return events, everything(game)

    assert run() == run()
