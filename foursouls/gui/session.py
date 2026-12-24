"""Hold a game for its clients, which get scenes and send back offered actions."""

from __future__ import annotations

from threading import Lock

from foursouls.gui.scene import Scene, draw
from foursouls.hosting import Story, advance
from foursouls.model.refs import PlayerId
from foursouls.saves import Table


class Session:
    """A game between people and bots. No client ever receives the game itself.

    Every accepted action starts a new revision. An action must name the revision
    of the scene it was chosen on, so a choice made on an older one is refused.
    """

    def __init__(self, table: Table) -> None:
        self._table = table
        self._story = Story(table.game, table.policies, own_screens=True)
        self._lock = Lock()  # a client may send two requests at once
        self._revision = 1
        self.people: tuple[PlayerId, ...] = tuple(self._story.unread)
        self._run_to_a_person()

    def scene(self, seat: PlayerId) -> Scene:
        with self._lock:
            return self._draw(seat)

    def submit(self, seat: PlayerId, revision: object, number: object) -> bool:
        """Play an action offered to a seat, or change nothing and return False."""
        with self._lock:
            if seat not in self._story.unread or type(number) is not int:
                return False
            if type(revision) is not int or revision != self._revision:
                return False
            game = self._table.game
            view = game.observe(seat)
            if game.game_over or not 0 <= number < len(view.actions):
                return False
            events = self._table.play(seat, view.actions[number].command)
            self._story.mark_read(seat, view.rolls)
            self._story.add(events)
            self._revision += 1
            self._run_to_a_person()
            return True

    def _run_to_a_person(self) -> None:
        while not self._table.game.game_over:
            events = advance(self._table)
            if events is None:
                return
            self._story.add(events)

    def _draw(self, seat: PlayerId) -> Scene:
        view = self._table.game.observe(seat, events=self._story.unread[seat])
        return draw(view, self._revision, pending=self._story.rolls[seat])
