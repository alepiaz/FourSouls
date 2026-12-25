"""R26 combat, death and rewards pack B: Base Game V2 death-trigger monsters.

Printed card text (Base Game V2, official card pages):
- Mulliboom (HP 1, DC 2, ATK 4; 6 cents): "When this dies, the active player
  deals 3 damage to a player."
- Dank Globin (HP 2, DC 4, ATK 2; 2 loot): "When this dies, the active player
  forces a player to discard 2 loot cards."
- Hanger (HP 2, DC 4, ATK 2; 7 cents): "When this dies, expand shop slots by 1."
- Mulligan (HP 1, DC 3, ATK 1; 3 cents): "When this dies, expand monster slots
  by 1."
- Scolex (boss; HP 3, DC 5, ATK 1; 1 soul, 1 treasure): "Each time this deals
  combat damage to a player, they discard a loot card."

Declared interpretations: a dead seat stays a legal target of "a player" (the
text does not say "living"); the forced player picks the loot cards they
discard; the rulebook's Refilling Slots rule is followed literally, so an
added slot, empty for no monster's death, refills at the next priority, before
the rewards, while the dying monster's slot refills after them; Scolex only
ever sources combat damage, so all damage it deals to a player is combat
damage.
"""

from dataclasses import asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import BLANK_RUNE, BOMB_BANG, LOOT_COIN
from foursouls.cards.monsters import CLOTTY, CURSED_CHEST, FLY, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CardDiscarded,
    CoinsGained,
    DamageDealt,
    EventEntered,
    MonsterDied,
    MonsterEnteredActiveSlot,
    MonsterRewardsGained,
    PlayerDied,
    StackItemPushed,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    BuyShop,
    ChooseTarget,
    DeclareAttack,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import HandCardTarget, MonsterTarget, PlayerTarget
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    declare_attack,
    declare_purchase,
    pass_cycle,
    reach_action,
)

A, B, C = PlayerId("P1"), PlayerId("P2"), PlayerId("P3")
MULLIBOOM = CardId("MULLIBOOM")
GLOBIN = CardId("DANK_GLOBIN")
HANGER = CardId("HANGER")
MULLIGAN = CardId("MULLIGAN")
SCOLEX = CardId("SCOLEX")
PACK = (MULLIBOOM, GLOBIN, HANGER, MULLIGAN, SCOLEX)
# The fallback titles match the official card-page headings.
NAMES = {
    MULLIBOOM: "Mulliboom",
    GLOBIN: "Dank Globin",
    HANGER: "Hanger",
    MULLIGAN: "Mulligan",
    SCOLEX: "Scolex",
}
PRINTED = {
    MULLIBOOM: "mulliboom_death_damage",
    GLOBIN: "dank_globin_death_discard",
    HANGER: "hanger_death_expand_shop",
    MULLIGAN: "mulligan_death_expand_monster",
    SCOLEX: "scolex_combat_damage_discard",
}
TRIGGER = {**dict.fromkeys(PACK, MonsterDied), SCOLEX: DamageDealt}
# Printed HP, DC, ATK, cents, loot, treasure and soul/boss status.
STATS = {
    MULLIBOOM: (1, 2, 4, 6, 0, 0, False),
    GLOBIN: (2, 4, 2, 0, 2, 0, False),
    HANGER: (2, 4, 2, 7, 0, 0, False),
    MULLIGAN: (1, 3, 1, 3, 0, 0, False),
    SCOLEX: (3, 5, 1, 0, 0, 1, True),
}
# The face that hits each card; Scolex needs a 5.
KILL_FACE = {MULLIBOOM: 3, GLOBIN: 4, HANGER: 4, MULLIGAN: 3, SCOLEX: 5}
PACK_INSTANCE = InstanceId("monster-0")
SUBSCRIBED_EVENTS = (MonsterDied, DamageDealt)


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _step(game, command, actor=None):
    actor = actor or game.acting_seat
    assert command in game.legal_commands(actor=actor)
    return list(game.step(command, actor=actor).events)


def _subscriptions(game, card):
    return sorted(
        (entry.ability.definition.ability_id, entry.ability.controller_id)
        for event_type in SUBSCRIBED_EVENTS
        for entry in game.event_dispatcher.subscriptions_for(event_type)
        if entry.ability.source.card_ref == card
    )


def _snapshot(game):
    """Everything a rejected command must leave untouched."""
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
            for event_type in SUBSCRIBED_EVENTS
            for sub in game.event_dispatcher.subscriptions_for(event_type)
        ),
        tuple(sorted(game.pending_monster_refills)),
        tuple(sorted(game.pending_shop_refills)),
        game.zones.monster_slots.size,
        game.zones.shop_slots.size,
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _locations(game, card):
    return [where for where, ref in physical_locations(game) if ref == card]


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


