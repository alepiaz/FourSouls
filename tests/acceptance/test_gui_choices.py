"""R27.2 and R27.3: before a choice, the page says what it does or why it is not there."""

import json
from itertools import product

import pytest

from agents.scoring_bot import scoring_policy
from foursouls.cards.loot import BOMB_BANG, BUTTER_BEAN, DIME, LOOT_COIN, SOUL_HEART
from foursouls.cards.monsters import FLY
from foursouls.cli.menus import build_menu
from foursouls.engine import events as ev
from foursouls.engine.ability_engine import AbilityEngine
from foursouls.engine.rng import RNG
from foursouls.gui import web
from foursouls.gui.scene import draw
from foursouls.gui.session import Session
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    DeclareAttack,
    DeclarePurchase,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.phase import NextStep, Phase
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import PlayerTarget
from foursouls.profiles import PLAYABLE
from foursouls.rulesets.common import legality
from foursouls.saves import Table
from tests.acceptance.test_decision_prompts import (
    GOLD_BOMB,
    A,
    B,
    make,
    offer,
    play,
    reach_decision,
    use,
)
from tests.acceptance.test_gui_story import PASSES, Reader, played, settle
from tests.acceptance.test_viewer_cli import snapshot
from tests.roll_support import (
    choose_attack,
    declare_attack,
    declare_purchase,
    pass_cycle,
)

GURDY, STONEY, CHEST = "GURDY", "STONEY", "CHEST"
CAINS_EYE, DICE_SHARD, HIEROPHANT = "CAINS_EYE", "DICE_SHARD", "V_THE_HIEROPHANT"


def scene(game, seat=None):
    return draw(game.observe(seat or game.acting_seat), 1)


def pass_text(game):
    found = [o.text for o in scene(game).offers if o.kind == "PASS"]
    return found[0] if found else None


def choices(game):
    return [o.text for o in scene(game).offers if o.kind == "CHOOSE_TARGET"]


def declare_end(game):
    game.step(EndTurn(), actor=A)


# ── The step after a pass ───────────────────────────────────────────────────


def followed(game, view, events):
    """Say whether the step that a view names is the one that came."""
    state, active, step = game.state, view.active, view.next_step
    after = [event for event in events if type(event) not in PASSES]
    kinds = {type(event) for event in after}
    match step:
        case NextStep.STACK:
            top = [entry.stack_id for entry in view.stack if not entry.resolving][-1]
            resolved = [
                e.stack_id for e in after if isinstance(e, ev.StackItemResolved)
            ]
            waits = game.waiting_sequence()
            return resolved[:1] == [top] or waits is not None or not kinds
        case NextStep.TURN_LOOT:
            drawn = [e.player_id for e in after if isinstance(e, ev.CardDrawn)]
            return drawn[:1] == [active] and state.phase is Phase.START
        case NextStep.ACTION_PHASE:
            return state.phase is Phase.ACTION
        case NextStep.PURCHASE:
            return game.purchase_choice_pending
        case NextStep.NO_PURCHASE:
            return ev.PurchaseFailed in kinds and not game.purchase_choice_pending
        case NextStep.ATTACK_TARGET:
            return game.attack_target_pending
        case NextStep.NO_ATTACK_TARGET:
            return not game.attack_declared and not game.attack_target_pending
        case NextStep.ATTACK_ROLL:
            return game.stack.top().metadata.kind is StackKind.DIE_ROLL
        case NextStep.ATTACK_ENDS:
            return game.combat is None and not kinds
        case NextStep.END_PHASE:
            return state.phase is Phase.END
        case NextStep.HAND_LIMIT:
            return game.pending_decision.kind is DecisionKind.HAND_LIMIT
        case NextStep.NEXT_TURN:
            return state.active_player_id == view.next_turn and ev.TurnStarted in kinds
    return step is NextStep.NOTHING and not kinds


@pytest.mark.parametrize("deck", PLAYABLE)
@pytest.mark.parametrize("seed", [2, 5])
def test_the_named_step_follows_every_round_of_passes(deck, seed):
    game = played(seed, {}, deck).game
    players = {seat: scoring_policy(RNG(1)) for seat in game.state.turn_order}
    named, first, count = [], None, 0
    for _ in range(500):
        if game.game_over:
            break
        seat = game.acting_seat
        view = game.observe(seat)
        command = players[seat](view)
        passes = isinstance(command, PassPriority)
        if passes and first is not None:
            # Until somebody responds, everyone reads the same next step.
            assert (view.next_step, view.next_turn) == (
                first.next_step,
                first.next_turn,
            )
        first, count = ((first or view), count + 1) if passes else (None, 0)
        # Only a pass that changes nothing can be missing.
        hidden = view.next_step in (None, NextStep.NOTHING)
        assert hidden or pass_text(game) is not None
        events = game.step(command, actor=seat).events
        if count == len(players):
            assert followed(game, first, events), first.next_step
            named.append(first.next_step)
            first, count = None, 0
    assert len(named) > 60
    assert {
        NextStep.STACK,
        NextStep.TURN_LOOT,
        NextStep.ACTION_PHASE,
        NextStep.PURCHASE,
        NextStep.ATTACK_TARGET,
        NextStep.ATTACK_ROLL,
        NextStep.END_PHASE,
        NextStep.NEXT_TURN,
    } <= set(named)


