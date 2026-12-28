from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Tuple

from foursouls.model.decisions import DecisionResult
from foursouls.model.phase import Phase
from foursouls.model.piles import DeckKind, PileKind
from foursouls.model.refs import CardId, CardRef, PlayerId
from foursouls.model.rolls import RollCategory, RollOperation
from foursouls.model.target import (
    ItemTarget,
    MonsterTarget,
    PlayerTarget,
    ShopItemTarget,
)


@dataclass(frozen=True, slots=True)
class Event:
    """
    Immutable base event.  ``name`` is set automatically to the class name via
    __post_init__, so subclasses never need to pass it.
    """

    name: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", type(self).__name__)


@dataclass(frozen=True, slots=True)
class HandObserved(Event):
    player_id: PlayerId
    cards: tuple[CardRef, ...]
    viewer: PlayerId


@dataclass(frozen=True, slots=True)
class PileObserved(Event):
    deck: DeckKind
    pile: PileKind
    cards: tuple[CardRef, ...]
    viewer: PlayerId | None


@dataclass(frozen=True, slots=True)
class PileTopMoved(Event):
    """The top card of a deck went into its discard, or the other way round."""

    deck: DeckKind
    pile: PileKind  # where the card was
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class ItemFound(Event):
    """A player searched a deck for an item, showed it and gained it."""

    player_id: PlayerId
    deck: DeckKind
    card_ref: CardRef


# ---------------------------------------------------------------------------
# Dice
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RollPlaced(Event):
    stack_id: int
    roller: PlayerId
    category: RollCategory
    value: int


@dataclass(frozen=True, slots=True)
class RollModified(Event):
    stack_id: int
    actor: PlayerId
    operation: RollOperation
    before: int
    value: int


@dataclass(frozen=True, slots=True)
class RollFinalized(Event):
    stack_id: int
    roller: PlayerId
    controller: PlayerId
    category: RollCategory
    value: int
    cause_stack_id: int | None = None
    source_ref: CardRef | None = None


@dataclass(frozen=True, slots=True)
class RollCancelled(Event):
    stack_id: int
    reason: str


# Setup
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GameSetupCompleted(Event):
    """Fired once at the end of setup_game(), before the first step()."""

    player_ids: Tuple[PlayerId, ...]
    starting_hand_size: int
    shop_size: int
    monster_slot_count: int


# ---------------------------------------------------------------------------
# Turn flow
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TurnStarted(Event):
    """Fired at the beginning of each player's turn (entering START phase)."""

    turn_number: int
    player_id: PlayerId


@dataclass(frozen=True, slots=True)
class TurnEnding(Event):
    player_id: PlayerId
    turn_number: int


@dataclass(frozen=True, slots=True)
class TurnEnded(Event):
    player_id: PlayerId
    turn_number: int


@dataclass(frozen=True, slots=True)
class ActivePlayerChanged(Event):
    old_player_id: PlayerId
    new_player_id: PlayerId


@dataclass(frozen=True, slots=True)
class PhaseChanged(Event):
    old_phase: Phase
    new_phase: Phase


# ---------------------------------------------------------------------------
# Priority / stack
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PriorityPassed(Event):
    player_id: PlayerId


@dataclass(frozen=True, slots=True)
class AllPlayersPassed(Event):
    pass


@dataclass(frozen=True, slots=True)
class StackItemPushed(Event):
    stack_id: int
    controller_id: PlayerId
    label: str = ""


@dataclass(frozen=True, slots=True)
class StackItemResolved(Event):
    stack_id: int
    label: str = ""


@dataclass(frozen=True, slots=True)
class StackItemCancelled(Event):
    """Emitted when a cancel card (e.g. Butter Bean) removes an item from the stack."""

    stack_id: int
    label: str = ""


@dataclass(frozen=True, slots=True)
class EffectFizzled(Event):
    stack_id: int
    reason: str = "validate_failed"
    label: str = ""


# ---------------------------------------------------------------------------
# Loot / cards
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LootPlayed(Event):
    """Fired when a player plays a loot card from their hand onto the stack."""

    player_id: PlayerId
    card_id: Optional[CardId]
    card_name: str


@dataclass(frozen=True, slots=True)
class CardDrawn(Event):
    """Fired when a card is drawn from a deck into a player's hand."""

    player_id: PlayerId
    card_ref: CardRef
    source: str  # e.g. "loot_deck"


@dataclass(frozen=True, slots=True)
class RewardDrawShortfall(Event):
    """Demo reward could not draw its full count; recycling is deferred to R20.1."""

    player_id: PlayerId
    source_card_ref: CardRef
    deck: str
    requested: int
    drawn: int


