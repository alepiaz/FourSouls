"""Seat-bound, immutable snapshots for clients and fair policies."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.loot import _LOOT_REGISTRY, LootDef, item_abilities
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.engine import events as ev
from foursouls.engine.actions import _target_label
from foursouls.engine.controlled_effects import (
    damage_cap,
    hand_limit,
    player_attack,
    player_max_hp,
)
from foursouls.engine.decision_prompts import decision_prompt, decision_purpose
from foursouls.engine.dice import counted_value
from foursouls.engine.monster_stats import (
    arena_evasion_delta,
    monster_attack,
    monster_evasion,
    monster_max_hp,
)
from foursouls.model.abilities import LookAtDeckTopPermission
from foursouls.model.commands import (
    ActivateItem,
    ChooseTarget,
    Command,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import BindingStage, DecisionKind
from foursouls.model.phase import NextStep, Phase
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollView
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import (
    AnyTarget,
    MonsterTarget,
    PlayerTarget,
    TriggerOrderTarget,
)

if TYPE_CHECKING:
    from foursouls.cards.monsters import MonsterDef
    from foursouls.engine.game_loop import Game
    from foursouls.engine.game_zones import GameZones
    from foursouls.engine.stack import StackItem
    from foursouls.model.item_in_play import ItemInPlay
    from foursouls.model.monster_in_play import MonsterInPlay
    from foursouls.model.piles import DeckKind, PileKind
    from foursouls.model.player_state import PlayerState
    from foursouls.rulesets.common.choice_outcomes import (
        ChoiceOutcome,
        FaceTrigger,
        RevealedStats,
    )


DAMAGE_KINDS = (StackKind.COMBAT_DAMAGE, StackKind.ABILITY_DAMAGE)


@dataclass(frozen=True, slots=True)
class CardView:
    ref: CardRef
    name: str
    zone_entry_id: str | None = None
    charged: bool | None = None
    eternal: bool = False
    counters: tuple[tuple[str, int], ...] = ()
    instructions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlayerView:
    seat: PlayerId
    hp: int
    max_hp: int
    attack: int
    attack_bonus: int
    cents: int
    prevent_damage: int
    damage_cap: int
    hand_size: int
    hand_limit: int  # the most loot cards they keep at the end of their turn
    character: CardView | None
    items: tuple[CardView, ...]
    souls: tuple[CardView, ...]
    soul_total: int
    prevent_damage_instances: int = 0
    curses: tuple[CardView, ...] = ()
    capped_shields: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ModifierView:
    modifier_id: int
    attack_delta: int
    evade_delta: int
    expires_turn: int
    source: CardRef | None


@dataclass(frozen=True, slots=True)
class MonsterView:
    slot: int
    card: CardView
    hp: int
    max_hp: int
    attack: int
    evade: int
    attack_bonus: int
    evade_bonus: int
    prevent_damage: int
    reward: tuple[int, int, int, bool]
    is_event: bool
    covered: tuple[CardView, ...]
    modifiers: tuple[ModifierView, ...]
    prevent_damage_instances: int = 0
    reward_coin_roll: bool = False
    capped_shields: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class StackView:
    stack_id: int
    label: str
    controller: PlayerId
    kind: StackKind
    source_kind: StackSourceKind
    source: CardView | None
    ability: str | None
    targets: tuple[AnyTarget, ...]
    resolving: bool
    mode: str = ""  # the activation chosen on a card that offers several


@dataclass(frozen=True, slots=True)
class DecisionView:
    decision_id: int
    owner: PlayerId
    stage: BindingStage
    optional: bool
    kind: DecisionKind = DecisionKind.TARGET
    prompt: str = ""
    options: int = 0  # offered choices, without declining
    min_choices: int = 1  # 0 when it can be declined
    max_choices: int = 1  # an effect that takes several asks once for each
    purpose: str = ""  # see decision_purpose
    abilities: tuple[str, ...] = ()  # the ones to put in order, as offered
    outcomes: tuple[ChoiceOutcome, ...] = ()  # of each offered target, if known
    # The attack after each change that is offered to its die, with the bonuses.
    forecasts: tuple[CombatPreviewView, ...] = ()


@dataclass(frozen=True, slots=True)
class ActionView:
    key: str
    description: str
    command: Command
    source_id: InstanceId | None
    ability: str | None
    target_label: str
    ability_label: str = ""
    face_up_target: bool = False
    cost: int | None = None  # in cents, of a purchase


@dataclass(frozen=True, slots=True)
class PileView:
    name: str
    size: int
    discard: tuple[CardView, ...]
    private_top: CardView | None = None


@dataclass(frozen=True, slots=True)
class ShieldView:
    """A public shield, cap or replacement applicable to the expected damage."""

    kind: str
    amount: int
    source: CardView | None


@dataclass(frozen=True, slots=True)
class CombatPreviewView:
    """The live attack projected from the authoritative combat queries.

    ``damage`` is the amount before replacement; ``shields`` lists separately
    what could prevent or change it. ``roll`` is ``None`` until an attack die
    is pending; the outcome is provisional until that die is finalized.
    """

    attacker: PlayerId
    slot: int
    monster: CardView
    required_roll: int
    roll: int | None
    roll_stack_id: int | None
    is_hit: bool | None
    damage: int
    shields: tuple[ShieldView, ...]
    recipient_player: PlayerId | None = None  # None: the attacked monster
    finalized: bool = False  # the roll is final and its damage is on the stack


@dataclass(frozen=True, slots=True)
class Observation:
    viewer: PlayerId
    active: PlayerId
    priority: PlayerId
    acting: PlayerId
    turn: int
    phase: Phase
    game_over: bool
    players: tuple[PlayerView, ...]
    hand: tuple[CardView, ...]
    monsters: tuple[MonsterView, ...]
    shop: tuple[tuple[int, CardView], ...]
    piles: tuple[PileView, ...]
    revealed_monster: CardView | None
    stack: tuple[StackView, ...]
    rolls: tuple[RollView, ...]
    decision: DecisionView | None
    actions: tuple[ActionView, ...]
    events: tuple[ev.Event, ...]
    forced_deck_attack: bool
    combat_from_deck: bool
    retired: tuple[CardView, ...] = ()
    item_ballots: tuple[ev.ItemVoteCast, ...] = ()
    bonus_souls: tuple[CardView, ...] = ()
    retired_bonus_soul_count: int = 0
    combat_preview: CombatPreviewView | None = None
    # The same attack, and the value of each of ``rolls``, with the bonuses that a
    # die gets when it is final. ``combat_preview`` has the die as it was rolled.
    combat_forecast: CombatPreviewView | None = None
    counted_rolls: tuple[int, ...] = ()
    # What triggers if each of ``rolls`` becomes final as it is.
    roll_triggers: tuple[tuple[FaceTrigger, ...], ...] = ()
    # What follows if every player passes in a row, while the viewer can pass, and
    # whose turn is next when that is the end of a turn.
    next_step: NextStep | None = None
    next_turn: PlayerId | None = None
    loot_plays: int = 0  # that the viewer has left
    revealed_stats: RevealedStats | None = None  # None for an event


@dataclass(frozen=True, slots=True)
class HiddenDraw(ev.Event):
    player_id: PlayerId
    loot_reward: bool


@dataclass(frozen=True, slots=True)
class MonsterSurvived(ev.Event):
    """A monster would have died, and an ability kept it in play."""

    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class HiddenLootTransfer(ev.Event):
    giver_id: PlayerId
    recipient_id: PlayerId
    stolen: bool


@dataclass(frozen=True, slots=True)
class HiddenPileLook(ev.Event):
    player_id: PlayerId
    deck: DeckKind
    pile: PileKind
    count: int


# Deliberately enumerate public producers. New event types start private.
_PUBLIC_EVENTS = (
    ev.GameSetupCompleted,
    ev.TurnStarted,
    ev.TurnEnded,
    ev.ActivePlayerChanged,
    ev.PhaseChanged,
    ev.PriorityPassed,
    ev.AllPlayersPassed,
    ev.StackItemPushed,
    ev.StackItemResolved,
    ev.StackItemCancelled,
    ev.EffectFizzled,
    ev.LootPlayed,
    ev.CardDiscarded,
    ev.PileTopMoved,
    ev.ItemFound,
    ev.ItemVoteCast,
    ev.RewardDrawShortfall,
    ev.ItemActivated,
    ev.ItemGiven,
    ev.CharacterActivated,
    ev.PurchaseDeclared,
    ev.PurchaseFailed,
    ev.ShopBought,
    ev.CoinsGained,
    ev.CoinsLost,
    ev.DestructionCommitted,
    ev.PreventionGranted,
    ev.CappedPreventionGranted,
    ev.HpPaid,
    ev.CoinsSpent,
    ev.AttackDeclared,
    ev.CombatEntered,
    ev.MonsterEnteredActiveSlot,
    ev.EventEntered,
    ev.CombatRollResult,
    ev.DamageDealt,
    ev.DamageOutcome,
    ev.MonsterDied,
    MonsterSurvived,
    ev.MonsterRewardsGained,
    ev.PlayerDied,
    ev.SoulGranted,
    ev.DeathPenaltyPaid,
    ev.GameWon,
    ev.RollPlaced,
    ev.RollModified,
    ev.RollFinalized,
    ev.RollCancelled,
)


def _visible_events(
    source: Sequence[ev.Event], viewer: PlayerId
) -> tuple[ev.Event, ...]:
    events: list[ev.Event] = []
    for event in _with_survivors(source):
        if type(event) in _PUBLIC_EVENTS:
            events.append(event)
        elif isinstance(event, ev.CardDrawn):
            visible = (
                event.player_id == viewer or event.source == "monster_kill_treasure"
            )
            events.append(
                event
                if visible
                else HiddenDraw(event.player_id, event.source == "monster_kill_loot")
            )
        elif isinstance(event, ev.LootTransferred):
            giver, recipient = event.giver_id, event.recipient_id
            events.append(
                event
                if viewer in (giver, recipient)
                else HiddenLootTransfer(giver, recipient, event.stolen)
            )
        elif isinstance(event, ev.PileObserved):
            events.append(_visible_look(event, viewer))
        elif _visible_private_event(event, viewer):
            events.append(event)
    return tuple(events)


def _with_survivors(source: Sequence[ev.Event]) -> Iterator[ev.Event]:
    """Put a MonsterSurvived where a death was going to occur and did not."""
    for index, event in enumerate(source):
        if isinstance(event, ev.MonsterDeathWouldOccur) and not _goes_on(source, index):
            yield MonsterSurvived(event.card_ref)
        else:
            yield event


def _goes_on(source: Sequence[ev.Event], index: int) -> bool:
    """Say whether a death that would occur then went on the stack."""
    for event in source[index + 1 :]:
        if isinstance(event, ev.StackItemPushed) and event.label == "MonsterDeath":
            return True
        if isinstance(event, ev.MonsterDeathWouldOccur):
            break
    return False


def _visible_look(
    event: ev.PileObserved, viewer: PlayerId
) -> ev.PileObserved | HiddenPileLook:
    """Tell the others who looked and at how many cards, but not at which ones."""
    if event.viewer is None or event.viewer == viewer:
        return event
    return HiddenPileLook(event.viewer, event.deck, event.pile, len(event.cards))


def _visible_private_event(event: ev.Event, viewer: PlayerId) -> bool:
    if isinstance(event, ev.DecisionCompleted):
        return event.result.owner_id == viewer
    return isinstance(event, ev.HandObserved) and event.viewer == viewer


def coin_reward_text(coins: int, rolled: bool) -> str:
    if not rolled:
        return f"{coins}¢"
    return f"{coins}¢ + roll in cents" if coins else "roll for cents"


def _loot_card(
    ref: CardRef, name: str, incarnation: str | None, loot: LootDef
) -> CardView:
    rules = tuple(
        ability.model_dump_json(exclude_none=True, exclude_unset=True)
        for ability in loot.abilities
    )
    return CardView(
        ref,
        name,
        incarnation,
        instructions=tuple(filter(None, (loot.inspection_effect, *rules))),
    )


def _monster_card(
    ref: CardRef, name: str, incarnation: str | None, monster: MonsterDef
) -> CardView:
    rules = tuple(
        ability.model_dump_json(exclude_none=True, exclude_unset=True)
        for ability in monster.abilities
    )
    if monster.is_curse:
        return CardView(
            ref,
            name,
            incarnation,
            instructions=(
                "Curse: on entry, the active player chooses its controller.",
                "When its controller dies, put this curse in the monster discard.",
                *rules,
            ),
        )
    stats = f"Base HP {monster.base_hp}, ATK {monster.attack}, evasion {monster.evade}"
    coin_reward = coin_reward_text(monster.reward_coin, monster.reward_coin_roll)
    reward = (
        f"Reward preview: {coin_reward}, {monster.reward_loot} loot, "
        f"{monster.reward_treasure} treasure, {int(monster.has_soul)} soul"
    )
    return CardView(
        ref,
        name,
        incarnation,
        instructions=(stats, reward, monster.inspection_effect, *rules),
    )


def _card(ref: CardRef, incarnation: str | None = None) -> CardView:
    name = pretty_name(ref.card_id)
    if ref.card_id is None:
        return CardView(ref, name, incarnation)
    bonus = BONUS_SOUL_REGISTRY.get(ref.card_id)
    if bonus is not None:
        resource = {
            "cents": "cents",
            "hand_size": "loot cards in hand",
            "guppy_items": "controlled Guppy items",
        }[bonus.metric]
        return CardView(
            ref,
            name,
            incarnation,
            instructions=(
                f"First player with {bonus.threshold} or more {resource} gains this soul.",
                f"Soul value: {bonus.soul_value}",
            ),
        )
    loot = _LOOT_REGISTRY.get(ref.card_id)
    if loot is not None:
        return _loot_card(ref, name, incarnation, loot)
    monster = MONSTERS.get(ref.card_id)
    if monster is not None:
        return _monster_card(ref, name, incarnation, monster)
    treasure = TREASURE_REGISTRY.get(ref.card_id)
    if treasure is None:
        return CardView(ref, name, incarnation)
    return CardView(
        ref,
        treasure.name,
        incarnation,
        eternal=treasure.eternal,
        instructions=(
            treasure.tap_effect_description or "",
            *treasure.inspection_effects,
            *(
                f"{ability.ability_id} ({ability.mode.value}): "
                + ", ".join(cost.model_dump_json() for cost in ability.costs)
                + f" → {ability.inspection_effect}"
                for ability in treasure.activations
            ),
            *(
                ability.model_dump_json(exclude_none=True, exclude_unset=True)
                for ability in treasure.abilities
            ),
        ),
    )


def _controlled(game: Game, item: ItemInPlay, zone: str) -> CardView:
    source = game.zone_identities.active_source(item.card_ref, zone=zone)
    card = _card(item.card_ref, source.zone_entry_id if source else None)
    instructions = card.instructions
    if zone == "character":
        instructions = ("Tap: gain an additional loot play this turn.",)
    return CardView(
        card.ref,
        card.name,
        card.zone_entry_id,
        not item.is_tapped,
        item.eternal,
        tuple(sorted(item.counters.items())),
        instructions,
    )


def _player(game: Game, player: PlayerState) -> PlayerView:
    return PlayerView(
        player.player_id,
        player.hp,
        player_max_hp(player),
        player.attack,
        player_attack(player) - player.attack,
        player.cents,
        player.prevent_damage,
        damage_cap(player),
        len(player.hand),
        hand_limit(player),
        _controlled(game, player.character, "character") if player.character else None,
        tuple(_controlled(game, item, "item") for item in player.items),
        tuple(
            _card(
                ref,
                source.zone_entry_id
                if (source := game.zone_identities.active_source(ref, zone="soul"))
                else None,
            )
            for ref in player.souls
        ),
        curses=tuple(
            _card(ref, source.zone_entry_id if source else None)
            for ref in player.curses
            for source in (game.zone_identities.active_source(ref, zone="curse"),)
        ),
        soul_total=game.soul_total(player.player_id),
        prevent_damage_instances=player.prevent_damage_instances,
        capped_shields=tuple(player.capped_shields),
    )


def _monster(
    game: Game,
    monster: MonsterInPlay,
    slot: int,
    covered: list[MonsterInPlay],
    *,
    arena_delta: int,
) -> MonsterView:
    return MonsterView(
        slot,
        _card(monster.card_ref, monster.zone_entry_id),
        monster.current_hp,
        monster_max_hp(monster),
        monster.attack,
        monster.evade,
        monster_attack(monster) - monster.attack,
        monster_evasion(monster, arena_delta=arena_delta) - monster.evade,
        monster.prevent_damage,
        (
            monster.reward_coin,
            monster.reward_loot,
            monster.reward_treasure,
            monster.has_soul,
        ),
        monster.is_event,
        tuple(_card(item.card_ref) for item in covered),
        tuple(
            ModifierView(
                item.modifier_id,
                item.attack_delta,
                item.evade_delta,
                item.expires_turn,
                item.source.card_ref if item.source else None,
            )
            for item in game.durations.modifiers_for(monster.zone_entry_id)
        ),
        prevent_damage_instances=monster.prevent_damage_instances,
        reward_coin_roll=monster.reward_coin_roll,
        capped_shields=tuple(monster.capped_shields),
    )


def _zones(
    game: Game,
    viewer: PlayerId,
) -> tuple[
    tuple[MonsterView, ...], tuple[tuple[int, CardView], ...], tuple[PileView, ...]
]:
    zones = game.zones
    if zones is None:
        return (), (), ()
    arena_delta = arena_evasion_delta(zones.monster_slots.slots)
    monsters = tuple(
        _monster(
            game, monster, i, zones.monster_slots.covered[i], arena_delta=arena_delta
        )
        for i in zones.monster_slots.filled_indices()
        if (monster := zones.monster_slots.get(i)) is not None
    )
    shop = tuple(
        (i, _card(ref))
        for i in zones.shop_slots.filled_indices()
        if (ref := zones.shop_slots.get(i)) is not None
    )
    return monsters, shop, _piles(zones, _deck_top_permissions(game, viewer))


def _deck_top_permissions(game: Game, viewer: PlayerId) -> set[DeckKind]:
    return {
        effect.deck
        for item in game.state.get_player(viewer).items
        if (card_id := item.card_ref.card_id) is not None
        for ability in item_abilities(card_id)
        for effect in ability.effects
        if isinstance(effect, LookAtDeckTopPermission)
    }


def _piles(zones: GameZones, permissions: set[DeckKind]) -> tuple[PileView, ...]:
    sources: tuple[DeckKind, ...] = ("loot", "treasure", "monster")
    return tuple(
        PileView(
            kind.title(),
            len(deck.cards),
            tuple(_card(ref) for ref in discard.cards),
            _card(deck.peek()) if kind in permissions and deck.cards else None,
        )
        for kind in sources
        for deck, discard in (zones.piles(kind),)
    )


def _public_cards(
    players: tuple[PlayerView, ...],
    monsters: tuple[MonsterView, ...],
    shop: tuple[tuple[int, CardView], ...],
    piles: tuple[PileView, ...],
) -> frozenset[CardRef]:
    return frozenset(
        (
            *(p.character.ref for p in players if p.character is not None),
            *(card.ref for p in players for card in (*p.items, *p.souls, *p.curses)),
            *(card.ref for m in monsters for card in (m.card, *m.covered)),
            *(card.ref for _, card in shop),
            *(card.ref for pile in piles for card in pile.discard),
        )
    )


def _damage_targets(game: Game, item: StackItem) -> tuple[AnyTarget, ...]:
    """Name who a damage entry will hit, or nobody once it can no longer apply."""
    from foursouls.engine.replacement import (
        DamageReplacementSequence,
        ReplaceableDamage,
    )

    effect = item.effect
    if isinstance(effect, DamageReplacementSequence):
        effect = effect.damage
    if not isinstance(effect, ReplaceableDamage) or not effect.validate(game.state):
        return ()
    proposal = effect.damage_proposal()
    if proposal.target_player_id is not None:
        return (PlayerTarget(proposal.target_player_id),)
    slot = proposal.target_monster_slot
    if slot is None or game.zones is None:
        return ()
    monster = game.zones.monster_slots.get(slot)
    if monster is None or monster.zone_entry_id is None:
        return ()
    return (MonsterTarget(slot, monster.card_ref, monster.zone_entry_id),)


def _chosen_mode(meta: StackMetadata) -> str:
    if meta.kind is not StackKind.ACTIVATED_ABILITY or meta.source_ref is None:
        return ""
    card_id = meta.source_ref.card_id
    treasure = TREASURE_REGISTRY.get(card_id) if card_id is not None else None
    if treasure is None or len(treasure.activation_options()) < 2:
        return ""
    activation = treasure.activation(meta.ability_id)
    return activation.description if activation is not None else ""


def _stack_view(
    game: Game, item: StackItem, public: frozenset[CardRef], *, resolving: bool
) -> StackView:
    meta = item.metadata
    if meta.kind in DAMAGE_KINDS:
        targets = _damage_targets(game, item)
    else:
        targets = item.context.selected_targets if item.context is not None else ()
    return StackView(
        item.stack_id,
        item.label,
        item.controller_id,
        meta.kind,
        meta.source_kind,
        _card(meta.source_ref, meta.zone_entry_id) if meta.source_ref else None,
        meta.ability_id,
        tuple(
            target
            for target in targets
            if (ref := getattr(target, "card_ref", None)) is None or ref in public
        ),
        resolving,
        _chosen_mode(meta),
    )


def _actions(game: Game, viewer: PlayerId) -> tuple[ActionView, ...]:
    actions = []
    for action in game.get_legal_actions(actor=viewer):
        command = action.command
        source = None
        ability = None
        if isinstance(command, PlayLoot):
            source = command.card_ref.instance_id
        elif isinstance(command, ActivateItem):
            source = command.instance_id
            ability = command.ability_id or "tap"
        # Drop only the leading arrow: a negative roll value keeps its sign.
        label = _target_label(game, getattr(command, "target", None))
        target = label.strip().removeprefix("→").lstrip()
        actions.append(
            ActionView(
                action.key,
                action.description,
                command,
                source,
                ability,
                target,
                str(action.metadata.get("ability_label", "")),
                bool(action.metadata.get("face_up_target", False)),
                cast("int | None", action.metadata.get("cost")),
            )
        )
    return tuple(actions)


def _roll_forecasts(
    game: Game, public: frozenset[CardRef], outcomes: tuple[ChoiceOutcome, ...]
) -> tuple[CombatPreviewView, ...]:
    from foursouls.rulesets.common.choice_outcomes import RollOutcome

    changed = (outcome for outcome in outcomes if isinstance(outcome, RollOutcome))
    fights = (
        (die.stack_id, _combat_preview(game, public, counted=True, face=die.value))
        for die in changed
    )
    return tuple(
        fight
        for stack_id, fight in fights
        if fight is not None and fight.roll_stack_id == stack_id
    )


def _decision(
    game: Game,
    viewer: PlayerId,
    actions: tuple[ActionView, ...],
    public: frozenset[CardRef],
) -> DecisionView | None:
    from foursouls.rulesets.common.choice_outcomes import choice_outcomes

    decision = game.pending_decision
    if decision is None or decision.owner_id != viewer:
        return None
    outcomes = choice_outcomes(game, decision)
    return DecisionView(
        decision.decision_id,
        viewer,
        decision.stage,
        decision.optional,
        decision.kind,
        decision_prompt(game, decision),
        sum(isinstance(action.command, ChooseTarget) for action in actions),
        min_choices=0 if decision.optional else 1,
        purpose=decision_purpose(game, decision),
        abilities=tuple(
            game.ability_engine.trigger_queue.get(target).context.ability_id or ""
            for target in decision.candidates
            if isinstance(target, TriggerOrderTarget)
        ),
        outcomes=outcomes,
        forecasts=_roll_forecasts(game, public, outcomes),
    )


def _next_step(
    game: Game, actions: tuple[ActionView, ...]
) -> tuple[NextStep | None, PlayerId | None]:
    from foursouls.rulesets.common.turn import next_step

    if not any(isinstance(action.command, PassPriority) for action in actions):
        return None, None
    step = next_step(game)
    ends = step is NextStep.NEXT_TURN
    return step, game.state.peek_next_turn() if ends else None


def _bonus_soul_views(zones: GameZones | None) -> tuple[tuple[CardView, ...], int]:
    if zones is None:
        return (), 0
    return (
        tuple(_card(ref) for ref in zones.bonus_souls.active),
        len(zones.bonus_souls.retired),
    )


def _combat_preview(
    game: Game,
    public: frozenset[CardRef],
    *,
    counted: bool = False,
    face: int | None = None,
) -> CombatPreviewView | None:
    from foursouls.rulesets.common.combat_preview import combat_preview

    preview = combat_preview(game, counted=counted, face=face)
    if preview is None:
        return None
    # A shield whose source card is not public would reveal hidden information.
    shields = tuple(
        ShieldView(
            shield.kind,
            shield.amount,
            _card(shield.source, shield.zone_entry_id) if shield.source else None,
        )
        for shield in preview.shields
        if shield.source is None or shield.source in public
    )
    return CombatPreviewView(
        preview.attacker_id,
        preview.defender_slot,
        _card(preview.monster_ref, preview.zone_entry_id),
        preview.required_roll,
        preview.roll,
        preview.roll_stack_id,
        preview.is_hit,
        preview.damage,
        shields,
        preview.recipient_player,
        preview.finalized,
    )


def _attack_views(
    game: Game, public: frozenset[CardRef], rolls: tuple[RollView, ...]
) -> tuple[CombatPreviewView | None, CombatPreviewView | None, tuple[int, ...]]:
    """Return the attack with the die as rolled, the same with bonuses, and each die."""
    counted = tuple(counted_value(game, die) for die in rolls)
    preview = forecast = _combat_preview(game, public)
    if counted != tuple(die.value for die in rolls):
        forecast = _combat_preview(game, public, counted=True)
    return preview, forecast, counted


def observe(
    game: Game, viewer: PlayerId, *, events: Sequence[ev.Event] | None = None
) -> Observation:
    from foursouls.engine.item_voting import pending_ballots
    from foursouls.rulesets.common.choice_outcomes import (
        revealed_stats,
        triggers_of_rolls,
    )
    from foursouls.rulesets.common.loot import loot_plays_left

    own = game.state.get_player(viewer)
    monsters, shop, piles = _zones(game, viewer)
    players = tuple(
        _player(game, game.state.get_player(seat)) for seat in game.state.turn_order
    )
    public = _public_cards(players, monsters, shop, piles)
    retired = (
        tuple(_card(ref) for _, ref in game.zones.retired.values())
        if game.zones is not None
        else ()
    )
    bonus_souls, retired_bonus_soul_count = _bonus_soul_views(game.zones)
    actions = _actions(game, viewer)
    rolls = game.pending_rolls()
    preview, forecast, counted = _attack_views(game, public, rolls)
    step, next_turn = _next_step(game, actions)
    return Observation(
        viewer,
        game.state.active_player_id,
        game.priority.current(),
        game.acting_seat,
        game.state.turn_number,
        game.state.phase,
        game.game_over,
        players,
        tuple(_card(ref) for ref in own.hand),
        monsters,
        shop,
        piles,
        _card(game.pending_deck_attack) if game.pending_deck_attack else None,
        (
            *(
                _stack_view(game, item, public, resolving=True)
                for item in game.resolving_items()
            ),
            *(
                _stack_view(game, item, public, resolving=False)
                for item in game.stack.items()
            ),
        ),
        rolls,
        _decision(game, viewer, actions, public),
        actions,
        _visible_events(game.log.events if events is None else events, viewer),
        bool(game.state.turn_flags.forced_deck_attacks),
        game.combat is not None and game.combat.from_deck,
        retired,
        pending_ballots(game),
        bonus_souls=bonus_souls,
        retired_bonus_soul_count=retired_bonus_soul_count,
        combat_preview=preview,
        combat_forecast=forecast,
        counted_rolls=counted,
        roll_triggers=triggers_of_rolls(game, rolls),
        next_step=step,
        next_turn=next_turn,
        loot_plays=loot_plays_left(game, viewer),
        revealed_stats=revealed_stats(game),
    )
