"""The images of the cards in the page, from a folder of the player."""

import json
import re
import sys

import pytest
import yaml

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.characters import _REGISTRY as CHARACTERS
from foursouls.cards.loot import _LOOT_REGISTRY as LOOT
from foursouls.cards.loot import BOMB_BANG, BUTTER_BEAN, DIME, LOOT_COIN
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import FLY, GAPER
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.gui.__main__ import main
from foursouls.gui.images import BACKS, BLANK, ImagesError, find_images, printed_id
from foursouls.gui.session import Lobby, Session
from foursouls.model.refs import PlayerId
from foursouls.saves import Table
from tests.acceptance.test_gui_scene import (
    act,
    ask,
    begin,
    key_of,
    play_on,
    serving,
)
from tests.acceptance.test_viewer_cli import ref, setup
from tests.roll_support import reach_action

A = PlayerId("A")
PNG = b"\x89PNG\r\n\x1a\n" + b"fake"
SECRET = b"\x89PNG\r\n\x1a\n" + b"private"
REGISTRIES = (CHARACTERS, LOOT, MONSTERS, TREASURE_REGISTRY, BONUS_SOUL_REGISTRY)
CARDS = [card for registry in REGISTRIES for card in registry]


def folder_with(folder, *names, rows=()):
    """Write a fake image in a subfolder for each ID, and the manifest."""
    (folder / "cards").mkdir(parents=True)
    lines = ["id,tipo,percorso,nome_originale"]
    for name in names:
        # The name of the file says nothing: only the manifest matches it.
        (folder / "cards" / f"file-{name}.png").write_bytes(PNG + name.encode())
        lines.append(f"{name},x,cards/file-{name}.png,x")
    manifest = "\n".join([*lines, *rows])
    (folder / "manifest.csv").write_text(manifest, encoding="utf-8-sig")
    return folder


def everything(folder, *without):
    names = {printed_id(card) for card in CARDS} - {""} - set(without)
    return folder_with(folder, *sorted(names), *BACKS)


def images_in(screen):
    """Return each spot of a screen by its place, with its name and its image."""
    seats = [card for seat in screen["players"] for card in seat["cards"]]
    zones = ("hand", "monsters", "shop", "piles", "discards", "others", "stack")
    spots = [*seats, *(spot for zone in zones for spot in screen[zone])]
    return {spot["place"]: (spot["name"], spot["image"]) for spot in spots}


def screen_of(server, chair):
    key = key_of(server, chair)
    return json.loads(ask(server, "GET", "/scene", X_Seat_Key=key)[1])


def test_the_id_of_each_card_is_the_one_of_the_card_list(pytestconfig):
    path = pytestconfig.rootpath / "scripts/base-game-v2.yaml"
    designs = yaml.safe_load(path.read_text(encoding="utf-8"))["designs"]
    listed = {d["card"]: name for name, d in designs.items() if d and d.get("card")}
    assert {str(card): printed_id(card) for card in CARDS} == {
        str(card): listed.get(str(card), "") for card in CARDS
    }


def test_every_card_in_sight_of_a_whole_game_has_its_image(tmp_path):
    images = find_images(everything(tmp_path / "all"))
    faces = set()
    with serving(Lobby(seed=4), images=images) as server:
        _, body = begin(server, "Ann", "4", deck="base-game-v2-trial")
        screen = json.loads(body)
        for _ in range(2_000):
            for place, (name, image) in images_in(screen).items():
                pile = place.startswith(("pile:", "discard:", "stack:"))
                assert image != BLANK, (place, name)
                assert image or pile, (place, name)
                if place.startswith("pile:") and image:
                    assert image == f"image/back-{place.removeprefix('pile:')}"
                faces.add(image)
            if screen["outcome"]:
                break
            offer = next(
                (o for o in screen["offers"] if "ATTACK" in o["kind"]),
                screen["offers"][0],
            )
            answer, body = act(server, "You", screen["revision"], offer["number"])
            assert answer.status == 200
            screen = json.loads(body)
        assert screen["outcome"]
        for address in faces - {""}:
            answer, content = ask(server, "GET", f"/{address}")
            assert answer.status == 200
            assert answer.getheader("Content-Type") == "image/png"
            assert content == PNG + address.removeprefix("image/").encode()


def shown_game(top=LOOT_COIN, monster=FLY):
    game = setup(
        own=(ref("own", BOMB_BANG),),
        other=(ref("hidden", BUTTER_BEAN),),
        monsters=(ref("monster", monster),),
        loot=(ref("deck-0", top), ref("deck-1", DIME)),
    )
    reach_action(game)
    return Lobby(Session(Table(game, {})))


