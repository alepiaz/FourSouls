from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Optional

from foursouls.engine.continuation import (
    Complete,
    ExecutionFrame,
    InstructionOutcome,
    InterruptionResult,
    WaitForDecision,
)
from foursouls.engine.controlled_effects import damage_cap, player_max_hp
from foursouls.engine.dice import attack_roll_is_live
from foursouls.engine.events import (
    CardsWouldBeDrawn,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    DamageDealt,
    DamageOutcome,
    DamageUse,
    DamageWouldBeDealt,
    HpPaid,
    PreventionWouldBeGranted,
)
from foursouls.engine.monster_stats import monster_max_hp
from foursouls.engine.replacement import DamageReplacementResult
from foursouls.engine.target_resolver import TargetResolver
from foursouls.engine.zones import DiscardZone, SlotsZone
from foursouls.model.abilities import (
    AbilityInstance,
    AbilitySource,
    AllMonstersSelector,
    ModifyEventAmountEffect,
    PreventDamageOnRollEffect,
    PreventEventEffect,
)
from foursouls.model.decisions import BindingStage, DecisionResult
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import (
    CancellationScope,
    StackKind,
    StackMetadata,
)
from foursouls.model.target import (
    AnyTarget,
    ItemTarget,
    MonsterTarget,
    PlayerTarget,
    SoulTarget,
)
from foursouls.rulesets.common.resources import (
    commit_coin_loss,
    draw_cards,
    gain_cents,
    grant_prevention,
    lose_cents,
)

if TYPE_CHECKING:
    from foursouls.engine.deck_draw import DeckDraw
    from foursouls.engine.game_loop import Game
    from foursouls.engine.game_zones import GameZones
    from foursouls.engine.log import EventLog
    from foursouls.engine.printed_sequence import PrintedSequence
    from foursouls.engine.stack import Stack
    from foursouls.engine.zone_identity import ZoneIdentityRegistry
    from foursouls.model.combat_state import CombatState
    from foursouls.model.player_state import PlayerState


def _commit_player_damage(player: PlayerState, amount: int) -> int:
    if amount <= 0:
        return 0
    if player.prevent_damage_instances:
        player.prevent_damage_instances -= 1
        return 0
    cap = damage_cap(player)
    if cap > 0:
        amount = min(amount, cap)
    absorbed = min(player.prevent_damage, amount)
    player.prevent_damage -= absorbed
    dealt = amount - absorbed
    player.hp = max(0, player.hp - dealt)
    return dealt


def replace_damage(
    game: Game | None, proposal: DamageWouldBeDealt
) -> DamageReplacementResult:
    if proposal.amount <= 0:
        return DamageReplacementResult(proposal.amount, 0, False, ())
    if game is None:
        return DamageReplacementResult(proposal.amount, proposal.amount, False, ())
    game.log.append(proposal)
    return game.replacements.apply_damage(proposal, game)


def replacement_use(ability: AbilityInstance) -> DamageUse | None:
    """Describe a damage replacement by the shield kind the preview lists."""
    for effect in ability.definition.effects:
        if isinstance(effect, PreventEventEffect):
            kind, amount = "prevent", 0
        elif isinstance(effect, PreventDamageOnRollEffect):
            kind, amount = "prevent_on_roll", effect.face
        elif isinstance(effect, ModifyEventAmountEffect):
            kind, amount = "modify", effect.delta
        else:
            continue
        return DamageUse(kind, amount, ability.source.card_ref)
    return None


def _replacement_uses(replaced: DamageReplacementResult) -> Iterator[DamageUse]:
    abilities = {ability.instance_id: ability for ability in replaced.applied_abilities}
    shields = iter(replaced.shield_uses)
    for key in replaced.applied_ability_ids:
        ability = abilities.get(key)
        if ability is None:  # a shield or a cap has no ability of its own
            yield next(shields)
        elif (use := replacement_use(ability)) is not None:
            yield use


def _commit_uses(
    recipient: PlayerState | MonsterInPlay,
    amount: int,
    dealt: int,
    before: tuple[int, int],
) -> Iterator[DamageUse]:
    """Describe the shields and cap that the commit itself applied."""
    pool, instances = before
    if spent := instances - recipient.prevent_damage_instances:
        yield DamageUse("whole_damage_shield", spent)
        return
    absorbed = pool - recipient.prevent_damage
    if amount - absorbed > dealt:  # the cap applies before the pool
        yield DamageUse("damage_cap", dealt + absorbed)
    if absorbed:
        yield DamageUse("shield", absorbed)


