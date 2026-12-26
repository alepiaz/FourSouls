"""R26 cents pack: abilities that make a player gain or lose cents.

Printed card text (Base Game V2, official card pages):
- Eye of Greed: "Each time a player rolls a 5, gain 3 cents."
- The Midas Touch: "Each time a monster dies, gain 3 cents."
- Shiny Rock: "Each time you activate an item, gain 1 cent."
- Greed's Gullet: "Each time you die, before paying penalties, gain 8 cents."
- Holy Dip (HP 1, DC 4, ATK 1; 1 cent): "Each time a player rolls a 1, they
  gain 1 cent."
- Greedling (HP 2, DC 5, ATK 1; 7 cents): "When this dies, the active player
  chooses a player. They lose 7 cents."
- Keeper Head (HP 2, DC 4, ATK 1; roll for cents): "Each time this deals combat
  damage to a player, they lose 2 cents."
- Cursed Keeper Head (same stats and reward): "Each time a player rolls a 1,
  they lose 2 cents."
- Holy Keeper Head (same stats and reward): "Each time a player rolls a 4, they
  gain 2 cents."
- Curse of Greed: "At the end of your turn, lose 4 cents."

Declared interpretations: a player with fewer cents than a loss asks for loses
what they have (extended rulebook, Lose), and a loss is neither a payment nor a
theft; Shiny Rock's trigger goes on the stack above the activation, so it pays
first; Greedling's loss comes before its reward; Keeper Head only ever sources
combat damage, so all damage it deals to a player is combat damage.
"""

from dataclasses import asdict, replace

import pytest
import yaml
from pydantic import ValidationError

from agents.combat_bot import choose_command
from foursouls.cards.bonus_souls import SOUL_OF_GLUTTONY, SOUL_OF_GREED, SOUL_OF_GUPPY
from foursouls.cards.characters import ISAAC, MAGDALENE
from foursouls.cards.loot import (
    BLANK_RUNE,
    BUTTER_BEAN,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
)
from foursouls.cards.monsters import CLOTTY, FLY, _load_registry, get_monster_def
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import DRY_BABY, EYE_OF_GREED, TREASURE_REGISTRY
from foursouls.cards.treasures import _load_registry as _load_treasures
from foursouls.cli.app import build_demo_game
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CharacterActivated,
    CoinsGained,
    CoinsLost,
    CoinsSpent,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    DamageDealt,
    DeathPenaltyPaid,
    EventEntered,
    ItemActivated,
    MonsterDied,
    MonsterRewardsGained,
    PlayerDied,
    RollFinalized,
    StackItemCancelled,
    StackItemPushed,
    TurnEnding,
)
from foursouls.engine.rng import RNG
from foursouls.model.abilities import AbilityDefinition
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    BuyShop,
    ChooseTarget,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import BindingStage, DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import (
    PlayerTarget,
    ReplacementOrderTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.combat import unregister_monster_abilities
from foursouls.rulesets.common.curses import CurseMovement
from foursouls.rulesets.common.effects import LoseCentsEffect
from foursouls.rulesets.common.setup import setup_game
from tests.acceptance.test_viewer_cli import RAW_IDENTIFIER, menu_labels
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    pass_cycle,
    reach_action,
)

A, B, C = PlayerId("P1"), PlayerId("P2"), PlayerId("P3")
EYE = EYE_OF_GREED
MIDAS = CardId("THE_MIDAS_TOUCH")
ROCK = CardId("SHINY_ROCK")
GULLET = CardId("GREEDS_GULLET")
DIP = CardId("HOLY_DIP")
GREEDLING = CardId("GREEDLING")
KEEPER = CardId("KEEPER_HEAD")
CURSED_KEEPER = CardId("CURSED_KEEPER_HEAD")
HOLY_KEEPER = CardId("HOLY_KEEPER_HEAD")
CURSE = CardId("CURSE_OF_GREED")
BLADE = CardId("RAZOR_BLADE")
SPOON = CardId("SPOON_BENDER")
ITEMS = (EYE, MIDAS, ROCK, GULLET)
MONSTERS = (DIP, GREEDLING, KEEPER, CURSED_KEEPER, HOLY_KEEPER)
PACK = (*ITEMS, *MONSTERS, CURSE)
NAMES = {
    EYE: "Eye Of Greed",
    MIDAS: "The Midas Touch",
    ROCK: "Shiny Rock",
    GULLET: "Greed's Gullet",
    DIP: "Holy Dip",
    GREEDLING: "Greedling",
    KEEPER: "Keeper Head",
    CURSED_KEEPER: "Cursed Keeper Head",
    HOLY_KEEPER: "Holy Keeper Head",
    CURSE: "Curse Of Greed",
}
# Ability ID, trigger event and (effect, amount).
PRINTED = {
    EYE: ("eye_of_greed_gain", RollFinalized, ("gain_cents", 3)),
    MIDAS: ("the_midas_touch_gain", MonsterDied, ("gain_cents", 3)),
    ROCK: ("shiny_rock_gain", ItemActivated, ("gain_cents", 1)),
    GULLET: ("greeds_gullet_gain", PlayerDied, ("gain_cents", 8)),
    DIP: ("holy_dip_roll_gain", RollFinalized, ("gain_cents", 1)),
    GREEDLING: ("greedling_death_lose", MonsterDied, ("lose_cents", 7)),
    KEEPER: ("keeper_head_damage_lose", DamageDealt, ("lose_cents", 2)),
    CURSED_KEEPER: ("cursed_keeper_head_roll_lose", RollFinalized, ("lose_cents", 2)),
    HOLY_KEEPER: ("holy_keeper_head_roll_gain", RollFinalized, ("gain_cents", 2)),
    CURSE: ("curse_of_greed_lose", TurnEnding, ("lose_cents", 4)),
}
# Printed HP, DC, ATK, fixed cents and rolled cents.
STATS = {
    DIP: (1, 4, 1, 1, False),
    GREEDLING: (2, 5, 1, 7, False),
    KEEPER: (2, 4, 1, 0, True),
    CURSED_KEEPER: (2, 4, 1, 0, True),
    HOLY_KEEPER: (2, 4, 1, 0, True),
}
# The face each roll monster reacts to and the roller's change in cents.
ROLLS = [(DIP, 1, 1), (CURSED_KEEPER, 1, -2), (HOLY_KEEPER, 4, 2)]
SUBSCRIBED_EVENTS = (
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    DamageDealt,
    EventEntered,
    ItemActivated,
    MonsterDied,
    PlayerDied,
    RollFinalized,
    TurnEnding,
)


