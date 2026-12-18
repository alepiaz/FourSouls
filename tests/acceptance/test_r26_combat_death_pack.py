"""R26 combat, death and rewards pack A: Base Game V2 roll-trigger monsters.

Printed card text (Base Game V2, official card pages):
- Cursed Horf (HP 1, DC 4, ATK 1; 3 cents), Curse Effect: "Each time a player
  rolls a 2, they take 2 damage."
- Chub (boss; HP 4, DC 3, ATK 1; 1 soul, 7 cents): "Each time the attacking
  player rolls an attack roll of 1, this heals 2 HP."
- Daddy Long Legs (boss; HP 4, DC 4, ATK 1; 1 soul, 7 cents): "Each time the
  attacking player rolls an attack roll of 1, each monster gains +1 DC till
  end of turn."
- Swarm of Flies (HP 5, DC 2, ATK 1; 5 cents): "Each time the attacking player
  rolls an attack roll of 5, they take 1 damage."

The extended rulebook defines the attacking player of an ability on an
attacked monster as the player attacking that monster, so the attack-roll
triggers read only attacks on that card. Every trigger reads the final value
of the roll. Declared deviation: the rulebook names the game as the source of
"they take damage"; Cursed Horf and Swarm of Flies record the card as the
source, like the existing Cursed Psy Horf and Curse of Pain.
"""

from dataclasses import asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import BLANK_RUNE, BOMB_BANG, LOOT_COIN
from foursouls.cards.monsters import CLOTTY, FLY, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CombatRollResult,
    DamageDealt,
    MonsterDied,
    RollFinalized,
    StackItemPushed,
)
from foursouls.engine.monster_stats import monster_evasion
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    DeclareAttack,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.model.stack_metadata import StackKind
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    complete_turn,
    declare_attack,
    pass_cycle,
    reach_action,
)

A, B = PlayerId("P1"), PlayerId("P2")
HORF = CardId("CURSED_HORF")
CHUB = CardId("CHUB")
DADDY = CardId("DADDY_LONG_LEGS")
SWARM = CardId("SWARM_OF_FLIES")
PACK = (HORF, CHUB, DADDY, SWARM)
# The fallback titles match the official card-page headings.
NAMES = {
    HORF: "Cursed Horf",
    CHUB: "Chub",
    DADDY: "Daddy Long Legs",
    SWARM: "Swarm Of Flies",
}
PRINTED = {
    HORF: "cursed_horf_roll_damage",
    CHUB: "chub_attack_roll_heal",
    DADDY: "daddy_long_legs_attack_roll_evasion",
    SWARM: "swarm_of_flies_attack_roll_damage",
}
TRIGGER = {
    HORF: RollFinalized,
    CHUB: CombatRollResult,
    DADDY: CombatRollResult,
    SWARM: CombatRollResult,
}
# Printed HP, DC, ATK, cents, soul and boss status.
STATS = {
    HORF: (1, 4, 1, 3, False),
    CHUB: (4, 3, 1, 7, True),
    DADDY: (4, 4, 1, 7, True),
    SWARM: (5, 2, 1, 5, False),
}
# A physical ID shaped like the dealt cards', so the scan can catch a leak.
PACK_INSTANCE = InstanceId("monster-0")


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _step(game, command, actor=None):
    actor = actor or game.acting_seat
    assert command in game.legal_commands(actor=actor)
    return list(game.step(command, actor=actor).events)


def _subscriptions(game, card):
    return sorted(
        (entry.ability.definition.ability_id, entry.ability.controller_id)
        for event_type in (RollFinalized, CombatRollResult)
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
            for event_type in (RollFinalized, CombatRollResult, MonsterDied)
            for sub in game.event_dispatcher.subscriptions_for(event_type)
        ),
        tuple(
            (monster.current_hp, monster.evade_bonus, monster.attack_bonus)
            for monster in map(game.zones.monster_slots.get, range(2))
            if monster is not None
        ),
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


def _game(monkeypatch, card, faces, *, other=CLOTTY, a_hand=(), b_hand=()):
    """Deal the pack card to slot 1 and another monster to slot 2.

    Two Flies stay in the monster deck to refill a slot after a death. The
    deal order is kept and the die faces are scripted; every other random
    choice uses seed 0.
    """
    first, second = PlayerState(A, 10, 10), PlayerState(B, 10, 10)
    first.hand.extend(a_hand)
    second.hand.extend(b_hand)
    pack = CardRef(PACK_INSTANCE, card)
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(16)],
        treasure_cards=[],
        # The deck deals from its end: the pack card first, then the other.
        monster_cards=[
            _ref("monster-2", FLY),
            _ref("monster-3", FLY),
            _ref("monster-1", other),
            pack,
        ],
        rng=RNG(seed=0),
        monster_slot_count=2,
        check_conservation=True,
    )
    rolls = iter(faces)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    slot = 0
    assert game.zones.monster_slots.get(slot).card_ref == pack
    return game, pack, slot