def commit_with_outcome(
    game: Game | None,
    proposal: DamageWouldBeDealt,
    replaced: DamageReplacementResult,
    recipient: PlayerState | MonsterInPlay,
    commit: Callable[[int], int],
    *,
    target_zone_entry_id: str | None = None,
    origin_ref: CardRef | None = None,
    source_zone: str | None = None,
) -> int:
    """Commit replaced damage to ``recipient`` and log its outcome.

    The outcome is appended without dispatch, before ``DamageDealt``.
    ``origin_ref`` names the source card when the proposal records none.
    """
    before = (recipient.prevent_damage, recipient.prevent_damage_instances)
    dealt = commit(replaced.amount)
    attempted = replaced.original_amount
    if game is None or attempted <= 0:
        return dealt
    used = (
        *_replacement_uses(replaced),
        *_commit_uses(recipient, replaced.amount, dealt, before),
    )
    game.log.append(
        DamageOutcome(
            source_player_id=proposal.source_player_id,
            source_monster_slot=proposal.source_monster_slot,
            target_player_id=proposal.target_player_id,
            target_monster_slot=proposal.target_monster_slot,
            reason=proposal.reason,
            damage_type=proposal.damage_type,
            attempted=attempted,
            prevented=max(0, attempted - replaced.amount) + replaced.amount - dealt,
            committed=dealt,
            used=used,
            source_card_ref=proposal.source_card_ref or origin_ref,
            target_card_ref=proposal.target_card_ref,
            target_zone_entry_id=target_zone_entry_id,
            source_zone=source_zone,
        )
    )
    return dealt


def emit_committed_damage(
    game: Game | None,
    proposal: DamageWouldBeDealt,
    amount: int,
    *,
    target_zone_entry_id: str | None = None,
) -> None:
    if game is not None and amount > 0:
        game.emit(
            DamageDealt(
                source_player_id=proposal.source_player_id,
                source_monster_slot=proposal.source_monster_slot,
                target_player_id=proposal.target_player_id,
                target_monster_slot=proposal.target_monster_slot,
                amount=amount,
                reason=proposal.reason,
                damage_type=proposal.damage_type,
                source_card_ref=proposal.source_card_ref,
                target_card_ref=proposal.target_card_ref,
                target_zone_entry_id=target_zone_entry_id,
            )
        )


@dataclass(slots=True)
class DrawLoot1Effect:
    """Draw 1 card from the loot deck into the target player's hand."""

    player_id: PlayerId
    loot_deck: DeckDraw
    log: Optional[EventLog] = field(default=None)

    game: Game | None = None
    count: int = 1
    source: str = "loot_deck"

    def validate(self, ctx: GameState) -> bool:
        return self.loot_deck.available()

    def resource_proposal(self) -> tuple[CardsWouldBeDrawn, PlayerId] | None:
        if self.game is not None:
            return CardsWouldBeDrawn(
                self.player_id, self.count, self.source
            ), self.player_id
        return None

    def commit_resource(self, ctx: GameState, amount: int) -> None:
        draw_cards(
            self.loot_deck,
            amount,
            self.player_id,
            self.source,
            ctx.get_player(self.player_id).hand.append,
            self.log.append if self.log is not None else None,
            game=self.game,
            replacements_applied=True,
        )

    def apply(self, ctx: GameState) -> None:
        draw_cards(
            self.loot_deck,
            self.count,
            self.player_id,
            self.source,
            ctx.get_player(self.player_id).hand.append,
            self.log.append if self.log is not None else None,
            game=self.game,
        )


@dataclass(slots=True)
class GainCentsEffect:
    """Player gains a fixed number of cents."""

    player_id: PlayerId
    amount: int
    log: EventLog | None = None
    game: Game | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def resource_proposal(self) -> tuple[CoinsWouldBeGained, PlayerId] | None:
        if self.game is not None and self.amount > 0:
            return CoinsWouldBeGained(
                self.player_id, self.amount, "ability"
            ), self.player_id
        return None

    def commit_resource(self, ctx: GameState, amount: int) -> None:
        if amount:
            gain_cents(
                ctx,
                self.player_id,
                amount,
                "ability",
                self.log.append if self.log is not None else None,
                game=self.game,
                replacements_applied=True,
            )

    def apply(self, ctx: GameState) -> None:
        gain_cents(
            ctx,
            self.player_id,
            self.amount,
            "ability",
            self.log.append if self.log is not None else None,
            game=self.game,
        )


@dataclass(frozen=True, slots=True)
class LoseCentsEffect:
    """A player loses up to a fixed number of cents, as many as they have."""

    player_id: PlayerId
    amount: int
    game: Game

    def validate(self, ctx: GameState) -> bool:
        return True

    def resource_proposal(self) -> tuple[CoinsWouldBeLost, PlayerId]:
        return CoinsWouldBeLost(self.player_id, self.amount, "ability"), self.player_id

    def commit_resource(self, ctx: GameState, amount: int) -> None:
        commit_coin_loss(self.game, self.player_id, amount, "ability")

    def apply(self, ctx: GameState) -> None:
        lose_cents(self.game, self.player_id, self.amount, "ability")


