"""The card count must fail when a counted card, its test or its number goes away."""

import runpy
from pathlib import Path

import pytest
from pydantic import ValidationError

from foursouls.profiles import BASE_GAME_V2_TRIAL
from tests.acceptance.test_card_sentences import MONSTERS as TESTED_MONSTERS

ROOT = Path(__file__).resolve().parents[2]
COVERAGE = runpy.run_path(str(ROOT / "scripts" / "card_coverage.py"))
load, report, main = (COVERAGE[name] for name in ("load", "report", "main"))
REGISTERED = COVERAGE["registered_cards"]()
STARTING_ITEMS = COVERAGE["starting_items"]()
PUBLIC_TESTS = COVERAGE["public_tests"]()


@pytest.fixture
def cards():
    return load()


def wrong_number(count, expected):
    return f"{count} designs are complete, but the list expects {expected}"


def problems(cards, *, registered=REGISTERED, tests=PUBLIC_TESTS):
    return COVERAGE["problems"](cards, registered, STARTING_ITEMS, tests)


def test_the_list_matches_the_registered_cards_and_the_public_tests(cards):
    assert problems(cards) == []


def test_the_list_has_the_designs_of_the_inventory(cards):
    text = (ROOT / "EFFECT_INVENTORY.md").read_text(encoding="utf-8")
    routing = text.split("## Base Game V2 delivery routing")[1].split("\n## ")[0]
    named = {word for word in routing.split("`") if word.startswith("b2-")}
    assert set(cards.designs) == named


def test_the_stats_and_reward_of_every_counted_monster_are_tested(cards):
    monsters = {
        str(card)
        for card, definition in COVERAGE["MONSTERS"].items()
        if not definition.is_event
    }
    counted = {d.card for d in COVERAGE["complete_designs"](cards).values()}
    assert {row[0] for row in TESTED_MONSTERS} == counted & monsters


def test_the_trial_deck_holds_every_complete_design_and_no_other_card(cards):
    complete = {d.card for d in COVERAGE["complete_designs"](cards).values()}
    # A starting item is in no deck, so it cannot be played before its character.
    waiting = {i for owner, i in STARTING_ITEMS.items() if owner not in complete}
    trial = BASE_GAME_V2_TRIAL.designs()
    assert trial - complete == set(), "not complete, so not in the trial deck"
    assert complete - trial - waiting == set(), "complete, so the trial deck needs it"


def test_a_design_listed_twice_is_rejected(tmp_path):
    text = COVERAGE["LIST"].read_text(encoding="utf-8")
    path = tmp_path / "list.yaml"
    path.write_text(text.replace("  b2-ambush:\n", "  b2-bomb:\n"), encoding="utf-8")
    with pytest.raises(ValueError, match="b2-bomb is listed twice"):
        load(path)


def test_the_command_prints_the_number_and_the_missing_designs(cards, capsys):
    main()
    printed = capsys.readouterr().out
    share = f"{cards.complete / 287:.1%}"
    assert printed.startswith(
        f"Base Game V2: {cards.complete} of 287 designs are complete ({share}).\n"
    )
    assert "  b2-cain: Its player does not go first.\n" in printed
    assert "  b2-ambush\n" in printed
    assert "b2-bomb\n" not in printed


def test_every_counted_card_is_needed(cards):
    for name, design in COVERAGE["complete_designs"](cards).items():
        found = problems(cards, registered=REGISTERED - {design.card})
        assert f"{name}: the card {design.card} is not registered" in found


def test_a_lower_number_fails(cards):
    cards.designs["b2-bomb"] = None
    number = cards.complete
    assert wrong_number(number - 1, number) in problems(cards)


def test_a_higher_number_must_be_recorded(cards):
    number = cards.complete
    cards.complete = number - 1
    assert problems(cards) == [wrong_number(number, number - 1)]


def test_a_known_difference_is_not_counted(cards):
    cards.designs["b2-bomb"].tests = []
    cards.designs["b2-bomb"].gap = "It deals 2 damage."
    assert problems(cards) == [wrong_number(cards.complete - 1, cards.complete)]
    assert "  b2-bomb: It deals 2 damage." in report(cards)


def test_a_counted_design_needs_public_tests_that_exist(cards):
    (first, *_) = cards.designs["b2-bomb"].tests
    assert f"b2-bomb: tests/acceptance has no {first}" in problems(
        cards, tests=PUBLIC_TESTS - {first}
    )
    cards.designs["b2-bomb"].tests = []
    assert problems(cards) == ["b2-bomb needs either its public tests or its gap"]


def test_a_new_card_must_be_linked(cards):
    assert problems(cards, registered=REGISTERED | {"NEW_CARD"}) == [
        "NEW_CARD is registered, but the list does not name it"
    ]


def test_one_card_cannot_count_twice(cards):
    cards.designs["b2-chest_2"].card = "CHEST"
    found = problems(cards)
    assert "CHEST is listed twice" in found
    assert "CHEST_2 is registered, but the list does not name it" in found


def test_a_design_cannot_leave_the_list(cards):
    del cards.designs["b2-ambush"]
    assert problems(cards) == ["The list has 286 designs instead of 287"]


def test_an_outside_card_that_leaves_the_game_leaves_the_list(cards):
    assert problems(cards, registered=REGISTERED - {"GAPER"}) == [
        "GAPER is listed as outside the designs, but is not registered"
    ]


def test_a_character_waits_for_its_starting_item(cards):
    cards.designs["b2-the_d6"].tests = []
    cards.designs["b2-the_d6"].gap = "The item has no effect."
    assert "b2-isaac cannot be complete before its starting item THE_D6" in problems(
        cards
    )


def test_a_design_without_a_card_cannot_have_tests(cards):
    cards.designs["b2-bomb"].card = None
    assert "b2-bomb has tests or a gap, but no card" in problems(cards)


def test_an_unknown_field_is_named(tmp_path):
    path = tmp_path / "cards.yaml"
    path.write_text(
        "complete: 0\noutside: {}\ndesigns:\n  b2-bomb: {crad: BOMB}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="crad"):
        load(path)


def test_the_command_fails_and_says_why(monkeypatch):
    monkeypatch.setitem(
        main.__globals__, "registered_cards", lambda: REGISTERED - {"BOMB!"}
    )
    with pytest.raises(SystemExit, match="b2-bomb: the card BOMB! is not registered"):
        main()
