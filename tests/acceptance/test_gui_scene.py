"""R27.1: the graphical scene, its session and its local server."""

import json
import re
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPConnection
from threading import Thread

import pytest

from agents.combat_bot import choose_command
from agents.scoring_bot import scoring_policy
from foursouls.cards.loot import BOMB_BANG, DIME, LOOT_COIN
from foursouls.cards.monsters import FLY, THE_DUKE_OF_FLIES
from foursouls.cards.names import pretty_name
from foursouls.cli import app
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.rng import RNG
from foursouls.gui import session as session_module
from foursouls.gui import web
from foursouls.gui.__main__ import main
from foursouls.gui.scene import draw
from foursouls.gui.session import Lobby, Session
from foursouls.hosting import new_table
from foursouls.model.commands import PassPriority
from foursouls.model.refs import PlayerId
from foursouls.saves import Setup, Table
from tests.acceptance.test_combat_preview import setup as combat_setup
from tests.acceptance.test_r21_interaction_pack import activate
from tests.acceptance.test_r21_interaction_pack import setup as item_setup
from tests.acceptance.test_viewer_cli import ref, setup, snapshot
from tests.roll_support import reach_action

ANN, BOB = PlayerId("Ann"), PlayerId("Bob")
A, B = PlayerId("A"), PlayerId("B")


def table(seed=9, bots=None):
    bots = {"Bob": "scoring"} if bots is None else bots
    return new_table(Setup("mixed-edition-demo-3c", seed, ("Ann", "Bob"), bots))


def pick(session, seat, kind, target=""):
    scene = session.scene(seat)
    offer = next(o for o in scene.offers if o.kind == kind and target in o.text)
    return session.submit(seat, scene.revision, offer.number)


def test_scene_plays_the_four_actions_against_a_bot():
    played = table()
    session = Session(played)
    assert session.people == (ANN,)
    assert pick(session, ANN, "PASS")
    scene = session.scene(ANN)
    assert not any(o.kind == "END_TURN" for o in scene.offers)
    assert pick(session, ANN, "ACTIVATE_CHARACTER_ABILITY")
    bomb = [o for o in session.scene(ANN).offers if "Bomb!" in o.text]
    assert {o.at for o in bomb} == {"hand:0"}
    assert {o.to for o in bomb} == {"player:0", "player:1", "monster:0", "monster:1"}
    assert pick(session, ANN, "PLAY_LOOT", "→ Ann")
    assert "HP 1/2" in session.scene(ANN).players[0].stats
    assert pick(session, ANN, "DECLARE_ATTACK")
    assert pick(session, ANN, "PLAY_LOOT", "2 Cents!")
    attack = next(o for o in session.scene(ANN).offers if o.kind == "ATTACK_MONSTER")
    assert attack.at == "monster:0"
    assert pick(session, ANN, "ATTACK_MONSTER")
    scene = session.scene(ANN)
    assert [entry.name for entry in scene.stack] == ["Ann's attack roll"]
    (die,) = scene.dice
    assert (die.kind, die.die) == ("die", (1,))
    assert die.text.startswith("Ann's roll is 1: would miss. Ann would take 2 damage.")
    assert pick(session, ANN, "PASS")
    scene = session.scene(ANN)
    assert scene.question == (
        "Death penalty: choose a loot card to discard. Choose 1 of 2."
    )
    assert {o.at for o in scene.offers} == {"hand:0", "hand:1"}
    assert pick(session, ANN, "CHOOSE_TARGET")
    assert any(move["actor"] == BOB for move in played.moves)