@dataclass(slots=True)
class HealEffect:
    player_id: PlayerId
    amount: int

    def validate(self, ctx: GameState) -> bool:
        return ctx.get_player(self.player_id).is_alive()

    def apply(self, ctx: GameState) -> None:
        player = ctx.get_player(self.player_id)
        player.hp = min(player_max_hp(player), player.hp + self.amount)


@dataclass(frozen=True, slots=True)
class PayHpEffect:
    """Pay HP while an ability resolves. It is not damage, so nothing prevents it."""

    player_id: PlayerId
    amount: int
    game: Game

    def validate(self, ctx: GameState) -> bool:
        return ctx.get_player(self.player_id).hp >= self.amount

    def apply(self, ctx: GameState) -> None:
        ctx.get_player(self.player_id).hp -= self.amount
        self.game.log.append(HpPaid(self.player_id, self.amount))


@dataclass(frozen=True, slots=True)
class KillPlayerEffect:
    player_id: PlayerId

    def validate(self, ctx: GameState) -> bool:
        return ctx.get_player(self.player_id).is_alive()

    def apply(self, ctx: GameState) -> None:
        ctx.get_player(self.player_id).hp = 0


@dataclass(slots=True)
class DealDamageEffect:
    """Deal damage to a player, reducing their HP (minimum 0)."""

    player_id: PlayerId
    amount: int
    damage_type: str = "ability"  # "combat" | "ability"
    game: Game | None = None
    controller_id: PlayerId | None = None
    source_card_ref: CardRef | None = None
    # Names the outcome's source when the proposal records none.
    origin_ref: CardRef | None = None
    # The source card's zone, so a monster's ability is not shown as the
    # controller's card.
    source_zone: str | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def apply(self, ctx: GameState) -> None:
        proposal = self.damage_proposal()
        self.commit_damage(ctx, proposal, replace_damage(self.game, proposal))

    def damage_proposal(self) -> DamageWouldBeDealt:
        return DamageWouldBeDealt(
            self.controller_id,
            None,
            self.player_id,
            None,
            self.amount,
            "ability_damage",
            damage_type=self.damage_type,
            source_card_ref=self.source_card_ref,
        )

    def commit_damage(
        self,
        ctx: GameState,
        proposal: DamageWouldBeDealt,
        replaced: DamageReplacementResult,
    ) -> None:
        player = ctx.get_player(self.player_id)
        commit = partial(_commit_player_damage, player)
        dealt = commit_with_outcome(
            self.game,
            proposal,
            replaced,
            player,
            commit,
            origin_ref=self.origin_ref,
            source_zone=self.source_zone,
        )
        emit_committed_damage(self.game, proposal, dealt)


@dataclass(slots=True)
class DealDamageToMonsterEffect:
    """Deal damage to a monster in a given slot."""

    slot_index: int
    amount: int
    monster_slots: object  # SlotsZone[MonsterInPlay]
    damage_type: str = "ability"  # "combat" | "ability"
    target: MonsterTarget | None = None
    game: Game | None = None
    controller_id: PlayerId | None = None
    source_card_ref: CardRef | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return (self.target or MonsterTarget(self.slot_index)).matches(
            self.monster_slots.get(self.slot_index)
        )

    def apply(self, ctx: GameState) -> None:
        if self.validate(ctx):
            proposal = self.damage_proposal()
            self.commit_damage(ctx, proposal, replace_damage(self.game, proposal))

    def damage_proposal(self) -> DamageWouldBeDealt:
        monster = self.monster_slots.get(self.slot_index)  # type: ignore[union-attr]
        return DamageWouldBeDealt(
            self.controller_id,
            None,
            None,
            self.slot_index,
            self.amount,
            "ability_damage",
            damage_type=self.damage_type,
            source_card_ref=self.source_card_ref,
            target_card_ref=monster.card_ref,
        )

    def commit_damage(
        self,
        ctx: GameState,
        proposal: DamageWouldBeDealt,
        replaced: DamageReplacementResult,
    ) -> None:
        if self.validate(ctx):
            monster = self.monster_slots.get(self.slot_index)  # type: ignore[union-attr]
            damage = commit_with_outcome(
                self.game,
                proposal,
                replaced,
                monster,
                monster.take_damage,
                target_zone_entry_id=monster.zone_entry_id,
            )
            emit_committed_damage(
                self.game, proposal, damage, target_zone_entry_id=monster.zone_entry_id
            )


@dataclass(slots=True)
class QueueAbilityDamageEffect:
    """Put damage onto the stack when its originating instruction resolves."""

    game: Game
    controller_id: PlayerId
    metadata: StackMetadata
    damage: DealDamageEffect | DealDamageToMonsterEffect
    label: str = "AbilityDamage"

    def validate(self, ctx: GameState) -> bool:
        return self.damage.validate(ctx)

    def apply(self, ctx: GameState) -> None:
        if self.damage.amount <= 0 or not self.damage.validate(ctx):
            return
        self.game.push_to_stack(
            controller_id=self.controller_id,
            metadata=self.metadata,
            effect=self.damage,
            label=self.label,
        )


