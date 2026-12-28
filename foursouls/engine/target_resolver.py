from __future__ import annotations

from dataclasses import dataclass
from typing import get_args

from foursouls.engine.events import (
    CombatRollResult,
    DamageDealt,
    DeathPenaltyPaid,
    ItemActivated,
    ItemGiven,
    MonsterDied,
    MonsterRewardsGained,
    PlayerDied,
    RollFinalized,
)
from foursouls.engine.zone_identity import ZoneIdentityRegistry
from foursouls.model.abilities import (
    AbilityContext,
    ActivePlayerSelector,
    AllMonstersSelector,
    ChoiceSelector,
    ChosenDeckSelector,
    ChosenItemSelector,
    ChosenMonsterSelector,
    ChosenPlayerSelector,
    ChosenSoulSelector,
    ControllerSelector,
    RandomOtherPlayerSelector,
    SourceSelector,
    TargetSelectorDefinition,
    TriggeringPlayerSelector,
    TriggerTargetSelector,
)
from foursouls.model.decisions import BindingStage
from foursouls.model.piles import DeckKind, PileKind
from foursouls.model.refs import PlayerId
from foursouls.model.target import (
    AnyTarget,
    ItemTarget,
    MonsterTarget,
    PileTarget,
    PlayerTarget,
    RollTarget,
    SoulTarget,
)


class TargetResolutionError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class TargetResolution:
    selected: tuple[AnyTarget, ...] = ()
    candidates: tuple[AnyTarget, ...] = ()
    chooser_id: PlayerId | None = None

    @property
    def requires_choice(self) -> bool:
        return self.chooser_id is not None


class TargetResolver:
    def __init__(self, zone_identities: ZoneIdentityRegistry) -> None:
        self.zone_identities = zone_identities

    @staticmethod
    def binding_stage(selector: TargetSelectorDefinition) -> BindingStage:
        if isinstance(
            selector,
            (
                SourceSelector,
                ControllerSelector,
                ActivePlayerSelector,
                TriggerTargetSelector,
                TriggeringPlayerSelector,
            ),
        ):
            return BindingStage.CAPTURED
        if isinstance(selector, (ChoiceSelector, AllMonstersSelector)):
            return selector.stage
        return BindingStage.PRE_STACK

    def is_eligible(
        self, target: AnyTarget, game, *, allow_eternal_item: bool = False
    ) -> bool:
        """Validate a previously offered choice without binding or registering anything."""
        if isinstance(target, PlayerTarget):
            return target.player_id in game.state.turn_order
        if isinstance(target, RollTarget):
            from foursouls.engine.dice import pending_roll

            return pending_roll(game, target.stack_id) is not None
        if isinstance(target, PileTarget):
            return game.zones is not None and game.zones.has_top(target, game.rng)
        if isinstance(target, MonsterTarget):
            monster = (
                game.zones.monster_slots.get(target.slot_index)
                if game.zones is not None
                else None
            )
            return (
                target.zone_entry_id is not None
                and self.zone_identities.resolve(target.zone_entry_id) == target
                and monster is not None
                and target.matches(monster)
                and monster.is_alive()
            )
        if isinstance(target, ItemTarget):
            return self.is_live_item(target, game, allow_eternal=allow_eternal_item)
        if isinstance(target, SoulTarget):
            if (
                target.zone_entry_id is None
                or self.zone_identities.resolve(target.zone_entry_id) != target
            ):
                return False
            player = game.state.get_player(target.player_id)
            return target.card_ref in player.souls
        return False

    def is_live_item(
        self, target: ItemTarget, game, *, allow_eternal: bool = False
    ) -> bool:
        entry = target.zone_entry_id
        return (
            entry is not None
            and self.zone_identities.resolve(entry) == target
            and any(
                item.card_ref == target.card_ref and (allow_eternal or not item.eternal)
                for item in game.state.get_player(target.player_id).items
            )
        )

    def resolve(
        self,
        selector: TargetSelectorDefinition,
        context: AbilityContext,
        game,
        *,
        stage: BindingStage = BindingStage.PRE_STACK,
    ) -> TargetResolution:
        binding_stage = self.binding_stage(selector)
        if binding_stage not in (BindingStage.CAPTURED, stage):
            raise TargetResolutionError(f"selector binds at {binding_stage}")
        if isinstance(selector, SourceSelector):
            if context.source_target is not None:
                return TargetResolution(selected=(context.source_target,))
            source = self.zone_identities.active_source(
                context.source.card_ref, zone=context.source.zone
            )
            if source != context.source:
                raise TargetResolutionError("ability source is no longer active")
            target = self.zone_identities.resolve(context.source.zone_entry_id)
            if target is None:
                raise TargetResolutionError("ability source is no longer active")
            return TargetResolution(selected=(target,))

        if isinstance(selector, ControllerSelector):
            return TargetResolution(selected=(PlayerTarget(context.controller_id),))

        if isinstance(selector, ActivePlayerSelector):
            if context.active_player_id is None:
                raise TargetResolutionError(
                    "ability context has no captured active player"
                )
            return TargetResolution(selected=(PlayerTarget(context.active_player_id),))

        if isinstance(selector, TriggeringPlayerSelector):
            return TargetResolution(
                selected=(
                    PlayerTarget(
                        context.triggering_player_id or _triggering_player(context)
                    ),
                )
            )

        if isinstance(selector, TriggerTargetSelector):
            return TargetResolution(selected=(_trigger_target(context),))

        if isinstance(selector, RandomOtherPlayerSelector):
            candidates = [
                PlayerTarget(player_id)
                for player_id in game.state.turn_order
                if player_id != context.controller_id
            ]
            if not candidates:
                raise TargetResolutionError("no other player is available")
            return TargetResolution(selected=(game.rng.choice(candidates),))

        if isinstance(selector, ChosenPlayerSelector):
            return TargetResolution(
                candidates=tuple(
                    PlayerTarget(player_id) for player_id in game.state.turn_order
                ),
                chooser_id=context.controller_id,
            )

        if isinstance(selector, ChosenItemSelector):
            candidates = tuple(
                game.register_play_card("item", ItemTarget(player_id, item.card_ref))
                for player_id in game.state.turn_order
                for item in game.state.get_player(player_id).items
                if not item.eternal
            )
            return TargetResolution(
                candidates=candidates,
                chooser_id=context.controller_id,
            )

        if isinstance(selector, ChosenMonsterSelector):
            candidates = (
                ()
                if game.zones is None
                else tuple(
                    game.monster_target(index)
                    for index in game.zones.monster_slots.filled_indices()
                    if not game.zones.monster_slots.get(index).is_event
                    and game.zones.monster_slots.get(index).is_alive()
                )
            )
            return TargetResolution(
                candidates=candidates, chooser_id=context.controller_id
            )

        if isinstance(selector, ChosenSoulSelector):
            try:
                player_target = context.selected_targets[selector.player_target_index]
            except IndexError as exc:
                raise TargetResolutionError(
                    "chosen_soul requires a resolved player target"
                ) from exc
            if not isinstance(player_target, PlayerTarget):
                raise TargetResolutionError(
                    "chosen_soul player target is not a PlayerTarget"
                )
            player = game.state.get_player(player_target.player_id)
            return TargetResolution(
                candidates=tuple(
                    game.register_play_card(
                        "soul", SoulTarget(player_target.player_id, card_ref)
                    )
                    for card_ref in player.souls
                ),
                chooser_id=player_target.player_id,
            )

        if isinstance(selector, ChosenDeckSelector):
            return TargetResolution(
                candidates=pile_targets(game, "deck"), chooser_id=context.controller_id
            )

        if isinstance(selector, AllMonstersSelector):
            return TargetResolution(selected=self._all_monsters(game))

        raise TypeError(f"Unsupported selector: {type(selector).__name__}")

    @staticmethod
    def _all_monsters(game) -> tuple[MonsterTarget, ...]:
        if game.zones is None:
            raise TargetResolutionError("game zones are not initialized")
        slots = game.zones.monster_slots
        targets = []
        for index in slots.filled_indices():
            monster = slots.get(index)
            if monster is not None and not monster.is_event and monster.is_alive():
                targets.append(game.monster_target(index))
        return tuple(targets)