@pytest.mark.parametrize("bots", [{"Bob": "scoring"}, {}], ids=["bot", "two-people"])
def test_a_whole_game_ends_with_a_winner_and_offers_nothing_more(bots):
    played = table(3, bots)
    session, game = Session(played), played.game
    players = {seat: scoring_policy(RNG(1)) for seat in session.people}
    for _ in range(2_000):
        if game.game_over:
            break
        seat = game.acting_seat
        view = game.observe(seat)
        chosen = players[seat](view)
        number = [action.command for action in view.actions].index(chosen)
        assert session.submit(seat, session.scene(seat).revision, number)
    for seat in session.people:
        scene = session.scene(seat)
        assert scene.outcome in ("Game over. Ann wins!", "Game over. Bob wins!")
        assert not scene.your_turn and not scene.offers
        assert not session.submit(seat, scene.revision, 0)


def test_every_offer_is_drawn_once_and_points_at_a_drawn_place():
    session = Session(table())
    for _ in range(60):
        scene = session.scene(ANN)
        if scene.outcome:
            break
        spots = [
            *scene.hand,
            *scene.monsters,
            *scene.shop,
            *scene.piles,
            *scene.discards,
            *scene.stack,
            *(card for player in scene.players for card in player.cards),
        ]
        places = {s.place for s in spots} | {p.place for p in scene.players} | {""}
        numbers = [o.number for o in scene.offers]
        assert numbers == sorted(set(numbers))
        assert all({o.at, o.to} <= places for o in scene.offers)
        assert all(o.text for o in scene.offers) and all(s.name for s in spots)
        assert session.submit(ANN, scene.revision, numbers[-1])
    assert scene.revision > 20


def test_exhausted_cards_and_souls_stand_out():
    game, seen = table(bots={}).game, set()
    for _ in range(2_000):
        if game.game_over:
            break
        seat = game.acting_seat
        view = game.observe(seat)
        for player, drawn in zip(view.players, draw(view, 1).players, strict=True):
            character = (player.character,) if player.character else ()
            assert (drawn.souls, drawn.goal) == (player.soul_total, 4)
            assert drawn.has_character == bool(character)
            cards = (*character, *player.items, *player.souls, *player.curses)
            for card, spot in zip(cards, drawn.cards, strict=True):
                look = "exhausted" if card.charged is False else ""
                look = "soul" if card in player.souls else look
                assert (spot.name, spot.look) == (card.name, look)
                assert not look or look in spot.note  # never by colour alone
                seen.add(look)
        game.step(choose_command(view), actor=seat)
    assert game.game_over
    assert seen == {"", "exhausted", "soul"}


def test_the_details_of_a_monster_say_each_thing_once_and_keep_its_shields(
    monkeypatch,
):
    game = combat_setup(monkeypatch, [6], monster=THE_DUKE_OF_FLIES)
    game.zones.monster_slots.get(0).prevent_damage_instances = 1
    (duke,) = draw(game.observe(game.acting_seat), 1).monsters
    assert duke.note == "HP 4/4, attack 1, evasion 3"
    numbers = [(number.kind, number.value) for number in duke.numbers]
    assert numbers == [("hp", "4/4"), ("dice", "3+"), ("attack", "1")]
    assert duke.details.splitlines() == [
        "The Duke Of Flies",
        "Whole damage shields: 1",
        "Base HP 4, ATK 1, evasion 3",
        "Reward preview: 0¢, 2 loot, 0 treasure, 1 soul",
        "Each time this would take damage, the active player rolls a die. "
        "On a 1, that damage is prevented.",
    ]


def test_rejected_actions_change_nothing():
    played = table(bots={})
    session = Session(played)
    old = session.scene(ANN)
    assert session.submit(ANN, old.revision, 0)
    now, before = session.scene(BOB), snapshot(played.game)  # Bob acts now
    moves = len(played.moves)
    for seat, revision, number in (
        (ANN, old.revision, 0),
        (BOB, old.revision, 0),
        (BOB, now.revision + 1, 0),
        (BOB, now.revision, len(now.offers)),
        (BOB, now.revision, -1),
        (BOB, now.revision, True),
        (BOB, now.revision, "0"),
        (BOB, None, 0),
        (ANN, now.revision, 0),
        (PlayerId("Eve"), now.revision, 0),
    ):
        assert not session.submit(seat, revision, number)
    assert snapshot(played.game) == before and len(played.moves) == moves
    assert session.scene(BOB) == now