@dataclass(slots=True)
class PreventDamageEffect:
    """Add a damage prevention shield to a player."""

    player_id: PlayerId
    amount: int

    game: Game | None = None
    entire_instance: bool = False
    single_instance: bool = False

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def apply(self, ctx: GameState) -> None:
        self._grant(ctx, self.amount, replace_amount=True)

    def resource_proposal(self) -> tuple[PreventionWouldBeGranted, PlayerId] | None:
        if self.game is None:
            return None
        return (
            PreventionWouldBeGranted(
                PlayerTarget(self.player_id),
                self.amount,
                self.entire_instance,
                self.single_instance,
            ),
            self.player_id,
        )

    def commit_resource(self, ctx: GameState, amount: int) -> None:
        self._grant(ctx, amount, replace_amount=False)

    def _grant(self, ctx: GameState, amount: int, *, replace_amount: bool) -> None:
        grant_prevention(
            ctx.get_player(self.player_id),
            PlayerTarget(self.player_id),
            amount,
            self.game,
            entire_instance=self.entire_instance,
            single_instance=self.single_instance,
            replace_amount=replace_amount,
        )


@dataclass(slots=True)
class ForceEndTurnEffect:
    game: Game

    def validate(self, ctx: GameState) -> bool:
        return not self.game.end_cleanup_pending

    def apply(self, ctx: GameState) -> None:
        from foursouls.rulesets.common.turn import force_end_turn

        force_end_turn(self.game)


@dataclass(slots=True)
class ScheduleTurnEffect:
    player_id: PlayerId
    skip: bool

    def validate(self, ctx: GameState) -> bool:
        return self.player_id in ctx.players

    def apply(self, ctx: GameState) -> None:
        if self.skip:
            ctx.skip_next_turn(self.player_id)
        else:
            ctx.add_extra_turn(self.player_id)


@dataclass(slots=True)
class ResetAttackEffect:
    """Grant the active player one additional attack this turn."""

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def apply(self, ctx: GameState) -> None:
        ctx.turn_flags.grant_attack()


@dataclass(slots=True)
class GrantDeckAttackEffect:
    """Grant a separate additional attack restricted to the monster deck."""

    required: bool = False

    def validate(self, ctx: GameState) -> bool:
        return True

    def apply(self, ctx: GameState) -> None:
        if self.required:
            ctx.turn_flags.forced_deck_attacks += 1
        else:
            ctx.turn_flags.optional_deck_attacks += 1


def _each_player_order(
    ctx: GameState, controller_id: PlayerId | None
) -> list[PlayerId]:
    """Each starts with the ability controller, or active seat for game effects."""
    first = ctx.active_player_id if controller_id is None else controller_id
    order = ctx.turn_order
    index = order.index(first)
    return order[index:] + order[:index]


@dataclass(slots=True)
class AllPlayersGainCentsEffect:
    """Each player in turn order gains a fixed number of cents."""

    amount: int
    log: EventLog | None = None
    game: Game | None = None
    controller_id: PlayerId | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def resource_effects(self, ctx: GameState):
        return (
            GainCentsEffect(pid, self.amount, self.log, self.game)
            for pid in _each_player_order(ctx, self.controller_id)
        )

    def apply(self, ctx: GameState) -> None:
        for effect in self.resource_effects(ctx):
            effect.apply(ctx)


@dataclass(slots=True)
class AllPlayersTakeDamageEffect:
    """Put one damage instance per player on the stack, first recipient on top.

    A card that "deals" the damage is its source, as ``dealer``. Without one the
    players "take" it, so its source is the game and not the card.
    """

    amount: int
    game: Game
    controller_id: PlayerId
    metadata: StackMetadata
    label: str = "AbilityDamage"
    dealer: AbilitySource | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def apply(self, ctx: GameState) -> None:
        for pid in reversed(_each_player_order(ctx, self.controller_id)):
            damage = DealDamageEffect(
                pid,
                self.amount,
                game=self.game,
                controller_id=self.controller_id if self.dealer else None,
                source_card_ref=self.dealer.card_ref if self.dealer else None,
                origin_ref=self.metadata.source_ref,
                source_zone=self.dealer.zone if self.dealer else None,
            )
            QueueAbilityDamageEffect(
                self.game, self.controller_id, self.metadata, damage, self.label
            ).apply(ctx)


@dataclass(slots=True)
class AllPlayersDrawLootEffect:
    """Each player in turn order draws n loot cards."""

    count: int
    loot_deck: DeckDraw
    log: Optional[EventLog] = field(default=None)

    game: Game | None = None
    controller_id: PlayerId | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def resource_effects(self, ctx: GameState):
        return (
            DrawLoot1Effect(
                pid, self.loot_deck, self.log, self.game, self.count, "loot_rune"
            )
            for pid in _each_player_order(ctx, self.controller_id)
        )

    def apply(self, ctx: GameState) -> None:
        for effect in self.resource_effects(ctx):
            effect.apply(ctx)