def _game(
    monkeypatch,
    card,
    faces,
    *,
    other=CLOTTY,
    refills=2,
    treasures=4,
    a_hand=(),
    b_hand=(),
    a_cents=0,
    seats=(A, B),
    deck=None,
):
    """Deal the pack card to slot 1 and another monster to slot 2.

    `refills` Flies stay in the monster deck, or `deck` (bottom to top) when
    given, and `treasures` Dry Babies in the treasure deck beyond the two dealt
    to the shop. The deal order is kept and
    the die faces are scripted; every other random choice uses seed 0.
    """
    players = [PlayerState(seat, 10, 10) for seat in seats]
    players[0].cents = a_cents
    players[0].hand.extend(a_hand)
    players[1].hand.extend(b_hand)
    pack = CardRef(PACK_INSTANCE, card)
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup_game(
        GameState.from_players(players),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(16)],
        treasure_cards=[_ref(f"treasure-{n}", DRY_BABY) for n in range(treasures + 2)],
        # The deck deals from its end: the pack card first, then the other.
        monster_cards=[
            *(
                _ref(f"monster-{n + 2}", card)
                for n, card in enumerate(deck if deck is not None else [FLY] * refills)
            ),
            _ref("monster-1", other),
            pack,
        ],
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=2,
        check_conservation=True,
    )
    rolls = iter(faces)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    assert game.zones.monster_slots.get(0).card_ref == pack
    return game, pack, 0


def _first(game, decision):
    return game.legal_commands(actor=decision.owner_id)[0]


def _settle(game, answer=_first):
    """Pass priority and answer choices until the stack is empty."""
    events = []
    for _ in range(40):
        decision = game.pending_decision
        if decision is not None:
            events += game.step(answer(game, decision), actor=decision.owner_id).events
        elif game.stack.empty():
            break
        else:
            events += pass_cycle(game).events
    assert game.stack.empty() and game.pending_decision is None
    return events


def _roll(game, answer=_first):
    """Place and resolve one attack roll and everything it puts on the stack."""
    events = list(pass_cycle(game).events)
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    return events + _settle(game, answer)


def _kill(game, slot, answer=_first):
    """Attack until the monster in the slot dies and the stack is empty."""
    choose_attack(game, AttackMonster(slot))
    events = []
    for _ in range(40):
        events += _roll(game, answer)
        if any(isinstance(e, MonsterDied) for e in events):
            return events
    raise AssertionError("monster did not die")


def _pushed(events, ability_id):
    return [
        e for e in events if isinstance(e, StackItemPushed) and ability_id in e.label
    ]


def _damage(events, *, player=None, slot=None):
    return [
        (e.amount, e.damage_type, e.source_card_ref, e.source_player_id)
        for e in events
        if isinstance(e, DamageDealt)
        and e.target_player_id == player
        and e.target_monster_slot == slot
    ]


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


def _choose(player):
    def answer(game, decision):
        wanted = ChooseTarget(decision.decision_id, PlayerTarget(player))
        # Any later hand-card choice takes the first offered card.
        return (
            wanted
            if wanted in game.legal_commands(actor=decision.owner_id)
            else _first(game, decision)
        )

    return answer


def _hand_ids(game, player):
    return [ref.instance_id for ref in game.state.get_player(player).hand]


def _strip_hand(game, player):
    """Move a hand to the loot discard so the test controls its contents."""
    hand = game.state.get_player(player).hand
    game.zones.loot_discard.cards.extend(hand)
    hand.clear()
    game.assert_card_conservation()


def _assert_exit(game, pack):
    assert _subscriptions(game, pack) == []
    assert game.zone_identities.active_source(pack, zone="monster_slot") is None
    assert len(_locations(game, pack)) == 1
    game.assert_card_conservation()


# ── Definitions and entry ────────────────────────────────────────────────────


@pytest.mark.parametrize("card", PACK)
def test_pack_card_is_registered_with_printed_values_outside_the_default_demo(card):
    definition = get_monster_def(card)
    hp, dc, atk, cents, loot, treasure, soul = STATS[card]
    assert (definition.base_hp, definition.evade, definition.attack) == (hp, dc, atk)
    assert definition.reward_coin == cents
    assert (definition.reward_loot, definition.reward_treasure) == (loot, treasure)
    assert not definition.reward_coin_roll
    assert (definition.has_soul, definition.is_boss) == (soul, soul)
    assert definition.soul_value == 1
    assert not (definition.is_event or definition.is_curse)
    assert [ability.ability_id for ability in definition.abilities] == [PRINTED[card]]
    assert pretty_name(card) == NAMES[card]
    for seed in (0, 1):
        assert card not in _demo_card_ids(build_demo_game(seed=seed))