def declare_a_poor_purchase(game):
    game.state.get_player(A).cents = 3
    game.step(DeclarePurchase(), actor=A)


def reach_the_end(game):
    declare_end(game)
    pass_cycle(game)


def skipped(game):
    game.state.skip_next_turn(B)
    reach_the_end(game)


@pytest.mark.parametrize(
    ("begin", "config", "step", "said"),
    [
        (lambda game: None, {}, NextStep.NOTHING, None),
        (
            declare_a_poor_purchase,
            {},
            NextStep.NO_PURCHASE,
            "no purchase, because A cannot pay for anything",
        ),
        (
            lambda game: game.step(DeclareAttack(), actor=A),
            {"monsters": (STONEY,)},
            NextStep.ATTACK_TARGET,
            "A chooses what to attack",
        ),
        (
            lambda game: choose_attack(game, AttackMonster(0)),
            {},
            NextStep.ATTACK_ROLL,
            "A rolls the die against Fly",
        ),
        (declare_end, {}, NextStep.END_PHASE, "A's end phase"),
        (reach_the_end, {}, NextStep.NEXT_TURN, "B's turn"),
        (skipped, {}, NextStep.NEXT_TURN, "A's turn"),
        (
            reach_the_end,
            {"hands": [(A, DIME)] * 11},
            NextStep.HAND_LIMIT,
            "A discards down to the hand limit",
        ),
    ],
)
def test_the_button_names_the_step_and_it_comes(monkeypatch, begin, config, step, said):
    game = make(monkeypatch, **config)
    begin(game)
    view = game.observe(game.acting_seat)
    assert view.next_step is step
    wanted = f"Pass. Next, if nobody responds: {said}." if said else None
    assert pass_text(game) == wanted
    events = [event for _ in "AB" for event in passed(game)]
    assert followed(game, view, events)


def passed(game):
    return game.step(PassPriority(), actor=game.acting_seat).events


def test_an_attack_that_can_no_longer_happen_says_that_it_ends(monkeypatch):
    game = make(monkeypatch)
    choose_attack(game, AttackMonster(0))
    monster = game.zones.monster_slots.get(0)
    monster.current_hp = 0
    view = game.observe(game.acting_seat)
    assert view.next_step is NextStep.ATTACK_ENDS
    assert pass_text(game) == "Pass. Next, if nobody responds: the attack ends."


def test_an_attack_without_a_target_says_so(monkeypatch):
    game = make(monkeypatch, monsters=(STONEY,))
    game.step(DeclareAttack(), actor=A)
    monkeypatch.setattr(legality, "_deck_attack_available", lambda game: False)
    view = game.observe(A)
    assert view.next_step is NextStep.NO_ATTACK_TARGET
    said = "no attack, because there is nothing to attack"
    assert pass_text(game) == f"Pass. Next, if nobody responds: {said}."
    assert followed(game, view, [event for _ in "AB" for event in passed(game)])


def test_a_pass_names_the_top_of_the_stack(monkeypatch):
    game = make(monkeypatch, hands=[(A, BOMB_BANG), (A, DIME)])
    play(game, BOMB_BANG, PlayerTarget(B))
    assert pass_text(game) == "Pass. Next, if nobody responds: A: Bomb!"
    pass_cycle(game)
    said = "Pass. Next, if nobody responds: Damage from Bomb! → B."
    assert pass_text(game) == said


@pytest.mark.parametrize(
    ("items", "face", "said"),
    [
        ([], 3, "A's roll stays 3: it hits Fly"),
        ([], 1, "A's roll stays 1: it misses Fly"),
        ([(A, "MEAT!")], 1, "A's roll stays 1, which counts as 2: it hits Fly"),
    ],
)
def test_a_waiting_attack_die_says_whether_it_hits(monkeypatch, items, face, said):
    game = make(monkeypatch, items=items, face=face)
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    assert pass_text(game) == f"Pass. Next, if nobody responds: {said}."
    pass_cycle(game)
    results = [entry.name for entry in scene(game).stack]
    assert results == [
        "Damage from A → Fly (position 1)" if "hits" in said else "Damage from Fly → A"
    ]