def test_states_that_differ_only_in_secrets_draw_the_same_scene():
    deck = tuple(ref(f"deck-{n}", card) for n, card in enumerate((LOOT_COIN, DIME) * 2))
    scenes = []
    for hidden in (BOMB_BANG, DIME):
        game = setup(
            own=(ref("own", BOMB_BANG),),
            other=(ref("hidden", hidden),),
            monsters=(ref("fly", FLY),),
            loot=deck,
        )
        reach_action(game)
        if hidden == DIME:
            assert game.zones is not None
            order = game.zones.loot_deck.cards
            assert order != order[::-1]
            order.reverse()
        scenes.append(Session(Table(game, {})).scene(A).as_dict())
        assert draw(game.observe(B), 1).hand[0].name == pretty_name(hidden)
    assert scenes[0] == scenes[1]
    assert "deck-" not in str(scenes) and "hidden" not in str(scenes)


def test_each_person_reads_everything_since_their_own_last_choice():
    played = table(bots={})
    session, game = Session(played), played.game
    players = {seat: scoring_policy(RNG(1)) for seat in session.people}
    read, longest = {ANN: (), BOB: ()}, 0
    for _ in range(80):
        seat = game.acting_seat
        view = game.observe(seat)
        number = [a.command for a in view.actions].index(players[seat](view))
        assert session.submit(seat, session.scene(seat).revision, number)
        read[seat] = ()
        for reader, before in read.items():
            happened = session.scene(reader).happened
            assert happened[: len(before)] == before
            read[reader] = happened
            longest = max(longest, len(happened))
    assert longest > 20


def test_votes_in_progress_are_drawn_for_the_next_voter():
    game, _players, source = item_setup("REMOTE_DETONATOR", controller=B, shop=True)
    game.step(PassPriority(), actor=A)
    activate(game, source, "vote")
    vote = game.observe(B).actions[0].command
    events = game.step(vote, actor=B).events
    scene = draw(game.observe(game.acting_seat, events=events), 1)
    assert [note for note in scene.notes if note.startswith("B votes for ")]
    assert any("votes for" in line.text for line in scene.happened)


@contextmanager
def serving(lobby, *, images=None) -> Iterator[web.SceneServer]:
    with web.SceneServer(lobby, images=images) as running:
        thread = Thread(target=running.serve_forever, args=(0.01,))
        thread.start()
        yield running
        running.shutdown()
        thread.join()


@pytest.fixture
def server() -> Iterator[web.SceneServer]:
    with serving(Lobby(Session(table(bots={})))) as running:
        yield running


def key_of(server, seat):
    return next(key for key, owner in server.keys.items() if owner == seat)


def ask(server, method, path, *, body=None, **headers):
    link = HTTPConnection(*server.server_address, timeout=10)
    link.request(
        method, path, body, {k.replace("_", "-"): v for k, v in headers.items()}
    )
    answer = link.getresponse()
    content = answer.read()
    link.close()
    return answer, content


def act(server, seat, revision, number, **headers):
    body = json.dumps({"revision": revision, "number": number})
    headers = {"Origin": server.origin, "X_Seat_Key": key_of(server, seat), **headers}
    return ask(server, "POST", "/act", body=body, **headers)


def test_server_listens_on_loopback_and_binds_each_link_to_a_seat(server):
    assert server.server_address[0] == "127.0.0.1"
    links = server.links()
    assert set(links) == {ANN, BOB} and links[ANN] != links[BOB]
    for seat in (ANN, BOB):
        answer, body = ask(server, "GET", "/scene", X_Seat_Key=key_of(server, seat))
        scene = json.loads(body)
        assert answer.status == 200 and scene["you"] == seat
        assert bool(scene["offers"]) == (seat == ANN)
    assert ask(server, "GET", "/scene")[0].status == 403
    assert ask(server, "GET", "/scene", X_Seat_Key="wrong")[0].status == 403
    assert act(server, BOB, 1, 0)[0].status == 409  # Bob cannot act for Ann