@pytest.mark.parametrize("card", PACK)
def test_entry_registers_one_listener_and_shows_public_names(monkeypatch, card):
    game, pack, slot = _game(monkeypatch, card, [])
    assert _locations(game, pack) == [f"monster_slots[{slot}]"]
    assert _subscriptions(game, pack) == [(PRINTED[card], A)]
    listeners = game.event_dispatcher.subscriptions_for(TRIGGER[card])
    assert [
        entry.ability.source.card_ref
        for entry in listeners
        if entry.ability.source.card_ref == pack
    ] == [pack]
    hp, dc, atk, cents, loot, treasure, soul = STATS[card]
    for viewer in (A, B):
        text = _public(game, viewer)
        # 1-based slot position and printed values.
        assert (
            f"{slot + 1}. {NAMES[card]} | HP {hp}/{hp} | ATK {atk} | Evasion {dc}"
        ) in text
        assert f"{cents}¢, {loot} loot, {treasure} treasure, {int(soul)} soul" in text
    declare_attack(game)
    offer = f"Attack {NAMES[card]} (HP: {hp}, evade: {dc})"
    assert offer in _public(game, A)
    # Command identities, such as the 0-based attack slot, only with --debug.
    debug = _presentation(game, A, debug=True)
    assert f"{offer} [attack:{slot}]" in debug and RAW_IDENTIFIER.findall(debug)
    game.assert_card_conservation()


@pytest.mark.parametrize("card", PACK)
def test_commands_from_the_wrong_seat_or_window_change_nothing(monkeypatch, card):
    game, pack, slot = _game(monkeypatch, card, [KILL_FACE[card]])
    assert game.acting_seat == A
    _rejected(game, DeclareAttack(), B)
    _rejected(game, AttackMonster(slot), B)
    _rejected(game, AttackMonster(slot), A)  # no attack declared yet
    _rejected(game, BuyShop(game.zones.shop_slots.size), A)  # no such slot
    _rejected(game, AttackMonster(game.zones.monster_slots.size), A)
    choose_attack(game, AttackMonster(slot))
    holder = game.priority.current()
    other = B if holder == A else A
    _rejected(game, PassPriority(), other)
    _rejected(game, EndTurn(), A)
    game.assert_card_conservation()


# ── Mulliboom ────────────────────────────────────────────────────────────────


def test_mulliboom_death_deals_three_damage_from_the_active_player_and_card(
    monkeypatch,
):
    game, boom, slot = _game(monkeypatch, MULLIBOOM, [3], b_hand=())
    choose_attack(game, AttackMonster(slot))
    events = list(pass_cycle(game).events)
    # Resolve until the target choice, then check it before answering.
    for _ in range(10):
        if game.pending_decision is not None:
            break
        events += pass_cycle(game).events
    decision = game.pending_decision
    assert decision.owner_id == A
    assert game.get_legal_actions(actor=B) == []
    assert game.observe(B).decision is None
    offered = game.legal_commands(actor=A)
    assert offered == [
        ChooseTarget(decision.decision_id, PlayerTarget(A)),
        ChooseTarget(decision.decision_id, PlayerTarget(B)),
    ]
    # The monster is dead and cleared but its rewards wait for the trigger.
    assert game.state.get_player(A).cents == 0
    assert any(isinstance(e, MonsterDied) for e in events)
    # Non-owner, unoffered target and stale decision id change nothing.
    _rejected(game, offered[1], B)
    _rejected(game, ChooseTarget(decision.decision_id, PlayerTarget(C)), A)
    _rejected(game, ChooseTarget(decision.decision_id + 1, PlayerTarget(B)), A)
    events += game.step(offered[1], actor=A).events
    events += _settle(game)
    # Active player P1 is the source player, Mulliboom the source card.
    assert _damage(events, player=B) == [(3, "ability", boom, A)]
    assert (game.state.get_player(A).hp, game.state.get_player(B).hp) == (10, 7)
    assert game.state.get_player(A).cents == 6
    assert game.state.get_player(B).cents == 0
    assert len(_pushed(events, PRINTED[MULLIBOOM])) == 1
    # Trigger and its damage resolve before the reward and the slot refill.
    kinds = [type(e) for e in events]
    (trigger_hit,) = [
        i
        for i, e in enumerate(events)
        if isinstance(e, DamageDealt) and e.target_player_id == B and e.amount == 3
    ]
    assert trigger_hit < kinds.index(CoinsGained)
    assert kinds.index(CoinsGained) < kinds.index(MonsterRewardsGained)
    assert kinds.index(MonsterRewardsGained) < kinds.index(MonsterEnteredActiveSlot)
    assert game.zones.monster_slots.get(slot).card_ref.card_id == FLY
    assert game.zones.monster_discard.cards.count(boom) == 1
    _assert_exit(game, boom)