def test_a_pass_never_names_a_card_that_the_seat_cannot_see(monkeypatch):
    """What the deck holds must not change a button."""
    said = set()
    for spare in (LOOT_COIN, DIME):
        game = make(monkeypatch, spare=spare, hands=[(B, spare)])
        declare_end(game)
        said.add(pass_text(game))
    assert len(said) == 1


# ── A pass that changes nothing ─────────────────────────────────────────────


def test_a_pass_that_changes_nothing_is_not_drawn_beside_the_end_of_the_turn(
    monkeypatch,
):
    game = make(monkeypatch, hands=[(A, DIME)])
    view = game.observe(A)
    # The engine, the terminal and the bots still have it.
    assert any(isinstance(a.command, PassPriority) for a in view.actions)
    assert "Pass priority" in " ".join(o.label for o in build_menu(view))
    drawn = scene(game)
    assert "PASS" not in {o.kind for o in drawn.offers}
    assert len(drawn.offers) == len(view.actions) - 1
    for shown in drawn.offers:  # each button still sends its own action
        assert view.actions[shown.number].command.kind == shown.kind
    play(game, DIME)
    assert {o.kind for o in scene(game).offers} >= {"PASS"}
    assert "END_TURN" not in {o.kind for o in scene(game).offers}


def test_a_pass_stays_when_the_turn_cannot_end(monkeypatch):
    game = make(monkeypatch)
    game.state.turn_flags.forced_deck_attacks = 1
    kinds = {o.kind for o in scene(game).offers}
    assert "END_TURN" not in kinds and "PASS" in kinds


def test_the_other_player_can_still_pass_without_effect(monkeypatch):
    game = make(monkeypatch)
    game.step(PassPriority(), actor=A)
    assert game.acting_seat == B
    assert pass_text(game) == "Pass. If nobody responds, nothing changes."


# ── A monster revealed from the deck ────────────────────────────────────────


def reveal(monkeypatch, card, monsters=(FLY, "CLOTTY")):
    game = make(monkeypatch, monsters=monsters, refills=(card,))
    declare_attack(game)
    game.step(AttackMonsterDeck(), actor=A)
    return game


def test_a_revealed_monster_shows_its_numbers_beside_the_question(monkeypatch):
    game = reveal(monkeypatch, GURDY)
    drawn = scene(game)
    (card,) = drawn.others
    assert (card.name, card.note) == ("Gurdy", "HP 5, attack 1, evasion 4")
    assert drawn.question == (
        "Gurdy is revealed: HP 5, attack 1, evasion 4. Which monster does it cover?"
    )
    assert [o.text for o in drawn.offers] == [
        "Cover Clotty (position 1)",
        "Cover Fly (position 2)",
    ]
    assert scene(game, B).others == drawn.others  # it is face up


def test_the_evasion_depends_on_the_monster_that_is_covered(monkeypatch):
    for slot, evasion in ((0, 4), (1, 5)):
        game = reveal(monkeypatch, GURDY, (FLY, STONEY))  # Stoney is in the first
        drawn = scene(game)
        assert "evasion 4 or 5" in drawn.question
        assert drawn.offers[slot].text.endswith(f"evasion {evasion}")
        game.step(PlaceRevealedMonster(slot), actor=A)
        placed = next(m for m in game.observe(A).monsters if m.slot == slot)
        assert placed.evade + placed.evade_bonus == evasion


@pytest.mark.parametrize("card", [CHEST, "CURSE_OF_PAIN"])
def test_a_revealed_event_has_no_numbers(monkeypatch, card):
    game = reveal(monkeypatch, card)
    drawn = scene(game)
    assert drawn.others[0].note == "event"
    assert drawn.question.endswith(
        " is revealed: it is an event. Which monster does it cover?"
    )


def test_a_curse_that_waits_says_where_it_goes(monkeypatch):
    game = reveal(monkeypatch, "CURSE_OF_PAIN")
    game.step(PlaceRevealedMonster(0), actor=A)
    assert scene(game).stack[0].name == "Curse Of Pain: goes to a player"


# ── Items without a charge ──────────────────────────────────────────────────