def test_server_refuses_other_origins_and_names(server):
    own = f"127.0.0.1:{server.server_port}"
    for headers in (
        {"Origin": "http://example.com"},
        {"Origin": "null"},
        {"Origin": f"http://localhost:{server.server_port}"},
        {"Host": "example.com"},
        {"Sec_Fetch_Site": "cross-site"},
        {"Sec_Fetch_Site": "same-site"},
    ):
        assert act(server, ANN, 1, 0, **headers)[0].status == 403
        assert ask(server, "GET", "/", **headers)[0].status == 403
    key = key_of(server, ANN)
    body = json.dumps({"revision": 1, "number": 0})
    unnamed = ask(server, "POST", "/act", body=body, X_Seat_Key=key, Host=own)
    assert unnamed[0].status == 403  # a browser always names the origin of a POST
    answer, _ = ask(server, "OPTIONS", "/act", Origin="http://example.com")
    assert answer.status == 501
    assert answer.getheader("Access-Control-Allow-Origin") is None
    assert server.lobby.screen(ANN)["revision"] == 1


def test_server_plays_an_offer_once_and_refreshes_an_old_view(server):
    answer, body = act(server, ANN, 1, 0)
    assert answer.status == 200 and json.loads(body)["revision"] == 2
    answer, body = act(server, ANN, 1, 0)
    assert answer.status == 409 and json.loads(body)["revision"] == 2
    key = {"X_Seat_Key": key_of(server, ANN), "Origin": server.origin}
    for wrong in ("[]", "{", "\xff"):
        assert ask(server, "POST", "/act", body=wrong, **key)[0].status == 400
    assert ask(server, "POST", "/act", body="{}", **key)[0].status == 409
    assert ask(server, "POST", "/act", body=" " * 301, **key)[0].status == 413
    assert ask(server, "GET", "/../session.py")[0].status == 404


def test_page_runs_only_its_own_files_and_names_every_control(server):
    answer, body = ask(server, "GET", "/")
    policy = answer.getheader("Content-Security-Policy")
    assert "default-src 'none'" in policy and "unsafe" not in policy
    assert b"http" not in body  # nothing is loaded from another site
    script = ask(server, "GET", "/scene.js")[1].decode()
    assert "innerHTML" not in script and "aria-label" in script


def begin(server, name="", seed="", **choices):
    """Ask for a new game, as the start of the page does."""
    wish = {"name": name, "seed": seed, **choices}
    body = json.dumps(wish, ensure_ascii=False).encode()
    (key,) = server.keys
    return ask(
        server, "POST", "/start", body=body, X_Seat_Key=key, Origin=server.origin
    )


def play_on(server, commands=2_000, player=choose_command):
    """Play the person's seat and return the last screen, as the page gets it."""
    lobby, (key,) = server.lobby, server.keys
    game = lobby._session._table.game
    for _ in range(commands):
        if game.game_over:
            break
        view = game.observe(game.acting_seat)
        number = [action.command for action in view.actions].index(player(view))
        assert lobby.submit("You", lobby.screen("You")["revision"], number)
    return json.loads(ask(server, "GET", "/scene", X_Seat_Key=key)[1])