@pytest.mark.parametrize("target", [A, B, C], ids=["self", "other", "dead_seat"])
def test_mulliboom_target_may_be_self_another_or_a_dead_seat(monkeypatch, target):
    game, boom, slot = _game(monkeypatch, MULLIBOOM, [3], seats=(A, B, C))
    # P3 is dead: zero hp and its death already resolved.
    dead = game.state.get_player(C)
    dead.hp, dead.death_resolved = 0, True
    events = _kill(game, slot, _choose(target))
    (hit,) = [e for e in events if isinstance(e, DamageDealt) and e.amount == 3]
    assert (hit.target_player_id, hit.source_player_id) == (target, A)
    assert hit.source_card_ref == boom and hit.damage_type == "ability"
    hp = {seat: game.state.get_player(seat).hp for seat in (A, B, C)}
    assert hp == {A: 7 if target == A else 10, B: 7 if target == B else 10, C: 0}
    assert game.state.get_player(A).cents == 6
    _assert_exit(game, boom)


def test_mulliboom_offers_every_seat_including_dead_ones(monkeypatch):
    game, boom, slot = _game(monkeypatch, MULLIBOOM, [3], seats=(A, B, C))
    dead = game.state.get_player(C)
    dead.hp, dead.death_resolved = 0, True
    choose_attack(game, AttackMonster(slot))
    for _ in range(10):
        if game.pending_decision is not None:
            break
        pass_cycle(game)
    decision = game.pending_decision
    assert [c.target for c in game.legal_commands(actor=A)] == [
        PlayerTarget(A),
        PlayerTarget(B),
        PlayerTarget(C),
    ]
    assert decision.owner_id == A


# ── Off-turn kill: the active player still controls the death trigger ────────


@pytest.mark.parametrize("card", [MULLIBOOM, GLOBIN])
def test_off_turn_kill_leaves_the_choice_and_damage_with_the_active_player(
    monkeypatch, card
):
    """B kills the card with Bomb! on A's turn; "the active player" is still A."""
    bomb = _ref("bomb", BOMB_BANG)
    game, pack, slot = _game(
        monkeypatch, card, [], b_hand=(bomb, *_loot("coin", "rune"))
    )
    # One Bomb! kills the card; Dank Globin starts damaged to its last HP.
    game.zones.monster_slots.get(slot).current_hp = 1
    game.state.turn_flags.extra_loot_plays[str(B)] = 1
    assert game.acting_seat == A
    game.step(PassPriority(), actor=A)
    (play,) = [
        c
        for c in game.legal_commands(actor=B)
        if isinstance(c, PlayLoot)
        and c.card_ref == bomb
        and isinstance(c.target, MonsterTarget)
        and c.target.card_ref == pack
    ]
    events = list(game.step(play, actor=B).events)
    owners = []

    def answer(game, decision):
        owners.append(decision.owner_id)
        return _choose(B)(game, decision)

    events += _settle(game, answer)
    assert any(isinstance(e, MonsterDied) for e in events)
    # The active player A makes the printed choice, not the killer B.
    assert owners[0] == A
    if card == MULLIBOOM:
        assert owners == [A]
        assert _damage(events, player=B) == [(3, "ability", pack, A)]
        assert game.state.get_player(A).cents == 6
    else:
        # B, the forced player, then picks both discarded cards.
        assert owners == [A, B, B]
        # The played Bomb! is discarded too; the forced discards are the hand.
        discards = [
            e for e in events if isinstance(e, CardDiscarded) and e.card_id != BOMB_BANG
        ]
        # B takes the first offered card each time.
        assert [(e.player_id, e.card_id) for e in discards] == [
            (B, LOOT_COIN),
            (B, BLANK_RUNE),
        ]
        assert game.state.get_player(B).hand == []
        # A, the active player, takes the two loot reward.
        assert len(game.state.get_player(A).hand) == 1 + 2
    assert game.state.get_player(B).cents == 0
    assert len(_pushed(events, PRINTED[card])) == 1
    _assert_exit(game, pack)


@pytest.mark.parametrize("card", [MULLIBOOM, GLOBIN, HANGER, MULLIGAN])
def test_death_trigger_ignores_the_death_of_another_monster(monkeypatch, card):
    game, pack, slot = _game(monkeypatch, card, [6, 6], refills=3)
    sizes = (game.zones.monster_slots.size, game.zones.shop_slots.size)
    # A kills Clotty in the other slot; the pack card stays and does not fire.
    events = _kill(game, 1 - slot)
    assert any(isinstance(e, MonsterDied) for e in events)
    assert not _pushed(events, PRINTED[card])
    assert game.pending_decision is None
    assert (game.zones.monster_slots.size, game.zones.shop_slots.size) == sizes
    assert game.zones.monster_slots.get(slot).card_ref == pack
    assert _subscriptions(game, pack) == [(PRINTED[card], A)]
    assert game.state.get_player(A).cents == 4  # Clotty's own reward only
    game.assert_card_conservation()


