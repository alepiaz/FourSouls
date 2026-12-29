"""Play a game in the browser: ``python -m foursouls.gui``."""

from __future__ import annotations

import argparse
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from foursouls.gui.images import CardImages, ImagesError, find_images
from foursouls.gui.session import SEED, Lobby, Session
from foursouls.hosting import new_table
from foursouls.profiles import MIXED_EDITION_DEMO_3C
from foursouls.saves import Setup
from foursouls.text import text

# With two people nobody is asked for a seed. This game soon offers a loot card with
# a target, an attack and a decision.
SCENE_SEED = 9


def _seed(value: str) -> int:
    """Accept the same seeds as the start of the page."""
    if not SEED.fullmatch(value):
        raise argparse.ArgumentTypeError("use a whole number of at most 15 digits")
    return int(value)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m foursouls.gui")
    parser.add_argument("--seed", type=_seed, help="the seed of the first game")
    parser.add_argument(
        "--two-people", action="store_true", help="one page for each seat, no bot"
    )
    parser.add_argument("--no-browser", action="store_true", help="only show the links")
    parser.add_argument(
        "--images", type=Path, metavar="FOLDER", help="a folder with the card images"
    )
    args = parser.parse_args(argv)
    images = CardImages()
    if args.images is not None:
        try:
            images = find_images(args.images)
        except ImagesError as error:
            parser.error(str(error))
        if missing := images.missing():
            print(text("program.no_image", cards=", ".join(missing)), flush=True)
    lobby = Lobby(seed=args.seed)
    if args.two_people:
        seed = SCENE_SEED if args.seed is None else args.seed
        setup = Setup(MIXED_EDITION_DEMO_3C.profile_id, seed, ("Ann", "Bob"))
        lobby = Lobby(Session(new_table(setup)))
    _serve(lobby, images, open_browser=not args.no_browser)


def _serve(lobby: Lobby, images: CardImages, *, open_browser: bool) -> None:
    from foursouls.gui.web import SceneServer

    with SceneServer(lobby, images=images) as server:
        for player, link in server.links().items():
            print(text("program.link", player=player, link=link), flush=True)
            if open_browser:
                webbrowser.open(link)
        print(text("program.note"), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print(text("program.closed"))


if __name__ == "__main__":
    main()