def _settle(game):
    """Pass priority and answer choices until the stack is empty."""
    events = []
    for _ in range(40):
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


def _roll(game):
    """Place and resolve one attack roll and everything it puts on the stack."""
    events = list(pass_cycle(game).events)
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    return events + _settle(game)


def _pushed(events, ability_id):
    return [
        e for e in events if isinstance(e, StackItemPushed) and ability_id in e.label
    ]


def _damage(events, *, player=None, slot=None):
    return [
        (e.amount, e.damage_type, e.source_card_ref)
        for e in events
        if isinstance(e, DamageDealt)
        and e.target_player_id == player
        and e.target_monster_slot == slot
    ]


def _demo_card_ids(game):
    return {ref.card_id for _, ref in physical_locations(game)}


def _assert_died(game, events, pack, attacker, cents_before, souls_before):
    hp, dc, atk, cents, soul = STATS[pack.card_id]
    (death,) = [e for e in events if isinstance(e, MonsterDied)]
    assert (death.card_ref, death.attacker_id, death.reward_coin) == (
        pack,
        attacker,
        cents,
    )
    assert death.had_soul is soul
    player = game.state.get_player(attacker)
    assert player.cents == cents_before + cents
    if soul:
        assert player.souls == [*souls_before, pack]
        assert _locations(game, pack) == [f"{attacker}.souls[{len(souls_before)}]"]
    else:
        assert player.souls == souls_before
        assert game.zones.monster_discard.cards.count(pack) == 1
        assert len(_locations(game, pack)) == 1
    assert _subscriptions(game, pack) == []
    assert game.zone_identities.active_source(pack, zone="monster_slot") is None
    other = B if attacker == A else A
    assert game.state.get_player(other).cents == 0
    game.assert_card_conservation()


# ── Definitions and entry ────────────────────────────────────────────────────


@pytest.mark.parametrize("card", PACK)
def test_pack_card_is_registered_with_printed_values_outside_the_default_demo(card):
    definition = get_monster_def(card)
    hp, dc, atk, cents, soul = STATS[card]
    assert (definition.base_hp, definition.evade, definition.attack) == (hp, dc, atk)
    assert definition.reward_coin == cents
    assert (definition.reward_loot, definition.reward_treasure) == (0, 0)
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
    assert [entry.ability.source.card_ref for entry in listeners] == [pack]
    hp, dc, atk, cents, soul = STATS[card]
    for viewer in (A, B):
        text = _public(game, viewer)
        # 1-based slot position and printed values.
        assert (
            f"{slot + 1}. {NAMES[card]} | HP {hp}/{hp} | ATK {atk} | Evasion {dc}"
        ) in text
        assert f"{cents}¢, 0 loot, 0 treasure, {int(soul)} soul" in text
    declare_attack(game)
    offer = f"Attack {NAMES[card]} (HP: {hp}, evade: {dc})"
    assert offer in _public(game, A)
    # Command identities, such as the 0-based attack slot, only with --debug.
    debug = _presentation(game, A, debug=True)
    assert f"{offer} [attack:{slot}]" in debug and RAW_IDENTIFIER.findall(debug)
    game.assert_card_conservation()


@pytest.mark.parametrize("card", PACK)
def test_commands_from_the_wrong_seat_or_window_change_nothing(monkeypatch, card):
    face = {HORF: 2, CHUB: 1, DADDY: 1, SWARM: 5}[card]
    game, pack, slot = _game(monkeypatch, card, [face])
    # Only the active player may declare an attack, and only in the open window.
    assert game.acting_seat == A
    _rejected(game, DeclareAttack(), B)
    _rejected(game, AttackMonster(slot), B)
    _rejected(game, AttackMonster(slot), A)  # no attack declared yet

    choose_attack(game, AttackMonster(slot))
    pass_cycle(game)
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    pass_cycle(game)
    trigger = game.stack.top()
    assert trigger.label == f"Ability:{PRINTED[card]}:0"
    holder = game.priority.current()
    other = B if holder == A else A
    _rejected(game, PassPriority(), other)
    _rejected(game, EndTurn(), A)
    _rejected(game, AttackMonster(slot), A)
    _step(game, PassPriority(), holder)
    game.assert_card_conservation()


# ── Cursed Horf ──────────────────────────────────────────────────────────────


