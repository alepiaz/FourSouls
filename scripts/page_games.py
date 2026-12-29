"""Play whole games in the page with a real browser, by keyboard only.

It starts ``python -m foursouls.gui``, fills the start of the page and plays against
the bot until a player wins. It compares every request of the page with the choice
that it made, and what the page shows with what the server sent.
CODE_QUALITY.md says how to run it and how to read a failure.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import os
import random
import re
import subprocess  # nosec B404
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from foursouls.gui.images import BACKS, printed_id
from foursouls.profiles import PLAYABLE, get_profile
from foursouls.text import catalog

ROOT = Path(__file__).resolve().parents[1]
GAMES = 40  # half with each deck, in several minutes
NAME = "Robin"  # not the name of a player who gives none
MOST_STEPS = 2000  # a game that goes on for longer is stuck
WAIT_MS = 30_000  # a guard: every wait ends when the page is ready
STUCK_S = 90  # no key or check for this long: the page does not answer at all
FIXED = {"END_TURN": "e", "PASS": "p"}  # the key of each of the two buttons
ATTACKS = ("ATTACK_MONSTER", "DECLARE_ATTACK")
# A value that the script or the server failed to put into a sentence.
BROKEN_TEXT = re.compile(r"undefined|\bNaN\b|\bnull\b|\[object |\{[\w.]+\}")
TEXTS = catalog()
PIXEL = (  # a PNG of one pixel
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9"
    "awAAAABJRU5ErkJggg=="
)

# Reads everything that the checks compare, in one look at the page.
LOOK = """() => {
  const all = (selector) => [...document.querySelectorAll(selector)];
  const one = (selector) => document.querySelector(selector);
  const own = (node) => [...node.childNodes]
    .filter((child) => !child.classList?.contains("digit")
      && !child.classList?.contains("held"))
    .map((child) => child.textContent).join("");
  const text = (node, selector) => node.querySelector(selector)?.textContent ?? "";
  const spot = (node) => ({
    place: node.dataset.place,
    name: node.querySelector("strong")?.textContent ?? "",
    facts: [...node.querySelectorAll(".facts:not(.numbers) > span")]
      .map((fact) => fact.textContent),
    numbers: [...node.querySelectorAll(".numbers > span")].map((number) => [
      number.classList[0], number.textContent, number.classList.contains("low")]),
    counters: [...node.querySelectorAll(".counter")].map((token) => token.textContent),
    looks: ["exhausted", "soul"].filter((look) => node.classList.contains(look)),
    lit: ["picked", "open"].filter((state) => node.classList.contains(state)),
    depth: Number(node.dataset.depth ?? 0),
    mark: [!!node.querySelector(".symbol"), text(node, ".worth")],
    digit: Number(node.querySelector(".digit")?.textContent ?? 0),
    label: node.getAttribute("aria-label") ?? "",
    image: node.querySelector("img")?.getAttribute("src") ?? "",
  });
  const seat = (node) => ({
    seat: node.dataset.seat,
    name: text(node, ".who h3"),
    lamp: !!node.querySelector(".lamp"),
    token: !!node.querySelector(".turn-token"),
    roles: text(node, ".who p"),
    coins: [node.querySelectorAll(".coin-pile .coin").length, text(node, ".coins b")],
    total: [text(node, ".total b"), text(node, ".total .unseen")],
  });
  const held = (node) => [
    node.dataset.count, text(node, "b"), text(node, ".unseen"),
    node.classList.contains("over")];
  // What must be read, scrolled into the window: nothing may lie on it.
  const hidden = (node) => {
    node.scrollIntoView({ block: "center", inline: "center" });
    const own = node.closest(".spot");
    const box = node.getBoundingClientRect();
    // A soul sticks out from under its character: its lower right corner shows.
    const soul = node.matches(".won .spot");
    const x = soul ? box.right - 7 : box.x + box.width / 2;
    const y = soul ? box.bottom - 7 : box.y + box.height / 2;
    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return true;
    const there = document.elementsFromPoint(x, y);
    const at = there.findIndex((found) => node.contains(found));
    if (at < 0) return true;
    return there.slice(0, at).some((above) => {
      const other = above.closest(".spot");
      return !node.contains(above)
        && (above.matches("img, .digit, .counter") || (other && other !== own));
    });
  };
  // The table at rest: a card that moves or turns is not yet where it will be.
  document.getAnimations().forEach((animation) => animation.finish());
  const at = [scrollX, scrollY];
  const covered = all(
    "#table .spot .digit, #table .numbers b, #table [data-count]:not(.unseen) b, #table .won .spot",
  ).filter(hidden).map((node) => node.closest("[data-place], .seat-box, .row, div")
    ?.dataset?.place ?? node.className ?? node.textContent);
  scrollTo(...at);
  // No card of your own area lies on another, or on the title of the hand. Only
  // a won card lies behind its character, and shows the strip below it.
  const area = (node) => {
    const box = node.getBoundingClientRect();
    const won = node.matches(".won .spot");
    const top = won ? box.bottom - Math.max(24, box.height * .175) : box.top;
    return { node, won, left: box.left, right: box.right, top, bottom: box.bottom };
  };
  const mine = all("#own .spot, #own h3").map(area);
  const overlaps = mine.flatMap((one, index) => mine.slice(index + 1).filter((two) =>
    Math.min(one.right, two.right) - Math.max(one.left, two.left) > 4
    && Math.min(one.bottom, two.bottom) - Math.max(one.top, two.top) > 4
    && !((one.won || two.won) && [one, two].every(({ node }) => node.closest(".champion"))),
  ).map((two) => [one, two].map(({ node }) => node.dataset.place ?? node.textContent)));
  return {
    overlaps,
    status: one("#status").textContent,
    message: one("#message").textContent,
    hint: one("#hint").textContent,
    final: one("#final").textContent,
    now: one("#now").textContent,
    spots: all("#table [data-place], #stack [data-place]").map(spot),
    headings: all("#table h3").map((node) => node.firstChild.textContent),
    seats: all("#table .seat-box").map(seat),
    held: all("#table .held").map(held),
    choices: all("#choices [data-offer]").map((node) => [
      Number(node.dataset.offer), own(node),
      Number(node.querySelector(".digit")?.textContent ?? 0)]),
    dice: all("#dice > .face").map((node) => [
      node.querySelectorAll(".pip").length || Number(node.textContent),
      node.classList.contains("old")]),
    rows: all("#table .row").map(
      (node) => node.querySelector("[data-place]") ? "" : node.textContent),
    stack: one("#stack [data-place]") ? "" : one("#stack").textContent,
    back: all("#choices button:not([data-offer])").map((node) => node.textContent),
    fixed: all("#fixed button").map((node) => [
      node.dataset.kind, node.disabled,
      ...[...node.children].map((part) => part.textContent)]),
    passNote: one("#pass-note").hidden ? "" : one("#pass-note").textContent,
    story: all("#happened li").map((node) => node.textContent),
    notes: all("#notes li").map((node) => node.textContent),
    ending: one("#ending").hidden
      ? null : [one("#outcome").textContent, one("#ending-note").textContent],
    covered,
    broken: [...document.images].filter((image) => image.complete
      && image.getAttribute("src") && !image.naturalWidth).map((image) => image.src),
    words: document.body.innerText + " " + all("[aria-label], [title]")
      .map((node) => `${node.ariaLabel ?? ""} ${node.title}`).join(" "),
  };
}"""

MARK = """() => document.querySelectorAll("#opponents > *")
  .forEach((node) => { node.dataset.stale = "1"; })"""
# The table was drawn again and no story is being told.
READY = """() => !document.querySelector("main").hidden
  && !document.querySelector("main").hasAttribute("aria-busy")
  && !!document.querySelector("#opponents > *")
  && !document.querySelector("[data-stale]")"""
TELLING_OR_READY = f"""() => document.querySelector("main").hasAttribute("aria-busy")
  || ({READY})()"""


class Failure(Exception):
    """The page did not show or do what it should."""


def expect(holds: object, what: str, *seen: object) -> None:
    if not holds:
        raise Failure(" | ".join([what, *(repr(value) for value in seen)]))


def spots_of(scene: dict) -> list[dict]:
    """Return everything with a place, without the chairs of the players."""
    spots = [card for player in scene["players"] for card in player["cards"]]
    for zone in ("hand", "monsters", "shop", "piles", "discards", "others", "stack"):
        spots += scene[zone]
    return spots


def offered_at(scene: dict, picked: str, place: str) -> bool:
    if picked:
        return any(o["at"] == picked and o["to"] == place for o in scene["offers"])
    return any(o["at"] == place for o in scene["offers"])


def cards_of(player: dict) -> list[dict]:
    """Return the cards of a player in page order: character, souls, then the rest."""
    cards = player["cards"]
    if not player["has_character"]:
        stats = {"name": player["name"], "note": player["stats"]}
        cards = [{"place": player["place"], **stats}, *cards]
    head, rest = cards[0], cards[1:]
    souls = [card for card in rest if card["worth"]]
    return [head, *souls, *(card for card in rest if not card["worth"])]


def seats_of(scene: dict) -> list[dict]:
    """Return the players in page order: the own one is last."""
    return sorted(scene["players"], key=lambda player: player["you"])


def named(player: dict) -> str:
    if not player["you"]:
        return player["name"]
    return TEXTS["page.you"].format(name=player["name"])


def rows_of(scene: dict) -> list[tuple[bool, str, list, str]]:
    """Return the groups of the table in order: seat, title, cards, words if empty."""
    empty = TEXTS["page.no_cards"]
    decks = {spot["place"]: spot for spot in [*scene["piles"], *scene["discards"]]}
    bonus = [s for s in scene["others"] if s["place"].startswith("bonus:")]
    rest = [s for s in scene["others"] if s not in bonus]
    seats = [(True, named(p), cards_of(p), "") for p in seats_of(scene)]

    def shared(title: str, places: tuple, cards: list) -> tuple:
        first = [decks[place] for place in places if place in decks]
        return (False, TEXTS[title], [*first, *cards], empty)

    rows = seats[:-1]
    if bonus:
        rows.append((False, TEXTS["page.row_bonus"], bonus, empty))
    rows.append(shared("page.row_loot", ("pile:loot", "discard:loot"), []))
    treasure = ("discard:treasure", "pile:treasure")
    rows.append(shared("page.row_shop", treasure, scene["shop"]))
    monster = ("discard:monster", "pile:monster")
    rows.append(shared("page.row_monsters", monster, scene["monsters"]))
    if rest:
        rows.append((False, TEXTS["page.row_other_cards"], rest, empty))
    rows.append(seats[-1])
    hand = TEXTS["page.hand_empty"]
    return [*rows, (False, TEXTS["page.row_hand"], scene["hand"], hand)]


def face_of(spot: dict) -> dict:
    """Return what a card must show."""
    image, place = spot.get("image", ""), spot["place"]
    pictured = bool(image) and image != "blank.svg"
    written = not pictured or place.startswith("stack:")
    won = bool(spot.get("worth")) and place.startswith("seat")
    worth = spot.get("worth", 0)
    deck = place.startswith(("pile:", "discard:"))
    return {
        "name": spot["name"],
        "facts": list(spot.get("face", [])) if written else [],
        "numbers": [[n["kind"], n["value"], n["low"]] for n in spot.get("numbers", [])],
        "counters": [str(count) for _, count in spot.get("counters", [])],
        "looks": [spot["look"]] if spot.get("look") else [],
        "depth": min(10, -(-spot["size"] // 7)) if deck else 0,
        "mark": [
            bool(worth) and not pictured,
            TEXTS["page.worth"].format(n=worth) if worth > 1 and not pictured else "",
        ],
        "image": image,
    } | ({} if won or not worth else {"looks": [spot["look"]]})


def table_of(scene: dict) -> list[tuple[str, dict, list[str]]]:
    """Return each place in the order of the page, its face and what is read."""
    table = [card for _, _, cards, _ in rows_of(scene) for card in cards]
    table += scene["stack"]
    return [
        (
            spot["place"],
            face_of(spot),
            [spot["name"], spot["note"], spot.get("why", "")],
        )
        for spot in table
    ]


def seat_of(player: dict) -> dict:
    """Return what the table says about a player, beside their cards."""
    souls, goal = player["souls"], player["goal"]
    return {
        "seat": player["place"],
        "name": named(player),
        "lamp": player["acting"],
        "token": player["active"],
        "roles": player["roles"],
        "coins": [
            min(player["cents"], 16),
            TEXTS["page.cents"].format(n=player["cents"]),
        ],
        "total": [str(souls), TEXTS["page.souls"].format(n=souls, goal=goal)],
    }


def held_of(player: dict) -> list:
    hand, limit = player["hand"], player["hand_limit"]
    said = TEXTS["page.hand_said"].format(n=hand, limit=limit)
    over = hand > limit
    return [
        f"hand:{player['name']}",
        TEXTS["page.hand_count"].format(n=hand, limit=limit),
        said + (TEXTS["page.hand_over"] if over else ""),
        over,
    ]


def open_places(scene: dict, picked: str) -> dict[str, str]:
    """Return each place that can be chosen now, with the words it must carry."""
    if picked:
        targets = {o["to"] for o in scene["offers"] if o["at"] == picked and o["to"]}
        marked = dict.fromkeys(targets, TEXTS["page.state_target"])
        return marked | {picked: TEXTS["page.state_picked"]}
    places = {o["at"] for o in scene["offers"] if o["at"]}
    return dict.fromkeys(places, TEXTS["page.state_open"])


def check_table(seen: dict, scene: dict, picked: str) -> None:
    drawn = {spot["place"]: spot for spot in seen["spots"]}
    wanted = table_of(scene)
    places = [spot["place"] for spot in seen["spots"]]
    expect(
        places == [place for place, _, _ in wanted],
        "the table has other places than the scene, or in another order",
        places,
    )
    for place, face, read in wanted:
        shown = drawn[place]
        for part, value in face.items():
            expect(shown[part] == value, f"a card shows other {part}", shown, value)
        expect(
            all(words in shown["label"] for words in read),
            "a screen reader is told less than the card shows",
            shown,
        )
    marked = open_places(scene, picked)
    for place, shown in drawn.items():
        lit = ["picked" if place == picked else "open"] if place in marked else []
        expect(
            shown["lit"] == lit,
            "a card is wrongly lit or not",
            shown,
            marked.get(place, ""),
        )
        expect(
            marked.get(place, "") in shown["label"],
            "a screen reader is not told that it can be chosen",
            shown,
        )
    rows = rows_of(scene)
    titles = [title for _, title, _, _ in rows]
    expect(seen["headings"] == titles, "a row has another title", seen["headings"])
    empty = ["" if cards else words for _, _, cards, words in rows]
    expect(seen["rows"] == empty, "an empty row does not say so", seen["rows"], empty)
    stack = "" if scene["stack"] else TEXTS["page.stack_empty"]
    expect(seen["stack"] == stack, "the empty stack does not say so", seen["stack"])
    seats = [seat_of(player) for player in seats_of(scene)]
    expect(seen["seats"] == seats, "a player is shown wrongly", seen["seats"], seats)
    held = [held_of(player) for player in seats_of(scene)]
    expect(seen["held"] == held, "a hand count is wrong", seen["held"], held)
    for player in scene["players"]:
        total = sum(card["worth"] for card in player["cards"])
        expect(total == player["souls"], "the souls do not add up", player)


def listed_choices(scene: dict, picked: str) -> list[dict]:
    free = [o for o in scene["offers"] if o["kind"] not in FIXED]
    if picked:
        return [o for o in free if o["at"] == picked]
    return [o for o in free if scene["question"] or not o["at"]]


def digit(position: int) -> int:
    """Return the digit of the element at a position, or 0: only nine have one."""
    return position + 1 if position < 9 else 0


def check_digits(seen: dict, scene: dict, picked: str) -> None:
    """The buttons take the first digits, then the cards that can be chosen."""
    shown = [choice[2] for choice in seen["choices"]]
    count = len(listed_choices(scene, picked))
    expect(shown == [digit(i) for i in range(count)], "a button has no digit", shown)
    stack = {spot["place"] for spot in scene["stack"]}
    open_now = set()
    if not picked and not scene["question"]:
        open_now = {o["at"] for o in scene["offers"] if o["at"]} - stack
    cards = [spot for spot in seen["spots"] if spot["place"] in open_now]
    # A deck takes its digit after the cards of its row.
    for _, _, row, _ in rows_of(scene):
        places = [card["place"] for card in row]
        for deck in [place for place in places if place.startswith("pile:")]:
            here = [i for i, c in enumerate(cards) if c["place"] in places]
            at = next((i for i in here if cards[i]["place"] == deck), None)
            if at is not None:
                cards.insert(here[-1], cards.pop(at))
    for position, spot in enumerate(cards, count):
        expect(spot["digit"] == digit(position), "a card has no digit", spot)
    others = [s for s in seen["spots"] if s["place"] not in open_now and s["digit"]]
    expect(not others, "a card has a digit that it must not have", others)


def check_choices(seen: dict, scene: dict, picked: str) -> None:
    offers = scene["offers"]
    listed = listed_choices(scene, picked)
    expect(
        [c[:2] for c in seen["choices"]] == [[o["number"], o["text"]] for o in listed],
        "the buttons are not the offered actions",
        seen["choices"],
        listed,
    )
    back = [TEXTS["page.go_back"]] if picked else []
    expect(seen["back"] == back, "the way back is wrong", seen["back"])
    by_kind = {o["kind"]: o for o in offers if o["kind"] in FIXED}
    wanted = [["END_TURN", "END_TURN" not in by_kind]]
    wanted += [["PASS", False]] if "PASS" in by_kind else []
    expect(
        [button[:2] for button in seen["fixed"]] == wanted,
        "End turn and Pass are not the offered ones",
        seen["fixed"],
        sorted(by_kind),
    )
    for kind, _, *words in seen["fixed"]:
        said = by_kind[kind]["text"] if kind in by_kind else TEXTS["page.end_turn"]
        expect(
            words == [FIXED[kind].upper(), said],
            "a fixed button has another text",
            words,
            said,
        )
    note = TEXTS["page.pass_note"] if "PASS" in by_kind else ""
    expect(seen["passNote"] == note, "the note of Pass is wrong", seen["passNote"])
    if "END_TURN" in by_kind and not scene["stack"]:
        expect("PASS" not in by_kind, "a pass that changes nothing is offered")
    check_digits(seen, scene, picked)


def check_words(seen: dict, scene: dict, picked: str) -> None:
    expect(not seen["broken"], "an image is not drawn", seen["broken"])
    expect(
        not seen["covered"], "a number or a soul is hidden or outside", seen["covered"]
    )
    broken = BROKEN_TEXT.search(seen["words"])
    if broken:
        around = seen["words"][max(broken.start() - 60, 0) : broken.end() + 60]
        raise Failure(f"a text is not filled in | {around!r}")
    expect(seen["message"] == "", "the page reports a problem", seen["message"])
    lines = [line["text"] for line in (*scene["earlier"], *scene["happened"])]
    expect(seen["story"] == lines, "the story is not the one sent", seen["story"][-5:])
    now = scene["dice"] or [*scene["earlier"], *scene["happened"]][-1:]
    expect(
        seen["now"] == " ".join(line["text"] for line in now),
        "what is happening is not said",
        seen["now"],
    )
    faces = [
        [value, index < len(line["die"]) - 1]
        for line in now
        for index, value in enumerate(line["die"])
    ]
    expect(seen["dice"] == faces, "the dice are not the ones sent", seen["dice"], faces)
    expect(seen["notes"] == scene["notes"], "a note is missing", seen["notes"])
    if scene["outcome"]:
        hint = status = scene["outcome"]
    else:
        status = TEXTS["page.status"].format(**scene)
        if picked:
            hint = TEXTS["page.hint_picked"]
        elif scene["question"]:
            hint = scene["question"]
        elif scene["your_turn"]:
            hint = TEXTS["page.hint_choose"]
        else:
            hint = TEXTS["page.hint_waiting"].format(status=scene["status"])
    expect(seen["status"] == status, "the status is wrong", seen["status"], status)
    expect(seen["hint"] == hint, "the hint is wrong", seen["hint"], hint)
    if picked:
        final = TEXTS["page.final_picked"]
    elif scene["question"]:
        final = TEXTS["page.final_answer"]
    else:
        final = TEXTS["page.final_button"] if scene["offers"] else ""
    expect(seen["final"] == final, "the warning is wrong", seen["final"], final)
    ending = scene.get("ending")
    wanted = [scene["outcome"], ending["note"]] if ending else None
    expect(seen["ending"] == wanted, "the end of the game is wrong", seen["ending"])


def details_of(scene: dict, place: str) -> tuple[str, str]:
    """Return what 'Card details' says when the focus is on a place."""
    for player in scene["players"]:
        if player["place"] == place:
            return "", f"{player['name']}\n{player['stats']}"
    spot = next(spot for spot in spots_of(scene) if spot["place"] == place)
    return spot["why"], spot["details"] or f"{spot['name']}\n{spot['note']}"


class Watchdog:
    """Stop a run whose page does not answer: a key press has no time limit."""

    def __init__(self, stop) -> None:
        self.beat()
        self.stop = stop
        self.done = threading.Event()  # set when the page is closed on purpose
        threading.Thread(target=self._watch, daemon=True).start()

    def beat(self) -> None:
        self.last = time.monotonic()

    def _watch(self) -> None:
        while not self.done.wait(1):
            if time.monotonic() - self.last > STUCK_S:
                self.stop()


class Page:
    """The open page and the last thing that the server sent to it."""

    def __init__(self, page) -> None:
        self.page = page
        self.errors: list[str] = []
        self.scene: dict = {}
        self.picked = ""
        self.last = "open the page"
        self.game = 0
        self.decks: list[dict] = []  # what the server offers at the start
        self.watchdog: Watchdog | None = None
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on(
            "console",
            lambda said: self.errors.append(said.text)
            if said.type == "error"
            else None,
        )

    def check(self) -> None:
        self.watchdog.beat()
        expect(not self.errors, "the console has errors", self.errors)
        seen = self.page.evaluate(LOOK)
        check_table(seen, self.scene, self.picked)
        check_choices(seen, self.scene, self.picked)
        check_words(seen, self.scene, self.picked)
        expect(not seen["overlaps"], "a card of yours is covered", seen["overlaps"])

    def press(self, key: str) -> None:
        self.watchdog.beat()
        self.page.keyboard.press(key)

    def focus(self, selector: str) -> None:
        """Move with Tab to the element, as a person without a mouse does."""
        at = """(wanted) => [
          !!document.activeElement?.matches(wanted),
          document.activeElement?.dataset?.place ?? "",
          [document.querySelector("#why")?.textContent ?? "",
           document.querySelector("#details")?.textContent ?? ""],
          getComputedStyle(document.activeElement).outlineStyle,
        ]"""
        for _ in range(300):
            found, place, details, ring = self.page.evaluate(at, selector)
            if place:
                expect(ring != "none", "the card with the focus has no mark", place)
                wanted = details_of(self.scene, place)
                expect(
                    tuple(details) == wanted,
                    "the card details are wrong",
                    place,
                    details,
                )
            if found:
                return
            self.press("Tab")
        raise Failure(f"Tab does not reach {selector}")

    def activate(self, selector: str, by_digit: bool) -> None:
        """Press the digit that an element shows, or Tab to it and press Enter."""
        digit = self.page.evaluate(
            "(wanted) => document.querySelector(wanted)?.querySelector('.digit')"
            "?.textContent.trim() ?? ''",
            selector,
        )
        if by_digit and digit:
            self.press(digit)
        else:
            self.focus(selector)
            self.press("Enter")

    def send(self, path: str, body: dict, act) -> None:
        """Do what sends a request with this body, then wait for the answer."""
        self.page.evaluate(MARK)
        with self.page.expect_response(lambda r: r.url.endswith(f"/{path}")) as sent:
            act()
        answer = sent.value
        asked = answer.request.post_data_json
        expect(asked == body, f"the page sent another /{path}", asked, body)
        expect(answer.status == 200, f"the server refused /{path}", answer.status)
        before = self.scene.get("revision", 0)
        self.scene, self.picked = answer.json(), ""
        expect(self.scene["revision"] > before, "the revision did not move", before)
        self.page.wait_for_function(TELLING_OR_READY)
        if self.page.evaluate("() => document.querySelector('main').ariaBusy"):
            self.press("Escape")  # show the rest of the story at once
        self.page.wait_for_function(READY)

    def start(self, deck: str, seed: int, dice: random.Random) -> str:
        """Fill the start of the page and start a game. Return the character."""
        lines = "(all) => all.map((option) => [option.value, option.textContent])"
        offered = self.page.locator("#deck option").evaluate_all(lines)
        sent = [[d["id"], d["name"]] for d in self.decks]
        expect(offered == sent, "the page offers other decks", offered, sent)
        expect([d["id"] for d in self.decks] == list(PLAYABLE), "a deck is missing")
        self.focus("#name")
        self.press("Control+A")
        self.page.keyboard.type(NAME)
        self.focus("#deck")
        index = list(PLAYABLE).index(deck)
        self.choose_line(index)
        characters = self.decks[index]["characters"]
        shown = self.page.locator("#character-choice").is_visible()
        expect(shown == bool(characters), "the choice of a character is wrong", shown)
        mine = {"id": "", "name": ""}
        if characters:
            offered = self.page.locator("#character option").evaluate_all(lines)
            sent = [[c["id"], c["name"]] for c in characters]
            expect(offered == sent, "the page offers other characters", offered)
            self.focus("#character")
            chosen = dice.randrange(len(characters))
            self.choose_line(chosen)
            mine = characters[chosen]
        self.focus("#seed")
        self.press("Control+A")
        self.page.keyboard.type(str(seed))
        expect(self.page.locator("#deck").input_value() == deck, "wrong deck")
        self.last = f"start {deck} with seed {seed}"
        body = {"name": NAME, "seed": str(seed), "deck": deck, "character": mine["id"]}
        self.send("start", body, lambda: self.press("Enter"))
        own = next(player for player in self.scene["players"] if player["you"])
        expect(own["name"] == NAME, "the game has another name", own["name"])
        if mine["id"]:
            cards = [card["name"] for card in own["cards"]]
            expect(mine["name"] in cards, "the game has another character", cards)
        return mine["id"]

    def choose_line(self, index: int) -> None:
        self.press("Home")
        for _ in range(index):
            self.press("ArrowDown")

    def step(self, dice: random.Random) -> str:
        """Choose one offered action by keyboard. Return the words of the choice."""
        offers = self.scene["offers"]
        expect(offers, "nothing is offered and the game is not over")
        # Attacks more often, so that souls are won and a game ends.
        fights = [o for o in offers if o["kind"] in ATTACKS]
        offer = dice.choice(fights if fights and dice.random() < 0.75 else offers)
        by_digit = dice.random() < 0.5
        self.last = f"{offer['kind']}: {offer['text']}"
        body = {"revision": self.scene["revision"], "number": offer["number"]}
        if offer["kind"] in FIXED:
            self.send("act", body, lambda: self.press(FIXED[offer["kind"]]))
            return self.last
        button = f'#choices [data-offer="{offer["number"]}"]'
        if offer["at"] and not self.scene["question"]:
            place = f'#table [data-place="{offer["at"]}"], #stack [data-place="{offer["at"]}"]'
            self.activate(place, by_digit)
            self.picked = offer["at"]
            self.check()
            if dice.random() < 0.15:
                self.press("Escape")
                self.picked = ""
                self.check()
                self.activate(place, by_digit)
                self.picked = offer["at"]
                self.check()
            same_target = [
                o
                for o in offers
                if o["at"] == offer["at"] and o["to"] == offer["to"] and offer["to"]
            ]
            if len(same_target) == 1 and dice.random() < 0.5:
                button = f'[data-place="{offer["to"]}"]'
        self.send("act", body, lambda: self.activate(button, by_digit))
        return self.last

    def play(self, deck: str, seed: int) -> tuple[str, str, int]:
        """Play one game to its end. Return the character, a digest and the steps."""
        dice = random.Random(seed)  # nosec B311
        character = self.start(deck, seed, dice)
        self.check()
        record = hashlib.sha256()
        for steps in range(MOST_STEPS):
            if self.scene["outcome"]:
                winner = any(
                    f"{player['name']} wins" in self.scene["outcome"]
                    for player in self.scene["players"]
                )
                expect(winner, "the game has no winner", self.scene["outcome"])
                return character, record.hexdigest()[:16], steps
            chosen = self.step(dice)
            self.check()
            told = [line["text"] for line in self.scene["happened"]]
            record.update("\n".join([chosen, *told]).encode())
        raise Failure(f"no winner after {MOST_STEPS} choices")


def fake_images(folder: Path) -> Path:
    """Write a tiny image for every card but one of each deck, and their manifest."""
    pixel = base64.b64decode(PIXEL)
    cards = {c for deck in PLAYABLE for c in get_profile(deck).designs()}
    names = {printed_id(card) for card in cards - {"FLY", "TWO_CENTS"}} - {""}
    (folder / "cards").mkdir()
    rows = ["id,percorso"]
    for name in sorted([*names, *BACKS]):
        (folder / "cards" / f"{name}.png").write_bytes(pixel)
        rows.append(f"{name},cards/{name}.png")
    (folder / "manifest.csv").write_text("\n".join(rows), encoding="utf-8")
    return folder


def start_server(images: Path | None) -> tuple[subprocess.Popen, str]:
    """Start the program as a player does, and read the link that it prints."""
    server = subprocess.Popen(  # nosec B603
        [
            *(sys.executable, "-u", "-m", "foursouls.gui", "--no-browser"),
            *(("--images", str(images)) if images else ()),
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    said = []
    for line in server.stdout:
        said.append(line)
        link = re.search(r"http://\S+", line)
        if link:
            return server, link[0]
    raise Failure("the program printed no link | " + "".join(said))


def report(out: Path, lines: list[str]) -> None:
    text = "\n".join(lines) + "\n"
    print(text, end="", flush=True)
    with (out / "summary.txt").open("a", encoding="utf-8") as file:
        file.write(text)


def describe_failure(
    out: Path, page: Page, error: Exception, repeat: str, server_said: str
) -> None:
    # An error of the script often shows as a wait that never ends: say the cause first.
    reason = f"the console has errors: {page.errors[0]}" if page.errors else error
    try:
        # The page catches an error of its script and shows its own message.
        said = page.page.locator("#message").inner_text()
    except Exception:  # the browser itself may be what failed
        said = ""
    if said and not page.errors:
        reason = f"the page says {said!r}, and the test stopped with: {error}"
    lines = [f"FAILED: {reason}", f"Last step: {page.last}", f"Repeat with: {repeat}"]
    lines += [f"Console error: {message}" for message in page.errors[1:]]
    if page.errors:
        lines.append(f"The test stopped with: {error}")
    if server_said.strip():
        lines += ["The program said:", server_said.strip()]
    try:
        page.page.screenshot(path=out / "failure.png", full_page=True)
        lines += ["Text of the page:", page.page.inner_text("body")]
    except Exception as broken:  # the browser itself may be what failed
        lines.append(f"No picture of the page: {broken}")
    report(out, lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    today = datetime.datetime.now(datetime.UTC).strftime("%Y%m%d")
    parser.add_argument(
        "--master-seed", default=os.environ.get("MASTER_SEED") or today, type=int
    )
    parser.add_argument("--games", type=int, default=GAMES)
    parser.add_argument("--only", type=int, help="play only the game with this number")
    parser.add_argument("--channel", help="an installed browser, such as msedge")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "page")
    args = parser.parse_args(argv)
    if len(str(args.master_seed)) > 12:
        parser.error("a master seed has at most 12 digits: the game adds three")
    args.out.mkdir(parents=True, exist_ok=True)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for name in ("summary.txt", "failure.png"):
        (args.out / name).unlink(missing_ok=True)
    numbers = range(args.games) if args.only is None else [args.only]
    report(args.out, [f"Master seed {args.master_seed}"])
    # Two games with the text cards, then two with images, and so on.
    pictured = [number for number in numbers if number // 2 % 2]
    with tempfile.TemporaryDirectory() as folder:
        images = fake_images(Path(folder))
        for chosen, found in (
            ([number for number in numbers if number not in pictured], None),
            (pictured, images),
        ):
            if chosen:
                run(args, chosen, found)


def run(args: argparse.Namespace, numbers: list[int], images: Path | None) -> None:
    """Start the program and play some games in one page."""
    server, link = start_server(images)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=args.channel)
            tab = browser.new_page(viewport={"width": 1400, "height": 1000})
            tab.set_default_timeout(WAIT_MS)
            page = Page(tab)

            def repeat() -> str:
                channel = f" --channel {args.channel}" if args.channel else ""
                return (
                    f"python scripts/page_games.py --master-seed {args.master_seed}"
                    f" --only {page.game}{channel}"
                )

            def stuck() -> None:
                report(
                    args.out,
                    [
                        f"FAILED: the page did not answer for {STUCK_S} seconds",
                        f"Last step: {page.last}",
                        f"Repeat with: {repeat()}",
                    ],
                )
                server.kill()
                os._exit(1)  # the call that hangs cannot be interrupted

            page.watchdog = Watchdog(stuck)
            try:
                play_all(page, link, args, numbers, images)
            except Exception as error:
                server.terminate()
                describe_failure(
                    args.out, page, error, repeat(), server.communicate()[0]
                )
                raise SystemExit(1) from error
            page.watchdog.done.set()
            browser.close()
    finally:
        server.terminate()
    said = server.communicate()[0]
    if "Traceback" in said:
        report(args.out, ["FAILED: the program raised an error", said])
        raise SystemExit(1)


def play_all(
    page: Page,
    link: str,
    args: argparse.Namespace,
    numbers: list[int],
    images: Path | None,
) -> None:
    with page.page.expect_response(lambda r: r.url.endswith("/scene")) as first:
        page.page.goto(link)
    page.decks = first.value.json()["start"]["decks"]
    page.page.locator("#start").wait_for()
    page.page.wait_for_function("() => document.activeElement?.id === 'name'")
    digests = {}
    for turn, number in enumerate([*numbers, numbers[0]]):
        if turn:
            page.decks = page.scene["ending"]["decks"]
            page.focus("#again")
            page.press("Enter")
            page.page.locator("#start").wait_for()
        page.game = number
        deck = list(PLAYABLE)[number % len(PLAYABLE)]
        seed = int(f"{args.master_seed}{number:03}")
        character, digest, steps = page.play(deck, seed)
        drawn = {spot["image"] for spot in spots_of(page.scene)}
        expect(any(drawn) == bool(images), "the images are not those asked for", drawn)
        report(
            args.out,
            [
                f"Game {number}: {deck} {character or 'no character'}, seed {seed},"
                f" {'images' if images else 'texts'}, {steps} choices, digest {digest}. {page.scene['outcome']}"
            ],
        )
        expect(
            digests.setdefault(number, digest) == digest,
            "the same seed and choices gave another game",
        )


if __name__ == "__main__":
    main()
