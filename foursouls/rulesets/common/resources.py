from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from foursouls.engine.deck_draw import DeckDraw, DrawResult
from foursouls.engine.events import (
    CappedPreventionGranted,
    CardDrawn,
    CardsWouldBeDrawn,
    CardWouldBeDestroyed,
    CoinsGained,
    CoinsLost,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    DestructionCommitted,
    Event,
    PreventionGranted,
    PreventionWouldBeGranted,
)
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.target import MonsterTarget, PlayerTarget
from foursouls.rulesets.common.bonus_souls import claim_bonus_souls

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.stack import StackItem


def gain_cents(
    state: GameState,
    player_id: PlayerId,
    amount: int,
    reason: str,
    publish: Callable[[Event], object] | None,
    *,
    game: Game | None = None,
    replacements_applied: bool = False,
) -> None:
    if game is not None and amount > 0 and not replacements_applied:
        proposal = CoinsWouldBeGained(player_id, amount, reason)
        amount = game.replacements.apply_coin_gain(proposal, game)
        if amount == 0:
            return
    state.get_player(player_id).cents += amount
    if publish is not None:
        publish(CoinsGained(player_id=player_id, cents=amount, reason=reason))
    if game is not None and amount > 0:
        claim_bonus_souls(game, player_id)


def lose_cents(game: Game, player_id: PlayerId, amount: int, reason: str) -> int:
    amount = game.replacements.apply_amount(
        CoinsWouldBeLost(player_id, amount, reason), game
    ).amount
    return commit_coin_loss(game, player_id, amount, reason)


def commit_coin_loss(game: Game, player_id: PlayerId, amount: int, reason: str) -> int:
    player = game.state.get_player(player_id)
    lost = min(amount, player.cents)
    if lost:
        player.cents -= lost
        game.emit(CoinsLost(player_id, lost, reason))
    return lost


def draw_cards(
    deck: DeckDraw,
    count: int,
    player_id: PlayerId,
    source: str,
    receive: Callable[[CardRef], object],
    publish: Callable[[Event], object] | None,
    *,
    game: Game | None = None,
    replacements_applied: bool = False,
) -> DrawResult:
    if game is not None and not replacements_applied:
        count = game.replacements.apply_amount(
            CardsWouldBeDrawn(player_id, count, source), game
        ).amount
    result = deck.draw(count)
    for card in result.cards:
        receive(card)
        if publish is not None:
            publish(CardDrawn(player_id=player_id, card_ref=card, source=source))
        if game is not None:
            claim_bonus_souls(game, player_id)
    return result


def grant_prevention(
    recipient: PlayerState | MonsterInPlay,
    target: PlayerTarget | MonsterTarget,
    amount: int,
    game: Game | None,
    *,
    entire_instance: bool = False,
    single_instance: bool = False,
    replace_amount: bool = True,
) -> None:
    if game is not None and replace_amount:
        proposal = PreventionWouldBeGranted(
            target, amount, entire_instance, single_instance
        )
        amount = game.replacements.apply_amount(proposal, game).amount
    if single_instance:
        if amount:
            recipient.capped_shields.append(amount)
            if game is not None:
                game.emit(CappedPreventionGranted(target, amount))
        return
    if entire_instance:
        recipient.prevent_damage_instances += amount
    else:
        recipient.prevent_damage += amount
    if game is not None and amount:
        game.emit(PreventionGranted(target, amount, entire_instance))


@dataclass(frozen=True, slots=True)
class Destruction:
    game: Game
    card: CardRef
    operation: Effect
    owner: PlayerId

    def validate(self, ctx: GameState) -> bool:
        return self.operation.validate(ctx)

    def apply(self, ctx: GameState) -> bool:
        proposal = CardWouldBeDestroyed(self.card)
        return self.commit_resource(
            ctx, self.game.replacements.apply_amount(proposal, self.game).amount
        )

    def resource_proposal(self) -> tuple[CardWouldBeDestroyed, PlayerId]:
        return CardWouldBeDestroyed(self.card), self.owner

    def commit_resource(self, ctx: GameState, amount: int) -> bool:
        if amount and self.operation.validate(ctx):
            self.operation.apply(ctx)
            self.game.emit(DestructionCommitted(self.card))
            return True
        return False


def prepare_resource_resolution(item: StackItem, game: Game) -> StackItem:
    from foursouls.rulesets.common.effects import (
        EventCardEffect,
        PlayLootEffect,
        TreasureActivateEffect,
    )

    wrapper = item.effect
    resource = (
        wrapper.inner
        if isinstance(wrapper, (PlayLootEffect, EventCardEffect))
        else wrapper
    )
    if isinstance(wrapper, TreasureActivateEffect) and not wrapper.is_one_use:
        resource = wrapper.inner
    prepared = _prepare_ordered_resource(resource, game)
    if prepared is None:
        return item
    sequence, context = prepared
    context = item.context or replace(context, controller_id=item.controller_id)
    if isinstance(wrapper, (PlayLootEffect, EventCardEffect)):
        return replace(item, context=context, effect=replace(wrapper, inner=sequence))
    return replace(item, context=context, effect=sequence)


def _prepare_ordered_resource(resource, game: Game):
    from foursouls.engine.replacement import (
        ReplaceableResource,
        ResourceBatch,
        ResourceBatchSequence,
        ResourceReplacementSequence,
        begin_resource_replacement,
    )

    if isinstance(resource, ResourceBatch):
        for effect in resource.resource_effects(game.state):
            ordered = begin_resource_replacement(effect, game)
            if ordered is not None:
                first = next(iter(ordered[0].candidates(game).values()))
                if isinstance(first, tuple):
                    return ResourceBatchSequence((), resource), first[1]
    if isinstance(resource, ReplaceableResource) and resource.validate(game.state):
        ordered = begin_resource_replacement(resource, game)
        if ordered is not None:
            progress, owner = ordered
            first = next(iter(progress.candidates(game).values()))
            if isinstance(first, tuple):
                return ResourceReplacementSequence(
                    (), resource, progress, owner
                ), first[1]
    return None