@dataclass(slots=True)
class CombatMissDamageEffect:
    """Resolve positive miss damage while the original engagement is live."""

    game: Game
    combat: CombatState
    amount: int
    roll: int
    # The evasion the finalized roll was compared with.
    required_roll: int | None = None
    damage_dealt: int = field(default=0, init=False)

    @property
    def attacker_id(self) -> PlayerId:
        return self.combat.attacker_id

    def validate(self, ctx: GameState) -> bool:
        return ctx is self.game.state and attack_roll_is_live(self.game, self.combat)

    def apply(self, ctx: GameState) -> None:
        proposal = self.damage_proposal()
        self.commit_damage(ctx, proposal, replace_damage(self.game, proposal))

    def damage_proposal(self) -> DamageWouldBeDealt:
        return DamageWouldBeDealt(
            source_player_id=None,
            source_monster_slot=self.combat.defender_slot,
            target_player_id=self.attacker_id,
            target_monster_slot=None,
            amount=self.amount,
            reason="combat_miss",
            roll=self.roll,
            source_card_ref=self.combat.monster_ref,
        )

    def commit_damage(
        self,
        ctx: GameState,
        proposal: DamageWouldBeDealt,
        replaced: DamageReplacementResult,
    ) -> None:
        player = ctx.get_player(self.attacker_id)
        commit = partial(_commit_player_damage, player)
        self.damage_dealt = commit_with_outcome(
            self.game, proposal, replaced, player, commit
        )


@dataclass(slots=True)
class ModifyMonsterAttackEffect:
    monster_slots: object
    slot_index: int
    monster: object
    amount: int

    def validate(self, ctx: GameState) -> bool:
        return (
            self.monster_slots.get(self.slot_index) is self.monster
            and self.monster.is_alive()
        )

    def apply(self, ctx: GameState) -> None:
        self.monster.attack_bonus += self.amount


@dataclass(slots=True)
class DestroySoulEffect:
    player_id: PlayerId
    card_ref: CardRef
    target: SoulTarget | None = None
    zone_identities: ZoneIdentityRegistry | None = None
    on_remove: Callable[[CardRef], None] | None = None

    def validate(self, ctx: GameState) -> bool:
        return self.card_ref in ctx.get_player(self.player_id).souls and (
            self.target is None
            or self.target.zone_entry_id is None
            or self.zone_identities.matches(
                self.card_ref,
                zone="soul",
                target=self.target,
                zone_entry_id=self.target.zone_entry_id,
            )
        )

    def apply(self, ctx: GameState) -> None:
        if self.validate(ctx):
            ctx.get_player(self.player_id).souls.remove(self.card_ref)
            if self.on_remove is not None:
                self.on_remove(self.card_ref)


@dataclass(slots=True)
class DestroyMonsterEffect:
    monster_slots: object
    slot_index: int
    monster: object
    target: MonsterTarget | None = None

    def validate(self, ctx: GameState) -> bool:
        return (
            self.monster_slots.get(self.slot_index) is self.monster
            and (self.target is None or self.target.matches(self.monster))
            and self.monster.is_alive()
        )

    def apply(self, ctx: GameState) -> None:
        self.monster.current_hp = 0


@dataclass(slots=True)
class ModifyMonsterStatsEffect:
    monster_slots: object
    slot_index: int
    monster: object
    attack_delta: int = 0
    evade_delta: int = 0
    duration_manager: object = None
    zone_entry_id: str = ""
    expires_turn: int = 0
    target: MonsterTarget | None = None
    source: AbilitySource | None = None
    execution_stack_id: int | None = None

    def validate(self, ctx: GameState) -> bool:
        return (
            self.monster_slots.get(self.slot_index) is self.monster
            and (self.target is None or self.target.matches(self.monster))
            and self.monster.is_alive()
        )

    def apply(self, ctx: GameState) -> None:
        self.monster.attack_bonus += self.attack_delta
        self.monster.evade_bonus += self.evade_delta
        if self.duration_manager is not None:
            self.duration_manager.register_monster_stats(
                zone_entry_id=self.zone_entry_id,
                monster=self.monster,
                attack_delta=self.attack_delta,
                evade_delta=self.evade_delta,
                expires_turn=self.expires_turn,
                source=self.source,
                execution_stack_id=self.execution_stack_id,
            )


@dataclass(frozen=True, slots=True)
class ModifyMonsterGroupStatsEffect:
    modifiers: tuple[ModifyMonsterStatsEffect, ...]

    def validate(self, ctx: GameState) -> bool:
        return all(modifier.validate(ctx) for modifier in self.modifiers)

    def apply(self, ctx: GameState) -> None:
        for modifier in self.modifiers:
            modifier.apply(ctx)