def _ref(instance: str, card: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card)


def _step(game, command, actor=None):
    actor = actor or game.acting_seat
    assert command in game.legal_commands(actor=actor)
    return list(game.step(command, actor=actor).events)


def _subscriptions(game, ref):
    return sorted(
        (entry.ability.definition.ability_id, entry.ability.controller_id)
        for event_type in SUBSCRIBED_EVENTS
        for entry in game.event_dispatcher.subscriptions_for(event_type)
        if entry.ability.source.card_ref == ref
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
    )


def _rejected(game, command, actor):
    before = _snapshot(game)
    assert command not in game.legal_commands(actor=actor)
    with pytest.raises(ValueError):
        game.step(command, actor=actor)
    assert _snapshot(game) == before


def _locations(game, ref):
    return [where for where, card in physical_locations(game) if card == ref]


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


def _setup(
    *,
    slots=(CLOTTY, FLY),
    deck=(),
    items=None,
    cents=None,
    hp=None,
    seats=(A, B),
    loot=LOOT_COIN,
    shop=(),
    bonus=False,
):
    """A real game with the named cards; every seat has 10 HP and 10 cents.

    `items` maps a seat to cards already in play, `deck` lists the next
    monsters from the top, and `shop` the first shop cards. Disable shuffling
    to keep that order.
    """
    characters = (ISAAC, MAGDALENE, ISAAC)
    players = [
        PlayerState(
            seat,
            10,
            (hp or {}).get(seat, 10),
            cents=(cents or {}).get(seat, 10),
            character=ItemInPlay(_ref(f"char-{n}", characters[n])),
        )
        for n, seat in enumerate(seats)
    ]
    for seat, owned in (items or {}).items():
        players[seats.index(seat)].items.extend(
            ItemInPlay(_ref(f"item-{seat}-{n}", card)) for n, card in enumerate(owned)
        )
    monsters = (*slots, *deck, *([FLY] * 4))
    treasures = (*shop, *([DRY_BABY] * 5))
    souls = (SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY) if bonus else ()

    def cards(kind, ids):
        # Decks deal from their end.
        return [_ref(f"{kind}-{n}", card) for n, card in enumerate(ids)][::-1]

    return setup_game(
        GameState.from_players(players),
        loot_cards=cards("loot", [loot] * 20),
        treasure_cards=cards("treasure", treasures),
        monster_cards=cards("monster", monsters),
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=len(slots),
        check_conservation=True,
        bonus_soul_cards=cards("bonus", souls),
    )


def _world(monkeypatch, faces=(), **kwargs):
    """Deal in order, script the die and stop in P1's action phase."""
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    game = _setup(**kwargs)
    rolls = iter(faces)
    monkeypatch.setattr(RNG, "roll_d6", lambda _: next(rolls))
    reach_action(game)
    return game


def _first(game, decision):
    return game.legal_commands(actor=decision.owner_id)[0]


def _choose(player):
    def answer(game, decision):
        wanted = ChooseTarget(decision.decision_id, PlayerTarget(player))
        legal = game.legal_commands(actor=decision.owner_id)
        return wanted if wanted in legal else legal[0]

    return answer


def _settle(game, answer=_first):
    """Pass priority and answer choices until the stack is empty."""
    events = []
    for _ in range(60):
        decision = game.pending_decision
        if decision is not None:
            events += game.step(answer(game, decision), actor=decision.owner_id).events
        elif game.stack.empty():
            break
        else:
            events += pass_cycle(game).events
        game.assert_card_conservation()
    assert game.stack.empty() and game.pending_decision is None
    return events


def _roll(game, answer=_first):
    """Place and resolve one attack roll and everything it puts on the stack."""
    events = list(pass_cycle(game).events)
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    return events + _settle(game, answer)


def _attack(game, slot=0, rolls=1, answer=_first):
    choose_attack(game, AttackMonster(slot))
    events = []
    for _ in range(rolls):
        events += _roll(game, answer)
    return events


def _coins(events, *, reason="ability"):
    """Signed committed coin changes, in order."""
    changes = []
    for event in events:
        if isinstance(event, CoinsGained) and event.reason == reason:
            changes.append((event.player_id, event.cents))
        elif isinstance(event, CoinsLost) and event.reason == reason:
            changes.append((event.player_id, -event.amount))
    return changes


