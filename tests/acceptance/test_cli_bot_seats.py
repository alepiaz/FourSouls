"""R17 bot seats: people and bots at one terminal, from setup to victory."""

import re

import pytest

from agents.registry import POLICIES
from foursouls import hosting
from foursouls.cli import app
from foursouls.cli.controller import prompt_action
from foursouls.cli.menus import build_menu
from foursouls.engine.events import AllPlayersPassed, GameWon, PriorityPassed
from foursouls.engine.game_loop import Game
from foursouls.engine.rng import RNG
from foursouls.model.refs import PlayerId
from foursouls.profiles import MIXED_EDITION_DEMO_3C, build_game

HANDOFF = "Pass the terminal to "


class Quit(Exception):
    """Ends a scripted game at a chosen prompt."""


def menu_path(menu, command):
    """Return the numbers to type to choose an offered command."""
    for number, option in enumerate(menu, start=1):
        if option.action is not None:
            if option.action.command == command:
                return [str(number)]
        elif path := menu_path(option.children, command):
            return [str(number), *path]
    return []


class Terminal:
    """Types the setup answers, then plays every human seat with a policy."""

    def __init__(self, monkeypatch, answers=(), *, limit=5_000):
        self.answers, self.asked, self.views = list(answers), [], []
        self.limit = limit
        self.player = POLICIES["scoring"](RNG(7))
        monkeypatch.setattr("builtins.input", self.input)
        monkeypatch.setattr(app, "prompt_action", self.choose)

    def input(self, prompt=""):
        self.asked.append(prompt)
        return "" if prompt.startswith(HANDOFF) else self.answers.pop(0)

    def choose(self, view, *, debug=False):
        if len(self.views) == self.limit:
            raise Quit
        self.views.append(view)
        assert not self.answers
        self.answers = menu_path(build_menu(view, debug=debug), self.player(view))
        return prompt_action(view, debug=debug)

    @property
    def handoffs(self):
        return [ask.split(".")[0] for ask in self.asked if ask.startswith(HANDOFF)]


class Reading:
    """Checks at every prompt that a person reads all they missed, and only that."""

    def __init__(self, monkeypatch, games, *, mixed):
        self.games, self.mixed = games, mixed
        self.steps, self.since, self.last = None, {}, None
        self.shown, self.pending = (), ()
        choose = app.prompt_action

        def checked(view, *, debug=False):
            assert view.events == self.expected(view.viewer)
            ballots = view.item_ballots
            assert self.shown == tuple(e for e in view.events if e not in ballots)
            assert set(view.rolls) <= set(self.pending)
            self.last = view.viewer
            chosen = choose(view, debug=debug)
            for seat in (view.viewer,) if mixed else games[0].state.turn_order:
                self.since[seat] = len(self.steps)
            return chosen

        build, display = hosting.build_game, app.display_events

        def recorded(*args, **kwargs):
            game = build(*args, **kwargs)
            self.steps = list(game.log.events)
            return game

        step = Game.step

        def record(game, command, *, actor=None):
            result = step(game, command, actor=actor)
            self.steps.extend(result.events)
            return result

        def show(events, **kwargs):
            self.shown, self.pending = events, kwargs.get("pending", ())
            display(events, **kwargs)

        monkeypatch.setattr(app, "prompt_action", checked)
        monkeypatch.setattr(hosting, "build_game", recorded)
        monkeypatch.setattr(Game, "step", record)
        monkeypatch.setattr(app, "display_events", show)

    def expected(self, seat):
        passes = (PriorityPassed, AllPlayersPassed) if self.mixed else ()
        missed = [
            event
            for event in self.steps[self.since.get(seat, 0) :]
            if not isinstance(event, passes)
        ]
        return self.games[0].observe(seat, events=missed).events


def record_bots(monkeypatch):
    """Record every view that a bot receives, and the RNG it was built with."""
    seen, rngs = [], []

    def recorded(factory):
        def build(rng):
            rngs.append(rng)
            policy = factory(rng)

            def choose(view):
                seen.append(view)
                return policy(view)

            return choose

        return build

    recorders = {name: recorded(factory) for name, factory in POLICIES.items()}
    monkeypatch.setattr(hosting, "POLICIES", recorders)
    return seen, rngs