def test_kill_on_a_later_turn_makes_that_turns_active_player_the_controller(
    monkeypatch,
):
    """Mulliboom entered on A's turn; B kills it on B's turn and controls it."""
    game, boom, slot = _game(monkeypatch, MULLIBOOM, [3])
    complete_turn(game)
    reach_action(game)
    assert game.acting_seat == B
    owners = []

    def answer(game, decision):
        owners.append(decision.owner_id)
        return _choose(A)(game, decision)

    events = _kill(game, slot, answer)
    assert owners == [B]
    assert _damage(events, player=A) == [(3, "ability", boom, B)]
    assert game.state.get_player(A).hp == 7
    assert (game.state.get_player(A).cents, game.state.get_player(B).cents) == (0, 6)
    _assert_exit(game, boom)


# ── Dank Globin ──────────────────────────────────────────────────────────────


def _loot(*names):
    kinds = {"coin": LOOT_COIN, "rune": BLANK_RUNE, "bomb": BOMB_BANG}
    return tuple(_ref(f"hand-{i}-{n}", kinds[n]) for i, n in enumerate(names))


@pytest.mark.parametrize("hand_size", [0, 1, 3])
def test_dank_globin_forces_the_chosen_player_to_discard_up_to_two(
    monkeypatch, hand_size
):
    hand = _loot("coin", "rune", "bomb")[:hand_size]
    game, globin, slot = _game(monkeypatch, GLOBIN, [4, 4], b_hand=hand)
    choose_attack(game, AttackMonster(slot))
    events = []
    chosen_order = []

    def answer(game, decision):
        if decision.owner_id == A:
            assert not chosen_order
            return _choose(B)(game, decision)
        # The forced player owns each hand decision; the other seat cannot act.
        assert decision.owner_id == B
        assert game.get_legal_actions(actor=A) == []
        assert game.observe(A).decision is None
        offered = game.legal_commands(actor=B)
        assert [c.target for c in offered] == [
            HandCardTarget(B, card) for card in game.state.get_player(B).hand
        ]
        _rejected(game, offered[-1], A)
        chosen_order.append(offered[-1].target.card_ref)  # B's own pick
        return offered[-1]

    for _ in range(2):
        events += _roll(game, answer)
    kept = [c for c in hand if c not in chosen_order]
    expected = min(2, hand_size)
    assert len(chosen_order) == expected
    assert game.state.get_player(B).hand == kept
    assert game.zones.loot_discard.cards == chosen_order
    discards = [e for e in events if isinstance(e, CardDiscarded)]
    assert [e.player_id for e in discards] == [B] * expected
    assert len(_pushed(events, PRINTED[GLOBIN])) == 1
    # A takes the two loot reward after the forced discards; A's hand is intact.
    assert len(game.state.get_player(A).hand) == 1 + 2
    assert game.state.get_player(A).cents == 0
    _assert_exit(game, globin)


def test_dank_globin_may_force_its_own_controller_before_the_loot_reward(
    monkeypatch,
):
    hand = _loot("coin", "rune")
    game, globin, slot = _game(monkeypatch, GLOBIN, [4, 4], a_hand=hand)
    hand_after_start = len(game.state.get_player(A).hand)
    assert hand_after_start == 3  # two given plus the turn-start draw
    events = _kill(game, slot, _choose(A))
    discards = [e for e in events if isinstance(e, CardDiscarded)]
    assert [e.player_id for e in discards] == [A, A]
    # The reward loot is drawn after the discards, so it is never discarded.
    assert len(game.state.get_player(A).hand) == 3 - 2 + 2
    kinds = [type(e) for e in events]
    assert kinds.index(CardDiscarded) < kinds.index(MonsterRewardsGained)
    _assert_exit(game, globin)


def test_dank_globin_rejects_a_card_that_is_not_in_the_forced_hand(monkeypatch):
    game, globin, slot = _game(
        monkeypatch, GLOBIN, [4, 4], b_hand=_loot("coin", "rune")
    )
    choose_attack(game, AttackMonster(slot))
    for _ in range(10):
        if game.pending_decision is not None:
            break
        pass_cycle(game)
    game.step(_choose(B)(game, game.pending_decision), actor=A)
    for _ in range(10):
        if game.pending_decision is not None:
            break
        pass_cycle(game)
    decision = game.pending_decision
    assert decision.owner_id == B
    stranger = _ref("stranger", LOOT_COIN)
    _rejected(game, ChooseTarget(decision.decision_id, HandCardTarget(B, stranger)), B)
    _rejected(
        game,
        ChooseTarget(
            decision.decision_id, HandCardTarget(A, game.state.get_player(A).hand[0])
        ),
        B,
    )
    assert len(game.state.get_player(B).hand) == 2


# ── Hanger ───────────────────────────────────────────────────────────────────