@pytest.mark.parametrize(
    ("seed", "choices", "deck", "character"),
    [
        (3, {}, "", []),
        (12, {"deck": "mixed-edition-demo-3c", "character": ""}, "1", []),
        (5, {"deck": "base-game-v2-trial", "character": "LILITH"}, "2", ["4"]),
        (8, {"deck": "base-game-v2-trial", "character": "EVE"}, "2", ["5"]),
    ],
    ids=["default", "demo", "trial", "eve"],
)
def test_a_game_of_the_page_is_the_same_game_in_the_cli(
    seed, choices, deck, character, monkeypatch, tmp_path
):
    chosen = []

    def choose(view, *, debug=False):
        command = player(view)
        return next(a for a in view.actions if a.command == command)

    with serving(Lobby()) as server:
        assert begin(server, " Zoe ", f" {seed} ", **choices)[0].status == 200
        last = play_on(server, player=scoring_policy(RNG(1)))
        page = server.lobby._session._table
    assert re.fullmatch(r"Game over\. (Zoe|Bob) wins!", last["outcome"])
    assert f"Its seed was {seed}." in last["ending"]["note"]
    assert not last["offers"]

    player = scoring_policy(RNG(1))
    answers = iter([deck, "2", "Zoe", "", *character, "Bob", "scoring", str(seed)])
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))
    monkeypatch.setattr(app, "prompt_action", choose)
    monkeypatch.setattr(
        app, "new_table", lambda s: chosen.append(new_table(s)) or chosen[0]
    )
    app.main([])
    (terminal,) = chosen
    assert terminal.setup == page.setup
    assert terminal.moves == page.moves
    assert _digest(_summary(terminal.game)) == _digest(_summary(page.game))


def test_the_page_starts_one_game_at_a_time():
    with serving(Lobby(seed=3)) as server:
        (key,) = server.keys
        first = json.loads(ask(server, "GET", "/scene", X_Seat_Key=key)[1])
        assert first["revision"] == 0 and first["start"]["seed"] == "3"
        demo, trial = first["start"]["decks"]
        assert (demo["id"], demo["characters"]) == ("mixed-edition-demo-3c", [])
        assert trial["name"].startswith(
            "Base Game V2 trial deck, partial: 121 of the 287"
        )
        names = [character["name"] for character in trial["characters"]]
        assert names == ["Isaac", "Maggy", "Judas", "Lilith", "Eve"]
        act_early = json.dumps({"revision": 0, "number": 0})
        headers = {"X_Seat_Key": key, "Origin": server.origin}
        assert ask(server, "POST", "/act", body=act_early, **headers)[0].status == 409

        answer, body = begin(server, "", "3")
        scene = json.loads(body)
        assert answer.status == 200 and scene["you"] == "Ann" and scene["revision"] == 1
        table_before = server.lobby._session._table
        answer, body = begin(server, "Eve", "4")
        assert answer.status == 409 and json.loads(body)["you"] == "Ann"
        assert server.lobby._session._table is table_before

        ended = play_on(server)
        # A page that was reloaded during the game needs the decks for a new one.
        assert ended["ending"]["decks"] == first["start"]["decks"]
        # Without a choice the person gets the first character of the deck.
        answer, body = begin(server, "Eve", "4", deck=trial["id"])
        again = json.loads(body)
        cards = next(p["cards"] for p in again["players"] if p["you"])
        assert [card["name"] for card in cards] == ["Isaac", "The D6"]
        assert answer.status == 200 and again["you"] == "Eve" and not again["ending"]
        # An old page of the first game cannot act in the second one.
        assert again["revision"] == ended["revision"] + 1


def test_the_seed_stays_secret_until_the_end(monkeypatch):
    monkeypatch.setattr(session_module.secrets, "randbelow", lambda _limit: 987_654)
    with serving(Lobby()) as server:
        answer, body = begin(server)
        assert answer.status == 200 and b"987654" not in body
        for _ in range(40):
            screen = play_on(server, 1)
            assert screen["ending"] is None and "987654" not in json.dumps(screen)
        assert "Its seed was 987654." in play_on(server)["ending"]["note"]