def _cents(game):
    return {seat: game.state.get_player(seat).cents for seat in game.state.turn_order}


def _pushed(events, card):
    return [
        event
        for event in events
        if isinstance(event, StackItemPushed) and PRINTED[card][0] in event.label
    ]


def _blade(game, target, actor=A):
    """Activate the actor's Razor Blade and stop before anything resolves."""
    ref = next(
        item.card_ref
        for item in game.state.get_player(actor).items
        if item.card_ref.card_id == BLADE
    )
    command = ActivateItem(
        ref.instance_id, PlayerTarget(target), ability_id="razor_blade_damage"
    )
    return _step(game, command, actor)


def _off_turn_rune(game):
    """B plays a Blank Rune during A's turn; stop with B's die pending."""
    game.state.get_player(B).hand.extend(game.zones.loot_deck.draw(1))
    game.assert_card_conservation()
    _step(game, PassPriority(), A)
    game.state.get_player(B).character.untap()
    _step(game, ActivateCharacterAbility(), B)
    pass_cycle(game)
    _step(game, PassPriority(), A)
    _step(game, PlayLoot(card_ref=game.state.get_player(B).hand[0]), B)
    pass_cycle(game)
    (die,) = game.pending_rolls()
    assert die.roller == B


# ── Definitions ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("card", PACK)
def test_card_is_registered_with_its_printed_ability_outside_the_demo(card):
    ability_id, trigger, change = PRINTED[card]
    definition = TREASURE_REGISTRY[card] if card in ITEMS else get_monster_def(card)
    (ability,) = definition.abilities
    assert ability.ability_id == ability_id
    assert ability.trigger.event_type == trigger.__name__
    assert [(e.type, e.amount) for e in ability.effects] == [change]
    assert pretty_name(card) == NAMES[card]
    if card in ITEMS:
        assert definition.name == NAMES[card]
        assert definition.activation_options() == () and not definition.eternal
    for seed in (0, 1):
        demo = build_demo_game(seed=seed)
        assert card not in {ref.card_id for _, ref in physical_locations(demo)}


@pytest.mark.parametrize("card", MONSTERS)
def test_monster_has_its_printed_stats_and_reward(card):
    definition = get_monster_def(card)
    hp, dc, atk, cents, rolled = STATS[card]
    assert (definition.base_hp, definition.evade, definition.attack) == (hp, dc, atk)
    assert (definition.reward_coin, definition.reward_coin_roll) == (cents, rolled)
    assert definition.reward_loot == definition.reward_treasure == 0
    assert not (definition.has_soul or definition.is_boss or definition.is_event)


def test_curse_of_greed_is_a_curse():
    definition = get_monster_def(CURSE)
    assert definition.is_curse and definition.is_event


# ── The primitive: loader rejections ─────────────────────────────────────────


def _load(tmp_path, effect, *, targets=({"type": "controller"},), **ability):
    entry = {
        "ability_id": "cents",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "MonsterDied"},
        "targets": list(targets),
        "effects": [effect],
        **ability,
    }
    path = tmp_path / "monsters.yaml"
    path.write_text(yaml.safe_dump({"X": {"base_hp": 1, "abilities": [entry]}}))
    return _load_registry(path)


@pytest.mark.parametrize("kind", ["gain_cents", "lose_cents"])
def test_loader_accepts_one_player_and_a_positive_amount_only(tmp_path, kind):
    good = {"type": kind, "amount": 1}
    (loaded,) = _load(tmp_path, good).values()
    assert loaded.abilities[0].effects[0].type == kind
    for effect in (
        {"type": kind, "amount": 0},
        {"type": kind, "amount": -1},
        {"type": kind},
        {"type": kind, "amount": 1, "player": "P1"},
    ):
        with pytest.raises(ValidationError):
            _load(tmp_path, effect)
    for targets in (
        (),
        ({"type": "chosen_monster"},),
        ({"type": "controller"}, {"type": "active_player"}),
    ):
        with pytest.raises(ValidationError, match="one player target"):
            _load(tmp_path, good, targets=targets)
    with pytest.raises(ValidationError, match="triggered ability"):
        _load(tmp_path, good, kind="replacement")
    with pytest.raises(ValidationError, match="triggered ability"):
        _load(tmp_path, good, kind="static", trigger=None)


def _activation(tmp_path, kind, target, *, legacy=False):
    """Load an item whose activation changes cents, with or without a player."""
    effect = {
        "type": "printed_sequence",
        "instructions": [{"type": kind, "amount": 2}],
    }
    if legacy:
        entry = {"tap_effect": effect, "tap_target_type": target}
    else:
        activation = {
            "ability_id": "cents",
            "costs": [{"type": "tap_source"}],
            "target_type": target,
            "effect": effect,
        }
        entry = {"activations": [activation]}
    path = tmp_path / "treasures.yaml"
    path.write_text(yaml.safe_dump({"CENTS_TEST": {"name": "Cents test", **entry}}))
    return _load_treasures(path)[CardId("CENTS_TEST")]


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("kind", ["gain_cents", "lose_cents"])
def test_loader_rejects_an_activation_without_a_player(tmp_path, kind, legacy):
    for target in (None, "player_or_monster", "roll"):
        with pytest.raises(ValueError, match="requires a player target"):
            _activation(tmp_path, kind, target, legacy=legacy)


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize(("kind", "change"), [("gain_cents", 2), ("lose_cents", -2)])
def test_an_activation_changes_the_chosen_players_cents(
    tmp_path, monkeypatch, kind, change, legacy
):
    card = _activation(tmp_path, kind, "player", legacy=legacy)
    monkeypatch.setitem(TREASURE_REGISTRY, card.card_id, card)
    game = _world(monkeypatch, items={A: [card.card_id]})
    (use,) = [
        command
        for command in game.legal_commands(actor=A)
        if isinstance(command, ActivateItem) and command.target == PlayerTarget(B)
    ]
    assert _coins(_step(game, use, A) + _settle(game)) == [(B, change)]
    assert _cents(game) == {A: 10, B: 10 + change}