def test_a_card_without_an_image_stays_in_the_game_on_a_blank_card(tmp_path):
    folder = everything(tmp_path / "some", "b2-fly")
    images = find_images(folder)
    with serving(shown_game(), images=images) as server:
        shown = images_in(screen_of(server, A))
        assert shown["hand:0"] == ("Bomb!", "image/b2-bomb")
        assert shown["monster:0"] == ("Fly", BLANK)
        answer, content = ask(server, "GET", f"/{BLANK}")
        assert answer.status == 200 and b"<svg" in content
        assert answer.getheader("Content-Type") == "image/svg+xml"
    # A card of another edition has no ID here, so never an image.
    with serving(shown_game(monster=GAPER), images=images) as server:
        assert images_in(screen_of(server, A))["monster:0"] == ("Gaper", BLANK)
    assert "Fly" in images.missing() and "Gaper" in images.missing()
    assert "Bomb!" not in images.missing()


def test_a_hidden_card_shows_only_the_back_of_its_deck(tmp_path):
    images = find_images(everything(tmp_path / "all"))
    screens = []
    for top in (LOOT_COIN, BUTTER_BEAN):
        with serving(shown_game(top), images=images) as server:
            screens.append(screen_of(server, A))
    assert screens[0] == screens[1]
    assert images_in(screens[0])["pile:loot"][1] == "image/back-loot"
    assert "butter_bean" not in json.dumps(screens[0])


def test_the_discard_shows_the_card_on_top_and_an_empty_one_no_image(tmp_path):
    images = find_images(everything(tmp_path / "all"))
    lobby = shown_game()
    game = lobby._session._table.game
    with serving(lobby, images=images) as server:
        assert images_in(screen_of(server, A))["discard:loot"][1] == ""
        game.zones.loot_discard.add(ref("old", DIME))
        game.zones.loot_discard.add(ref("new", BUTTER_BEAN))
        shown = images_in(screen_of(server, A))
        assert shown["discard:loot"][1] == "image/b2-butter_bean"


def test_without_a_folder_no_card_has_an_image():
    with serving(shown_game()) as server:
        assert {image for _, image in images_in(screen_of(server, A)).values()} == {""}
        assert ask(server, "GET", "/image/b2-fly")[0].status == 404


def test_the_images_do_not_change_the_game(tmp_path):
    images = find_images(everything(tmp_path / "some", "b2-fly", "b2-two_cents"))
    ends = []
    for found in (None, images):
        with serving(Lobby(seed=4), images=found) as server:
            assert begin(server, "Ann", "4")[0].status == 200
            play_on(server)
            ends.append(server.lobby.screen("You"))
    assert ends[0] == ends[1] and ends[0]["outcome"]


def test_the_server_gives_only_the_matched_images(tmp_path):
    (tmp_path / "secret.png").write_bytes(SECRET)
    folder = folder_with(
        tmp_path / "images", "b2-fly", rows=["holiday,x,cards/holiday.png,x"]
    )
    (folder / "cards/holiday.png").write_bytes(SECRET)
    (folder / "cards/b2-dip.png").write_bytes(SECRET)  # not in the manifest
    with serving(shown_game(), images=find_images(folder)) as server:
        assert ask(server, "GET", "/image/b2-fly")[0].status == 200
        for path in (
            *("/image/holiday", "/image/b2-dip", "/image/b2-dip.png", "/image/"),
            *("/image/manifest.csv", "/image/cards/holiday.png", "/manifest.csv"),
            *("/image/../secret.png", "/image/..%2Fsecret.png", "/image/b2-fly/.."),
            *("/image/..\\secret.png", "/image/b2-fly?x", "/image/%62%32-dip"),
        ):
            answer, content = ask(server, "GET", path)
            assert answer.status == 404 and b"private" not in content
        elsewhere = ask(server, "GET", "/image/b2-fly", Sec_Fetch_Site="cross-site")
        assert elsewhere[0].status == 403
        (folder / "cards/file-b2-fly.png").unlink()
        assert ask(server, "GET", "/image/b2-fly")[0].status == 404


def refused(folder):
    with pytest.raises(ImagesError) as error:
        find_images(folder)
    return str(error.value)


def test_a_path_outside_the_folder_is_refused(tmp_path):
    secret = tmp_path / "secret.png"
    secret.write_bytes(SECRET)
    for number, path in enumerate(("../secret.png", "cards/../../secret.png", secret)):
        rows = [f"b2-fly,x,{path},x"]
        folder = folder_with(tmp_path / str(number), rows=rows)
        assert refused(folder) == "the image of b2-fly is outside the folder"