def test_hanger_expands_the_shop_and_refills_the_new_slot_from_the_treasure_deck(
    monkeypatch,
):
    game, hanger, slot = _game(monkeypatch, HANGER, [4, 4], a_cents=3)
    assert game.zones.shop_slots.size == 2
    deck_top = game.zones.treasure_deck.cards[-1]
    events = _kill(game, slot)
    assert len(_pushed(events, PRINTED[HANGER])) == 1
    assert game.zones.shop_slots.size == 3
    assert game.zones.shop_slots.get(2) == deck_top
    assert game.zones.shop_slots.get(0) is not None
    assert not game.pending_shop_refills and not game.pending_monster_refills
    # The dying slot is refilled at the same stack boundary, after the rewards.
    kinds = [type(e) for e in events]
    assert kinds.index(CoinsGained) < kinds.index(MonsterEnteredActiveSlot)
    assert game.zones.monster_slots.get(slot).card_ref.card_id == FLY
    assert game.state.get_player(A).cents == 3 + 7
    # The new slot is a public shop slot, purchasable through legal actions.
    declare_purchase(game)
    assert BuyShop(2) in game.legal_commands(actor=A)
    assert "3. Dry Baby" in _public(game, B)
    bought = deck_top
    events = choose_purchase(game, BuyShop(2))
    assert bought in [item.card_ref for item in game.state.get_player(A).items]
    assert game.state.get_player(A).cents == 0
    assert game.zones.shop_slots.size == 3
    assert game.zones.shop_slots.get(2) is not None  # refilled after purchase
    _assert_exit(game, hanger)


def test_hanger_with_no_treasure_supply_leaves_the_new_slot_vacant(monkeypatch):
    game, hanger, slot = _game(monkeypatch, HANGER, [4, 4], treasures=0, a_cents=3)
    assert game.zones.treasure_deck.empty()
    _kill(game, slot)
    assert game.zones.shop_slots.size == 3
    assert game.zones.shop_slots.get(2) is None
    declare_purchase(game)
    choices = game.legal_commands(actor=A)
    assert choices and BuyShop(2) not in choices
    assert not game.pending_shop_refills
    _assert_exit(game, hanger)


# ── Mulligan ─────────────────────────────────────────────────────────────────


def test_mulligan_fills_its_new_slot_before_the_rewards_and_its_own_slot_after(
    monkeypatch,
):
    game, mulligan, slot = _game(monkeypatch, MULLIGAN, [3], refills=3)
    assert game.zones.monster_slots.size == 2
    events = _kill(game, slot)
    assert len(_pushed(events, PRINTED[MULLIGAN])) == 1
    assert game.zones.monster_slots.size == 3
    entered = [
        (i, e.slot_index, e.card_ref)
        for i, e in enumerate(events)
        if isinstance(e, MonsterEnteredActiveSlot)
    ]
    # The new slot is empty for no monster's death, so it refills at the next
    # priority, once the trigger resolves. The dying slot waits for the death's
    # final step, after the rewards.
    assert [(s, c) for _, s, c in entered] == [
        (2, _ref("monster-4", FLY)),
        (0, _ref("monster-3", FLY)),
    ]
    kinds = [type(e) for e in events]
    assert entered[0][0] < kinds.index(CoinsGained)
    assert kinds.index(CoinsGained) < kinds.index(MonsterRewardsGained)
    assert kinds.index(MonsterRewardsGained) < entered[1][0]
    assert all(game.zones.monster_slots.get(i) is not None for i in range(3))
    assert not game.pending_monster_refills
    assert game.state.get_player(A).cents == 3
    assert "3. Fly" in _public(game, B)
    # The new slot is attackable on a later turn through legal actions.
    complete_turn(game)
    reach_action(game)
    assert game.acting_seat == B
    declare_attack(game)
    assert AttackMonster(2) in game.legal_commands(actor=B)
    assert "Attack Fly" in _public(game, B)
    _assert_exit(game, mulligan)