# ── The primitive: replacements and bonus souls ──────────────────────────────


def _replace_coins(game, event_type, *deltas):
    """Give the monster in slot 2 one coin replacement per delta."""
    monster = game.zones.monster_slots.get(1)
    unregister_monster_abilities(game, monster)
    monster.abilities = tuple(
        AbilityDefinition.model_validate(
            {
                "ability_id": f"change_{n}",
                "kind": "replacement",
                "trigger": {"type": "event", "event_type": event_type.__name__},
                "effects": [{"type": "modify_event_amount", "delta": delta}],
            }
        )
        for n, delta in enumerate(deltas)
    )
    game.sync_monster_abilities()


@pytest.mark.parametrize(("delta", "gained"), [(2, 5), (-1, 2), (-3, 0)])
def test_an_ability_gain_goes_through_a_replacement_once(monkeypatch, delta, gained):
    game = _world(monkeypatch, [5], items={B: [EYE]})
    _replace_coins(game, CoinsWouldBeGained, delta)
    events = _attack(game)
    assert _coins(events) == ([(B, gained)] if gained else [])
    assert _cents(game) == {A: 10, B: 10 + gained}


@pytest.mark.parametrize(("delta", "lost"), [(3, 5), (-1, 1), (-2, 0)])
def test_an_ability_loss_goes_through_a_replacement_once(monkeypatch, delta, lost):
    game = _world(monkeypatch, [2], slots=(KEEPER, FLY))
    _replace_coins(game, CoinsWouldBeLost, delta)
    events = _attack(game)
    assert _coins(events) == ([(A, -lost)] if lost else [])
    assert _cents(game) == {A: 10 - lost, B: 10}


@pytest.mark.parametrize(("first", "lost"), [(0, 0), (1, 3)])
def test_the_losing_player_orders_competing_loss_replacements(monkeypatch, first, lost):
    """Greedling costs B 7: -7 first leaves nothing, +3 first leaves 3."""
    game = _world(monkeypatch, [5, 5], slots=(GREEDLING, FLY))
    _replace_coins(game, CoinsWouldBeLost, -7, 3)
    ordered = []

    def answer(game, decision):
        if decision.kind is not DecisionKind.REPLACEMENT_ORDER:
            return _choose(B)(game, decision)
        assert decision.owner_id == B
        offered = game.legal_commands(actor=B)
        assert all(isinstance(c.target, ReplacementOrderTarget) for c in offered)
        _rejected(game, offered[first], A)
        ordered.append(offered[first])
        return offered[first]

    events = _attack(game, rolls=2, answer=answer)
    assert len(ordered) == 1
    assert _coins(events) == ([(B, -lost)] if lost else [])
    assert game.state.get_player(B).cents == 10 - lost
    # Replacements read the loss as an ability's, not as a death penalty.
    proposal = LoseCentsEffect(B, 7, game).resource_proposal()
    assert proposal == (CoinsWouldBeLost(B, 7, "ability"), B)


def test_an_ability_gain_can_claim_soul_of_greed(monkeypatch):
    game = _world(monkeypatch, [5], items={B: [EYE]}, cents={B: 22}, bonus=True)
    soul = _ref("bonus-0", SOUL_OF_GREED)
    _attack(game)
    assert game.state.get_player(B).cents == 25
    assert game.state.get_player(B).souls == [soul]
    assert _locations(game, soul) == [f"{B}.souls[0]"]


# ── Eye of Greed ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("owner", [A, B, C])
def test_eye_of_greed_pays_its_controller_for_any_players_five(monkeypatch, owner):
    game = _world(monkeypatch, [5, 4], seats=(A, B, C), items={owner: [EYE]})
    events = _attack(game)
    assert _coins(events) == [(owner, 3)]
    assert _cents(game) == {seat: 13 if seat == owner else 10 for seat in (A, B, C)}
    events = _roll(game)
    assert _coins(events) == [] and not _pushed(events, EYE)


def test_eye_of_greed_counts_a_non_attack_roll_of_another_player(monkeypatch):
    game = _world(monkeypatch, [5], items={A: [EYE]}, loot=BLANK_RUNE)
    _off_turn_rune(game)
    events = _settle(game)
    assert _coins(events) == [(A, 3)]
    assert _cents(game) == {A: 13, B: 10}


