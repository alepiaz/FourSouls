"""R27.2: the page says what happened and why, and names what each choice does."""

import json
import re

import pytest

from agents.scoring_bot import scoring_policy
from foursouls.cards.loot import _LOOT_REGISTRY, BOMB_BANG, DIME, LOOT_COIN
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import FLY
from foursouls.cards.names import pretty_name
from foursouls.cli.render import render_event
from foursouls.engine import events as ev
from foursouls.engine.observation import (
    _PUBLIC_EVENTS,
    HiddenDraw,
    HiddenLootTransfer,
    HiddenPileLook,
    MonsterSurvived,
)
from foursouls.engine.rng import RNG
from foursouls.gui import web
from foursouls.gui.scene import draw
from foursouls.gui.session import KEPT_TURNS, Session
from foursouls.gui.story import _TOLD, SILENT, Answer, tell, tidy
from foursouls.hosting import deal_characters, new_table
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    ChooseTarget,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
)
from foursouls.model.refs import PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.model.target import PlayerTarget, StackItemTarget
from foursouls.profiles import PLAYABLE
from foursouls.saves import Setup
from foursouls.text.cards import rolled_sentence
from tests.acceptance.test_decision_prompts import (
    GOLD_BOMB,
    SCENARIOS,
    A,
    B,
    make,
    offer,
    paid_item,  # noqa: F401 - a fixture
    play,
    reach_decision,
    use,
)
from tests.acceptance.test_viewer_cli import ref
from tests.roll_support import (
    choose_attack,
    declare_attack,
)
from tests.unit.test_texts import EVENTS

ANN, BOB = PlayerId("Ann"), PlayerId("Bob")
BLANK_RUNE, CLOTTY = "BLANK_RUNE", "CLOTTY"
PASSES = (ev.PriorityPassed, ev.AllPlayersPassed)


class Reader:
    """Read a game like the page of one seat: only what an Observation shows."""

    def __init__(self, monkeypatch, seat=B, **config):
        self.game, self.seat = make(monkeypatch, **config), seat
        self.parts, self.scenes = [], []
        step = type(self.game).step

        def record(game, command, *, actor):
            result = step(game, command, actor=actor)
            # Like the page, which never gets the passes.
            events = [event for event in result.events if type(event) not in PASSES]
            self.parts.append(game.observe(seat, events=events).events)
            self.scenes.append(draw(game.observe(seat), 1))
            return result

        monkeypatch.setattr(type(self.game), "step", record)

    def passes(self, count):
        """Pass, and take the first answer of each choice, while that is offered."""
        going_on = (PassPriority, ChooseTarget, PlaceRevealedMonster)
        for _ in range(count):
            offered = self.game.legal_commands(actor=self.game.acting_seat)
            command = next((c for c in offered if isinstance(c, going_on)), None)
            if command is None:
                break
            self.game.step(command, actor=self.game.acting_seat)
        return self.lines

    @property
    def lines(self):
        return [line.text for part in tell(*self.parts) for line in part]

    @property
    def dice(self):
        return [die.text for scene in self.scenes for die in scene.dice]


# ── Dice ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("face", "effect"),
    [
        (1, "Each player gains 1¢."),
        (2, "Each player draws 2 loot cards."),
        (3, "Each player takes 3 damage."),
        (4, "Each player gains 4¢."),
        (5, "Each player draws 5 loot cards."),
        (6, "Each player gains 6¢."),
    ],
)
def test_each_face_of_blank_rune_is_explained_in_one_line(monkeypatch, face, effect):
    reader = Reader(monkeypatch, hands=[(A, BLANK_RUNE)], face=face)
    play(reader.game, BLANK_RUNE)
    lines = reader.passes(12)
    assert lines.count(f"Blank Rune: rolled {face}. {effect}") == 1
    waiting = f"Blank Rune: A's roll is {face}. If nobody changes it: {effect}"
    assert waiting in reader.dice
    # What it did names the card again, for each player.
    if face == 3:
        for seat in (A, B):
            assert f"{seat} takes 3 damage from Blank Rune." in lines
    elif "gains" in effect:
        assert f"B gains {face}¢ from Blank Rune." in lines
    else:
        assert f"A draws {face} loot cards with Blank Rune." in lines