@dataclass(frozen=True, slots=True)
class CardDiscarded(Event):
    """Fired when a card moves to a discard zone."""

    player_id: PlayerId
    card_id: Optional[CardId]
    card_name: str
    zone: str  # e.g. "loot_discard"


# ---------------------------------------------------------------------------
# Character ability
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ItemGiven(Event):
    card_ref: CardRef
    giver_id: PlayerId
    recipient_id: PlayerId
    zone_entry_id: str


@dataclass(frozen=True, slots=True)
class ItemVoteCast(Event):
    stack_id: int
    voter: PlayerId
    item: ItemTarget | ShopItemTarget
    copy_number: int | None = None


@dataclass(frozen=True, slots=True)
class ItemActivated(Event):
    """A successfully committed item activation."""

    player_id: PlayerId
    source: str


@dataclass(frozen=True, slots=True)
class CharacterActivated(Event):
    player_id: PlayerId
    source: str


@dataclass(frozen=True, slots=True)
class DecisionCompleted(Event):
    result: DecisionResult


# ---------------------------------------------------------------------------
# Shop
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PurchaseDeclared(Event):
    """A purchase declaration before the player chooses what to buy."""

    player_id: PlayerId


@dataclass(frozen=True, slots=True)
class PurchaseFailed(Event):
    """A declared purchase that ended because nothing could be paid for or was left.

    An effect that prevents the acquisition itself is not a failure of this kind.
    """

    player_id: PlayerId
    cost: int | None  # the lowest price, which they cannot pay, or None if none is left


@dataclass(frozen=True, slots=True)
class ShopBought(Event):
    """Fired when a player buys a shop item or the top card of the treasure deck."""

    player_id: PlayerId
    card_ref: CardRef
    item_name: str
    slot_index: int | None  # None for the top card of the deck
    cost: int


@dataclass(frozen=True, slots=True)
class CoinsWouldBeLost(Event):
    player_id: PlayerId
    amount: int
    reason: str


@dataclass(frozen=True, slots=True)
class HpPaid(Event):
    """A player paid HP, which is not damage."""

    player_id: PlayerId
    amount: int


@dataclass(frozen=True, slots=True)
class LootTransferred(Event):
    """A loot card went from a hand to another. Only its two players see it."""

    giver_id: PlayerId
    recipient_id: PlayerId
    card_ref: CardRef
    stolen: bool


@dataclass(frozen=True, slots=True)
class CoinsLost(Event):
    player_id: PlayerId
    amount: int
    reason: str


@dataclass(frozen=True, slots=True)
class PreventionWouldBeGranted(Event):
    target: PlayerTarget | MonsterTarget
    amount: int
    entire_instance: bool = False
    single_instance: bool = False


@dataclass(frozen=True, slots=True)
class PreventionGranted(Event):
    target: PlayerTarget | MonsterTarget
    amount: int
    entire_instance: bool = False


@dataclass(frozen=True, slots=True)
class CappedPreventionGranted(Event):
    """A shield for one damage instance, which prevents up to ``limit`` of it."""

    target: PlayerTarget | MonsterTarget
    limit: int


@dataclass(frozen=True, slots=True)
class CardWouldBeDestroyed(Event):
    card_ref: CardRef
    amount: int = 1


@dataclass(frozen=True, slots=True)
class DestructionCommitted(Event):
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class TreasureWouldBeAcquired(Event):
    player_id: PlayerId
    amount: int
    source: str
    card_ref: CardRef | None = None


@dataclass(frozen=True, slots=True)
class CardsWouldBeDrawn(Event):
    player_id: PlayerId
    amount: int
    source: str


@dataclass(frozen=True, slots=True)
class CoinsWouldBeGained(Event):
    player_id: PlayerId
    amount: int
    reason: str


@dataclass(frozen=True, slots=True)
class CoinsGained(Event):
    """Fired whenever a player gains coins (reward, loot, etc.)."""

    player_id: PlayerId
    cents: int
    reason: str  # e.g. "monster_kill", "loot_card"


@dataclass(frozen=True, slots=True)
class CoinsSpent(Event):
    """Fired whenever a player spends coins."""

    player_id: PlayerId
    amount: int
    reason: str  # e.g. "shop_buy", "treasure_deck_buy"


# ---------------------------------------------------------------------------
# Combat
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AttackDeclared(Event):
    """An attack declaration before the attacker chooses a target."""

    player_id: PlayerId


@dataclass(frozen=True, slots=True)
class CombatEntered(Event):
    """Fired once combat state is established for an attacker/defender pair."""

    attacker_id: PlayerId
    defender_slot: int
    monster_id: Optional[CardId]
    monster_name: str
    monster_hp: int
    monster_evade: int


@dataclass(frozen=True, slots=True)
class MonsterEnteredActiveSlot(Event):
    slot_index: int
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class CombatRollResult(Event):
    attacker_id: PlayerId
    defender_slot: int
    roll: int
    evade: int
    is_hit: bool
    attack_stat: int = 1  # effective ATK used for damage this roll