@pytest.mark.parametrize(("placed", "paid"), [(4, [(B, 3)]), (5, [])])
def test_eye_of_greed_reads_the_final_roll(monkeypatch, placed, paid):
    game = _world(monkeypatch, [placed], items={A: [SPOON], B: [EYE]})
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    (die,) = game.pending_rolls()
    spoon = game.state.get_player(A).items[0].card_ref.instance_id
    (use,) = [
        command
        for command in game.legal_commands(actor=A)
        if isinstance(command, ActivateItem) and command.instance_id == spoon
    ]
    events = _step(game, use, A) + _settle(game)
    (final,) = [e for e in events if isinstance(e, RollFinalized)]
    assert (final.stack_id, final.value) == (die.stack_id, placed + 1)
    assert _coins(events) == paid


def test_two_eyes_each_pay_their_own_controller(monkeypatch):
    game = _world(monkeypatch, [5], items={A: [EYE], B: [EYE]})
    assert sorted(_coins(_attack(game))) == [(A, 3), (B, 3)]


# ── The Midas Touch ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("owner", [A, B, C])
def test_midas_pays_its_controller_when_any_monster_dies(monkeypatch, owner):
    game = _world(monkeypatch, [6], seats=(A, B, C), items={owner: [MIDAS]})
    events = _attack(game, slot=1)
    assert _coins(events) == [(owner, 3)]
    # The Fly's own cent still goes to the active player, after the trigger.
    assert _coins(events, reason="monster_kill") == [(A, 1)]
    kinds = [type(e) for e in events]
    assert kinds.index(CoinsGained) < kinds.index(MonsterRewardsGained)


def test_midas_counts_a_death_outside_combat_but_not_a_player_death(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [BLADE], B: [MIDAS]},
        hp={A: 1},
        loot=GOLD_BOMB_BANG_BANG,
    )
    bomb = game.state.get_player(A).hand[0]
    events = _step(game, PlayLoot(card_ref=bomb, target=game.monster_target(0)), A)
    events += _settle(game)
    dead = [e.card_ref.card_id for e in events if isinstance(e, MonsterDied)]
    assert dead == [CLOTTY]
    assert _coins(events) == [(B, 3)]
    events = _blade(game, A) + _settle(game)
    assert any(isinstance(e, PlayerDied) for e in events)
    assert _coins(events) == []


# ── Shiny Rock ───────────────────────────────────────────────────────────────


def test_shiny_rock_pays_its_controller_before_the_activation_resolves(monkeypatch):
    game = _world(monkeypatch, items={A: [ROCK, BLADE], B: [ROCK]})
    events = _blade(game, B)
    assert [e.player_id for e in events if isinstance(e, ItemActivated)] == [A]
    assert game.stack.top().context.ability_id == PRINTED[ROCK][0]
    assert len(game.stack) == 2 and _cents(game) == {A: 10, B: 10}
    events = list(pass_cycle(game).events)
    # Only the activating player's Rock paid; the blade is still waiting.
    assert _coins(events) == [(A, 1)]
    assert game.state.get_player(B).hp == 10 and len(game.stack) == 1
    events += _settle(game)
    assert game.state.get_player(B).hp == 9
    assert _coins(events) == [(A, 1)] and _cents(game) == {A: 11, B: 10}


def test_shiny_rock_pays_an_off_turn_activation(monkeypatch):
    game = _world(monkeypatch, items={A: [ROCK], B: [ROCK, BLADE]})
    _step(game, PassPriority(), A)
    events = _blade(game, A, actor=B) + _settle(game)
    assert _coins(events) == [(B, 1)]
    assert _cents(game) == {A: 10, B: 11}


def test_shiny_rock_ignores_characters_and_rejected_activations(monkeypatch):
    game = _world(monkeypatch, items={A: [ROCK, BLADE], B: [ROCK]})
    blade = ActivateItem(
        InstanceId("item-P1-1"), PlayerTarget(B), ability_id="razor_blade_damage"
    )
    _rejected(game, blade, B)
    _rejected(game, replace(blade, ability_id="tap"), A)
    game.state.get_player(A).character.untap()
    events = _step(game, ActivateCharacterAbility(), A) + _settle(game)
    assert any(isinstance(e, CharacterActivated) for e in events)
    assert _coins(events) == [] and _cents(game) == {A: 10, B: 10}
    _blade(game, B)
    _settle(game)
    _rejected(game, blade, A)  # tapped, so no second activation and no cent
    assert _cents(game) == {A: 11, B: 10}


@pytest.mark.parametrize("paid_first", [True, False])
def test_shiny_rock_keeps_its_cent_when_the_activation_is_cancelled(
    monkeypatch, paid_first
):
    game = _world(monkeypatch, items={A: [ROCK, BLADE]}, loot=BUTTER_BEAN)
    events = _blade(game, B)
    activation = game.stack.items()[0]
    if paid_first:
        events += pass_cycle(game).events
        assert _coins(events) == [(A, 1)]
    bean = game.state.get_player(A).hand[0]
    events += _step(game, PlayLoot(bean, StackItemTarget(activation.stack_id)), A)
    events += _settle(game)
    cancelled = [e.stack_id for e in events if isinstance(e, StackItemCancelled)]
    assert cancelled == [activation.stack_id]
    assert game.state.get_player(B).hp == 10
    assert _coins(events) == [(A, 1)] and _cents(game) == {A: 11, B: 10}


# ── Greed's Gullet ───────────────────────────────────────────────────────────