def test_cursed_horf_damages_each_roller_of_a_two_with_its_own_damage(monkeypatch):
    # A misses Clotty on a 2: Clotty's miss damage and Horf's 2 damage.
    game, horf, slot = _game(monkeypatch, HORF, [2, 3])
    choose_attack(game, AttackMonster(1 - slot))
    events = _roll(game)
    assert len(_pushed(events, PRINTED[HORF])) == 1
    clotty = game.zones.monster_slots.get(1 - slot).card_ref
    assert _damage(events, player=A) == [(2, "ability", horf), (1, "combat", clotty)]
    assert game.state.get_player(A).hp == 7
    assert game.state.get_player(B).hp == 10

    # A 3 does not trigger Horf.
    events = _roll(game)
    assert not _pushed(events, PRINTED[HORF])
    assert _damage(events, player=A) == []
    assert game.state.get_player(A).hp == 7
    game.assert_card_conservation()


def test_cursed_horf_damages_an_off_turn_roller_not_the_active_player(monkeypatch):
    rune = _ref("rune", BLANK_RUNE)
    game, horf, _ = _game(monkeypatch, HORF, [2], b_hand=(rune,))
    # As in the Cursed Gaper off-turn acceptance, B holds one loot play.
    game.state.turn_flags.extra_loot_plays[str(B)] = 1
    _step(game, PassPriority(), A)
    _step(game, PlayLoot(rune), B)
    events = _settle(game)
    (roll,) = [e for e in events if isinstance(e, RollFinalized)]
    assert (roll.roller, roll.category, roll.value) == (B, RollCategory.NON_ATTACK, 2)
    assert len(_pushed(events, PRINTED[HORF])) == 1
    assert _damage(events, player=B) == [(2, "ability", horf)]
    assert _damage(events, player=A) == []
    assert (game.state.get_player(A).hp, game.state.get_player(B).hp) == (10, 8)
    assert rune in game.zones.loot_discard.cards
    game.assert_card_conservation()


def test_cursed_horf_dies_to_one_hit_and_gives_three_cents(monkeypatch):
    game, horf, slot = _game(monkeypatch, HORF, [4])
    choose_attack(game, AttackMonster(slot))
    events = _roll(game)
    assert not _pushed(events, PRINTED[HORF])
    _assert_died(game, events, horf, A, 0, [])
    assert game.state.get_player(A).hp == 10


# ── Chub ─────────────────────────────────────────────────────────────────────


def test_chub_heals_two_on_an_attack_roll_of_one_before_the_miss(monkeypatch):
    game, chub, slot = _game(monkeypatch, CHUB, [3, 3, 1, 3, 1, 2])
    monster = game.zones.monster_slots.get(slot)
    choose_attack(game, AttackMonster(slot))
    _roll(game)
    _roll(game)
    assert monster.current_hp == 2
    events = _roll(game)
    assert len(_pushed(events, PRINTED[CHUB])) == 1
    labels = [e.label for e in events if isinstance(e, StackItemPushed)]
    # The heal resolves above the pending miss damage.
    assert labels.index(f"Ability:{PRINTED[CHUB]}:0") > labels.index("CombatMissDamage")
    assert monster.current_hp == 4
    assert _damage(events, player=A) == [(1, "combat", chub)]
    assert game.state.get_player(A).hp == 9

    # From 3 HP the heal stops at the printed 4 HP.
    _roll(game)
    assert monster.current_hp == 3
    _roll(game)
    assert monster.current_hp == 4
    # A 2 misses without a heal.
    events = _roll(game)
    assert not _pushed(events, PRINTED[CHUB])
    assert monster.current_hp == 4 and game.state.get_player(A).hp == 7
    game.assert_card_conservation()


def test_chub_ignores_an_attack_roll_of_one_against_another_monster(monkeypatch):
    bomb = _ref("bomb", BOMB_BANG)
    game, chub, slot = _game(monkeypatch, CHUB, [1], a_hand=(bomb,))
    monster = game.zones.monster_slots.get(slot)
    _step(game, PlayLoot(bomb, game.monster_target(slot)), A)
    _settle(game)
    assert monster.current_hp == 3
    # The player attacking Clotty is not Chub's attacking player.
    events = _roll_against(game, 1 - slot)
    assert [e.roll for e in events if isinstance(e, CombatRollResult)] == [1]
    assert not _pushed(events, PRINTED[CHUB])
    assert monster.current_hp == 3
    game.assert_card_conservation()


def _roll_against(game, slot):
    choose_attack(game, AttackMonster(slot))
    return _roll(game)


def test_chub_dies_and_gives_its_soul_and_seven_cents(monkeypatch):
    game, chub, slot = _game(monkeypatch, CHUB, [3, 3, 3, 3])
    choose_attack(game, AttackMonster(slot))
    events = []
    for _ in range(4):
        events += _roll(game)
    assert not _pushed(events, PRINTED[CHUB])
    _assert_died(game, events, chub, A, 0, [])


# ── Daddy Long Legs ──────────────────────────────────────────────────────────


def _evasions(game):
    slots = game.zones.monster_slots
    return tuple(monster_evasion(slots.get(index)) for index in range(2))