def test_an_event_drawn_into_mulligans_new_slot_resolves_before_the_rewards(
    monkeypatch,
):
    """Cursed Chest fills the new slot and kills A before Mulligan's 3 cents."""
    # Cursed Chest is the top card, so it fills slot 2 once the trigger resolves.
    game, mulligan, slot = _game(
        monkeypatch, MULLIGAN, [3, 1], deck=[FLY, FLY, CURSED_CHEST]
    )
    game.state.get_player(A).hp = 1
    events = _kill(game, slot)
    events += _settle(game)
    kinds = [type(e) for e in events]
    (chest_hit,) = [
        i
        for i, e in enumerate(events)
        if isinstance(e, DamageDealt) and e.target_player_id == A and e.amount == 1
    ]
    (a_died,) = [
        i
        for i, e in enumerate(events)
        if isinstance(e, PlayerDied) and e.player_id == A
    ]
    (entered,) = [e for e in events if isinstance(e, EventEntered)]
    assert (entered.slot_index, entered.card_ref) == (
        2,
        _ref("monster-4", CURSED_CHEST),
    )
    # The event enters and resolves, and A dies, before the death moves on to
    # the rewards; the dying slot refills last.
    assert kinds.index(EventEntered) < chest_hit < a_died < kinds.index(CoinsGained)
    refills = [
        i for i, e in enumerate(events) if isinstance(e, MonsterEnteredActiveSlot)
    ]
    assert kinds.index(MonsterRewardsGained) < refills[-1]
    # The death penalty finds no cents; the active player then gains 3.
    assert game.state.get_player(A).cents == 3
    (where,) = _locations(game, _ref("monster-4", CURSED_CHEST))
    assert not where.startswith("monster_slots")
    assert game.zones.monster_slots.get(2).card_ref == _ref("monster-3", FLY)
    assert game.zones.monster_slots.get(0).card_ref == _ref("monster-2", FLY)
    assert not game.pending_monster_refills
    _assert_exit(game, mulligan)


def test_mulligan_dying_inside_another_death_fills_its_new_slot_at_once(
    monkeypatch,
):
    """Bomb! kills Mulligan while Mulliboom's death trigger waits on the stack."""
    bomb = _ref("bomb", BOMB_BANG)
    game, boom, slot = _game(
        monkeypatch, MULLIBOOM, [3], other=MULLIGAN, refills=3, a_hand=(bomb,)
    )
    mulligan = game.zones.monster_slots.get(1).card_ref
    choose_attack(game, AttackMonster(slot))
    events = list(pass_cycle(game).events)
    for _ in range(20):
        decision = game.pending_decision
        if decision is not None:
            events += game.step(_choose(B)(game, decision), actor=A).events
        elif PRINTED[MULLIBOOM] in game.stack.top().label and game.acting_seat == A:
            break
        else:
            events += pass_cycle(game).events
    (play,) = [
        c
        for c in game.legal_commands(actor=A)
        if isinstance(c, PlayLoot)
        and isinstance(c.target, MonsterTarget)
        and c.target.card_ref == mulligan
    ]
    events += game.step(play, actor=A).events
    events += _settle(game)
    entered = [
        (i, e.slot_index, e.card_ref)
        for i, e in enumerate(events)
        if isinstance(e, MonsterEnteredActiveSlot)
    ]
    rewards = [
        (i, e.card_ref)
        for i, e in enumerate(events)
        if isinstance(e, MonsterRewardsGained)
    ]
    (boom_hit,) = [
        i
        for i, e in enumerate(events)
        if isinstance(e, DamageDealt) and e.target_player_id == B and e.amount == 3
    ]
    # The new slot fills once Mulligan's trigger resolves; each dying slot
    # fills at the end of its own death.
    assert [(s, c) for _, s, c in entered] == [
        (2, _ref("monster-4", FLY)),
        (1, _ref("monster-3", FLY)),
        (0, _ref("monster-2", FLY)),
    ]
    assert [c for _, c in rewards] == [mulligan, boom]
    # Mulligan's death completes before Mulliboom's damage and rewards.
    assert entered[0][0] < rewards[0][0] < entered[1][0] < boom_hit
    assert boom_hit < rewards[1][0] < entered[2][0]
    assert game.state.get_player(A).cents == 3 + 6
    assert not game.death_frames and not game.pending_monster_refills
    _assert_exit(game, boom)
    _assert_exit(game, mulligan)


def test_mulligan_with_no_monster_cards_left_leaves_the_new_slot_vacant(monkeypatch):
    game, mulligan, slot = _game(monkeypatch, MULLIGAN, [3], refills=0)
    events = _kill(game, slot)
    assert game.zones.monster_slots.size == 3
    # The new slot finds no supply while Mulligan still holds its slot; after
    # the rewards the dying slot recycles the Mulligan from the discard.
    assert game.zones.monster_slots.get(2) is None
    entered = [e for e in events if isinstance(e, MonsterEnteredActiveSlot)]
    assert [(e.slot_index, e.card_ref) for e in entered] == [(0, mulligan)]
    assert game.zones.monster_slots.get(0).card_ref == mulligan
    assert game.zones.monster_discard.empty() and game.zones.monster_deck.empty()
    # One live incarnation: the old subscription left once, a new one arrived.
    assert _subscriptions(game, mulligan) == [(PRINTED[MULLIGAN], A)]
    assert game.zone_identities.active_source(mulligan, zone="monster_slot")
    assert not game.pending_monster_refills
    game.assert_card_conservation()


# ── Scolex ───────────────────────────────────────────────────────────────────


