"""R27.1: the graphical scene, its session and its local server."""

import json
import subprocess
import sys
from collections.abc import Iterator
from http.client import HTTPConnection
from threading import Thread

import pytest

from agents.scoring_bot import scoring_policy
from foursouls.cards.loot import BOMB_BANG, DIME, LOOT_COIN
from foursouls.cards.monsters import FLY
from foursouls.cards.names import pretty_name
from foursouls.engine.rng import RNG
from foursouls.gui import web
from foursouls.gui.__main__ import main
from foursouls.gui.scene import draw
from foursouls.gui.session import Session
from foursouls.hosting import new_table
from foursouls.model.commands import PassPriority
from foursouls.model.refs import PlayerId
from foursouls.saves import Setup, Table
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
    assert [entry.name for entry in scene.stack] == ["Ann: attack roll"]
    assert scene.notes[0] == "Ann's attack roll: 1"
    assert pick(session, ANN, "PASS")
    scene = session.scene(ANN)
    assert scene.question == "Death penalty: choose a loot card to discard"
    assert scene.limit == "Choose 1 of 2. You cannot decline."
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
            *scene.stack,
            *(card for player in scene.players for card in player.cards),
        ]
        places = {s.place for s in spots} | {p.place for p in scene.players} | {""}
        assert [o.number for o in scene.offers] == list(range(len(scene.offers)))
        assert all({o.at, o.to} <= places for o in scene.offers)
        assert all(o.text for o in scene.offers) and all(s.name for s in spots)
        assert session.submit(ANN, scene.revision, len(scene.offers) - 1)
    assert scene.revision > 20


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
    assert not any("votes for" in line for line in scene.happened)


@pytest.fixture
def server() -> Iterator[web.SceneServer]:
    with web.SceneServer(Session(table(bots={}))) as running:
        thread = Thread(target=running.serve_forever, args=(0.01,))
        thread.start()
        yield running
        running.shutdown()
        thread.join()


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
    assert server.session.scene(ANN).revision == 1


def test_server_plays_an_offer_once_and_refreshes_an_old_view(server):
    answer, body = act(server, ANN, 1, 0)
    assert answer.status == 200 and json.loads(body)["revision"] == 2
    answer, body = act(server, ANN, 1, 0)
    assert answer.status == 409 and json.loads(body)["revision"] == 2
    key = {"X_Seat_Key": key_of(server, ANN), "Origin": server.origin}
    for wrong in ("[]", "{", "\xff"):
        assert ask(server, "POST", "/act", body=wrong, **key)[0].status == 400
    assert ask(server, "POST", "/act", body="{}", **key)[0].status == 409
    assert ask(server, "POST", "/act", body=" " * 201, **key)[0].status == 413
    assert ask(server, "GET", "/../session.py")[0].status == 404


def test_page_runs_only_its_own_files_and_names_every_control(server):
    answer, body = ask(server, "GET", "/")
    policy = answer.getheader("Content-Security-Policy")
    assert "default-src 'none'" in policy and "unsafe" not in policy
    assert b"http" not in body  # nothing is loaded from another site
    script = ask(server, "GET", "/scene.js")[1].decode()
    assert "innerHTML" not in script and "aria-label" in script


def test_program_shows_a_link_for_each_person_and_stops(monkeypatch, capsys):
    def stop(_server):
        raise KeyboardInterrupt

    opened = []
    monkeypatch.setattr(web.SceneServer, "serve_forever", stop)
    monkeypatch.setattr("webbrowser.open", opened.append)
    main([])
    (link,) = opened
    shown = capsys.readouterr().out
    assert f"Ann: {link}" in shown and "Bob:" not in shown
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