def dice_cards():
    """Find the cards that roll a die of their own, from their data."""
    return sorted(
        card_id
        for registry in (_LOOT_REGISTRY, MONSTERS)
        for card_id, card in registry.items()
        if "roll_branches" in (card.inspection_effect or "")
        or getattr(card, "reward_coin_roll", False)
        or any(
            effect.type == "prevent_damage_on_roll"
            for ability in card.abilities
            for effect in ability.effects
        )
    )


def test_every_card_that_rolls_a_die_explains_all_its_faces():
    cards = dice_cards()
    assert {BLANK_RUNE, "CHEST", "CURSED_CHEST", "THE_DUKE_OF_FLIES", "DINGA"} <= set(
        cards
    )
    for card in cards:
        said = [rolled_sentence(card, face) for face in range(1, 7)]
        assert all(re.fullmatch(r"[^{}_]+\.", line) for line in said), card
        assert len(set(said)) > 1, card
    assert rolled_sentence(FLY, 3) == rolled_sentence(None, 3) == ""


@pytest.mark.parametrize("card", [c for c in dice_cards() if c != BLANK_RUNE])
@pytest.mark.parametrize("face", [2, 6])
def test_every_other_die_is_explained_in_the_game(monkeypatch, card, face):
    event = MONSTERS[card].is_event
    if event:
        reader = Reader(monkeypatch, refills=(card,), face=face)
        declare_attack(reader.game)
        reader.game.step(AttackMonsterDeck(), actor=A)
    else:
        reader = Reader(
            monkeypatch, monsters=(card,), hands=[(A, GOLD_BOMB)], face=face
        )
        play(reader.game, GOLD_BOMB, reader.game.monster_target(0))
    lines = reader.passes(14)
    said = f"{pretty_name(card)}: rolled {face}. {rolled_sentence(card, face)}"
    assert lines.count(said) == 1
    assert any(
        line.startswith(f"{pretty_name(card)}: A's roll") for line in reader.dice
    )


def test_an_attack_roll_says_what_would_happen_and_then_what_happened(monkeypatch):
    reader = Reader(monkeypatch, monsters=(CLOTTY,), face=1)
    choose_attack(reader.game, AttackMonster(0))
    lines = reader.passes(6)
    assert reader.dice[0] == "A's roll is 1: would miss. A would take 1 damage."
    assert "A's roll is 1: miss. A is about to take 1 damage." in reader.dice
    start = lines.index("A rolls a 1 against Clotty.")
    assert lines[start + 1 : start + 3] == [
        "A's 1 misses Clotty, which needs 3 or more.",
        "A takes 1 damage from Clotty.",
    ]
    scene = next(scene for scene in reader.scenes if scene.dice)
    assert scene.notes == ("A attacks Clotty and needs 3 or more.",)
    assert scene.dice[0].die == (1,)


# ── Deaths ──────────────────────────────────────────────────────────────────


def bomb_in_a_fight(game):
    """A dies of a bomb while fighting: the event of the engine names Clotty."""
    choose_attack(game, AttackMonster(0))
    play(game, GOLD_BOMB, PlayerTarget(A))


def kill_the_monster(game):
    play(game, GOLD_BOMB, game.monster_target(0))


@pytest.mark.parametrize(
    ("config", "begin", "expected"),
    [
        (
            {"hands": [(A, BLANK_RUNE)], "face": 3, "hp": 3},
            lambda game: play(game, BLANK_RUNE),
            [
                "A dies: 3 damage from Blank Rune.",
                "B dies: 3 damage from Blank Rune.",
            ],
        ),
        (
            {"monsters": (CLOTTY,), "face": 1, "hp": 1},
            lambda game: choose_attack(game, AttackMonster(0)),
            ["A dies: 1 damage from Clotty."],
        ),
        (
            {"hands": [(A, GOLD_BOMB)], "hp": 3},
            lambda game: play(game, GOLD_BOMB, PlayerTarget(B)),
            ["B dies: 3 damage from A's Gold Bomb!!"],
        ),
        (
            {"hands": [(A, GOLD_BOMB)], "monsters": (CLOTTY,), "hp": 3},
            bomb_in_a_fight,
            ["A dies: 3 damage from A's Gold Bomb!!"],
        ),
        (
            {"hands": [(A, GOLD_BOMB)], "monsters": ("BOOM_FLY",), "hp": 1},
            kill_the_monster,
            [
                "Boom Fly dies: 3 damage from A's Gold Bomb!!",
                "A dies: 1 damage from Boom Fly.",
                "B dies: 1 damage from Boom Fly.",
            ],
        ),
        (
            {"hands": [(A, GOLD_BOMB)], "monsters": ("DEATH",)},
            kill_the_monster,
            ["Death dies: 3 damage from A's Gold Bomb!!", "A dies: killed by Death."],
        ),
        (
            {"hands": [(A, GOLD_BOMB)], "monsters": ("STONEY", FLY)},
            kill_the_monster,
            [
                "Fly dies: 3 damage from A's Gold Bomb!!",
                "Stoney dies: its own ability.",
            ],
        ),
        (
            {"items": [(A, "GUPPYS_PAW")], "hp": 1},
            lambda game: use(game),
            ["A dies: paid 1 HP."],
        ),
    ],
    ids=["rune", "combat", "loot", "bomb", "ability", "kill", "rule", "paid"],
)
def test_a_death_names_its_cause(monkeypatch, config, begin, expected):
    reader = Reader(monkeypatch, **config)
    begin(reader.game)
    lines = reader.passes(24)
    assert [line for line in lines if " dies" in line and "this" not in line][
        : len(expected)
    ] == expected