def test_only_an_item_that_can_be_tapped_is_charged(monkeypatch):
    items = [(B, CAINS_EYE), (B, "SACK_HEAD"), (B, "THE_CURSE")]
    game = make(monkeypatch, items=items)
    drawn = scene(game)
    notes = {card.name: card for card in drawn.players[1].cards}
    assert "charged" not in notes["Cain's Eye"].note
    assert "charged" not in notes["Cain's Eye"].details.lower()
    assert "charged" in notes["Sack Head"].note
    assert "charged" in notes["The Curse"].note  # it also has an ability to tap
    # The view of the bots and of the terminal is the same as before.
    (eye, *_) = game.observe(A).players[1].items
    assert eye.charged is True


# ── What cannot be bought or played ─────────────────────────────────────────


def test_the_page_says_why_a_purchase_would_fail(monkeypatch):
    game = make(monkeypatch)
    game.state.get_player(A).cents = 3
    said = next(o.text for o in scene(game).offers if o.kind == "DECLARE_PURCHASE")
    assert said == (
        "Declare a purchase: with 3¢ you can buy nothing, because the lowest price "
        "is 10¢. It still uses up a purchase"
    )
    game.step(DeclarePurchase(), actor=A)
    pass_cycle(game)
    again = [o for o in scene(game).offers if o.kind == "DECLARE_PURCHASE"]
    assert not again and game.state.get_player(A).cents == 3


def test_a_card_that_costs_too_much_says_so_during_a_purchase(monkeypatch):
    game = make(monkeypatch, items=[(A, "STEAMY_SALE!")])
    game.state.get_player(A).cents = 7
    declare_purchase(game)
    drawn = scene(game)
    assert {o.kind for o in drawn.offers} == {"BUY_SHOP"}
    why = {pile.place: pile.why for pile in drawn.piles}
    assert why.pop("pile:treasure") == "The top card costs 10¢ and you have 7¢."
    assert not any(why.values())


def why(game, name, seat=A):
    return next(c.why for c in scene(game, seat).hand if c.name == name)


def test_a_loot_card_says_why_it_cannot_be_played(monkeypatch):
    hand = [LOOT_COIN, DIME, BUTTER_BEAN, DICE_SHARD]
    hands = [(A, card) for card in hand] + [(B, DIME)]
    game = make(monkeypatch, hands=hands)
    assert why(game, "A Dime!!") == ""
    assert why(game, "Butter Bean!") == (
        "Cannot be played now: nothing on the stack can be cancelled."
    )
    assert why(game, "Dice Shard") == "Cannot be played now: no die is waiting."
    play(game, DIME)
    pass_cycle(game)
    spent = "Cannot be played: you have no loot play left this turn."
    # Without a play left, that is the reason of every card.
    assert {card.why for card in scene(game, A).hand} == {spent}
    game.step(PassPriority(), actor=A)
    assert game.acting_seat == B
    assert why(game, "A Dime!!", B) == (
        "Cannot be played: in another player's turn you need an extra loot play."
    )


def test_a_loot_card_is_too_early_before_the_action_phase(monkeypatch):
    game = make(monkeypatch, hands=[(B, DIME)])
    declare_end(game)
    while game.state.active_player_id != B:
        game.step(PassPriority(), actor=game.acting_seat)
    assert game.state.phase is Phase.START and game.acting_seat == B
    assert why(game, "A Dime!!", B) == (
        "Cannot be played yet: your loot play comes with your action phase."
    )


def test_a_loot_card_waits_for_the_end_of_another_choice(monkeypatch):
    game = make(monkeypatch, hands=[(A, DIME)])
    declare_attack(game)  # A chooses what to attack
    assert why(game, "A Dime!!") == "Cannot be played during this choice."


def test_a_card_to_discard_is_not_called_unplayable(monkeypatch):
    game = make(monkeypatch, hands=[(A, GOLD_BOMB), (A, DIME)], hp=2)
    play(game, GOLD_BOMB, PlayerTarget(A))
    assert reach_decision(game).kind is DecisionKind.DEATH_PENALTY
    assert {card.why for card in scene(game, A).hand} == {""}