@dataclass(frozen=True, slots=True)
class DamageWouldBeDealt(Event):
    source_player_id: Optional[PlayerId]
    source_monster_slot: Optional[int]
    target_player_id: Optional[PlayerId]
    target_monster_slot: Optional[int]
    amount: int
    reason: str
    damage_type: str = "combat"
    roll: Optional[int] = None
    source_card_ref: Optional[CardRef] = None
    target_card_ref: Optional[CardRef] = None


@dataclass(frozen=True, slots=True)
class DamageDealt(Event):
    """Fired whenever damage is applied to any game object."""

    source_player_id: Optional[PlayerId]
    source_monster_slot: Optional[int]
    target_player_id: Optional[PlayerId]
    target_monster_slot: Optional[int]
    amount: int
    reason: str  # e.g. "combat_hit", "combat_miss", "loot_bomb"
    damage_type: str = "combat"  # "combat" | "ability"
    source_card_ref: Optional[CardRef] = None
    target_card_ref: Optional[CardRef] = None
    target_zone_entry_id: str | None = None


@dataclass(frozen=True, slots=True)
class DamageUse:
    """A shield, cap or replacement that changed one damage instance.

    ``kind`` uses the combat preview's shield kinds. ``amount`` is the
    instances consumed (``whole_damage_shield``), the die face
    (``prevent_on_roll``), the delta (``modify``), the cap (``damage_cap``), the
    most that a shield for one instance prevents (``capped_shield``) or the
    prevention absorbed from the pool (``shield``).
    """

    kind: str
    amount: int = 0
    source: CardRef | None = None


@dataclass(frozen=True, slots=True)
class DamageOutcome(Event):
    """Log-only record of one damage instance after replacement and commit.

    It is appended without dispatch, so it never triggers abilities.
    ``prevented`` counts reductions by replacements, shields and caps;
    ``committed`` is the damage actually dealt. A replacement that increases
    the damage is listed in ``used``.
    """

    source_player_id: PlayerId | None
    source_monster_slot: int | None
    target_player_id: PlayerId | None
    target_monster_slot: int | None
    reason: str
    damage_type: str
    attempted: int
    prevented: int
    committed: int
    used: tuple[DamageUse, ...] = ()
    source_card_ref: CardRef | None = None
    target_card_ref: CardRef | None = None
    target_zone_entry_id: str | None = None
    # The zone of an ability's source card, such as ``monster_slot``.
    source_zone: str | None = None


# ---------------------------------------------------------------------------
# Events (monster-deck event cards)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EventEntered(Event):
    """Fired when an event card enters a monster slot and its trigger is pushed."""

    slot_index: int
    card_ref: CardRef
    card_name: str


# ---------------------------------------------------------------------------
# Death / rewards
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MonsterDeathWouldOccur(Event):
    attacker_id: PlayerId
    slot_index: int
    card_ref: CardRef
    monster_name: str
    kill_roll: int = 0


@dataclass(frozen=True, slots=True)
class MonsterDied(Event):
    attacker_id: PlayerId
    slot_index: int
    card_ref: CardRef
    monster_name: str
    had_soul: bool
    reward_coin: int = 0
    reward_loot: int = 0
    reward_treasure: int = 0
    kill_roll: int = 0


@dataclass(frozen=True, slots=True)
class MonsterRewardsGained(Event):
    attacker_id: PlayerId
    slot_index: int
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class PlayerDied(Event):
    player_id: PlayerId
    slot_index: int | None
    monster_name: str


@dataclass(frozen=True, slots=True)
class SoulGranted(Event):
    player_id: PlayerId
    card_ref: CardRef
    card_name: str


# ---------------------------------------------------------------------------
# Death penalty
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DeathPenaltyPaid(Event):
    """
    Fired after the PlayerDied window and the four-step penalty:
      1. Destroy one non-eternal item (item_destroyed=None if the player had none).
      2. Discard one loot card from hand (loot_discarded=None if hand was empty).
      3. Lose 1¢ (cents_lost=0 if the player was already broke).
      4. Deactivate ↷ objects (items_deactivated is the count newly tapped).
    """

    player_id: PlayerId
    item_destroyed: Optional[CardRef]  # None if no destroyable items available
    loot_discarded: Optional[CardRef]  # None if hand was empty
    cents_lost: int
    items_deactivated: int


# ---------------------------------------------------------------------------
# Game end
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GameWon(Event):
    """One event per winning player at the same completed resolution boundary."""

    player_id: PlayerId
    soul_count: int


# ---------------------------------------------------------------------------
# Debug
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DebugEvent(Event):
    payload: object