@dataclass(slots=True)
class HealMonsterEffect:
    monster_slots: SlotsZone[MonsterInPlay]
    slot_index: int
    monster: MonsterInPlay | None
    amount: int
    target: MonsterTarget | None = None

    def validate(self, ctx: GameState) -> bool:
        # Death-prevention replacements heal from 0 HP while the same source
        # still occupies its slot.
        return (
            self.monster is not None
            and self.monster_slots.get(self.slot_index) is self.monster
            and (self.target is None or self.target.matches(self.monster))
        )

    def apply(self, ctx: GameState) -> None:
        if self.monster is None:
            return
        self.monster.current_hp = min(
            monster_max_hp(self.monster),
            self.monster.current_hp + self.amount,
        )


@dataclass(slots=True)
class PreventDamageToMonsterEffect:
    """Add a damage-prevention shield to a monster in a given slot."""

    slot_index: int
    amount: int
    monster_slots: object  # SlotsZone[MonsterInPlay]
    target: MonsterTarget | None = None

    game: Game | None = None
    entire_instance: bool = False
    single_instance: bool = False

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return (self.target or MonsterTarget(self.slot_index)).matches(
            self.monster_slots.get(self.slot_index)
        )

    def apply(self, ctx: GameState) -> None:
        self._grant(ctx, self.amount, replace_amount=True)

    def resource_proposal(self) -> tuple[PreventionWouldBeGranted, PlayerId] | None:
        if self.game is None:
            return None
        return (
            PreventionWouldBeGranted(
                self.target or MonsterTarget(self.slot_index),
                self.amount,
                self.entire_instance,
                self.single_instance,
            ),
            self.game.state.active_player_id,
        )

    def commit_resource(self, ctx: GameState, amount: int) -> None:
        self._grant(ctx, amount, replace_amount=False)

    def _grant(self, _ctx: GameState, amount: int, *, replace_amount: bool) -> None:
        monster = self.monster_slots.get(self.slot_index)  # type: ignore[union-attr]
        if (self.target or MonsterTarget(self.slot_index)).matches(monster):
            grant_prevention(
                monster,
                self.target or MonsterTarget(self.slot_index),
                amount,
                self.game,
                entire_instance=self.entire_instance,
                single_instance=self.single_instance,
                replace_amount=replace_amount,
            )


@dataclass(slots=True)
class CancelStackItemEffect:
    """
    Remove a specific item from the stack without resolving it.

    Used by Butter Bean (and similar cancel cards).  Fizzles if the
    target item has already resolved or been cancelled.
    """

    target_stack_id: int
    stack: Stack
    log: Optional[EventLog] = field(default=None)
    scope: CancellationScope = CancellationScope.ANY_ABILITY_OR_LOOT

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return self.stack.can_cancel(self.target_stack_id, self.scope)

    def apply(self, ctx: GameState) -> None:
        from foursouls.engine.events import StackItemCancelled
        from foursouls.rulesets.common.combat import (
            MonsterDeathEffect,
            PlayerDeathEffect,
        )

        item = self.stack.cancel(self.target_stack_id, self.scope)
        if item is None:
            return
        if item.metadata.holds_physical_card and isinstance(
            item.effect, PlayLootEffect
        ):
            item.effect.discard()
        elif item.metadata.kind is StackKind.MONSTER_EVENT and isinstance(
            item.effect, EventCardEffect
        ):
            item.effect.complete()
        elif isinstance(item.effect, (MonsterDeathEffect, PlayerDeathEffect)):
            item.effect.cancel(ctx)
        if self.log is not None:
            self.log.append(
                StackItemCancelled(stack_id=item.stack_id, label=item.label)
            )


def build_cancellation_effect(
    target: AnyTarget | None,
    stack: Stack,
    log: EventLog | None,
    scope: CancellationScope,
) -> CancelStackItemEffect:
    from foursouls.model.target import StackItemTarget

    if not isinstance(target, StackItemTarget) or not stack.can_cancel(
        target.stack_id, scope
    ):
        raise ValueError("invalid cancellation target")
    return CancelStackItemEffect(target.stack_id, stack, log, scope)


@dataclass(frozen=True, slots=True)
class NoOpEffect:
    """A printed Trinket has no one-shot effect before entering play."""

    def validate(self, ctx: GameState) -> bool:
        return True

    def apply(self, ctx: GameState) -> None:
        pass


def _discard_item_card(
    card: CardRef, treasure_discard: DiscardZone, zones: GameZones | None
) -> str:
    discard, zone = (
        zones.item_discard(card)
        if zones is not None
        else (treasure_discard, "treasure_discard")
    )
    discard.add(card)
    return zone


