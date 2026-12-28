"""R26: a game with the trial deck, from the choice of a character to the victory."""

import pytest

from foursouls.batch import BatchConfig, play
from foursouls.cards.characters import CAIN, EVE, ISAAC, JUDAS, LILITH, MAGDALENE
from foursouls.cards.names import pretty_name
from foursouls.cli import app
from foursouls.hosting import deal_characters
from foursouls.profiles import (
    BASE_GAME_V2_TRIAL,
    MIXED_EDITION_DEMO_3C,
    PLAYABLE,
    build_game,
)
from foursouls.scenario import as_scenario, replay
from tests.acceptance.test_cli_bot_seats import Quit, Terminal, capture_game

TRIAL = BASE_GAME_V2_TRIAL.profile_id


def characters(game):
    players = [game.state.get_player(seat) for seat in game.state.turn_order]
    return [player.character.card_ref.card_id for player in players]


def test_the_decks_have_the_copies_that_the_maintainer_chose():
    several = {str(card): n for card, n in BASE_GAME_V2_TRIAL.loot if n > 1}
    assert several == {
        "LOOT_COIN": 5,
        "TWO_CENTS": 6,
        "THREE_CENTS": 5,
        "FOUR_CENTS": 4,
        "NICKEL": 3,
        "BOMB!": 3,
        "BUTTER_BEAN": 3,
        "SOUL_HEART": 2,
        "DICE_SHARD": 2,
    }
    sizes = [len(BASE_GAME_V2_TRIAL.deck(k)) for k in ("loot", "treasure", "monster")]
    assert sizes == [42, 25, 57]
    single = (*BASE_GAME_V2_TRIAL.treasure, *BASE_GAME_V2_TRIAL.monster)
    assert {copies for _, copies in single} == {1}
    assert BASE_GAME_V2_TRIAL.starting_cents == 3
    game = build_game(BASE_GAME_V2_TRIAL, ("A", "B"))
    assert len(game.state.get_player("A").hand) == 3
    assert len(game.zones.monster_slots.slots) == len(game.zones.shop_slots.slots) == 2


def test_the_usual_deck_stays_the_first_choice():
    first, *others = PLAYABLE
    assert first == MIXED_EDITION_DEMO_3C.profile_id
    assert others == [TRIAL]


@pytest.mark.parametrize("index", range(3))
def test_a_whole_seeded_game_ends_and_replays(index):
    # Conservation is checked after each command of a run.
    config = BatchConfig(0, ("scoring", "scoring"), TRIAL)
    run = play(config, index)
    assert (run.summary["outcome"], run.summary["error"]) == ("win", None)
    assert replay(as_scenario(run, TRIAL)) is None


def test_each_player_gets_the_chosen_character_and_its_item():
    chosen = (LILITH, JUDAS, ISAAC)
    game = build_game(BASE_GAME_V2_TRIAL, ("A", "B", "C"), seed=4, characters=chosen)
    assert characters(game) == list(chosen)
    items = [game.state.get_player(seat).items for seat in game.state.turn_order]
    starting = [[item.card_ref.card_id for item in held] for held in items]
    assert starting == [["INCUBUS"], ["BOOK_OF_BELIAL"], ["THE_D6"]]
    # The choice changes no shuffle.
    usual = build_game(BASE_GAME_V2_TRIAL, ("A", "B", "C"), seed=4)
    assert characters(usual) == [ISAAC, MAGDALENE, JUDAS]
    assert usual.zones.loot_deck == game.zones.loot_deck
    assert usual.zones.monster_deck == game.zones.monster_deck
    assert usual.zones.treasure_deck == game.zones.treasure_deck


@pytest.mark.parametrize(
    "chosen", [(ISAAC, ISAAC), (ISAAC, CAIN), (ISAAC,), (ISAAC, JUDAS, LILITH)]
)
def test_a_character_is_never_shared_nor_from_another_deck(chosen):
    with pytest.raises(ValueError, match="character"):
        build_game(BASE_GAME_V2_TRIAL, ("A", "B"), characters=chosen)


def test_the_seed_draws_the_character_of_a_bot_among_the_others():
    def bot(seed):
        dealt = deal_characters(TRIAL, ("Ann", "Bob"), {"Ann": JUDAS}, seed)
        assert dealt == deal_characters(TRIAL, ("Ann", "Bob"), {"Ann": JUDAS}, seed)
        assert dealt[0] == JUDAS
        return dealt[1]

    assert {bot(seed) for seed in range(30)} == {ISAAC, MAGDALENE, LILITH, EVE}
    full = deal_characters(TRIAL, tuple("ABCDE"), {"C": ISAAC}, 1)
    assert full[2] == ISAAC and set(full) == set(BASE_GAME_V2_TRIAL.characters)


def test_a_person_plays_the_trial_deck_in_the_cli_to_the_end(monkeypatch, capsys):
    # A wrong answer is asked again, in the choice of the cards and of the character.
    answers = ["3", "2", "2", "Ann", "", "0", "x", "4", "Bot", "scoring", "1"]
    terminal = Terminal(monkeypatch, answers)
    games = capture_game(monkeypatch)
    app.run()
    output = capsys.readouterr().out
    assert "2. Base Game V2 trial deck, partial: 110 of the 287 cards" in output
    assert output.count("Please enter a number between 1 and 2.") == 1
    assert output.count("Please enter a number between 1 and 5.") == 2
    assert "4. Lilith (Incubus)" in output
    assert "5. Eve (The Curse)" in output
    (game,) = games
    assert game.game_over and "wins!" in output
    mine, bot = characters(game)
    assert mine == LILITH != bot
    first = terminal.views[0].players
    assert [p.character.name for p in first] == [pretty_name(c) for c in (mine, bot)]


def test_people_choose_among_the_characters_that_are_left(monkeypatch, capsys):
    # Enter takes the first one: Isaac for Ann, then Maggy for Ben.
    answers = ["2", "3", "Ann", "", "", "Bot", "combat", "Ben", "", "", "3"]
    Terminal(monkeypatch, answers, limit=1)
    games = capture_game(monkeypatch)
    with pytest.raises(Quit):
        app.run()
    asked = capsys.readouterr().out.split("Character of Ben:")[1]
    assert "1. Maggy (Yum Heart)" in asked and "Isaac (" not in asked.split("Ben")[0]
    ann, bot, ben = characters(games[0])
    assert (ann, ben) == (ISAAC, MAGDALENE) and bot in (JUDAS, LILITH, EVE)