def test_a_death_says_its_losses_in_one_line(monkeypatch):
    reader = Reader(monkeypatch, hands=[(A, GOLD_BOMB), (B, DIME)], hp=3)
    play(reader.game, GOLD_BOMB, PlayerTarget(B))
    lines = reader.passes(12)
    assert "B pays for the death and loses A Dime!!, 1¢." in lines
    assert not any("cards exhausted" in line for line in lines)


# ── What a seat can read ────────────────────────────────────────────────────


def played(seed, bots, deck=PLAYABLE[0]):
    characters = deck == "base-game-v2-trial"
    seats = ("Ann", "Bob")
    dealt = deal_characters(deck, seats, {"Ann": "ISAAC"}, seed) if characters else ()
    return new_table(Setup(deck, seed, seats, bots, dealt))


def play_all(table, visit, steps=900):
    session, game = Session(table), table.game
    players = {seat: scoring_policy(RNG(1)) for seat in session.people}
    for _ in range(steps):
        if game.game_over:
            break
        seat = game.acting_seat
        view = game.observe(seat)
        number = [a.command for a in view.actions].index(players[seat](view))
        scene = session.scene(seat)
        offered = next(offer for offer in scene.offers if offer.number == number)
        assert session.submit(seat, scene.revision, number)
        visit(session, seat, scene, offered)
    return session


@pytest.mark.parametrize("deck", PLAYABLE)
def test_the_kept_turns_never_show_a_card_that_the_seat_could_not_see(deck):
    secret = re.compile(
        r"draws|looks at|as the reward of|gives .* to|steals|chooses|hand"
    )
    allowed = re.compile(
        r"\w+ (draws|gets) \d+ loot cards?( .*)?\.?!*|"
        r"\w+ looks at \d+ cards? of the \w+ (deck|discard)\.|"
        r"\w+ gets \d+¢ as the reward of .*|"
        r"\w+ (gives|steals) a loot card .*"
    )
    read = 0

    def visit(session, seat, _scene, _offer):
        nonlocal read
        for reader, other in ((ANN, BOB), (BOB, ANN)):
            scene = session.scene(reader)
            for line in (*scene.earlier, *scene.happened):
                treasure = " as the reward of " in line.text and line.text.startswith(
                    f"{other} gets "
                )
                if not line.text.startswith(f"{other} ") or treasure:
                    continue  # a treasure is face up
                if secret.search(line.text) and "pays for" not in line.text:
                    assert allowed.fullmatch(line.text), line.text
                    read += 1

    play_all(played(2, {}, deck), visit, steps=250)
    assert read > 100


def test_what_was_read_stays_for_the_last_turns():
    before, turns, answers = [], [], 0

    def visit(session, seat, scene, offered):
        nonlocal before, answers
        after = session.scene(seat)
        told = [*scene.earlier, *scene.happened]
        kept = list(after.earlier)
        chose = offered.kind in ("CHOOSE_TARGET", "DECLINE_DECISION")
        if chose and kept[-1].text.startswith(f"{seat} chooses: "):
            answers += 1
            assert kept.pop().text.startswith(f"{seat} chooses: {offered.text}")
        # Only the oldest turns can have gone, and always whole.
        assert kept == told[len(told) - len(kept) :]
        if len(kept) < len(told):
            assert kept[0].kind == "turn"
        turns.append(sum(line.kind == "turn" for line in after.earlier))

    play_all(played(4, {"Bob": "scoring"}), visit)
    assert max(turns) == KEPT_TURNS and answers