@dataclass(slots=True)
class PlayLootEffect:
    """
    Resolve a loot card, then discard it or put a Trinket into play.

    Cancellation and fizzle always discard the physical loot card.
    """

    card_ref: CardRef
    inner: Effect | PrintedSequence
    loot_discard: DiscardZone
    player_id: Optional[PlayerId] = field(default=None)
    log: Optional[EventLog] = field(default=None)
    is_trinket: bool = False
    game: Game | None = None

    def validate(self, ctx: GameState) -> bool:
        return self.inner.validate(ctx)

    def apply(self, ctx: GameState) -> None:
        self.inner.apply(ctx)
        self.complete()

    def complete(self) -> None:
        if self.is_trinket:
            if self.game is None or self.player_id is None:
                raise RuntimeError("trinket resolution requires a game and controller")
            from foursouls.rulesets.common.items import acquire_trinket

            acquire_trinket(self.game, self.player_id, self.card_ref)
        else:
            self.discard()

    def discard(self) -> None:
        from foursouls.engine.events import CardDiscarded

        self.loot_discard.add(self.card_ref)
        if self.log is not None and self.player_id is not None:
            card_name = str(self.card_ref.card_id or "unknown")
            self.log.append(
                CardDiscarded(
                    player_id=self.player_id,
                    card_id=self.card_ref.card_id,
                    card_name=card_name,
                    zone="loot_discard",
                )
            )


@dataclass(slots=True)
class EventCardEffect:
    """
    Wrapper for an event card's triggered ability.

    Apply the inner effect on resolution. Once the final ability resolves or
    is canceled, discard the event and restore the covered occupant or refill.
    """

    card_ref: CardRef
    slot_index: int
    inner: Effect | PrintedSequence
    monster_slots: object  # SlotsZone[MonsterInPlay]
    monster_discard: object  # DiscardZone[CardRef]
    on_uncover: object = None
    on_vacant: Optional[Callable[[int], None]] = None
    on_remove: Callable[[], None] | None = None
    ready_to_discard: Callable[[], bool] | None = None

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True  # event resolution never cancels

    def apply(self, ctx: GameState) -> None:
        if self.inner.validate(ctx):
            self.inner.apply(ctx)
        self.complete()

    def complete(self) -> None:
        if self.ready_to_discard is None or self.ready_to_discard():
            self.discard()

    def discard(self) -> None:
        occupant = self.monster_slots.get(self.slot_index)
        removed = occupant is not None and occupant.card_ref == self.card_ref
        if removed and self.on_remove is not None:
            self.on_remove()
        uncovered = self.monster_slots.remove_top(self.slot_index) if removed else None
        if self.card_ref not in self.monster_discard.cards:
            self.monster_discard.add(self.card_ref)
        if uncovered is not None:
            if self.on_uncover is not None:
                self.on_uncover(uncovered)
        elif removed and self.on_vacant is not None:
            self.on_vacant(self.slot_index)


@dataclass(slots=True)
class GrantExtraLootPlayEffect:
    """Grant the controlling player one additional loot play this turn."""

    player_id: PlayerId

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True  # cost already paid; cannot fizzle

    def apply(self, ctx: GameState) -> None:
        pid = str(self.player_id)
        grants = ctx.turn_flags.extra_loot_plays
        grants[pid] = grants.get(pid, 0) + 1


@dataclass(slots=True)
class AoDamageEffect:
    """Put one damage instance per living monster and per player on the stack.

    The monsters take their damage first, in the order the ability's controller
    chooses, then the players in turn order from the controller. The resolving
    card deals the damage, so it is the source.
    """

    amount: int
    game: Game

    def validate(self, ctx: GameState) -> bool:  # noqa: ARG002
        return True

    def run_instruction(
        self, frame: ExecutionFrame, key: str, response: InterruptionResult | None
    ) -> InstructionOutcome:
        """Ask for the next monster while the order is open, then stack the damage."""
        context = frame.context
        stage = BindingStage.RESOLUTION
        monsters = (
            TargetResolver(self.game.zone_identities)
            .resolve(AllMonstersSelector(stage=stage), context, self.game, stage=stage)
            .selected
        )
        chosen = tuple(
            entry.result.target
            for entry in frame.received
            if entry.cursor == frame.cursor
            and isinstance(entry.result, DecisionResult)
            and isinstance(entry.result.target, MonsterTarget)
        )
        remaining = tuple(
            target
            for target in monsters
            if isinstance(target, MonsterTarget) and target not in chosen
        )
        if len(remaining) > 1:
            decision = self.game.ability_engine.resolution_options(
                context, context.controller_id, frame.stack_id, remaining
            )
            return WaitForDecision(decision, resume=self.run_instruction)
        self._stack_damage(frame, (*chosen, *remaining))
        return Complete(True)

    def _stack_damage(
        self, frame: ExecutionFrame, monsters: tuple[MonsterTarget, ...]
    ) -> None:
        """Push in reverse, so the first recipient ends on top of the stack."""
        if self.game.zones is None:
            raise RuntimeError("group damage requires game zones")
        ctx = self.game.state
        controller_id = frame.context.controller_id
        source = frame.context.source
        metadata = StackMetadata(
            StackKind.ABILITY_DAMAGE,
            frame.metadata.source_kind,
            source.card_ref,
            zone_entry_id=source.zone_entry_id,
        )
        damages: list[DealDamageEffect | DealDamageToMonsterEffect] = [
            DealDamageToMonsterEffect(
                target.slot_index,
                self.amount,
                self.game.zones.monster_slots,
                target=target,
                game=self.game,
                controller_id=controller_id,
                source_card_ref=source.card_ref,
            )
            for target in monsters
        ]
        damages.extend(
            DealDamageEffect(
                pid,
                self.amount,
                game=self.game,
                controller_id=controller_id,
                source_card_ref=source.card_ref,
            )
            for pid in _each_player_order(ctx, controller_id)
        )
        for damage in reversed(damages):
            QueueAbilityDamageEffect(self.game, controller_id, metadata, damage).apply(
                ctx
            )