def pile_targets(game, pile: PileKind) -> tuple[PileTarget, ...]:
    """List the decks, or the discards, that have a top card."""
    if game.zones is None:
        return ()
    targets = (PileTarget(deck, pile) for deck in get_args(DeckKind))
    return tuple(target for target in targets if game.zones.has_top(target, game.rng))


def _triggering_player(context: AbilityContext) -> PlayerId:
    event = context.triggering_event
    if isinstance(event, (ItemActivated, DeathPenaltyPaid, PlayerDied)):
        return event.player_id
    if isinstance(event, CombatRollResult):
        return event.attacker_id
    if isinstance(event, RollFinalized):
        return event.roller
    if isinstance(event, (MonsterDied, MonsterRewardsGained)):
        return event.attacker_id
    if isinstance(event, DamageDealt) and event.source_player_id is not None:
        return event.source_player_id
    raise TargetResolutionError(
        f"{type(event).__name__} has no unambiguous triggering player"
    )


def _trigger_target(context: AbilityContext) -> AnyTarget:
    event = context.triggering_event
    if isinstance(event, ItemGiven):
        return ItemTarget(event.recipient_id, event.card_ref, event.zone_entry_id)
    if isinstance(event, DamageDealt):
        if event.target_player_id is not None:
            return PlayerTarget(event.target_player_id)
        if event.target_monster_slot is not None:
            if (
                event.target_card_ref is not None
                and event.target_zone_entry_id is not None
            ):
                return MonsterTarget(
                    event.target_monster_slot,
                    event.target_card_ref,
                    event.target_zone_entry_id,
                )
            raise TargetResolutionError(
                "monster damage event has no captured incarnation"
            )
    raise TargetResolutionError(f"{type(event).__name__} has no supported target")