def test_greeds_gullet_pays_before_the_death_penalty(monkeypatch):
    game = _world(
        monkeypatch,
        items={A: [BLADE, GULLET], B: [GULLET]},
        hp={B: 1},
        cents={B: 0},
    )
    gullet = _ref("item-P2-0", GULLET)
    assert _subscriptions(game, gullet) == [(PRINTED[GULLET][0], B)]
    events = _blade(game, B) + _settle(game)
    assert [e.player_id for e in events if isinstance(e, PlayerDied)] == [B]
    # Only the dying player's Gullet pays, and the penalty then takes a cent.
    assert _coins(events) == [(B, 8)]
    assert _coins(events, reason="death_penalty") == [(B, -1)]
    assert _cents(game) == {A: 10, B: 7}
    kinds = [type(e) for e in events]
    assert (
        kinds.index(PlayerDied)
        < kinds.index(CoinsGained)
        < kinds.index(DeathPenaltyPaid)
    )
    # The penalty destroyed the Gullet, which stops listening.
    assert _subscriptions(game, gullet) == []
    assert _locations(game, gullet) == ["treasure_discard[0]"]


def test_greeds_gullet_pays_again_when_its_controller_dies_again(monkeypatch):
    game = _world(monkeypatch, items={A: [BLADE], B: [DRY_BABY, GULLET]}, hp={B: 1})
    events = _blade(game, B) + _settle(game)  # the penalty takes Dry Baby
    assert _coins(events) == [(B, 8)]
    for _ in range(2):
        complete_turn(game)
        reach_action(game)
    game.state.get_player(B).hp = 1
    events = _blade(game, B) + _settle(game)
    assert _coins(events) == [(B, 8)]


# ── Roll monsters ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("card", "face", "change"), ROLLS)
def test_roll_monster_moves_the_rollers_cents_on_its_face_only(
    monkeypatch, card, face, change
):
    """The attack is on the other slot: any roll counts, whatever it is for."""
    game = _world(monkeypatch, [face, 3], slots=(CLOTTY, card), seats=(A, B, C))
    events = _attack(game)
    assert _coins(events) == [(A, change)]
    assert _cents(game) == {A: 10 + change, B: 10, C: 10}
    events = _roll(game)
    assert _coins(events) == [] and not _pushed(events, card)


@pytest.mark.parametrize(("card", "face", "change"), ROLLS)
def test_roll_monster_follows_the_off_turn_roller(monkeypatch, card, face, change):
    game = _world(monkeypatch, [face], slots=(card, FLY), loot=BLANK_RUNE)
    _off_turn_rune(game)
    pass_cycle(game)
    assert game.stack.top().context.ability_id == PRINTED[card][0]
    assert _coins(pass_cycle(game).events) == [(B, change)]


# ── Keeper Head ──────────────────────────────────────────────────────────────


def test_keeper_head_takes_two_cents_per_combat_damage_instance(monkeypatch):
    game = _world(monkeypatch, [3, 2, 4], slots=(KEEPER, FLY))
    events = _attack(game, rolls=2)
    assert _coins(events) == [(A, -2), (A, -2)]
    assert _cents(game) == {A: 6, B: 10}
    assert game.state.get_player(A).hp == 8
    assert not any(isinstance(e, CoinsSpent) for e in events)
    assert _coins(_roll(game)) == []  # a hit damages the Keeper, not the player


def test_keeper_head_ignores_other_sources_and_the_other_keeper(monkeypatch):
    game = _world(monkeypatch, [2], slots=(KEEPER, KEEPER), items={A: [BLADE]})
    events = _blade(game, B) + _settle(game)
    assert any(isinstance(e, DamageDealt) for e in events)
    assert _coins(events) == []
    assert _coins(_attack(game, slot=1)) == [(A, -2)]


def test_keeper_head_takes_nothing_for_prevented_damage(monkeypatch):
    game = _world(monkeypatch, [2, 2], slots=(KEEPER, FLY))
    game.state.get_player(A).prevent_damage = 1
    assert _coins(_attack(game)) == [] and game.state.get_player(A).hp == 10
    assert _coins(_roll(game)) == [(A, -2)]


@pytest.mark.parametrize(("held", "lost"), [(2, 2), (1, 1), (0, 0)])
def test_a_loss_takes_only_the_cents_that_are_there(monkeypatch, held, lost):
    game = _world(monkeypatch, [2], slots=(KEEPER, FLY), cents={A: held})
    events = _attack(game)
    assert len(_pushed(events, KEEPER)) == 1
    assert _coins(events) == ([(A, -lost)] if lost else [])
    assert game.state.get_player(A).cents == 0


@pytest.mark.parametrize("card", [KEEPER, CURSED_KEEPER, HOLY_KEEPER])
@pytest.mark.parametrize("face", [1, 4, 6])
def test_keeper_heads_reward_the_active_player_with_a_rolled_amount(
    monkeypatch, card, face
):
    game = _world(monkeypatch, [5, 5, face], slots=(card, FLY))
    head = _ref("monster-0", card)
    events = _attack(game, rolls=2)
    # The dead monster no longer listens to its own reward roll.
    assert _coins(events) == []
    assert _coins(events, reason="monster_kill") == [(A, face)]
    assert _cents(game) == {A: 10 + face, B: 10}
    assert _subscriptions(game, head) == []
    assert _locations(game, head) == ["monster_discard[0]"]