def capture_game(monkeypatch):
    games = []

    def build(*args, **kwargs):
        games.append(build_game(*args, check_conservation=True, **kwargs))
        return games[-1]

    monkeypatch.setattr(hosting, "build_game", build)
    return games


# Seeds of games that end: with three or more seats a demo game may never do so.
@pytest.mark.parametrize(
    ("bots", "seed"), [(("economy",), 0), (("scoring", "combat", "economy"), 50)]
)
def test_one_person_plays_bots_from_setup_to_victory(monkeypatch, capsys, bots, seed):
    answers = ["", str(len(bots) + 1), "Ann", "human"]
    for bot in bots:
        answers += ["", bot]
    terminal = Terminal(monkeypatch, [*answers, str(seed)])
    seen, _ = record_bots(monkeypatch)
    games = capture_game(monkeypatch)
    choose = terminal.choose

    def checked(view, *, debug=False):
        (game,) = games
        hidden = {
            card.instance_id
            for player in game.state.players.values()
            if player.player_id != "Ann"
            for card in player.hand
        }
        shown = repr(view)
        assert view.viewer == "Ann"
        assert not [card for card in hidden if f"'{card}'" in shown]
        return choose(view, debug=debug)

    monkeypatch.setattr(app, "prompt_action", checked)
    reading = Reading(monkeypatch, games, mixed=True)
    app.run()

    # The last screen also tells everything since the person's last choice.
    assert reading.shown == reading.expected(PlayerId("Ann"))
    output = capsys.readouterr().out
    assert re.search(r"Game over\. \w+ wins!", output)
    assert games[0].game_over
    assert terminal.handoffs == []
    assert {view.viewer for view in seen} == {f"P{n + 2}" for n in range(len(bots))}
    assert all(view.viewer == view.acting for view in seen)
    # A bot's draws are told without the card, and its board is never shown.
    assert re.search(r"> P2 draws a card$", output, re.MULTILINE)
    assert not re.search(r"> P\d draws (?!a card$)", output, re.MULTILINE)
    assert set(re.findall(r"You are (\w+)", output)) == {"Ann"}
    # A changed die keeps its name, even if it ended before the next prompt.
    assert " attack roll from " in output
    assert "changed a roll from" not in output


def test_people_share_the_terminal_without_a_handoff_for_the_bot(monkeypatch, capsys):
    answers = ["", "3", "Ann", "", "Bot", "scoring", "Cat", "", "3"]
    terminal = Terminal(monkeypatch, answers, limit=200)
    seen, _ = record_bots(monkeypatch)
    Reading(monkeypatch, capture_game(monkeypatch), mixed=True)
    with pytest.raises(Quit):
        app.run()

    seats = [view.viewer for view in terminal.views]
    turns = [s for i, s in enumerate(seats) if i == 0 or s != seats[i - 1]]
    assert len(turns) > 4
    # The limit stops the next prompt, which may follow one more handoff.
    expected = [HANDOFF + seat for seat in turns]
    assert terminal.handoffs[: len(turns)] == expected
    assert len(terminal.handoffs) - len(turns) in (0, 1)
    assert HANDOFF + "Bot" not in terminal.handoffs
    # Each person reads everything the bot did, even when the other plays between.
    for person in ("Ann", "Cat"):
        read = [
            event.turn_number
            for view in terminal.views
            if view.viewer == person
            for event in view.events
            if event.name == "TurnStarted" and event.player_id == "Bot"
        ]
        assert len(read) >= 2
        assert read == sorted(set(read))
    assert {view.viewer for view in seen} == {"Bot"}


def test_last_screen_is_for_the_person_who_chose_last(monkeypatch, capsys):
    answers = ["", "3", "Ann", "", "Bot", "scoring", "Cat", "", "0"]
    terminal = Terminal(monkeypatch, answers)
    reading = Reading(monkeypatch, capture_game(monkeypatch), mixed=True)
    step = Game.step

    def ending(game, command, *, actor=None):
        result = step(game, command, actor=actor)
        # Seeded games tend to end on a choice of the first person, so stop here:
        # after two choices of Cat in a row, Ann has more to read than Cat.
        last_two = [view.viewer for view in terminal.views[-2:]]
        if len(terminal.views) >= 150 and last_two == ["Cat", "Cat"] and actor == "Cat":
            game.game_over = True
        return result

    monkeypatch.setattr(Game, "step", ending)
    app.run()
    assert reading.last == "Cat"
    assert reading.shown == reading.expected(PlayerId("Cat"))
    assert reading.shown != reading.expected(PlayerId("Ann"))
    output = capsys.readouterr().out
    assert " attack roll from " in output
    assert "changed a roll from" not in output