def test_every_event_that_a_seat_can_see_is_told_or_silent_on_purpose():
    private = (
        ev.CardDrawn,
        ev.DecisionCompleted,
        ev.HandObserved,
        ev.LootTransferred,
        ev.PileObserved,
        HiddenDraw,
        HiddenLootTransfer,
        HiddenPileLook,
    )
    assert set(_TOLD) & set(SILENT) == set()
    assert set(_TOLD) | set(SILENT) == {*_PUBLIC_EVENTS, *private, Answer}


def test_events_that_few_games_have_are_told_too():
    """A wrong value in a sentence would stop the game of the page."""
    shown = [line.text for event, _ in EVENTS for line in tell([event])[0]]
    assert "A monster" not in str(shown)
    card, cents = ref("card", DIME), RollCategory.NON_ATTACK
    for event, line in (
        (ev.PurchaseFailed(ANN, 10), "Ann buys nothing: cannot pay 10¢."),
        (ev.PurchaseFailed(ANN, None), "Ann buys nothing: nothing is left."),
        (
            ev.ItemFound(ANN, "treasure", card),
            "Ann finds A Dime!! in the treasure deck and gains it.",
        ),
        (
            ev.RewardDrawShortfall(ANN, card, "loot", 2, 1),
            "Ann gets only 1 of 2 cards: the loot deck is empty.",
        ),
        (ev.HandObserved(BOB, (card,), ANN), "Ann looks at Bob's hand: A Dime!!"),
        (ev.HandObserved(BOB, (), ANN), "Ann looks at Bob's hand: empty."),
        (
            ev.PileObserved("loot", "deck", (), ANN),
            "Ann looks at the loot deck: empty.",
        ),
    ):
        assert [told.text for told in tell([event])[0]] == [line]
    die = [ev.RollPlaced(1, ANN, cents, 3), ev.RollCancelled(1, "combat_ended")]
    assert [line.text for line in tell(die)[0]] == [
        "Ann rolls a 3.",
        "Ann's die is cancelled.",
    ]


@pytest.mark.parametrize("deck", PLAYABLE)
def test_a_whole_game_has_no_technical_line_and_no_death_without_cause(deck):
    technical = re.compile(
        r"stack|resolv|fizzl|pushed|provisional|replacement|non.attack|\w_\w|[{}<>]"
        r"|loot damage|ability damage|exhausted|declin|before|!\.|\.\.",
        re.IGNORECASE,
    )
    kinds, deaths = set(), 0

    def visit(_session, _seat, scene, _offer):
        nonlocal deaths
        said = [*scene.happened, *scene.dice]
        kinds.update(line.kind for line in said)
        lines = [line.text for line in said] + [scene.question, *scene.notes]
        assert [line for line in lines if technical.search(line)] == []
        names = " ".join(entry.name for entry in scene.stack)
        assert not re.search(r"\w_\w|loot damage|hit damage|miss damage", names)
        dead = [line.text for line in scene.happened if " dies" in line.text]
        deaths += len(dead)
        assert not [line for line in dead if re.search(r" dies\.$", line)]

    session = play_all(played(3, {"Bob": "scoring"}, deck), visit, steps=2_000)
    assert session.scene(ANN).outcome and deaths > 3
    # The page has a pace for each kind of line.
    script = (web.PAGE / "scene.js").read_text(encoding="utf-8")
    pace = re.search(r"PACE_MS = \{(.*?)\}", script).group(1)
    assert kinds == {"turn", "plain", "die", "harm", "death"}
    assert kinds == set(re.findall(r"(\w+):", pace))


# ── Choices ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", SCENARIOS)
def test_no_choice_speaks_of_declining(monkeypatch, paid_item, name):  # noqa: F811
    config, begin, expected = SCENARIOS[name]
    game = make(monkeypatch, **config)
    begin(game)
    for _, owner, _, _, optional in expected:
        reach_decision(game)
        scene = draw(game.observe(owner), 1)
        assert "eclin" not in scene.question and scene.question.endswith((".", "?"))
        labels = [offered.text for offered in scene.offers]
        assert all(labels) and "eclin" not in str(labels)
        refusals = [o for o in scene.offers if o.kind == "DECLINE_DECISION"]
        assert len(refusals) == optional
        if optional:
            assert refusals[0].text != "Choose nothing"  # each one has its own words
        offer(game, lambda c: isinstance(c, ChooseTarget))


