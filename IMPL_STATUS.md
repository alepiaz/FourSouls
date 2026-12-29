# Engine architecture and rules status

<a id="planned-architecture-milestone--sprint-135"></a>

## Source of truth

| Baseline | Revision | What contributors can rely on |
|---|---|---|
| Sprint 13.5 baseline | [main at b39edc6](https://github.com/alepiaz/FourSouls/tree/b39edc674b358a400cac3520ff75a8c0980b2cf3) | PR #3 (Sprint 14.5 stabilization), #4 (Sprint 13), then #5 (R13.5.1–8). Typed monster ability architecture is in production code. Some Sprint 14 features, including miss damage, shield and Butter Bean, already exist here. |
| Audited implementation | [sprint-14-completion at 0e668c1](https://github.com/alepiaz/FourSouls/tree/0e668c1a524288e3fdebb24eca03f9471178641c) | [PR #6](https://github.com/alepiaz/FourSouls/pull/6) merged at [c7e8ff7](https://github.com/alepiaz/FourSouls/commit/c7e8ff741e5d8efe6ce1eb77a2c43c0d0b24ea66) with the same tree as the audited tip. It shipped the R14.4 effects, target selection, legality checks and three tests, plus the initial inventory and roadmap updates. R14.5 is a reserved release slot within Sprint 14; the separate Sprint 14.5 already shipped. |
| Completed corpus | [audit-base-game-v2 at 0b3bef1](https://github.com/alepiaz/FourSouls/tree/0b3bef12242bfa09d83e1785e0b59151ef7dca52) | Descends from the PR #6 tip. No engine, agent or test diff against that tip. Batch 055 supersedes earlier partial checkpoints. The audit is a grouped-design review, separate from catalog reconciliation. |

Use the [inventory](EFFECT_INVENTORY.md) for current capability, registration and verification boundaries, the [roadmap](ROADMAP.md) for future work, and [CHANGELOG](CHANGELOG.md) and [sprint records](changelogs/) for history. The older project design sketch described a proposed GameEngine and callback architecture. The shipping referee is `foursouls.engine.game_loop.Game`. Cards load from `foursouls/data/`; characters remain Python definitions. There is no statistical batch package at this baseline.

Local baseline verification on Python 3.12: **592 passed, one skipped** at the Sprint 13.5 baseline and **595 passed, one skipped** on the Sprint 14 implementation now in main. The identical skip is an empty parametrization in Sprint 10. PR #6 adds direct checks for healing, non-Eternal item destruction and forced attack legality. Those tests establish component behavior. Card-level integration requires the public command path.

## Engineering review reconciliation (main at a8c9aa2)

PR #7 is merged; its five-file diff relative to Sprint 14 is documentation only. The [baseline workflow](https://github.com/alepiaz/FourSouls/actions/runs/46159250867) succeeded. That reconciliation changed planning only; no new implementation or locally executed tests are claimed. The attached older design sketch remains historical, not a competing implementation plan.

The [shared execution contracts](#shared-execution-contracts) bind later work, and the [roadmap](ROADMAP.md) owns next steps. The finding-to-owner table of that review is kept in the [roadmap at `d594306`](https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#verification-of-engineering-findings-and-release-acceptance). Source checks recorded the following historical boundaries:

- Physical boss duplication is a current defect, not a hypothetical limitation: `_do_resolve_monster_death` unconditionally adds the dead ref to monster discard and also appends it to souls when `has_soul`. Minimal routing and a demo conservation assertion belong in the next pack; the complete death/holding/destination transaction stays R24.3.
- Monster and character registry lookups silently fall back. The loot factory already rejects unknown IDs; production input validation must run before mutation. Keep named synthetic test fixtures explicit. This is distinct from edition/physical catalog reconciliation at R26.
- Gameplay reward draws use the R20.1 bounded draw provider and report any unfulfilled amount through the existing reward event. R20 retains origin-aware movement and R24 retains staged reward and death operations.
- Triggers capture their controller and other roles at observation. The ability engine binds pre-stack choices before placing one entry per printed occurrence. Multi-instruction entries use the R23.2 continuation.
- `Game.step` authorizes pre-stack and resolution decision responses using a supplied actor. Raw Game is still passed to bots. R17 supplies the viewer boundary.
- Log append is not dispatch. Existing combat replacement/prevention, duration and forced attack components are useful but not universal. R23 owns timing, temporary beneficiary deltas and obligation sequencing; R24 owns semantic resource/damage/death transactions and committed events; R25 owns derived live stats/eligibility. The full replay and research contracts stay R18/R19.

The deterministic baseline figures below remain historical. The next Demo Pack reruns a reusable version of the same 20-seed diagnostic, records per-seed cap reasons and replay evidence, and blocks on engine invariant failures or reproduced refill deadlocks. It is not yet the research runner. Do not infer a 100% completion or throughput guarantee from the prior suite.

## Shared execution contracts

Each contract has one implementation owner. Consumers extend it instead of creating a second system. The table moved here from the roadmap on 21 December 2026 and keeps its original wording, so some rows still describe their first integration as future work. The owner sections below record what shipped: [R16.1](#r161-stack-metadata), [R16.2](#r162-printed-ability-sequences), [R17](#r17-early-viewer-and-cli-slice), [R20.1](#r201-identity), [R23.1](#r231-public-decisions-and-captured-context), [R23.2](#r232-execution-continuation-contract) and [R24.1](#r241-resource-transactions).

| Owner | Required contract and measurable first integration |
|---|---|
| R20.1 identity | Keep immutable definition ID, unique physical `CardRef.instance_id`, and deterministic zone/incarnation token separate. Slot is a location, not a target identity. Cover/uncover and actual zone changes invalidate prior incarnation targets; control changes preserve physical identity and counters, with incarnation behavior determined by the rule for that move. Register ability-free cards too. The early slice hooks existing entry/exit paths for currently targetable objects; the later movement slice expands coverage to new zones and operations. Target lookup verifies expected incarnation/location and eligibility; test replace, cover, return and stale selection. Reuse `ZoneIdentityRegistry`, do not replace physical IDs with UUIDs. |
| R16.1 metadata | Extend immutable `StackItem` with kind, entry ID, source ref/incarnation or last-known snapshot, ability ID/mode and captured controller; distinguish loot, activated/triggered ability, die, combat damage, death/system entry. Typed filters, not labels. R23.1 owns capturing trigger/event/actor context; R16 consumes it without rereading a mutable instance. |
| R23.1 decision/context | Public `legal_commands/get_legal_actions` and `Game.step` expose a pending decision with deterministic ID, authorized owner, stage, candidate/options and optionality. Bind actor to authenticated/trusted seat at the adapter boundary; command membership alone is not authorization. Distinguish active player, priority holder, source/ability controller, roller, decision owner and payer. Capture immutable context at rules-defined entry (including last-known source when needed); no mutable controller lookup at execution. Pre-stack targets chosen at placement; resolution-time choices generated from then-current state. Explicit no-eligible-target/decline outcome when rules permit. Wrong actor, old ID, duplicate response and invalidated target rejected without state change. |
| R23.2 continuation | Use explicit state/frame and instruction cursor with captured context, pending decision or child entry ID and completed-instruction state. Suspend only at a rules-defined interruption; resume exactly once after a legal response/child result, including nested roll/decision, no recursive resolver or Python generator as persistent state. Do not open priority merely because a sequence has multiple instructions; preserve and restore the correct window. Tests: delegated two-owner choice, nested child result, unavailable option and invalid duplicate response. R15 plugs in real roll child later. |
| R16.2 printed sequence | One cancelable entry per printed ability/loot play; ordered atomic effects executed by the R23.2 frame. Costs are committed before entry and not refunded on cancel; invalid compound costs remain atomic at R21. Cancel before resolution suppresses all instructions; a child roll/system entry is not an arbitrary ability cancellation target. Revalidate binding-time targets per the printed text and official fizzle rules; distinguish invalid-target fizzle from conditional instruction failure and card-specific partial resolution (do not assume a universal partial-success rule); source removal alone does not cancel an already stacked ability, while “this” requires a valid incarnation. Test Box!, Butter Bean and No!, including canceled loot discard once and source transfer before resolution. |
| R17 viewer/actions | Read-only viewer DTOs contain only permitted observations, enriched actions and decisions, no mutable Game, RNG, raw private logs or hidden deck order. Deck order/opponent hand identity is private by default; discard and covered slot cards are public by default (subject to card-specific exceptions). Owner/priority handoff in CLI clears previous private view. Project private look vs public reveal and per-recipient events; compare states differing only in hidden content for identical unauthorized observations and legal options. Trusted replay/debug remains privileged, not a bot interface. |
| R20.1 moves and R24 transactions | R20 owns origin-aware physical movement, draw/recycle and the conservation checker. One authoritative physical location (including holding/covered/retired zones); aliases are not copies. Zone commits drive subscription enter/leave exactly once. R24 owns semantic resource/damage/death operations consuming movement results, not a second zone engine. R23 owns event ordering; R24 emits committed typed results exactly once, R25 owns derived characteristics. |

**Migration choice:** retain legacy loot/treasure factories as adapters until their consuming release migrates them. Extend the shared Pydantic schemas only when an audited use case demands it. Prefer explicit serializable continuation state over callbacks/coroutines whose captured state cannot be inspected or replayed. A centralized physical move service is justified by conservation; a wholesale rewrite of Game, stack or YAML is not. The official [extended rules](https://foursouls.com/rules/extended-rulebook/) (Abilities, Decks, Covered in a Slot, Refilling Slots, Death, Dice Rolls and The Stack) distinguish new zone identity, source removal from target invalidation, mandatory immediate recycling and individual stack resolution from the special dice stages. Use these rules in the acceptance tests rather than arbitrary timing conventions.

## Execution boundaries

| Owner today | Preserve | Change at the first affected milestone |
|---|---|---|
| YAML → registry → in-play object | `MonsterDef` and immutable Pydantic `AbilityDefinition` describe a design. `CardRef` identifies a physical copy. `MonsterInPlay` and `AbilityInstance` hold damage, usage and transient modifiers. Legacy loot and treasure factories are valid execution paths. | In the early R20.1 identity slice track every targetable incarnation, including a monster without abilities. Keep physical ID, current zone entry, controller and original deck separate. A card returning to the same slot invalidates an old target. A copy overlay changes effective text, never physical ID or origin. |
| `base_rules.py` / `common/legality.py` → `Game.step` | Engine generates legal commands and validates membership. `engine/actions.py` enriches them for the CLI. | R23.1 adds owner-bound pre-stack decisions. R23.2 adds resumable execution. R17 projects actions, observations and event payloads for that viewer. Trusted replay keeps raw state. A bot chooses among supplied options; it never selects an arbitrary ID by inspecting the queue. |
| `Game.emit` → `EventDispatcher` → `AbilityEngine` | Typed subscriptions and per-entry unsubscribe, immutable event context, explicit costs, LIFO and seeded RNG. A log append alone does not dispatch. | R23 sends actual events once from the committing rule. Distinguish active seat, game controller, ability controller, actor, roller, target, and payer. Preserve last-known source and captured controller in a queued/stacked ability, even after transfer or exit. |
| Stack, effects and cleanup | `StackItem.stack_id`, existing all-pass loop and `PlayLootEffect` discard wrapper provide a single normal entry point. | R16 makes a printed ability one stack item containing ordered instructions. Pause only for a rule-defined response, child roll or decision. Current reverse-push-per-effect permits cancellation or priority between printed sentences. Test Box! cannot receive the benefit when destruction fails or its entire ability was canceled. |
| Mutating rules in `common/combat.py`, `effects.py`, `items.py`, `turn.py` | Keep definition validation outside the simulation hot path. Keep concrete operations and core state independent of CLI/agents. | R24 calls shared gain, damage, destruction, acquisition and death operations with a result, cause, and origin-aware destination. Replace one producer at a time; prove shop and kill-reward entry produce the same acquired item. R25 owns queries for live characteristics. |

### R26 roll-trigger monster pack

Four Base Game V2 monsters load from the monster registry with one printed triggered ability each. They use existing triggers, selectors and effects. One existing condition is extended.

- Cursed Horf (HP 1, DC 4, ATK 1; 3 cents) listens to `RollFinalized`. On a final 2, it deals 2 respondable ability damage to the roller. The roller can be the attacker or another player rolling off turn.
- Chub (boss; HP 4, DC 3, ATK 1; 1 soul, 7 cents) heals 2 HP on an attack roll of 1 against it, up to its printed HP. The heal resolves before the pending miss damage.
- Daddy Long Legs (boss; HP 4, DC 4, ATK 1; 1 soul, 7 cents) gives +1 DC until end of turn on an attack roll of 1 against it. The bonus applies to each face-up monster at resolution, itself included. A monster that enters later keeps its printed DC.
- Swarm of Flies (HP 5, DC 2, ATK 1; 5 cents) deals 1 ability damage to the player attacking it on an attack roll of 5. The damage resolves before the pending hit damage.

The extended rulebook defines the attacking player of an ability on an attacked monster as the player attacking that monster. The three attack-roll cards therefore listen to `CombatRollResult` only for attacks on their own incarnation. `event_target_is_ability_source` now also matches a `CombatRollResult` whose attacked slot holds the ability's current zone entry. `ConditionEvaluationState.of(game)` gives the trigger and replacement paths the zone entry of each monster slot. The event payload is unchanged. No existing card uses the condition on this event, and Four Souls+ V2 Bony keeps its current reading. Every trigger reads the final roll value.

Declared deviation: the rulebook names the game as the source of "they take damage". Cursed Horf and Swarm of Flies record the card as the source, as Cursed Psy Horf and Curse of Pain already do. No current rule reads that source. Public commands verify each card's stats and rewards, its trigger and non-trigger faces, wrong-seat and wrong-window rejections with unchanged state and RNG, and a single physical location. Each card registers one listener on entry and removes it at death. Coins go to the attacker, the soul of a boss goes to the attacker's soul area, and other monsters go to the monster discard. Policy-driven games replay identically and conserve every card. The CLI shows each name and its 1-based slot. Debug adds the attack command keys. This pack leaves the default demo profile unchanged. [Definitions](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_r26_combat_death_pack.py)

### R26 death-trigger monster pack

Five Base Game V2 monsters load from the monster registry with one printed triggered ability each. They use existing triggers, selectors, conditions and effects. No primitive, event payload, label, command shape or engine timing changes.

- Mulliboom (HP 1, DC 2, ATK 4; 6 cents) listens to its own `MonsterDied`. The active player, as controller, chooses a player and deals 3 respondable ability damage. The damage source player is the active player and the source card is Mulliboom.
- Dank Globin (HP 2, DC 4, ATK 2; 2 loot) listens to its own `MonsterDied`. The active player chooses a player, who then picks and discards up to two loot cards in two printed steps. An empty hand skips the step.
- Hanger (HP 2, DC 4, ATK 2; 7 cents) listens to its own `MonsterDied` and appends one shop slot. This is the first declarative use of `expand_slots`.
- Mulligan (HP 1, DC 3, ATK 1; 3 cents) does the same for one monster slot.
- Scolex (boss; HP 3, DC 5, ATK 1; 1 soul, 1 treasure) listens to `DamageDealt` while in a monster slot. When the source is Scolex, the damage is combat damage and the amount is positive, the damaged player discards a loot card of their choice.

Declared interpretations:
- A dead seat stays a legal target of "a player". The text does not say "living", and the engine offers every seat. The maintainer confirmed this.
- The forced player chooses the discarded cards. The rulebook treats a discard as an action done to loot cards in your hand.
- The rulebook's Refilling Slots rule, followed literally as the maintainer decided, says an empty slot refills "the next time any player would gain priority", while a monster slot emptied by a monster dying refills only after all steps of that death and the abilities that triggered off it. An added slot is treated like any other. Mulligan's new slot is not empty because a monster died, so it refills once Mulligan's trigger resolves, before the rewards; Mulligan's own slot refills after the rewards, at the death's final step. The engine already behaved this way: `service_pending_monster_refills` fills recorded vacancies at each resolution boundary except a dying monster's own slot, which `_finish_monster_death` fills. A card drawn into the new slot enters then. An event there resolves before the rewards, and if it kills the active player, that player still gains the rewards after the death penalty. A Mulligan killed by Bomb! while another monster's death trigger waits fills its new slot at once and its own slot at the end of its death, all before the outer death's damage and rewards. With an empty monster deck and discard, the new slot stays vacant while Mulligan still holds its slot, and after the rewards the dying slot recycles the Mulligan itself.
- Current limitation, unchanged by this pack: when the stack empties during a monster death, the engine moves on to the next death step without opening a further priority window, so the refill happens at that boundary and no player can act between a death trigger's resolution and the rewards.
- Hanger's new shop slot likewise fills at the trigger's resolution boundary, before the rewards; a card entering the shop resolves no ability. It stays vacant only when the treasure deck and the treasure discard are both empty.
- Current limitation: the engine refills a vacancy only when it is recorded. A new slot left vacant because its deck and discard are empty is not revisited when cards later reach that discard, although the rulebook says added slots must also be refilled when empty.
- Scolex reacts only to combat damage, with the condition `combat_damage` since the [second card pack](#r26-card-pack-2). No registered card makes it deal other damage. Its own miss damage already carries the card as `source_card_ref`.

When filled, the new shop slot is purchasable and the new monster slot attackable through public legal actions, and both show in observations and the CLI with 1-based positions. Like any vacant slot, a vacant added slot is not listed on the board. Public commands verify exact amounts, recipients and destinations, trigger order against rewards and refills, an event drawn into Mulligan's new slot resolving before the rewards, a Mulligan dying inside another monster's death completing before the outer death's damage and rewards, rejection of a wrong actor, a stale decision and an unoffered target with unchanged state and RNG, a single physical location, one listener registered on entry and absent after death, an off-turn kill by another player and a kill on a later turn that leave the choice, the damage source and the rewards with that turn's active player, no trigger on another monster's death, and replay with conservation. The CLI shows each public name and 1-based slot. Debug adds the attack command keys. This pack leaves the default demo profile unchanged. [Definitions](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_r26_combat_death_pack_b.py)

### R26 no-primitive pack C

Four Base Game V2 cards load from the existing registries with no new primitive, event payload, label, command shape or engine change. They stay outside the default demo.

- Troll Bombs (Bad Event Card, monster deck): "Take 2 damage!" An event ability triggered on its own `EventEntered`, targeting the active player with `deal_damage` 2 through the shared damage pipeline (prevention, `DamageDealt`, death). The event is discarded once its ability resolves and its slot refills.
- Dark Chest, first printing (Good Event Card, monster deck): "Roll- 1-2: Loot 1. 3-4: Gain 3 cents. 5-6: Take 2 damage." An `event_effect` `roll_branches` with inline `draw_loot`, `gain_cents` 3 and `deal_damage` 2 on all six faces. The active player rolls the die on the stack. The second printing (`b2-dark_chest_2`) has different branches and is not registered; the key `DARK_CHEST` leaves room for it.
- Suicide King (Passive Treasure Card): "Each time you die, before paying penalties, loot 3." A triggered `PlayerDied` ability with `triggering_player_is_controller` and three `draw_controller_loot` instructions. `PlayerDied` fires before `DeathPenaltyPaid`, so the cards are drawn first and the penalty's loot discard can take any of them.
- Razor Blade (Active Treasure Card, 3+ player card): "[Tap] Deal 1 damage to a player." An item activation with a `tap_source` cost, `target_type: player` and a printed sequence of `deal_damage` 1. Every seat is offered, including the owner and dead seats. The damage is respondable ability damage sourced from the blade and its controller.

Declared interpretations:
- An event's "you" is the active player, following the rulebook's monster-card rule.
- A dead seat stays a legal target of "a player", as in R26 pack B.
- "Loot 3" is three printed loot instructions in one triggered ability. This is declared equivalent to one loot-3 action because no current replacement distinguishes them. No `count` field was added.
- Death penalty ordering: the rulebook triggers death abilities before the penalty when unspecified, and Suicide King says so explicitly.

Deviations and limitations:
- Declared deviation: the rulebook makes the game the source of "take N damage". Troll Bombs records the event card as the source, as in pack A. Dark Chest's inline branch damage carries no source in its `DamageWouldBeDealt` and `DamageDealt` events, as Cursed Chest's does; its `DamageOutcome` takes the card from the stack origin, so the log reads "Damage from Dark Chest". No current card reads that source. A game-sourced damage primitive is a follow-up.
- Limitation: Razor Blade is a 3+ player card to be removed from solo and two-player games, but the engine has no player-count setup filter. It stays outside the default demo, and a custom two-player layout does not remove it.

Public commands verify each card's registration and absence from the demo, exact amounts, recipients and destinations (each Dark Chest face on either active seat, Troll Bombs hitting only the active player, a lethal event or blade damage running the death steps), Suicide King looting before the penalty and on another player's turn but not for another player's death, the blade's legal targets, tapping, recharge and destruction, rejection of a wrong actor, an invalid target, a repeat activation and off-turn commands with unchanged state and RNG, listeners registered once and removed, single physical locations, and replay with conservation. The CLI shows each public name and 1-based slot; debug adds command keys. [Definitions](foursouls/data/monsters.yaml) · [Treasures](foursouls/data/treasures.yaml) · [Acceptance](tests/acceptance/test_r26_combat_death_pack_c.py)

### R26 ready designs pack A

Seven Base Game V2 passive treasures load from the existing treasure registry with no new primitive, schema field, event payload, command shape or engine change. They stay outside the default demo. Each is a set of static abilities read live by the R25 continuous queries, so none registers an event subscription.

- Breakfast and Dinner: "+1 HP". A static `modify_controller_stats` with `max_hp_delta: 1`.
- Synthoil: "You have +1 to attack rolls." A static `modify_attack_roll` of 1. It raises the die result, capped at 6, not ATK.
- Steamy Sale!: "Shop items you purchase cost 5 cents less." A static `modify_controller_limits` with `shop_cost_delta: -5`.
- Empty Vessel: two statics with live `controller_resource_equals` conditions. `hand_size` 0 adds +1 ATK. `cents` 0 adds +1 to attack rolls.
- Champion Belt: a static `modify_controller_limits` with `attacks_delta: 1`, and the Curved Horn pair of `attack_roll_occurrence` and `modify_controller_stats` `attack_delta: 1`.
- Polydactyly: a static `modify_controller_limits` with `loot_plays_delta: 1`, and the same first-attack-roll ATK pair.

Declared interpretations:
- "+1 HP" is +1 maximum HP while the item is held. Gaining it adds an undamaged heart, so current HP also rises by 1 (6/6 from 5/5, or 4/6 from 3/5, so marked damage stays); no healing event is emitted. Losing it by transfer lowers the maximum and, if the holder has marked damage, removes one damage, as the rulebook's heart-container rule describes; the change is not healing (6/6 becomes 5/5 with nothing removed, and 4/6 becomes 4/5). Breakfast and Dinner stack.
- "First attack roll each turn" counts the controller's finalized attack rolls across every attack that turn, as Curved Horn does. A miss uses the first roll, a second roll of the same combat and a second attack get no bonus, and the count resets each turn. Because the engine adds this as ATK, a miss shows the monster's ATK.
- The extra attack and extra loot play apply only while the controller is the active player. Losing the item after the first attack removes the second attack.
- Steamy Sale!: the price floor is 0, so two or more copies make shop items free and never pay the player. The discount belongs to the controller only and applies from the controller's next purchase, so buying the card itself pays full price.
- Empty Vessel's two conditions are evaluated live for the current controller, so playing the last loot card, spending the last cent or a transfer turns each bonus on or off at once.

The discount does not apply to the top card of the treasure deck, which keeps its full cost of 10¢. [Purchase declaration](#r234-purchase-declaration)

Public commands verify registration with printed names, the exact hp and max hp, roll and ATK amounts, shop prices of 5 and the 0 floor with two and three copies, the allowance of exactly two attacks or two loot plays and the rejected third, the resets next turn, Empty Vessel toggling each bonus with the hand and the purse, rejection of a wrong actor, an absent slot, a third attack or loot play, and activation of a passive card with unchanged state and RNG, a single physical location with one active binding that follows the controller and leaves with the item, replay with conservation, and the CLI showing each public name and 1-based shop slot with command keys only in debug. [Treasures](foursouls/data/treasures.yaml) · [Acceptance](tests/acceptance/test_r26_ready_designs_pack_a.py)

### R26 Chest variants

Base Game V2 has two Good Events called Chest. `CHEST` maps [the cents printing](https://foursouls.com/cards/b2-chest/) to 1, 1, 3, 3, 6 and 6 cents. `CHEST_2` maps [the loot printing](https://foursouls.com/cards/b2-chest_2/) to 1, 1, 2, 2, 3 and 3 loot cards. The event roll belongs to the active player and resolves through the ordinary stack and refill lifecycle. Each event keeps its physical card ID into the monster discard pile.

The monster loader rejects explicit inline loot counts that are not positive integers. An omitted count means one card. The branch forwards the count to the existing draw proposal and recycling path. The maintainer ruled on 21 December 2026 that an exhausted loot deck and discard yield the cards available and the event completes. [Definitions](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_r26_ready_designs_pack_b.py)

### R26 ready designs pack B

Six Base Game V2 designs load from the existing monster registry with no new primitive, schema field, event payload, command shape or engine change. They stay outside the default demo.

- Hopper (HP 2, DC 3, ATK 1, 3 cents) and Pin (boss, HP 2, DC 4, ATK 1, 1 soul and 5 cents): "This takes no combat damage on attack rolls of 6." A `replacement` on `DamageWouldBeDealt` with `source_in_zone`, `event_target_is_ability_source` and `roll_equals` 6, effect `prevent_event`, the Carrion Queen shape. `prevent_damage_on_roll` is not used because it rolls a new die.
- Shop Upgrade!: "Expand shop slots by 2. The active player may attack an additional time this turn." Two event-entered triggers, as the card's dividing line shows: one with two `expand_slots` shop instructions, one with `grant_attack`.
- XL Floor!: "Expand monster slots by 1. The active player may attack an additional time this turn." Two event-entered triggers: one `expand_slots` monster instruction, one `grant_attack`.
- Famine (boss, HP 2, DC 3, ATK 1, Loot 3 and 1 soul, confirmed by the printed card): "When this dies, the active player skips their next turn." A `MonsterDied` trigger on the card with the `active_player` target and `skip_turn`.
- Chest (coins printing, `b2-chest`): "Roll- 1-2: Gain 1c. 3-4: Gain 3c. 5-6: Gain 6c." A `roll_branches` event effect with `gain_cents` 1, 1, 3, 3, 6, 6. See [Chest variants](#r26-chest-variants) for the loot printing.

Declared interpretations (extended rulebook, https://foursouls.com/rules/extended-rulebook/):
- Hopper and Pin: the 6 is the final attack roll after modifiers, since abilities check a roll as it resolves, so a natural 5 raised to 6 is prevented and a natural 6 lowered to a 1 is a miss that the monster does not prevent. Only combat damage, the damage that results from an attack roll, is prevented; ability damage such as Bomb! after a prevented 6 still applies. The combat preview lists the prevention on a pending 6 and not on other faces.
- Famine: skips accumulate per seat. A pending skip consumes that seat's next turn, including an extra turn, because a skip replaces the indicated event with nothing and replacements happen once per event. "The active player" is the player whose turn it is when Famine dies, so an off-turn kill skips the then-active player. The skipped turn has no start, draw or recharge.
- Shop Upgrade! and XL Floor!: the printed dividing line makes the expansion and the extra attack two abilities, each its own event-entered trigger, as for We Need to Go Deeper!. The active player chooses their order. Shop Upgrade!'s "by 2" is two `expand_slots` instructions. The rulebook is silent on simultaneous refills, so slots left vacant together refill by slot index ascending: the event's own monster slot, then new slots. That holds when the expansion resolves last; when it resolves first, the new monster slot refills at the next priority (the Refilling Slots rule above) and the event's own slot after the event leaves. The extra attack is optional ("may") and additive with other attack allowances.
- Chest: the active player rolls and gains the cents.

Limitations: no registered card grants an extra turn, so the extra-turn interaction is covered with a queued extra turn; an empty monster or treasure deck follows the existing recycling and vacancy rules; "Xl Floor!" keeps the name machinery's capitalization.

Public commands verify registration with printed stats, rewards and names, a natural 6 prevented and a 5 hitting, the final-roll reading with a roll-raising item and Godhead, ability damage after a prevented 6, rewards and the soul or discard destination, the Famine turn order (A, B, B, A), accumulating and off-turn skips and the consumed extra turn, the exact slots and refills of both events, additional-attack optionality, every Chest face for either active seat, rejection of wrong-actor, absent-slot and off-turn commands with unchanged state and RNG, a single physical location with each listener registered once and removed (two for each slot event), and replay with conservation. The CLI shows each public name and 1-based slot with identifiers only in debug. [Definitions](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_r26_ready_designs_pack_b.py)

### R26 ready designs pack C

Seven Base Game V2 designs load from the existing treasure and monster registries with no new primitive, schema field, event payload or command shape. They stay outside the default demo.

- Spoon Bender: "Add 1 to a roll." `control_roll` add `[1]` with `tap_target_type: roll`. The controller confirms the single value on resolution, as Godhead's holder picks one of two.
- Mini Mush: "Subtract up to 2 from a roll." `control_roll` add `[0, -1, -2]`, the Lucky Foot shape without the non-attack limit.
- The Compass, The Map and The Blue Map: "At the end of your turn, look at the top 4 cards of the loot / monster / treasure deck. Put them back in any order." A `TurnEnding` trigger with `triggering_player_is_controller` and `pile_operation` `reorder` 4, the first use of `TurnEnding` on an item and of `reorder` on the monster and treasure decks by registered cards. The Blue Map's page adds "You may", so only its reorder can be declined.
- I Can See Forever!: "Look at the top 6 cards of the loot deck. Put them back in any order, then loot 1." One event-entered trigger with `reorder` 6 and `draw_controller_loot`; the card has no dividing line.
- Sack Head: "Look at the top card of a deck. You may put that card on the bottom of that deck." Three tap activations, one per deck, each an optional `look_and_bottom`. One tap pays for one deck.

Presentation fix: the viewer's target label removed every leading arrow, space or minus sign, so Mini Mush's values read "1" and "2". It now drops only the arrow. No earlier card offers a negative value, and labels of the default demo are unchanged. [Observation](foursouls/engine/observation.py)

Declared interpretations (extended rulebook, https://foursouls.com/rules/extended-rulebook/):
- "A roll" is any player's pending roll, attack or not. A roll never goes above 6 or below 1, so adding 1 to a 6 leaves a 6 and a later subtraction starts from it. "Up to 2" includes 0.
- The reorder of The Compass and The Map is mandatory; the original order is one of the legal orders.
- The Blue Map's page reads "You may put them back", but the printed card has no "may". The rulebook lets a corrected card on the site override the print, and the page does not say whether this is such a correction. By maintainer decision of 21 December 2026 the reorder is optional (`optional: true`): the controller may decline before the first pick. Declining and keeping the order have the same result, and neither is visible to other seats.
- Sack Head's deck is a target named before the first period, so it is chosen, publicly, when the ability is put on the stack. Whether to bottom the card is chosen on resolution.
- A deck with fewer cards than printed shows the cards it has, without recycling first. With one card or none there is no order to choose.
- An event's "you" is the active player, also when another player causes the reveal.

Limitations: drawing the last card recycles the discard at once, as the rulebook asks, but a look never recycles. If a deck and its discard were both empty, cards discarded afterwards stay in the discard until the next draw, and a look in between shows nothing. This is shared with every deck look, such as Cain's Eye. The CLI stack panel shows only the name of an item with several activations, so an opponent reads Sack Head's chosen deck from the observation's ability but not from the panel; Incubus has the same presentation.

Public commands verify registration with printed names, each roll change for the roller and for another player with both bounds, a Chest payout after a changed non-attack roll, two items on one roll, exact new orders with the other decks untouched, the mandatory reorder of two maps and the optional one of The Blue Map, one trigger only on the controller's own turn, trigger order among several maps, a stolen map, the next draw and monster following the chosen order, short, empty and just-recycled decks, an off-turn reveal, a second event entering beside I Can See Forever!, both Sack Head choices on all three decks, and rejection of wrong-actor, spent, off-window and declined-mandatory commands with unchanged state and RNG. The other seat's observation is identical for different hidden orders. Bought cards have one location and one listener, removed when the card is lost, and policy games replay identically with conservation. [Treasures](foursouls/data/treasures.yaml) · [Event](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_r26_ready_designs_pack_c.py)

### R26 cents pack

One new pair of ability effects, `gain_cents` and `lose_cents`, and ten Base Game V2 designs built on it. The cards load from the existing treasure and monster registries and stay outside the default demo. No command shape or existing event payload changes.

`ChangeCentsDefinition` declares either effect with a positive `amount`. The loaders accept it on a triggered ability with exactly one player target, and in the `printed_sequence` of an item activation that targets a player. That player gains or loses. A gain is the existing `GainCentsEffect`. A loss is the new `LoseCentsEffect`: it proposes `CoinsWouldBeLost` with the reason `ability`, so one replacement applies directly and competing ones are ordered by the losing player, and it commits through `commit_coin_loss`. [Schema](foursouls/model/abilities.py) · [Item loader](foursouls/cards/treasures.py) · [Effects](foursouls/rulesets/common/effects.py) · [Registry](foursouls/engine/effect_registry.py)

- Eye of Greed: "Each time a player rolls a 5, gain 3 cents." `RollFinalized` with `roll_equals` 5; the item's controller gains.
- The Midas Touch: "Each time a monster dies, gain 3 cents." `MonsterDied` with no condition.
- Shiny Rock: "Each time you activate an item, gain 1 cent." `ItemActivated` of its controller. A character activates with another event and does not count.
- Greed's Gullet: "Each time you die, before paying penalties, gain 8 cents." `PlayerDied` of its controller, which fires before the penalty.
- Holy Dip (HP 1, DC 4, ATK 1; 1 cent), Cursed Keeper Head and Holy Keeper Head (both HP 2, DC 4, ATK 1; a rolled number of cents): the roller of a 1 gains 1, the roller of a 1 loses 2, the roller of a 4 gains 2.
- Keeper Head (HP 2, DC 4, ATK 1; a rolled number of cents): "Each time this deals combat damage to a player, they lose 2 cents." The Scolex shape on `DamageDealt`.
- Greedling (HP 2, DC 5, ATK 1; 7 cents): "When this dies, the active player chooses a player. They lose 7 cents." `MonsterDied` on the card with `chosen_player`.
- Curse of Greed: "At the end of your turn, lose 4 cents." `TurnEnding` of the cursed player.

Presentation change: the event log now reads "P1 loses 2c". It showed only the event name `CoinsLost`, also for the cent lost to a death penalty. [Log](foursouls/cli/render.py)

Declared interpretations (extended rulebook, https://foursouls.com/rules/extended-rulebook/):
- A player who has fewer cents than a loss asks for loses all they have ("If you don't have enough, lose as many as possible"). With no cents nothing happens. A loss is neither a payment nor a theft: no other player gains.
- "A player rolls" is any final roll of any player, attack or not, after modifiers and rerolls.
- Shiny Rock's trigger goes on the stack above the activation, so its cent arrives before the activated ability resolves, and stays if that ability is cancelled.
- Greedling's loss resolves before its 7-cent reward, so the active player who chooses themselves loses from the cents they had. The choice is made when the trigger is put on the stack and may be any player.
- When The Midas Touch and Greedling trigger on the same death, the Midas Touch pays first: monster abilities go on the stack before players' abilities, by the existing trigger order.
- Keeper Head reacts only to combat damage, with the condition `combat_damage` since the [second card pack](#r26-card-pack-2). Fully prevented damage takes nothing.

Public commands verify each amount and recipient on and off turn, faces that must not trigger, another source's damage or death, replaced and reordered gains and losses, losses with too few or no cents, a Soul of Greed claim, a cancelled activation, two cards triggered by one death, Greedling's choice by the active player only, rejected commands with unchanged state and RNG, entry and exit with one location and one listener, log lines, and identical replays with conservation. No registered card transfers a curse, so the transfer test moves Curse of Greed directly. [Treasures](foursouls/data/treasures.yaml) · [Monsters and curse](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_r26_cents_pack.py)

### R26 card pack 1

The [twenty designs](EFFECT_INVENTORY.md#r26-card-pack-1) needed no new effect, schema field, event or command. Most were registered before, some without a test of every case that a [complete](ROADMAP.md#definition-of-done) design needs.

| Change | Where |
|---|---|
| Judas and Lilith, HP 2 and ATK 1, start with Book of Belial and Incubus. | [characters.py](foursouls/cards/characters.py) |
| Book of Belial is a `control_roll` add with the options 1 and -1 on any pending roll. It is Eternal and also recharges at the end of its player's turn. | [treasures.yaml](foursouls/data/treasures.yaml) |
| **Rules change:** Soul Heart no longer offers a monster. Its sentence now says "Choose a player." | [loot.yaml](foursouls/data/loot.yaml), [en.json](foursouls/text/en.json) |
| Official titles for 3 Cents!, 4 Cents!, A Nickel!, Butter Bean! and Maggy. The card IDs stay the same. | [names.py](foursouls/cards/names.py) |

- **Panels and batches.** Every game of both panels, of the [reference batches](#r1813-and-r186-batch-runs) and of the [exposure pilot](#r19-exposure-pilot) has the same commands and events as before, although Soul Heart is in the demo decks. The combat bot plays no loot, and the scoring bot never gave a Soul Heart to a monster in those games. One digest changes. Game 63 of the combat batch stops at the cap while Soul Heart can be played, and the digest of a final state includes the offered commands. Two monsters are no longer among them.
- **Source of the texts.** The page of Book of Belial leaves out the tap symbol, and the page of Dice Shard has no text. Both follow the image of the printed card.
- **Declared interpretations.** The player of Book of Belial chooses between adding and subtracting when the ability resolves. A roll stays between 1 and 6. A character is not an item, so Butter Bean! cannot cancel its ability.
- **A shield with an amount on a monster.** The engine still supports it, but no registered card gives one now. One test sets it directly. The other tests that used Soul Heart on a monster use Yum Heart.

Each loot card and each starting item has a test of its cost, a response, a cancellation and a rejected command that leaves state, log and RNG unchanged. Each character has a test of its cost, of its use on another player's turn and of rejected commands. Nothing can cancel its ability, so a test checks that Butter Bean! is not offered for it. Random games with four seats, each with a play of all twelve loot cards, replay exactly with conservation. [Acceptance](tests/acceptance/test_r26_card_pack_1.py)

### R26 card pack 2

By maintainer decision the pack has two parts. The first one gives the starting items of Eve and Cain their printed effects, and completes three designs: Eve, The Curse and Sleight of Hand. The second one corrects six demo cards, and completes Boom Fly, Dinga and Cursed Chest.

**First part.**

| Change | Where |
|---|---|
| Sleight of Hand has three activations, one for each deck, like [Sack Head](#r26-ready-designs-pack-c). Each is a mandatory `reorder` of 5. It needs no new code. | [treasures.yaml](foursouls/data/treasures.yaml) |
| The Curse triggers on `TurnStarted` and asks for a deck with the new selector `chosen_deck`. Its tap uses the new activation target `discard`. | [treasures.yaml](foursouls/data/treasures.yaml), [target_resolver.py](foursouls/engine/target_resolver.py) |
| Both abilities bind a `PileTarget`, a deck or a discard, and run one new effect, `move_pile_top`. It moves the top card to the other pile of the same deck. | [target.py](foursouls/model/target.py), [movement.py](foursouls/rulesets/common/movement.py), [game_zones.py](foursouls/engine/game_zones.py) |
| The new event `PileTopMoved` is public and names the card, because both moves show it in the discard. | [events.py](foursouls/engine/events.py) |
| Eve is a character of the [trial deck](#r26-trial-deck). Sleight of Hand is not in it, because Cain is not complete. | [profiles.py](foursouls/profiles.py) |

**Declared interpretations** ([extended rulebook](https://foursouls.com/rules/extended-rulebook/)):

- The deck or the discard is a target named before the first period. So it is chosen, publicly, when the ability is put on the stack.
- The card is the one on top when the ability resolves. If a loot card goes to the discard in response, The Curse returns that one. If the order of the deck changes in response, the new top card is discarded.
- An empty discard cannot be chosen, and neither can a deck when its discard is empty too. If the chosen pile has no card left on resolution, the ability fizzles.
- A deck that gives its last card is made again at once from its discard, which already holds that card.
- The Curse acts before the loot step, so its player can discard the card they would draw.
- Neither item says that it recharges at the end of the turn, so both recharge at the start of their player's turn.

**What changes in play.** With two seats the demo decks deal Isaac and Maggy, so both panels and the reference batches stay as they were. With three seats Cain is at the table, and his player is now asked before they pass while the item is charged. The scoring bot does not use the item, so ten games with three bots have the same length as before. With four seats Eve changes the [games](#r17-bot-seats-in-the-cli).

**Limits.** The scoring bot never taps the two items, because their abilities have an ID of their own. It chooses the deck of The Curse at random. The stack panel of the CLI names the deck of Sleight of Hand in the line of the chosen ability, and the pile of The Curse as its target.

[Acceptance](tests/acceptance/test_r26_card_pack_2.py)

**Second part.**

| Change | Where |
|---|---|
| Boom Fly has its official data (HP 1, DC 4, ATK 1, 4¢). When it dies it deals 1 damage to each player, with the new effect `damage_each_player`. | [monsters.yaml](foursouls/data/monsters.yaml), [effects.py](foursouls/rulesets/common/effects.py) |
| Dinga has its official data (HP 3, DC 3, ATK 1, a rolled number of cents). It doubles its rewards when it dies on an attack roll of 6, with the ability of the V1 card. It needs no new code. | [monsters.yaml](foursouls/data/monsters.yaml) |
| Cursed Chest runs a `search` of the treasure deck on a 6. The search has a new filter, `guppy`, and a new destination, `gain`. A face of `roll_branches` can now hold a pile operation, which can wait for a choice. | [pile_operations.py](foursouls/engine/pile_operations.py), [dice.py](foursouls/engine/dice.py) |
| The new event `ItemFound` is public and names the gained card. | [events.py](foursouls/engine/events.py) |
| Mega Fatty, Keeper Head and Scolex have the new condition `combat_damage`. | [condition_evaluator.py](foursouls/engine/condition_evaluator.py) |

**Declared interpretations** ([extended rulebook](https://foursouls.com/rules/extended-rulebook/)):

- **Boom Fly.** The active player controls the ability, so the damage starts with them and goes on in turn order, also when another player killed the monster. Each player's damage waits on the stack and can be prevented. All of it resolves before the rewards. The card is the source, because it "deals" the damage.
- **Dinga.** The final attack roll counts, after rerolls and bonuses. So a 5 with Meat! doubles the rewards. A death by a bomb never does, even after a 6 in the same fight. The reward roll is not an attack roll. It is made once, and a doubled reward pays twice its face in one gain.
- **Cursed Chest.** The rulebook says nothing about a search. The active player alone sees the treasure deck. If it holds a Guppy item they must gain one, and choose which. The gained card is public. The deck is shuffled afterwards, also when there was nothing to find.
- An effect that stops the gain leaves the card in the deck. One that raises it adds nothing, because the search finds one card. No registered card does either.

**What changes in play.** The three monsters of the last row play every game as before, because they deal no other damage. That change alone left both panels, all the reference batches, the exposure pilot and the trial deck identical. The other three cards change most games on purpose:

| | Before | Now | Games that differ |
|---|---|---|---:|
| Fixed panel | 20 wins, 49,775 commands | 18 wins and 2 caps, 50,170 commands | 18 of 20 |
| Second panel | 10 wins, 13,306 commands | 10 wins, 12,689 commands | 9 of 10 |
| [Combat bot, 0¢](#r1813-and-r186-batch-runs) | 85 wins and 15 caps, 262,937 commands | 77 wins and 23 caps, 283,271 commands | 90 of 100 |
| [Scoring bot, 0¢](#r19-scoring-policy) | 100 wins, 121,406 commands | 100 wins, 132,314 commands | 94 of 100 |
| [Scoring bot, 3¢](#r19-scoring-policy) | 100 wins, 116,425 commands | 100 wins, 126,679 commands | 95 of 100 |
| [Trial deck](#r26-trial-deck) | 100 wins, 201,428 commands | 99 wins and 1 cap, 203,920 commands | 100 of 100 |

Dinga has 3 HP and no longer 1. Boom Fly needs a 4 and no longer a 2, and hurts everyone when it dies. So the games of the batches are longer, and those of the combat bot, which never buys or plays loot, reach the cap more often. Every capped game ends in a win when it goes on. All the games of the trial deck change also because its monster deck has three more cards.

**Limits.** No demo deck holds a Guppy item, so there a 6 of Cursed Chest only shuffles the treasure deck. The trial deck holds two since the [third pack](#r26-card-pack-3).

[Acceptance](tests/acceptance/test_r26_card_pack_2_corrections.py)

### R26 card pack 3

By maintainer decision the pack has two parts. The first one completes five designs: Guppy's Head, Guppy's Paw, V. The Hierophant, Tarot Cloth and Boomerang. The [second one](#r26-card-pack-3-second-part) completes three.

| Change | Where |
|---|---|
| Two new hand operations. With `give_to_controller` the giver chooses one of their loot cards. With `steal_at_random` the seeded RNG of the game does. | [hand_operations.py](foursouls/engine/hand_operations.py) |
| The event `LootTransferred` names the card for its two players only. The others see `HiddenLootTransfer`, with the two players and no card. | [events.py](foursouls/engine/events.py), [observation.py](foursouls/engine/observation.py) |
| An item can target `other_player`, everyone but the player who activates it. | [items.py](foursouls/rulesets/common/items.py) |
| The instruction `pay_hp` takes HP on resolution. A printed sequence can ask for a player after it. Without enough HP the ability stops there, which is the "if you do". | [effects.py](foursouls/rulesets/common/effects.py), [treasure_handlers.py](foursouls/cards/treasure_handlers.py) |
| `capped_shields` is a list of shields on a player or a monster. Each one prevents up to its number of one damage instance and is then gone. They end with the turn, and everyone sees them. | [replacement.py](foursouls/engine/replacement.py), [resources.py](foursouls/rulesets/common/resources.py) |

**Declared interpretations** ([extended rulebook](https://foursouls.com/rules/extended-rulebook/)):

- **Who chooses the card.** A player who gives a card chooses it, so the player of Guppy's Head never sees the hand. Nobody can refuse, for Tarot Cloth too.
- **Oneself and empty hands.** Guppy's Head can name its own player, and Tarot Cloth sees the 4 of its owner. A gift to oneself changes nothing, so nothing is asked. A player without loot cards gives nothing.
- **Tarot Cloth** reads the final result of every roll, attack or not.
- **Guppy's Paw.** The payment is not a cost of the activation, so a cancelled ability pays nothing. It is not damage either: no shield stops it and nothing that listens to damage sees it. A player can pay their last HP. They still choose who is protected, and then they die. A player who has died in response has no HP to pay, so nothing is prevented.
- **"The next instance of up to 2 damage"** is any next instance. The shield prevents at most 2 of it and the rest is dealt. A hit of 1 uses the whole shield.
- **Several preventions.** Each one applies once to the same damage, and who would take it chooses the order. For a monster the active player does, also when an attack hits it. So with a shield for up to 2 and a Soul Heart, a player can save the one they prefer. Equal shields apply one after the other without a question. The cap of Dry Baby counts first, which is always the best order for its player.

**What changes in play.** Nothing in the demo decks: both panels, the reference batches and the exposure pilot are identical. The [trial deck](#r26-trial-deck) got the five cards, so all its games changed: 99 wins and 1 cap as before, with 208,607 commands instead of 203,920. In those 100 games the bots played V. The Hierophant 76 times, Tarot Cloth moved 50 loot cards, and a 6 of Cursed Chest found a Guppy item 9 times. A test plays one of these games to the end.

**Limits.** The scoring bot never taps the three items, because their abilities have an ID of their own. It plays V. The Hierophant when attack damage waits on the stack, and counts these shields when it prices a fight. It gives the card that is worth the least cents. Once a shield for up to 2 is used up, the rest of the same damage follows the old order without a question. Without a shield of this kind, the game still applies a shield for a whole instance before a Soul Heart, without a question.

[Acceptance](tests/acceptance/test_r26_card_pack_3.py)

### R26 card pack 3, second part

IV. The Emperor, IX. The Hermit and XVIII. The Moon are complete. Each one looks at the top five cards of a deck (monster, treasure, loot), puts one on top and the rest on the bottom.

| Change | Where |
|---|---|
| The pile operation `one_on_top`, with the deck and the number of cards as parameters. It uses the private choice of Sleight of Hand and asks once. | [pile_operations.py](foursouls/engine/pile_operations.py), [abilities.py](foursouls/model/abilities.py) |
| A loot card can run a pile operation, with the type `pile_operation`. | [loot_handlers.py](foursouls/cards/loot_handlers.py), [loot.yaml](foursouls/data/loot.yaml) |
| Who does not see a private look now sees `HiddenPileLook`: who looked, at which pile and at how many cards. This also holds for the older cards that look at a pile, such as Sleight of Hand and the maps. | [observation.py](foursouls/engine/observation.py), [render.py](foursouls/cli/render.py) |

**Declared interpretations** ([extended rulebook](https://foursouls.com/rules/extended-rulebook/)):

- **The order on the bottom.** The rulebook says that the order of a deck changes only when an ability says so. These texts do not say "in any order", so the other cards keep the order they had. The player only chooses which card goes on top (maintainer decision, 28 December 2026).
- **Fewer than five cards.** The player sees the cards that the deck has. With one card or none, nothing is asked.
- **To look is not to draw, reveal or play.** No ability that listens to those sees it, and an empty deck stays empty.
- **When.** The five cards are those on top when the card resolves, so a response can change them. Who played the card chooses, also on the turn of another player.

**What changes in play.** Nothing in the demo decks: both panels, the reference batches and the exposure pilot are identical. The [trial deck](#r26-trial-deck) has the three cards, so all its games change. In the 100 reference games the bots play each of the three cards between 124 and 134 times. There are 96 wins and 4 caps, instead of 99 and 1. The four capped games are a little longer than the cap, and end in a win after 4,189–4,792 commands.

**Limits.** The scoring bot plays these cards but does not value the cards it sees, so it chooses at random among them.

[Acceptance](tests/acceptance/test_r26_card_pack_3_decks.py)

### R26 card coverage

One number says how much of Base Game V2 is in the game, like code coverage. On 28 December 2026 it is **122 of 287 designs, 42.5%**. It was 108 when the command was added, with a test-only change.

| Part | Where |
|---|---|
| The list: each design with its registered card and its public tests, or with what is missing | [base-game-v2.yaml](scripts/base-game-v2.yaml) |
| The command that prints the number and the missing designs, and checks the list | [card_coverage.py](scripts/card_coverage.py) |
| The tests of the command and of the list | [test_card_coverage.py](tests/unit/test_card_coverage.py) |

- **Registered cards.** There are 136. The list links 128 of them to a design. The other 8 are cards of other sets, or have no official page.
- **In the game, not complete.** 6 designs: Cain, two 3+ player cards (Razor Blade, Remote Detonator) and the three bonus souls. The list gives the reason for each.
- **Maintainer decisions of 27 December 2026.** Conjoined Fatty counts. A 3+ player card counts when setup removes it from a game of two. A bonus soul counts when it is settled who claims it if two players qualify together. A character counts when its starting item does. Mega Fatty, Keeper Head and Scolex counted although they reacted to any damage they dealt, because they only ever deal combat damage. Now they [name it](#r26-card-pack-2).
- **How the start was checked.** Titles, stats and rewards of the linked cards were compared with their official pages. Then trials outside the repository changed the loot, treasure and monster files, one value or one condition of a counted card at a time, and ran only the tests that the list names for it. They did not cover every event and target: for ten cards the list left out a test of a part of the ability, such as who pays when a roll is made on another player's turn. Those tests existed and are now in the list. On the ten cards 53 trials then changed the numbers, faces, events, targets and effects, and the named tests noticed 48. The other five change no game: the check that a roll monster is in its slot, on four cards, and Famine's target when it names the killer, because the engine records the active player as the killer. The first trials found missing tests, so there are [new ones](tests/acceptance/test_card_sentences.py): one for the printed stats and reward of all counted monsters, 45 then and 47 now, and some for the limits of an ability, such as a monster that must react only to its own death.
- **In CI.** The unit tests fail in the `pytest` and `static-and-coverage` jobs when a counted card or a whole test function disappears. They also fail when a counted monster leaves the test of the stats and rewards. The `pytest` job also prints the number, which takes about a second locally.

**Limits.** The command knows that a test function exists. It does not know whether that test is good, is skipped, or lost the one case that uses the card, and it does not read the official texts. It checks the number written in the list, so lowering that number is possible, but only with a visible change that a reviewer sees. [How to change the list](CODE_QUALITY.md#card-coverage)

### R26 trial deck

`base-game-v2-trial` is a [game profile](#r234-and-r18-game-profiles) with the complete Base Game V2 designs and no other card: 121 of the 287, so it is partial. Only Sleight of Hand waits for its character. A person chooses it at the start, in the CLI or in the page. The demo deck stays the default there, and diagnostics and batches keep their own.

| Part | Cards |
|---|---|
| Loot | 46 cards of 22 designs. 24 are coins |
| Treasures | 29, one of each |
| Monster deck | 60, one of each: 47 monsters, 9 events and 4 curses |
| Characters | Isaac, Maggy, Judas, Lilith and Eve, with their starting items |
| Start | 3¢, three loot cards, two shop slots, two monster slots |

- **Copies.** The maintainer chose them on 27 December 2026, and one each for the new cards of the second and third pack on 28 December. They are not the official distribution, and the deck is not balanced.
- **Only complete cards.** A test compares the profile with the [card coverage](#r26-card-coverage) in both directions. The only card that may be missing is a starting item whose character is not complete. So a card pack that completes a design [adds it here too](CODE_QUALITY.md#card-coverage).
- **Characters.** Each person chooses one, and no two seats share it. The seed draws those of the bots among the others, with an RNG of its own, so the choice changes no shuffle. `build_game(..., characters=...)` does the same from code. A saved game keeps the characters.
- **Texts.** Every card of the deck has [sentences](#r273-5-texts-of-the-cards-and-of-the-page), and none shows rule data.

**Games.** Master seed 0, games 0–99, scoring bot on both seats, 4,000-command cap: 96 wins (P1 41, P2 55), 4 caps, no errors, 216,061 commands, at least 612 for each game. Games 48, 52, 76 and 97 reach the cap, and end in a win after 4,189–4,792 commands. The SHA-256 of `games.jsonl` is `711d5a8877da84bb8168f8e303cd116e33ee58c9b937e0dd3432ab278bf562c7`. Measured on 28 December 2026, after the second part of the [third card pack](#r26-card-pack-3-second-part). With three seats, 25 games of 25 were won, with a median of 3,750 commands. With four seats, 15 of 15 were won, with a median of 5,653. The longest needed 9,658. By seat these games deal Isaac, Maggy, Judas and Lilith, so Eve is in none of them. With Eve against Isaac, game seeds 0–19 were all won, in 967–3,498 commands. Nothing here measures the strength of a card.

**Limits.**

- The scoring bot does not read many of these cards. In the 100 games it never played I. The Magician, and never activated Boomerang, Chaos, Decoy, Godhead, Guppy's Head, Guppy's Paw, Lucky Foot, Mini Mush, No!, Sack Head or Spoon Bender, although it had them.
- The deck has twelve souls. With four seats all of them can be taken while nobody has four. The game then goes on until a card makes a player destroy a soul, such as Wizoob or Curse of Loss.
- A change to the profile makes older saves unusable, like any change to the package.
- `--two-people` in the page still plays the demo deck.

[Acceptance tests](tests/acceptance/test_trial_deck.py) · [Test of the card list](tests/unit/test_card_coverage.py)

### R26 fixed-reward monster pack

Ten Base Game V2 definitions load through the existing monster registry and are available through normal setup with an explicit monster deck. Public commands verify printed stats, hit thresholds, Cod Worm's zero damage on a miss, once-only coins, loot and treasure, exclusive soul or discard destinations and refill. This pack leaves the default demo profile unchanged. [Definitions](foursouls/data/monsters.yaml) · [Acceptance](tests/acceptance/test_v2_demo_pack.py)

### R25.1–2 combat roll query

`attack_roll_outcome` derives the required roll, hit or miss, and effective attack stat from the supplied die value and current combatant stats. Attack resolution uses the same query before stacking damage. The public Magician scenario exercises the switch from miss to hit after changing a pending die. This covers the query needed by R17.3, whose combat preview now consumes it. Broader derived stats and continuous roll modifiers have separate acceptance criteria.

### R25.1 ordinary characteristics

Controlled items can grant their current controller ATK and maximum HP.
Controller changes reconcile remaining HP after the atomic transfer. A maximum
HP decrease removes excess marked damage without emitting a healing event.
A monster's own static abilities can raise maximum HP or adjust ATK and
evasion. Combat, healing, recovery and public observation reuse the same
queries. Temporary bonuses from resolved abilities retain their existing
incarnation and duration semantics. [Public acceptance](tests/acceptance/test_r25_stats.py).

### R25.2 roll, turn and shop queries

Controlled items can modify finalized rolls, the end-phase hand limit, ordinary
turn allowances and the shop price. A signed modifier is derived from the
current controller's items when the rules need the value. Loot play and
purchase usage persists for the turn. Ordinary attacks and resolved extra
attack grants use the existing attack allowance paths. The price at the moment
of the choice drives command metadata and payment, after the
[purchase declaration](#r234-purchase-declaration). The player chooses the
[end-of-turn discards](#r234-end-of-turn-discard). [Public acceptance](tests/acceptance/test_r25_limits.py).

### R17.6 integrated CLI exit

The integrated CLI exit is covered across the viewer/CLI, owner-bound decision, R23 cross-window timing, and finalized-roll acceptance tests. Coverage verifies opponent-hand and secret deck-order noninterference, exact offered menu actions, read-only inspection/navigation, direct-command parity, paid off-turn responses, pending dice, stale target rejection, pass-only advancement, private reward projection, and terminal handoff clearing. The full Python 3.11 suite passed with 901 tests and one skip. QG1 passed on Python 3.12. CLI setup and quit smoke passed. GitHub CI remains the publication gate.

### R17.2 CLI card and ability menus

After selecting a card or physical copy, the terminal returns its sole offered action or takes the user to the required ability or target choice. Item actions carry a readable cost and effect label from their registered definitions. Multiple modes and the exact referee commands stay distinct, and navigation leaves referee state untouched. [Viewer and terminal acceptance](tests/acceptance/test_viewer_cli.py)

### R17.3 damage targets, chosen modes and decision prompts

A seat's `Observation` says who a waiting damage entry will hit, which ability of a card was chosen, and what a pending choice asks. The CLI shows all three. Nothing is added to commands, events, traces or `PendingDecision`: the text is read from the live game each time a seat looks.

| Field | Content |
|---|---|
| `StackView.targets` | For ability and combat damage, the player or monster that the entry would damage now. It is empty when the damage no longer applies, for example because the monster has left its slot. The CLI then writes "no one, it no longer applies" and never names the monster that took the slot. |
| `StackView.mode` | The printed description of the chosen ability, for an item that offers more than one. In the current cards these are Sack Head and Sleight of Hand, whose descriptions name the deck, and Incubus. It is empty for every other entry. |
| `DecisionView.prompt` | One English sentence, for example "Wizoob: choose a soul to destroy". The only card it names is the source of the choice. The owner reads the offered cards in the actions. |
| `DecisionView.options`, `min_choices`, `max_choices` | How many choices are offered, and how many one answer takes. `min_choices` is 0 when the choice can be declined. `max_choices` is always 1, because an effect that takes several asks once for each. For an item payment or a new deck order, the prompt gives the position, for example "(2 of 4)", only when it asks for more than one. The choice of who receives a given item never has a position. |

Only the owner of a choice receives its `DecisionView`. Every choice of a production card or curse has its own wording, and a test fails when a new target choice has none. An unknown one still gets a plain text such as "choose a player". [Prompts](foursouls/engine/decision_prompts.py) · [Acceptance](tests/acceptance/test_decision_prompts.py)

### R17 bot seats in the CLI

At setup a person first chooses the cards: the demo deck, which is the default, or the [trial deck](#r26-trial-deck). Then each seat goes to a person or to one of the policies in [registry.py](agents/registry.py). One seat must be a person, so the last one is not offered to a bot when all the others have one. `run(game, bots={...})` does the same for a game built from code.

- **What a bot gets.** Its own seat's `Observation`, with the offered commands, like in a batch. Its RNG is separate from the one of the game. The seed comes from the game seed and the seat position, so the same setup and the same choices repeat the game.
- **Handoff.** With two or more people, the terminal asks for it before the first prompt and at each change from one person to another. With one person it never appears.
- **What a person reads.** All the events since their own last choice, through their own view, even if another person played in between. A bot's draw appears without the card.
- **Presentation.** Bots can play hundreds of commands between two prompts. So at a table with bots the events come before the board, and passes are left out. A table of people keeps the old order and text.

**Length of a game.** The demo decks hold nine souls, so with three or more seats all of them can be taken while nobody has four, and that game [never ends](#r19-scoring-policy). Quit with `q`. With the scoring bot on every seat, `mixed-edition-demo-3c` and game seeds 0–9, nine games with three seats were won in 1,141–3,491 commands, and that of seed 8 was still open after 4,000. With four seats, six were won in 1,759–3,449 commands, and those of seeds 0, 2, 4 and 8 were still open after 4,000. Measured on 28 December 2026 with the seeds that the CLI gives to its bots, after the [second card pack](#r26-card-pack-2). The four-seat acceptance game uses seed 50, which ends.

[Acceptance tests](tests/acceptance/test_cli_bot_seats.py)

### R17 and R18.6 save and resume

A game that was set up in the terminal saves itself at the end of every turn, also the turn of a bot, and when a person quits. `python -m foursouls.cli --load FILE` continues it. A game passed to `run(game)` from code is not saved, because nothing says how to build it again.

- **File name.** The program names the file after the date and time of the first save, for example `2026-12-24_18-05-09.json`, in `.foursouls/saves` of the home folder. The clock is read only for this name, never by the engine or the replay.
- **One file for each game.** Every save replaces the one before. A game continued with `--load` goes on saving to the file it came from. A finished game keeps the save of its last completed turn, and the game never deletes a file.
- **When a save fails.** The game goes on. The reason stays on screen at every prompt until a save works, and the next turn tries again.

- **What the file holds.** The profile ID, the seed, the seats and their bots, the characters if they were chosen, every command with its seat, the state of each bot's RNG, a digest of the game state, a fingerprint of the code and a checksum of the file. [Format and replay](foursouls/saves.py)
- **Loading.** The game is built again and every command is played again, only if the game offers it. The bots are not asked again. Then the state digest must match. Nothing is shown before that check.
- **After loading.** The person who had to choose sees the same screen, with the events they had yet to read. With two or more people, the terminal first asks for that person.
- **Refused files.** A damaged file, another file format, a profile that does not exist, or different game code. The CLI prints the reason and exits with code 2.
- **Same code.** The fingerprint covers every file of the `foursouls` and `agents` packages, except `__pycache__`. It does not use Git, so an installed game has it too. It is taken when the program starts, so files that change during a game do not change it. Line ends do not count. Any other change to these files makes older saves unusable, even a change to a text on screen.
- **Hidden cards.** The file reveals hands and decks to anyone who opens it, and the CLI says so before the setup of a new game.
- **Writing.** The new content is written beside the old file first, so a failed write keeps the old save. A file inside the two package folders is refused, because it would change the fingerprint.

Ctrl+C leaves without a new save, because a command may be half done, and shows how to continue from the last one. A closed window loses only the turn in progress. A game of 1,000 commands gave a file of 55 KB, which loaded in 0.4 s on the maintainer's computer.

[Acceptance tests](tests/acceptance/test_cli_save.py)

### R27.1 local web client

`python -m foursouls.gui` plays a game in the browser of the same computer. It started as a prototype scene with real commands. The [whole game](#r273-5-whole-game-in-the-page) came later. It has no saves and no artwork. The [comparison](docs/GUI_TECHNOLOGY.md) says why it is a web page.

| Part | Role |
|---|---|
| [hosting.py](foursouls/hosting.py) | Bots, forced passes and unread events. The CLI uses the same code. |
| [scene.py](foursouls/gui/scene.py) | Turns one `Observation` into texts and places on the table. |
| [story.py](foursouls/gui/story.py) | Turns the events that a seat can see into [sentences](#r272-3-what-happened-in-the-page). |
| [choices.py](foursouls/gui/choices.py) | Words the question and the buttons of a choice. |
| [session.py](foursouls/gui/session.py) | `Session` holds one game, gives each seat its scene and plays the offered action it sends back. `Lobby` starts the games of one person. |
| [web.py](foursouls/gui/web.py) and [page/](foursouls/gui/page/) | The local server and the page. The page holds no rules. |

- **Offered actions only.** The page sends the number of the scene and the number of an offer. A wrong seat, an unknown offer or an older scene is refused, nothing is played, and the page draws the current table.
- **Passing.** The button passes priority for its own seat only, and says so. As in the CLI, a pass that is the only offer is played without asking.
- **Fixed buttons.** End turn stays visible, and is grey when the game does not offer it. Pass is not shown beside End turn when it changes nothing. The [choices](#r272-3-the-choices-in-the-page) say more.
- **Keyboard.** Tab, Enter, digits for the choices that are open now, P, E and Esc. A held key acts once. Every button has a readable name.
- **Double click.** A mouse click in the half second after a new scene or after Go back is ignored, because it was aimed at the buttons before.
- **What a person reads.** The last four turns, with the lines since their own last choice marked as new, also when two people play.
- **Local only.** The server listens on `127.0.0.1` with a free port. It refuses another host name, another origin, and a POST without an origin. Each link holds a random secret that opens one seat. The secret never takes part in the game.

**Limits.** Digits reach the first nine choices, and the others need Tab. Tried by hand in Edge on Windows only, and the night test plays it in Chromium on Linux. No check of a PR runs the script of the page: the [browser test](#r272-3-the-browser-test-of-the-page) runs at night.

[Acceptance tests](tests/acceptance/test_gui_scene.py)

### R27.2-3 what happened, in the page

A player always reads what happened and why. The maintainer and the AI first played and read 17 games, and listed 18 defects. This part fixes eleven of them. The [next one](#r272-3-the-choices-in-the-page) fixes the other seven.

- **One step at a time.** After a choice, the new lines appear one by one in a strip that stays at the top of the window. Each stays between 0.9 and 2.4 seconds. A long story goes faster, so it never takes more than 15 seconds. The old table stays until the end. A click, Enter or almost any other key shows everything at once, and never chooses a card by accident.
- **The die.** Every die shows its face, and the one before if it changed. While it waits it says what it would do: "would miss", "would take 1 damage", or the effect of the card for that face. A bonus counts at once: with Meat!, "A's roll is 2, which counts as 3: would hit." What adds damage, such as Horf, is listed apart from what protects.
- **One line for each effect.** "Blank Rune: rolled 3. Each player takes 3 damage." The effect comes from the data of the card. The same goes for the other cards with a die, for the rewards in cents and for The Duke of Flies.
- **Why a death.** "P1 dies: 3 damage from Blank Rune." The cause is the last damage that the player took, the HP they paid, or the card that kills. It does not come from `PlayerDied`, which names the attacked monster also when a bomb kills.
- **Abilities.** An ability whose effect has no event of its own shows its rule in quotes, for example `Mega Fatty: "Each time this deals combat damage, it heals 1 HP."` The rule of an item starts with the name of its player, because it says "you". The same goes for an exchange of hands with Chaos or Incubus, and for Headless Horseman when it does not die.
- **Souls and discards.** A destroyed soul has a line of its own, "Clotty, a soul, is destroyed by Wizoob." A forced discard names its source, such as Curse Of Amnesia.
- **Choices.** Each button says what it does. Cain's Eye asks where the card goes. Two abilities that trigger together are offered as "Cain's Eye first, then Golden Horseshoe", because the one put on the stack first happens last.
- **Where the last turns are kept.** In the `Session` of the page, and nowhere else. It keeps for each person only events that an `Observation` had already filtered for their seat, and the answers of that person. The engine, the traces and the saves do not change.
- **The engine side.** `DecisionView` has two more fields, `purpose` and `abilities`. They are computed from the pending decision and never stored. `Observation` has the attack and the dice with their bonuses, in `combat_forecast` and `counted_rolls`, and an event of its own for a monster that survives, `MonsterSurvived`. The preview that the CLI and the bots read is the same as before. The CLI has one new line, "Headless Horseman would die, but stays in play".

**Limits.** The lines name players and say "you" only inside a quoted rule. After Incubus the page gives its rule, and not which cards changed hands. The [browser test](#r272-3-the-browser-test-of-the-page) skips the steps in time, so they were tried in Edge only. The CLI keeps its own lines.

[Acceptance tests](tests/acceptance/test_gui_story.py)

### R27.2-3 the choices, in the page

Before a choice, the player reads what it will do, or why a card cannot be used. This part fixes the last seven of the 18 defects.

- **The next step.** The Pass button names what follows if every player passes, such as "Pass. Next, if nobody responds: A's roll stays 3: it hits Fly." It names the top of the stack, a die with its value, the next phase, the next turn or the hand limit. `next_step` in [turn.py](foursouls/rulesets/common/turn.py) computes it, and `on_all_passed_empty_stack` acts on the same answer, so the text and the game cannot differ. The behaviour of the engine is the same as before. The text uses only what the seat can see.
- **A pass that changes nothing.** With an empty stack in the action phase it is not shown beside End turn. The engine still offers it, so the CLI and the bots have the same actions as before.
- **A revealed monster.** An attack on the deck shows the HP, attack and evasion of the card and asks which monster it covers. The numbers are those that it will have on the table. Covering Stoney gives an evasion one lower, so then each button has its own.
- **The charge.** Only an item with a tap ability says "charged" or "exhausted". Cain's Eye says neither. The CLI still shows the charge of every item.
- **What cannot be used.** Each loot card in hand gives the reason when it cannot be played: no play left, another player's turn, too early, no die, nothing to cancel, or a purchase or an attack that waits for its choice. While a decision has its own question, the cards give no reason. A purchase without enough cents says the lowest price and that it still uses up a purchase. During a purchase that can pay only for a shop item, the treasure deck says its price.
- **A change to a die.** Each value says its result with the bonuses, the damage and what changes it: "Change 5 to 6: would hit. Pin would take 1 damage. Protection: Pin prevents it." For the die of a card it gives the effect of the new face. It also quotes the rule of each card that triggers on that face, such as "First comes Cursed Horf: "Each time a player rolls a 2, they take 2 damage."" In an attack those abilities resolve before the damage, and only "When this dies on an attack roll of 6" comes after it. The line of a die that waits on the stack says the same.
- **The order of the effects on some damage.** Each button says what applies, in which order, and the damage that is left: "First Horf (+1 damage), then the shield for up to 1: A takes 1 damage."
- **No way back.** Esc is named only beside a picked card, where it works. A sentence says that an answer, or a button that acts at once, cannot be taken back.
- **Items that act by themselves.** Their line names them: "Tarot Cloth: A gives Butter Bean! to B."
- **The engine side.** `Observation` has five more fields, `next_step`, `next_turn`, `loot_plays`, `revealed_stats` and `roll_triggers`, and `DecisionView` has `outcomes` and `forecasts`. They are computed from the state and never stored. [choice_outcomes.py](foursouls/rulesets/common/choice_outcomes.py) reads the queries of the engine and changes nothing. `AbilityEngine.triggered_by` finds the abilities that trigger on an event, both for the queue and for these texts. Commands, traces, saves and the preview that the bots read are the same as before.

**Limits.** A pass with an empty stack gives the other players a moment to act, and in the page a person can no longer give it to them. They can still act after an attack, a purchase, a card or the end of the turn. The bot of the page never uses that moment. The damage in the text of a die is that of the attack alone, and the quoted rules are not added to it. A die that prevents damage, such as The Duke Of Flies, counts as a failure in the text of an order, which then says the face that prevents it. A played card such as Bomb! does not show its target on the stack, so Pass does not name it ([R27.5](ROADMAP.md#open-follow-ups)). Two whole games were played in Edge, one with each deck.

[Acceptance tests](tests/acceptance/test_gui_choices.py)

### R27.2-3 the browser test of the page

Every night the CI plays whole games in the page of `main`, with a real browser and only the keyboard. If the script of the page breaks, the night check turns red. By maintainer decision on 29 December 2026 it does not run on a PR, so a PR that changes the page runs it by hand. [Night checks](CODE_QUALITY.md#night-checks) says what it compares and how to run it.

- **Dependency.** Playwright for Python, pinned, in the extra `browser`. Only the night job and a person who runs the test install it: the package of the player and the checks of a PR do not. It gives real key presses, the errors of the console and waits for a condition. The other choice was to drive the browser of the machine with no new package, which means writing and keeping our own client for the protocol of the browser.
- **Limits.** One browser on one system, and no comparison of screenshots. A story is shown at once after its first line, so its timing is not tested.

[page_games.py](scripts/page_games.py)

### R27.2-3 the layout of the table, in the page

The table is set like the real game, before the card images arrive. The [images](#r272-3-the-card-images-in-the-page) came after it. The background with a theme is still open.

- **Places.** The middle of the table is set like the real one. The treasure row is above the monster row, and each has its discard, its deck and then its cards. The loot deck lies above its discard, and the bonus souls are in a column beside it. The hand lies beside the items of its player.
- **Discards.** A discard shows the card on top and how many it holds. Its details list them all. A choice that concerns a deck or its discard is still made on the deck.
- **Keys.** A deck takes its digit after the cards of its row that can be chosen, so a key comes to an unknown card only after them.
- **Cards.** A card has the proportions of the official images, 962 by 1312. Its width follows the window. In a window 1366 by 768 the table is higher than the window, so the page scrolls to the hand. A hand that does not fit beside your cards goes below them, on a line of its own, and the table grows. A long reason or name can make a card a little higher. The colour says the family of a card.
- **Exhausted cards.** They are turned 90 degrees clockwise and are darker. The number of the key, the souls and "can be chosen" stay upright.
- **Souls.** The character counts them, up to the four that win. A soul is a card on the table only while it can be chosen, for example for Wizoob. The details of the character name them.
- **Numbers.** HP, evasion, attack, cents and loot have the icons of the printed cards. The words stay in the label that a screen reader says.
- **Details.** With a mouse or a keyboard they are a box beside the card, and on a phone they stay below the table. Those of a monster no longer repeat its name, stats and reward. They keep its shields, changes and covered cards.
- **Motion.** A die that is thrown rolls once. It stays still when the screen already shows that number. A card moves from its old place. A new card of the hand, the shop or the monsters comes from its deck. A number that changed lights up. If the system asks for less motion, only the colour changes.
- **A fault of the page.** When its script fails after the game answered, the page says that it cannot show the game, and writes the error in the console. Before, it said that the game did not answer.
- **Data.** `Spot` has two more fields, `look` and `numbers`, the scene has `discards`, and `Seat` has `has_character`, `souls`, `goal` and `numbers`. They come from what the seat already sees. The rules, the engine and the CLI are the same as before.

**Limits.** The page finds where a card was by its name, because the scene has no identity for a card. Two cards with the same name look the same, so a move can start from the other one. With many items the table is higher than the window. When two dice wait, their sentences are still one after the other. No check of a PR runs the script of the page: the [browser test](#r272-3-the-browser-test-of-the-page) runs at night.

[Acceptance tests](tests/acceptance/test_gui_scene.py)


### R27.2-3 the card images, in the page

With `--images FOLDER` the page draws the cards with the images of a folder of the player. Without it, the cards are texts as before. The repository and the package hold no image of a card.

- **Matching.** The folder needs `manifest.csv`, which gives the printed ID of each image and its path, also in a subfolder. The name of the file does not count. [images.py](foursouls/gui/images.py) turns a card of the game into its Base Game V2 ID, and a test compares every registered card with the [card list](scripts/base-game-v2.yaml).
- **A card without an image.** By maintainer decision on 29 December 2026 it stays in the game, on a blank card with its name. This replaces the decision of the day before, to take it out of the decks. The program lists these cards when it starts. The decks, the seeds and the games are the same with and without images.
- **Hidden cards.** A deck shows its back, also to a player who has looked at the card on top. The page gets the image only of a card that its player can see.
- **On the table.** What changes in the game lies on the image: HP and numbers, souls, the key, and why a card cannot be used. A discard shows the card on top, and an entry of the stack has a small image beside its sentence. The box of the details shows the image larger, with the rules text below it. [The cards and the players](#r272-3-the-cards-and-the-players-in-the-page) changed the first sentence: now only the numbers lie on the image, in place of the printed ones.
- **What the server gives out.** Only the images that the manifest matched, by ID and never by path. The program does not start with a path or a link that leaves the folder, a file that is not a PNG, JPEG or WebP image, two images for one ID, or no manifest. Other sites cannot load the images. They need no key of a seat, because they say nothing about a game.

**Limits.** The cards of other editions in the demo deck have no ID here, so they are always blank: Attack Fly, Bony, Gaper, Headless Horseman, Mama Mega and Mulliboil. The maintainer left their images for a future version. An image that disappears while the program runs is not drawn. In a window 1366 by 768 the table is still higher than the window.

[Acceptance tests](tests/acceptance/test_gui_images.py)

### R27.2-3 the cards and the players, in the page

The first of the four PRs for the maintainer's [ideas of 29 December 2026](ROADMAP.md#r272--r273--look-of-the-table): the cards, the souls, the decks and the players. It replaces the box of each player of the [layout](#r272-3-the-layout-of-the-table-in-the-page). The separate areas, the window of a choice and the turn number on the table are next.

- **Words.** No image has words on it. A card of text or a blank card writes only what no image draws for it: Eternal, the top card of a discard, an event. "charged" and "exhausted" are not written, because an exhausted card is turned. A card that can be chosen is lit and lifts. A screen reader still gets all the words, and the key of a card is a dot on its corner.
- **Why not.** The reason why a card cannot be used moved from the card to its details, and stays in what a screen reader hears.
- **Numbers.** A character shows the current HP and attack, and a monster HP, the die and attack. On an image the printed box stays, and only each printed number is covered, by a patch of paper copied from the same card, with a reddish smudge for attack, and written again in the same place and size. On the table the whole box, cut out of the card along its torn edge, is drawn 1.4 times as large with its foot where it was, so it grows over the art and never over the rules. A digit is then about 13 px high on a card 119 px wide, and the enlarged card keeps the printed size. The printed "+" beside the die stays while it holds, and so does the "!" of Mulliboom and of The Lamb. HP below the maximum is red and underlined. A monster that cannot be attacked, such as Stoney, shows "Ø" for its die, as does an attack of zero. A die of 6 has no "+", as on Little Horn. A card of text or a blank card shows the numbers with icons in a small box. The maximum is in the details and in what a screen reader hears.
- **Souls.** The won cards lie behind the character, as wide as it and upright, each a little lower than the one before, so only its bottom strip shows: the reward and the printed symbol. A turned character keeps only the strips. The total is beside them, and a player without a soul gets no room for either. A strip of a card of text or a blank card has the name, the symbol and "×2" if it counts two. No registered card counts two today, so only a test with a changed definition draws it.
- **Soul symbol.** The symbol beside the total, and on a strip without an image, is cut from the image of a card in sight that prints the symbol of one soul: a won soul or a monster on the table. No other image is asked for. Without one it is a white ghost drawn for this project.
- **Decks and discards.** The edges under a deck or a discard grow with its cards, up to 10 for 64 cards or more. The number is only in the details and for a screen reader.
- **Players.** The name is beside the character, with a flag on the owner of the turn and a light on who must act. Priority is told only to a screen reader. The coins are a pile seen a little from above, each coin on top of the one below, that grows up to 16, with the number. The loot cards in hand are "x/limit", red only over the limit: beside your hand, and at the end of an opponent's row. A player who is a target is their character.
- **End turn.** It is above the choices, so it does not move when they appear. The details box no longer opens when the page itself moves the focus to a card.
- **Data.** `PlayerView` has `hand_limit`, computed by the engine, and `game_loop.soul_value` says what one soul counts, for `soul_total` and for the page. `Spot` has `face`, `counters`, `worth`, `size` and `ghost`, a die has `kept` for its printed "+", and `Seat` has `acting`, `cents`, `hand` and `hand_limit`, and no longer `numbers`. The rules, the CLI, the bots and the panels do not change.
- **Font.** The folder of images may hold `font/numbers.ttf`, a font for the numbers on the cards. The server gives out that one file, at `/font/numbers.ttf`, on the same terms as the images, and `/font.css` names it only when it is there, so nothing is asked for in vain. The program does not start with a link that leaves the folder or a file that is no TrueType or OpenType font. By maintainer decision on 29 December 2026 the font is not part of the project, and the Content-Security-Policy gained `font-src 'self'` and nothing else. Without the file the numbers use a font of the system.

**Limits.** The places of the numbers are those of the official images of 962 by 1312, so an image with another layout gets patches in the wrong places. Where the art crosses the box, the patch covers a little of it, and the enlarged box on the table hides a strip of the art above it. On a turned character the numbers are upright on patches that turn with the card. In a narrow window the table is still long.

[Acceptance tests](tests/acceptance/test_gui_table.py)

### R27.3-5 whole game in the page

One person plays the scoring bot from the start to the victory without the CLI, on `mixed-edition-demo-3c` or on the [trial deck](#r26-trial-deck).

- **Start.** The page asks for a name of up to 20 characters and a seed of up to 15 digits. Both are optional. An empty name is Ann. An empty seed is a random number below one million. Any other value is refused with a message, and nothing starts. The same goes for a name with hidden characters, such as those that join emoji or some Persian letters. `--seed` accepts the same seeds.
- **Cards.** The page also asks for the deck, and the demo deck is the default. With the trial deck it asks for the person's character. The seed draws the bot's. A new game asks again, also on a page that was reloaded during the last one.
- **Seats.** The person sits first and plays the first turn, as in the CLI. The bot is Bob, or Ann if the person is called Bob.
- **The seed is secret until the end.** With the seed and the code, anyone can work out the hidden cards. So the page receives it only when the game is over. The exception is a seed given with `--seed`, which fills the start screen.
- **End.** The page shows the winner, the turn and the seed above the final table, and a button for a new game. The keyboard focus goes to the result and not to the button, so a last Enter does not leave the final table.
- **One game at a time.** A second start during a game is refused and shows the game in progress. The number of the scene goes on from one game to the next, so an old page cannot act in the new game.
- **Same game as the CLI.** The same cards, names, seed and choices give the same commands and the same final digest.
- **Two people.** With `--two-people` the game starts at once, with Ann and Bob and the demo deck, and the page cannot start another.
- **Errors.** The page refuses a name or a seed that it cannot use. Any other error inside the game is a fault, so its traceback appears in the terminal.

**Limits.** The page does not save the game. Closing the program loses it, but reloading or closing the page does not. Saves are part of [R27.8](ROADMAP.md#r27610--graphical-beta-and-release), by maintainer decision on 27 December 2026. Whole games were played in Edge on Windows with the keyboard only, and the [browser test](#r272-3-the-browser-test-of-the-page) plays more at night.

[Acceptance tests](tests/acceptance/test_gui_scene.py)

### R27.3-5 texts of the cards and of the page

Every card of the named profiles reads as a sentence, in the page and in the CLI. Before, 24 of the 35 deck cards showed rule data such as "window tap, type control roll, operation reroll".

| Part | Role |
|---|---|
| [en.json](foursouls/text/en.json) | Every text, by key. A text with a number can have the forms `one` and `other`. |
| [text/](foursouls/text/__init__.py) | `text(key, **values)` fills a text. An unknown key is an error. `word(family, value)` names a value of the engine and falls back to the value itself, so a new value never stops a game. |
| [cards.py](foursouls/text/cards.py) | Turns the rule data of a `CardView` into sentences. |

- **Two kinds of sentence.** A simple effect, such as `gain_cents`, has one template for its type, filled from the data. An ability with a condition, or with instructions of its own, has a sentence written for its `ability_id`, with its numbers from the data.
- **A changed rule.** [ability_sentences.json](tests/unit/fixtures/ability_sentences.json) holds the rule that was read when each ability sentence was written. If the rule changes in anything but the numbers that the sentence shows, a test fails until someone reads the sentence again.
- **An unexpected field.** An effect with a field that no template knows keeps its raw data. It never gets the sentence of a simpler effect. Cards outside the profiles can still show raw data.
- **What the engine does.** The sentences describe the engine, also where the official text differs. The [follow-ups](ROADMAP.md#open-follow-ups) list the differences found.
- **Stack names.** A triggered ability of a profile card has a name of its own, such as "Bony: attack bonus". An ability of another card shows the words of its ID.
- **Events.** Every public event has a sentence, without internal names such as `DeathPenaltyPaid`. A death outside a fight reads "Ann dies!", no longer "Ann is killed by unknown!".
- **The view is unchanged.** `Observation` still holds the rule data, because the scoring bot reads it. Commands, traces and digests do not change.

**Limits.** English only. The texts of the offered actions, the decision prompts, and the menus, board and setup of the CLI are still written in the code. They belong to the [languages](ROADMAP.md#r173-and-r27--languages). An older save cannot be continued, as after any change to the package.

[Text and key tests](tests/unit/test_texts.py) · [The sentences of the demo cards against the engine](tests/acceptance/test_card_sentences.py). The sentences of the other trial cards were read against their rule data. The [reviewed rules](tests/unit/fixtures/ability_sentences.json) hold those with an `ability_id`. Twelve cards have a sentence without one: Book of Belial, Chest, Chest 2, Dark Chest, Dice Shard, Godhead, I. The Magician, Judas, Lilith, Lucky Foot, Mini Mush and Spoon Bender. For nine of them `test_texts.py` checks the exact words, or the first and last line of a table of faces

### R23.6 cross-window timing

A public acceptance scenario runs with two, three and four seats and a non-first active player. An off-turn Blank Rune response clears previous passes, a nested Lucky Foot activation pauses for its owner's roll choice, and a final four produces one Cursed Gaper trigger before the original Dime resolves. The scenario rejects a wrong actor and a repeated decision response, checks single physical destinations, and compares ordered commands, events and final-state digests across seeded runs. It complements the existing registration lifecycle and continuation tests. [Timing acceptance](tests/acceptance/test_r23_timing.py)

### R24.5 integrated combat and death scenarios

Monster rewards can include a separate non-attack die. The staged death frame holds the monster and its slot through that roll, then grants cents from the final face through the shared amount transaction. Base Game V1 Dinga doubles the resulting reward if the lethal attack roll was six. The V1 definition stays separate. Since the [second card pack](#r26-card-pack-2) the Base Game V2 Dinga of the demo deck has the same ability. Base Game V2 Holy Dinga heals the roller on a finalized six while in play.

The Duke of Flies uses a respondable non-attack die as part of the damage replacement. Its final face controls the current damage after any response, and the same replacement instance cannot apply twice to the event. Base Game V2 Death sets the chosen player's HP to zero through the direct-kill effect. The shared death boundary opens the penalty stages without a damage event or a consumed shield. Public acceptance exercises these paths plus bounded rewards, simultaneous deaths, non-attacker death, and before- and after-penalty triggers. [Printed-card tests](tests/acceptance/test_v2_demo_pack.py) · [Zero-damage regression](tests/acceptance/test_sprint8_acceptance.py)

### R24 and R17.3 group damage diagnosis

Diagnosed on 22 December 2026 at `2bb82f1` through public commands with two and three seats. At that revision Blank Rune's face 3 and Mama Mega did not follow the [extended rulebook](https://foursouls.com/rules/extended-rulebook/). Section names in brackets below refer to it. Both diverged at the same first boundary: **when the instruction resolved, it marked the damage at once instead of putting one damage instance per recipient on the stack.** The other deviations followed from that, except the choice of monster order.

**Both cards are migrated.** When Blank Rune's roll resolves to 3, `AllPlayersTakeDamageEffect` puts one `QueueAbilityDamageEffect` instance per player on the stack in reverse order. They resolve in turn order from the rune's controller, with priority before each one, and a death resolves before the next player's damage.

When Mama Mega's instruction resolves, `AoDamageEffect` asks its controller which monster takes damage next, until one is left. It then stacks one instance per monster and per player. The monsters resolve first, in the chosen order, then the players in turn order from the controller. Events in a slot, the monsters they cover and monsters already at 0 HP take no damage. Each monster instance is bound to one incarnation, so it fizzles if that monster leaves and never reaches the refill. The matrix gives the current result for each card.

| Card | Printing | Text |
|---|---|---|
| Blank Rune | [Base Game V2](https://foursouls.com/cards/b2-blank_rune/) | "3: Each player takes 3 damage." |
| Mama Mega | [Requiem](https://foursouls.com/cards/r-mama_mega/), outside the V2 audit | "Destroy this. If you do, deal 3 damage to each monster and player." |

| Point | Expected, with the rule | Blank Rune, face 3 | Mama Mega |
|---|---|---|---|
| Damage on the stack | "that much damage is put on the stack targeting that object" (Damage). Each instance is separate and added in reverse order (Each). | Matches. One instance per player waits on the stack. | Matches. One instance per monster and per player waits on the stack. |
| Response | Players get priority before each instance resolves (Priority, The Stack), and preventing damage removes it from the stack (Prevent). A Soul Heart can answer once the recipients are known. | Matches. | Matches. |
| Player order | Turn order from the ability's controller (Each). | Matches, also off turn. | Matches, also off turn. |
| Monster order | The ability's controller chooses (Each). | Not applicable. | Matches. The controller chooses while more than one monster is left. |
| Replacements | They apply to each instance of damage (Replacement Effects). | Matches, shown with a fixture. No registered replacement ability applies to this damage to a player: Horf's changes only its own combat damage. | Matches, also with a registered card: [The Duke of Flies](https://foursouls.com/cards/b2-the_duke_of_flies/) rolls to prevent it. |
| Source and events | "takes" has the game as its source. "deal" has the object with the ability, or its controller (Damage). | Matches. `DamageDealt` names no source player or card. `DamageOutcome` names Blank Rune as the origin, for display only. | Matches. `DamageDealt` and `DamageOutcome` name the controller and Mama Mega, and every seat sees them. |
| Shields and damage cap | Each reduces only its owner's damage (Prevent and Replacement Effects, with the Soul Heart, Yum Heart and Dry Baby texts). | Matches. | Matches. |
| Cancellation | A cancelled loot or ability is removed from the stack and has no effect (Cancel). | Matches. | Matches. The item stays in play, tapped, because destroying it is part of the effect. |
| Death penalties, rewards, refill | One penalty per dead player (Player Death). The active player gets the rewards once, then the slot refills (Monster Death, Refilling Slots). | Matches. | Matches, also for an off-turn kill. |
| Monster and player both dying | "The monster's death would resolve first" (Attacking) covers only lethal damage "at the exact same time". With separate instances, the half that resolves first decides. The maintainer ruled that it is the monster half. | Not applicable. | Matches the ruling. The monster dies and pays its rewards before any player takes damage. |

`queue_player_deaths` in [combat.py](foursouls/rulesets/common/combat.py) stacks simultaneous player deaths in fixed seat order. With one damage instance per recipient, each death is stacked after its own instance, so that order no longer decides the result for either card.

**Known limits, shared with Bomb! and every other user of `DealDamageEffect`.** Damage to a player already at 0 HP is not marked and does not kill them again, as the rulebook says (Damage). The events still report the full amount as committed. The stack panel names [who each entry will hit](#r173-damage-targets-chosen-modes-and-decision-prompts).

**Maintainer ruling, 22 December 2026.** Mama Mega's monster damage resolves before its player damage. The rulebook does not settle this. The closest rule is "If an ability says 'Each player and each monster dies', monsters would die first, followed by players" (Each), which covers deaths and not damage.

**Updated tests.** These expected Mama Mega's damage in the step that resolves the instruction, so its migration updated them: `test_mama_mega_deals_3_damage_to_all_players` and `test_mama_mega_deals_3_damage_to_all_monsters` in [Sprint 11](tests/acceptance/test_sprint11_acceptance.py), `test_yaml_one_use_item_resolves_as_one_activation` and `test_forced_end_preserves_an_unrelated_entry_until_it_resolves` in [player decisions](tests/acceptance/test_player_decisions.py), `test_group_damage_kills_and_pays_each_monster_once` in [Stoney](tests/acceptance/test_r25_stoney.py), and `test_group_damage_deaths_preserve_refill_events` in the [demo pack](tests/acceptance/test_v2_demo_pack.py). The last two were renamed, because Mama Mega no longer causes simultaneous deaths. `test_event_remains_until_its_own_effect_resolves` in [Sprint 13](tests/acceptance/test_sprint13_completion.py) used `AoDamageEffect` with 0 damage as a filler stack entry and now uses `NoOpEffect`.

The Blank Rune migration updated `test_blank_rune_roll3_all_players_take_3_damage` in [Sprint 10](tests/acceptance/test_sprint10_acceptance.py).

No `xfail` mark is left. `QueueAbilityDamageEffect`, used by Bomb!, is the model for both migrations. Bomb! and Mama Mega record their controller and card as the source. Blank Rune records the game instead, as Cursed Chest does. [Acceptance](tests/acceptance/test_group_damage.py)

### Wizoob — when a choice becomes legal

The active player chooses a player as the death trigger goes on the stack. Any player, including the active player or a player without souls, can be chosen. On resolution the chosen player destroys one soul they currently control. One soul card can represent several points. A soul obtained in response can be eligible; a soul already lost cannot be selected. A player with no eligible soul destroys nothing. [V2 card](https://foursouls.com/cards/b2-wizoob/) · [Extended rules, abilities and monster death](https://foursouls.com/rules/extended-rulebook/)

Wizoob is registered as Base Game V2 content and stays outside the default demo deck. The printed death trigger uses a placement-time player choice and a resolution-time soul choice. The death frame holds the monster and its slot through the trigger, then grants loot to the active player and refills the slot. The existing destruction effect returns an ordinary boss soul to monster discard. [Definition](foursouls/data/monsters.yaml) · [Staged death](foursouls/rulesets/common/combat.py)

Public acceptance covers an off-turn Gold Bomb kill, two different decision owners, rejection of unauthorized and duplicate responses, and a self-selection with no souls. It checks that soul destruction precedes the three-loot reward and refill, including a bounded supply that pays two loot and records one shortfall. Physical conservation is enabled. The delegated choice fixture separately verifies live soul eligibility and stale-incarnation rejection. The Wizoob scenario still needs a changed soul area in response and a canceled trigger. Bonus soul retirement remains in R22. [Printed-card tests](tests/acceptance/test_v2_demo_pack.py) · [Decision tests](tests/acceptance/test_player_decisions.py)

**Decision.** An implicit “pick the first valid target” policy would get bots moving but changes outcomes and loses the human's choice. Use an explicit continuation shared by CLI, scripted tests and bots. Remote Detonator is the early contract test: a resolution may require several different decision owners and then tally a tie. Full voting waits for R21. This avoids assuming every decision belongs to priority or that all choices happen on stack entry.

### Cursed Gaper — which roll and which monsters

A final 4 by any player triggers the effect, including an off-turn or non-attack roll. Each monster in play when the ability resolves receives +1 ATK until the current turn ends. This includes Cursed Gaper if present. A later entrant receives nothing. A resolved buff on another monster persists after Gaper leaves. A new incarnation of a beneficiary starts fresh. The active player orders effects on multiple monsters when the order matters. [V2 card](https://foursouls.com/cards/b2-cursed_gaper/) · [Extended rules, dice, “each” and continuous effects](https://foursouls.com/rules/extended-rulebook/)

The demo substitutes one Cursed Gaper for one ordinary Gaper at the same physical deck position. The deck size and soul supply stay fixed. The YAML trigger observes the canonical R15 event in both combat and noncombat. Initial faces, intermediate changes and invalidated dice do not emit that event. Combat still publishes its separate hit or miss outcome.

[The dispatcher](foursouls/engine/event_dispatcher.py) attaches triggered abilities to active zone entries. Monster placement, cover, uncover and removal use their existing hooks. Controlled items register during setup or acquisition and retire at destruction. Each physical copy has an independent subscription and the queue retains captured occurrences after retirement. An item captures its controller independently of the active seat, priority holder and roller. Game-controlled monster abilities capture the active player for execution. Existing transfers that retire and register a card get a new incarnation. A general transfer command remains future work.

[The printed sequence](foursouls/engine/printed_sequence.py) binds the current group of living, face-up, non-event monsters when the ability resolves. It retains those bound targets in the continuation. [DurationManager](foursouls/engine/duration.py) records each delta under the beneficiary's incarnation, with a deterministic modifier ID and source and execution provenance. Beneficiary exit and turn end remove each applied delta once. Gaper's source retirement leaves other beneficiaries' durations in force. The attack roll consumer commits the damage amount before the Gaper ability resolves.

Multiple simultaneous listeners retain separate occurrences and use the R23.3 placement contract. R24 owns damage, healing and reward transactions. R25 owns live continuous modifiers.

### R23.3 simultaneous trigger ordering

One dispatcher emission collects the matching occurrences. Place game-controlled monster triggers first in the active player's chosen order. Then place player-controlled triggers in turn order starting at the active seat. Each player orders their own group. The stack resolves these entries from top to bottom. [Extended rulebook](https://foursouls.com/rules/extended-rulebook/#triggered-abilities)

Ordering uses a mandatory pre-stack decision naming a pending occurrence. The public interface asks which trigger to stack next and places the final remaining occurrence without a choice. Placement still binds targets through the normal decision path. Priority resumes after placement. Queued occurrences retain their event, controller and last-known source when the subscription retires. Effects that refer to the live source still require its original incarnation.

The local public-command tests cover multiple physical copies, mixed game and player groups, a non-first active seat, off-turn ownership, stale and unauthorized responses, source retirement, last-in-first-out resolution and deterministic replay. The existing combat bot answers from the same seat observation as the CLI. Existing producer events define simultaneity. R23.4 and R24 own additional timing windows and event producers.

Python 3.11 and 3.12 each ran 815 tests successfully with one existing skip. Each fixed diagnostic panel finished all 20 games in 24,249 commands with conservation enabled and zero errors, caps or replay divergences. Per-seed command counts, winners, trace hashes and final-state digests match the R20.1 merge tree.

### Clotty — where a data correction reaches the player

`monsters.yaml` → `_load_registry` → `make_monster_in_play` → `setup_game/place_monster_card` → `Game.get_legal_actions` → bot or human selects `AttackMonster` and `RollCombat` → hit/death/reward/refill. No selector or special handler is needed. The current demo contains Clotty, and `test_phase0_cards.BASIC_MONSTER_SPECS` explicitly expects 1 HP and two cents. One ordinary hit incorrectly kills it. Use the same runtime path to prove two hits and four cents. This is a content regression even with a green suite. [Card](https://foursouls.com/cards/b2-clotty/) · [Existing fixture](tests/unit/test_phase0_cards.py)

### Determinism and simulation cost

The baseline uses one seeded `RNG` per game. Draw order, chooser responses, trigger ordering and exact commands are replay inputs. Use deterministic counters for decision, stack, roll and zone-entry IDs. Record the deck manifest and code revision. Do not use wall clock, UUIDs, unordered iteration or a shared RNG across games to break ties. Separate public CPU observations from privileged replay/debug output; a per-viewer projection is enough for in-process trusted bots.

A Python 3.12 baseline ran `build_demo_game(seed=s)` with `combat_bot.choose_command(game)` each step, seeds 0–19, default two seats and a 4,000-command cap per seed. Two runs each produced 13 wins, seven caps and 38,101 commands, taking about 0.41 s each locally. All seven capped boards had empty face-up slots with cards still in the monster deck. Event cleanup removes the top and restores a covered occupant, but lacks an empty-slot refill; the combat bot prefers EndTurn to an optional deck attack. This is a reproducible demo limitation. Wall time depends on host and these games are unsuitable for win-rate estimates.

#### Demo Pack diagnostic results

Implementation `7c6511db1d343769cff4ebc4a7d8bab0f6446a4b`, [PR #9 CI run 46224900700](https://github.com/alepiaz/FourSouls/actions/runs/46224900700), 2026-11-29. Run `python -m foursouls.diagnostics --output diagnostic-report`. Default two seats, unchanged combat bot, current 40/35/12 mixed-edition deck profile, seeds 0–19, 4,000 commands maximum per game. Conservation checks are enabled throughout; CI uploads exact deck manifests, per-seed summaries and failure/cap traces.

| Metric | Historical baseline | Demo Pack (each run) |
|---|---:|---:|
| Winners | 13 | 20 |
| Caps | 7 | 0 |
| Errors | 0 | 0 |
| Commands | 38,101 | 14,767 |
| Replay divergences | 0 observed in historical aggregate | 0 in ordered traces and final digests |

Both Python versions ran the panel twice. Per-seed commands, winners, trace hashes and final-state hashes match across all four panels. Full regression suite: 681 passed, 1 skipped on each interpreter. No ordinary-event vacancy with eligible supply or conservation failure was detected. The prior hand-limit deletion bug was fixed by transferring excess loot into discard. This panel still discarded the excess cards by position. The player [chooses them](#r234-end-of-turn-discard) since 26 December 2026.

| Seed | Commands | Winner |
|---:|---:|---|
| 0 | 516 | P2 |
| 1 | 1367 | P1 |
| 2 | 761 | P1 |
| 3 | 564 | P1 |
| 4 | 750 | P1 |
| 5 | 619 | P2 |
| 6 | 420 | P1 |
| 7 | 1125 | P1 |
| 8 | 811 | P2 |
| 9 | 1675 | P2 |
| 10 | 1074 | P2 |
| 11 | 469 | P1 |
| 12 | 661 | P1 |
| 13 | 750 | P2 |
| 14 | 599 | P2 |
| 15 | 989 | P1 |
| 16 | 611 | P1 |
| 17 | 241 | P2 |
| 18 | 395 | P2 |
| 19 | 370 | P2 |

Limitations: seed 14 ends with a Cursed Chest effect still stacked after victory; the physical event remains in its slot, so conservation holds and the terminal state is reproducible. This uses the current immediate victory boundary; R24.3 owns general victory/death timing. The diagnostic does not drain effects after game over or infer a defect merely from a terminal nonempty stack. Deck recycling (R20.1), fully observable gain/death operations (R24), viewer-safe policy comparisons (R17/R19) and full catalog verification (R26) remain out of scope. The changed card distribution prevents a controlled attribution of the command-count reduction to any single fix; the result is not a throughput or win-rate estimate. No local regression run (GitHub clone DNS unavailable); validation is from CI.


**Final review follow-up (implementation `734b7dd3d38f662586cfea5b04b9614d4297a4d6`):** [CI run 46225503212](https://github.com/alepiaz/FourSouls/actions/runs/46225503212) passed 690 tests, 1 skipped on both Python 3.11 and 3.12. All nine new regressions passed. Panel totals remain 20 wins, zero caps/errors/divergences and 14,767 commands per repetition; per-seed trace/final hashes match across repetitions and interpreters at this revision. F01: cap loot and treasure death-reward draws at available supply and emit RewardDrawShortfall; full recycling and card-specific shortfall semantics remain R20.1. F02: under the existing death-drain policy discard canceled event wrappers and defer vacant-slot refill to the completed resolution boundary; a replacement event gets its own priority window. Full death/turn timing remains R24.3. F03: protect final-state extraction/serialization and retain original error and command prefix. F04: preserve the combat-bot baseline; broader mixed-policy diagnostics remain R18/R19. These are targeted Demo Pack corrections, not general certification.

After correctness gates, at R15/R17/R18 compare median commands/s, games/s, cap rate and peak memory on the same seed panel, machine, Python and log policy; retain raw counts and replay mismatches. Cap results separately from wins. Profile `Game.emit` (currently scans every slot to sync) and per-command action/observation construction. Prefer registration on enter/exit and event-type indexed dispatch; compare to current idempotent sync under identical traces before removing the scan. Project only the acting seat on demand. Stream aggregate records for million-game runs, retain detailed logs only for selected seeds. Stop a performance optimization if ordered events or outcomes diverge.

### R23.4 and R18 game profiles

[profiles.py](foursouls/profiles.py) defines a new game except for its RNG seed: ordered decks with counts, seats, characters by seat, starting seat, starting hand, shop and monster slots, and starting cents. `build_game()` turns a profile and a seed into a game through `setup_game()`. Deck order and counts fix the physical card IDs, and the shuffles consume the RNG in their previous order.

Three profiles are registered. The two demo profiles have the same decks, seats and characters. `mixed-edition-demo` starts at 0¢: `build_demo_game()` builds it, and it is the default for diagnostics and capture and the profile of the fixed panel. `mixed-edition-demo-3c` starts at 3¢, and is the default of new interactive games. The third is the [trial deck](#r26-trial-deck). `python -m foursouls.diagnostics` and `python -m foursouls.scenario capture` accept `--profile ID`. Replay reads the ID from the trace, whose format is still version 1. An unknown ID is rejected before setup. The diagnostic report names the profile ID and its starting cents. Callers of `setup_game()` keep the balances of the state they pass.

A profile assigns characters by seat, unless `build_game()` receives others of the same profile. It does not follow the official setup, and it has no fields for bonus souls or rooms. [Tests](tests/unit/test_profiles.py)

### Expected values of the fixed panel

[fixed_panel.json](foursouls/data/fixed_panel.json) has one line for each seed of the fixed panel: commands, winner, trace digest and final digest. `python -m foursouls.diagnostics` compares the panel with it when the run is `mixed-edition-demo`, seeds 0–19 in order, 4,000-command cap. Any difference makes the command fail, and CI with it. The output names the first seed that differs, and `panel_changes` in `report.json` has the expected and actual values of each changed game. In a run with other seeds, another cap or another profile, `panel_changes` is `null` and nothing is compared. Replay divergences, errors and unexplained caps still fail the command on their own.

**Updating the values.** The command never writes the expected file, whatever the output directory. Each full fixed panel saves its own values, in the same format, as `actual_panel.json` in the output directory, which CI uploads. When a change is intended, copy that file over the expected one in the same PR and explain the change. The diff shows which games moved.

**Limits.** The digests cover commands, events and the final state as they are written, so a new field in an event changes them even when the game plays the same. The fields that the final digest leaves out are [listed below](#r1813-and-r186-batch-runs). The comparison replaced the totals of an old engine (13 wins, 7 caps, 38,101 commands), which were reported and never made the command fail. [Tests](tests/unit/test_diagnostics.py)

### Second panel with the scoring bot

`python -m foursouls.diagnostics --panel scoring --output scoring-report` plays ten seeded games with the [scoring bot](#r19-scoring-policy) on both seats and compares them with [scoring_panel.json](foursouls/data/scoring_panel.json). The fixed panel never buys, uses an item or plays loot, so it cannot notice a change there. Everything else works as in the fixed panel: each game is played twice, any difference makes the command fail and names the first seed that changed, a run with other seeds, another cap or another profile is not compared, and the values are updated [in the same way](#expected-values-of-the-fixed-panel).

| Setting | Value | Reason |
|---|---|---|
| Profile | `mixed-edition-demo-3c` | New CLI games use it. The fixed panel already covers 0¢. |
| Seeds | 1–10 | Together their games play every kind of loot in the deck, buy every kind of treasure in the deck, and use The D6, Yum Heart and Mama Mega. Seed 0 is left out, because one of its bots would share the referee's seed. |
| Bot seeds | 1000 × seed for P1, 1000 × seed + 1 for P2 | Each bot draws from its own RNG. |
| Cap | 4,000 commands | As in the fixed panel. The longest of the ten games has 2,040. |

**Games.** 12,689 commands and ten wins (P1 8, P2 2), with 86 purchases, 368 item activations and 317 loot plays. Of the purchases, 57 are shop items and 29 the top card of the treasure deck. Each game has all three. The expected file also keeps the number of commands of each kind, so the diff of an update shows whether a game buys, uses items or plays loot more or less than before.

**Deliberate defects.** Each one was put alone in a copy of the engine:

| Defect | Second panel | Fixed panel |
|---|---|---|
| A shop item costs 1¢ less than its price | 10 of 10 games change, the first is seed 1 | No game changes |
| The tap of an item does nothing | 10 of 10 games change, the first is seed 1 | No game changes |
| Loot that gives cents gives 1¢ more | 10 of 10 games change, the first is seed 1 | No game changes |

No defect caused an engine error, so only the comparison finds them. The [tests](tests/unit/test_diagnostics.py) repeat the same three defects on two short games, of which only the second changes.

**Time in CI.** The panel is a job of its own in the [Tests workflow](.github/workflows/tests.yml), beside the pytest job. When it was added, that job was often the last to finish, so the panel inside it would have made a PR wait longer. Now the last one is usually `static-and-coverage`. Three runs of the workflow, started by hand on 25 December 2026:

| Run | Second panel | Its whole job | pytest job, with the fixed panel |
|---|---:|---:|---:|
| [51834521059](https://github.com/alepiaz/FourSouls/actions/runs/51834521059) | 13 s | 29 s | 165 s |
| [51834528309](https://github.com/alepiaz/FourSouls/actions/runs/51834528309) | 18 s | 27 s | 194 s |
| [51834535813](https://github.com/alepiaz/FourSouls/actions/runs/51834535813) | 16 s | 26 s | 148 s |

So it adds about half a minute of machine time, and nothing to the wait while another job is slower. Since [#136](https://github.com/alepiaz/FourSouls/pull/136) the fixed panel has a job of its own too, so the pytest job runs only the suite ([times](docs/PYTEST_CICD_ROADMAP.md#esito-del-passo-5d)).

**Limits.** The panel has two seats and the cards of the demo decks. It shows that a game changed, not whether the change is right. A change to the bot's choices moves it too, and the PR explains that like any other change.

### R18.1–3 and R18.6 batch runs

[batch.py](foursouls/batch.py) plays a range of game indexes without an interface and adds up the results. `run_seed` now takes one policy for each seat. Without that argument every seat uses the combat bot, so the fixed panel does not change. A policy receives only the `Observation` of its own seat. [registry.py](agents/registry.py) gives the four bots the names that a batch records.

**Seeds.** Each RNG seed is the first 8 bytes of the SHA-256 of `master seed/game index/stream`. The stream is `referee`, or `policy-N` for the seat at position N. A game therefore does not depend on the games before it, and a policy that draws numbers cannot move the dice or the shuffles. Only the [scoring bot](#r19-scoring-policy) draws numbers, to choose between equal offers. Two batches with the same master seed use the same referee seeds whatever their policies, which is what a paired comparison needs.

**Files.** `games.jsonl` has one line for each game: index, seed, turns, commands by kind, outcome, winner, cap or error evidence, and the trace and final digests. The outcome is the observed reason for the end of the game: win, tie, cap or error. `batch.json` has the revision, Python version, full profile, deck hash, policies, master seed, cap, totals, and the SHA-256 of `games.jsonl`. It is written last, so a directory without it is an unfinished batch. A finished batch is never overwritten.

**Summary mode.** A batch does not keep the commands and events of a game. `run_seed` adds each one to the trace digest as it is played and keeps only the kinds of the last 200 commands, which the diagnosis of a capped game reads. The digest is the same as the digest of the whole trace, so batch files, fixed panel and scenarios have the same bytes as before. The engine's own event log holds only the events of the last command. A command whose events cannot be written as JSON now ends its game as an error, with the commands before it still counted. Before, it stopped the whole batch.

**Merge.** Shards must be adjacent, in order, and have the same configuration, revision and Python version. `merge` checks the digest of each shard and counts the totals again from the games. It refuses shards whose revision is `unavailable`, because they may come from different code. The result has the same bytes as one single batch. Wins, ties, caps and errors must add up to the games requested, otherwise the batch stays unfinished. Wins by seat count only games whose outcome is a win.

**Traces.** `--trace N` keeps the whole trace of game N, only until it is saved in the version 1 scenario format, so replay checks it without running the policies again. The trace of a game that failed stops before the failing command, and its replay can report a different final state. A game that fails on its first command has no command to replay, so replay refuses its trace. Traces are not part of the batch files. Any game can be played again alone with `--start N --games 1`.

**Reference batch, 28 December 2026.** Games 0–99 of master seed 0, `mixed-edition-demo` at 0¢, combat bot on both seats: 77 wins (P1 41, P2 36), 23 caps, no ties or errors, 283,271 commands. The SHA-256 of `games.jsonl` is `c1ce36c85a5ba0351141a12a65d5a460bb779526a5bc0ec0ab9d273d3d35b9b8`. It replaces the batch of 27 December, with 85 wins, 15 caps, 262,937 commands and digest `1198ffb151e0fe3c3c09f1734bdb401d878a51716fb9823ba038dcf7d2a3904a`, because the [second card pack](#r26-card-pack-2) corrected three cards of the demo deck. The 23 capped games are long, not stalled: with a higher cap each one ends in a win, after 4,011 to 7,879 commands. In all 23 the monster fought most is Carrion Queen, which takes combat damage only on a roll of 6, and the combat bot keeps attacking the first monster it is offered. In one game no monster dies in the last 2,536 commands before the cap. In the fixed panel seeds 1 and 14 reach the cap in the same way, and end in a win after 5,424 and 6,810 commands.

**Memory and speed.** `run --measure` also writes `performance.json` with the games and commands per second, the peak memory of the process, the machine, the Python version and the log settings. It is not part of the batch files, because it differs in every run, and `merge` ignores it. `run --exposure` writes the [counts of each card](#r19-exposure-pilot), also beside the batch files. For a true peak, run one batch in each process. [performance.py](foursouls/performance.py)

Peak memory, with one process for each row. Master seed 0, `mixed-edition-demo` at 0¢, combat bot on both seats, conservation on:

| Games | Commands | Keeping each trace (`6f686d5`) | Summary mode ([#112](https://github.com/alepiaz/FourSouls/pull/112)) |
|---|---|---|---|
| 1 | 4,000 | 45.3 MiB | 40.2 MiB |
| 25 | 69,745 | 52.2 MiB | 43.3 MiB |
| 50 | 131,352 | 52.9 MiB | 43.1 MiB |
| 100 | 261,981 | not measured | 43.8 MiB |

Peak memory stops growing after the first games. It did not grow with the batch before either, because rows were already written one at a time. The saving is the trace of the longest games. Game 0 alone with `--trace 0` needs 48.0 MiB. Both versions wrote the same `games.jsonl` for 1, 25 and 50 games.

Speed of games 0–9, 29,258 commands, three runs alone on the machine: 0.47 to 0.49 games and 1,378 to 1,425 commands per second. The machine is an AMD Ryzen 7 5700U with 16 logical CPUs, Windows 11 and Python 3.12.16, with no full traces. The memory runs shared the machine, so their speed is not a reference.

**What the final digest does not cover.** Two games with the same final digest can still differ in the fields below. The trace digest covers every command and event, so compare both.

- the RNG state
- extra turns, skipped turns and the next regular seat
- shop refills still waiting
- which ability listeners are registered and for whom, how often each ability was used and when
- what the queued triggers are, because only their number is covered
- the parameters of effects still on the stack, such as a pending damage amount
- the rewards printed on a monster, and the internal ID counters

This was checked by changing one field at a time in the states after 0, 137 and 701 commands of seed 0. Fields that those states do not use were not tested.

**Limits.** The revision is that of the checkout that holds the code, or `GITHUB_SHA` when it is set. It does not show uncommitted changes, so run a batch from a clean checkout. The cap cannot exceed the 4,000 commands that replay accepts. [Tests](tests/unit/test_batch.py)

### R19 scoring policy

[scoring_bot.py](agents/scoring_bot.py) is the first bot that buys, uses items, plays loot and attacks in the same game. It gives each offered command a score, roughly its worth to the seat in cents, and takes the highest. Its own RNG settles a tie. It reads only its seat's `Observation`. What a card does comes from the rules on the visible card, so no card has a rule of its own in the bot.

| Situation | Choice |
|---|---|
| Its own turn | First a purchase, loot and items with a use, the highest score first. A purchase counts as 10 cents, so it comes before most loot. When it chooses what to buy, it takes the cheapest. While the purchase waits, it goes on playing. Then the character's extra loot play, an attack and the end of the turn. While its own card or ability waits on the stack, it passes. |
| Attack | It always attacks when it can. It estimates each fight from the numbers in play (HP, attack, the roll needed, bonuses and shields) and compares the reward with the cost of a death. It takes the best estimate. When every estimate is negative, it attacks the monster deck. |
| Revealed monster | It covers the monster with the worst estimate. |
| Damage from its own cards | It adds up the rewards of the monsters that should die, the losses of its rivals and its own losses. It takes the best target, and keeps the card when the total is not positive. For Mama Mega it also counts the item, which the tap destroys. |
| Attack rolls | It rerolls its own misses and the hits of its rivals, counting the bonus of the items in play. |
| Shields | It uses one only against attack damage that already waits on the stack, and only if the shield changes the estimate. It protects itself, and on the turn of a rival the monster under attack. |
| Cancelling | It cancels cards and abilities of rivals, whatever they do, and never its own. |
| Decisions | It gives up its cheapest loot card. When it chooses an item, a soul or a loot card, it takes from rivals before itself. Every other choice is random. |

**Reference batches, 28 December 2026.** Games 0–99 of master seed 0, scoring bot on both seats, 4,000-command cap, conservation on. No ties, caps or errors in either batch.

| | `mixed-edition-demo` at 0¢ | `mixed-edition-demo-3c` |
|---|---|---|
| Wins | 100 (P1 53, P2 47) | 100 (P1 51, P2 49) |
| Commands | 132,314 | 126,679 |
| Commands per game, lowest, median and highest | 313, 1,274 and 2,938 | 377, 1,124 and 3,370 |
| Purchases declared | 858 | 900 |
| Shop items bought | 593 | 592 |
| Top cards of the treasure deck bought | 263 | 308 |
| Item activations | 3,849 | 3,708 |
| Loot plays | 3,232 | 3,111 |
| SHA-256 of `games.jsonl` | `b0a24197e5d0339b5f69e51128f16f5b571f61b9970a1a68d2c3007f8c93f79c` | `1aad7d3f0c75a7a770b8dd2de19183ea67c3d15d656f3e631e1e9bb41b559a47` |

These batches replace those of 25 December, played before the [second card pack](#r26-card-pack-2) corrected three cards. Every game has at least one purchase. In runs of 23 December made one after the other on the [machine above](#r1813-and-r186-batch-runs), the scoring bot played about as many commands per second as the combat bot: 904 and 1,091 against 922 and 887, on battery power. Its games need fewer commands, on average 1,214 at 0¢ against 2,629. Peak memory was 42 MiB.

**Limits.**

- These totals count commands by kind. The [exposure pilot](#r19-exposure-pilot) counts them by card.
- It does not read the abilities of monsters, so some estimates are wrong. The clearest cases are two cards of the demo decks, with three copies each. It counts a 4 and a 5 as hits on Carrion Queen, who prevents that combat damage, so it fights her more often than she is worth. It counts Headless Horseman as dead the first time his HP run out in a turn, although he prevents that death. So it can spend Mama Mega or Gold Bomb!! on him and get no reward.
- The estimates use what is on the table now. They leave out responses, later rerolls and abilities that trigger on a death.
- Loot with an effect that the bot cannot price is played only when it needs no target. The same holds for the plain tap of an item. It never uses an item ability that has its own ID, because the view does not give its cost as a number.
- It does not work out what the choice of a player or a vote will do, so it chooses at random and can choose itself. Mulliboom, Greedling and Death ask for such a choice. No card of the two demo profiles does.
- It does not answer damage from outside combat, and it ignores roll bonuses that have a condition.
- The reference batches have two seats. With three or four, some games pass 4,000 commands, and some can never end: the demo decks hold nine souls, so all of them can be taken while nobody has four. One example has three seats, 0¢ and game seed 11, with the seeds that the CLI gives to its bots. After 30,000 commands it was still running, with three souls for each seat. Measured on 28 December 2026.
- The prices are estimates. Nothing here measures how strong the bot is, and a win rate from these batches says nothing about a card.

The fixed panel still uses the combat bot and did not change. [Tests](tests/unit/test_scoring_bot.py)


### R19 exposure pilot

`python -m foursouls.batch run ... --exposure` also writes `exposure.json`: how often each card was offered, obtained and used in the games of that batch. [exposure.py](foursouls/exposure.py) follows each game from outside. It reads the offers before a command and the result after it, and gives nothing to the bots. The counts show what the bots met and did. They say nothing about the value or the strength of a card.

**Protocol.** Every count is for a card design, and adds up its physical copies.

| Word | Meaning |
|---|---|
| Offered | The engine offers a command that plays, buys, activates or attacks that card. A card with several targets is one offer, and two copies are two. A card in the shop is offered only while a declared purchase waits for its choice, and only if the player can pay for it. |
| Choices | Every choice in which the card is offered. |
| Turns | Every turn in which it is offered at least once. A card that leaves and comes back in the same turn counts that turn once. |
| Stays | Every period in one hand, under one player's control, in the shop or face up in a monster slot, in which it is offered at least once. A monster that is covered and comes back starts a new period. |
| Obtained | A loot card enters a hand, or an item comes under a player's control, also from another player. It includes the cards of the setup, and "of which starting" says how many they are. |
| Used | The command that plays, buys, activates or attacks is accepted, even if the effect is cancelled later. |
| Unseen | The top card of the treasure or monster deck. Bought or attacked that way, it counts as obtained or attacked and never as offered. |
| Defeated | The monster dies, whatever killed it. |
| Entered a slot | A monster or event is turned face up in a monster slot, also when it comes back after the card that covered it. Events have only this count, because nobody chooses them. |

A treasure without an activated ability, such as Dry Baby or Meat!, has the type `passive_treasure` and no fields for its use: its use is not applicable, not zero. Every loot, treasure and monster card of the profile has its line, so one that never appears shows zeros. So do the starting items that appear. Characters have no line.

**Files.** `exposure.json` has the first game, the number of games, the SHA-256 of their `games.jsonl` and the counts. It is not part of the batch files, whose bytes are the same with and without it. `merge` adds up the files of the shards, and gives the file of one single batch. It refuses shards when only some have the file, or when a file belongs to other games.

**Pilot, 28 December 2026.** Games 0–499 of master seed 0, `mixed-edition-demo-3c`, scoring bot on both seats, 4,000-command cap, in 25 shards of 20 games. 500 wins (P1 243, P2 257), 633,653 commands, no ties, caps or errors. Games 0–99 are the [reference batch at 3¢](#r19-scoring-policy), with the same digest. It replaces the pilot of 27 December, played before the [second card pack](#r26-card-pack-2).

| File | SHA-256 |
|---|---|
| `games.jsonl` | `0a1dd7993c7578d0947271a9c869132c0c3eceee9404ace879003c8781b7cad8` |
| `exposure.json` | `38472e8b6ef5201141882d856bf41e0a86fd554067380d4e1fe5b6c6d067c0a0` |

**Every card of the three decks was met, and every one with a use was used,** so the stop rule of the task does not apply. The two passive treasures were bought. The two starting items are not in the treasure deck, so nobody can buy them. The counts by card add up to the commands of each kind: 15,560 loot plays, 18,565 item activations, 2,943 purchases from the shop, 1,463 from the top of the deck and 8,881 attacks on a monster in its slot. Of the 2,501 attacks on the monster deck, 2,380 became a fight and the other 121 revealed an event.

The three units answer different questions. Soul Heart was played 721 times: in 2% of the choices, 25% of the turns and 53% of the stays in which it was offered. An item that recharges can have more uses than stays, such as The D6 with about 16 uses for each copy.

| Loot | Offered: choices | turns | stays | Obtained | of which starting | Played |
|---|---:|---:|---:|---:|---:|---:|
| Blank Rune | 1,471 | 1,133 | 873 | 886 | 150 | 821 |
| Bomb! | 2,865 | 2,205 | 1,809 | 1,843 | 311 | 1,697 |
| Butter Bean! | 1,488 | 1,158 | 1,091 | 1,368 | 201 | 950 |
| A Dime!! | 469 | 463 | 463 | 466 | 84 | 463 |
| 4 Cents! | 1,594 | 1,406 | 1,360 | 1,381 | 228 | 1,355 |
| Gold Bomb!! | 484 | 462 | 456 | 469 | 83 | 456 |
| A Penny! | 8,174 | 5,998 | 4,843 | 5,061 | 862 | 3,903 |
| A Nickel! | 965 | 904 | 894 | 909 | 137 | 892 |
| Soul Heart | 31,729 | 2,895 | 1,350 | 1,381 | 215 | 721 |
| 3 Cents! | 2,320 | 1,966 | 1,815 | 1,840 | 290 | 1,788 |
| 2 Cents! | 3,855 | 3,065 | 2,656 | 2,740 | 439 | 2,514 |

| Treasure | Purchase offered: choices | turns | stays | Bought from the shop | Bought unseen | Obtained | of which starting |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dry Baby | 2,915 | 2,915 | 1,184 | 980 | 477 | 2,020 | 0 |
| Mama Mega | 2,990 | 2,990 | 1,261 | 1,023 | 512 | 2,217 | 0 |
| Meat! | 2,888 | 2,888 | 1,156 | 940 | 474 | 2,006 | 0 |
| The D6 | 0 | 0 | 0 | 0 | 0 | 500 | 500 |
| Yum Heart | 0 | 0 | 0 | 0 | 0 | 500 | 500 |

| Treasure | Use offered: choices | turns | stays | Uses |
|---|---:|---:|---:|---:|
| Mama Mega | 65,633 | 4,831 | 2,078 | 1,770 |
| The D6 | 21,469 | 10,927 | 500 | 8,211 |
| Yum Heart | 164,920 | 11,643 | 500 | 8,584 |

| Monster | Entered a slot | Attack offered: choices | turns | stays | Attacked in its slot | Attacked from the deck | Defeated |
|---|---:|---:|---:|---:|---:|---:|---:|
| Attack Fly | 661 | 488 | 486 | 386 | 346 | 163 | 623 |
| Big Spider | 1,565 | 2,730 | 2,663 | 1,313 | 83 | 113 | 468 |
| Bony | 350 | 558 | 553 | 248 | 208 | 72 | 294 |
| Boom Fly | 685 | 623 | 615 | 380 | 319 | 159 | 626 |
| Carrion Queen | 1,001 | 2,289 | 2,280 | 599 | 1,935 | 191 | 929 |
| Clotty | 721 | 898 | 885 | 509 | 468 | 146 | 666 |
| Cursed Gaper | 568 | 1,051 | 1,031 | 455 | 96 | 63 | 251 |
| Dinga | 800 | 1,334 | 1,315 | 586 | 376 | 142 | 585 |
| Dip | 491 | 1,238 | 1,220 | 370 | 31 | 76 | 287 |
| Fly | 683 | 756 | 746 | 429 | 343 | 164 | 616 |
| Gaper | 477 | 941 | 930 | 368 | 102 | 70 | 250 |
| Headless Horseman | 988 | 2,300 | 2,293 | 811 | 1,941 | 231 | 908 |
| Horf | 740 | 883 | 867 | 454 | 325 | 162 | 637 |
| Mega Fatty | 328 | 207 | 207 | 150 | 191 | 69 | 304 |
| Monstro | 938 | 1,982 | 1,960 | 820 | 946 | 130 | 559 |
| Mulliboil | 828 | 1,533 | 1,515 | 631 | 364 | 130 | 632 |
| Pale Fatty | 443 | 878 | 869 | 368 | 310 | 76 | 306 |
| Red Host | 377 | 720 | 709 | 267 | 172 | 80 | 308 |
| Spider | 717 | 879 | 866 | 463 | 325 | 143 | 633 |

| Event | Entered a slot |
|---|---:|
| Cursed Chest | 271 |
| We Need To Go Deeper! | 262 |

**Limits.**

- The counts belong to this profile and this bot. The [prices of the bot](#r19-scoring-policy) decide what it uses, and another bot gives other counts.
- Characters are not counted. Their abilities were used 11,568 times. With two seats the profile deals only Isaac and Maggy, so Cain and Eve never appear.
- Hands and items are compared after each command. A card that a player loses and gets back within one command is not counted as obtained again. In these 500 games the counts match every draw and purchase event.
- No registered card prevents a purchase. If one did, a purchase from the deck without a card would have no line.
- The recorder reads the whole game, hidden cards too. It is a research tool, not a view for a player.

[Tests](tests/unit/test_exposure.py)

### Local onboarding verification

On Windows with Python 3.12.14, the merged Demo Pack revision `7c8454ad` passed 690 tests with one existing empty Sprint 10 parameter set skipped. The fixed panel completed all 20 seeds per repetition in 14,767 commands (241–1,675 per game), with 10 wins per seat and zero caps, runtime errors, conservation failures, or replay divergences. Every per-seed command count and winner matched the table above. The diagnostic invocation took about 11 seconds including both repetitions, conservation checks, replay comparison, and report generation. Python 3.11 coverage is recorded in the final review CI above.

### R16.1 stack metadata

`StackItem` retains its monotonic per-game ID and frozen controller. `StackMetadata` separates semantic kind from source category and captures the immutable card ref, optional existing zone incarnation, and ability identity. Card refs and incarnations remain available as source snapshots after departure. Legacy single abilities use definition-local IDs (`tap` and `event`). YAML triggers use their declared and runtime instance IDs. Activation mode distinguishes tap from paid. The current activation paths use tap.

| Producer | Kind and source | Controller and ability | Physical location |
|---|---|---|---|
| `loot.on_play_loot` | `LOOT_PLAY`, loot ref | Acting player | Loot held by the stack wrapper |
| `items.on_activate_item` | `ACTIVATED_ABILITY`, item ref and existing incarnation if registered | Acting player, `tap` | Item stays in play until rules move it |
| Character activation in `turn` | `ACTIVATED_ABILITY`, character ref and existing incarnation if registered | Acting player, `tap` | Character stays in play |
| `AbilityEngine.resolve_next` | `TRIGGERED_ABILITY`, captured card and incarnation | Context controller, declared and runtime ability IDs | Synthetic effect |
| `combat.place_monster_card` | `MONSTER_EVENT`, monster ref | Active player, `event` | Event is in its slot. The stack holds its wrapper. |
| Combat miss in `combat.resolve_roll` | `COMBAT_DAMAGE`, defender ref and existing incarnation if registered | Attacker, as before | Synthetic damage |
| Start phase in `turn` | `SYSTEM`, rules source | Active player | Synthetic draw instruction |

`Stack.matching(kind=..., source_kind=...)` returns a tuple in bottom-to-top order. `is_ability` includes activated, triggered, and monster-event abilities. `holds_physical_card` identifies played loot. These queries use metadata independently of labels and effect classes. Butter Bean retains its existing eligibility and cleanup. Dice and death kinds are reserved for their roadmap slices. Direct synthetic fixtures opt into `SYNTHETIC_TEST`.

R20.1 can supply further incarnation data through the existing registry. R23.1 still owns full producer-side capture and decision authorization. R16.2 owns one entry per printed sequence.

Local Python 3.12.14 verification passed 697 tests with the existing empty parameter set skipped. The fixed panel completed 20 games per repetition, with 14,767 commands, 10 wins per seat, and zero caps, errors, conservation failures, or replay divergences. All per-seed winners, command totals, and command histograms matched the Demo Pack. Projecting the new metadata out of diagnostic snapshots reproduced all 20 original ordered command/event trace hashes and final-state hashes.

### R20.1 drawing and recycling

`DeckDraw` pairs a deck with its matching discard and the game's seeded RNG. Positive draws return physical refs in draw order and an explicit unfulfilled count. A draw that removes the last card immediately moves and shuffles the current discard, even when the requested count has already been fulfilled. A positive draw can also recycle an already empty deck. No card is copied or created. Zero draws leave both piles and RNG untouched. [Extended Rulebook, Decks](https://foursouls.com/rules/extended-rulebook/#decks)

The turn-start loot draw, loot effects, loot and treasure death rewards, shop refill, monster refill, and deck attack reveals use the provider. Existing `CardDrawn` and `RewardDrawShortfall` events retain their recipients and payloads, and gameplay continues to use the physical conservation checker. Initial dealing uses the setup path with empty discards. A deck attack requires supply before committing its allowance. Automatic monster refill leaves a slot vacant when the entire available supply consists of events, since repeatedly resolving those cards cannot fill it. Deck attacks can still reveal those events.

Local regression, static analysis and coverage checks passed on Python 3.11.18 and 3.12.14. On both interpreters the fixed seeds 0–19 produced identical command counts, winners, ordered trace hashes and final-state hashes. Both panels finished with 20 wins, 24,249 commands and zero caps, errors, conservation failures or replay divergences. Main at `01f3d1a` finished with 20 wins and 25,154 commands. All 19 changed traces matched main through the first loot recycle, and seven winners changed. The same RNG drives subsequent rolls and recycled loot changes what the policy can play. Seed 17 never recycled and matched main throughout.

### R20.1 movement and pile operations

The referee tracks deck origin by physical instance. A bound item, soul or non-event monster can move from play to the top or bottom of its original deck, to its discard, or outside the game. The move retires the old play registration and uses the same cover, uncover and refill machinery as combat. A defender moving out of play invalidates its unresolved attack roll through the existing cancellation path. Held cards and public retired cards are counted by the existing conservation checker. Shop and monster expansions append stable slot indices and refill at the resolution boundary.

A resolving instruction can look at or publicly reveal a bounded window, reorder its exact copies, or search for an eligible card and move it to the instruction's destination, or gain it when it is a treasure. Search can explicitly request a seeded shuffle. The look event and choice are visible only to the decision owner. The referee checks the seat, decision ID and live pile position and commits the reorder after all required picks. The separate public reveal event exposes the specified cards to every viewer. Inspection and reorder work over a short pile without drawing or recycling it. Moving the final card out of a deck checks for immediate recycling. [Extended Rulebook](https://foursouls.com/rules/extended-rulebook/)

On Python 3.11 and 3.12, the fixed panel preserved every command count, winner, ordered trace digest and final-state digest from the drawing/recycling slice. The new acceptance cases exercise the providers independently of the demo policy, including wrong-seat and stale responses, declined prerequisite choices, returning monsters with fresh targets, and physical conservation through holding and retirement.

These are engine providers for the current three decks. Tests route declarative effects through the existing trigger, continuation, legal-action and observation paths. The card catalog is unchanged. R20.3 card integration, R20.6 continuous permissions and the wider exit, transfer semantics, and staged reward and death transactions retain their roadmap gates. The current providers cover standard face-up retirement. Card-specific visibility, outcomes for incomplete effects and exact costs remain separate rules.

### R21.1 item control changes

The shared transfer effect can give an item to another player or exchange two
items simultaneously. It validates both live targets before mutating, preserves
physical references, charge, counters and deck origins, and refreshes owner-bound
subscriptions without resetting their use limits. A swap logs both gives after
updating both bindings, then groups their simultaneous triggers in turn order.
An activation already on the stack keeps its captured controller.

The approved R25 slice reads Dry Baby’s damage cap from the current controller
when damage commits and applies Meat!’s bonus to the current controller’s attack
rolls during finalization. Meat! changes the roll face, up to 6. Dry Baby
retains the existing damage-cap timing in the damage commit. Decoy is scheduled
for R21.3.

[Acceptance scenarios](tests/acceptance/test_r21_item_control.py)

### R21.2 private hand discard

The printed sequence instruction `discard_loot_from_hand` takes a bound
player target. That player chooses a physical loot card from their current
hand as the instruction resolves. Other seats receive neither its options nor
the choice event. The discarded card moves to the public loot discard. An
empty hand completes the instruction without discarding.

[Public acceptance](tests/acceptance/test_player_decisions.py) exercises the
provider using a test-only declarative monster trigger.

### R21.3 Base Game V2 interaction pack

The four cards are defined in the treasure registry and exercised in custom
layouts via offered item activations and decisions. Decoy uses the existing
atomic exchange, including when its source has Eternal. Owner registrations
refresh on control changes while Decoy can still follow the same in-play
object. A true exit clears that continuity. Incubus exposes the
viewed hand and exact swap options to its controller and allows returning its
newly drawn card. Chaos transfers snapshots of the hands clockwise. Remote
Detonator records one vote per seat in controller-relative order, resolves a
tie without destruction, and routes the sole winner through shared destruction,
including eligible shop targets and refill. Cast votes are public, following the
tabletop sequential procedure. Eternal items remain eligible to receive votes.

[Public acceptance](tests/acceptance/test_r21_interaction_pack.py) ·
[Decoy](https://foursouls.com/cards/b2-decoy/) ·
[Incubus](https://foursouls.com/cards/b2-incubus/) ·
[Chaos](https://foursouls.com/cards/b2-chaos/) ·
[Remote Detonator](https://foursouls.com/cards/b2-remote_detonator/)

### R20.6 private pile visibility and Cain’s Eye

Cain’s Eye registers its printed turn-start ability when the Trinket enters
the item area. At its controller’s turn start, the controller sees the top
loot card before the loot step and can move that exact copy to the bottom.
The other seats cannot see the card or submit the choice.

The approved R25.3 deck-top permission is projected from the viewer’s
currently controlled items. It reports the current top card without
moving it or publishing a reveal. The fixture tests this continuous
permission independently of the real Cain’s Eye turn-start trigger.

[Official card](https://foursouls.com/cards/b2-cains_eye/) ·
[Public acceptance](tests/acceptance/test_r20_trinket_entry.py)

### R22 curse pack

Curse of Amnesia and Curse of Pain are declarative Base Game V2 curses in the
monster registry. They use the R22.1 lifecycle: the active player gives the
revealed curse to a player, its printed ability listens under that
controller, and the curse goes to the monster discard when the controller
dies.

- Curse of Amnesia triggers at the end of its controller's turn, before the
  hand limit applies and before the turn ends. The controller privately
  chooses and discards one loot card, then a second. With one card left it
  discards that card; with none it resolves without a choice.
- Curse of Pain triggers at the start of its controller's turn, after
  recharge and before the loot draw. It deals 1 damage to its controller
  through the respondable ability damage entry. If that damage is lethal, the
  controller dies, the curse leaves once and the turn ends.
- Neither curse triggers on another player's turn.

One engine correction: a damage instruction from a curse under a controller
failed because the curse zone had no stack source kind. The trigger entry
already treated curses as monster-deck sources. `StackSourceKind.for_zone`
now gives that one mapping to the trigger, damage and die entries. No new
primitive was added.

The same scenarios complete the Curse of Loss evidence. Another seat and a
stale decision cannot choose the dying controller's soul, and the rejection
leaves state and RNG unchanged. With no souls, the death destroys nothing
and the curse still leaves once.

For each card, the scenarios cover entry to either player, with another seat
and a stale decision rejected. They check a single physical location,
subscriptions registered once and removed at the owner's death, a transfer
through `CurseMovement`, policy-driven replay and card conservation. No Base
Game V2 card in this pack transfers a curse through a public command. The
CLI shows each curse by name and its 1-based slot position. Debug adds card
IDs and decision keys. The default demo is unchanged.

Discarding two cards is modeled as two successive private choices. The
second choice is made after the first card has left the hand. The extended
rulebook could not be read again (HTTP 429). Start and end timing follow the
existing R23.4 windows. Curse of Greed arrives with the
[R26 cents pack](#r26-cents-pack). Curse of the Blind needs a continuous
effect from a curse and remains open. The official Curse of the Tower page lists it as a Passive Treasure
card. [Public acceptance](tests/acceptance/test_r22_curse_pack.py)

### R20 Trinket pack

Golden Horseshoe, Purple Heart, Curved Horn and Bloody Penny are declarative
Base Game V2 Trinkets in the loot registry. They reuse delivered providers:
R20.2 entry, R20.6 look and optional bottom, R25.2 first-attack-roll ATK and
the R24.3 pre-penalty death window. No engine primitive was added.

- Golden Horseshoe and Purple Heart use the Cain’s Eye turn-start ability on
  the treasure and monster decks. The ability goes on the stack before the
  loot step. Only the controller sees the top card and the choice. An empty
  deck completes the ability without a choice and without recycling.
- Simultaneous turn-start Trinkets are ordered by their controller.
- Curved Horn adds 1 ATK to its controller’s first finalized attack roll each
  turn. A miss uses that first roll.
- Bloody Penny loots 1 for its controller when any player dies, before that
  player pays penalties. This includes the controller’s own death, where the
  penalty can then destroy it.

Each card resolves from a public `PlayLoot` command, or goes to the loot
discard when Butter Bean! cancels it. Death-penalty destruction returns it to
the loot discard and removes its subscriptions. Another seat cannot play it,
and an invalid target leaves the state and RNG unchanged. Policy-driven games
replay identically with card conservation. The same scenarios cover Cain’s
Eye. The CLI shows public names and 1-based positions. Debug adds decision
and command keys. The default demo is unchanged.

The printed Curved Horn says “You have +1 ATK”; its card page says
“Gain +1 ATK”. Both modify ATK, not the die. Two copies, control changes
between trigger and resolution, extra turns and off-turn attacks are not
covered by these scenarios.

[Golden Horseshoe](https://foursouls.com/cards/b2-golden_horseshoe/) ·
[Purple Heart](https://foursouls.com/cards/b2-purple_heart/) ·
[Curved Horn](https://foursouls.com/cards/b2-curved_horn/) ·
[Bloody Penny](https://foursouls.com/cards/b2-bloody_penny/) ·
[Public acceptance](tests/acceptance/test_r20_trinket_pack.py)

### R20.3 We Need to Go Deeper!

The Base Game V2 event uses two independently ordered and cancelable entry
triggers. It stays in the slot until the last trigger resolves or is canceled.
The active player can finish the discard choice immediately or pick exact
non-event monster copies in draw order. Selection leaves the piles intact until
it finishes. The committed move retains the unselected discard order and puts
the first selection on top. The other trigger grants one unrestricted optional
attack through the existing turn allowance.

[Official card](https://foursouls.com/cards/b2-we_need_to_go_deeper/) ·
[Event rules](https://foursouls.com/rules/extended-rulebook/#events) ·
[Public acceptance](tests/acceptance/test_sprint9_acceptance.py)

### R20.2 Trinket entry

`LootDef.is_trinket` marks the category in declarative loot data. A successful loot resolution enters the same physical `CardRef` as an item under its controller and registers a fresh item incarnation. Cancellation and fizzle use the loot discard. `GameZones.origins` retains the loot-deck origin through entry, destruction, one-use cleanup and pile movement, so those removals route to the loot pile. Setup accepts a registered Trinket already in play as an item and rejects ordinary loot in that area. Trinket YAML cannot use the ordinary loot `effect` field for in-play text; item abilities require their own later integration. The non-production YAML fixture in `test_r20_trinket_entry.py` exercises legal `PlayLoot` commands, direct and printed-sequence resolution, cancellation, fizzle, public observation, movement, conservation and deterministic replay. No Base Game V2 Trinket definitions or printed abilities were added; their certification remains separate.

Local Python 3.12 QG1 passed with 910 tests passed and 1 skipped. Against an archive of the exact parent `4471b51`, the fixed seeds 0–19 had identical winners, command counts, ordered trace hashes and final-state hashes: 20 wins, 36,052 commands, zero caps, errors, conservation failures or replay divergences. Python 3.11 and CI remain to be verified on the published candidate.

### R20.1 identity

`CardRef.card_id` identifies a definition and `CardRef.instance_id` identifies its physical copy. The existing registry stores the source and location for each live incarnation and rejects mismatched zone or definition lookups. Re-entering advances the physical copy's deterministic generation. Registry entries and stack source snapshots are references and do not own physical cards.

| Path | Incarnation lifecycle |
|---|---|
| Setup and starter items | Register characters, existing items and souls, generated starting items, and face-up monsters and events. |
| Deck attack, placement, refill and uncover | Bind the face-up card, including ability-free monsters. Cover and removal retire the old identity, subscriptions, and transient modifiers. Uncover binds a fresh incarnation of the same card. Pending reveals and covered cards have physical locations without active bindings. |
| Monster and player death, event cleanup | Retire defeated or discarded objects. Register boss souls and reward items. Canceled and resolved events share the same retirement and restoration path. |
| Shop and item effects | Buying moves the existing physical ref into the registered item area. Item destruction and one-use cleanup retire the source. Shop slots remain purchase locations. |
| Hand, stack and discards | Existing containers and cleanup own loot moves. Stack metadata records provenance. The configurable conservation check verifies physical copies and active bindings at command boundaries. |

Public monster-target actions carry the physical ref, incarnation, and expected slot in both the command and action identity. Existing callers can submit a bare slot to select its current occupant at command submission. Bound commands and stacked effects never rebind. Item and soul selectors bind the selected player's location and incarnation. Source-dependent effects check their original presence. A queued ability with an independent valid target can still resolve after its source leaves.

R16.1 uses the same registry snapshots. R23.1 can consume bound targets without waiting for piles. Existing event-time monster synchronization remains as a fallback for direct fixture writes. No current production transfer changes an in-play item's controller. Transfer rules, general pile origin and movement, shared draws, and recycling remain separate work. The existing soul destruction probe routes the supported boss soul back to monster discard. Other soul origins belong to movement and their card milestones.

Local Python 3.12.14 verification passed 700 tests with one existing skip. The fixed panel completed all 20 games in 14,767 commands per repetition with zero caps, errors, conservation failures, or replay divergences. All per-seed winners, command totals, and command histograms matched R16.1. Diagnostic payloads now include additional incarnation data.

### R23.1 public decisions and captured context

```mermaid
sequenceDiagram
    participant Host as Trusted seat adapter
    participant Game as Referee
    participant Queue as Trigger queue
    participant Stack
    Game->>Queue: Match event and capture execution context
    Game->>Queue: Prepare placement at command boundary
    Host->>Game: Query commands for bound seat
    Game-->>Host: Decision and legal responses
    Host->>Game: Submit response with bound actor
    Game->>Queue: Validate ID, owner, option and live incarnation
    Queue->>Stack: Place effects with captured context
    Host->>Game: Pass through normal priority
    Game->>Stack: Resolve the top effect
```

- The queue head owns the pending decision. `Game.pending_decision` exposes the immutable prompt and `Game.acting_seat` identifies the seat the host should prompt. `legal_commands(actor=seat)` and `get_legal_actions(actor=seat)` filter by that seat. Each response action carries the same prompt. Target choices cover players, non-Eternal items, active monsters and a selected player's souls.
- Submit `ChooseTarget(decision_id, target)` or the offered `DeclineDecision(decision_id)` to `Game.step(command, actor=seat)`. The host binds the seat before calling the referee. Keep actor selection outside the command payload. Raw Game, unfiltered queries and actorless ordinary commands are available to trusted in-process callers. The CLI and demo diagnostics explicitly submit from their prompted seat, and demo bots select the first permitted response. Viewer-specific projection and removing privileged bot access remain R17.
- A pending choice blocks ordinary commands, including passing priority. Completing a selection may expose a new decision ID, including for a different owner. Placement uses the existing priority position. A permitted decline ends that trigger. A mandatory choice with no eligible candidates at placement emits `DecisionCompleted(NO_ELIGIBLE_TARGET)` and ends that trigger without consuming a use. Invalid responses leave the prompt, gameplay, event log, use counters and RNG intact. The referee does not advance the board while a prompt is pending. Trusted out-of-band mutations are used only in stale-target probes.
- `AbilityContext` carries immutable event data, stable ability IDs, the R20.1 source incarnation and last-known target reference, player roles, bound targets and accepted results. Game-controlled monster triggers capture the active seat as execution controller. Source control, triggering player and roller have their own fields. Item and character tap activations capture the acting controller and payer. Character activation emits its own event, so Cursed Psy Horf sees successful item activation independently of the active seat. R16.1 metadata and stack controller agree with the attached context. A source leaving play retires its subscription and preserves queued executions. Effects targeting the source still require the original live incarnation.
- Trigger registration accepts supported resolution-stage choices. Wizoob's complete trigger/reward timing, Decoy's exchange, paid-item activation and full trigger ordering remain deferred.

### R23.2 execution continuation contract

The dispatcher observes typed events and the ability engine queues triggers with captured context. Placement binds pre-stack targets. On unanimous passing, `Game.step()` pops one entry and resolves it, then services cleanup, queued triggers and phase flow before resetting priority. Typed metadata identifies the stack source and the zone registry distinguishes a physical card from its current incarnation.

The contract gives an ordered resolution a cursor so a rules-defined choice or child operation can yield to the referee. For example, after binding Wizoob's chosen player, that player needs a choice among their eligible souls at resolution. A scripted example can finish an instruction, await a child result, and apply a subsequent instruction using that result. Holy Dinga's rolled reward similarly needs a finalized result from the future roll provider. The [extended rulebook](https://foursouls.com/rules/extended-rulebook/#the-stack) grants response priority between stack entries and limits interruption during an individual resolution. See the official [Wizoob](https://foursouls.com/cards/b2-wizoob/) and [Holy Dinga](https://foursouls.com/cards/b2-holy_dinga/) texts.

```mermaid
stateDiagram-v2
    [*] --> Ready
    Ready --> Running: advance
    Running --> Ready: complete instruction with more remaining
    Running --> WaitingDecision: wait for decision
    Running --> WaitingChild: wait for child
    WaitingDecision --> Ready: receive matching validated result
    WaitingChild --> Ready: receive linked terminal child
    Running --> Completed: complete final instruction
    Running --> Failed: invalid instruction, stop or driver error
    Running --> Cancelled: explicit cancellation outcome
```

**R16.2 adapter interface**

1. Once the referee has admitted the entry to resolution, create one `Continuation(item, instruction_keys, priority.snapshot())` for its root. Supply a captured `StackItem.context` and an ordered tuple of stable instruction keys. Resolve those keys with the R16.2 sequence adapter. The frame reuses `StackItem.stack_id`, `StackMetadata` and `AbilityContext`, including the captured controller, ability identity, physical source and incarnation. A source-independent instruction can still execute after that source leaves. A live-source operation must check the current incarnation with the existing identity registry.
2. Call `advance(stack_id, run)`. The referee supplies `run(frame, key, response)` for that drive. A fresh dispatch has `response is None`. A resumed dispatch gets the accepted `DecisionResult` or `ChildResult` for that cursor. Return `Complete(value)` only after the instruction is done. Every completion appends one result and advances the cursor. The final completion becomes the frame outcome. A conditional no-op can complete normally. `Stop(StopReason.INVALID)`, `FAILED` and `CANCELLED` explicitly terminate execution. The adapter chooses the outcome according to the printed text and rules. The coordinator does not infer a universal fizzle from an instruction's condition or target check.
3. For a choice, use `AbilityEngine.resolution_decision(selector, frame.context, game, stack_id=...)` at the instruction. Pass `selected_targets` for bindings derived from earlier results. The shared allocator, actor authorization and live target validation are reused. Return `WaitForDecision(decision)`. The referee validates a command against the current pending decision and authenticated seat with `validate_decision_response`, then immediately calls `receive_decision`. It supplies `NO_ELIGIBLE_TARGET` internally for an empty candidate set. An explicit optional decline has its own outcome. The referee decides how to handle a rules-defined change in availability after a choice is displayed. An invalid command leaves the pending wait intact.
4. For a child, reserve its entry through the existing stack allocation and return `WaitForChild(child_stack_id, opens_priority=...)`. The referee opens a response window only when the rules allow it. Once the child is admitted, call `start_child(parent_id, child_item, child_instruction_keys, priority.snapshot())` and drive it through the same interface. A child without its own captured context inherits its parent's provenance. Once terminal, call `receive_child(parent_id, child_id)`. The coordinator reads the recorded child's actual terminal outcome. The waiting parent can then decide how to use a success, invalid instruction, failure or cancellation. A nested decision or child repeats the same protocol without calling a parent runner recursively.
5. The referee owns stack placement, trigger servicing, priority and cleanup. A decision does not reset priority. If a child changes the window, the referee restores the parent's saved holder and pass state with `priority.restore(frame.priority)` before driving the ready parent. Ordinary instruction boundaries leave priority alone. Return a terminal root to referee cleanup once and drop the coordinator when its result and inspection data have been consumed.

For a three-instruction example, `advance` completes instruction 0 and returns waiting at cursor 1. `receive_child` records the result at cursor 1 and changes the parent to ready. The next `advance` gives instruction 1 that result once, completes it, and proceeds to instruction 2 in the same drive. An instruction that needs multiple interruptions can return a fresh wait after consuming a result. The cursor stays fixed and the adapter can inspect its result history to identify the next phase. Split committed operations into completed instructions where practical. A resumed dispatch must skip mutations from earlier phases of the same instruction.

Each drive is bounded by the number of remaining instructions and exits at the first wait, terminal outcome or error. The coordinator rejects mutation while any of its adapters is running. Wrong IDs, early child delivery, duplicate delivery and advancing a waiting or terminal frame are rejected before state changes. An invalid outcome or adapter exception fails the frame and propagates the error so a partially applied dispatch cannot retry. Transaction rollback is outside this slice.

The frozen frame exposes an ordered completion prefix, cursor-indexed results, pending interrupt, priority snapshot and terminal outcome. Trusted diagnostics can pass the coordinator into `_summary` to serialize these frames in creation order. Instruction dispatchers are supplied transiently, so inspection needs no executable callbacks. Production public-command routing, candidate visibility, rollback, printed sequence mapping, real rolls and card certification remain at their respective roadmap gates.

Local Python 3.12 verification included the focused contract and existing decision and priority tests, the full suite, and the fixed 20-seed demo panel. All seed rows matched merged `main` at `a4654a2`, including command/event trace and final-state hashes. The panel recorded 20 wins, 14,767 commands, zero caps, zero errors and zero divergences across repeated runs. The pull request workflow runs Python 3.11 and 3.12.

### R16.2 printed ability sequences

Each activation or trigger occurrence owns one stack entry ID. The entry carries the printed ability ID, source identity and incarnation, controller, bound targets and preceding decision results. Independent abilities and repeated occurrences stay distinct. For example, a triggered instruction to deal 2 damage then heal 1 formerly created two entries and two pass cycles. One pass cycle now finishes both instructions and reports one resolution.

`PrintedSequence.start(item, game)` captures the admitted stack entry in a `Continuation`. `PrintedSequence.advance(execution, stack_id, game, run=...)` uses the frame cursor to dispatch definitions in order. The default runner builds each declarative effect at dispatch with the existing registry, and the compatibility adapter accepts existing prepared effects. Tactical targeting and current-source validation use the existing bound references. An unavailable explicit pre-stack target fizzles the sequence before the first mutation. An unavailable instruction discovered at dispatch reports an invalid outcome unless its rules explicitly provide a conditional no-op. Already committed instructions stay committed. The referee handles death checks, any queued triggers and priority once the entry finishes.

Multi-effect declarative triggers and Mama Mega's YAML-defined one-use tap use the adapter in production. Mama Mega destroys its captured source incarnation before attempting damage. If the source can't be destroyed, the dependent instruction skips. The original controller and marked tap cost remain captured across a fixture transfer. The current loot, monster event and ordinary tap wrappers already place one entry and use their existing single-effect paths. Headless Horseman's YAML instructions operate on a replacement event in the replacement pipeline. Loot and monster event roll branches still use the existing synchronous handlers.

Structural cancellation accepts physical loot or an ability entry, including the existing generic monster-event behavior. It excludes die, combat-damage, death and system entries. Canceling before admission leaves no frame to resume, suppresses every instruction and retains committed costs. Existing physical loot and event wrappers handle discard. Butter Bean's final card-specific eligibility and the No! selector remain R16.3–7. Box! still needs its unlimited-loot allowance and other card-specific providers.

The adapter returns either a terminal frame or a typed wait when an instruction requests a decision or child. R23.2 public integration consumes that handoff.

Local Python 3.12 tests covered the public stack and cancellation paths, the sequence adapter and the full suite. Against merged R23.2 at `3320673`, all 20 fixed-seed rows matched, including command/event trace and final-state hashes. Both runs reported 20 wins, 14,767 commands, zero errors, zero caps and zero replay divergences. The PR workflow runs Python 3.11 and 3.12.

### R23.2 public command integration

At unanimous passing, the referee admits one printed entry and retains its continuation through any public wait. Placement binds captured and pre-stack selectors. Supported triggered resolution selectors become choice instructions and enumerate candidates when reached. Placement bindings must precede resolution bindings. Earlier selections feed later selectors, while the frame retains its original controller. A prepared sequence can place a choice after an ordinary instruction. Resolution group selectors and replacement choices remain outside this slice.

`Game.get_legal_actions(actor=...)` uses the same decision projection at both binding stages. `Game.step(..., actor=...)` checks ownership, decision identity, membership and live target incarnation before clearing the event log or changing the frame. Accepting a result emits one completion event and resumes the waiting instruction. When no candidates exist at binding, the referee emits an internal no-eligible result without opening a prompt. An authorized optional decline has its own result. Both outcomes skip the effects that require the chosen target. During a choice no ordinary public command can change the board.

A scripted child uses its own system or die entry ID and can itself open a choice. The referee admits a nonrespondable child immediately, or opens a priority cycle for a respondable child at its controller. It delivers only the linked terminal result and restores the parent's holder and pass state before continuing. If legacy cleanup removes a queued child, the referee delivers cancellation once. The root receives normal resolution and cleanup once it is terminal. Bounded iterative dispatch and a game-command reentry guard cover nested waits without recursive stack resolution. No production die producer was added.

Public acceptance covers a placement decision by one owner followed by a live soul choice by another, consecutive resolution decisions after a committed instruction, invalid/duplicate/stale responses, empty and declined choices, and scripted child success or removal. Trusted diagnostics include active frames only while they exist. The fixed 20-seed panel matched merged R16.2 at `b04d71d` on per-seed command/event trace and final-state hashes. Both runs recorded 20 wins, 14,767 commands, zero caps, errors or replay divergences. Wizoob's full death and reward timing, viewer projection and real rolls remain separate roadmap gates.

### R15 dice on stack and roll control

Combat and printed roll branches generate the initial face using the game RNG, then place one `DIE_ROLL` entry. That entry's stack ID is its roll identity. The roll stores the roller and controller, category, initial and current face, modifier history, and terminal state. Stack metadata and captured context carry the cause. Attack rolls bind to the original combat and defender incarnation. If either becomes invalid, the roll produces cancellation instead of damage or a final-result event.

Blank Rune and Cursed Chest wait for their child die through the continuation coordinator. The loot remains in its original resolving entry for physical conservation, and the event remains in its slot. Finalizing a die emits one `RollFinalized` through the shared dispatcher before delivering the face. Combat then produces the existing compatibility `CombatRollResult` after deriving hit or miss. Placement and modification events are diagnostic and visible in the CLI. They do not satisfy final-roll listeners.

The D6 and Dice Shard reroll the same die and give its original controller the renewed priority cycle. Lucky Foot only accepts non-attack rolls and offers 0, 1 or 2 on resolution. Godhead similarly offers 1 or 6 on resolution. Their roll target binds when the ability enters the stack. Add clamps to 1–6, set uses a legal absolute face, and flip uses 7 minus the current face. Only initial rolls and rerolls consume RNG. Cancelling the enclosing loot or ability before it resolves prevents die creation. Existing generic cancellation excludes dice as direct targets. Legacy cleanup can remove an invalid or queued die without a final event or duplicate result.

The pre-final and continuous stages are reserved in the roll lifecycle. R23.5 and R25 supply their rule providers. Initial-roll listeners, multi-dice, optional R15.6–7 packs and roll-dependent cards with other missing providers remain outside this slice. Existing demo deck manifests are preserved.

The 20-seed panel against merged `bb048e4` retained every winner, all 4,613 D6 faces, all combat results, and equivalent final board states. It added 9,226 pass commands across 4,601 attacks and 12 event dice. Seed 14 still ends with the same pending Cursed Chest, with a later stack ID because dice now take entries. Both revisions had 20 wins and zero caps, errors or replay divergences. Public acceptance also replays a recorded Godhead decision and validates exact events and state at each command.
- Python 3.12.14 local verification produced 709 passed and one existing skip. The fixed 20-seed panel matched all result records from merged main at `4d8177a`, including command/event trace and final-state hashes. Both runs had 20 wins, 14,767 commands, zero errors, zero caps and zero replay divergences with physical conservation enabled. The PR matrix runs the same suite and panel on Python 3.11 and 3.12.

## Historical rule-by-rule assessment

The following detailed checklist predates the completed audit. Retain it for rule quotations, earlier estimates and stable section links. For current support use the pinned map above, especially for covered slots, triggers, deck recycling, damage and death. Some older checkmarks describe the demo behavior rather than the printed V2 rule.

## Sprint 13 completion note

R13.6 and R13.7 add Bony and Mega Fatty with reusable stack-based attack-roll and combat-damage-dealt hooks. Bony observes attack rolls of the attacking player while face-up, including attacks on another monster; it modifies future damage (the current miss amount has already been placed on the stack); Mega Fatty triggers only after positive damage resolves, including lethal damage. The full dice/trigger/death timing model remains later roadmap work.

Deck attacks now reveal before slot choice; covered occupants are restored when the covering monster or event leaves. Gaper and Big Spider use distinct mandatory and optional deck-attack allowances; Headless Horseman death prevention applies outside combat. This supersedes older statements below that these features are entirely absent. General attack declaration timing, zone identity, deck exhaustion and other rule gaps remain open.

## Sprint 14.5 verification note

Sprint 14.5 was merged after passing CI on Python 3.11 and 3.12. It changes priority ownership, loot cleanup and demo decks. Remaining gaps include dice timing, generalized triggers and replacement/continuous effects; see the Sprint 13 note above for the newer deck-attack support.

## Anatomy of a Card

**Name Box — "Contains a card's name."**
- ✅ Every card definition (`TreasureDef`, `MonsterDef`, `CharacterDef`, loot constants) carries a `name: str` field.

**Text Box — effect text, gray text, ability tags, dividing lines.**
- ✅ Effect text is modelled as Python callbacks (`make_tap_effect`, `event_effect`, `on_enters_play`, etc.) — the mechanical content is fully captured.
- ❌ Gray/flavor text is absent. Not needed for engine correctness; relevant only for a UI that wants to display card text verbatim. [Trivial] — add an optional `flavor: str` field to card defs.
- ⚠️ Ability tags (↷ vs $): implicit from whether `make_tap_effect` is present vs a cost-paying effect. No explicit `ability_type` enum on the data model, so tooling cannot inspect which tag a card has without reading the callback. [Easy] — add an `ActivatedAbilityKind` enum (`TAP | PAID`) to `TreasureDef`.
- ❌ Multiple distinct abilities on a single card: each `TreasureDef` currently supports exactly one `make_tap_effect` callback. Cards with both a ↷ and a $ ability, or two separate ↷ abilities, cannot be expressed. [Medium] — replace the single callback with a `list[AbilityDef]`, each carrying its kind, cost, and effect factory.
- ❌ Roll abilities with branching outcomes (bullet-point outcomes): no dedicated data model for "roll → outcome table". Currently ad-hoc inside individual effect callables. [Medium] — a `RollAbilityDef(outcomes: dict[int, Effect])` structure would make these declarative.

**Stat Box — Health, Evasion, Attack.**
- ✅ Monsters: `MonsterDef.hp`, `.evade`, `.attack` — all three stats present.
- ✅ Characters: `CharacterDef.base_hp`, `.attack` — correct; characters have no default evasion (it is specified by whichever ability enables player-vs-player combat).
- ❌ Attackable items and rooms have stat boxes in the rules but the engine has no item/room stat blocks. [Hard] — requires making items/rooms valid combat targets with their own `hp`, `evade`, `attack` fields and a `Familiar`-keyword path in legality.

**Reward Box — "When an object with a reward box dies or is destroyed, the active player gains rewards."**
- ✅ `MonsterDef.reward_cents`, `.reward_loot`, `.reward_treasure`, `.has_soul` are all read in `resolve_monster_death()` and granted to `active_player_id`.
- ❌ Reward box on items and rooms (attackable objects). Not needed until those are implemented. [Trivial once attackable items exist] — same reward-processing call, different caller.

**Soul Icon — "Indicates the soul value the card would provide if gained as a soul."**
- ⚠️ `MonsterDef.has_soul` is a boolean. Soul value is hard-coded as 1 per entry. A card worth 2 souls (e.g. an epic boss) would be miscounted. [Easy] — replace with `soul_value: int = 0`; adjust win-condition check to sum values.

**Set Symbol — "Informs you of the card's origin set."**
- ❌ No `set_id` or equivalent field on any card def. Not needed mechanically. [Trivial] — add an optional `set_id: str` to card defs for future filtering.

**3+ Player Only Symbol — "Remove this card when playing solo or with 2 players."**
- ❌ No `min_players: int` field; no filtering at setup. Any 3+-only card would silently enter the game regardless of player count. [Easy] — add `min_players: int = 1` to card defs; filter in `setup_game()` before shuffling.

---

## Game Zones — General Rules

**"If a card moves from one game zone to another it is considered a new object. Any abilities that targeted it before it moved will fizzle."**
- ⚠️ `CardRef` is built from a stable `InstanceId` (a `NewType(str)` assigned once at creation) that never changes when a card moves zones. If an ability targets a `CardRef` and that card changes zones before the ability resolves, `validate()` on the effect does check game-state validity (e.g. "is this `ItemInPlay` still in this player's items list?"), so it will correctly fizzle in most practical cases. However the fizzle is a side-effect of state checking rather than an explicit zone-identity rule; edge cases (e.g. a card that returns to the same zone it left) would not fizzle when they should.
  [Medium] — proper fix: generate a fresh `InstanceId` (e.g. `uuid4`) every time a card enters a new zone; store the expected zone alongside the `CardRef` in targeting data; `validate()` checks both.

**"In play includes all objects a player controls, and the topmost object in any shop/monster/room slots. In play is a public zone."**
- ✅ Player-controlled objects (`character`, `items`, `souls`) and topmost slot occupants are the only things legality and effect code operate on.
- ❌ Room slots not present.
- ⚠️ "Public zone" enforcement: the engine model is correct (everything in play is accessible) but there is no view-filtering layer — the CLI and any agent can read all in-play state directly.

**"Abilities only check for or target objects that are in play, unless otherwise specified."**
- ⚠️ Partially enforced. Each effect's `validate()` checks whether the target is still in the expected location (e.g. still in a monster slot, still in a player's items). There is no universal gate that prevents an effect from targeting an out-of-play object, so a new effect implemented without a proper `validate()` could silently target non-in-play objects.

---

## Decks

**"Four deck zones: Treasure, Loot, Monster, Room."**
- ✅ `DeckZone` instances for Treasure, Loot, and Monster exist in `GameZones`.
- ❌ Room deck absent.

**"Each deck can only contain cards of the corresponding type."**
- ⚠️ `DeckZone` is a generic `List[T]`; no type enforcement inside the zone itself. Correctness relies entirely on calling code sending the right card type to the right deck. A programming mistake would not be caught at runtime. [Easy] — parameterise `DeckZone` on an enum tag (`DeckKind`) and assert on `put_on_top` / `put_on_bottom`.

**"Bonus souls and cards like The Harbingers don't have a deck and can't be put into one."**
- R22.3 candidate: registered bonus-soul IDs are rejected at deck ingress and cannot enter the deck-origin holding path. Bonus souls use a separate outside-game supply. The Harbingers remains out of scope.

**"Decks are hidden information. Cards can't be viewed or reordered unless an ability instructs."**
- ⚠️ Hidden info: `DeckZone.peek()` is a public method with no access control; any code (or agent) can call it freely.
- ⚠️ Order protection: `DeckZone.cards` is a public list accessible and mutatable directly. No guard prevents arbitrary reordering.
- In practice neither issue matters for the current rule-correct engine (effects only call `draw()`, `put_on_top()`, `put_on_bottom()`, `shuffle()` when appropriate), but it is an honour-system rather than an enforced invariant.
  [Easy] — make `cards` a private `_cards` attribute; expose only the intentional mutation methods; remove or gate `peek()` behind an ability-context parameter.

**"If a deck runs out of cards, immediately shuffle the appropriate discard pile and make that the new deck."**
- ✅ Handled in `GameZones` (the draw-with-reshuffle logic). `DeckZone.draw()` itself raises `ZoneEmptyError`; the reshuffle is the responsibility of the caller, which is consistently `GameZones`.

---

## Discard

**"Four discard zones, one per deck type."**
- ✅ `DiscardZone` instances for Treasure, Loot, and Monster in `GameZones`.
- ❌ Room discard absent.

**"Cards that don't correspond to a certain discard can't be put into that discard."**
- ⚠️ `DiscardZone` is generic; no type enforcement. Same situation as decks — calling code convention rather than a runtime guard. [Easy] — same fix as decks: tag `DiscardZone` with a `DeckKind` and assert on `add()`.

**"A card put into discard is put on top of that discard."**
- ✅ `DiscardZone.add()` appends to the end of a list; `DiscardZone.top()` returns `cards[-1]`. Semantically correct (last added = top).

**"If a card or object doesn't have a discard, it is instead removed from the game."**
- ❌ No "remove from game" action exists. If a non-standard card were somehow sent to discard routing, there is no fallback path to an out-of-game zone; it would likely cause an error or be silently dropped. [Easy] — add a `removed_from_game: list[CardRef]` collection to `GameZones`; route unroutable cards there.

**"Discards are a public zone; order can't be changed unless instructed."**
- ⚠️ Public-zone: not enforced, but model is flat and readable.
- ⚠️ Order protection: `DiscardZone.cards` is a public list. No guard against arbitrary reordering. [Easy] — same private-field fix as decks.

---

## Hand

**"Each player has their own hand zone. The hand only ever consists of loot cards."**
- ✅ Each player has a `HandZone` in `GameZones`. Convention keeps it loot-only.
- ❌ No type guard preventing a non-loot card from entering the hand. The rules say "if instructed to move a non-loot card into hand, nothing happens" — this is not enforced; a non-loot card would be silently added. [Trivial] — add a loot-type check in `HandZone.add()` or in the effect that calls it.

**"A player's hand is a hidden zone; cards only viewable by the controlling player. The count is public."**
- ⚠️ Hidden-zone: not enforced. `HandZone.cards` is a public list readable by anyone. The CLI and agents can see all hands. This is intentional for single-device play but would need a view-filtering layer for networked or AI-vs-human play. [Medium] — access-control layer at the CLI/API boundary; engine-level model is fine as-is.
- ✅ Card count: `len(hand)` is always accessible.

**"If instructed to discard a loot card, a loot card of the player's choice is moved to the loot discard."**
- ✅ The death penalty discards the first card in hand. A general player-choice discard (e.g. from an ability) is implemented via effect classes that call `hand.remove(card)` and `loot_discard.add(card)`.

**"If instructed to gain a loot card, it is moved from its previous zone into that player's hand."**
- ✅ `DrawLoot1Effect` and `AllPlayersDrawLootEffect` both call `hand.add(card)` after drawing from the loot deck.
- ⚠️ "From its previous zone": when looting from the deck the source zone is correctly the loot deck. Gaining a loot card from a non-deck zone (e.g. directly from discard, or from another player's hand) is not generically supported as a zone-transfer; those paths would need specific effect implementations. [Easy per case] — each ability that does this would need its own effect; the framework supports it but no generic "move loot from zone X to hand" effect exists.

---

## Covered in a Slot

**All rules in this section.**
- ❌ Entirely absent. `SlotsZone` is a flat `List[Optional[T]]` with one item per slot index (see `engine/zones.py`). There is no inner stack, no "covered" concept, and no mechanism to place a card on top of an occupied slot while keeping the occupant present.

The rules that depend on this zone:
- Attacking the top of the monster deck reveals it and places it on a slot, covering the existing monster — **not implemented** (attacking the top of the deck is itself unimplemented).
- Ambush loot cards become a monster in a chosen slot, potentially covering another — **not implemented**.
- "Cards covered in a slot are not in play" — **not enforced** (no covered state exists).
- "When the covering card leaves play, the covered card re-enters play (firing on_enters_play for Ambushes and Trinkets)" — **not implemented**.
- "Covered in a slot is a public zone" — **not implemented**.
- "Order of cards in a slot can't be changed unless instructed" — **not applicable** (no stacking).

  [Hard] — foundational change required. `SlotsZone` slots need to become `List[List[T]]` (a stack per slot). Every place in `combat.py`, `setup.py`, `legality.py`, and `shop.py` that reads `slot[idx]` must use `slot[idx][-1]` (top of inner stack). A new `uncover_slot(idx)` helper must pop the top card, put the result into discard/game as appropriate, and fire `on_enters_play` for what becomes newly uncovered. This is a prerequisite for the blind monster-deck attack feature, Ambush cards, and any card that stacks monsters.

---

## The Stack (Zone)

**"The stack is a zone where loot, abilities, dice rolls, and other things go to resolve."**
- ✅ `Stack` class in `engine/stack.py`. Each `StackItem` carries a `stack_id`, `controller_id`, `effect` (an `Effect` protocol instance), and `source` (`CardRef`). LIFO ordering is maintained.

**"A loot or ability resolves when each player passes priority in succession."**
- ✅ `PriorityManager.all_passed()` triggers resolution of the top stack item in `game_loop.py`.

**"If a loot or ability is canceled, it is removed from the stack without resolving. Loot cards removed this way go to the loot discard."**
- ✅ `CancelStackItemEffect` removes the target `StackItem` and discards a cancelled `PlayLootEffect` wrapper.

---

## Outside the Game

**"Outside the game = cards not in any of the previously listed zones."**
- ⚠️ There is no explicit "outside the game" zone object in `GameZones`. Cards that start outside the game (characters, starting items) are created directly into play at setup and never tracked as being outside the game beforehand. This is correct in outcome but means there is no query like "which cards are currently outside the game?".

**"Active bonus souls start outside the game and their abilities are active while there."**
- R22.3 candidate: `BonusSoulZone` owns active Base V2 bonus souls outside all decks. Declarative thresholds are evaluated at committed resource and item transitions without a stack entry.

**"If instructed to remove an object from the game, it is moved outside the game."**
- ❌ No `remove_from_game()` action or out-of-game collection. Some cards (e.g. Dead Cat) have abilities that remove things. Currently there is no valid destination for such a card. [Easy] — add `removed_from_game: list[CardRef]` to `GameZones`; add a `RemoveFromGameEffect`.

**"Cards under an object not in a slot are considered outside the game (e.g. Friendly Ball)."**
- ❌ No "under an item" mechanic. [Hard] — requires tracking which cards are parked under which in-play object; those cards are outside the game and lose their abilities until the host object leaves play.

**"Face-down cards outside the game are hidden information."**
- R22.3 candidate: destroyed bonus souls move to a permanent retired supply. Public observation exposes the retired count, not the face-down identities. General face-down objects remain outside this slice.

---

## Setup

**"Shuffle the Treasure, Loot, and Monster Decks. Also shuffle the Room Deck, if you are playing with it."**
- ✅ `setup_game()` in `rulesets/common/setup.py` shuffles all three base decks via `RNG.shuffle()`.
- ❌ Room Deck not implemented. [Medium] — requires a new deck zone, a room slot zone, and lifecycle hooks in the END phase.

**"Set aside space for a discard zone next to each of these decks."**
- ✅ `DeckZone` and `DiscardZone` objects exist for each deck type in `engine/zones.py` and `engine/game_zones.py`.

**"Decide on the number of ¢ in the game's ¢ pool. This must be at least 100¢."**
- ✅ `setup_game()` initialises `game_state.cents_pool` to 100. The minimum constraint is not validated at runtime (no guard if someone passes a lower value), but the default is correct.
- ❌ No validation that the pool is ≥ 100. [Trivial] — one assertion in `setup_game()`.

**"Place the top two cards of the treasure deck face up next to it, forming two shop slots."**
- ✅ `setup_game()` draws 2 cards from the treasure deck into `SlotsZone` shop slots.

**"Place the top two cards of the Monster Deck face up next to it, forming two monster slots. Place any event cards put in these slots during setup on the bottom of the deck and replace them. Repeat until both slots have monsters."**
- ✅ `setup_game()` fills monster slots and rejects events (checks `is_event` flag), placing them at the bottom of the deck and retrying, until both slots hold true monsters.

**"If you are playing with the Room Deck, place the top card of the Room Deck next to it, forming a room slot."**
- ❌ Not implemented. [Medium] — see Room Deck note above.

**"If you are playing with bonus souls, shuffle them and pick 3 at random. Place face-up next to the play area."**
- R22.3 candidate: `setup_game(..., bonus_soul_cards=...)` optionally accepts the three distinct Base Game V2 cards, shuffles them with the seeded RNG and exposes them face-up. Disabled mode consumes no bonus-soul RNG. Selection from larger expansion pools remains deferred.

**"Deal a random character card to each player, as well as that character's starting item card."**
- ⚠️ Characters are assigned in order (player 0 → index 0, etc.) rather than randomly. The starting item eternal is created and placed correctly. [Trivial] — shuffle the character list before assignment in `setup_game()`.

**"Characters start the game deactivated (turned sideways). Starting items start the game charged (turned upright)."**
- ✅ Characters are created with `tapped=True` (deactivated). Starting eternals are created with `tapped=False` (charged/upright).

**"Abilities that trigger at the start of the game trigger. No one has priority here and so these abilities will all resolve instantly."**
- ⚠️ `_assign_starting_eternals()` calls `fire_on_enters_play()` for each eternal item. This bypasses the stack (correct), but the "no priority" guarantee is implicit rather than explicitly enforced — if `on_enters_play` pushed something to the stack it would silently accumulate before the first START phase. Eden (whose character ability triggers at game start) is not yet a card in the set. [Easy] — add an assertion or explicit comment that on_enters_play at setup must not push to the stack.

**"Deal 3 loot cards and 3¢ to each player."**
- ✅ `setup_game()` deals 3 loot cards into each player's hand by default. The 3¢ come from the game profile: new CLI games use `mixed-edition-demo-3c`, while `mixed-edition-demo` stays at 0¢ for the fixed panel. `setup_game()` itself keeps the balances it receives.

**"The first player will be the saddest player (or use any fair randomisation)."**
- ⚠️ First player is always player 0. No randomisation is applied. [Trivial] — `RNG.choice()` on player indices before the first START phase.

---

## Card Types — Treasure Cards

**"Treasure cards are found in the treasure deck. Whilst in play, a treasure card is referred to as an item. Items are either controlled by a player or in the shop."**
- ✅ `TreasureDef` in `cards/treasures.py`. In-play items tracked in `PlayerState.items` (list of `ItemInPlay`). Shop items tracked in `SlotsZone` shop slots.

**"Any time a card instructs a player to gain treasure, they gain that many cards from the top of the treasure deck, putting them into play under their control."**
- ⚠️ Effects that grant treasure as a *reward* (e.g. a monster rewarding treasure on death) are handled via a `reward_treasure` field on `MonsterDef`, processed in `resolve_monster_death()`. However, there is no general-purpose `GainTreasureEffect` that arbitrary abilities or loot cards can push onto the stack. [Easy] — add a `GainTreasureEffect(n)` effect class that draws n cards from the treasure deck and calls `fire_on_enters_play()`.

**"A player's starting item is considered an item. Starting items intrinsically have the starting item quality."**
- ✅ Starting items are `ItemInPlay` instances with `eternal=True` and are indistinguishable from other items in play. The Eternal quality prevents them from being destroyed or discarded.

**"Item Borders: gold-bordered = has activated abilities; silver-bordered = no activated abilities."**
- ✅ Modelled implicitly: a `TreasureDef` with a `make_tap_effect` callback corresponds to gold-bordered (active/paid), while one without corresponds to silver-bordered (passive). The distinction is never violated at the model level. No explicit `border` field exists because it carries no mechanical weight.

**"Shop Items: can be purchased. Item abilities do not function while in the shop."**
- ✅ Shop items sit in `SlotsZone` (not in any player's `items` list). Triggered/static callbacks on `TreasureDef` are only called via `fire_on_enters_play()` (purchase) and `fire_on_start_of_turn()` (owning player's START phase), neither of which fires for shop items.

---

## Card Types — Loot Cards

**"When a player is instructed to loot, they draw that many cards from the top of the loot deck into their hand."**
- ✅ `DrawLoot1Effect` (and `AllPlayersDrawLootEffect`) move cards from `DeckZone(loot)` into `HandZone`. If the loot deck is empty, `DeckZone` reshuffles the discard.

**"A player's hand is private, but anyone can count the number of cards in a player's hand."**
- ⚠️ Modelled correctly at the data level (`HandZone` per player). The CLI renders full hand contents to all players — there is no hidden-information enforcement in the engine. [Medium] — requires a view-filtering layer at the CLI/API boundary; not needed for single-device play.

**"Players can play loot cards from their hand whenever they have priority and a loot play available."**
- ✅ `legal_commands()` in `rulesets/common/legality.py` emits `PlayLoot` commands only when the player has priority, has a loot play remaining (`loot_plays_used < max_loot_plays`), and is holding a loot card.

**"When loot cards are played they are put onto the stack. When a loot resolves, perform its loot ability, then put it into the loot discard."**
- ✅ `on_play_loot()` removes the card from hand, wraps the effect in `PlayLootEffect` (which handles the discard on resolution), and pushes it to the stack.

**"Some abilities permit playing loot cards from other zones."**
- ❌ No mechanism for playing loot from zones other than hand. [Medium] — would require a zone parameter on `PlayLoot` command and corresponding legality checks.

**"Some abilities permit playing a loot card without using a loot play."**
- ⚠️ The character ↷ ability grants an extra loot play via `GrantExtraLootPlayEffect`, so the quota tracks "extra plays" correctly. A true "play without consuming a loot play" ability (e.g. a card that says "play a loot for free") is not generically supported. [Easy] — add a `free=True` flag to `PlayLoot` command; in `on_play_loot()` skip quota decrement when set.

**"Trinket: when a trinket resolves it becomes an item. Gain it."**
- ✅ Generic entry is implemented by R20.2. A Trinket is a loot card that becomes an item under its controller when it resolves. The engine retains its loot origin and does not grant Eternal merely because it is a Trinket. Printed abilities and Base Game V2 card definitions remain unverified.

---

## Card Types — Monster Cards

**"Whilst in play, monster cards are referred to as either a monster (if they have a stat block) or an event (if they don't)."**
- ✅ `MonsterDef.is_event` flag distinguishes the two. `MonsterInPlay` wraps monsters; events are handled inline in `place_monster_card()`.

**"If an ability on a monster card doesn't specify a particular player, 'you' means the active player."**
- ✅ All monster event effect callbacks receive `game` and use `game.state.active_player_id` as the implicit "you".

**"Abilities on monster cards only function while in play."**
- ✅ Monster callbacks (`on_death`, `on_miss`, `on_would_take_combat_damage`, `on_would_die`) are only called from combat/death functions in `rulesets/common/combat.py`, which operate exclusively on in-play monsters.

**"When a monster is killed, the active player always receives rewards regardless of who killed it."**
- ✅ `resolve_monster_death()` grants rewards (cents, loot, treasure, souls) to `game.state.active_player_id`, unconditionally.

**"Boss cards have a soul icon. Harder, greater rewards, also yield souls."**
- ✅ `MonsterDef.has_soul`. After death, `resolve_monster_death()` appends the monster's `CardRef` to `active_player.souls` and emits `SoulGained`. Win condition is checked immediately after.

**"Event cards have no stat block. All abilities trigger when the card enters play. When all have resolved, put it into the monster discard."**
- ✅ `place_monster_card()` detects `is_event`, fires `MonsterDef.event_effect(game)` wrapped in `EventCardEffect`, and pushes it to the stack. On resolution, `EventCardEffect.apply()` moves the card to the monster discard.
- ⚠️ Each event currently has exactly one effect function. A card with multiple distinct abilities would need a list of effect factories. [Easy] — change `event_effect` from a single callable to a list.

**"Curse cards: active player chooses which player receives the curse. Placed near their character. When that player dies, put curses into discard."**
- R22.1 registers curse entry and owner death through the shared dispatcher.
  The active player chooses a recipient during entry resolution. Assignment and
  transfer preserve the physical reference and create a fresh control binding.
  Curse of Loss binds its soul target when stacked. The printed ability and
  the keyword discard trigger resolve before the death penalty
  in either order. A remaining deck curse is eligible for refill even if no
  monster remains. With an exhausted deck, the existing event-only recycle guard
  also applies to discarded curses. The default demo profile omits this card.
  [Public acceptance](tests/acceptance/test_curse_lifecycle.py).
- The R22 curse pack registers Curse of Amnesia and Curse of Pain on the same
  lifecycle. The default demo profile omits them.
  [R22 curse pack](#r22-curse-pack).

---

## Card Types — Souls

**"When a player controls a card with a soul icon as a soul, it provides a soul value."**
- ✅ Each `CardRef` in `PlayerState.souls` corresponds to a monster with `has_soul=True`. Soul value is 1 per card (all current monsters).

**"When a player controls a total soul value of 4, they win."**
- ✅ `check_win_condition()` (called after every `SoulGained` event) counts `len(player.souls)` and triggers `GameWon` if ≥ 4.

**"Even if a soul has a soul value greater than 1 it is still a single object."**
- ⚠️ The engine stores souls as a flat list of `CardRef`; there is no `soul_value` field per entry. All current cards have value 1, so this is not yet a problem. A boss worth 2 souls would be counted as 1.
  [Easy] — add `soul_value: int = 1` to `MonsterDef`; change win check to sum values instead of counting entries.

**"Abilities that look for the number of souls a player controls refer to the total soul value."**
- ⚠️ Same issue as above. Win condition uses `len(souls)` rather than summing values. [Easy] — same fix as above; abstract a `total_soul_value(player)` helper used everywhere.

---

## Card Types — Bonus Souls

**All bonus soul rules.**
- R22.3 candidate: YAML definitions, optional outside-game supply, exact physical identity, immediate claims, permanent retirement and soul-value integration. Public acceptance covers Greed at 25¢, Gluttony at ten loot cards, winning via start loot or purchase, and Curse of Loss retirement. The initial R22.3 tests exercised Guppy acquisition with fixture tags. A genuinely contested simultaneous claim has no confirmed ruling and fails closed; contested custom starting states are rejected before setup mutation. See the R22.4 Guppy classification and R22.6 exit evidence below. [Acceptance](tests/acceptance/test_bonus_soul_claims.py).

---

## Card Types — Character Cards

**"A random character card is assigned to each player. While in play, character cards are referred to as characters."**
- ⚠️ Assignment is sequential (not random). Six characters exist: Isaac, Maggy, Cain, Eve, Judas, Lilith. [Trivial] — shuffle before assigning.

**"A character card may list a starting item. This is a triggered ability that doesn't use the stack."**
- ✅ `_assign_starting_eternals()` creates an `ItemInPlay(eternal=True)` for each character's starting item and calls `fire_on_enters_play()` without going through the stack.

**"Starting items have the keyword ability Eternal."**
- ✅ `ItemInPlay.eternal = True` for all starting items. `resolve_player_death()` skips eternal items when choosing the death penalty item.

**"Character cards have a stat box with Health and Attack stats."**
- ✅ `CharacterDef.base_hp` and `CharacterDef.attack` are read into `PlayerState.max_hp` and `PlayerState.attack` at setup.

**"If an ability allows a player to be attacked by another player, it will specify what their evasion is for that attack."**
- ❌ Player-vs-player attacks not implemented. [Hard] — requires: a new `PlayerAttackTarget`, evasion lookup from the ability that enables it, and extending the combat loop to handle players as defenders (including their death steps mid-combat).

**"A character may be worth souls if it has a soul icon (e.g. The Lost provides 1 soul value)."**
- ❌ No character in the current card set has a soul icon. The rule is not violated but also not modelled. [Easy] — add `soul_value: int = 0` to `CharacterDef`; contribute to `total_soul_value()` computation.

---

## Card Types — Room Cards

**All room card rules.**
- ❌ Entirely absent. Rooms (from the Requiem expansion) are an optional system. No `RoomDef`, no room slot zone, no end-phase discard logic, no room abilities.
  [Complex] — a self-contained expansion module. Requires: new card type + deck zone, a room slot, activated-ability-only-for-active-player restriction, and the end-phase "discard if monster died" option. Discarding a room that has not changed for a full round belongs only to the solitaire and co-op rules. Planned as [R22.2 and R22.5](ROADMAP.md#r222-and-r225--room-deck-and-first-room-cards).

---

## Abilities — General

**"Abilities only function while an object is in play."**
- ⚠️ Enforced by convention rather than by architecture. Monster trigger callbacks (`on_death`, `on_miss`, etc.) are only called from `combat.py` while the monster is in a slot. `on_start_of_turn` and `on_enters_play` on treasure items are only called while the item is in a player's `items` list. There is no universal in-play gate checked before any callback fires — a programming mistake in a new card could invoke an ability from a non-in-play source without triggering any guard.

**"If an ability is activated or triggered and put on the stack, and the object that created it subsequently leaves play before that ability resolves, the ability is not removed from the stack and will still take effect."**
- ⚠️ Partially correct. `TreasureActivateEffect` is built from the `TreasureDef` callback at activation time and pushed to the stack; the `ItemInPlay` that sourced it is not held by reference in the effect wrapper, so destroying the item before the effect resolves does not remove the stack item. However, the `inner` effect inside `TreasureActivateEffect` is often a closure that captured `game` directly rather than a snapshot. If the game-state at resolution differs from at activation (item destroyed, etc.) the closure may behave differently but won't fizzle as intended. This is partially correct in outcome for current cards but is not architecturally guaranteed.
- ❌ Monster trigger callbacks are not put onto the stack at all (see Triggered Abilities below), so this rule is moot for them currently.

**"Targets of abilities are chosen when the ability is put onto the stack, not when it resolves. If the target is no longer valid when it resolves, the ability fizzles."**
- ⚠️ Targets are included in the command at dispatch time (e.g. `ActivateItem.target`, `PlayLoot.target`), which is correct. The target is passed directly to `make_tap_effect(target, game)` and baked into the `Effect` object before it is pushed to the stack — so the target is locked in at stack-push time.
- `validate()` on effects checks target validity at resolution time and returns `False` to fizzle — this is correct.
- ❌ However, fizzle logic is inconsistent. `PlayLootEffect.validate()` delegates to `inner.validate()` — if the inner fizzles, the loot card is never discarded (it is in limbo between hand and discard). The comment in the source acknowledges this: *"If inner.validate() returns False the card remains out-of-zone (limbo)."* [Medium] — `PlayLootEffect` should always discard the loot card regardless of whether the inner validates.

**"'Choose one-' choices are made when the ability is put onto the stack."**
- ❌ No multi-choice ability exists yet. The architecture has no `ChoiceEffect` or branching-at-stack-push mechanism. [Medium] — requires a `ChoiceAbilityDef` that prompts the player at push time and selects a sub-effect to wrap.

---

## Abilities — Costs

**"Costs are effect text followed by a colon."**
- ⚠️ Costs for ↷ abilities (deactivate the item) and $ abilities (pay cents) are checked in `legality.py` before a command is legal and consumed in `on_activate_item()` / `on_activate_character_ability()` before the effect is pushed to the stack — which is correct.
- ❌ No declarative `cost` field on ability definitions. Costs are implicit in the legality check and the activation handler. A new card with an unusual cost (e.g. "pay 1 HP" or "discard a loot card") requires custom legality code and custom activation code rather than declaring `cost=PayHPCost(1)`. [Medium] — add a `Cost` protocol with `can_pay(game) -> bool` and `pay(game) -> None`; store it on `AbilityDef`.

---

## Abilities — Activated Abilities

**"Activated abilities can be activated at any time a player has priority and can pay their costs."**
- ❌ **Bug**: `on_activate_item()` in `rulesets/common/items.py` always looks up the item in `game.state.active_player_id`'s items list, regardless of which player submitted the `ActivateItem` command. If a non-active player has priority and activates one of their own items, the engine looks in the wrong player's items and silently does nothing. Item activation is effectively restricted to the active player only, which contradicts the rules.
  [Easy] — `on_activate_item()` must accept the commanding player's ID and look in that player's items, not `active_id`.

**"↷ abilities can only be activated if the object is charged (upright)."**
- ✅ `legality.py` checks `not item.tapped` before emitting an `ActivateItem` command for ↷ items.

**"$ abilities can be activated even if the object is deactivated."**
- ✅ Modelled correctly: the legality check for $ items does not require `not item.tapped`; it only checks that the cost (cents) can be paid.

**"Activated abilities on rooms can only be activated by the active player."**
- ❌ Rooms not implemented.

---

## Abilities — Static Abilities

**"Static abilities are always true. They don't use the stack."**
- ⚠️ Static abilities are not a formal category in the engine. They are modelled as fields directly on `PlayerState` or `MonsterInPlay` that are checked at the point of need:
  - `ItemInPlay.eternal` — prevents death-penalty destruction and discard routing. ✅ Correctly implemented, doesn't use stack.
  - `PlayerState.damage_cap` — caps damage per hit (from Dead Cat). ✅ Checked inline in damage effects.
  - `MonsterInPlay.evade_bonus / attack_bonus` — temporary stat modifiers. These are better described as continuous effects (reset at end of turn) than static abilities. ⚠️
  - `is_guppy` flag on `TreasureDef` — ✅ flag exists; ❌ the static ability it enables (counts toward Guppy soul condition) is not checked anywhere.
- ❌ No general static-ability infrastructure. A card with a novel static ability (e.g. "You have +1 ATK") requires a new field on `PlayerState` or `MonsterInPlay` and manual checks at every relevant site. [Hard] — a proper static-ability layer would compute derived stats on demand from all in-play static abilities rather than mutating model fields directly.

---

## Abilities — Triggered Abilities

**"Triggered abilities are put onto the stack the next time a player would receive priority."**
- ❌ **This is the largest architectural gap in the engine.** All triggered abilities in the current codebase are implemented as direct Python callbacks that execute immediately and synchronously when the triggering condition is met — they are never pushed onto the stack. Specifically:
  - `on_enters_play` on `TreasureDef`: called directly by `fire_on_enters_play()`.
  - `on_start_of_turn` on `TreasureDef`: called directly by `fire_on_start_of_turn()`.
  - `on_death`, `on_miss`, `on_would_take_combat_damage`, `on_would_die` on `MonsterInPlay`: called directly inline in `combat.py`.
  - Monster event card effects: pushed to the stack via `EventCardEffect` — ✅ this is the only triggered ability correctly using the stack.
  
  Per the rules, all of these (except event cards and the start-of-game ability) should be pushed to the stack at the next priority window, allowing players to respond. The current implementation means no player can ever respond to a triggered ability from an item or monster trigger.
  
  [Complex] — A trigger queue is needed. When a triggering condition is met, the callback should enqueue a `PendingTrigger` rather than executing immediately. At the next priority window, all pending triggers are pushed to the stack (game-controlled ones first, in active-player-chosen order; then player-controlled ones in turn order). This is a foundational change that touches every triggered ability site in the engine.

**"If multiple triggered abilities trigger at once: game-controlled first (in active-player-chosen order), then player-controlled (in turn order starting from active player)."**
- ✅ R23.3 places game-controlled and player-controlled trigger groups in rules order and exposes owner-bound placement decisions. [Implementation and verification](#r233-simultaneous-trigger-ordering)

**"Circled-number triggers fire whenever any roll resolves as that number, regardless of context."**
- ❌ Dice rolls are not first-class stack items; there is no roll-resolution event that circled-number triggers can listen to. [Hard] — depends on Sprint 14 dice-on-stack work; once rolls are stack items with a `resolved_value`, circled-number triggers can be checked after each roll resolves.

---

## Abilities — Loot Abilities

**"Any ability written on a loot card is a loot ability. Loot abilities are performed when the loot resolves."**
- ✅ Every loot card's effect is built by `make_loot_effect()` in `cards/loot.py` and wrapped in `PlayLootEffect`. The effect is only applied when `PlayLootEffect.apply()` runs (i.e., when the stack item resolves), not when the loot is played. This is correct.
- ⚠️ `LootRollEffect` rolls a d6 **inside its own `apply()`** method and immediately dispatches to a branch effect. The roll is not put onto the stack as a separate item — players cannot respond between the roll result becoming known and the outcome applying. This violates the rules for roll abilities on loot cards. [Hard] — depends on Sprint 14; the d6 result must be a stack item, and the branch selection must be a triggered ability that fires after the roll resolves.

---

## Abilities — Keyworded Abilities

**Eternal**
- ✅ Fully implemented as `ItemInPlay.eternal = True`. Eternal objects are skipped by death-penalty item destruction and by `resolve_monster_death` discard routing. The `Destroy/Kill` logic in `combat.py` respects the eternal flag. Functions correctly in play; correctly absent outside play (characters that are deactivated/killed still go through death steps because the Eternal constraint is on items, not characters).

**Trinket**
- ✅ Generic `is_trinket` flag and loot-to-item resolution path are implemented by R20.2. Individual card abilities remain open.

**Ambush**
- ❌ Not implemented. No `is_ambush` flag, no "place in monster slot and force additional attack" logic. [Hard] — requires covered-in-slot support (see Game Zones section) plus a mechanism to grant an additional forced attack against the newly placed monster.

**Guppy**
- R22.3 candidate: the threshold evaluator counts controlled treasures and registered trinkets tagged `is_guppy`. Item acquisition and atomic transfer call the evaluator. R22.4 registers the printed Guppy classification for Guppy’s Head and Guppy’s Paw in production YAML. Public-command acceptance covers acquisition and Decoy exchange with those two card IDs, including immediate victory at four souls. Their activated abilities came with the [third card pack](#r26-card-pack-3).

- R22.6 exit coverage checks that Curse of Loss destroys a soul before the death penalty and leaves play once for either trigger order. After the cursed player loses Soul of Greed, the other player resolves a coin loot at 24¢ and reaches 25¢ without receiving the retired soul. [Curse lifecycle](tests/acceptance/test_curse_lifecycle.py) and [bonus soul acceptance](tests/acceptance/test_bonus_soul_claims.py).

**Curse**
- R22.1 implements curse entry, control binding and discard on owner death.

**Indomitable**
- ❌ Not implemented. No `is_indomitable` flag. The expand-monster-slots mechanic (which Indomitable requires) is not implemented. "This can't be covered" is also not enforceable until covered-in-slot exists. [Medium] — requires slot expansion (add a slot to `SlotsZone`, fill it) and a pre-placement check.

**Roll-**
- ⚠️ The concept exists via `LootRollEffect` (branch-on-roll-result), but it does not match the rules definition. Per the rules, a Roll- ability: (1) creates a dice roll on the stack, (2) after the roll resolves, puts a triggered ability on the stack that reads the result. Currently both steps happen atomically inside a single `apply()` call with no stack involvement and no priority windows between them. [Hard] — Sprint 14 work; dice must be first-class stack items.

**Team Up**
- ❌ Not implemented. No `has_team_up` flag, no "other players make attack rolls after each active-player roll" logic in the combat loop. [Hard] — requires the combat loop to query whether each monster has Team Up and, if so, iterate through non-active players and generate attack rolls for each of them after every active-player roll.

**Familiar**
- ❌ Not implemented. No `is_familiar` flag on items; items cannot be selected as attack targets in `legality.py`. [Medium] — add `is_familiar` to `TreasureDef`; add familiar items to legal attack targets in `legality.py`; extend combat to handle item-as-defender (using its stat block from `TreasureDef`).

---

## Effects

**"`Effect` protocol: `validate(ctx) -> bool` and `apply(ctx) -> None`."**
- ✅ Defined in `model/effects.py`. All concrete effect classes implement this protocol. `validate()` is checked at resolution time before `apply()` is called; returning `False` fizzles the effect.

**Concrete effect inventory in `rulesets/common/effects.py`:**

| Effect class | What it does | Rules-complete? |
|---|---|---|
| `DrawLoot1Effect` | Draw 1 loot into target player's hand | ✅ |
| `GainCentsEffect` | Player gains N cents | ✅ |
| `LoseCentsEffect` | Player loses up to N cents | ✅ |
| `DealDamageEffect` | Damage a player (respects damage_cap + prevent_damage) | ✅ |
| `DealDamageToMonsterEffect` | Damage a monster in a slot (validate checks slot occupied) | ✅ |
| `PreventDamageEffect` | Add prevent_damage shield to a player | ✅ |
| `PreventDamageToMonsterEffect` | Add prevent_damage shield to a monster | ✅ |
| `AoDamageEffect` | Put one N-damage instance per monster, in the controller's chosen order, then one per player on the stack | ✅ [Mama Mega](#r24-and-r173-group-damage-diagnosis) |
| `CombatMissDamageEffect` | Pending miss damage; fizzles if combat ends | ✅ |
| `AllPlayersGainCentsEffect` | Each player gains N cents in turn order | ✅ |
| `AllPlayersTakeDamageEffect` | Put one N-damage instance per player on the stack, resolving in turn order from the controller | ✅ [Blank Rune](#r24-and-r173-group-damage-diagnosis) |
| `AllPlayersDrawLootEffect` | Each player draws N loot in turn order | ✅ |
| `ResetAttackEffect` | Grant active player one additional attack (reset attack_used) | ✅ |
| `GrantExtraLootPlayEffect` | Grant player one additional loot play this turn | ✅ |
| `CancelStackItemEffect` | Remove a StackItem from the stack without resolving | ⚠️ loot discard bug (see Stack zone) |
| `LootRollEffect` | Roll d6 inline and apply a branch effect | ⚠️ roll not on stack |
| `PlayLootEffect` | Wrapper: resolve inner effect then discard loot card | ⚠️ fizzle leaves card in limbo |
| `TreasureActivateEffect` | Wrapper: resolve inner effect; destroy if one-use | ✅ |
| `EventCardEffect` | Wrapper: resolve inner effect; clear slot and discard event | ✅ |

**Missing effect classes needed for planned features:**
- `GainTreasureEffect` — gain N cards from treasure deck top [Easy]
- `RemoveFromGameEffect` — move a card to outside-the-game zone [Easy]
- `HealEffect` — heal a player or monster by N HP [Easy]
- `RechargeItemEffect` — recharge a specific item (Battery cards) [Easy]
- `DestroyItemEffect` — destroy a specific item [Easy]
- `StealItemEffect` — give an item from one player to another [Medium]
- `DiscardLootFromHandEffect` — player-choice discard (not just first card) [Easy]

---

## Effects — Continuous Effects

**"Continuous effects change characteristics, either indefinitely or until an endpoint."**
- R25.1 derives ordinary stats from the current controlled items and each monster's own static abilities. Temporary stat deltas and prevention retain their existing lifecycle.

**"Effects created by triggered/activated abilities last until the indicated endpoint."**
- ⚠️ End-of-turn cleanup in `turn.py` resets some temporary fields: `monster.prevent_damage`, `monster.evade_bonus`, `monster.attack_bonus`, `player.prevent_damage` are cleared. This is a hard-coded cleanup sweep rather than endpoint tracking on individual effects.
- ❌ "Indefinite" continuous effects (no endpoint specified) are modelled as permanent field mutations with no removal path unless the source card is destroyed (no tracking of which mutation came from which card). If a passive item is stolen or destroyed, its static modifications to `PlayerState` fields are not undone.
- ❌ Effects like "Items you control gain Eternal till end of turn" cannot be expressed. There is no way to temporarily set a flag on a set of objects and automatically clear it at a specified endpoint.

  [Complex] — a proper continuous effect layer would: (1) maintain a list of `ContinuousEffect` objects with a source, an affected target, a modified characteristic, and an optional endpoint; (2) replace direct field reads of derived stats with a `query_stat(target, stat)` function that applies all applicable continuous effects; (3) remove expired effects at each endpoint.

**"Static abilities create a continuous effect that lasts while the card is in its appropriate zone."**
- A supported static item modifier contributes while the item is controlled. Removing or transferring that item changes the next query. Conditional modifiers and broader target groups remain open.

---

## Effects — Replacement Effects

**"Replacement effects modify how things work. They most commonly use the word 'instead'. They don't use the stack."**
- ❌ No replacement effect system exists anywhere in the engine. There is no `ReplacementEffect` class, no event-interception mechanism, and no "would happen / replace with" framework.

**"Prevent damage" and "prevent death" are replacement effects.**
- ⚠️ Damage prevention is implemented as a `prevent_damage` integer shield on `PlayerState` and `MonsterInPlay` that is consumed before HP is reduced. This produces the correct numerical outcome but is architecturally a pre-damage modifier field, not a replacement effect. It cannot be conditionally applied ("prevent the next instance of damage dealt by a monster"), only consumed unconditionally in FIFO order.
- ❌ Death prevention (preventing death from going onto or resolving off the stack) is not modelled as a replacement effect. The `on_would_die` monster callback is the only death-prevention mechanism, and it is a direct synchronous check rather than a stack-level replacement.

**"This enters play deactivated / as [condition]."**
- ❌ No replacement-on-entry system. `on_enters_play` callbacks can apply post-entry mutations but cannot replace the entry event itself. A card with "this enters play deactivated" would need a hardcoded `item.tap()` call in its `on_enters_play` callback — functional but not architecturally correct.

**"If two replacement effects replace the same event, the affected player chooses the order."**
- ❌ Entirely absent. Player-choice ordering of simultaneous replacement effects requires both the replacement effect layer and a player-prompt mechanism.

  [Complex] — a replacement effect system is one of the harder engine additions. It requires hooking into every point where a game event "would happen" (damage, gaining resources, entering play, dying, etc.), collecting all applicable replacement effects, potentially prompting the player to choose an order, and executing the modified event. Every existing damage/gain/entry site in `effects.py` and `combat.py` would need to be refactored to go through this hook.

---

## Specific Mechanics

**Activate**
- ✅ ↷ abilities: `on_activate_item()` taps the item and pushes the effect. ✅ Character ↷: `on_activate_character_ability()` taps the character and pushes `GrantExtraLootPlayEffect`.
- ❌ Non-active player item activation bug — see Activated Abilities section.

**Additional Names**
- ❌ No `additional_names: list[str]` field on any card def. No ability that grants additional names exists in the current card set, but the model cannot express it. [Easy] — add `additional_names: list[str] = []` to all card defs; extend name-matching logic in any ability that checks card names.

**And vs Then (effect composition)**
- ❌ No structured "and vs then" in effect composition. Python effect closures do not distinguish between dependent chaining ("and") and independent chaining ("then"). A two-part effect is always expressed as a single `apply()` method that executes both parts unconditionally — equivalent to "then". To model "Discard a loot card **and** loot 2" (where the second part depends on the first succeeding), the effect's `apply()` would need to check whether the first action succeeded before proceeding. No current effects need this distinction, but it is a latent correctness gap. [Medium] — introduce a `ConditionalEffect(condition_effect, consequent_effect)` that only applies the consequent if the condition effect applied successfully.

**Attackable Items and Rooms**
- ❌ Not implemented. Items and rooms have no stat blocks, no `Familiar` keyword path, and are not valid attack targets in `legality.py`. [Hard] — see Familiar keyword and Anatomy of a Card.

**Attacking Other Players**
- ❌ Not implemented. `legality.py` only generates `AttackMonster` commands targeting monsters. No `AttackPlayer` command type exists. [Hard] — requires a new command, a player evasion source (from the enabling ability), and extending the combat loop to handle a player as the defender.

**Cancel**
- ✅ `CancelStackItemEffect` removes a target `StackItem` by `stack_id`. Used by Butter Bean.
- ✅ "If death is canceled, heal to at least 1 HP": the death-cancellation path in `combat.py` / `resolve_player_death()` includes a heal-to-1 step.
- ⚠️ The loot-card-to-discard issue when canceling a `PlayLootEffect` wrapper — see Stack zone section.

**Copying (skipped here)**
- See Abilities section above. No `CopyEffect`, no item-copies-item, no loot-copies-loot, no ability-copies-ability. [Complex] — copying items requires cloning `copiable qualities` (abilities, name, stat block, reward box, soul icon) without carrying over instance-specific state (counters, tap state, damage); copying loot requires creating a new `StackItem` with the same effect but fresh targets; copying an ability requires re-pushing the effect to the stack without paying costs again. Each sub-case is Medium on its own; all three together are Complex.

---

## Counters

**"Generic counters vs named counters. Named counters count as counters for all purposes."**
- ⚠️ `ItemInPlay.counters: Dict[str, int]` stores named counters only. There is no separate generic counter slot — a generic counter would be stored under an arbitrary key (e.g. `"counter"`). The rules say named and generic counters are interchangeable for count-checking purposes, but this is not enforced; each ability would need to manually sum all counter types to get a total. No current card needs this, but it is a latent gap. [Easy] — document a convention (e.g. generic counters stored under key `"generic"`); add a helper `total_counters(item) -> int` that sums all keys.

**"Counters can serve as the activation cost for $ abilities."**
- ⚠️ The cost-checking infrastructure for $ abilities is in `legality.py` and is cent-based. A counter-spend cost would require a new cost type. `ItemInPlay.counters` exists and can be read in a legality check, but there is no `RemoveCounterCost` in the cost model. [Easy] — add a cost-check path for `counters[key] >= n` in legality and a `counters[key] -= n` step in activation.

**"Counters are tied to the object. Move with it if given or stolen. Not copied."**
- ✅ `ItemInPlay.counters` travels with the `ItemInPlay` object wherever it goes (give/steal not yet implemented, but the data would move correctly since the object itself moves).
- ❌ Not copied: copying not implemented; no copy path exists to accidentally carry counters.

**"Counters removed when object leaves play."**
- ⚠️ When an item is destroyed (removed from `player.items` and added to discard as a bare `CardRef`), the `ItemInPlay` wrapper (and its `counters` dict) is simply discarded — counters vanish implicitly. This is correct in outcome, but no explicit "clear counters on leave-play" step fires, so any triggered ability listening for counter removal would not be invoked. [Easy] — add a `clear_counters()` call in the leave-play path if triggered counter-removal abilities are ever added.

**"Counters put on a player are tied to the player, not their character card."**
- ❌ `PlayerState` has no `counters` field. Players cannot hold counters at all. Any ability that places a counter on a player (not on an item) has no model to write to. [Easy] — add `counters: Dict[str, int]` to `PlayerState` following the same pattern as `ItemInPlay`.

**Special Counters — HP Counters, ATK Counters, Eternal Counters**
- ❌ None of the three special counter types are implemented. No card in the current set uses them, but they are part of the core rules.
  - HP counters: would require that adding/removing them triggers a `max_hp` recalculation on the target. [Medium] — a `recalculate_hp(target)` pass that sums base HP + HP counter bonuses.
  - ATK counters: same pattern; `recalculate_attack(target)`. [Medium]
  - Eternal counters: adding one should set `eternal = True` (or increment an `eternal_counter_count`); removing the last one should unset it. [Easy] — but depends on having player-level counters if placed on a player.

---

## Damage

**"Damage is put on the stack targeting an object. When it resolves, it is marked on the object."**
- Superseded: `QueueAbilityDamageEffect` puts ability damage on the stack, and `AllPlayersTakeDamageEffect` and `AoDamageEffect` now use it, as described in the [group damage diagnosis](#r24-and-r173-group-damage-diagnosis). The original assessment follows.
- ❌ **Core architectural gap.** Damage is never a first-class stack item in the current engine. Every damage-dealing effect in `effects.py` (`DealDamageEffect`, `AllPlayersTakeDamageEffect`, `CombatMissDamageEffect`, etc.) applies HP reduction directly inside `apply()` with no intermediate stack representation. The sole exception is `CombatMissDamageEffect`, which is itself a stack item — but it applies the damage directly when it resolves, without creating a further "damage" stack item. This means players can never respond between "damage is declared" and "damage is marked". [Hard] — a proper damage-on-stack system would represent each damage instance as a `DamageStackItem(target, amount, source)`, allowing Soul Hearts and other prevention tools to target it before it resolves.

**"Objects cannot go below 0 HP. An object at 0 HP can still be targeted by damage but it won't be marked."**
- ✅ `max(0, player.hp - amount)` in all damage effects; `max(0, monster.current_hp - ...)` in `MonsterInPlay.take_damage()`. HP floors at 0 correctly.
- ⚠️ "Damage not marked if object is at 0 HP": `DealDamageEffect.apply()` subtracts from `player.hp` which is already 0, resulting in `max(0, 0 - n) = 0` — correct numerical outcome, but no explicit guard skips the call when HP is already 0.

**"Death put on the stack the next time a player would receive priority."**
- ⚠️ Player and monster deaths are queued and checked at priority-pass points in the game loop (via `check_combat_attacker_death`, `check_combat_defender_death`, `check_all_monster_deaths_out_of_combat`). This is architecturally correct in concept but is triggered by explicit check calls at specific sites, not by a universal HP-reaches-0 listener. A damage path that isn't followed by one of these check calls would leave a dead-but-not-dying object in play. [Medium] — centralise the death-check into a single post-mutation hook called after every HP modification.

**"Damage source is tracked. Source is only considered to have dealt damage when it resolves."**
- ❌ No `damage_source` field on any damage effect or stack item. The concept of "who dealt this damage" (relevant for abilities like "each time this deals damage, do X") cannot be queried. [Easy] — add an optional `source: Optional[CardRef]` to `DealDamageEffect` and `CombatMissDamageEffect`; emit it in the damage event.

**"You can't deal or take 0 damage."**
- ❌ No guard. `DealDamageEffect(amount=0)` is a valid object; calling code could push it to the stack and it would resolve as a no-op, but it should not be pushed at all. [Trivial] — assert `amount > 0` in each damage effect's `__post_init__`, or add a pre-push check in the sites that create damage effects.

**"If max HP is reduced, remove equivalent marked damage (not considered healing)."**
- ❌ Not implemented. `PlayerState` has both `max_hp` and `hp`. Reducing `max_hp` (e.g. via Dead Cat consuming a charge) does not trigger any adjustment to `hp`. A player at 1/2 HP who loses a max-HP point should remain at 1/1, but the engine would leave them at 1/1 anyway only because HP is not stored as a "damage marked" value — it is stored as current HP directly. However, if `max_hp` is reduced below current `hp`, the player would have HP above their max, which is incorrect. [Easy] — after any `max_hp` reduction, clamp `player.hp = min(player.hp, player.max_hp)`.

**"If an object stops having an HP stat, any marked damage is removed."**
- ❌ No mechanism. Items do not currently have HP stats so this is moot in practice, but there is no general hook for "HP stat removed → clear damage". [Easy once attackable items exist] — clear the HP fields when the stat block is removed (e.g. if an item loses its Familiar keyword mid-combat).

---

## Deactivate

**"To deactivate an object, change it to a deactivated state (turned sideways 90°)."**
- ✅ `ItemInPlay.tap()` sets `is_tapped = True`. Character cards use the same `ItemInPlay` wrapper and the same `tap()` method. `legality.py` gates ↷ abilities on `not item.is_tapped`.

---

## Destroy and Kill

**"Set HP to 0 if the object has an HP stat. If it doesn't die or has no HP stat, move to discard. Characters and eternal objects are not moved to discard."**
- ⚠️ The death-penalty item destruction path (`resolve_player_death()`) correctly removes the item from `player.items` and adds its `CardRef` to `treasure_discard`, skipping eternal items. This is correct for that specific case.
- ❌ No general-purpose `DestroyItemEffect` usable by arbitrary card abilities. Any card that says "destroy target item" would need its own bespoke effect implementation. [Easy] — add `DestroyItemEffect(target_instance_id, player_id)` that finds and removes the item, routes its `CardRef` to `treasure_discard`, and checks for the eternal flag.
- ❌ Destroying souls: `PlayerState.souls` is a `List[CardRef]`. No soul-destroy effect exists; souls cannot currently be targeted for destruction by abilities. [Easy] — add a `DestroySoulEffect`.
- ❌ Destroying monsters outside of combat (e.g. via a bomb ability): `DealDamageToMonsterEffect` reduces HP but does not trigger `resolve_monster_death()`. A monster killed by an ability outside of a `RollCombat` command would be left at 0 HP without dying. The `check_all_monster_deaths_out_of_combat()` helper exists and is called at certain points, but whether it covers all ability-triggered kills depends on call-site discipline. [Medium] — centralise into a post-ability-resolve hook.

**"Die is a related action: the game destroys/kills a specified object."**
- ⚠️ Monster death via the combat path is well-handled. A general "die" command for arbitrary in-play objects (items, souls, players outside of normal death flow) is not a first-class action; each case needs bespoke code.

---

## Discard (action)

**"To discard, move the specified number of loot cards from your hand into the loot discard."**
- ⚠️ The death-penalty discard calls `player.hand.pop(0)` — it always discards the **first** card in the hand list, not a card of the player's choice. Per the rules, the player chooses which loot card to discard. [Easy] — for the death-penalty discard, prompt the player to choose a card index; in a non-interactive context (bots) default to index 0, but the interface should expose the choice.
- ❌ No general `DiscardLootFromHandEffect` that lets the active player select which card to discard (needed for abilities like "discard a loot card: gain 3¢"). [Easy] — add `DiscardChosenLootEffect(player_id, choice_index)` that removes `hand[choice_index]` and adds it to loot discard; legality generates one command per hand card.

---

## Doubling ¢

**"If an ability instructs you to double ¢, that player gains x¢ where x is the number they currently have."**
- ❌ No `DoubleCentsEffect`. No current card in the set uses it. [Trivial] — add `DoubleCentsEffect(player_id)` that reads `player.cents` and calls `gain_cents(player.cents)`.

---

## Each

**"Each player does something — in turn order, starting from the controller (or active player if game-controlled)."**
- Superseded: the cents and loot effects, `AllPlayersTakeDamageEffect` and `AoDamageEffect` now start with the controller. The original assessment follows.
- ✅ `AllPlayersGainCentsEffect`, `AllPlayersTakeDamageEffect`, `AllPlayersDrawLootEffect` all iterate `ctx.turn_order`, which starts from the active player. Correct for game-controlled abilities.
- ❌ For player-controlled "each" abilities, the iteration should start from the controlling player, not always the active player. No current "each" effect tracks a `controller_id` to start from. [Easy] — add an optional `start_player_id` parameter to each "all players" effect; default to `ctx.active_player_id`.

**"Each player dies / takes damage — deaths added to stack in REVERSE turn order so they resolve in forward turn order."**
- Superseded for `AllPlayersTakeDamageEffect` and `AoDamageEffect`, which now stack one instance per player in reverse order. The original assessment follows.
- ❌ Not modelled. `AllPlayersTakeDamageEffect` applies damage directly in `apply()` rather than pushing individual damage instances to the stack. The reverse-order stacking rule is therefore irrelevant currently, but it will matter once damage and death are first-class stack items. [Hard] — depends on damage-on-stack (see Damage section).

**"Each monster takes damage — the controlling player (or active player) chooses the order."**
- Superseded: `AoDamageEffect` now asks the ability's controller for the order. The original assessment follows.
- ❌ `AoDamageEffect` iterates `monster_slots.filled_indices()` which returns slot indices in array order. No player choice is offered. [Easy] — once a player-choice UI mechanism exists, request ordering before the loop; for bots, array order is a valid default.

**"Each living player" filter.**
- ❌ The "each" effects iterate `ctx.turn_order` unconditionally. Dead players (HP = 0) are included in the iteration. Per the rules, "each living player" should skip players with 0 HP. `PlayerState.is_alive()` exists but is not called by any "each" effect. [Easy] — add an `alive_only: bool = False` parameter to each "all players" effect and filter with `player.is_alive()` when set.

**"Each item in play — shop items rerolled last."**
- ❌ No effect currently targets all items in play. When such an effect is added, it would need to iterate player-controlled items first (in turn order) and shop items last. [Easy] — when implementing such an effect, follow this ordering explicitly.

---

## Expand Slots

**"Expanding increases the number of slots of the specified type."**
- ❌ `SlotsZone` has a fixed `size: int` set at construction time with `slots = [None] * size`. There is no `expand()` method; the list and the size counter cannot be grown after creation. This blocks: the Indomitable keyword, any card that adds a shop slot, and any card that adds a monster slot.
  [Medium] — add `SlotsZone.expand(n: int = 1)` that appends `n` `None` entries to `self.slots` and increments `self.size`; update `__len__` to use `len(self.slots)` dynamically. All code that iterates slots by index already works correctly; only `size`-based boundary checks need updating.

---

## Fizzle

**"Fizzling is when the game cancels a loot, ability, or dice roll because the game state is invalid."**
- ✅ `Effect.validate(ctx) -> bool` is checked at resolution time in the game loop. Returning `False` causes the `StackItem` to be popped without calling `apply()`, and an `EffectFizzled` event is logged (visible in the CLI renderer).

**"Targets may become invalid (e.g. item recharged, item destroyed) — ability fizzles."**
- ✅ Effect `validate()` methods check current game state, not state at push time. `DealDamageToMonsterEffect.validate()` checks the slot is still occupied; `CombatMissDamageEffect.validate()` checks `combat.is_active`. These correctly fizzle when targets change.
- ⚠️ Not all effects have meaningful `validate()` implementations — several return `True` unconditionally. A `DealDamageEffect` targeting a player will never fizzle even if the player has left the game, because no such condition is checked. [Easy per effect] — add state-validity checks wherever a target could become invalid between push and resolution.

**"Any unresolved attack rolls and combat damage fizzle when an attack is canceled."**
- ✅ `combat.is_active = False` is set when the attack ends. `CombatMissDamageEffect.validate()` returns `self.combat.is_active`, so any pending miss damage on the stack fizzles immediately when the attack is canceled.
- ❌ Attack rolls are not stack items (dice are not on the stack), so there is nothing to fizzle for them specifically. This will need to be implemented as part of Sprint 14.

**"Dice rolls fizzle."**
- ❌ Dice rolls are not first-class stack items; they cannot fizzle as stack items. [Hard] — Sprint 14 prerequisite.

---

## Flip

**"Flip an object means to flip it onto its back face, if it has one. Object is still the same object. Only visible face characteristics apply."**
- ❌ No back-face concept exists anywhere in the engine. No card def has a `back_face` field. No `is_flipped` state on `ItemInPlay` or `MonsterInPlay`. No card in the current set has a back face, but several exist in the full game (e.g. double-sided boss cards).
  [Medium] — add `back_face: Optional[TreasureDef | MonsterDef]` to the relevant def types; add `is_flipped: bool` to `ItemInPlay` / `MonsterInPlay`; gate all stat and ability lookups on which face is currently visible.

**"Flip a dice roll means change the result to 7 minus the current result."**
- ❌ Dice rolls are not stack items; there is no roll-result value to flip. [Easy once Sprint 14 lands] — add a `flip_roll()` helper that sets `roll.value = 7 - roll.value`; usable by any card or ability that says "flip a roll".

---

## Gaining and Giving

**"To gain ¢, move ¢ from the game's pool into your pool."**
- ✅ `GainCentsEffect` increments `player.cents` directly. `player.cents` is not bounded above (no pool depletion check). The game pool is modelled as a separate value but depletion is not enforced.

**"To gain treasure, move cards from the top of the treasure deck into play under your control."**
- ⚠️ The monster reward path (`reward_treasure`) draws from the treasure deck and calls `player.gain_treasure()`. There is no general-purpose `GainTreasureEffect` for arbitrary abilities (e.g. a loot card that says "gain 1 treasure"). [Easy] — add `GainTreasureEffect(player_id, count)`.

**"To gain an object in play (e.g. an item or soul), move it under your control."**
- ⚠️ Souls are appended to `player.souls` on monster death — correct. `TransferItemEffect` moves an already-in-play item from one player to another, always as a give (see below). Moving a soul from one player to another is not implemented; the [inventory](EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) lists the cards that need it.

**"Gaining and giving are mechanically distinct. Stealing and swapping count as giving, not gaining."**
- ⚠️ Tracked for items, on the give side only. Giving or swapping an item emits `ItemGiven`, and triggered abilities can watch for it. Buying an item or gaining treasure as a reward does not emit it. There is no `ItemGained` event, so an ability cannot trigger on gaining an item. Giving or swapping loot emits no give event. [Medium] — add `ItemGained` for the paths that gain an item, and a give event for loot. [Events](foursouls/engine/events.py), [transfer](foursouls/rulesets/common/movement.py), [acquisition](foursouls/rulesets/common/items.py), [acceptance](tests/acceptance/test_r21_item_control.py)

**Give / Steal / Swap — items, loot, and ¢**
- ✅ Give an item to another player: `transfer_item` builds `TransferItemEffect`, and the `give_items` cost makes a give the payment for an activation. No registered card uses either one yet. [Effect](tests/acceptance/test_r21_item_control.py), [cost](tests/acceptance/test_r16_cancellation.py)
- ✅ Swap two items between players: the same effect exchanges them atomically. Decoy uses it through `swap_source_item`. The effect does not accept shop items. [R21.1](#r211-item-control-changes), [R21.3](#r213-base-game-v2-interaction-pack)
- ⚠️ Steal an item: there is no separate steal effect. A triggered ability can give `transfer_item` a chosen item and its own controller as the destination, but no registered card or acceptance test does so. An item activation binds only one target, so it cannot use `transfer_item`. The [roadmap](ROADMAP.md#r26--next-base-game-v2-increments) plans the controller destination. [Registry](foursouls/engine/effect_registry.py), [selectors](foursouls/engine/target_resolver.py)
- ⚠️ Loot: Chaos gives every hand to the next player clockwise, and Incubus swaps one card between two hands. No effect gives a single chosen loot card or steals one. [Hand operations](foursouls/engine/hand_operations.py), [acceptance](tests/acceptance/test_r21_interaction_pack.py)
- ❌ ¢: no effect moves ¢ between players. `gain_cents` and `lose_cents` each change the total of one player. [Definitions](foursouls/model/abilities.py)
  [Medium each] — for a single loot card and for ¢, give: move the card or the amount from the giver to the receiver and record the give. Steal: same, but the controller chooses the loot card.

---

## Heal

**"An object can be healed a specified amount or to full HP. Cannot heal past max HP. Cannot heal while death is on the stack unless death is also prevented/canceled."**
- ❌ No `HealEffect` exists as a standalone effect class. Healing currently happens only in two places: the end-of-turn full-heal sweep in `on_end_turn()` and implicit HP restoration when death is prevented (`on_would_die` for monsters). Neither is a reusable effect that arbitrary card abilities can invoke.
  [Easy] — add `HealEffect(target_id, amount)` for player healing and `HealMonsterEffect(slot_index, amount)` for monsters; both clamp to `max_hp` and include a `validate()` guard that checks death is not currently on the stack for the target.

**"Heal a specified amount: remove that much damage from the object."**
- ⚠️ `PlayerState` models HP as current `hp` (not as "damage marked separately"), so healing is just `player.hp = min(player.max_hp, player.hp + amount)`. Semantically identical to the rules, just a different internal representation.

**"Cannot heal while death is on the stack."**
- ❌ No guard. Nothing prevents healing a dead player before their death resolves. [Easy] — in `HealEffect.validate()`, check that no `PlayerDeathEffect` (or equivalent) targeting this player is on the stack.

---

## If You Do

**"'If you do' means the first part must have taken effect for the second part to happen."**
- ❌ No `ConditionalEffect` class. Multi-part effects in `apply()` execute their parts unconditionally in sequence, equivalent to "then" semantics rather than "and" (dependent) semantics. For example, a card that says "Destroy this. If you do, gain 25¢" cannot be expressed correctly — the gain would happen even if the item could not be destroyed (e.g. it was eternal).
  [Medium] — add `ConditionalEffect(condition: Effect, consequent: Effect)` that calls `condition.apply()`, checks a success flag, and only calls `consequent.apply()` if the condition succeeded. Requires effects to signal success/failure (currently `validate()` is the only failure path, and `apply()` has no return value).

---

## Levels

**"Objects use level counters (named counters) to determine which abilities they have."**
- ❌ No level system. No `levels` tag on any card def, no `LevelUp`/`LevelDown` effect, and no ability-selection logic that reads the level counter count to determine which abilities are active. No card in the current set uses levels.
  [Hard] — requires: named counters (partially there), a `level_thresholds: list[tuple[int, AbilityDef]]` field on card defs, and a stat/ability query path that finds the highest threshold not exceeding the current level counter count.

---

## Loot (action)

**"To loot, move the specified number of loot cards from the top of the loot deck to your hand."**
- ✅ `DrawLoot1Effect` draws exactly 1 card. `AllPlayersDrawLootEffect` draws N cards for each player. Both call `loot_deck.draw(n)` and extend the player's hand.
- ✅ `DrawLoot1Effect.validate()` returns `False` if the deck is empty (correct — no loot to draw). `AllPlayersDrawLootEffect` clamps to `min(count, len(deck))` per player rather than fizzling, which is probably fine.
- ❌ No general `LootNEffect(player_id, n)` for arbitrary N used by card abilities. [Trivial] — `DrawLoot1Effect` is effectively `LootNEffect(n=1)`; parameterise it.

---

## Lose (¢)

**"To lose ¢, move that many from your pool to the game's pool. If you don't have enough, lose as many as possible."**
- ✅ The death penalty and `LoseCentsEffect` (abilities) both take at most the cents the player has.

---

## Note

**"When instructed to note something, keep track of it. Notes are tied to the object that caused them. Cleared when that object is destroyed or discarded."**
- ❌ No note system anywhere in the engine. No `noted_values` field on `ItemInPlay`, `PlayerState`, or any other model object. No card in the current set uses notes.
  [Medium] — add `noted_values: dict[str, list[int]]` (keyed by source `InstanceId`) to `GameState` or a dedicated `NoteRegistry`; add `NoteValueEffect`, `ClearNotesEffect`; wire clearing into item-leave-play path.

---

## Pay

**"To pay ¢: move from your pool to specified pool. Can't pay what you don't have."**
- ✅ A purchase offers only what the player can pay at the moment of the choice. [Purchase](foursouls/rulesets/common/shop.py)
- ❌ No general `PayCentsEffect(player_id, amount, destination_pool)` for arbitrary card costs. Each cost-paying site is hardcoded. [Easy] — add a reusable effect.

**"To pay HP: you lose that much HP. Can't pay if not enough HP."**
- ❌ Not implemented. No card in the current set uses it, but it is a real rules mechanic (e.g. "pay 1♥: gain 3¢"). No legality check for HP cost, no `PayHPEffect`. [Easy] — add `PayHPEffect(player_id, amount)` with `validate()` checking `player.hp > amount` (strictly greater, since paying to 0 would kill the player).

---

## Play (loot action)

**"To play means to move a loot card from one zone to the stack. The player who played it controls it."**
- ✅ `on_play_loot()` removes the card from `player.hand`, wraps its `Effect` in `PlayLootEffect`, pushes it to the stack with `controller_id` set. Controller identity is stored on the `StackItem`.

**"By default, plays loot from hand. Abilities can allow playing from another zone."**
- ✅ Default: from hand. ❌ From other zones: no path exists (see Loot Cards section).

---

## Prevent

**"Prevent damage: remove that damage from the stack."**
- ⚠️ Damage is not a stack item (see Damage section), so there is nothing on the stack to remove. The current `prevent_damage` shield on `PlayerState` / `MonsterInPlay` is consumed at HP-deduction time inside `apply()`, not at a stack-removal step. The functional outcome is the same for the current card set, but it cannot intercept damage between its being "declared" and its being "marked" since that window doesn't exist.
  Once damage-on-stack lands (Sprint 14+), `PreventDamageEffect` would need to target the specific `DamageStackItem` and remove it. The current `PreventDamageEffect` class adds a numeric shield — it would need to become an actual stack-removal effect.

**"Prevent death: remove that death from the stack, heal to at least 1 HP."**
- ❌ No player death-prevention effect exists. The `on_would_die` callback on monsters is the only death-interception mechanism, and it operates as a synchronous callback rather than a stack-level removal. Players have no equivalent. A card like "prevent the next death" cannot currently be expressed.
  [Medium] — requires death to be a first-class stack item (a `PlayerDeathStackItem`); a `PreventDeathEffect` would target and remove it, then heal to 1 HP.

---

## Recharge

**"To recharge an object, change it to a charged state (turned upright)."**
- ✅ `ItemInPlay.untap()` sets `is_tapped = False`. Used at start-of-turn (`enter_start_phase()`), end-of-turn for `recharge_on="end_of_turn"` items (`on_end_turn()`), and by the death-penalty deactivation step (see bug below).

**Recharge as a standalone effect (e.g. Battery loot cards: "Recharge an item").**
- ❌ No `RechargeItemEffect`. Battery cards are listed in the deck ratio but their effect is not implemented. [Easy] — add `RechargeItemEffect(player_id, instance_id)` that calls `item.untap()`.

---

## Reroll

**"To reroll a dice roll: roll that dice again. Modifies the existing roll, not a second roll."**
- ❌ Dice rolls are not first-class stack items; there is no roll object to reroll. Dice Shard cards exist in the loot ratio but their effect is absent. [Hard] — Sprint 14 prerequisite.

**"To reroll an item: destroy it; if destroyed, the controlling player gains +1 treasure. If a shop item, the shop gains the treasure instead."**
- ❌ No `RerollItemEffect`. No card in the current set uses this, but it is a rules-defined action. [Easy] — destroy the item (remove from items list, add to treasure discard), then call `GainTreasureEffect(1)` for the player; if the item was a shop item, draw from the treasure deck into the shop slot.

---

## Voting

**"Ability specifies participants. Each votes in turn order (or from ability controller). Votes are final once cast."**
- ❌ No voting mechanism anywhere in the engine. No multi-player simultaneous-choice infrastructure; no `VoteEffect`, no vote-result aggregation. No card in the current set uses voting.
  [Hard] — requires a synchronous multi-step interaction: enumerate voters, collect one choice per voter in turn order (requires a prompt/response loop for each), aggregate results, apply the outcome. This is architecturally similar to multi-target selection and would need the same request/response pattern as a player-choice discard.

---

## Turn Structure — Start Phase

**"Recharge Step: active player recharges objects they control. Game-controlled objects (except shop items) also recharge."**
- ✅ `enter_start_phase()` untaps the active player's character and all their `recharge_on="start_of_turn"` items.
- ⚠️ "Game-controlled objects (except shop items) recharge": no recharge step for monster-slot objects. Monsters have no tapped state, so this is largely N/A. If any future game-controlled object with a tapped state is added, it would need to be recharged here.

**"Start-of-turn triggered abilities trigger, then priority passes."**
- ⚠️ `fire_on_start_of_turn()` calls `TreasureDef.on_start_of_turn` callbacks directly and synchronously — they do not go onto the stack and no priority window exists for other players to respond. [Complex] — depends on the trigger-queue system described in the Triggered Abilities section.

**"Loot Step: active player loots 1. Priority passes, then action phase begins."**
- ✅ `DrawLoot1Effect` is pushed to the stack in `enter_start_phase()`. It resolves when all players pass priority. `on_all_passed_empty_stack()` then advances to ACTION phase. The loot-step priority window is therefore correctly gated — all players can respond before the draw resolves and before ACTION begins.

---

## Turn Structure — Action Phase

**"Active player gets one loot play. May declare one attack, one purchase, or end turn while stack is empty."**
- ✅ `TurnFlags.loot_plays_used` and `loot_plays_allowed` track the quota. `attack_used` and `purchase_used` flags gate attack and purchase. `legality.py` enforces all three against the current stack and phase state.

**"Active player may also activate activated abilities or play a loot card at any time they have priority."**
- ✅ `ActivateCharacterAbility` and `PlayLoot` are legal whenever the priority holder has priority, regardless of stack state. `ActivateItem` is legal at any time during ACTION.
- ❌ **Bug**: `ActivateItem` commands are generated only for the active player's items (see Activated Abilities section). Non-active players cannot legally activate their own items even when they have priority.

**"Priority passes after any action declaration or activation."**
- ✅ Every command handler in the game loop resets priority to the active player after execution, which re-initiates the full priority rotation. Correct.

**"Both attack and purchase may be made in the same turn."**
- ✅ The flags are independent — `attack_used` does not block `purchase_used` and vice versa. Confirmed.

---

## Turn Structure — End Phase

**"End-of-turn triggered abilities trigger, then priority passes."**
- ❌ No end-of-turn triggered ability pass for items. The `recharge_on="end_of_turn"` items are recharged in `on_end_turn()`, but that is a recharge step, not a triggered-ability step. Any item with an "at end of turn, do X" ability would need to be handled as a triggered ability via the trigger-queue system (not yet built).

**"Active player discards to max hand size (10 by default)."**
- ✅ The player chooses each card over the limit. [End-of-turn discard](#r234-end-of-turn-discard)

**"Turn ends. All objects with an HP stat heal to full, including dead players."**
- ✅ `on_end_turn()` iterates all players and monsters: `player.hp = player.max_hp`, `monster.current_hp = monster.base_hp`. Correct.
- ✅ `prevent_damage` cleared for all players and monsters.
- ✅ Monster per-turn trigger state (`evade_bonus`, `attack_bonus`, `prevent_death_used`) reset.

**"Abilities and effects that last till end of turn end."**
- ⚠️ The monster per-turn fields above are cleared. There is no general continuous-effect expiry system; any other "till end of turn" effect would need to be manually tracked (see Continuous Effects section).

**"An effect that ends the turn does not remove anything from the stack."**
- ⚠️ Currently, the only way to reach the end phase is via `EndTurn` command, which `legality.py` gates behind `stack.empty()`. An ability-triggered end-of-turn would bypass this gate — when the active player dies, `resolve_player_death()` force-pops the entire stack (`while not game.stack.empty(): item = game.stack.pop()`). This *removes* items from the stack rather than leaving them, which violates the rule. [Medium] — ability-triggered end-of-turn should transition to END phase while leaving stack contents intact; the stack should drain naturally through the normal priority/resolution loop.

---

## Round

**"A round lasts from the start of a player's turn to the start of their next one."**
- ❌ No explicit round counter or round-boundary event. `turn_number` increments on every player's turn, but no "round number" is tracked. No "start/end of round" hooks exist.
- ❌ Per-player round tracking ("from your last turn to your next") is absent. Abilities that say "once per round" cannot be expressed.
  [Easy] — add `round_number: int` to `GameState`; increment when the starting player's turn begins; emit `RoundStarted` event.

**"Extra turns / skipped turns do not affect round length."**
- ❌ Not enforced (no extra-turn or skip-turn mechanics exist yet). [N/A until those features are built.]

---

## Attacking

**"Declare attack during ACTION phase, stack empty."**
- ✅ `legality.py` gates `AttackMonster` behind `phase == ACTION`, `stack.empty()`, `not attack_used`, `combat is None`. Correct.

**"Priority passes before target is chosen."**
- ✅ `enter_combat()` is called after `AttackMonster` is processed; `AttackMonster` command triggers priority passing in the game loop before `enter_combat()` sets up the `CombatState`. Correct.

**"Can attack a monster in a slot or the top card of the monster deck."**
- ❌ Attacking the top of the monster deck is not implemented. `legality.py` only generates `AttackMonster(slot_index=idx)` commands for occupied slots. [Hard] — requires covered-in-slot support; see Game Zones section.

**"Force-attack effects: certain abilities force the player to attack a specific target."**
- ❌ No force-attack infrastructure. No field on `TurnFlags` or `GameState` stores a forced-attack target. [Medium] — add an optional `forced_attack_slot: Optional[int]` to `TurnFlags`; in `legality.py`, if set, emit only `AttackMonster(forced_attack_slot)`.

**"Triggered abilities that interact with attack declarations."**
- ❌ No pre-declaration or post-declaration triggered ability hooks. Declaring an attack does not fire any triggers (the only thing that happens is priority passing, then `enter_combat()`). [Complex] — depends on trigger-queue system.

**"Once attack has started, repeatedly roll D6. Roll ≥ evasion → hit; roll < evasion → miss."**
- ✅ `resolve_roll()` calls `game.rng.roll_d6()`, compares to `monster.evade + monster.evade_bonus`, applies hit or miss path. Correct.

**"Hit: deal combat damage equal to attacker's attack. Miss: monster deals combat damage equal to its attack."**
- ⚠️ Hit damage is applied directly inside `resolve_roll()` via `monster.take_damage(damage)` — not as a stack item. Players cannot respond before hit damage is marked.
- ✅ Miss damage is pushed to the stack as `CombatMissDamageEffect` — players can respond (Soul Heart, etc.) before it resolves. This asymmetry between hit and miss is a rules deviation; both should be stack items.

**"When attack ends (death or cancel), unresolved attack rolls and combat damage are removed from stack."**
- ✅ `CombatMissDamageEffect.validate()` checks `combat.is_active`; setting `game.combat.is_active = False` causes any pending miss damage to fizzle. Correct for miss damage.
- ❌ Attack rolls are not stack items; nothing to fizzle for them.

**"Non-attacking players can be instructed to make attack rolls by an ability."**
- ❌ Not implemented. No command or effect for "player X makes an attack roll outside of their attack declaration." [Medium] — add a `ForceAttackRollEffect(player_id, defender_slot)` that uses the specified player's attack stat but does not end the attack if they die.

**"Simultaneous lethal damage: monster dies first, then player."**
- ⚠️ In the current model, a hit that kills the monster resolves immediately in `resolve_roll()` and ends combat. Miss damage (which could kill the player) is on the stack and resolves afterward. The ordering is implicitly correct for this specific case. However, it is not explicitly modelled as a rule — if both could die from the same stack resolution simultaneously, the ordering is not enforced.

---

## Purchasing

Followed since the [purchase declaration](#r234-purchase-declaration): the declaration with its responses, and the choice between a shop item and the top of the treasure deck. No registered card triggers on a declared purchase, so abilities cannot listen to it yet.

---

## Refilling Slots

**"Each slot must always have at least one card in it. Refill with top card of its deck whenever a slot is empty."**
- ✅ `_do_resolve_monster_death()` immediately draws from `monster_deck` and calls `place_monster_card()` on the cleared slot.
- ✅ Buying a shop item refills its slot from `treasure_deck`.
- ⚠️ "Refill happens the next time any player would gain priority": the refill in `_do_resolve_monster_death()` is synchronous and immediate, not deferred to the next priority window. For the current card set this doesn't matter, but technically another triggered ability firing before the refill (step 4 in the rules death sequence) could observe an empty slot. [Medium] — defer refill to a post-death-resolution step rather than doing it inside `_do_resolve_monster_death()`.

**"When refilling a monster slot, keep resolving events until a monster ends up in the slot."**
- ⚠️ `place_monster_card()` handles events by wrapping them in `EventCardEffect` and pushing to the stack. When the `EventCardEffect` resolves, it clears the slot and discards the event — but it does NOT then draw another card to refill. The slot would be empty after the event resolves, and no automatic re-refill is triggered. A chain of consecutive events would leave the slot empty after the first one resolves.
  [Medium] — after `EventCardEffect.apply()` clears the slot, it should call refill logic (or signal the game loop to refill) rather than leaving the slot empty.

**"Active player refills slots even if dead."**
- ✅ `_do_resolve_monster_death()` always uses `game.state.active_player_id` as the reward recipient and does not check if they are alive. Slot is refilled regardless.

---

## Death — General

**"If HP reaches 0 (or HP stat is not a number), death is put on the stack at the next priority window."**
- ⚠️ Death is not a first-class stack item. Instead, death-check functions (`check_combat_defender_death`, `check_combat_attacker_death`, `check_all_monster_deaths_out_of_combat`) are called at specific points in the code rather than at a universal "next priority window" listener. A damage path that bypasses these checks would leave a 0-HP object in play without dying.
  [Hard] — proper implementation requires a universal HP-reaches-0 observer that queues deaths as stack items at the next priority window.

**"Eternal objects can't die."**
- ✅ `ItemInPlay.eternal = True` causes items to be skipped by the death-penalty destroy step. Eternal objects are also excluded from targeted destroy effects.
- ⚠️ "Game will not attempt to put death on the stack for Eternal objects at 0 HP": not explicitly checked, since items don't have HP stats in the current model anyway. If Eternal items ever gain HP stats (via Familiar keyword), this guard would need to be added. [Easy when relevant] — check `eternal` flag in the HP-reaches-0 observer before queuing death.

---

## Monster Death

**Rules sequence: (1) move to temp zone, (2) pre-reward death triggers, (3) grant rewards, (4) post-reward death triggers, (5) soul gained or discard, (6) refill slot.**
- ❌ **Order is wrong.** `_do_resolve_monster_death()` executes: discard card → clear slot → **refill slot** (step 6) → grant rewards (step 3). Refill happens before rewards, which contradicts the rules. An event from the refill could therefore resolve before the attacker has received their coins/loot/soul from the kill.
  [Easy] — reorder: grant rewards and soul first, then refill.

**"Pre-reward and post-reward triggered abilities trigger here."**
- ⚠️ `on_death` callback fires inside `_do_resolve_monster_death()` synchronously (it is actually called at the end of the function, after rewards and refill). It is not pushed onto the stack and no priority window is given. [Complex] — depends on the trigger-queue system.

**"Grant rewards: coins, loot, treasure, soul."**
- ✅ Coins, loot cards, and treasure cards are awarded in `_do_resolve_monster_death()`. Soul is appended to `player.souls` if `has_soul`. Win condition is checked after soul grant.

**"If monster can't be put in discard, put back in its slot."**
- ❌ No "can't be discarded" flag on monsters. No handling for this edge case. [Easy] — add `cannot_discard: bool` to `MonsterDef`; check it in `_do_resolve_monster_death()` before routing to discard.

---

## Player Death

**"Active player dies: stop declarations, cancel attacks, move to death steps."**
- ✅ `resolve_player_death()` clears `game.combat = None` (cancels the active attack). The turn continues; the player must issue `EndTurn` explicitly after paying the penalty.

**Death Penalty: (1) destroy non-eternal item, (2) discard loot, (3) lose 1¢, (4) deactivate ↷ items.**
- ⚠️ **Step 1 — Item choice**: the code always destroys `destroyable[0]` (the first non-eternal item in the list). Per the rules, the player *chooses* which non-eternal item to destroy. [Easy] — expose the choice as a player prompt; emit an `ChooseDeathPenaltyItem` command type or similar.
- ⚠️ **Step 2 — Loot choice**: the code always discards `hand.pop(0)` (the first card in the hand list). Per the rules, the player chooses. [Easy] — same fix.
- ✅ **Step 3 — Lose 1¢**: `player.cents = max(0, player.cents - 1)`. Correct; floored at 0.
- ❌ **Step 4 — Deactivate ↷ items — confirmed bug**: `resolve_player_death()` contains:
  ```python
  if player.character is not None and player.character.is_tapped:
      player.character.untap()
  ```
  This **untaps** (recharges) the character if it is already tapped. The rules require **deactivating** (tapping sideways) all ↷ items. The code should call `item.tap()` on all items with a ↷ ability, not `untap()`. Additionally it only processes the character and ignores all other ↷ items in `player.items`.
  [Easy] — replace with: `for item in [player.character] + player.items: if item has ↷ ability: item.tap()`.

**"Non-active player stops after the penalty step."**
- ✅ `resolve_player_death()` is currently only invoked from the combat path where the attacker (always the active player) dies. Non-active player death is not yet triggered by any code path, so this distinction is not tested in practice.

**"Cleanup Step: stack must fully resolve before END phase."**
- ❌ `resolve_player_death()` force-pops the entire stack with `while not game.stack.empty(): item = game.stack.pop()`. This discards stack items without resolving them, rather than allowing them to resolve naturally before the END phase begins. [Medium] — the cleanup step should let the normal priority/resolution loop drain the stack; the transition to END phase should be gated on the stack being empty and all players having passed.

**"A player can only die once per turn."**
- ⚠️ `TurnFlags.died_this_turn` is set to `True` in `resolve_player_death()`. However, `legality.py` does not check `died_this_turn` before generating `RollCombat` commands, and the death-check functions do not check it before queuing another death. A second death in the same turn could theoretically be processed. [Easy] — check `died_this_turn` in death-check paths and skip if already True for this turn.

**"Dead players cannot make attack rolls."**
- ✅ After `resolve_player_death()`, `game.combat` is set to `None`, so no further `RollCombat` commands are legal (combat is over). In the specific case of non-attacking-player attack rolls (not yet implemented), a dead-player guard would be needed.

### R16.3–7 cancellation and item activation

No! is registered as a Base Game V2 treasure. The R16 acceptance profile acquires it from a normal shop slot and uses the public priority and activation commands. The default diagnostic deck does not include No!. Butter Bean! retains its ordinary loot allowance and discard behavior. [No!](https://foursouls.com/cards/b2-no/) · [Butter Bean!](https://foursouls.com/cards/b2-butter_bean/) · [Extended Rulebook](https://foursouls.com/rules/extended-rulebook/)

| Pending entry | No! | Butter Bean! |
|---|---|---|
| Item tap or paid activation | Yes | Yes |
| Loot play, including the virtual loot fixture | No | Yes |
| Character activation, triggered item or monster ability, monster event | No | No |
| Attack or non-attack die, combat damage, death, system or synthetic test entry | No | No |

YAML abilities on a treasure carry a unique card-local ID, an explicit cost list and an ability-specific target selector. ActivateItem carries the selected ID. Older tap-only definitions keep accepting the original command and capture the stable ID `tap` on the stack. The existing CostEngine checks affordability before listing a command and commits its cost once after public command validation and effect construction. Paid abilities can use cents or a specific named counter supply and do not use charge. The R21.6 follow-up extends the same activation path to compound tap, cents, named counter and selected item payments. Item payments bind exact controlled items before activation, reject duplicate assets and illegal destinations, and pass destroyed items to their original discard and transferred items to another seat. Destruction excludes Eternal items. Existing counters and charge follow transferred items. Paid assets stay paid when the stack entry is canceled. Item payments use owner-bound pre-stack choices, one item at a time, with a decline option before commitment. Destruction payments exclude items with an applicable registered replacement. Paying through a destruction replacement such as Bag Lunch requires a ruling and integration before the affected card is certified. Choosing which counter types to spend remains later work. Legal actions carry the ID, mode, cost and distinct stack target identity.

CancellationScope uses immutable StackMetadata for legal options, effect construction and revalidation. The referee admits only current legal commands, and the resolving effect asks Stack.cancel to remove the exact pending ID. CancelStackItemEffect handles typed physical-loot cleanup and emits one StackItemCancelled. The existing generic event adapter still retires the event in its monster slot and queues a refill. The conservation enumerator uses the same typed physical reference. Virtual loot carries a classification marker and has no production copy provider in this slice. A resolving parent is already off the stack. Current continuation children are system or die entries and are excluded from both scopes. Independent attack, death and child-removal paths continue to use their existing cleanup.

The stack ID identifies one execution, even across repeated activations of the same printed ability. Its context retains the source incarnation and controller after a source transfer or removal. Canceling suppresses the entire pending printed sequence and leaves committed costs spent. A response to an absent ID fizzles through the ordinary resolver.

The R16 acceptance suite covers the scope matrix, No! acquired and used from a shop, off-turn and counter-cancellation, stale IDs, both roll categories, source movement, payment rejection and commitment, and physical and virtual loot. The three-seed scripted panel repeats the command and event transcript through a noncombat roll, a paid response, two cancellation responses to one modifier, and one stale-target fizzle. Existing physical loot, multi-instruction, event refill, death and continuation regressions remain in the full suite.

## R17 early viewer and CLI slice

The trusted host binds a seat to Game.observe(viewer). The immutable snapshot distinguishes active seat, priority holder and acting seat. It supplies public cards and counters, covered cards, discard piles, deck sizes, public stack and dice, the viewer's hand, and the acting seat's exact typed commands. The currently offered actions carry decision choices for their owner. Other seats see the acting seat and no options. The legacy get_legal_actions method and raw event log remain referee and diagnostic interfaces. The CLI renderer, menu and all three CPU policies consume the same snapshot.

The event projection expressly permits the current public producers. Opponents' loot draws become identity-free events. Successful treasure rewards are public when they enter play. Decision results go to their decision owner, and raw debugging events stay out of player and policy observations. The local terminal clears its private presentation before handing off to a different seat. Inspection and back navigation traverse the snapshot and consume neither commands nor random values.

Menus organize offered commands by action category. Card groups compare the visible design, charge, Eternal status, counters and offered options. Expansion retains each physical copy and any bound target. Paid ability entries show the offered cost and current targets or parameters. Reward previews are distinct from the events that commit coins, draws and souls. Inspections show the registered card's existing text when available, implemented instructions and live state. Complete printed text, artwork and edition certification remain with the later content and client work.

The default presentation names stack entries, dice, monsters and targets from public card names, owners, kinds, copy numbers and 1-based board positions. A seeded demo scan under the combat and economy policies checks that the board, event log, menus and inspection omit registered card IDs, stack, roll and decision IDs, internal stack labels including CamelCase labels, 0-based slot indices and physical copy IDs. The `--debug` CLI flag adds those identifiers and the exact command keys to the same seat-bound observation, so it reveals no hidden cards. Stack labels and event payloads keep their recorded values, and presentation maps them.

During an attack the observation carries a combat preview projected by a read-only rules query. The preview shows the attacker, the monster and its board position, and the required roll. Once an attack die is pending it adds the die, a provisional hit or miss, the expected damage and its recipient. While the finalized hit or miss damage waits on the stack, the preview projects that entry's proposal as final. The preview is present only while `attack_roll_is_live` holds, so it disappears when the monster dies or the attack otherwise ends. The query evaluates `attack_roll_outcome` with the arena evasion delta and the next attack roll occurrence, and builds the damage proposal that resolution would stack. The board shows the expected damage before replacement and lists separately the public shields, damage cap and matching replacement abilities that could change it, such as a whole damage shield, Carrion Queen's prevention on a 4 or 5 or Horf's extra damage on a 2. Replacements are matched without resynchronizing monster registrations, and shields from cards that are not public are omitted. Observing leaves state, RNG, registrations and the log unchanged, so seeded traces are identical. Inspection lists a stack source once, even when it sourced several entries. A final row keeps the evasion recorded by the finalized roll. [Preview query](foursouls/rulesets/common/combat_preview.py) · [Acceptance](tests/acceptance/test_combat_preview.py)

Every combat hit, combat miss and ability damage commit fed by the replacement pipeline appends a `DamageOutcome` to the log without dispatch. The commit records the attempted amount, the committed amount and the prevented amount, which counts reductions by replacements, shields and caps. It also lists each use: whole damage shields consumed by the pipeline or the commit, prevention pool absorbed, the damage cap and matching replacement abilities with their source cards. The outcome precedes any `DamageDealt`, which is unchanged and still absent for fully prevented damage. The event is public. The event log names source and target from the recorded card references and positions, including after the target has left play, and debug adds the slot and physical copy ID. The damage from Cursed Chest's event and from Blank Rune records no source in its proposal, so the outcome takes the card from the stack origin. The outcome also records the source card's zone, so a monster's ability, such as The Bloat's, is named after the monster rather than its controller. The proposal and `DamageDealt` payloads are unchanged. A replacement increase, such as Horf's, is shown as added damage. The listed uses name only cards whose damage replacements are registered in play, all public today; the outcome does not apply the preview's public-source filter. Seeded demo traces change only by the added events; winners, command counts and final digests are unchanged. Mama Mega's damage goes through the same pipeline and records one outcome per recipient. [Outcome commit](foursouls/rulesets/common/effects.py) · [Acceptance](tests/acceptance/test_damage_outcome.py)

The early pass helper takes one public priority pass only when it is the sole offer and no decision is pending. It works at existing referee command boundaries and preserves every currently offered response in start, action, combat and end windows. Private look, reveal and reorder events and broader trigger and reward timing remain governed by their owning milestones. R17.6 CLI exit evidence is recorded below.

[Viewer DTO and projection](foursouls/engine/observation.py) · [Terminal menu](foursouls/cli/menus.py) · [Acceptance scenarios](tests/acceptance/test_viewer_cli.py)

### R23.4 shipped scheduling and boundary slice

Turn rotation can insert extra turns and skip a seat's next turn. The ruleset takes the next scheduled seat during end-of-turn cleanup. The declarative effect registry accepts `extra_turn` and `skip_turn` with a bound player target. The scheduling tests exercise both effects and the return to the ordinary seat rotation.

Additional unrestricted attacks now accumulate even when the player still has their ordinary attack. A player subject to both a live monster-slot obligation and a deck obligation can choose either target. Declaring the deck attack consumes the deck obligation and preserves the slot obligation. [Extended rulebook, attacking](https://foursouls.com/rules/extended-rulebook/#attacking)

Turn start listeners observe the recharged board and resolve above the draw. Turn ending listeners resolve for the outgoing seat before cleanup and rotation. The `force_end_turn` effect enters END and invalidates active combat while unrelated stack entries can still resolve. Public tests cover these boundaries and an end listener that schedules an extra turn for the outgoing seat.

[PR #30](https://github.com/alepiaz/FourSouls/pull/30) later added the start and end priority windows and the attack declaration before target selection. The [purchase declaration](#r234-purchase-declaration) and the [end-of-turn discard](#r234-end-of-turn-discard) followed. Still open are the mandatory unrestricted extra attack that Conquest, Envy and Portal need, and the ruling on which grant or obligation one declaration consumes. The [roadmap](ROADMAP.md#open-follow-ups) tracks them. Invalid combat rolls and miss damage currently fizzle during resolution. Reward-stage integration belongs to R24.

### R23.4 purchase declaration

A purchase follows the [rulebook](https://foursouls.com/rules/extended-rulebook/), "Purchasing". Before, one command chose and paid for a shop item, nobody could respond, and the top card of the treasure deck was not for sale.

1. **Declare.** The active player declares a purchase in the action phase, with an empty stack and no attack in progress. The player may still be short of cents. The offer then says how many are missing for the cheapest choice.
2. **Respond.** Priority passes to every player. The active player can respond too, for example with loot that gives cents.
3. **Choose.** The choice is mandatory: `BuyShop(slot)` or `BuyTreasureDeck`. Only what the player can pay now is offered. Only the active player chooses, and nobody can respond.
4. **Pay.** The player pays 10¢, less any discount for shop items. The card becomes an item, and an empty shop slot is refilled.

| Case | Result |
|---|---|
| Not enough cents at the declaration | The declaration is offered with a warning. Cents gained in response count for the choice. |
| Not enough cents after the responses | What the player cannot pay is not offered. If nothing can be paid, the purchase ends without a choice. |
| A purchase that buys nothing | It still uses up the purchase of the turn. |
| The buyer dies in response | The purchase stops and the turn ends. |
| Steamy Sale! | Shop items cost 5¢ less. The top card still costs 10¢, so with 5¢ to 9¢ only the shop is offered. |
| Empty treasure deck | The discard is shuffled into a new deck. If both are empty, only the shop is offered. |
| Nothing at all to buy | No declaration is offered. If the last treasure leaves in response, the purchase ends. |

**Maintainer rulings, 25 and 26 December 2026.** A player may declare a purchase without the cents, as in the rulebook, and gets a warning. This replaces the ruling of 25 December, which asked for the cents of the cheapest choice first. A player cannot choose a card without the cents for it. The rulebook checks the cost only after the choice, and lets the purchase fail there. A purchase that fails uses up the purchase of the turn. The rulebook does not say this for a purchase. It does for attacks: after a cancelled attack, another one needs an additional attack.

**Hidden card.** No offer, event or view names the top card before it is paid. After that it is an item in play, and everyone sees it.

**Bots.** The economy and scoring bots declare only when they can already pay the cheapest choice. The scoring bot then takes the cheapest choice. At equal cost it draws between the shop items and the deck.

**Compatibility.**

- Saved games from older code are refused, as after [any change of the code](#r17-and-r186-save-and-resume). A game saved during a purchase continues.
- A scenario that buys, recorded before this change, no longer replays: its `BUY_SHOP` command is not legal without a declaration. A scenario without purchases replays its commands and events. Its last check can still fail if it stops where a purchase can be declared, whatever the player's cents: the final digest lists the legal commands, and `DECLARE_PURCHASE` is now one of them. [demo-v1.json](tests/unit/fixtures/demo-v1.json) is unchanged.
- `ShopBought` also reports a purchase from the deck, with `slot_index` empty. `PurchaseDeclared` and `PurchaseFailed` are new public events.

[Public acceptance](tests/acceptance/test_purchase_declaration.py)

### R23.4 end-of-turn discard

The active player chooses which loot cards to give up at the end of the turn, as in the [rulebook](https://foursouls.com/rules/extended-rulebook/), "The End Phase". Before, the engine kept the oldest cards of the hand and discarded the others.

1. The turn ends, end-of-turn abilities resolve, and priority passes to every player.
2. If the active player has more loot cards than the hand limit, they choose one to discard. The limit is 10, plus or minus what their items say.
3. The choice repeats until the hand is at the limit. It is mandatory, and it uses the same `ChooseTarget` command as the other choices.
4. Everyone heals, effects end, and the next turn starts.

| Case | Result |
|---|---|
| Loot played or gained in response to the end of the turn | The hand is counted after the responses. |
| The turn ends because the active player died | The death penalty is paid first, then the limit applies. |
| Another player is over the limit | Nothing happens until the end of that player's own turn. |

**No responses.** Nobody has priority after step 1 of the end phase (rulebook, "Priority"), so nobody can respond to these discards.

**Interpretation.** The rulebook does not say whether the cards are discarded together or one at a time. Here they go one at a time, in the order the player chooses.

**Hidden cards.** Only the active player sees the offered cards. Each discarded card is public, as before.

**Bots.** No policy changed. The scoring bot gives up its cheapest card. The other three take the first card offered, which is the oldest. Before, the engine made them lose the newest ones.

**Fixed panel.** 19 of the 20 games change, because a choice is now a command. All the games have the same winner and the same number of turns as before, and the panel has 212 more commands, one for each discarded card. A bot that gives up the same cards as the old engine plays all 20 games as before, command by command, apart from the added choices.

**Other references.** The second panel and the two batches of the scoring bot do not change: no hand goes over the limit there. The [batch of the combat bot](#r1813-and-r186-batch-runs) changes like the fixed panel.

**Compatibility.**

- Saved games from older code are refused, as after [any change of the code](#r17-and-r186-save-and-resume). A game saved during the choice continues.
- A scenario recorded before this change no longer replays if a hand went over the limit at the end of a turn. Other scenarios replay as before, and [demo-v1.json](tests/unit/fixtures/demo-v1.json) is unchanged.
- Events have the same types and fields. The new decision kind is `hand_limit`.

[Public acceptance](tests/acceptance/test_end_turn_discard.py)

### R24.2 combat hit response window

Resolving damaging loot, a declarative player damage instruction, or a damaging monster-event roll branch now places a separate ability damage entry. HP updates and replacements wait for that entry to resolve. Soul Heart can respond after Bomb resolves, and Cursed Psy Horf retains its triggering player and source identity through damage resolution. Cursed Chest discards after its roll branch queues damage. Its damage entry retains the event's origin, and the damage itself is attributed to the game under the rule for taking damage.

A positive combat hit now places a typed damage entry after the attack roll finalizes. The entry captures the combat, original defender incarnation, amount, and roll. A response that ends the combat or invalidates the defender causes the entry to fizzle. Replacement and HP commitment occur when the entry resolves. Combat roll events describe the proposed hit, while damage events describe the amount applied.

Player damage from ordinary effects and combat misses now shares the same cap, prevention, and HP commit logic. Monster damage reports the amount remaining after prevention. A Soul Heart response to a pending hit consumes the shield and produces no damage event when the entire hit is absorbed.

The reroll and demo acceptance scenarios assert unchanged HP during the hit response window. Positive miss damage also waits on the stack before proposing damage to the replacement pipeline. The Horf test checks that the roll reports one proposed damage and resolution commits two. Loot damage, declarative player damage, and monster-event branch damage use the same replacement operation. The Bomb response test checks source and target identity in the damage events and confirms that ending combat fizzles the pending miss without a miss damage proposal. Replacement ordering and staged death remain open.

The damage replacement pipeline reevaluates eligibility against the current proposed amount after each replacement. Each subscribed instance has one opportunity per damage event, and a proposal reduced to zero ends processing. When several replacements are eligible on a damage entry, the referee pauses resolution for the affected player to choose the next one. Damage to a monster in a monster slot uses the active player for that decision. Whole-instance shields participate in this ordering. Legacy caps, point shields, and replacements on other event families still use their existing paths.

R24.4 also orders competing replacements for coin gains, loot draws, destruction, and prevention grants that resolve as stack effects or printed instructions. Blank Rune resolves replacement choices for each recipient in turn order on the original stack entry. Turn-start draws, shop acquisitions, death-penalty coin loss, staged coin, loot, and treasure rewards, and monster-death prevention use the same ordering without creating an additional stack entry. The affected player chooses, the pipeline reevaluates eligibility, and the final amount commits once. A zero proposal stops the pipeline.


Base Game V2 Yum Heart grants a whole-instance shield for the current turn. In the Headless Horseman acceptance scenario, Maggy can respond to either the roll or the pending hit. The shield absorbs both points, emits no damage event, and leaves the next hit unprotected. Turn cleanup expires unused shields and preserves the existing end-of-turn recharge.

### R24.1 resource transactions

Loot plays, coin effects, and monster coin rewards use the shared gain operation. The referee evaluates `CoinsWouldBeGained` in the existing amount replacement pipeline, then changes the balance and reports `CoinsGained` with the committed amount. The public loot test verifies that the gain event appears once on resolution and reports the modified balance change.

Startup, Blank Rune, and monster reward draws use the bounded R20.1 draw provider and report cards after delivery. Treasure rewards and shop purchases share item acquisition and registration, including enter-play hooks. Shop payments and ability costs retain their existing payment paths.

Coin loss reports the actual amount removed, capped by the player's available balance. Draws and treasure acquisitions run amount proposals before removing any card from supply. Shop acquisition prevention consumes the purchase allowance and leaves the card and payment in place. Existing draw delivery events retain their viewer-specific visibility. Declarative destruction and player or monster prevention grants evaluate proposals before committing and publish a committed event when applied.

Legacy death cleanup still owns penalty item and hand selection. Destruction of a monster initiates the existing lethal transition. Staged death and rewards remain in R24.3. Affected-player replacement ordering remains in R24.4. The resource pipeline uses the existing replacement order and does not add independently staged damage.

### R24.3 respondable death entries

Lethal damage queues a typed death entry for each affected player or live monster incarnation. Monster deaths go above simultaneous player deaths. Canceling a death restores one HP, and ending combat removes its pending attack dice and combat damage while preserving unrelated entries. The committed penalty applies once per player per turn, including off-turn victims. The active player's cleanup waits for remaining entries and decisions before entering the end phase. A defeated monster moves into holding and reserves its slot while its death triggers resolve. Rewards commit once and emit MonsterRewardsGained. The monster remains held through that event's triggers, then moves to discard or the recipient's soul area before the slot is restored or refilled. The player death frame waits for PlayerDied triggers before the victim chooses a non-eternal item and a loot card through owner-bound commands. Singleton choices resolve directly. The penalty commits once, publishes DeathPenaltyPaid, and the active player enters the end phase after that event's triggers and pending work resolve.

R24.3 task 1.2 counts printed monster soul values from card definitions while keeping each soul as one physical card. The default threshold of four is checked after completed stack resolutions and after a held monster finishes its destination and slot refill. All seats meeting the threshold at that boundary produce a win event in seat order, and simultaneous winners end the game in a tie. Definitions without an explicit value contribute one per owned soul. Dynamic soul values, changes to the victory threshold, and alternate card-specific win conditions remain outside this task. [Extended rulebook, winning the game](https://foursouls.com/rules/extended-rulebook/#winning-the-game)


The player-penalty slice passed 842 tests with one skip locally on Python 3.12.14. The fixed panel completed 20 wins in 36,052 commands with conservation enabled and zero errors, caps or replay divergences. Compared with 8fb241e, every command-count increase was a penalty choice (704 total). Ordered traces changed for all seeds, while winners and final-state digests matched for every seed.

The closure pass ran 828 tests successfully with one existing skip on both supported Python versions. The current 20-seed panel matches the acquisition baseline for commands, winners and final-state digests. Committed coin-loss events change the event traces. The earlier acquisition pass ran 825 tests successfully with one existing skip. The fixed panel completed 20 games in 16,986 commands with no caps, errors or replay divergences. The control run before sharing treasure entry hooks matched the R23.4 command counts and winners. With the hooks enabled for rewards, 17 seeds changed command counts and five changed winners. The demo includes Dry Baby and Meat!, whose entry hooks affect combat stats.

## Historical manual CLI findings at c6c1cbb

[R17.2–3 shipped in PR #23](https://github.com/alepiaz/FourSouls/pull/23), [the R23.4 scheduling and boundary slice in PR #26](https://github.com/alepiaz/FourSouls/pull/26), and [R24.1 resource transactions closed in PR #28](https://github.com/alepiaz/FourSouls/pull/28). The findings below describe the state observed at `c6c1cbb`; later merged milestones supersede findings they have closed. The acceptance criteria are kept in the [roadmap at `d594306`](https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#manual-cli-follow-up-and-acceptance).

- **R23.4 setup and turns.** The CLI demo constructs its characters with the charged default in `ItemInPlay`. `setup_game` assigns charged starting items and enters START without deactivating the characters. `enter_start_phase` recharges the active character and only items marked for start of turn, then stacks `DrawLoot1Effect`. A single resolution path can advance into ACTION with no separate post-draw cycle. The end declaration can go straight to cleanup if no listeners match, and end-of-turn item recharge is a cleanup loop. The official sequence and test cases are in the [roadmap of that time](https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#manual-cli-follow-up-and-acceptance). [Setup](foursouls/rulesets/common/setup.py) · [Turn flow](foursouls/rulesets/common/turn.py)
- **R17.1 and R23.4/6 priority and combat.** `PriorityManager` rotates in seat order and clears its pass set on reset. Loot, item and character placement reset to the active seat even for an off-turn actor. Post-resolution resets mix active-seat and roll-specific behavior. The remaining reset sites and 2–4 player continuation cases still required the producer audit planned at that time. [R23.6](#r236-cross-window-timing) later added the public timing scenario for two to four seats. Empty-stack ACTION can offer RollCombat, EndTurn and an eligible purchase during face-up combat. When nothing is pending an all-pass ACTION cycle can return control to the active seat without advancing combat. [Priority](foursouls/engine/priority.py) · [Game loop](foursouls/engine/game_loop.py) · [Legality](foursouls/rulesets/common/legality.py)
- **R24.2–5 damage and Yum Heart.** `apply_combat_roll` intercepts and commits hits inline, and intercepts misses before creating their stack entry. R24.1 provides an observable prevention grant, while the Yum Heart definition still grants one point. The existing Sprint 11 monster acceptance uses same-seat activation and a one-point Bomb. A local Python 3.12 public-command probe used normal setup, Isaac and Maggy, and a controlled die face of 4 against Headless Horseman at 3 HP. Both starting characters and items were charged, EndTurn was offered during combat, and Maggy's activation put Yum Heart above the roll but reset priority to Isaac. After the ability and roll resolved, there was no pending hit-damage entry. Horseman HP was 3 at 1 ATK and 2 at 2 ATK. Conservation checks were enabled. The V2 expectation is 3 HP in both cases. [Combat](foursouls/rulesets/common/combat.py) · [Yum Heart definition](foursouls/data/treasures.yaml) · [Existing acceptance](tests/acceptance/test_sprint11_acceptance.py)
- **Historical R17.2–3/6, R25 and R26 presentation findings.** At `c6c1cbb`, the terminal still exposed internal ability and stack labels and raw identifiers. R17.6 has since verified exact offered menu actions, readable CLI navigation, command parity and private-view isolation. Pending combat previews and public effect outcomes remain with R25; edition title verification remains with R26. Optional passing remains a separate investigation. [Menus](foursouls/cli/menus.py) · [Renderer](foursouls/cli/render.py) · [Viewer acceptance](tests/acceptance/test_viewer_cli.py)