# ── The result of a change to a die ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("items", "face", "expected"),
    [
        (
            ["MINI_MUSH"],
            4,
            [
                "Leave it at 4: would hit. Gurdy would take 1 damage.",
                "Change 4 to 3: would miss. A would take 1 damage.",
                "Change 4 to 2: would miss. A would take 1 damage.",
            ],
        ),
        (
            ["MINI_MUSH", "MEAT!"],
            4,
            [
                "Leave it at 4, which counts as 5: would hit. Gurdy would take 1 damage.",
                "Change 4 to 3, which counts as 4: would hit. Gurdy would take 1 damage.",
                "Change 4 to 2, which counts as 3: would miss. A would take 1 damage.",
            ],
        ),
        (
            ["GODHEAD"],
            3,
            [
                "Change 3 to 1: would miss. A would take 1 damage.",
                "Change 3 to 6: would hit. Gurdy would take 1 damage.",
            ],
        ),
    ],
)
def test_a_change_to_an_attack_die_says_its_result(monkeypatch, items, face, expected):
    said = None
    for index in range(len(expected)):
        config = {"items": [(A, item) for item in items], "monsters": (GURDY,)}
        game = make(monkeypatch, face=face, **config)
        choose_attack(game, AttackMonster(0))
        pass_cycle(game)
        use(game)
        decision = reach_decision(game)
        outcome, fight = decision.outcomes[index], decision.forecasts[index]
        said = choices(game)
        pick(game, index)
        while not scene(game).stack or scene(game).stack[0].name != "A's attack roll":
            game.step(PassPriority(), actor=game.acting_seat)
        (die,) = game.observe(A).rolls
        assert die.value == outcome.value
        pass_cycle(game)
        (entry,) = scene(game).stack
        assert entry.name == (
            "Damage from A → Gurdy (position 1)"
            if fight.is_hit
            else "Damage from Gurdy → A"
        )
    assert sorted(said) == sorted(expected)


def pick(game, index):
    offered = game.legal_commands(actor=game.acting_seat)
    command = [c for c in offered if isinstance(c, ChooseTarget)][index]
    return game.step(command, actor=game.acting_seat).events


@pytest.mark.parametrize(
    ("monster", "item", "face", "expected"),
    [
        (
            "PIN",
            "BOOK_OF_BELIAL",
            5,
            {
                "Change 5 to 6: would hit. Pin would take 1 damage. "
                "Protection: Pin prevents it.": 0,
                "Change 5 to 4: would hit. Pin would take 1 damage.": 1,
            },
        ),
        (
            "HORF",
            "BOOK_OF_BELIAL",
            1,
            {
                "Change 1 to 2: would miss. A would take 1 damage. "
                "Still to count: Horf (+1 damage).": 2,
                "Leave it at 1: would miss. A would take 1 damage.": 1,
            },
        ),
    ],
)
def test_a_change_to_a_die_names_what_the_monster_does_on_that_face(
    monkeypatch, monster, item, face, expected
):
    """Two values can both hit, and only one of them deal damage."""
    dealt = {}
    for index in range(2):
        game = make(monkeypatch, items=[(A, item)], face=face, monsters=(monster,))
        choose_attack(game, AttackMonster(0))
        pass_cycle(game)
        use(game)
        reach_decision(game)
        said, events = choices(game)[index], list(pick(game, index))
        until_a_choice(game, events)
        outcome = next(e for e in events if isinstance(e, ev.DamageOutcome))
        dealt[said] = outcome.committed
    assert dealt == expected


HORF_RULE = 'Cursed Horf: "Each time a player rolls a 2, they take 2 damage."'
FACE_RULES = [
    ("CURSED_HORF", [], 3, 2, f"First comes {HORF_RULE}"),
    (
        "SWARM_OF_FLIES",
        [],
        4,
        5,
        'First comes Swarm Of Flies: "Each time the attacking player rolls a 5 on '
        'an attack against this, they take 1 damage."',
    ),
    (
        "CHUB",
        [],
        2,
        1,
        'First comes Chub: "Each time the attacking player rolls a 1 on an attack '
        'against this, this heals 2 HP."',
    ),
    (
        "BONY",
        [],
        2,
        1,
        'First comes Bony: "Each time an attack roll is 1, this gets +2 attack '
        'until the end of the turn."',
    ),
    (
        "GAPER",
        [],
        5,
        6,
        'Also, Gaper: "When this dies on an attack roll of 6, the active player must '
        'attack the monster deck an additional time."',
    ),
    (
        "GURDY",
        [(B, "EYE_OF_GREED")],
        4,
        5,
        'First comes B\'s Eye Of Greed: "Each time a player rolls a 5, you gain 3¢."',
    ),
    (
        "GURDY",
        [(B, "TAROT_CLOTH")],
        5,
        4,
        "First comes B's Tarot Cloth: \"Each time a player rolls a 4, they choose a "
        'loot card from their hand and give it to you."',
    ),
]


@pytest.mark.parametrize(("monster", "items", "face", "wanted", "rule"), FACE_RULES)
def test_a_change_to_an_attack_die_names_what_triggers_on_that_face(
    monkeypatch, monster, items, face, wanted, rule
):
    items = [(A, "BOOK_OF_BELIAL"), (A, "MINI_MUSH"), *items]
    game = make(monkeypatch, items=items, face=face, monsters=(monster,))
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    assert rule not in scene(game).dice[0].text
    use(game)
    decision = reach_decision(game)
    said = dict(zip((o.value for o in decision.outcomes), choices(game), strict=True))
    assert said.pop(wanted).endswith(rule)
    assert not any(rule in other for other in said.values())
    pick(game, [o.value for o in decision.outcomes].index(wanted))
    # The line of the waiting die names it too, once the die has that face.
    while game.observe(A).rolls[0].value != wanted:
        game.step(PassPriority(), actor=game.acting_seat)
    assert scene(game).dice[0].text.endswith(rule)