def test_only_usable_names_and_seeds_start_a_game():
    with serving(Lobby()) as server:
        for name, seed in (
            ("x" * 21, ""),
            ("a\nb", ""),
            ("a\u200db", ""),
            ("", "three"),
            ("", "1.5"),
            ("", "\u00b2"),
            ("", "1" * 16),
            (None, ""),
            ("", 3),
        ):
            assert begin(server, name, seed)[0].status == 400
        for choices in (
            {"deck": "mixed-edition-demo"},  # registered, but not offered
            {"deck": "base-game-v2-trial", "character": "CAIN"},
            {"deck": "base-game-v2-trial", "character": ["ISAAC"]},
            {"character": "ISAAC"},  # the demo deals its characters by seat
            {"deck": None},
            {"deck": ["base-game-v2-trial"]},
        ):
            assert begin(server, **choices)[0].status == 400
        assert server.lobby.screen("You")["revision"] == 0
        # The longest values that the page can send.
        choices = {"deck": "base-game-v2-trial", "character": "MAGDALENE"}
        answer, body = begin(server, "\U0001f600" * 20, "-999999999999999", **choices)
        screen = json.loads(body)
        assert answer.status == 200 and screen["you"] == "\U0001f600" * 20
        assert {card["name"] for card in screen["players"][0]["cards"]} == {
            "Maggy",
            "Yum Heart",
        }


@pytest.mark.parametrize("path", ["/start", "/act"])
def test_a_fault_inside_the_game_is_shown_in_the_terminal(path, monkeypatch, capsys):
    def broken(*_args, **_options):
        raise ValueError("engine invariant broken")

    with serving(Lobby()) as server:
        (key,) = server.keys
        if path == "/start":
            monkeypatch.setattr(session_module, "new_table", broken)
        else:
            begin(server, seed="3")
            monkeypatch.setattr(Table, "play", broken)
        wish = {"name": "", "seed": "", "revision": 1, "number": 0}
        headers = {"X_Seat_Key": key, "Origin": server.origin}
        with pytest.raises(ConnectionError):  # not an answer that blames the person
            ask(server, "POST", path, body=json.dumps(wish), **headers)
    assert "engine invariant broken" in capsys.readouterr().err


def test_the_bot_never_has_the_name_of_the_person():
    lobby = Lobby()
    assert lobby.start("bob", "3")
    assert [p["name"] for p in lobby.screen("You")["players"]] == ["bob", "Ann"]


def test_two_people_cannot_start_another_game(server):
    body = json.dumps({"name": "", "seed": ""})
    headers = {"X_Seat_Key": key_of(server, ANN), "Origin": server.origin}
    assert ask(server, "POST", "/start", body=body, **headers)[0].status == 409
    assert (
        ask(server, "POST", "/start", body=body, Origin=server.origin)[0].status == 403
    )


def test_program_shows_a_link_for_each_person_and_stops(monkeypatch, capsys):
    def stop(_server):
        raise KeyboardInterrupt

    opened = []
    monkeypatch.setattr(web.SceneServer, "serve_forever", stop)
    monkeypatch.setattr("webbrowser.open", opened.append)
    with pytest.raises(SystemExit):
        main(["--seed", "1" * 16])
    capsys.readouterr()
    main([])
    (link,) = opened
    shown = capsys.readouterr().out
    assert f"You: {link}" in shown and "Bob:" not in shown
    assert "The game was closed." in shown
    main(["--two-people", "--no-browser", "--seed", "3"])
    shown = capsys.readouterr().out
    assert "Ann: http://127.0.0.1:" in shown and "Bob: http://127.0.0.1:" in shown
    assert len(opened) == 1


def test_cli_and_web_client_start_without_graphical_dependencies():
    code = (
        "import sys; sys.modules['PySide6'] = sys.modules['pygame'] = None\n"
        "import foursouls.cli.app, foursouls.gui.__main__, foursouls.gui.web\n"
        "foursouls.cli.app.main(['--help'])"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0 and "python -m foursouls.cli" in done.stdout