def test_mixed_table_ends_with_the_board_and_leaves_passes_out(monkeypatch, capsys):
    Terminal(monkeypatch, ["", "2", "Ann", "", "Bot", "combat", "0"], limit=20)
    with pytest.raises(Quit):
        app.run()
    output = capsys.readouterr().out
    assert "passes priority" not in output and "All players passed" not in output
    assert "Bot declares an attack" in output
    boards = [text for text in output.split("b back")[:-1] if "You are Ann" in text]
    assert len(boards) == 20
    for text in boards:
        assert "  > " not in text[text.rindex("You are Ann") :]


def test_only_people_read_what_follows_the_last_choice(monkeypatch, capsys):
    terminal = Terminal(monkeypatch, ["", "2", "Ann", "", "Ben", "", "0"], limit=30)
    seen, _ = record_bots(monkeypatch)
    Reading(monkeypatch, capture_game(monkeypatch), mixed=False)
    with pytest.raises(Quit):
        app.run()
    output = capsys.readouterr().out
    assert seen == []
    assert {HANDOFF + "Ann", HANDOFF + "Ben"} == set(terminal.handoffs)
    assert "passes priority" in output
    first = output[output.index("You are Ann") :]
    assert first.index("Piles: ") < first.index("  > ") < first.index("b back")


def test_setup_asks_again_and_keeps_one_person(monkeypatch, capsys):
    answers = ["", "2", "Ann", "robot", " Scoring ", "Ben", "0"]
    terminal = Terminal(monkeypatch, answers, limit=1)
    with pytest.raises(Quit):
        app.run()
    output = capsys.readouterr().out
    assert "Please enter one of: human, combat, economy, pass, scoring." in output
    assert "Ben is human: a game needs at least one person." in output
    assert sum("Who plays" in ask for ask in terminal.asked) == 2
    assert terminal.views[0].viewer == "Ben"


def test_one_player_game_does_not_ask_who_plays(monkeypatch, capsys):
    terminal = Terminal(monkeypatch, ["", "1", "Ann", "0"], limit=1)
    with pytest.raises(Quit):
        app.run()
    assert not any("Who plays" in ask for ask in terminal.asked)
    assert "is human" not in capsys.readouterr().out


def test_each_bot_draws_from_its_own_repeatable_rng(monkeypatch):
    streams = []
    for _ in range(2):
        answers = ["", "3", "Ann", "", "", "scoring", "", "scoring", "5"]
        Terminal(monkeypatch, answers, limit=1)
        _, rngs = record_bots(monkeypatch)
        games = capture_game(monkeypatch)
        with pytest.raises(Quit):
            app.run()
        assert games[0].rng not in rngs
        streams.append([rng.seed for rng in rngs])
    assert streams[0] == streams[1]
    assert len({5, *streams[0]}) == 3


@pytest.mark.parametrize("seats", [("P1", "P2"), ("P3",)])
def test_run_rejects_bots_without_a_person_or_a_seat(seats):
    game = build_game(MIXED_EDITION_DEMO_3C, seed=0)
    bots = {PlayerId(seat): POLICIES["pass"](RNG(1)) for seat in seats}
    with pytest.raises(ValueError, match="leave one to a person"):
        app.run(game, bots=bots)


def test_a_bot_that_wins_before_any_prompt_is_told_to_the_person(monkeypatch, capsys):
    game = build_game(MIXED_EDITION_DEMO_3C, seed=0)
    monkeypatch.setattr(game, "game_over", True)
    game.log.append(GameWon(PlayerId("P1"), 4))
    app.run(game, bots={"P1": POLICIES["pass"](RNG(1))})
    output = capsys.readouterr().out
    assert "Turn 1 begins for P1" in output
    assert "Game over. P1 wins!" in output


def test_run_rejects_bots_without_a_game():
    with pytest.raises(ValueError, match="bots need a game"):
        app.run(bots={"P1": POLICIES["pass"](RNG(1))})