def test_daddy_long_legs_raises_each_monster_until_end_of_turn(monkeypatch):
    game, daddy, slot = _game(monkeypatch, DADDY, [2, 1, 4, 5, 5, 5, 5])
    base = list(_evasions(game))
    assert base[slot] == 4 and base[1 - slot] == 3
    choose_attack(game, AttackMonster(slot))
    # A 2 misses without a trigger.
    events = _roll(game)
    assert not _pushed(events, PRINTED[DADDY])
    assert list(_evasions(game)) == base

    # A 1 raises each monster, Daddy Long Legs and Clotty.
    events = _roll(game)
    assert len(_pushed(events, PRINTED[DADDY])) == 1
    assert list(_evasions(game)) == [value + 1 for value in base]
    _public(game, A)
    assert f"{slot + 1}. Daddy Long Legs | HP 4/4 | ATK 1 | Evasion 5" in _public(
        game, B
    )

    # The raised DC turns a 4 into a miss; four 5s kill it.
    events = _roll(game)
    assert not any(e.is_hit for e in events if isinstance(e, CombatRollResult))
    assert game.state.get_player(A).hp == 7
    events = []
    for _ in range(4):
        events += _roll(game)
    _assert_died(game, events, daddy, A, 0, [])
    # The refilled Fly entered after the trigger and keeps its printed DC.
    refill = game.zones.monster_slots.get(slot)
    assert refill.card_ref.card_id == FLY
    assert _evasions(game)[1 - slot] == 4 and monster_evasion(refill) == 2

    complete_turn(game)
    assert _evasions(game)[1 - slot] == 3 and monster_evasion(refill) == 2
    game.assert_card_conservation()


def test_daddy_long_legs_ignores_an_attack_roll_of_one_on_another_monster(
    monkeypatch,
):
    game, daddy, slot = _game(monkeypatch, DADDY, [1])
    base = _evasions(game)
    events = _roll_against(game, 1 - slot)
    assert [e.roll for e in events if isinstance(e, CombatRollResult)] == [1]
    assert not _pushed(events, PRINTED[DADDY])
    assert _evasions(game) == base
    game.assert_card_conservation()


# ── Swarm of Flies ───────────────────────────────────────────────────────────


def test_swarm_of_flies_damages_the_attacker_on_an_attack_roll_of_five(monkeypatch):
    game, swarm, slot = _game(monkeypatch, SWARM, [5, 4])
    monster = game.zones.monster_slots.get(slot)
    choose_attack(game, AttackMonster(slot))
    events = _roll(game)
    assert len(_pushed(events, PRINTED[SWARM])) == 1
    assert _damage(events, player=A) == [(1, "ability", swarm)]
    assert _damage(events, slot=slot) == [(1, "combat", None)]
    # The trigger resolves before the pending hit damage.
    order = [e for e in events if isinstance(e, DamageDealt)]
    assert order[0].target_player_id == A and order[1].target_monster_slot == slot
    assert (game.state.get_player(A).hp, monster.current_hp) == (9, 4)

    events = _roll(game)
    assert not _pushed(events, PRINTED[SWARM])
    assert (game.state.get_player(A).hp, monster.current_hp) == (9, 3)
    game.assert_card_conservation()


def test_swarm_of_flies_ignores_an_attack_roll_of_five_on_another_monster(
    monkeypatch,
):
    game, swarm, slot = _game(monkeypatch, SWARM, [5], other=FLY)
    events = _roll_against(game, 1 - slot)
    assert [e.roll for e in events if isinstance(e, CombatRollResult)] == [5]
    assert not _pushed(events, PRINTED[SWARM])
    assert _damage(events, player=A) == []
    assert game.state.get_player(A).hp == 10
    game.assert_card_conservation()


def test_swarm_of_flies_dies_after_five_hits_and_gives_five_cents(monkeypatch):
    game, swarm, slot = _game(monkeypatch, SWARM, [5, 4, 4, 4, 4])
    choose_attack(game, AttackMonster(slot))
    events = []
    for _ in range(5):
        events += _roll(game)
    assert len(_pushed(events, PRINTED[SWARM])) == 1
    _assert_died(game, events, swarm, A, 0, [])
    assert game.state.get_player(A).hp == 9


# ── Policy games and replay ──────────────────────────────────────────────────


def _policy_game(card, seed):
    first, second = PlayerState(A, 4, 4), PlayerState(B, 4, 4)
    return setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"loot-{n}", LOOT_COIN) for n in range(16)],
        treasure_cards=[],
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
    # Seed 0 reaches each printed trigger within the 400-command bound.
    seed = 0
    commands, first, events = _replay_run(card, seed)
    assert len(commands) > 50
    assert _pushed(events, PRINTED[card])
    _, second, _ = _replay_run(card, seed, list(commands))
    assert second == first