def test_scolex_makes_the_attacker_discard_a_loot_card_on_combat_damage(monkeypatch):
    hand = _loot("coin", "rune")
    game, scolex, slot = _game(monkeypatch, SCOLEX, [2], a_hand=hand)
    before = list(game.state.get_player(A).hand)
    choose_attack(game, AttackMonster(slot))
    events = list(pass_cycle(game).events)
    for _ in range(10):
        if game.pending_decision is not None:
            break
        events += pass_cycle(game).events
    decision = game.pending_decision
    # The damaged player owns the choice; the other seat sees nothing.
    assert decision.owner_id == A
    assert game.get_legal_actions(actor=B) == []
    offered = game.legal_commands(actor=A)
    assert [c.target for c in offered] == [HandCardTarget(A, c) for c in before]
    _rejected(game, offered[0], B)
    events += game.step(offered[1], actor=A).events
    events += _settle(game)
    # Miss damage is sourced by the monster card, not by a player.
    assert _damage(events, player=A) == [(1, "combat", scolex, None)]
    (discard,) = [e for e in events if isinstance(e, CardDiscarded)]
    assert discard.player_id == A
    assert game.zones.loot_discard.cards == [before[1]]
    assert game.state.get_player(A).hand == [before[0], *before[2:]]
    assert game.state.get_player(A).hp == 9
    assert len(_pushed(events, PRINTED[SCOLEX])) == 1
    game.assert_card_conservation()


def test_scolex_deals_damage_with_an_empty_hand_and_no_discard(monkeypatch):
    game, scolex, slot = _game(monkeypatch, SCOLEX, [2])
    _strip_hand(game, A)
    choose_attack(game, AttackMonster(slot))
    events = _roll(game)
    assert _damage(events, player=A)[0][0] == 1
    assert not any(isinstance(e, CardDiscarded) for e in events)
    assert game.pending_decision is None
    assert game.state.get_player(A).hp == 9
    game.assert_card_conservation()


def test_scolex_ignores_combat_damage_from_another_monster(
    monkeypatch,
):
    game, scolex, slot = _game(monkeypatch, SCOLEX, [1], other=CLOTTY)
    hand = list(game.state.get_player(A).hand)
    # A misses Clotty: Clotty's combat damage is not Scolex's.
    events = _roll_against(game, 1 - slot)
    assert _damage(events, player=A)
    assert not _pushed(events, PRINTED[SCOLEX])
    assert not any(isinstance(e, CardDiscarded) for e in events)
    assert game.state.get_player(A).hand == hand
    game.assert_card_conservation()


def _roll_against(game, slot):
    choose_attack(game, AttackMonster(slot))
    return _roll(game)


def test_scolex_dies_after_three_hits_and_gives_its_soul_and_a_treasure(monkeypatch):
    game, scolex, slot = _game(monkeypatch, SCOLEX, [5, 5, 5])
    treasure_top = game.zones.treasure_deck.cards[-1]
    events = _kill(game, slot)
    assert not _pushed(events, PRINTED[SCOLEX])
    (death,) = [e for e in events if isinstance(e, MonsterDied)]
    assert (death.card_ref, death.had_soul, death.reward_treasure) == (
        scolex,
        True,
        1,
    )
    player = game.state.get_player(A)
    assert player.souls == [scolex]
    assert _locations(game, scolex) == [f"{A}.souls[0]"]
    assert treasure_top in [item.card_ref for item in player.items]
    assert player.hp == 10 and player.cents == 0
    assert _subscriptions(game, scolex) == []
    assert game.zone_identities.active_source(scolex, zone="monster_slot") is None
    game.assert_card_conservation()


# ── Policy games and replay ──────────────────────────────────────────────────


def _policy_game(card, seed):
    first, second = PlayerState(A, 4, 4), PlayerState(B, 4, 4)
    return setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(16)],
        treasure_cards=[_ref(f"treasure-{n}", DRY_BABY) for n in range(8)],
        monster_cards=[
            CardRef(PACK_INSTANCE, card),
            *(_ref(f"monster-{n}", FLY) for n in range(1, 6)),
        ],
        rng=RNG(seed=seed),
        monster_slot_count=2,
        check_conservation=True,
    )


def _replay_run(card, seed, recorded=None):
    game = _policy_game(card, seed)
    commands, events = [], []

    def submit(command, actor):
        commands.append((actor, command))
        result = game.step(command, actor=actor)
        events.extend(result.events)
        game.assert_card_conservation()

    if recorded is None:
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


@pytest.mark.parametrize("card", PACK)
def test_policy_games_with_the_card_replay_identically(card):
    # Seed 1 reaches each printed trigger within the 400-command bound.
    seed = 1
    commands, first, events = _replay_run(card, seed)
    assert len(commands) > 50
    assert _pushed(events, PRINTED[card])
    _, second, _ = _replay_run(card, seed, list(commands))
    assert second == first
