"""Turn one seat's Observation into the text and places that a client draws.

The result holds only strings, numbers and lists, so a client needs no game code.
An action is named by its position in the offered list, never by an internal ID.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.loot import allows_roll_target, cancellation_scope
from foursouls.cards.monsters import prints_one_soul
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.cli.render import (
    card_status,
    current_card_state,
    render_event,
    render_inspection,
    stack_entry_name,
    stack_target,
)
from foursouls.engine.controlled_effects import TREASURE_COST
from foursouls.engine.events import GameWon
from foursouls.engine.game_loop import soul_value
from foursouls.engine.observation import (
    DAMAGE_KINDS,
    ActionView,
    CardView,
    MonsterView,
    Observation,
    PileView,
    PlayerView,
    StackView,
)
from foursouls.gui.choices import (
    answer,
    expected_damage,
    question,
    revealed_note,
    triggered,
)
from foursouls.gui.images import printed_id
from foursouls.gui.story import Happening, Line, tell, tidy
from foursouls.model.abilities import TapSourceCost
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonsterDeck,
    BuyTreasureDeck,
    ChooseTarget,
    Command,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.phase import NextStep, Phase
from foursouls.model.refs import InstanceId, PlayerId
from foursouls.model.rolls import RollCategory, RollView
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import (
    ItemVoteTarget,
    MonsterTarget,
    PileTarget,
    PlayerTarget,
    RollTarget,
    ShopItemTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.choice_outcomes import FaceTrigger
from foursouls.rulesets.common.combat import SOULS_TO_WIN
from foursouls.text import text, word
from foursouls.text.cards import rolled_sentence

NONE_MARK = "Ø"  # as the cards print a number that is zero


@dataclass(frozen=True, slots=True)
class Stat:
    """A number to draw with the icon of its kind, as on the printed card."""

    kind: str  # "hp", "dice" or "attack"
    value: str
    low: bool = False  # HP below its maximum
    kept: bool = False  # the printed "+" beside the die still holds


@dataclass(frozen=True, slots=True)
class Spot:
    """Something on the table: a card, a pile or an entry of the stack."""

    place: str
    name: str
    note: str = ""
    details: str = ""
    why: str = ""  # it cannot be played or bought now
    look: str = ""  # "exhausted" or "soul", for a card that must stand out
    numbers: tuple[Stat, ...] = ()  # the current ones, written on the card
    image: str = ""  # the printed ID of the face in sight, or the back of a deck
    face: tuple[str, ...] = ()  # words for a card that no image draws
    counters: tuple[tuple[str, int], ...] = ()
    worth: int = 0  # the souls that a won soul counts for
    size: int = 0  # the cards of a deck or a discard, drawn as its depth
    ghost: bool = False  # its print has the symbol of one soul, to copy


@dataclass(frozen=True, slots=True)
class Seat:
    place: str
    name: str
    roles: str
    stats: str
    active: bool  # their turn
    acting: bool  # they must act now
    you: bool
    cards: tuple[Spot, ...]
    has_character: bool  # the first card, which shows HP and attack
    cents: int
    hand: int  # loot cards in hand
    hand_limit: int
    souls: int
    goal: int  # how many souls win


@dataclass(frozen=True, slots=True)
class Offer:
    """One offered action, and where on the table it can be chosen.

    ``at`` is the first place to choose and ``to`` the target after it. Either is
    empty when the table shows no such place, and then the list still has it.
    """

    number: int
    kind: str
    text: str
    at: str = ""
    to: str = ""


@dataclass(frozen=True, slots=True)
class Scene:
    revision: int
    you: str
    your_turn: bool
    status: str
    outcome: str
    players: tuple[Seat, ...]
    hand: tuple[Spot, ...]
    monsters: tuple[Spot, ...]
    shop: tuple[Spot, ...]
    piles: tuple[Spot, ...]
    discards: tuple[Spot, ...]  # beside its deck, one for each
    others: tuple[Spot, ...]
    stack: tuple[Spot, ...]
    dice: tuple[Line, ...]  # on the stack, with what each one would do
    notes: tuple[str, ...]  # the attack and the votes in progress
    question: str
    offers: tuple[Offer, ...]
    earlier: tuple[Line, ...]  # the last turns, before what happened
    happened: tuple[Line, ...]  # since the last choice of this person

    def as_dict(self) -> dict:
        return asdict(self)


def draw(
    view: Observation, revision: int, *, earlier: Iterable[Happening] = ()
) -> Scene:
    """Draw a view. ``earlier`` is what the same person has already read."""
    view = _without_idle_charges(view)
    places = _card_places(view)
    before, happened = tell(earlier, view.events)
    return Scene(
        revision=revision,
        you=view.viewer,
        your_turn=view.acting == view.viewer and not view.game_over,
        status=(
            text(
                "scene.status",
                turn=view.turn,
                phase=word("phase", view.phase.value),
                active=view.active,
                priority=view.priority,
                acting=view.acting,
            )
        ),
        outcome=_outcome(view),
        players=tuple(
            _seat(view, player, index) for index, player in enumerate(view.players)
        ),
        hand=tuple(
            replace(spot, why=_why_not_played(view, card))
            for spot, card in zip(
                _spots("hand", view, view.hand), view.hand, strict=True
            )
        ),
        monsters=tuple(_monster(view, monster) for monster in view.monsters),
        shop=tuple(_card(view, f"shop:{slot}", card) for slot, card in view.shop),
        piles=tuple(_pile(view, pile) for pile in view.piles),
        discards=tuple(_discard(pile) for pile in view.piles),
        others=_others(view),
        stack=tuple(
            _entry(view, entry, index)
            for index, entry in sorted(
                enumerate(view.stack), key=lambda e: e[1].stack_id, reverse=True
            )
        ),
        dice=_dice(view),
        notes=_notes(view),
        question=question(view),
        offers=_offers(view, places),
        earlier=before,
        happened=happened,
    )


def _without_idle_charges(view: Observation) -> Observation:
    """Leave the charge only to what a player can tap: a passive item has none."""
    players = tuple(
        replace(
            player,
            items=tuple(
                item if _can_tap(item) else replace(item, charged=None)
                for item in player.items
            ),
        )
        for player in view.players
    )
    return replace(view, players=players)


def _can_tap(item: CardView) -> bool:
    card_id = item.ref.card_id
    treasure = TREASURE_REGISTRY.get(card_id) if card_id is not None else None
    return treasure is not None and any(
        isinstance(cost, TapSourceCost)
        for activation in treasure.activation_options()
        for cost in activation.costs
    )


def _pass_is_useless(view: Observation) -> bool:
    """Say whether a pass changes nothing and the player can end the turn instead.

    The engine still offers it. It only gives the others a chance to act.
    """
    ends = any(isinstance(action.command, EndTurn) for action in view.actions)
    return ends and view.next_step is NextStep.NOTHING


def _why_not_played(view: Observation, card: CardView) -> str:
    """Say why a loot card in hand cannot be played, or return an empty text."""
    commands = [action.command for action in view.actions]
    plays = (c.card_ref for c in commands if isinstance(c, PlayLoot))
    if not commands or view.decision is not None or card.ref in plays:
        return ""
    if not any(isinstance(command, PassPriority) for command in commands):
        return text("why.other_choice")
    return _why_no_target(card) if view.loot_plays else _why_no_play(view)


def _why_no_play(view: Observation) -> str:
    if view.viewer != view.active:
        return text("why.other_turn")
    return text("why.too_early" if view.phase is Phase.START else "why.no_play")


def _why_no_target(card: CardView) -> str:
    card_id = card.ref.card_id
    if card_id is not None and allows_roll_target(card_id):
        return text("why.no_die")
    if card_id is not None and cancellation_scope(card_id):
        return text("why.nothing_to_cancel")
    return text("why.loot")


def _why_not_bought(view: Observation, pile: PileView) -> str:
    """Say why the top of the treasure deck is not for sale during a purchase."""
    kinds = {action.command.kind for action in view.actions}
    if (
        pile.name != "Treasure"
        or "BUY_SHOP" not in kinds
        or "BUY_TREASURE_DECK" in kinds
    ):
        return ""
    cents = next(p.cents for p in view.players if p.seat == view.viewer)
    if not (pile.size or pile.discard) or cents >= TREASURE_COST:
        return ""
    return text("why.deck_price", n=TREASURE_COST, cents=cents)


def _spots(zone: str, view: Observation, cards: tuple[CardView, ...]) -> tuple:
    return tuple(
        _card(view, f"{zone}:{index}", card) for index, card in enumerate(cards)
    )


def _card(view: Observation, place: str, card: CardView) -> Spot:
    details = render_inspection(card, current_card_state(view, card))
    look = "exhausted" if card.charged is False else ""
    note = card_status(card).strip(" []")
    # A turned card already says that it is exhausted, and a straight one that not.
    words = (text("card.eternal"),) if card.eternal else ()
    return Spot(
        place,
        card.name,
        note,
        details,
        look=look,
        image=_face(card),
        face=words,
        counters=card.counters,
        ghost=prints_one_soul(card.ref.card_id)
        or card.ref.card_id in BONUS_SOUL_REGISTRY,
    )


def _face(card: CardView) -> str:
    """Name the image of a card in sight. One without a printed ID has a blank one."""
    return printed_id(card.ref.card_id) or "none"


def _soul(view: Observation, place: str, card: CardView) -> Spot:
    """Draw a soul. A bonus soul is named also on its small card."""
    spot = _card(view, place, card)
    worth = soul_value(card.ref.card_id)
    said = text("scene.soul_worth", n=worth) if worth != 1 else text("scene.soul")
    note = ", ".join(filter(None, (said, spot.note)))
    bonus = card.ref.card_id in BONUS_SOUL_REGISTRY
    face = (card.name,) if bonus else ()
    return replace(spot, note=note, look="soul", worth=worth, face=face)


def _character(
    view: Observation, player: PlayerView, place: str, card: CardView
) -> Spot:
    """Draw a character, with the current HP and attack of its player."""
    spot = _card(view, place, card)
    attack = player.attack + player.attack_bonus
    said = text(
        "scene.character_stats", hp=player.hp, max_hp=player.max_hp, attack=attack
    )
    numbers = (
        Stat("hp", str(player.hp), player.hp < player.max_hp),
        Stat("attack", str(attack)),
    )
    note = ", ".join(filter(None, (said, spot.note)))
    return replace(spot, note=note, numbers=numbers)


def _seat_card(
    view: Observation, player: PlayerView, place: str, card: CardView
) -> Spot:
    if card == player.character:
        return _character(view, player, place, card)
    return (_soul if card in player.souls else _card)(view, place, card)


def _player_cards(player: PlayerView) -> tuple[CardView, ...]:
    character = (player.character,) if player.character else ()
    return (*character, *player.items, *player.souls, *player.curses)


def _seat(view: Observation, player: PlayerView, index: int) -> Seat:
    roles = (
        ("scene.role_active", view.active),
        ("scene.role_priority", view.priority),
        ("scene.role_acting", view.acting),
    )
    return Seat(
        f"player:{index}",
        player.seat,
        ", ".join(text(role) for role, seat in roles if seat == player.seat),
        text(
            "scene.seat_stats",
            hp=player.hp,
            max_hp=player.max_hp,
            attack=player.attack + player.attack_bonus,
            cents=player.cents,
            loot=player.hand_size,
            limit=player.hand_limit,
        ),
        player.seat == view.active,
        player.seat == view.acting and not view.game_over,
        player.seat == view.viewer,
        tuple(
            _seat_card(view, player, f"seat{index}:{n}", card)
            for n, card in enumerate(_player_cards(player))
        ),
        player.character is not None,
        player.cents,
        player.hand_size,
        player.hand_limit,
        player.soul_total,
        SOULS_TO_WIN,
    )


def _monster(view: Observation, monster: MonsterView) -> Spot:
    place = f"monster:{monster.slot}"
    details, face = _monster_details(view, monster.card), _face(monster.card)
    if monster.is_event:
        note = text("scene.event")
        return Spot(place, monster.card.name, note, details, image=face, face=(note,))
    note = text(
        "scene.monster_note",
        hp=monster.hp,
        max_hp=monster.max_hp,
        attack=monster.attack + monster.attack_bonus,
        evasion=monster.evade + monster.evade_bonus,
    )
    numbers = (
        Stat("hp", str(monster.hp), monster.hp < monster.max_hp),
        _hit_roll(monster),
        Stat("attack", str(monster.attack + monster.attack_bonus or NONE_MARK)),
    )
    return Spot(
        place,
        monster.card.name,
        note,
        details,
        numbers=numbers,
        image=face,
        ghost=prints_one_soul(monster.card.ref.card_id),
    )


def _hit_roll(monster: MonsterView) -> Stat:
    """The roll that hits. A card prints a "+" under 6, and then it can stay."""
    mark = _die_mark(monster)
    return Stat("dice", mark, kept=mark.endswith("+") and 0 < monster.evade < 6)


def _die_mark(monster: MonsterView) -> str:
    """Write the roll that hits as the cards print it."""
    if not monster.evade:
        return NONE_MARK  # it cannot be attacked, such as Stoney
    needed = monster.evade + monster.evade_bonus
    return f"{needed}+" if needed < 6 else str(needed)  # no die rolls above 6


def _monster_details(view: Observation, card: CardView) -> str:
    """Leave out the state that the card on the table shows, and repeated lines."""
    name, *printed = render_inspection(card).splitlines()
    _shown, *state = current_card_state(view, card).splitlines()
    state = [line.strip() for line in state if line.strip() not in printed]
    return "\n".join((name, *state, *printed))


def _pile(view: Observation, pile: PileView) -> Spot:
    kind = pile.name.lower()
    deck = word("deck", kind)
    top = text("scene.top", card=pile.private_top.name) if pile.private_top else ""
    name = text("scene.deck", deck=deck)
    note = text("scene.pile_note", n=pile.size)
    return Spot(
        f"pile:{kind}",
        name,
        note,
        "\n".join(filter(None, (name, note, top))),
        _why_not_bought(view, pile),
        # Always the back, also for a player who knows the card on top.
        image=f"back-{kind}" if pile.size else "",
        size=pile.size,
    )


def _discard(pile: PileView) -> Spot:
    """Show the card on top, the last one, and list the others in the details."""
    kind = pile.name.lower()
    deck = word("deck", kind)
    note, image, face = text("scene.discard_none"), "", ()
    if pile.discard:
        top = pile.discard[-1]
        note = text("scene.discard_note", card=top.name, n=len(pile.discard))
        image, face = _face(top), (top.name,)
    cards = ", ".join(card.name for card in pile.discard) or text("cards.empty")
    count = text("scene.pile_note", n=len(pile.discard))
    details = "\n".join((text("scene.discard", deck=deck, cards=cards), count))
    name = text("scene.discard_name", deck=deck)
    place, size = f"discard:{kind}", len(pile.discard)
    return Spot(place, name, note, details, image=image, face=face, size=size)


def _others(view: Observation) -> tuple[Spot, ...]:
    revealed = (view.revealed_monster,) if view.revealed_monster else ()
    return (
        *(
            replace(spot, note=revealed_note(view), face=(revealed_note(view),))
            for spot in _spots("revealed", view, revealed)
        ),
        *(
            replace(_soul(view, f"bonus:{n}", card), face=())
            for n, card in enumerate(view.bonus_souls)
        ),
        *_spots("outside", view, view.retired),
    )


def _entry(view: Observation, entry: StackView, index: int) -> Spot:
    """Say in one sentence what an entry is, from its typed fields only."""
    state = "scene.entry_resolving" if entry.resolving else "scene.entry_waiting"
    name = _entry_name(view, entry)
    said = text(state, kind=word("stack_kind", entry.kind.value))
    return Spot(
        f"stack:{index}",
        _entry_title(view, entry),
        said,
        "\n".join(
            (
                *((text("scene.chosen", mode=entry.mode),) if entry.mode else ()),
                render_inspection(entry.source) if entry.source else name,
            )
        ),
        image=_face(entry.source) if entry.source else "",
        face=tuple(said.split(", ")),
    )


def _entry_title(view: Observation, entry: StackView) -> str:
    name = _entry_name(view, entry)
    targets = ", ".join(stack_target(view, target) for target in entry.targets)
    if not targets and entry.kind in DAMAGE_KINDS:
        targets = text("stack.no_target")
    return f"{name} → {targets}" if targets else name


def _entry_name(view: Observation, entry: StackView) -> str:
    source = entry.source.name if entry.source else ""
    player = entry.controller
    if entry.kind in DAMAGE_KINDS:
        return text("scene.entry_damage", source=source or player)
    if entry.kind is StackKind.DEATH:
        return text("scene.entry_death", who=source or _dying_player(view))
    if entry.kind is StackKind.DIE_ROLL:
        if source:
            return text("scene.entry_die", player=player, card=source)
        return text("roll.owned.attack", player=player)
    if entry.ability == "curse_entry":
        return text("scene.entry_curse", card=source)
    if entry.label == "Recharge":
        return text("scene.entry_recharge", card=source)
    return text("scene.entry", player=player, name=stack_entry_name(entry))


def _dying_player(view: Observation) -> str:
    """Name who the next death is of. The entry does not say it when two die."""
    dying = [player.seat for player in view.players if player.hp <= 0]
    return dying[0] if len(dying) == 1 else text("place.player")


def _dice(view: Observation) -> tuple[Line, ...]:
    """Say what each die on the stack would do, or what the final one does."""
    fight = view.combat_forecast
    dice = [
        _with_triggers(_die(view, die, counted), die, triggers)
        for die, counted, triggers in zip(
            view.rolls, view.counted_rolls, view.roll_triggers, strict=True
        )
    ]
    if fight is not None and fight.finalized and fight.roll is not None:
        key = "scene.will_hit" if fight.is_hit else "scene.will_miss"
        said = text(key, player=fight.attacker, n=fight.roll)
        damage = expected_damage(fight, "scene.will_take")
        dice.append(Line(f"{said} {damage}", "die", (fight.roll,)))
    return tuple(dice)


def _with_triggers(line: Line, die: RollView, found: tuple[FaceTrigger, ...]) -> Line:
    also = triggered(found, attack=die.category is RollCategory.ATTACK)
    return replace(line, text=f"{line.text}{also}")


def _die(view: Observation, die: RollView, counted: int) -> Line:
    faces = (die.initial_value, die.value) if die.changes else (die.value,)
    n, fight = _value(die, counted), view.combat_forecast
    if die.category is RollCategory.ATTACK:
        if fight is None or fight.is_hit is None:
            said = text("scene.rolled", player=die.roller, n=n)
            return Line(said, "die", faces)
        key = "scene.would_hit" if fight.is_hit else "scene.would_miss"
        said = text(key, player=die.roller, n=n)
        damage = expected_damage(fight, "scene.would_take")
        return Line(f"{said} {damage}", "die", faces)
    cards = (e.source for e in view.stack if e.stack_id == die.stack_id)
    card = next(cards, None)
    if card is None:
        said = text("scene.rolled", player=die.roller, n=n)
        return Line(said, "die", faces)
    said = text("scene.rolled_for", card=card.name, player=die.roller, n=n)
    if effect := rolled_sentence(card.ref.card_id, counted):
        said = f"{said} {text('scene.if_it_stays', effect=effect)}"
    return Line(said, "die", faces)


def _value(die: RollView, counted: int) -> str:
    if counted == die.value:
        return str(die.value)
    return text("scene.counts", n=die.value, counted=counted)


def _notes(view: Observation) -> tuple[str, ...]:
    fight, notes = view.combat_preview, []
    if fight is not None:
        notes.append(
            text(
                "scene.attack",
                player=fight.attacker,
                monster=fight.monster.name,
                n=fight.required_roll,
            )
        )
        if fight.roll is None:
            notes.append(text("scene.die_next"))
    votes = (render_event(vote).strip(" >") for vote in view.item_ballots)
    return (*notes, *(f"{vote}." for vote in votes))


def _outcome(view: Observation) -> str:
    if not view.game_over:
        return ""
    winners = [str(e.player_id) for e in view.events if isinstance(e, GameWon)]
    if len(winners) > 1:
        return text("scene.tie", players=", ".join(winners))
    return text("scene.wins", player=winners[0]) if winners else text("scene.game_over")


# ─── Where each action can be chosen ──────────────────────────────────────────


def _card_places(view: Observation) -> dict[InstanceId, str]:
    """Find each visible card that an action can name by its identity."""
    zones = {
        "hand": view.hand,
        **{f"seat{i}": _player_cards(p) for i, p in enumerate(view.players)},
    }
    return {
        card.ref.instance_id: f"{zone}:{index}"
        for zone, cards in zones.items()
        for index, card in enumerate(cards)
    }


def _pass(view: Observation) -> str:
    """Name a pass by what happens next if nobody responds to it."""
    step = view.next_step
    if step is None or step is NextStep.NOTHING:
        return text("pass.nothing")
    if step is NextStep.STACK:
        top = [entry for entry in view.stack if not entry.resolving][-1]
        said = _next_on_the_stack(view, top)
    else:
        fight = view.combat_preview
        said = text(
            f"next.{step.value}",
            player=view.next_turn or view.active,
            monster=fight.monster.name if fight else "",
        )
    return tidy(text("pass.next", step=said))


def _next_on_the_stack(view: Observation, top: StackView) -> str:
    """Name the top entry of the stack. A die says the value that would count."""
    dice = zip(view.rolls, view.counted_rolls, strict=True)
    found = [(die, n) for die, n in dice if die.stack_id == top.stack_id]
    if not found:
        return _entry_title(view, top)
    ((die, counted),) = found
    fight, n = view.combat_forecast, _value(die, counted)
    if die.category is RollCategory.ATTACK and fight and fight.is_hit is not None:
        key = "next.roll_hits" if fight.is_hit else "next.roll_misses"
        return text(key, player=die.roller, n=n, monster=fight.monster.name)
    return text("next.roll", roll=_entry_name(view, top), n=n)


def _offers(view: Observation, places: dict[InstanceId, str]) -> tuple[Offer, ...]:
    useless = _pass_is_useless(view)
    return tuple(
        _offer(view, action, number, places)
        for number, action in enumerate(view.actions)
        if not (useless and isinstance(action.command, PassPriority))
    )


def _offer(
    view: Observation, action: ActionView, number: int, places: dict[InstanceId, str]
) -> Offer:
    command = action.command
    target = _target_place(view, getattr(command, "target", None), places)
    kind = command.kind
    if isinstance(command, (ChooseTarget, DeclineDecision)):
        return Offer(number, kind, answer(view, action), target)
    source = places.get(action.source_id, "") if action.source_id else ""
    if isinstance(command, (PlayLoot, ActivateItem)):
        return Offer(number, kind, action.description, source, target)
    said = _pass(view) if isinstance(command, PassPriority) else answer(view, action)
    return Offer(number, kind, said, _own_place(view, command))


def _own_place(view: Observation, command: Command) -> str:
    """Find the place of an action that names a slot, a deck or the character."""
    if isinstance(command, AttackMonsterDeck):
        return "pile:monster"
    if isinstance(command, BuyTreasureDeck):
        return "pile:treasure"
    if isinstance(command, ActivateCharacterAbility):
        return f"seat{_seat_index(view, view.viewer)}:0"
    slot = getattr(command, "slot_index", None)
    if slot is None:
        return ""
    if command.kind == "BUY_SHOP":
        return f"shop:{slot}"
    filled = {monster.slot for monster in view.monsters}
    return f"monster:{slot}" if slot in filled else ""


def _seat_index(view: Observation, seat: PlayerId) -> int:
    return next(i for i, player in enumerate(view.players) if player.seat == seat)


def _player_place(view: Observation, seat: PlayerId) -> str:
    """Return where a player is on the table: their character, if they have one."""
    index = _seat_index(view, seat)
    return f"seat{index}:0" if view.players[index].character else f"player:{index}"


def _target_place(
    view: Observation, target: object, places: dict[InstanceId, str]
) -> str:
    if isinstance(target, ItemVoteTarget):
        target = target.item
    if isinstance(target, PlayerTarget):
        return _player_place(view, target.player_id)
    if isinstance(target, MonsterTarget):
        return f"monster:{target.slot_index}"
    if isinstance(target, ShopItemTarget):
        return f"shop:{target.slot_index}"
    if isinstance(target, PileTarget):
        return f"pile:{target.deck}"  # a deck and its discard are one place
    if isinstance(target, (StackItemTarget, RollTarget)):
        ids = [entry.stack_id for entry in view.stack]
        return f"stack:{ids.index(target.stack_id)}" if target.stack_id in ids else ""
    card = getattr(target, "card_ref", None)
    return places.get(card.instance_id, "") if card is not None else ""