def test_the_damage_of_a_face_comes_before_the_damage_of_the_attack(monkeypatch):
    """Three buttons say 1 damage, and one of them leads to 3."""
    game = make(
        monkeypatch, items=[(A, "MINI_MUSH")], face=3, monsters=("CURSED_HORF",)
    )
    player = game.state.get_player(A)
    player.max_hp = player.hp = 3
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    use(game)
    reach_decision(game)
    said = choices(game)
    assert [HORF_RULE in button for button in said].count(True) == 1
    index = next(i for i, button in enumerate(said) if HORF_RULE in button)
    events = list(pick(game, index))
    for _ in range(20):
        if player.hp == 0:
            break
        events += game.step(PassPriority(), actor=game.acting_seat).events
    assert [e.committed for e in events if isinstance(e, ev.DamageOutcome)] == [2, 1]
    assert player.hp == 0


@pytest.mark.parametrize("deck", PLAYABLE)
@pytest.mark.parametrize("seed", [1, 4])
def test_the_named_triggers_are_those_of_the_final_die(monkeypatch, deck, seed):
    """In whole games, the last view of a die names exactly what then triggers."""
    game = played(seed, {}, deck).game
    policy = {seat: scoring_policy(RNG(1)) for seat in game.state.turn_order}
    observe, came = AbilityEngine.observe, []

    def record(engine, events, game):
        found = observe(engine, events, game)
        if isinstance(events[0], (ev.RollFinalized, ev.CombatRollResult)):
            came.extend(context.ability_id for context in found)
        return found

    monkeypatch.setattr(AbilityEngine, "observe", record)
    checked = 0
    for _ in range(700):
        if game.game_over:
            break
        view = game.observe(game.acting_seat)
        came.clear()
        command = policy[game.acting_seat](view)
        events = game.step(command, actor=game.acting_seat).events
        dice = [die.stack_id for die in view.rolls]
        named = dict(zip(dice, view.roll_triggers, strict=True))
        final = [e.stack_id for e in events if isinstance(e, ev.RollFinalized)]
        if len(final) == 1 and final[0] in named:
            triggers = named[final[0]]
            assert [t.ability_id for t in triggers if not t.on_death] == came
            checked += 1
    assert checked > 20


def test_two_cards_that_act_on_the_same_face_are_both_named(monkeypatch):
    items = [(B, "TAROT_CLOTH"), (A, "TAROT_CLOTH")]
    game = make(monkeypatch, items=items, face=4, monsters=("HOLY_KEEPER_HEAD",))
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    said = scene(game).dice[0].text
    assert said.count("First comes ") == 1
    for owner in ("Holy Keeper Head", "A's Tarot Cloth", "B's Tarot Cloth"):
        assert f'{owner}: "' in said
    assert said.count('" And ') == 2


def test_a_change_to_the_die_of_a_card_names_what_triggers_on_that_face(monkeypatch):
    config = {"items": [(A, "MINI_MUSH")], "hands": [(A, "BLANK_RUNE")]}
    game = make(monkeypatch, face=3, monsters=("CURSED_HORF",), **config)
    play(game, "BLANK_RUNE")
    pass_cycle(game)
    use(game)
    reach_decision(game)
    named = [said for said in choices(game) if said.endswith(f"Also, {HORF_RULE}")]
    assert len(named) == 1 and named[0].startswith("Change 3 to 2. ")


def test_two_changes_that_give_the_same_face_have_different_buttons(monkeypatch):
    game = make(monkeypatch, items=[(A, "MINI_MUSH")], face=1, monsters=(GURDY,))
    choose_attack(game, AttackMonster(0))
    pass_cycle(game)
    use(game)
    reach_decision(game)
    ends = ": would miss. A would take 1 damage."
    assert choices(game) == [
        f"Leave it at 1{ends}",
        f"Leave it at 1 (-1){ends}",
        f"Leave it at 1 (-2){ends}",
    ]


