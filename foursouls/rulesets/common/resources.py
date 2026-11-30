from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from foursouls.engine.deck_draw import DeckDraw, DrawResult
from foursouls.engine.events import CardDrawn, CoinsGained, CoinsWouldBeGained, Event
from foursouls.model.game_state import GameState
from foursouls.model.refs import CardRef, PlayerId

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


def gain_cents(
    state: GameState,
    player_id: PlayerId,
    amount: int,
    reason: str,
    publish: Callable[[Event], object] | None,
    *,
    game: Game | None = None,
) -> None:
    if game is not None and amount > 0:
        proposal = CoinsWouldBeGained(player_id, amount, reason)
        amount = game.replacements.apply_coin_gain(proposal, game)
        if amount == 0:
            return
    state.get_player(player_id).cents += amount
    if publish is not None:
        publish(CoinsGained(player_id=player_id, cents=amount, reason=reason))


def draw_cards(
    deck: DeckDraw,
    count: int,
    player_id: PlayerId,
    source: str,
    receive: Callable[[CardRef], object],
    publish: Callable[[Event], object] | None,
) -> DrawResult:
    result = deck.draw(count)
    for card in result.cards:
        receive(card)
        if publish is not None:
            publish(CardDrawn(player_id=player_id, card_ref=card, source=source))
    return result