def test_a_look_at_a_deck_says_where_the_card_goes(monkeypatch):
    for index, kind in enumerate((ChooseTarget, DeclineDecision)):
        game = make(monkeypatch, items=[(A, "SACK_HEAD")])
        use(game, "sack_head_loot")
        reach_decision(game)
        top = game.zones.loot_deck.cards[-1]
        scene = draw(game.observe(A), 1)
        assert scene.question == (
            "Sack Head: the top card of the loot deck is A Penny! Where do you want it?"
        )
        assert [o.text for o in scene.offers] == [
            "Put A Penny! on the bottom",
            "Keep A Penny! on top",
        ]
        offer(game, lambda c, kind=kind: isinstance(c, kind))
        assert (game.zones.loot_deck.cards[-1] == top) is bool(index)


@pytest.mark.parametrize("wanted", ["Cain's Eye", "Golden Horseshoe"])
def test_the_order_of_two_abilities_is_the_one_on_the_button(monkeypatch, wanted):
    """The ability chosen first goes on the stack first, and so happens last."""
    items = [(B, "CAINS_EYE"), (B, "GOLDEN_HORSESHOE")]
    other = ({"Cain's Eye", "Golden Horseshoe"} - {wanted}).pop()
    game = make(monkeypatch, items=items)
    game.step(EndTurn(), actor=A)  # B starts the next turn
    reach_decision(game)
    scene = draw(game.observe(B), 1)
    assert scene.question == "Two abilities trigger together. Which one happens first?"
    label = f"{wanted} first, then {other}"
    number = [offered.text for offered in scene.offers].index(label)
    game.step(game.observe(B).actions[number].command, actor=B)
    top = draw(game.observe(B), 1).stack[0].name
    assert wanted in top and other not in top
    reach_decision(game)
    assert draw(game.observe(B), 1).question.startswith(f"{wanted}: ")


def test_a_group_of_three_abilities_asks_for_the_last_one(monkeypatch):
    game = make(monkeypatch, items=[(A, "EYE_OF_GREED")] * 3, face=5)
    choose_attack(game, AttackMonster(0))
    reach_decision(game)
    scene = draw(game.observe(A), 1)
    assert scene.question.endswith("Choose the one that happens last.")
    assert [offered.text for offered in scene.offers] == [
        f"Eye Of Greed: gain cents ({n} of 3)" for n in (1, 2, 3)
    ]


def test_the_page_gets_the_story_as_plain_data():
    scene = Session(played(3, {"Bob": "scoring"})).scene(ANN).as_dict()
    assert json.loads(json.dumps(scene))["happened"][-1] == {
        "text": "Turn 1: Ann",
        "kind": "turn",
        "die": [],
    }


def test_a_played_card_is_told_from_one_that_becomes_an_item(monkeypatch):
    hands = [(A, "CAINS_EYE"), (A, LOOT_COIN), (A, BOMB_BANG)]
    for card, line in (
        ("CAINS_EYE", "Cain's Eye is now an item of A."),
        (LOOT_COIN, "A gains 1¢ from A Penny!"),
        (BOMB_BANG, "A takes 1 damage from A's Bomb!"),
    ):
        reader = Reader(monkeypatch, hands=hands)
        play(reader.game, card)
        lines = reader.passes(4)
        assert line in lines
        assert sum("is now an item" in told for told in lines) == (card == "CAINS_EYE")
        assert not any("discards" in told for told in lines)


# ── Effects without an event of their own ───────────────────────────────────


def settle(reader):
    """Pass until the stack is empty and A can act again."""
    game = reader.game
    while game.observe(A).stack or game.acting_seat != A:
        reader.passes(1)


def test_a_destroyed_soul_is_told_and_is_no_cause_of_another_death(monkeypatch):
    reader = Reader(
        monkeypatch,
        hands=[(A, GOLD_BOMB)],
        monsters=(CLOTTY, "WIZOOB"),
        souls=[(B, CLOTTY)],
        face=6,
    )
    game = reader.game
    play(game, GOLD_BOMB, game.monster_target(0))
    reach_decision(game)
    offer(game, lambda c: getattr(c, "target", None) == PlayerTarget(B))
    settle(reader)
    assert not game.state.get_player(B).souls
    assert "Clotty, a soul, is destroyed by Wizoob." in reader.lines
    choose_attack(game, AttackMonster(1))
    lines = reader.passes(14)
    assert [line for line in lines if line.startswith("Clotty dies")] == [
        "Clotty dies: 1 damage from A."
    ]