# ── Greedling ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("victim", [A, B, C])
@pytest.mark.parametrize("held", [9, 3, 0])
def test_greedling_takes_up_to_seven_from_the_chosen_player_before_its_reward(
    monkeypatch, victim, held
):
    game = _world(
        monkeypatch,
        [5, 5],
        slots=(GREEDLING, FLY),
        seats=(A, B, C),
        cents={victim: held},
    )
    events = _attack(game, rolls=2, answer=_choose(victim))
    lost = min(7, held)
    assert _coins(events) == ([(victim, -lost)] if lost else [])
    assert _coins(events, reason="monster_kill") == [(A, 7)]
    expected = {A: 10, B: 10, C: 10, victim: held - lost}
    expected[A] += 7
    assert _cents(game) == expected
    (pushed,) = _pushed(events, GREEDLING)
    assert pushed.controller_id == A
    if lost:
        kinds = [type(e) for e in events]
        assert kinds.index(CoinsLost) < kinds.index(CoinsGained)


def test_only_the_active_player_chooses_greedlings_victim(monkeypatch):
    game = _world(monkeypatch, [5, 5], slots=(GREEDLING, FLY))
    choose_attack(game, AttackMonster(0))
    for _ in range(12):
        if game.pending_decision is not None:
            break
        pass_cycle(game)
    decision = game.pending_decision
    assert decision.owner_id == A
    offered = game.legal_commands(actor=A)
    assert [c.target for c in offered] == [PlayerTarget(A), PlayerTarget(B)]
    assert game.legal_commands(actor=B) == []
    _rejected(game, offered[1], B)
    _rejected(game, replace(offered[1], decision_id=decision.decision_id + 1), A)
    stranger = PlayerTarget(PlayerId("P9"))
    _rejected(game, ChooseTarget(decision.decision_id, stranger), A)
    _public(game, A)
    _public(game, B)
    # The choice comes before responses: the ability reaches the stack with it.
    assert decision.stage is BindingStage.PRE_STACK
    assert _pushed(_step(game, offered[1], A), GREEDLING)
    assert game.stack.top().context.selected_targets == (PlayerTarget(B),)
    assert _coins(_settle(game)) == [(B, -7)]


def test_another_monsters_death_does_not_trigger_greedling(monkeypatch):
    game = _world(monkeypatch, [6], slots=(GREEDLING, FLY))
    events = _attack(game, slot=1)
    assert any(isinstance(e, MonsterDied) for e in events)
    assert _coins(events) == [] and not _pushed(events, GREEDLING)


@pytest.mark.parametrize("owner", [A, B])
def test_midas_pays_before_greedling_takes_on_the_same_death(monkeypatch, owner):
    """Monster abilities go on the stack before players', so they resolve last."""
    game = _world(
        monkeypatch,
        [5, 5],
        slots=(GREEDLING, FLY),
        items={owner: [MIDAS]},
        cents={A: 3, B: 3},
    )
    events = _attack(game, rolls=2, answer=_choose(owner))
    pushed = [event.label for event in events if isinstance(event, StackItemPushed)]
    assert [PRINTED[GREEDLING][0] in label for label in pushed[-2:]] == [True, False]
    assert PRINTED[MIDAS][0] in pushed[-1]
    # Midas's three cents are there to be lost; the reward comes after both.
    assert _coins(events) == [(owner, 3), (owner, -6)]
    assert _coins(events, reason="monster_kill") == [(A, 7)]
    assert _cents(game) == ({A: 7, B: 3} if owner == A else {A: 10, B: 0})


# ── Curse of Greed ───────────────────────────────────────────────────────────


def _curse_world(monkeypatch, owner, **kwargs):
    """Kill the Fly in slot 2 so the curse enters, and give it to `owner`."""
    game = _world(monkeypatch, [6], deck=(CURSE,), **kwargs)
    curse = _ref("monster-2", CURSE)
    _attack(game, slot=1, answer=_choose(owner))
    assert game.state.get_player(owner).curses == [curse]
    assert _locations(game, curse) == [f"{owner}.curses[0]"]
    assert _subscriptions(game, curse) == [
        ("curse_discard", owner),
        (PRINTED[CURSE][0], owner),
    ]
    return game, curse


@pytest.mark.parametrize("owner", [A, B])
def test_curse_of_greed_takes_four_at_the_end_of_its_owners_turn_only(
    monkeypatch, owner
):
    game, curse = _curse_world(monkeypatch, owner)
    expected = _cents(game)
    for active in (A, B, A):
        assert game.state.active_player_id == active
        lost = min(4, expected[owner]) if active == owner else 0
        assert _coins(complete_turn(game).events) == ([(owner, -lost)] if lost else [])
        expected[owner] -= lost
        assert _cents(game) == expected
        reach_action(game)
    assert game.state.get_player(owner).curses == [curse]


@pytest.mark.parametrize(("held", "lost"), [(5, 4), (3, 3), (0, 0)])
def test_curse_of_greed_takes_up_to_four(monkeypatch, held, lost):
    game, _ = _curse_world(monkeypatch, B, cents={B: held})
    complete_turn(game)
    reach_action(game)
    events = complete_turn(game).events
    assert len(_pushed(events, CURSE)) == 1
    assert _coins(events) == ([(B, -lost)] if lost else [])
    assert game.state.get_player(B).cents == held - lost


