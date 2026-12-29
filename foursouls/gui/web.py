"""Serve the scene to a browser on this computer, and to nothing else.

The browser only draws. Each person gets a link with a secret that binds the page
to one seat. The secret is after the ``#``, so the browser never sends it by itself:
the page adds it as a header, which a page of another site is not allowed to do.
"""

from __future__ import annotations

import json
import re
import secrets
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from foursouls.gui.images import CardImages
from foursouls.gui.session import Lobby, StartError
from foursouls.text import catalog, text

HOST = "127.0.0.1"
LONGEST_BODY = 300
PAGE = Path(__file__).with_name("page")
FILES = {
    "/": ("index.html", "text/html"),
    "/blank.svg": ("blank.svg", "image/svg+xml"),
    "/scene.css": ("scene.css", "text/css"),
    "/scene.js": ("scene.js", "text/javascript"),
}
# Empty without a font, so that the page asks for no file that is not there.
FONT_STYLE = (
    '@font-face { font-family: "card-numbers"; src: url("font/numbers.ttf"); '
    "font-weight: 100 900; font-display: block; }\n"
)
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; "
        "form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def index_page() -> str:
    """Fill the page with its texts, and give its script the same ones as data."""
    page = (PAGE / "index.html").read_text(encoding="utf-8")
    page = re.sub(r"\{\{(page\.\w+)\}\}", lambda key: escape(text(key[1])), page)
    words = {key: said for key, said in catalog().items() if key.startswith("page.")}
    # "<" could end the element that holds the data.
    return page.replace("{{texts}}", json.dumps(words).replace("<", "\\u003c"))


class SceneServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reuse would let another program take the same port.
    allow_reuse_address = False

    def __init__(
        self, lobby: Lobby, port: int = 0, *, images: CardImages | None = None
    ) -> None:
        super().__init__((HOST, port), _Handler)
        self.lobby = lobby
        self.images = images or CardImages()
        self.origin = f"http://{HOST}:{self.server_port}"
        self.keys = {secrets.token_urlsafe(24): chair for chair in lobby.chairs}

    def links(self) -> dict[str, str]:
        return {chair: f"{self.origin}/#{key}" for key, chair in self.keys.items()}

    def chair_of(self, key: str) -> str | None:
        return next(
            (
                chair
                for known, chair in self.keys.items()
                if secrets.compare_digest(known.encode(), key.encode())
            ),
            None,
        )


class _Handler(BaseHTTPRequestHandler):
    server: SceneServer
    timeout = 30

    def do_GET(self) -> None:
        if not self._from_our_page():
            self._refuse(HTTPStatus.FORBIDDEN)
        elif self.path in FILES:
            name, kind = FILES[self.path]
            content = (
                index_page().encode()
                if name == "index.html"
                else (PAGE / name).read_bytes()
            )
            self._send(HTTPStatus.OK, content, kind)
        elif self.path == "/font.css":
            style = FONT_STYLE if self.server.images.has_font else ""
            self._send(HTTPStatus.OK, style.encode(), "text/css")
        elif self.path == "/font/numbers.ttf":
            self._send_font()
        elif self.path == "/scene":
            self._answer(None)
        elif self.path.startswith("/image/"):
            self._send_image(self.path.removeprefix("/image/"))
        else:
            self._refuse(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "")
        # A browser always names the origin of a POST, so here it is required.
        named = self.headers.get("Origin") is not None
        if not (named and self._from_our_page()):
            self._refuse(HTTPStatus.FORBIDDEN)
        elif self.path not in ("/act", "/start"):
            self._refuse(HTTPStatus.NOT_FOUND)
        elif not (length.isascii() and length.isdigit()) or len(length) > 4:
            self._refuse(HTTPStatus.BAD_REQUEST)
        elif int(length) > LONGEST_BODY:
            self._refuse(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        else:
            self._answer(self.rfile.read(int(length)))

    def _send_image(self, name: str) -> None:
        """Send a matched image. It needs no key: it says nothing about a game."""
        image = self.server.images.read(name)
        if image is None:
            self._refuse(HTTPStatus.NOT_FOUND)
        else:
            self._send(HTTPStatus.OK, *image)

    def _send_font(self) -> None:
        """Send the one font of the folder of images, on the same terms."""
        font = self.server.images.read_font()
        if font is None:
            self._refuse(HTTPStatus.NOT_FOUND)
        else:
            self._send(HTTPStatus.OK, font, "font/ttf")

    def _from_our_page(self) -> bool:
        """Refuse other sites, and other names that lead to this address."""
        return (
            self.headers.get("Host") == f"{HOST}:{self.server.server_port}"
            and self.headers.get("Origin") in (None, self.server.origin)
            and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin")
        )

    def _answer(self, body: bytes | None) -> None:
        """Do what the body asks, if there is one, and send the screen of the chair."""
        lobby = self.server.lobby
        chair = self.server.chair_of(self.headers.get("X-Seat-Key", ""))
        if chair is None:
            self._refuse(HTTPStatus.FORBIDDEN)
            return
        status = HTTPStatus.OK
        if body is not None:
            try:
                wish = json.loads(body)
            except (ValueError, RecursionError):
                wish = None
            if not isinstance(wish, dict):
                self._refuse(HTTPStatus.BAD_REQUEST)
                return
            # Any other error is a fault of the game, and the terminal must show it.
            try:
                if self.path == "/start":
                    done = lobby.start(
                        wish.get("name"),
                        wish.get("seed"),
                        wish.get("deck", ""),
                        wish.get("character", ""),
                    )
                else:
                    done = lobby.submit(chair, wish.get("revision"), wish.get("number"))
            except StartError:
                self._refuse(HTTPStatus.BAD_REQUEST)
                return
            status = HTTPStatus.OK if done else HTTPStatus.CONFLICT
        screen = json.dumps(self.server.images.fit(lobby.screen(chair))).encode()
        self._send(status, screen, "application/json")

    def _refuse(self, status: HTTPStatus) -> None:
        self.close_connection = True  # an unread body must not become a request
        self._send(status, status.phrase.encode(), "text/plain")

    def _send(self, status: HTTPStatus, content: bytes, kind: str) -> None:
        self.send_response(status)
        headers = dict(HEADERS)
        if kind.startswith(("image/", "font/")):
            # The page draws its cards again at every choice, with the same images.
            headers["Cache-Control"] = "private, max-age=86400"
        else:
            kind = f"{kind}; charset=utf-8"
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the terminal quiet: a page that waits asks every second."""