def test_a_waiting_die_counts_the_bonus_of_the_attacker(monkeypatch):
    config = {"items": [(A, "MEAT!")], "monsters": (CLOTTY,), "face": 2}
    reader = Reader(monkeypatch, **config)
    choose_attack(reader.game, AttackMonster(0))
    waiting = "A's roll is 2, which counts as 3: would hit. Clotty would take 1 damage."
    while not reader.game.observe(A).rolls:
        reader.passes(1)
    assert reader.dice == [waiting]
    # The terminal and the bots still read the die as it was rolled.
    assert reader.game.observe(A).combat_preview.is_hit is False
    lines = reader.passes(6)
    assert "A's 3 hits Clotty, which needs 3 or more." in lines


def test_more_damage_is_not_called_a_protection(monkeypatch):
    reader = Reader(monkeypatch, monsters=("HORF",), face=2)
    choose_attack(reader.game, AttackMonster(0))
    lines = reader.passes(6)
    assert reader.dice[0] == (
        "A's roll is 2: would miss. A would take 1 damage. "
        "Still to count: Horf (+1 damage)."
    )
    assert any(line.startswith("A takes 2 damage from Horf") for line in lines)


@pytest.mark.parametrize(
    ("card", "ability", "target", "rule"),
    [
        (
            "CHAOS",
            "rotate",
            None,
            "Each player gives their hand to the player to their left.",
        ),
        (
            "INCUBUS",
            "inspect_and_swap",
            PlayerTarget(B),
            "Look at a player's hand. "
            "You may swap a card from your hand with one of theirs.",
        ),
    ],
)
def test_a_player_reads_why_their_hand_changed(
    monkeypatch, card, ability, target, rule
):
    hands = [(A, DIME), (B, BLANK_RUNE)]
    reader = Reader(monkeypatch, items=[(A, card)], hands=hands)
    use(reader.game, ability, target)
    lines = reader.passes(6)
    hand = {card.ref.card_id for card in reader.game.observe(B).hand}
    assert DIME in hand and BLANK_RUNE not in hand
    assert lines == [
        f"A uses {pretty_name(card)}.",
        f'A\'s {pretty_name(card)}: "{rule}"',
    ]


@pytest.mark.parametrize("card", ["SHOP_UPGRADE!", "XL_FLOOR!"])
def test_two_abilities_in_a_row_are_both_explained(monkeypatch, card):
    """The line of the first one says nothing about the one below it."""
    reader = Reader(monkeypatch, refills=(card,))
    declare_attack(reader.game)
    reader.game.step(AttackMonsterDeck(), actor=A)
    lines = reader.passes(12)
    rules = [line for line in lines if line.startswith(f'{pretty_name(card)}: "When')]
    assert len(rules) == len(set(rules)) == len(MONSTERS[card].abilities) == 2


@pytest.mark.parametrize("response", ["CHAOS", "CAINS_EYE"])
def test_a_response_does_not_hide_the_rule_of_an_item(monkeypatch, response):
    chaos = [(A, response)] if response == "CHAOS" else []
    loot = [(A, response)] if response != "CHAOS" else []
    reader = Reader(
        monkeypatch,
        items=[(A, "INCUBUS"), *chaos],
        hands=[(A, DIME), (B, BLANK_RUNE), *loot],
    )
    use(reader.game, "inspect_and_swap", PlayerTarget(B))
    if chaos:
        use(reader.game, "rotate")
    else:
        play(reader.game, response)
    settle(reader)
    rules = [line for line in reader.lines if line.startswith("A's Incubus: ")]
    assert len(rules) == 1


def test_a_forced_discard_names_its_source(monkeypatch):
    reader = Reader(
        monkeypatch,
        refills=("CURSE_OF_AMNESIA",),
        hands=[(A, GOLD_BOMB), (A, DIME), (A, DIME)],
    )
    game = reader.game
    declare_attack(game)
    game.step(AttackMonsterDeck(), actor=A)
    reader.passes(1)
    settle(reader)
    game.step(EndTurn(), actor=A)
    lines = reader.passes(8)
    for card in ("Gold Bomb!!", "A Dime!!"):
        assert f"A discards {card} because of Curse Of Amnesia." in lines


