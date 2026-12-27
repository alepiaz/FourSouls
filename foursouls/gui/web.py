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

from foursouls.gui.session import Session
from foursouls.model.refs import PlayerId
from foursouls.text import catalog, text

HOST = "127.0.0.1"
LONGEST_BODY = 200
PAGE = Path(__file__).with_name("page")
FILES = {
    "/": ("index.html", "text/html"),
    "/scene.css": ("scene.css", "text/css"),
    "/scene.js": ("scene.js", "text/javascript"),
}
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; "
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

    def __init__(self, session: Session, port: int = 0) -> None:
        super().__init__((HOST, port), _Handler)
        self.session = session
        self.origin = f"http://{HOST}:{self.server_port}"
        self.keys = {secrets.token_urlsafe(24): seat for seat in session.people}

    def links(self) -> dict[PlayerId, str]:
        return {seat: f"{self.origin}/#{key}" for key, seat in self.keys.items()}

    def seat_of(self, key: str) -> PlayerId | None:
        return next(
            (
                seat
                for known, seat in self.keys.items()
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
        elif self.path == "/scene":
            self._answer(None)
        else:
            self._refuse(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "")
        # A browser always names the origin of a POST, so here it is required.
        named = self.headers.get("Origin") is not None
        if not (named and self._from_our_page()):
            self._refuse(HTTPStatus.FORBIDDEN)
        elif self.path != "/act":
            self._refuse(HTTPStatus.NOT_FOUND)
        elif not (length.isascii() and length.isdigit()) or len(length) > 4:
            self._refuse(HTTPStatus.BAD_REQUEST)
        elif int(length) > LONGEST_BODY:
            self._refuse(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        else:
            self._answer(self.rfile.read(int(length)))

    def _from_our_page(self) -> bool:
        """Refuse other sites, and other names that lead to this address."""
        return (
            self.headers.get("Host") == f"{HOST}:{self.server.server_port}"
            and self.headers.get("Origin") in (None, self.server.origin)
            and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin")
        )

    def _answer(self, body: bytes | None) -> None:
        """Play the action in the body, if any, and send the seat's scene."""
        seat = self.server.seat_of(self.headers.get("X-Seat-Key", ""))
        if seat is None:
            self._refuse(HTTPStatus.FORBIDDEN)
            return
        status = HTTPStatus.OK
        if body is not None:
            try:
                action = json.loads(body)
            except (ValueError, RecursionError):
                action = None
            if not isinstance(action, dict):
                self._refuse(HTTPStatus.BAD_REQUEST)
                return
            played = self.server.session.submit(
                seat, action.get("revision"), action.get("number")
            )
            status = HTTPStatus.OK if played else HTTPStatus.CONFLICT
        scene = self.server.session.scene(seat).as_dict()
        self._send(status, json.dumps(scene).encode(), "application/json")

    def _refuse(self, status: HTTPStatus) -> None:
        self.close_connection = True  # an unread body must not become a request
        self._send(status, status.phrase.encode(), "text/plain")

    def _send(self, status: HTTPStatus, content: bytes, kind: str) -> None:
        self.send_response(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the terminal quiet: a page that waits asks every second."""