def test_a_change_to_the_die_of_a_card_says_its_effect(monkeypatch):
    config = {"items": [(A, "LUCKY_FOOT")], "hands": [(A, "BLANK_RUNE")]}
    game = make(monkeypatch, face=4, **config)
    play(game, "BLANK_RUNE")
    pass_cycle(game)
    use(game)
    reach_decision(game)
    said = choices(game)
    assert "Change 4 to 5. Each player draws 5 loot cards." in said
    assert "Leave it at 4. Each player gains 4¢." in said


# ── The order of the effects on some damage ─────────────────────────────────


def horf(monkeypatch, *, capped=(), pool=0, whole=0, items=()):
    """A misses Horf with a 2: 1 damage, and 1 more from its ability."""
    game = make(
        monkeypatch, monsters=("HORF",), face=2, items=[(A, item) for item in items]
    )
    return protect(game, game.state.get_player(A), capped, pool, whole)


def pin(monkeypatch, *, capped=(), pool=0, whole=0, items=()):
    """A hits Pin with a 6: its ability prevents the damage."""
    game = make(monkeypatch, monsters=("PIN",), face=6)
    return protect(game, game.zones.monster_slots.get(0), capped, pool, whole)


def bomb(monkeypatch, *, capped=(), pool=0, whole=0, items=()):
    """A takes 3 damage from a card."""
    config = {"items": [(A, item) for item in items], "hands": [(A, GOLD_BOMB)]}
    game = make(monkeypatch, **config)
    protect(game, game.state.get_player(A), capped, pool, whole, fight=False)
    play(game, GOLD_BOMB, PlayerTarget(A))
    return game


def duke(monkeypatch, *, capped=(), pool=0, whole=0, items=(), face=3):
    """The Duke Of Flies takes 3 damage from a card, and its die can prevent it."""
    config = {"monsters": ("THE_DUKE_OF_FLIES",), "hands": [(A, GOLD_BOMB)]}
    game = make(monkeypatch, face=face, **config)
    protect(game, game.zones.monster_slots.get(0), capped, pool, whole, fight=False)
    play(game, GOLD_BOMB, game.monster_target(0))
    return game


def protect(game, who, capped, pool, whole, *, fight=True):
    who.capped_shields = list(capped)
    who.prevent_damage, who.prevent_damage_instances = pool, whole
    if fight:
        choose_attack(game, AttackMonster(0))
    return game


def until_a_choice(game, events):
    for _ in range(20):
        if game.pending_decision or any(
            isinstance(e, ev.DamageOutcome) for e in events
        ):
            return
        events.extend(game.step(PassPriority(), actor=game.acting_seat).events)
    raise AssertionError("no damage was dealt")


@pytest.mark.parametrize("begin", [horf, pin, bomb, duke])
@pytest.mark.parametrize("capped", [(), (1,), (2,), (1, 1), (1, 2)])
@pytest.mark.parametrize("items", [(), ("DRY_BABY",)], ids=["", "cap"])
def test_each_order_does_what_its_button_says(monkeypatch, begin, capped, items):
    """Take every answer in every combination of shields, and compare the damage."""
    asked = 0
    for pool, whole in product((0, 1, 2), (0, 1)):
        paths = [()]
        while paths:
            path = paths.pop()
            game, events, last = (
                begin(monkeypatch, capped=capped, pool=pool, whole=whole, items=items),
                [],
                None,
            )
            for index in path:
                until_a_choice(game, events)
                last = game.observe(game.acting_seat).decision.outcomes[index]
                events.extend(pick(game, index))
            until_a_choice(game, events)
            if last is not None and not last.asks_again:
                assert game.pending_decision is None
                dealt = next(e for e in events if isinstance(e, ev.DamageOutcome))
                assert dealt.committed == last.damage
                # A cap says so elsewhere, and a die that fails is not recorded.
                silent = ("damage_cap", "prevent_on_roll")
                used = [use.kind for use in dealt.used if use.kind not in silent]
                said = [use.kind for use in last.uses if use.kind not in silent]
                assert used[len(used) - len(said) :] == said
                continue
            if game.pending_decision is None:
                assert last is None
                continue
            decision = game.observe(game.acting_seat).decision
            assert decision.outcomes and len(choices(game)) == len(decision.outcomes)
            asked += 1
            paths += [(*path, n) for n in range(len(decision.outcomes))]
    assert asked or not capped


def test_an_order_says_that_a_player_takes_only_so_much(monkeypatch):
    game = horf(monkeypatch, capped=(1,), items=("DRY_BABY",))
    reach_decision(game)
    assert choices(game)[0] == (
        "First Horf (+1 damage), then the shield for up to 1: A takes no damage. "
        "A never takes more than 1 at a time."
    )