def test_a_monster_that_does_not_die_says_why(monkeypatch):
    config = {"monsters": ("HEADLESS_HORSEMAN",), "hands": [(A, GOLD_BOMB)]}
    reader = Reader(monkeypatch, **config)
    kill_the_monster(reader.game)
    lines = reader.passes(6)
    assert reader.game.observe(B).monsters[0].hp == 2
    assert lines[-1] == (
        'Headless Horseman: "The first time this would die each turn, it does not die. '
        'It heals 2 HP and gets +1 evasion and -1 attack until the end of the turn."'
    )
    assert not any("dies:" in line for line in lines)
    survived = [e for part in reader.parts for e in part if type(e) is MonsterSurvived]
    assert [render_event(event) for event in survived] == [
        "  > Headless Horseman would die, but stays in play"
    ]


@pytest.mark.parametrize("seat", [A, B])
def test_a_rule_that_says_you_names_its_player(monkeypatch, seat):
    config = {"items": [(B, "TAROT_CLOTH")], "monsters": (CLOTTY,), "face": 4}
    reader = Reader(monkeypatch, seat, **config)
    play(reader.game, LOOT_COIN)  # so A has no card to give
    settle(reader)
    choose_attack(reader.game, AttackMonster(0))
    lines = reader.passes(8)
    assert any(line.startswith("B's Tarot Cloth: \"Each time") for line in lines)


@pytest.mark.parametrize("card", ["CAINS_EYE", DIME, BLANK_RUNE])
def test_a_cancelled_card_is_told_once(monkeypatch, card):
    reader = Reader(monkeypatch, hands=[(A, card), (A, "BUTTER_BEAN")])
    reader.game.state.turn_flags.loot_plays_allowed = 2
    play(reader.game, card)
    play(reader.game, "BUTTER_BEAN")
    lines = reader.passes(6)
    name = pretty_name(card)
    assert tidy(f"Butter Bean! cancels {name}.") in lines
    assert not any("discards" in line for line in lines)


def test_a_card_can_cancel_a_copy_of_itself(monkeypatch):
    beans = [(A, "BUTTER_BEAN"), (A, "BUTTER_BEAN")]
    reader = Reader(monkeypatch, hands=[(A, DIME), *beans])
    game = reader.game
    game.state.turn_flags.loot_plays_allowed = 3
    play(game, DIME)
    play(game, "BUTTER_BEAN")
    first = game.observe(A).stack[-1].stack_id
    play(game, "BUTTER_BEAN", StackItemTarget(first))
    lines = reader.passes(10)
    assert "Butter Bean! cancels Butter Bean!" in lines
    assert "A gains 10¢ from A Dime!!" in lines
    assert not any("discards" in line for line in lines)


def test_a_player_can_have_the_name_of_a_monster(monkeypatch):
    clotty = PlayerId("Clotty")
    config = {"hands": [(clotty, BOMB_BANG), (clotty, GOLD_BOMB)], "hp": 3}
    seats = (clotty, B)
    reader = Reader(monkeypatch, seats=seats, monsters=(CLOTTY,), **config)
    game = reader.game
    game.state.turn_flags.loot_plays_allowed = 2
    play(game, BOMB_BANG, PlayerTarget(clotty))
    reader.passes(4)
    play(game, GOLD_BOMB, game.monster_target(0))
    lines = reader.passes(8)
    assert "Clotty dies: 3 damage from Clotty's Gold Bomb!!" in lines


def test_the_end_of_a_curse_has_a_name_in_an_order(monkeypatch):
    config = {"items": [(A, "BLOODY_PENNY")], "hands": [(A, GOLD_BOMB)], "hp": 3}
    reader = Reader(monkeypatch, refills=("CURSE_OF_PAIN",), **config)
    game = reader.game
    declare_attack(game)
    game.step(AttackMonsterDeck(), actor=A)
    reader.passes(1)  # places the curse
    settle(reader)  # the first player offered is A
    assert game.state.get_player(A).curses
    play(game, GOLD_BOMB, PlayerTarget(A))
    reach_decision(game)
    labels = {offered.text for offered in draw(game.observe(A), 1).offers}
    assert labels == {
        "The curse first, then Bloody Penny",
        "Bloody Penny first, then The curse",
    }
