"""Open the prototype scene: ``python -m foursouls.gui``."""

from __future__ import annotations

import argparse
import webbrowser
from collections.abc import Sequence

from foursouls.gui.session import Session
from foursouls.hosting import new_table
from foursouls.profiles import MIXED_EDITION_DEMO_3C
from foursouls.saves import Setup
from foursouls.text import text

# This game soon offers a loot card with a target, an attack and a decision.
SCENE_SEED = 9


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m foursouls.gui")
    parser.add_argument("--seed", type=int, default=SCENE_SEED)
    parser.add_argument(
        "--two-people", action="store_true", help="one page for each seat, no bot"
    )
    parser.add_argument("--no-browser", action="store_true", help="only show the links")
    args = parser.parse_args(argv)
    seats = ("Ann", "Bob")
    bots = {} if args.two_people else {"Bob": "scoring"}
    setup = Setup(MIXED_EDITION_DEMO_3C.profile_id, args.seed, seats, bots)
    session = Session(new_table(setup))
    _serve(session, open_browser=not args.no_browser)


def _serve(session: Session, *, open_browser: bool) -> None:
    from foursouls.gui.web import SceneServer

    with SceneServer(session) as server:
        for seat, link in server.links().items():
            print(text("program.link", player=seat, link=link), flush=True)
            if open_browser:
                webbrowser.open(link)
        print(text("program.note"), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print(text("program.closed"))


if __name__ == "__main__":
    main()