def test_a_chosen_order_is_told_with_one_full_stop(monkeypatch):
    game = horf(monkeypatch, capped=(1,))
    reach_decision(game)
    session = Session(Table(game, {}))
    assert session.submit(A, session.scene(A).revision, 0)
    told = [line.text for line in session.scene(A).earlier]
    assert (
        "A chooses: First Horf (+1 damage), then the shield for up to 1: "
        "A takes 1 damage."
    ) in told


def test_the_orders_are_said_in_words(monkeypatch):
    game = make(
        monkeypatch,
        hands=[(A, HIEROPHANT), (A, SOUL_HEART), (A, GOLD_BOMB)],
    )
    game.state.turn_flags.loot_plays_allowed = 3
    play(game, HIEROPHANT, PlayerTarget(A))
    pass_cycle(game)
    play(game, SOUL_HEART, PlayerTarget(A))
    pass_cycle(game)
    play(game, GOLD_BOMB, PlayerTarget(A))
    reach_decision(game)
    assert scene(game).question == (
        "Several effects change the damage to A. Which one applies next?"
    )
    assert choices(game) == [
        "First the shield for up to 2, then the shield for 1: A takes no damage.",
        "First the shield for 1, then the shield for up to 2: A takes no damage.",
    ]


def test_an_order_names_the_ability_that_adds_damage(monkeypatch):
    game = horf(monkeypatch, capped=(1,))
    reach_decision(game)
    assert choices(game) == [
        "First Horf (+1 damage), then the shield for up to 1: A takes 1 damage.",
        "First the shield for up to 1: A takes no damage. Not used: Horf (+1 damage).",
    ]


def test_an_order_with_a_die_says_which_face_matters(monkeypatch):
    game = make(
        monkeypatch, monsters=("THE_DUKE_OF_FLIES",), hands=[(A, GOLD_BOMB)], face=1
    )
    game.zones.monster_slots.get(0).capped_shields = [2]
    play(game, GOLD_BOMB, game.monster_target(0))
    reach_decision(game)
    said = sorted(choices(game))
    assert said == [
        "First the die of The Duke Of Flies, then the shield for up to 2: "
        "The Duke Of Flies takes 1 damage. "
        "A 1 prevents all of it before the shield for up to 2.",
        "First the shield for up to 2, then the die of The Duke Of Flies: "
        "The Duke Of Flies takes 1 damage. A 1 prevents all of it.",
    ]


@pytest.mark.parametrize("begin", [horf, pin, bomb])
def test_looking_at_a_choice_changes_nothing(monkeypatch, begin):
    game = begin(monkeypatch, capped=(1, 2), pool=1, whole=1)
    reach_decision(game)
    before = snapshot(game)
    for seat in (A, B):
        first = scene(game, seat)
        assert first == scene(game, seat)
    assert snapshot(game) == before


# ── Items that act by themselves ────────────────────────────────────────────


def test_an_item_that_acts_by_itself_is_named(monkeypatch):
    items = [(B, "TAROT_CLOTH"), (A, "THE_MAP"), (B, "THE_CURSE")]
    reader = Reader(monkeypatch, items=items, hands=[(A, BUTTER_BEAN)], face=4)
    game = reader.game
    choose_attack(game, AttackMonster(0))
    reader.passes(8)
    settle(reader)
    lines = reader.lines
    assert "Tarot Cloth: A gives Butter Bean! to B." in lines
    offer(game, lambda c: isinstance(c, EndTurn))
    lines = reader.passes(16)
    assert "The Map: A looks at 3 cards of the monster deck." in lines
    curse = "The Curse: The top card of the loot deck goes into discard: A Penny!"
    assert curse in lines


def test_a_played_card_is_not_named_twice(monkeypatch):
    items, hands = [(A, "SLEIGHT_OF_HAND")], [(A, DIME)]
    reader = Reader(monkeypatch, items=items, hands=hands)
    use(reader.game, "sleight_of_hand_loot")
    lines = reader.passes(2)
    assert "A looks at 5 cards of the loot deck." in lines


# ── The page itself ─────────────────────────────────────────────────────────


def test_the_keys_and_the_warnings_of_the_page():
    said = json.loads((web.PAGE.parent.parent / "text" / "en.json").read_text("utf-8"))
    script = (web.PAGE / "scene.js").read_text(encoding="utf-8")
    page = (web.PAGE / "index.html").read_text(encoding="utf-8")
    # Esc leaves a picked card, so only that place names it.
    named = [key for key, text in said.items() if "Esc" in str(text)]
    assert "page.keys" not in named and named
    assert all(f"{key}" in script for key in named)
    for key in ("page.final_picked", "page.final_answer", "page.final_button"):
        assert key in script and "back" in said[key]
    assert 'id="final"' in page