@dataclass(slots=True)
class TreasureActivateEffect:
    """Wrapper that resolves a treasure item's tap effect.

    On resolution:
      1. Apply inner effect (if it validates).
      2. If is_one_use, remove the item and return it to its original discard.
    """

    player_id: PlayerId
    instance_id: InstanceId
    inner: Effect
    is_one_use: bool
    treasure_discard: DiscardZone
    log: Optional[EventLog] = field(default=None)
    on_remove: Callable[[CardRef], None] | None = None
    source_entry_id: str | None = None
    zone_identities: ZoneIdentityRegistry | None = None
    zones: GameZones | None = None

    def validate(self, ctx: GameState) -> bool:
        return self.inner.validate(ctx)

    def apply(self, ctx: GameState) -> None:
        from foursouls.engine.events import CardDiscarded

        self.inner.apply(ctx)
        if self.is_one_use:
            player = ctx.get_player(self.player_id)
            item = next(
                (i for i in player.items if i.card_ref.instance_id == self.instance_id),
                None,
            )
            if item is not None and (
                self.source_entry_id is None
                or self.zone_identities.matches(
                    item.card_ref,
                    zone="item",
                    target=ItemTarget(
                        self.player_id, item.card_ref, self.source_entry_id
                    ),
                    zone_entry_id=self.source_entry_id,
                )
            ):
                player.items.remove(item)
                if self.on_remove is not None:
                    self.on_remove(item.card_ref)
                zone = _discard_item_card(
                    item.card_ref, self.treasure_discard, self.zones
                )
                if self.log is not None:
                    self.log.append(
                        CardDiscarded(
                            player_id=self.player_id,
                            card_id=item.card_ref.card_id,
                            card_name=str(item.card_ref.card_id or "unknown"),
                            zone=zone,
                        )
                    )


@dataclass(slots=True)
class DestroyItemEffect:
    player_id: PlayerId
    card_ref: CardRef
    treasure_discard: DiscardZone
    target: ItemTarget | None = None
    zone_identities: ZoneIdentityRegistry | None = None
    on_remove: Callable[[CardRef], None] | None = None
    log: EventLog | None = None
    zones: GameZones | None = None

    def _target(self, ctx: GameState):
        if self.target is not None and self.target.zone_entry_id is not None:
            if not self.zone_identities.matches(
                self.card_ref,
                zone="item",
                target=self.target,
                zone_entry_id=self.target.zone_entry_id,
            ):
                return None
        return next(
            (
                item
                for item in ctx.get_player(self.player_id).items
                if item.card_ref == self.card_ref and not item.eternal
            ),
            None,
        )

    def validate(self, ctx: GameState) -> bool:
        return self._target(ctx) is not None

    def apply(self, ctx: GameState) -> None:
        item = self._target(ctx)
        if item is not None:
            ctx.get_player(self.player_id).items.remove(item)
            if self.on_remove is not None:
                self.on_remove(item.card_ref)
            zone = _discard_item_card(item.card_ref, self.treasure_discard, self.zones)
            if self.log is not None:
                from foursouls.engine.events import CardDiscarded

                self.log.append(
                    CardDiscarded(
                        player_id=self.player_id,
                        card_id=item.card_ref.card_id,
                        card_name=str(item.card_ref.card_id),
                        zone=zone,
                    )
                )


@dataclass(slots=True)
class ForceAttackEffect:
    slot_index: int
    card_ref: CardRef
    monster_slots: object
    target: MonsterTarget | None = None

    def validate(self, ctx: GameState) -> bool:
        monster = self.monster_slots.get(self.slot_index)
        return (
            ctx.get_player(ctx.active_player_id).is_alive()
            and monster is not None
            and monster.card_ref == self.card_ref
            and (self.target is None or self.target.matches(monster))
            and not monster.is_event
            and monster.is_alive()
        )

    def apply(self, ctx: GameState) -> None:
        ctx.turn_flags.forced_attack_slot = self.slot_index
        ctx.turn_flags.forced_attack_card = self.card_ref
        ctx.turn_flags.forced_attack_entry_id = (
            self.target.zone_entry_id if self.target else None
        )
