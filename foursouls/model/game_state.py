from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional

from .phase import Phase, TurnFlags
from .player_state import PlayerState
from .refs import CardRef, PlayerId


@dataclass(slots=True)
class GameState:
    players: Dict[PlayerId, PlayerState]
    turn_order: List[PlayerId]
    active_player_id: PlayerId

    phase: Phase = Phase.START
    turn_number: int = 1
    turn_flags: TurnFlags = field(default_factory=TurnFlags)
    debug_markers: List[str] = field(default_factory=list)

    @classmethod
    def from_players(
        cls, players: List[PlayerState], *, active_player_id: Optional[PlayerId] = None
    ) -> "GameState":
        if not players:
            raise ValueError("GameState requires at least one player")

        players_map = {p.player_id: p for p in players}
        if len(players_map) != len(players):
            raise ValueError("Duplicate player_id in players list")

        order = [p.player_id for p in players]
        active = active_player_id or order[0]
        if active not in players_map:
            raise ValueError("active_player_id must be one of the provided players")

        return cls(players=players_map, turn_order=order, active_player_id=active)

    def get_player(self, player_id: PlayerId) -> PlayerState:
        try:
            return self.players[player_id]
        except KeyError as e:
            raise KeyError(f"Unknown player_id: {player_id}") from e

    def item_copy_number(self, owner: PlayerId, card: CardRef) -> int | None:
        copies = [
            item.card_ref
            for item in self.get_player(owner).items
            if item.card_ref.card_id == card.card_id
        ]
        return copies.index(card) + 1 if len(copies) > 1 and card in copies else None

    def next_player_id(self, player_id: PlayerId) -> PlayerId:
        idx = self.turn_order.index(player_id)
        return self.turn_order[(idx + 1) % len(self.turn_order)]

    extra_turns: list[PlayerId] = field(default_factory=list)
    skipped_turns: dict[PlayerId, int] = field(default_factory=dict)
    next_regular_seat: PlayerId | None = None

    def add_extra_turn(self, seat: PlayerId) -> None:
        self.get_player(seat)
        self.extra_turns.append(seat)

    def skip_next_turn(self, seat: PlayerId) -> None:
        self.get_player(seat)
        self.skipped_turns[seat] = self.skipped_turns.get(seat, 0) + 1

    def take_next_turn(self) -> PlayerId:
        regular = self.next_regular_seat or self.next_player_id(self.active_player_id)
        while True:
            if self.extra_turns:
                seat = self.extra_turns.pop()
                self.next_regular_seat = regular
            else:
                seat = regular
                regular = self.next_player_id(seat)
                self.next_regular_seat = None
            skips = self.skipped_turns.pop(seat, 0)
            if not skips:
                return seat
            if skips > 1:
                self.skipped_turns[seat] = skips - 1

    def peek_next_turn(self) -> PlayerId:
        """Return who takes the next turn, without changing the schedule."""
        schedule = replace(
            self,
            extra_turns=list(self.extra_turns),
            skipped_turns=dict(self.skipped_turns),
        )
        return schedule.take_next_turn()

    def reset_for_new_turn(self, active_player_id: PlayerId) -> None:
        if active_player_id not in self.players:
            raise ValueError("active_player_id must be one of the players")
        self.active_player_id = active_player_id
        self.phase = Phase.START
        self.turn_number += 1
        self.turn_flags.reset()