def test_curse_of_greed_follows_a_transfer_to_its_new_owner(monkeypatch):
    game, curse = _curse_world(monkeypatch, B)
    source = game.zone_identities.active_source(curse, zone="curse")
    CurseMovement(game, source, A).apply(game.state)  # no card transfers curses yet
    game.assert_card_conservation()
    assert _locations(game, curse) == [f"{A}.curses[0]"]
    assert _subscriptions(game, curse) == [
        ("curse_discard", A),
        (PRINTED[CURSE][0], A),
    ]
    before = _cents(game)
    assert _coins(complete_turn(game).events) == [(A, -4)]  # A's end
    reach_action(game)
    assert _coins(complete_turn(game).events) == []  # B's end
    assert _cents(game) == {**before, A: before[A] - 4}


def test_curse_of_greed_leaves_with_its_dead_owner(monkeypatch):
    game, curse = _curse_world(monkeypatch, B, items={A: [BLADE]}, hp={B: 1})
    _blade(game, B)
    _settle(game)
    assert game.state.get_player(B).curses == []
    assert _subscriptions(game, curse) == []
    assert _locations(game, curse) == ["monster_discard[1]"]
    before = _cents(game)
    complete_turn(game)
    reach_action(game)
    assert _coins(complete_turn(game).events) == []
    assert _cents(game) == before


# ── Entry, exit and presentation ─────────────────────────────────────────────


@pytest.mark.parametrize("card", ITEMS)
def test_item_listens_from_its_purchase_until_it_leaves_play(monkeypatch, card):
    game = _world(monkeypatch, shop=(card,), items={B: [BLADE]}, hp={A: 1})
    ref = _ref("treasure-0", card)
    assert _subscriptions(game, ref) == []
    assert _locations(game, ref) == ["shop_slots[0]"]
    _rejected(game, BuyShop(0), B)
    assert NAMES[card] in _public(game, B)
    choose_purchase(game, BuyShop(0))
    _settle(game)
    assert _subscriptions(game, ref) == [(PRINTED[card][0], A)]
    # The character's own starting item comes first.
    assert _locations(game, ref) == [f"{A}.items[1]"]
    _step(game, PassPriority(), A)
    _blade(game, A, actor=B)
    _settle(game)  # A dies and the penalty destroys the item
    assert _subscriptions(game, ref) == []
    assert _locations(game, ref) == ["treasure_discard[0]"]


@pytest.mark.parametrize("card", MONSTERS)
def test_monster_listens_from_its_entry_until_its_death(monkeypatch, card):
    game = _world(monkeypatch, [6, 6, 6, 3], deck=(card,))
    ref = _ref("monster-2", card)
    assert _subscriptions(game, ref) == []
    _attack(game, slot=1)
    assert _locations(game, ref) == ["monster_slots[1]"]
    assert [name for name, _ in _subscriptions(game, ref)] == [PRINTED[card][0]]
    assert NAMES[card] in _public(game, B)
    complete_turn(game)
    reach_action(game)
    _attack(game, slot=1, rolls=STATS[card][0])
    assert _subscriptions(game, ref) == []
    assert _locations(game, ref) == ["monster_discard[1]"]


def test_the_event_log_names_gains_and_losses(monkeypatch):
    game = _world(monkeypatch, [2, 5], slots=(KEEPER, FLY), items={B: [EYE]})
    lines = render_events(_attack(game, rolls=2)).splitlines()
    assert "  > P1 loses 2c" in lines and "  > P2 gains 3c" in lines
    text = _public(game, A)
    assert "Keeper Head" in text and "Eye Of Greed" in text
    assert RAW_IDENTIFIER.findall(_presentation(game, A, debug=True))


# ── Replay ───────────────────────────────────────────────────────────────────


def _next_command(game, actor):
    """Use a charged Razor Blade on another seat, otherwise ask the policy."""
    blades = [
        command
        for command in game.legal_commands(actor=actor)
        if isinstance(command, ActivateItem)
        and command.ability_id == "razor_blade_damage"
        and command.target != PlayerTarget(actor)
    ]
    return blades[0] if blades else choose_command(game.observe(actor))


def _play(card, recorded=None):
    """Let the policy play both seats, or resubmit the recorded commands."""
    item = card in ITEMS
    game = _setup(
        slots=(card, card) if card in MONSTERS else (CLOTTY, FLY),
        deck=() if item else (card,) * 3,
        items={A: [card, BLADE], B: [card, BLADE]} if item else None,
        # One Razor Blade kills a Greed's Gullet holder.
        hp={A: 1, B: 1} if card == GULLET else {A: 2, B: 2},
    )
    commands, events = [], []
    for n in range(400 if recorded is None else len(recorded)):
        if game.game_over:
            break
        if recorded is None:
            actor = game.acting_seat
            command = _next_command(game, actor)
        else:
            actor, command = recorded[n]
        commands.append((actor, command))
        events += game.step(command, actor=actor).events
        game.assert_card_conservation()
        assert min(_cents(game).values()) >= 0
    fingerprint = (
        tuple(map(repr, events)),
        repr(asdict(game.state)),
        game.rng._r.getstate(),
        tuple(physical_locations(game)),
    )
    return commands, fingerprint, events


@pytest.mark.parametrize("card", PACK)
def test_games_with_the_card_replay_identically(card):
    commands, first, events = _play(card)
    assert len(commands) > 100 and _pushed(events, card)
    replayed, second, _ = _play(card, commands)
    assert replayed == commands and second == first