def test_a_link_to_a_file_outside_the_folder_is_refused(tmp_path):
    (tmp_path / "secret.png").write_bytes(SECRET)
    folder = folder_with(tmp_path / "images", rows=["b2-fly,x,cards/link.png,x"])
    try:
        (folder / "cards/link.png").symlink_to(tmp_path / "secret.png")
    except OSError:
        pytest.skip("this system does not let the test make a link")
    assert "outside the folder" in refused(folder)


def test_a_folder_that_cannot_be_used_says_why(tmp_path, capsys):
    assert "there is no folder" in refused(tmp_path / "nowhere")
    (tmp_path / "empty").mkdir()
    assert "has no manifest.csv" in refused(tmp_path / "empty")
    twice = ["b2-fly,x,cards/file-b2-fly.png,x"]
    assert "two images" in refused(folder_with(tmp_path / "a", "b2-fly", rows=twice))
    short = folder_with(tmp_path / "b", "b2-dip", rows=["b2-fly,x,,x"])
    assert "needs an id and a percorso" in refused(short)
    text = folder_with(tmp_path / "c", rows=["b2-fly,x,manifest.csv,x"])
    assert "not a PNG, JPEG or WebP" in refused(text)
    (tmp_path / "d").mkdir()
    (tmp_path / "d/manifest.csv").write_bytes(b"id,percorso\n\xff\xfe\n")
    assert "cannot be read" in refused(tmp_path / "d")
    with pytest.raises(SystemExit) as stop:
        main(["--images", str(tmp_path / "empty")])
    assert stop.value.code == 2 and "manifest.csv" in capsys.readouterr().err


def test_the_program_names_the_cards_without_an_image(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("foursouls.gui.__main__._serve", lambda *_a, **_k: None)
    main(["--images", str(everything(tmp_path / "some", "b2-monstro"))])
    said = capsys.readouterr().out
    assert re.fullmatch(
        r"Without an image, so drawn on a blank card: .*Monstro.*\n", said
    )
    assert "Mama Mega" in said and "Isaac" not in said


FONT = b"\x00\x01\x00\x00" + b"a fake font"


def with_font(folder, content=FONT):
    folder_with(folder, "b2-fly")
    (folder / "font").mkdir()
    (folder / "font/numbers.ttf").write_bytes(content)
    return folder


def test_the_font_of_the_folder_is_the_only_one_served(tmp_path):
    folder = with_font(tmp_path / "images")
    (folder / "font/other.ttf").write_bytes(FONT + b"private")
    with serving(shown_game(), images=find_images(folder)) as server:
        answer, content = ask(server, "GET", "/font/numbers.ttf")
        assert (answer.status, content) == (200, FONT)
        assert answer.getheader("Content-Type") == "font/ttf"
        assert "font-src 'self';" in answer.getheader("Content-Security-Policy")
        assert b'url("font/numbers.ttf")' in ask(server, "GET", "/font.css")[1]
        for path in (
            *("/font/other.ttf", "/font/", "/font", "/font/numbers.ttf?x"),
            *("/font/../manifest.csv", "/font/numbers.ttf/..", "/numbers.ttf"),
        ):
            answer, content = ask(server, "GET", path)
            assert answer.status == 404 and b"private" not in content
        elsewhere = ask(server, "GET", "/font/numbers.ttf", Sec_Fetch_Site="cross-site")
        assert elsewhere[0].status == 403
        (folder / "font/numbers.ttf").unlink()
        assert ask(server, "GET", "/font/numbers.ttf")[0].status == 404


def test_without_a_font_the_page_asks_for_none(tmp_path):
    for images in (None, find_images(folder_with(tmp_path / "images", "b2-fly"))):
        with serving(shown_game(), images=images) as server:
            answer, style = ask(server, "GET", "/font.css")
            assert (answer.status, style) == (200, b"")
            assert answer.getheader("Content-Type").startswith("text/css")
            assert ask(server, "GET", "/font/numbers.ttf")[0].status == 404
            assert b'href="font.css"' in ask(server, "GET", "/")[1]


def test_a_font_that_cannot_be_used_is_refused(tmp_path):
    assert "not a TrueType" in refused(with_font(tmp_path / "text", b"hello"))
    folder = folder_with(tmp_path / "images", "b2-fly")
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret/numbers.ttf").write_bytes(FONT)
    try:
        (folder / "font").symlink_to(tmp_path / "secret", target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        import _winapi  # a junction needs no permission

        _winapi.CreateJunction(str(tmp_path / "secret"), str(folder / "font"))
    assert refused(folder) == "font/numbers.ttf is outside the folder"
