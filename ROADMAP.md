# Delivery roadmap

## Playable baseline

Two or more seats can run a seeded CLI demo, draw/play loot, activate supported tap and paid item abilities, buy from the shop, attack face-up monsters or the deck, respond to pending dice and abilities, make owner-bound decisions, pass priority and win at four one-point soul cards. Printed sequences can suspend and resume; finalized rolls feed shared listeners and temporary identity-bound monster modifiers. Fair CPU policies choose from the same seat-specific commands as the CLI. The default pools are hand-built and mix editions. Full printed-card fidelity, death timing, later private-pile and timing windows, and large-batch research remain incomplete.

| Reference | Status on 28 November 2026 |
|---|---|
| Sprint 14.5, Sprint 13, Sprint 13.5 | Merged in that order via PRs #3, #4 and #5. Sprint 13.5 merged at `b39edc6`. R13.5 is also the historical Headless Horseman release within Sprint 13. |
| Sprint 14 completion | [PR #6](https://github.com/alepiaz/FourSouls/pull/6) merged at `main@c7e8ff7`. Its tree matches the audited Sprint 14 tip, `sprint-14-completion@0e668c1`. |
| Engineering review baseline | [PR #7](https://github.com/alepiaz/FourSouls/pull/7) merged at [`a8c9aa2`](https://github.com/alepiaz/FourSouls/commit/a8c9aa276af2fa78cc53ffbd84e86cf0ee38faf2). Compare to PR #6: five documentation files only, no engine/test changes. PR #7 reported 595 passed / 1 skipped; [main CI](https://github.com/alepiaz/FourSouls/actions/runs/46159250867) succeeded. This reconciliation is source-inspected, not a new local regression run. No open PR/issues at review baseline. |
| Audit and planning | [Batch 055](BASE_GAME_V2_AUDIT.md), `audit-base-game-v2@0b3bef1`. 287 grouped designs, 370 ability/setup/reward rows. [Capability and wiring map](EFFECT_INVENTORY.md) · [Execution traces and tested baselines](IMPL_STATUS.md). |

## Current main status and next delivery

R23.4/R17.1 setup, priority and combat progression landed in [PR #30](https://github.com/alepiaz/FourSouls/pull/30). R24.2–5 shipped through [PR #40](https://github.com/alepiaz/FourSouls/pull/40), including staged death, affected-player replacement ordering and integrated reward and prevention acceptance. The R23.6 public timing scenarios verify nested priority and continuation behavior across two, three and four seats. [Timing acceptance](#r236--verify-cross-window-timing)

R17.6 CLI exit criteria are recorded in the task list below. The delivered slice verifies terminal command parity, pass-only advancement, private-view isolation, and supported timing.

### Proposed Base Game V2 delivery destinations

The following is a preliminary routing proposal for 241 audit design IDs not yet assigned to a delivery destination in the proposal. Each ID appears once. Counts describe proposed workload and do not certify a card's edition, printing, implementation readiness, or completion. Confirm official card text, edition, dependencies, and acceptance criteria when selecting each package. These destinations do not change milestone order or mark any work complete.

| Destination | Proposed design IDs | Count |
|---|---|---:|
| R20 · Trinket | `b2-bloody_penny`, `b2-broken_ankh`, `b2-cains_eye`, `b2-counterfeit_penny`, `b2-curved_horn`, `b2-golden_horseshoe`, `b2-guppys_hairball`, `b2-lost_soul`, `b2-purple_heart`, `b2-swallowed_penny` | 10 |
| R21 · Interazione | `b2-chaos`, `b2-decoy`, `b2-incubus`, `b2-remote_detonator` | 4 |
| R22 · Maledizioni e anime bonus | `b2-curse_of_amnesia`, `b2-curse_of_greed`, `b2-curse_of_loss`, `b2-curse_of_pain`, `b2-curse_of_the_blind`, `b2-soul_of_gluttony`, `b2-soul_of_greed`, `b2-soul_of_guppy` | 8 |
| R25 · Effetti continui | `b2-stoney` | 1 |
| R26 · Combattimento, morte e ricompense | `b2-black_bony`, `b2-bobs_brain`, `b2-cambion_conception`, `b2-chaos_card`, `b2-chub`, `b2-conquest`, `b2-cursed_horf`, `b2-cursed_keeper_head`, `b2-cursed_moms_hand`, `b2-daddy_long_legs`, `b2-dank_globin`, `b2-dark_bum`, `b2-dark_chest`, `b2-dark_chest_2`, `b2-dark_one`, `b2-envy`, `b2-fanny_pack`, `b2-gluttony`, `b2-golden_razor_blade`, `b2-greed`, `b2-greedling`, `b2-greeds_gullet`, `b2-gurdy_jr`, `b2-hanger`, `b2-holy_dip`, `b2-holy_keeper_head`, `b2-holy_squirt`, `b2-ii_the_high_priestess`, `b2-keeper_head`, `b2-lust`, `b2-mega_troll_bomb`, `b2-moms_bra`, `b2-moms_eye`, `b2-moms_hand`, `b2-moms_razor`, `b2-mr_boom`, `b2-mulliboom`, `b2-mulligan`, `b2-pandoras_box`, `b2-pestilence`, `b2-pills_3`, `b2-portal`, `b2-pride`, `b2-psy_horf`, `b2-rag_man`, `b2-razor_blade`, `b2-satan`, `b2-scolex`, `b2-secret_room`, `b2-sloth`, `b2-suicide_king`, `b2-swarm_of_flies`, `b2-the_bloat`, `b2-the_habit`, `b2-the_haunt`, `b2-the_midas_touch`, `b2-troll_bombs`, `b2-war`, `b2-wrath`, `b2-x_wheel_of_fortune`, `b2-xiii_death`, `b2-xiv_temperance`, `b2-xvi_the_tower` | 63 |
| R26 · Copie e forme alternative | `b2-blank_card`, `b2-diplopia`, `b2-modeling_clay`, `b2-placebo` | 4 |
| R26 · Dadi e risposte | `b2-book_of_sin`, `b2-charged_baby`, `b2-chest`, `b2-chest_2`, `b2-crystal_ball`, `b2-cursed_fatty`, `b2-eye_of_greed`, `b2-glass_cannon`, `b2-gold_chest`, `b2-gold_chest_2`, `b2-holy_moms_eye`, `b2-i_the_magician`, `b2-iii_the_empress`, `b2-mini_mush`, `b2-moms_box`, `b2-mystery_sack`, `b2-pills`, `b2-pills_2`, `b2-portable_slot_machine`, `b2-sack_of_pennies`, `b2-sacred_heart`, `b2-spider_mod`, `b2-spoon_bender`, `b2-the_d10`, `b2-the_d100`, `b2-the_d4`, `b2-the_relic` | 27 |
| R26 · Passive, contatori e sostituzioni | `b2-belly_button`, `b2-blood_lust`, `b2-book_of_belial`, `b2-breakfast`, `b2-brimstone`, `b2-bum_bo`, `b2-champion_belt`, `b2-compost`, `b2-curse_of_the_tower`, `b2-dads_lost_coin`, `b2-dagaz`, `b2-delirium`, `b2-dinner`, `b2-dople`, `b2-empty_vessel`, `b2-evil_twin`, `b2-famine`, `b2-gemini`, `b2-guppys_collar`, `b2-guppys_paw`, `b2-hopper`, `b2-host_hat`, `b2-ipecac`, `b2-larry_jr`, `b2-lazarus_rags`, `b2-leaper`, `b2-mask_of_infamy`, `b2-mom`, `b2-moms_coin_purse`, `b2-moms_purse`, `b2-pin`, `b2-polydactyly`, `b2-rage_creep`, `b2-shadow`, `b2-steamy_sale`, `b2-synthoil`, `b2-tech_x`, `b2-the_bone`, `b2-the_chest`, `b2-the_dead_cat`, `b2-the_poop`, `b2-trinity_shield`, `b2-two_of_clubs`, `b2-v_the_hierophant` | 44 |
| R26 · Personaggi e preparazione | `b2-blue_baby`, `b2-eden`, `b2-judas`, `b2-lazarus`, `b2-lilith`, `b2-samson`, `b2-the_forgotten` | 7 |
| R26 · Pile e zone | `b2-cheese_grater`, `b2-devil_deal`, `b2-ehwaz`, `b2-flush`, `b2-peep`, `b2-potato_peeler`, `b2-sack_head`, `b2-theres_options`, `b2-xii_the_hanged_man` | 9 |
| R26 · Risorse e altre abilità | `b2-ambush`, `b2-battery_bum`, `b2-box`, `b2-bum_friend`, `b2-edens_blessing`, `b2-goat_head`, `b2-greed_event`, `b2-i_can_see_forever`, `b2-iv_the_emperor`, `b2-ix_the_hermit`, `b2-lil_battery`, `b2-mega_battery`, `b2-monster_manual`, `b2-monstros_tooth`, `b2-o_the_fool`, `b2-restock`, `b2-shiny_rock`, `b2-shop_upgrade`, `b2-smelter`, `b2-starter_deck`, `b2-the_battery`, `b2-the_blue_map`, `b2-the_compass`, `b2-the_d20`, `b2-the_map`, `b2-the_polaroid`, `b2-the_shovel`, `b2-vi_the_lovers`, `b2-vii_the_chariot`, `b2-viii_justice`, `b2-xi_strength`, `b2-xix_the_sun`, `b2-xl_floor`, `b2-xvii_the_stars`, `b2-xviii_the_moon`, `b2-xx_judgement`, `b2-xxi_the_world` | 37 |
| R26 · Trasferimenti e scelte tra giocatori | `b2-baby_haunt`, `b2-boomerang`, `b2-contract_from_below`, `b2-daddy_haunt`, `b2-dead_bird`, `b2-donation_machine`, `b2-finger`, `b2-forever_alone`, `b2-guppys_head`, `b2-jawbone`, `b2-moms_dead_hand`, `b2-moms_shovel`, `b2-pay_to_play`, `b2-ring_of_flies`, `b2-tarot_cloth`, `b2-the_lamb`, `b2-xv_the_devil` | 17 |
| R26 · Valori e ricompense fisse | `b2-cod_worm`, `b2-conjoined_fatty`, `b2-fat_bat`, `b2-fatty`, `b2-gurdy`, `b2-leech`, `b2-little_horn`, `b2-pooter`, `b2-squirt`, `b2-trite` | 10 |

The proposed audit key `b2-conjoined_fatty` needs edition reconciliation before implementation: the official card entry found during routing review is Summer of Isaac, not Base Game V2. Keep the route provisional until the audit mapping is resolved.

The official card page lists `b2-curse_of_the_tower` as a Passive Treasure card, not a curse, so it is routed with the passive treasures instead of R22.

### Historical main status snapshot

Source snapshot on 30 November 2026, [`main@c6c1cbb`](https://github.com/alepiaz/FourSouls/commit/c6c1cbb6b4b25037f5cedff97b576db105a1f815). The historical baseline below and the older engineering findings remain evidence of their recorded revisions, not assertions about current code.

| Milestone / slice | Status at snapshot |
|---|---|
| Sprints 0–14.5; V2 Demo Pack | Merged; historical completion and demo exit evidence retained below. |
| R16.1, R20.1 identity, R23.1, R23.2 contract, R16.2, R23.2 public integration | Merged and tested. Later pile/card integration and timing follow-ups remain open. |
| R15.1–5/8 | Merged [PR #17](https://github.com/alepiaz/FourSouls/pull/17) at `9954c47`; optional R15.6–7 not counted as mandatory. |
| Engineering quality checkpoint | Merged [PR #18](https://github.com/alepiaz/FourSouls/pull/18) at `79e5d21`; quality ratchets apply to future code. See [CODE_QUALITY.md](CODE_QUALITY.md). |
| R16.3–7 mandatory scope | Merged [PR #19](https://github.com/alepiaz/FourSouls/pull/19) at `51a75ff`; No!, Butter Bean restrictions and paid activation provider. Optional Battery Bum and The Bone remain gated. |
| R23.5 | Merged [PR #21](https://github.com/alepiaz/FourSouls/pull/21) at `d327fbc`; Cursed Gaper demo-wired, controlled-item subscriptions and beneficiary expiry implemented. Charged Baby remains gated by in-play item targeting/recharge; Later timing and damage integration remain open. |
| R20.1 movement and public/private pile operations | Merged [PR #24](https://github.com/alepiaz/FourSouls/pull/24) at `f0240b1`. |
| R23.3 | Merged [PR #25](https://github.com/alepiaz/FourSouls/pull/25) at `145f620` for existing producers. |
| R17.2–3 early slice | Merged [PR #23](https://github.com/alepiaz/FourSouls/pull/23) at `01f3d1a`. Follow-up acceptance below. |
| R23.4 scheduling and boundary slice | Merged [PR #26](https://github.com/alepiaz/FourSouls/pull/26) at `5286fcd`. Setup and combat/turn window corrections remain open. |
| R24.1 supported resource proposals and commits | Merged [PR #27](https://github.com/alepiaz/FourSouls/pull/27) and [PR #28](https://github.com/alepiaz/FourSouls/pull/28), closing at `c6c1cbb`. See [implementation evidence](IMPL_STATUS.md#r241-resource-transactions). |
| R27 | Planning merged [PR #20](https://github.com/alepiaz/FourSouls/pull/20) at `0ffebac`; no graphical implementation credit. |
| R17, R18–19, R20 remaining, R21–22, R23.4/6, R24.2–5, R25–26 | Remaining work; individual early providers and eligibility gates are described below. |

**Historical R23.5 baseline CI:** [Tests](https://github.com/alepiaz/FourSouls/actions/runs/46324477272) and [Engineering quality](https://github.com/alepiaz/FourSouls/actions/runs/46324477261) succeeded. Each Python 3.11/3.12 test job logged 782 passed / 1 skipped and a 20-seed demo panel with 20 wins, 25,154 commands, zero caps, errors or replay divergences. This was the mixed-edition demo profile at that revision, not full catalog certification or an estimate of performance. The historical audit's 287 designs / 370 rows / 340 physical entries remain the certification scope; no new strict certification count is inferred from these tests.

**R17.2–3 early viewer and CLI slice.** Implemented for the current demo. The referee projects an immutable seat-specific board, events, decisions and exact legal actions shared with fair policies. The terminal uses hierarchical selection, inspection and identity-safe grouping. The referee can take a single forced pass in proven windows. R17.1 and R17.6 are verified against the integrated R23/R24 timing providers. Use the follow-up order below for the confirmed P0 engine corrections. Wider R20 card integration can proceed where its providers are ready. R27 may consume the viewer contract but is not a prerequisite for CLI, engine or simulation work.

## Human-playability integration

| Existing owner | Additional scope | Priority |
|---|---|---|
| V2 Demo Pack follow-up / relevant card owner | Correct reproduced name, edition, stats, reward and ability mismatches in the supported demo. Compare exact printed definitions; fix confirmed correctness failures with normal-play regressions, without reopening the completed historical pack or claiming full catalog coverage. | P0 for confirmed correctness defects |
| R24.1/3/5 | Verify actual reward amount, recipient, once-only commitment, shortfall and soul/discard destination through public gameplay; publish committed reward events for CLI/GUI. Immediate known incorrect reward values remain P0 fixes, not deferred merely because R24 is open. | P1 |
| R17.1 | Context-aware referee-owned automatic passing only when pass is the sole legal command and no decision is pending; retain explicit pass when meaningful action exists. | P1 |
| R17.2 | Hierarchical CLI action menus: action category → card/ability → eligible target/parameter → exact offered command. Support back/inspect without mutating state or consuming RNG. | P1 |
| R17.3 | Board representation and edition-correct card inspection: active/acting seat, phase, HP/ATK/evasion, rewards, resources, souls, charge/counters, covered cards, stack/roll/decision state and meaningful available actions. Show actual committed rewards from permitted events, not inferred payouts. | P1 |
| R17.3 consuming R20.1 | Group equivalent visible cards (e.g. Penny ×3) only in presentation. Preserve underlying physical instance and incarnation identities, distinguish different abilities, editions, counters, charge, modifiers or eligibility, and expand to exact selectable instances. Never group hidden information by undisclosed identity. | P1 |
| R23.1–4 | Rules-defined selection, delegated ownership, trigger ordering, mandatory/optional response decisions and timing remain engine responsibilities; menu hierarchy is not a second rules engine. | P1 |
| R26 and R17.6 | Printed-card fidelity and normal-play regression certification at R26; CLI interaction, private-view noninterference and legal-command round-trip regressions at R17.6. | P2 for catalog certification; P1 for R17 exit |
| R27 | Graphical board, authentic permitted artwork and human-vs-AI interactions reuse the same viewer and action contracts. | P1 within R27 |

**Early CLI acceptance:** R17.6 closes this interaction for the delivered demo: a human can inspect their legal board, card text and stack, choose an action/card/ability/target through menus, back out without a command, and submit the same typed command exposed by the referee. Its acceptance covers own and off-turn responses, a pending die, an activated paid ability, delegated choice, stale targets and equivalent physical copies; it verifies menu leaves match the entitled seat's offered commands, private hand/deck information stays hidden, and inspection/back navigation adds no RNG or commands. Reward previews remain distinct from committed reward events, with reward logic owned by the engine. R26 remains the full fidelity gate.

### Manual CLI follow-up and acceptance

Source review at `c6c1cbb` confirms the defects below. A [local two-seat probe](IMPL_STATUS.md#manual-cli-findings-at-c6c1cbb) reproduced the priority reset, absent hit-damage window and incorrect 2-damage prevention. The public-command scenarios are acceptance criteria for the implementation PRs.

| Priority and owner | Finding and acceptance |
|---|---|
| **P0 · R23.4 setup and turn boundaries** | The demo constructs characters charged and setup does not deactivate them. Starting items already enter charged. Start recharge currently selects only items tagged for start of turn, and startup combines the start-trigger and loot-step flow. Test 2–4 seats with a non-first starting seat: characters start deactivated, starting items charged, and setup triggers resolve without priority. Recharge the active player's objects and game-controlled objects except shop items before start triggers. Complete the start response window, draw, complete the post-draw response window, then grant the action-phase loot play. Off-turn characters stay deactivated until recharged. Printed end-of-turn recharge is an additional trigger with its own response timing. Test voluntary end declaration and the end-trigger window even when no listeners match. [Setup](https://foursouls.com/rules/extended-rulebook/#setup) · [Turn structure](https://foursouls.com/rules/extended-rulebook/#turn-structure) |
| **P0 · R17.1 priority, R23.4 timing, R23.6 exit** | Off-turn loot, item and character handlers reset priority to the active seat after placement. Audit each producer, including R15 rolls, game-created damage, triggered entries, and resumed decisions. Test 2, 3 and 4 seats with a non-first active seat and an off-turn responder who acts after prior passes. Start rules windows at the active seat and player-created loot, ability and roll windows at the placing player. A new entry invalidates prior passes. Require consecutive passes in turn order to resolve one top entry, then reopen priority with fresh passes at the appropriate rules boundary. Cover nested responses, wraparound, cancellation, fizzle and owner-bound decisions. Check that stale or unauthorized commands leave state, passes and RNG intact. Audit remaining initialization and reset paths before assigning additional defects. [Priority and stack](https://foursouls.com/rules/extended-rulebook/#priority) |
| **P0 · R23.4 combat progression, R17.1 advancement** | Face-up combat can offer voluntary EndTurn and an explicit RollCombat in empty-stack ACTION. A full pass cycle can return to the same state. Once legitimate declaration, target and response windows close, the referee advances mandatory rolls and stops for each new response or decision. Test slot and deck attacks, first and subsequent rolls, cancellation, zero HP, and forced end with unrelated stack entries preserved. Suppress voluntary end and purchases while combat is active. No idle pass loop or forced decision. Integrate the next-roll boundary with pending damage and death in R24. [Attacking](https://foursouls.com/rules/extended-rulebook/#attacking) |
| **P0 · R24.2 damage, R24.3 death, R24.4 ordering, R24.5 exit** | Hits commit HP during roll resolution. Misses stack damage after prevention has already been evaluated. Give each positive hit or miss a separate typed, respondable damage entry with stable source, target incarnation, roll and combat provenance. Resolve prevention and replacement against that entry before committing damage once. R24.4 applies each eligible replacement once in affected-player order. R24.3 consumes lethal commitments through staged death and retires unresolved combat work when the attack ends. R24.5 covers hit/miss responses, ability damage via the shared operation, zero damage, full and partial prevention, competing replacements, canceled/stale targets, direct kill and HP costs, and once-only damage/death/reward events and destinations. Test that cancellation or a zero proposal leaves a next-damage shield available and that a fully prevented hit neither changes HP nor triggers damage-dealt or death listeners. [Damage](https://foursouls.com/rules/extended-rulebook/#damage) · [Replacement effects](https://foursouls.com/rules/extended-rulebook/#replacement-effects) |
| **P0 · R24.2/4/5 Yum Heart, R23.4 recharge** | YAML currently implements a one-point shield. Base Game V2 prevents the next entire damage instance that turn for a chosen player or monster. The retired V1 text prevents one damage and has different timing. Through setup and offered commands, use Isaac and Maggy (internal ID MAGDALENE), with Four Souls+ V2 Headless Horseman at 3 HP, evasion 3 and ATK 2. Isaac rolls 4. Maggy responds off-turn with Yum Heart targeting the Horseman's current incarnation. Assert tap cost, priority starting at Maggy, ability above roll, and then separately respondable hit damage. Repeat with activation directly above pending damage. Unshielded controls end the damage window at 2 HP for Isaac's ordinary 1 ATK and 1 HP for a 2 ATK fixture. In both protected cases the Horseman stays at 3 HP, the shield is consumed once, and its death replacement does not fire. Test the next hit, an unrelated target, unused turn expiry, stale target on activation resolution, and cover/reveal or slot replacement after the shield is granted. Retain the resolved shield on the same beneficiary for its stated duration if the source leaves play. Verify Maggy's recharge trigger on her own end phase. [V2 Yum Heart](https://foursouls.com/cards/b2-yum_heart/) · [Retired Yum Heart](https://foursouls.com/cards/b-yum_heart/) · [Four Souls+ V2 Headless Horseman](https://foursouls.com/cards/fsp2-headless_horseman/) |
| **P1 · R17.2 menus and ability choices** | Collapse single-option navigation after explicit selection of a card. Execute its sole exact offered action or continue to required target selection. Preserve distinct copies, modes, costs, targets, decline, back and inspect where meaningful. Replace internal tap labels with readable costs and effects from the shared action metadata and card definitions. Verify tap and paid options, single/multiple targets, stale commands and equivalence to direct commands. |
| **P1 · R17.3 presentation, R25 effective queries** | Project attacker, target, effective die, required result, provisional hit/miss and expected damage from authoritative combat queries. Refresh after reroll/add/set and live modifier changes. R25 owns derived stats, roll and eligibility queries. R23 duration and R24 damage providers own temporary effect lifetime and consumption. Show active public shields/modifiers and their expiry or consumption. Render attempted, prevented and committed damage distinctly using public source/target names, including after a target leaves play. Keep internal IDs and slot indices in debug presentation and apply the same viewer privacy boundary in debug. Test a preview that changes before resolution, a fully prevented hit, and a partial prevention with positive commitment. |
| **P1 · R17.3 names, R26 catalog** | Correct visible names for `LOOT_COIN` and `TWO_CENTS` to **A Penny!** and **2 Cents!**. Keep existing internal IDs and physical identities. Delivered: menus, hand-card targets, inspection, board groups, the stack panel and the event log show the corrected names ([R17.3 coin names](#sprint-17--priority-auto-advance)); R26 audits canonical titles, punctuation and edition mappings for all implemented definitions, including mixed-demo printings as a separate scope from Base Game V2 certification. These name checks are outside the verified R17.6 exit criteria. [A Penny!](https://foursouls.com/cards/b2-a_penny/) · [2 Cents!](https://foursouls.com/cards/b2-two_cents/) |
| **P2 · R17.1 optional passing** | Investigate opt-in, revocable response preferences after the priority audit. Default to explicit passing where responses exist. Any preference submits only the currently offered PassPriority for the entitled seat and preserves the offered action set. Re-evaluate at each new window and stop for mandatory choices. Test opt-out, off-turn responses, changed stack/roll state and exact command replay. Keep the existing sole-pass helper as the baseline for mandatory advancement. |
| **P2 · R17.1 table-talk priority for all-human tables** | Requested by the maintainer on 18 December 2026. When every seat is human, the priority holder skips the terminal round for each pass. After an action, the holder chooses one of two options. **Resolve** records PassPriority for each remaining seat in turn order until the top entry resolves. With an empty stack the same option reads **Close window / continue**, because a full pass then ends the window or phase instead of resolving an entry. **Give priority to** takes every seat that asked for it out loud. Priority goes to the first of them in turn order, and the seats before that seat record PassPriority. The list always shows every other seat, never only the seats with a legal response, so it reveals nothing about hidden hands. The skipped seats get no handoff and do not see the window, so the mode relies on the players' fair play. This is a deliberate presentation shortcut, not a rules change. It submits only the ordinary PassPriority command each skipped seat is offered, so commands, events and replay match explicit passing. Stop at a pending decision, wherever PassPriority is not offered, at a new stack entry and at game end. Keep it out of the engine rules and CPU policies. A table with any CPU or AI seat, the diagnostics panel and simulation runs keep explicit passing for each seat, and their seeded traces stay unchanged. Test 2–4 human seats with a non-first active seat, an off-turn request, two simultaneous requests, nested responses, the empty-stack label, a pending decision and one table with a CPU seat. |
| **P2 · R17.2 CLI undo for all-human tables** | Requested by the maintainer on 18 December 2026. Add **u undo** to the CLI controls next to back, inspect and quit, on all-human tables only. One undo takes back the last table action: the command a seat chose and the passes recorded after it, including table-talk and forced passes. Repeated undo goes further back. Rebuild the game from its setup profile and seed by replaying the remaining command prefix through the [scenario replay](foursouls/scenario.py), and check that the rebuilt state digest matches the one recorded at that point. Do not reverse state in place. Because the RNG is seeded, the rebuilt game repeats the same rolls and draws. Undo therefore stops before any command that rolled a die, drew or revealed a hidden card, or shuffled, so no seat can redo a choice knowing its outcome. Undone commands leave the game's trace. The final trace, replay and diagnostics hold only the commands that remain. After an undo, clear the private view and hand the terminal to the seat that was acting at that point. Tables with a CPU or AI seat, diagnostics and simulation have no undo. Test undo after an action, after a Resolve or Give priority batch, repeated undo, undo with nothing to undo, refusal at a roll, draw, reveal or shuffle, digest equality, conservation, and the same outcome when the same command is chosen again. |

**Delivery order.** Correct setup, priority and combat scheduling in R23.4/R17.1 first. Integrate R24.2 and the required R24.4 prevention/ordering slice before certifying the Yum Heart scenario. Finish lethal staging in R24.3 and close cross-window coverage in R23.6/R24.5. R25 base queries can proceed alongside engine corrections. Names, menus and ability labels can proceed in parallel using the shipped viewer. Combat and effect feedback consume R24/R25 projections as they land. R17.6 has verified the integrated CLI; optional passing remains a separate investigation. R26 catalog closure and R27 graphical integration consume the same rules and observations as CLI, AI and simulation.

**Regression gate.** Use real YAML fixtures through `setup_game()`, `Game.get_legal_actions()` and actor-bound `Game.step()`. Replay identical ordered commands, typed events and final state, and check physical card conservation at public boundaries including cancellation and lethal cleanup. R17.6 compares CLI selections with direct commands and tests private-view isolation. Use focused tests as needed during iteration. For a gameplay delivery candidate, verify full pytest on Python 3.11/3.12, relevant [engineering checks](CODE_QUALITY.md#reproduce-and-verify), and the seeds 0–19 panel with two combat-policy seats, default demo and 4,000 commands maximum. Review per-seed command counts, winners, trace and final digests against the parent and investigate changed results, errors, caps, conservation failures and replay divergence. Record local and CI evidence separately.


## V2 Demo Pack — completed historical milestone

**Final review closure (`734b7dd`):** F01 bounded reward draws with explicit shortfalls, F02 physical event cleanup on active-player death with deferred refill, F03 diagnostic error preservation if final snapshots fail. [CI](https://github.com/alepiaz/FourSouls/actions/runs/46225503212): 690 passed, 1 skipped on each Python version; unchanged 20 wins / 0 caps / 0 errors / 0 divergences / 14,767 commands per panel. F04 broader policy coverage remains R18/R19. No change to milestone IDs or dependencies.

**Demo Pack delivery evidence (PR #9, merged at `7c8454a`):** all nine tasks shipped. Final review [CI](https://github.com/alepiaz/FourSouls/actions/runs/46225503212) passed on Python 3.11 and 3.12 (690 passed, 1 skipped each). The fixed panel completed 20/20 games and 14,767 commands per run with zero caps, errors, or divergences. Ordered traces and final-state digests matched across repetitions and interpreters. See the [recorded diagnostic evidence](IMPL_STATUS.md#demo-pack-diagnostic-results) and [dependency order](#dependency-order) for the next work.

**A corrected V2 demo pack and a board that refills after ordinary events.** Deliver four new demo entries, repair Clotty, and remove a reproduced cause of stalled CPU games. The content and correctness lanes can start on merged Sprint 14. Publish only when the exit gate below passes. P0 = correctness/termination or a hard prerequisite; P1 = next integration work; P2 = eligible independent content or research infrastructure; P3 = deferred optimization. Priorities apply to tasks, not whole sprints. This milestone has its own name (V2 demo pack); the historical optional R14.5 insertion and the completed Sprint 14.5 keep their meanings.

| Order | Developer task and files | Acceptance |
|---|---|---|
| 1 | Start with the incorrect Clotty expectation in `tests/unit/test_phase0_cards.py::BASIC_MONSTER_SPECS`. Change expected HP/DC/ATK/reward to 2/3/1/4. Confirm the old definition fails; fix `foursouls/data/monsters.yaml`. | Exact definition and instance, no abilities or soul. A plain 1-ATK hit leaves 1 HP; second hit pays four cents once. |
| 2 | Extend the existing numeric registries in `cards/monsters.py`, `cards/loot.py`, `data/monsters.yaml`, `data/loot.yaml`. Add Dip (1/4/1, 1¢), Pale Fatty (4/3/1, 6¢), Red Host (2/3/2, 5¢; corrected to match the pinned V2 card audit), A Dime!! (gain 10¢). | Each ref loads its exact definition, no fallback, no new effect type. Test amounts and empty monster ability tuples. A canceled Dime pays zero and reaches loot discard once. |
| 3 | Wire the IDs in `cli/app.py::_monster_deck/_loot_deck`. Use one demo copy each, adjusting counts of ordinary monsters/coins to retain the existing demo pool sizes; record the demo distribution. Extend `test_stabilization.py`. | Pool contains each ID, distinct physical refs, stable order before shuffle and reproducible setup. Reach cards from a normal factory. Preserve existing named cards and a winnable soul supply. Official multiplicities stay at R26. |
| 4 (parallel with 1–3) | Split the existing `test_event_slot_cleared_after_resolution` expectation in `tests/acceptance/test_sprint9_acceptance.py` into empty-supply and available-supply cases. Trace `EventCardEffect.apply`, `place_monster_card`, `Game.step` and `SlotsZone.remove_top`. At the normal priority boundary service a due vacant slot through existing placement. Restore covered occupants first. Expose the same refill operation to R24 when that milestone introduces death-held slots. | Consecutive ordinary events each get their actual response/resolve window, then expose one monster. With an uncovered occupant draw zero new cards. Empty supply returns control without spinning. Event discard/entry/subscription happens once. No recursion or auto-pass past an actionable response. |
| 5 | Add one scenario fixture built with `setup_game`, genuine YAML IDs, fixed deck composition and a scripted roll stream or selected seed. Use `get_legal_actions` and `Game.step` for all moves, including both seats' passes. Reuse Sprint 10/13 acceptance helpers where possible. | After setup, play Dime from hand. Respond/pass until it pays 10¢. Attack corrected Clotty; roll two hits. Verify HP after the first, a **net 14¢** from the two cards, one Clotty in discard, no soul, a fixed refill event with no coin change resolves and the next monster is attackable when an allowance is available. Assert command actor and ordered events; repeat same seed/actions. No direct effect call, synthetic death, or clearing the stack in this test. |
| 6 | **P0, parallel:** fix boss destination in `common/combat.py::_do_resolve_monster_death`. Do not insert a soul-bearing defeated ref into monster discard when the same ref is awarded as a soul. | Public combat and off-turn Bomb kill tests: boss in exactly one soul area, basic monster in discard, one reward and one refill; covered occupant restored. Recheck existing discard expectations for basic vs boss. No new death stage or soul-value model here; R24.3 replaces the minimal routing. |
| 7 | **P0, parallel:** reject unknown production IDs before setup mutates/deals/shuffles (all supplied deck/character/starting-item refs and their expected registry/type). Remove or isolate permissive unknown-definition lookup from production entry paths. | Monster and character defaults currently mask unknown IDs; loot factory already raises. Check treasure acquisition/entry too. Explicit test fixtures may use named synthetic definitions or isolated fixture builders, never an implicit production default. Test typo, missing ID, wrong category and known registered stub separately; fail with ID/zone before mutation. R26 validates official manifest, not this again. |
| 8 | **P0:** introduce a test/debug conservation assertion for real demo profiles; derive expected physical instance IDs from the supplied profile and generated setup objects; verify the initial post-setup snapshot against that manifest, then count all authoritative locations at command boundaries, not event/source/target aliases. | Decks/discards, hands, items, characters, souls, shop, covered slots, and pending physical loot/revealed cards are accounted for exactly once at command boundaries. Include canceled loot, boss/basic death, event discard/uncover and duplicate injection. If a path cannot conserve, reproduce and classify; fix narrow Demo Pack path or block the gate. R20.1 generalizes the ledger and movement, not a second unrelated checker. |
| 9 | **P0:** extract the existing fixed 20-seed diagnostic procedure into a reusable test/helper or script; do not build the R18 runner here. | Seeds 0–19, two seats, documented demo profile, combat policy and 4,000-command cap. Record revision, seed, deck, policy, command count, winner/cap/error and final board/priority/stack/deck summary. Repeat same inputs and ordered commands/events or canonical boundary-state digests; report first divergence. Keep raw failure seed and reproducible command prefix. |

**Demo Pack exit (all mandatory).** Steps 1–5 above are P0 for this milestone. Run the full regression suite on supported CI versions and the integrated public-command scenario; demonstrate exact definitions, correct destinations, conservation and response/refill behavior. Run the reusable panel twice with identical results and compare against the historical 13 wins / 7 caps baseline under the same seed/policy/cap (deck changes mean not every trajectory is comparable). No illegal command, unhandled exception, conservation failure, replay divergence or reproducible ordinary-event vacancy with eligible supply may be accepted. Investigate every remaining capped seed: distinguish legitimate long games, policy pass/end-turn preferences, exhausted supply and referee no-progress. Record owner and reproducer; unresolved engine deadlocks or invariant failures in the demo profile block release, policy-only/legitimate long caps may remain with evidence. No invented win-rate or throughput target. This is a narrow deterministic regression replay, not the complete decision log/replay protocol at R15.8/R18.6.

**Delivery accounting.** The pack changes four absent designs to demo-wired and repairs one already-wired design. The refill fix earns zero additional card credits. Register-only alternatives include single-loot and boss monsters listed in the inventory. Count those at their actual pack. A universal final-roll signal alone also earns zero cards: Cursed Gaper needs group resolution and expiry, Holy Dinga additionally needs healing and a variable reward, and item listeners need acquisition/subscription.

<a id="ordering-rationale"></a>

## Dependency order

Sprint and release IDs remain ownership keys, not a serial schedule. Parenthetical slice names below delimit implementation within existing releases; they are not new release IDs. Integration gates are directed dependencies; start independent work in parallel. Preserve the Sprint 13.5 schemas, dispatcher, registries, stack and public commands.

| Existing release slice | Requires | Delivers / integration gate |
|---|---|---|
| V2 Demo Pack (P0) | Merged Sprint 14 | Corrected playable baseline and diagnostic harness. |
| R20.1 (identity, P0) and R16.1 (metadata, P0), in parallel | Demo exit; agree ref/entry types first | Deterministic physical/zone identity and typed entry metadata, no new timing rules. |
| R23.1 (decision/context, P0) | R20.1 identity, R16.1 metadata | Authorized public decision interface, immutable captured controller, binding stage. |
| R23.2 (continuation contract, P0) | R23.1 | Implemented and contract-tested. [Execution frame and R16.2 adapter interface](IMPL_STATUS.md#r232-execution-continuation-contract). |
| R16.2 (sequence, P0) | R23.2 contract | Implemented and tested. [Printed sequence adapter and public integration handoff](IMPL_STATUS.md#r162-printed-ability-sequences). |
| R23.2 (integration, P0) | R16.2 sequence | Implemented and tested with delegated public choices, stale rejection and scripted child results. [Public integration](IMPL_STATUS.md#r232-public-command-integration). |
| R17.2–3 (early viewer/CLI slice, merged) | R23.1, R16.1; R23.2 integration for suspended decisions; relevant R15/R16 windows | Viewer DTO, actor/decision options and private events; hierarchical menus, board/inspection and identity-safe grouping for supported windows. R17.1 pass-only advancement and the R17.6 integrated CLI exit are verified against the later timing providers. |
| R15.1–5/8 + R16.3–7 + R23.5 (P1, mandatory slices merged) | R23.2 integration, R16.2; R15 roll producer before R23.5 listener and roll-dependent cards | Delivered pending attack/noncombat dice, responses, final-only event, cancellation eligibility, paid activation, Cursed Gaper and roll/decision replay. Optional packs and card-specific outstanding dependencies remain open. |
| R20.1 (movement/piles), R20.2 (trinket), R20.6 (P1) | Identity slice; R23.1 and R17 viewer slice for private choices | Origin-aware moves, bounded draws/recycle, public vs private pile operations, conservation. Public draw/move provider need not wait for private reorder or trinkets. R20.3 deck-attack cards depend on R23.4 grants. |
| R23.4 and R24.2 (P0 corrections), R25.1–2 (P1 queries) | R23 timing requires decision/sequence integration; R24 operations require the timing contract and R20 movement; R25 basic queries need identity only, R15 for roll-specific portions | R23 ordering/timing contract first, R24 producers consume it; R25 base query independent of R24 death and R15 roll-dependent query. R23.4 attack declarations/allowances may ship before death; reward-stage integration follows R24.3. |
| R24.3–5 (P0 damage integration, P1 remaining staged rewards) | R24.1–2, public movement/draw, R23 ordering/continuations, R16 metadata; R15 only for rolled rewards/prevention | Staged death, reward, exact destinations, ordinary soul values and held slots. R24.4 order provider can be used during transaction/death integration. No dependency on curses or full statics. |
| R17.1 priority correction (P0), R17.2–3 viewer/CLI (P1, merged), R17.6 integration (P1, verified), optional passing (P2) | Viewer boundary, integrated decisions, R15 and R23/R24 timing for corresponding windows | Safe pass-only advance, complete private views, CLI and trusted-bot migration. Preserve optional actions and pending decisions. See the [opt-in passing investigation](#manual-cli-follow-up-and-acceptance). |
| R21.1–3/6, R22.1/3–4/6, R25.3–5 (P1/P2) | Relevant providers above; R21 compound costs need transaction API; R22 death/ordinary soul stages; R25 restrictions integrate R23.4 | Transfers/votes, curses/bonus souls, complex continuous effects. Independent slices may overlap; no rooms. |
| R18.1–3/6 (P2) | Demo diagnostics for runner skeleton; stable commands/decisions for replay; R17 viewer boundary for fair comparisons | Bounded headless batches on explicitly supported profiles; no full-catalog dependency. Complete research/replay certification once relevant contracts settle. |
| R26 incremental content (P2), R19 experiments (P2) | Per-design capability conjunction / R17 fair policy API and R18 measured runner, respectively | Verified content increments independent of bot strength. Multiplicity research starts now. P3: multiprocessing/RL/million-game optimization after correctness and measurement contracts. |
| R27.1–2 (client foundation/artwork, P2) | R20.1 identity, R23.1, R16.1; R17 viewer slice for live state | Framework spike, optional graphical package, read-only viewer adapter, edition-aware artwork. Static mockups/assets may start earlier; no engineering check or existing release gate is displaced. |
| R27.3–5 (board, human vs AI, stack, P1 within R27) | R27.1–2, R17.1–3/6 for supported windows, R23.2 integration, relevant R15/R16 timing | Complete local human vs AI demo on the supported profile, using the same legal actions and seat-bound decisions as the CLI and fair agents. |
| R27.6–8 (visual effects and configuration, P1/P2) | R27.3–5; relevant R23/R24/R25 effect and event providers | State-driven visual feedback, animations, accessible interaction and match configuration; incrementally extend supported effects as providers ship. |
| R27.9–10 (replay and full release, P2) | R18.6 replay, R26 certified Base V2 profile, R27.1–8 | Replay/debug client and polished local Base V2 human vs AI release. No reverse dependency from R26, R18 or R19 onto the GUI. |

```mermaid
flowchart TD
  D[V2 Demo Pack] --> I[R20.1 identity]
  D --> S[R16.1 metadata]
  I --> C[R23.1 decision/context]
  S --> C
  C --> K[R23.2 continuation contract]
  K --> A[R16.2 sequence]
  A --> X[R23.2 integration]
  C --> V[R17 viewer slice]
  X --> R[R15 rolls]
  X --> B[R16 cancellation]
  R --> B
  R --> F[R23.5 final-roll listener]
  I --> Z[R20 public moves and draws]
  V --> P[R20 private piles]
  Z --> P
  X --> T[R23.3–4 timing]
  Z --> O[R24.1–2 operations]
  T --> O
  O --> H[R24.3 death and rewards]
  I --> M[R25.1–2 basic queries]
  T --> J[R25.3–5 restrictions/statics]
  M --> J
  H --> E[R22 curses and bonus souls]
  P --> U[R21 transfer and votes]
  O --> U
  V --> W[R17 full priority/views]
  R --> W
  H --> W
  D --> N[R18 runner skeleton]
  W --> Q[R18 fair replay and statistics]
  N --> Q
  Q --> Y[R19 policy experiments]
  F --> L[R26 per-design certification]
  B --> L
  H --> L
  E --> L
  U --> L
  J --> L
  W --> L
  V --> G[R27.1–2 client foundation]
  I --> G
  G --> GA[R27.3–5 playable GUI]
  W --> GA
  GA --> GB[R27.6–8 feedback and configuration]
  J --> GB
  H --> GB
  GB --> GC[R27.9–10 replay and release]
  Q --> GC
  L --> GC
```

**Critical path (dependency risk, not a duration estimate):** Demo → R20.1 identity + R16.1 metadata → R23.1 → R23.2 contract → R16.2 → R23.2 integration → R23 timing / R24 operations (joins the public R20 movement/draw slice) → R24.3 death → dependent card certification. The roll branch joins for rolled rewards (Holy Dinga), final-roll listeners (Cursed Gaper) and roll-control cards. R20 moves and R17 views are parallel providers, not prerequisites for every numeric card. Start small eligible content with the inventory's conjunction test; never count primitive coverage as design verification. The graph summarizes gates; R26 arrows indicate dependent subsets, not a barrier to every pack.

## Shared execution contracts

See [R16.1 implementation status](IMPL_STATUS.md#r161-stack-metadata) for the producer mapping, typed queries, and local verification. R20.1 and R23 retain their existing responsibilities.

These are forward contracts, not claims that the current kernel implements them. Each has a single implementation owner; consumers extend it rather than creating a second system.

| Owner | Required contract and measurable first integration |
|---|---|
| R20.1 identity | Keep immutable definition ID, unique physical `CardRef.instance_id`, and deterministic zone/incarnation token separate. Slot is a location, not a target identity. Cover/uncover and actual zone changes invalidate prior incarnation targets; control changes preserve physical identity and counters, with incarnation behavior determined by the rule for that move. Register ability-free cards too. The early slice hooks existing entry/exit paths for currently targetable objects; the later movement slice expands coverage to new zones and operations. Target lookup verifies expected incarnation/location and eligibility; test replace, cover, return and stale selection. Reuse `ZoneIdentityRegistry`, do not replace physical IDs with UUIDs. |
| R16.1 metadata | Extend immutable `StackItem` with kind, entry ID, source ref/incarnation or last-known snapshot, ability ID/mode and captured controller; distinguish loot, activated/triggered ability, die, combat damage, death/system entry. Typed filters, not labels. R23.1 owns capturing trigger/event/actor context; R16 consumes it without rereading a mutable instance. |
| R23.1 decision/context | Public `legal_commands/get_legal_actions` and `Game.step` expose a pending decision with deterministic ID, authorized owner, stage, candidate/options and optionality. Bind actor to authenticated/trusted seat at the adapter boundary; command membership alone is not authorization. Distinguish active player, priority holder, source/ability controller, roller, decision owner and payer. Capture immutable context at rules-defined entry (including last-known source when needed); no mutable controller lookup at execution. Pre-stack targets chosen at placement; resolution-time choices generated from then-current state. Explicit no-eligible-target/decline outcome when rules permit. Wrong actor, old ID, duplicate response and invalidated target rejected without state change. |
| R23.2 continuation | Use explicit state/frame and instruction cursor with captured context, pending decision or child entry ID and completed-instruction state. Suspend only at a rules-defined interruption; resume exactly once after a legal response/child result, including nested roll/decision, no recursive resolver or Python generator as persistent state. Do not open priority merely because a sequence has multiple instructions; preserve and restore the correct window. Tests: delegated two-owner choice, nested child result, unavailable option and invalid duplicate response. R15 plugs in real roll child later. |
| R16.2 printed sequence | One cancelable entry per printed ability/loot play; ordered atomic effects executed by the R23.2 frame. Costs are committed before entry and not refunded on cancel; invalid compound costs remain atomic at R21. Cancel before resolution suppresses all instructions; a child roll/system entry is not an arbitrary ability cancellation target. Revalidate binding-time targets per the printed text and official fizzle rules; distinguish invalid-target fizzle from conditional instruction failure and card-specific partial resolution (do not assume a universal partial-success rule); source removal alone does not cancel an already stacked ability, while “this” requires a valid incarnation. Test Box!, Butter Bean and No!, including canceled loot discard once and source transfer before resolution. |
| R17 viewer/actions | Read-only viewer DTOs contain only permitted observations, enriched actions and decisions, no mutable Game, RNG, raw private logs or hidden deck order. Deck order/opponent hand identity is private by default; discard and covered slot cards are public by default (subject to card-specific exceptions). Owner/priority handoff in CLI clears previous private view. Project private look vs public reveal and per-recipient events; compare states differing only in hidden content for identical unauthorized observations and legal options. Trusted replay/debug remains privileged, not a bot interface. |
| R20.1 moves and R24 transactions | R20 owns origin-aware physical movement, draw/recycle and the conservation checker. One authoritative physical location (including holding/covered/retired zones); aliases are not copies. Zone commits drive subscription enter/leave exactly once. R24 owns semantic resource/damage/death operations consuming movement results, not a second zone engine. R23 owns event ordering; R24 emits committed typed results exactly once, R25 owns derived characteristics. |

See [R20.1 identity implementation status](IMPL_STATUS.md#r201-identity) for the identity exit evidence and the interface consumed by R23.1. Movement and pile work retains its existing dependency row.

[R23.1 implementation and verification](IMPL_STATUS.md#r231-public-decisions-and-captured-context) records the public pre-stack choice path and captured context. R23.2 consumes the same decision and stage types for resolution-time interruptions. The full R23.1 exit requires verification on both supported Python versions.

**Migration choice:** retain legacy loot/treasure factories as adapters until their consuming release migrates them. Extend the shared Pydantic schemas only when an audited use case demands it. Prefer explicit serializable continuation state over callbacks/coroutines whose captured state cannot be inspected or replayed. A centralized physical move service is justified by conservation; a wholesale rewrite of Game, stack or YAML is not. The official [extended rules](https://foursouls.com/rules/extended-rulebook/) (Abilities, Decks, Covered in a Slot, Refilling Slots, Death, Dice Rolls and The Stack) distinguish new zone identity, source removal from target invalidation, mandatory immediate recycling and individual stack resolution from the special dice stages. Use these rules in the acceptance tests rather than arbitrary timing conventions.

<a id="mechanics-placed-in-existing-sprints"></a>

## Release ownership and migration

Completed milestone IDs are retained below. The ranges here keep the original planned release IDs as lookup keys; the order above governs delivery. Optional reserved slots are available for audited cards only after all their dependencies pass. They never count as shipped work by themselves.

### Sprint 15 — Dice on stack + roll control

R15.1–2 add a roll stack kind and resumable consumers in `engine/stack.py`, `game_loop.py`, `common/combat.py` and `common/effects.py` after early R16/R23 contracts. R15.3 supports roll branches, flip, set and add; R15.4 wires The D6 and Lucky Foot, R15.5 Dice Shard and Godhead. R15.6–7 remain optional packs. R15.8 requires attack and non-attack responses, reroll by original controller, category-restricted Lucky Foot, bounds 1–6, source cancellation, final-only observer and unchanged seeded replay. Reserve the pre-final and continuous-modifier stages; Sacred Heart/Bum-Bo! require those later providers. Integrate Cursed Gaper once R23 group selection and per-beneficiary expiry are available, independently of full R25 statics.

R15.1–5 and R15.8 are implemented and tested. [Dice lifecycle, consumers and replay evidence](IMPL_STATUS.md#r15-dice-on-stack-and-roll-control).

## Engineering quality checkpoint

R15 merged in PR #17 at `9954c47`. The engineering checkpoint precedes further gameplay implementation and applies to subsequent milestones as a cross-cutting engineering gate. Gameplay dependencies and milestone ownership follow the existing graph.

| Slice | Delivery and exit evidence |
|---|---|
| Linting and formatting | Reproducible Ruff checks for lint and format. |
| Static typing and architecture checks | A primary checker, documented boundaries and enforced import contracts. |
| Maintainability and quality ratings | Executed complexity, duplication and maintainability measurements with ranked hotspots. |
| AI-assisted code review | Evidence-based review rubric and defect calibration, with human review retaining merge authority. |
| Security and test quality | Production line and branch coverage, dependency and source scans, and focused mutation evidence. |
| Prioritized technical debt remediation | Fix confirmed critical defects with regressions and route larger work to existing owners. |
| CI integration and quality gate verification | Publish reports and verify both supported interpreters, the fixed diagnostic panel, and R15/R23 public regressions against the pre-checkpoint baseline. |

The engineering checkpoint merged in PR #18 at `79e5d21`; its executable quality gates apply to subsequent releases. See [CODE_QUALITY.md](CODE_QUALITY.md) for measured baseline, ratchets, commands and tracked debt; latest main quality CI is linked in the status snapshot above.

**Mutation review out of date.** On main at `2c1ee3d`, 7 of the 26 targets in `scripts/mutation_review.py` no longer match their source text exactly once, so the script stops with "Refresh the … mutation". Six targets find no match after earlier refactors:
- `reverse_hit`, `wrong_reward` and `lose_dead_monster` in `combat.py`;
- `expose_private_pile` in `observation.py`;
- `collapse_physical_copies` in `menus.py`;
- `skip_live_target_check` in `ability_engine.py`.

The seventh target, `bind_group_at_placement`, became ambiguous in [PR #86](https://github.com/alepiaz/FourSouls/pull/86), which added a second `{type: all_monsters, stage: resolution}` to `monsters.yaml`. Refreshing the targets belongs to the security and test-quality slice above. Until then, mutation evidence for new candidates is unavailable.

### Sprint 16 — Cancel / response stack interaction

Pull R16.1 stack-kind metadata ahead of R15 and implement it in parallel with R20.1 identity. R16.2 consumes the early R23.2 continuation contract; the R23.2 integration slice follows it. Use the shared execution contracts above. Expose tap/paid item IDs and explicit costs here for The Bone, Battery Bum and No!; compound payments wait for R21. R16.3 wires No!, R16.4 filters Butter Bean targets, R16.5–6 remain optional. R16.7 exit: cancel a paid item ability without refunding it, reject a roll as a Butter Bean target, discard one canceled physical loot and zero synthetic copies. Metadata has no dependency on decisions; sequence/cancellation integration requires early R23 decisions for mode/target choice.

R16.3–7 mandatory scope and public paid-activation provider merged in PR #19 at `51a75ff`. The [architecture and acceptance evidence](IMPL_STATUS.md#r1637-cancellation-and-item-activation) records the test profile and boundaries. The optional Battery Bum and The Bone integrations remain gated by the [card requirements](EFFECT_INVENTORY.md#r1637-content-decisions).

### Sprint 17 — Priority auto-advance

**Manual-play acceptance:** See the [follow-up criteria](#manual-cli-follow-up-and-acceptance) for this milestone.

R17.1–3 put pass-only advancement in the referee, bind legal actions/decisions to a viewer, project private hands and events, and adapt `cli/render.py`, `cli/app.py` and trusted bots. Bring the viewer DTO and ownership boundary of R17.3 forward (with R17.2's explicit-action/decision contract); implement R17.1 quiescence and finish R17.2 meaningful-pass behavior after the integrated timing providers; complete R17.3 CLI/bot migration against the same DTO. No separate observation API for each agent. Retain explicit passing anywhere another action is legal; support entitled loot/item responses during START/END. R17.4–5 remain reserved. R17.6 verifies that states differing only in an opponent hand or secret order serialize identically to the viewer, preserves character-granted off-turn plays, and tests terminal handoff without leaving private cards on a shared screen. Current priority, active player and decision owner can differ. The viewer slice depends on R23.1; priority completion consumes the integrated timing/continuation providers. R18/19 consume the public interface.

**Early viewer/CLI delivery (R17.2–3):** [Implementation and acceptance evidence](IMPL_STATUS.md#r17-early-viewer-and-cli-slice). Supported public windows have seat-bound observations, terminal handoff, hierarchical menus, inspection and exact physical-copy selection. A referee-owned single-step helper passes only when PassPriority is the sole offered command and no decision is pending. R17.1 retains phase and timing completion. R17.6 verifies private-view noninterference and terminal round-trip behavior with the integrated timing providers.

**R17.3 coin names.** Action menus, hand-card decision targets such as the
death-penalty discard, hand inspection, board groups and the loot play and
discard lines of the event log show **A Penny!** for `LOOT_COIN` and
**2 Cents!** for `TWO_CENTS`. Internal IDs and physical identities are
unchanged. Production event producers keep their recorded payloads, so the
seeded demo traces are unchanged. The hand discard in printed sequences records
display names in its payload, although no production card uses it yet. R26
retains the catalog-wide title audit.
[Viewer acceptance](tests/acceptance/test_viewer_cli.py) ·
[Death-penalty targets](tests/acceptance/test_v2_demo_pack.py)

**R17.3 presentation labels.** The board stack panel and the event log name
stack entries from their source card or a readable kind, such as
**2 Cents!**, *non-attack roll*, *combat hit damage* or **Cursed Chest**.
Combat, death, damage, purchase and revealed-monster lines use card names. Item, soul, stack,
roll, trigger-order and replacement-order targets use card names, owners, copy
numbers and roll owners instead of card IDs, stack IDs, ability instance IDs or
slot indices. Monster targets and damage lines show the 1-based board position. A seeded demo scan
checks that the board, log, menus and inspection show no registered card IDs,
physical copy IDs, internal stack labels (including CamelCase labels such as
`CombatHitDamage`), `#` IDs or 0-based slot indices, under the combat and
economy policies.
`python -m foursouls.cli --debug` adds stack, roll and decision IDs,
internal labels, slot indices, physical copy IDs and exact command keys. It
renders the same seat-bound observation, so debug output is identical for
states that differ only in hidden information. Stack labels and event payloads
are unchanged. The damage outcome is described below.
[Acceptance](tests/acceptance/test_viewer_cli.py)

**R17.3 combat preview.** During an attack the board shows the attacker, the
monster's position and the required roll. With a pending attack die it also
shows a provisional hit or miss and the expected damage and recipient. Once
the roll is final, the stacked damage is shown as final. The preview ends when
the attack is no longer live, such as when the monster dies. The
engine projects these from `attack_roll_outcome` and the damage proposal that
resolution would stack. Acceptance covers a die that is rerolled or set, a
live evasion change and the attack roll occurrence. The expected damage is the amount
before replacement. The public shields, damage cap and matching replacement
abilities of the recipient are listed separately. Debug adds slot and roll IDs
to the same seat observation. Inspection lists each stack source once.
Observing changes no state, so seeded traces are unchanged. A final row keeps
the evasion its roll was compared with. Acceptance also covers a final miss
and a final row while its rolled replacement resolves. The live evasion case
uses the Headless Horseman's death replacement, because no production card
changes evasion while an attack die is pending.
[Acceptance](tests/acceptance/test_combat_preview.py)

**R17.3 damage outcome.** Each combat hit, combat miss and ability damage
instance that reaches its commit through the replacement pipeline appends a
public `DamageOutcome` to the log. It records the attempted, prevented and
committed amounts and the shields, caps and replacements used, such as a
consumed whole damage shield, a prevention pool, Carrion Queen's prevention or
Horf's extra damage. The event is not dispatched, so it triggers nothing. The
event log renders the three values separately and names source and target
from the payload, so a target that has left play keeps its name and 1-based
board position. A monster's ability is named after the monster, and damage a
replacement adds is shown as added. Debug adds the slot and physical copy ID from the same seat
observation. On seeds 0–19 winners, command counts and final digests are
unchanged; every trace changes only by the added outcome events. Mama Mega's
area damage and the all-players damage loot effect bypass the pipeline and
record no outcome. The preview does not show when a listed shield expires.
[Acceptance](tests/acceptance/test_damage_outcome.py)

**R17.3 open review items.** These nits from the R17.3 reviews remain open. None changes gameplay or seeded traces.
- `DamageOutcome.used` lists shields, caps and replacements without filtering them by the public set. This is latent while every such source is public.
- Hand-card and soul target labels carry no copy number, so interchangeable copies produce duplicate menu leaves ([actions.py](foursouls/engine/actions.py)).
- The labels section above says the scan checks 0-based slot indices, but the scanner only matches `(slot N`, `[slot N`, `slot 0` and `#N`. Narrow the wording or extend the scan.
- The public-scan sample in the [viewer acceptance](tests/acceptance/test_viewer_cli.py) predates the "added" damage format.
- Debug adds no physical copy ID for sources that are no longer on the board ([render.py](foursouls/cli/render.py)).
- The combat preview does not show when a listed shield expires.
- Mama Mega's area damage (`aoe_damage`) and the all-players damage loot effect (`all_take_damage`) bypass the damage pipeline and record no outcome. Routing them through it is also a prerequisite for the R26 each-player damage designs below.

### Sprint 18 — Statistics pipeline

R18.1–3 ship a bounded headless runner and streaming aggregation with revision, profile/deck hash, seed derivation, policies and configuration, cap policy, winner set/turns, structured termination reasons (win/tie, command/turn cap, referee no-progress, illegal command/error; distinguish observed reason from diagnosis) and optional event trace. Begin with a supported demo profile and reuse the Demo Pack panel, independent of complete card coverage. Derive independent per-game RNG streams deterministically from a master seed and game index (not execution order or worker ID); keep policy RNG separate from referee RNG if policies need randomness. Record command actor, stable command/decision IDs and choices, seeds and revision; R15.8 proves local roll replay, R18.6 proves full replay with canonical state/events and first divergence. Do not retain every game/log in memory in summary mode.

**R18.1–3 and R18.6 — Demo profile and replay compatibility.** Use the shared profile definition for game creation and report metadata in `foursouls/diagnostics.py`. Record the resolved profile ID and starting balance in diagnostics. In `foursouls/scenario.py`, use the recorded profile ID to reconstruct the game and reject unknown IDs before setup. Existing v1 traces with `mixed-edition-demo` select the 0¢ profile. Both profiles can use the existing trace format. Make the 3¢ profile selectable for diagnostics and scenario capture.

Before changing the CLI default in [R23.4](#sprint-23--trigger-queue), replay a v1 trace captured before the extraction and verify identical setup and final digests and identical ordered commands and events. Compare the extracted 0¢ profile with the original fixed 20-seed panel, including per-seed outcomes, command counts, trace and final digests, and conservation. Verify that a new 3¢ capture round-trips and that replaying it with the 0¢ ID reports a mismatch at setup. Compare repeated 3¢ runs on their own profile and scope the historical baseline comparison to 0¢. The wider R18.6 exit criteria still apply.

R18.4–5 optional benchmark fixtures. Add a larger **fixed, versioned correctness panel** after the initial 20-seed gate: choose additional seeds to exercise long games, different starting seats/policies, short piles, response/decision paths and known failure reproducers; publish composition and cap rationale before comparing. No arbitrary minimum completion rate or games/s target; measure changes on identical profiles, investigate caps and keep errors separate. A longer panel supplements, never replaces, printed-card acceptance.

R18.6 exit: same seed panel twice gives identical per-seed outcomes and trace/digests; short batch equals concatenation of shards; wins + ties + caps + errors = attempts (classify referee no-progress as an engine error, not a completed game); replay a selected failure without bot re-evaluation; report peak memory with summary-only output at increasing batch sizes and games/s, commands/s with machine/Python/log settings. Fair comparisons require R17 observations; a diagnostic-only runner may precede full viewer support. Separate benchmark experiments from correctness gates; do not optimize throughput until traces and invariants stabilize. Million-game performance and multiprocessing remain later measured work.

### Sprint 19 — Heuristic bot

R19.1–3 score public legal actions/decisions, including off-turn choices, and compare policies on paired seeds with reversed seats. For card strength, raw ownership/win correlation confounds player skill, seat, acquisition opportunity, wealth, survival and timing (winning players may acquire more cards); ownership can be a consequence of advantage. Predefine a controlled intervention (e.g. matched starting allocation or deck substitution with a suitable comparator), legal profile, policy, outcome and estimand. Pair seeds and reverse seats; report effects with uncertainty using paired/game-level units, caps/errors and sensitivity to censoring, not independent card appearances. Paired seeds reduce variance but do not ensure matched downstream draws after divergent commands. R18 supplies metadata/streaming; R19 owns experimental design and analysis. RL is deferred. R19.4–5 optional. R19.6 exit: reproduce a 500-game comparison with wins/losses/ties/caps/errors, seat split and uncertainty; retain the historical 55% target as an experiment. Requires R17 and R18. Bot strength does not gate V2 rules delivery.

### Sprint 20 — Trinkets + pile targeting

**R20.1 provider complete for loot, treasure and monster zones.** It supplies incarnation-aware movement from supported public targets, physical holding and retirement, bounded draws and immediate recycling, shop and monster expansion with refill, and resolution-authorized look, reveal, reorder and search. [Implementation and verification](IMPL_STATUS.md#r201-movement-and-pile-operations).

**R20.2 Trinket entry provider complete.** A registered Trinket resolves from loot into the controller's item area with its original physical ref and loot-deck origin. Cancellation or fizzle discards it as loot; later destruction, one-use cleanup and pile movement return it to its original loot pile. [Implementation and verification](IMPL_STATUS.md#r202-trinket-entry). No Base Game V2 Trinket is certified by this provider alone.

**R20.6 delivery scope.** Cain's Eye exercises private look and the optional
move of the exact top loot card to the bottom before the loot step. The private
deck-top permission is pulled forward from R25.3 with maintainer approval.
R25.3 retains the remaining continuous conditions and restrictions.

**R20 Trinket pack certified.** On 18 December 2026 the maintainer certified the Base Game V2 Cain's Eye, Golden Horseshoe, Purple Heart, Curved Horn and Bloody Penny on the evidence of [PR #82](https://github.com/alepiaz/FourSouls/pull/82) and its [public acceptance](tests/acceptance/test_r20_trinket_pack.py). Broken Ankh, Counterfeit Penny, Guppy's Hairball, Lost Soul and Swallowed Penny remain open and need new primitives.

**R20 open items.** Each remaining Trinket waits for a capability:
- Broken Ankh: a player would-die event, rolled death prevention, and cancelling everything not yet resolved.
- Counterfeit Penny: the triggering player on `CoinsWouldBeGained`.
- Guppy's Hairball: a damage-to-controller condition and a rolled partial prevention of 1. The Guppy tag path is untested for Trinkets.
- Lost Soul: turning an item into a soul, and a soul destination for a loot-origin card. Victory already counts its value of 1.
- Swallowed Penny: an ability-level gain-cents effect and the damage-to-controller condition.

Two review nits from [PR #82](https://github.com/alepiaz/FourSouls/pull/82) are open:
- A look at an empty deck with a non-empty discard is untested, and the recycle-on-look interpretation in [pile operations](foursouls/engine/pile_operations.py) is unstated.
- The rejection snapshot in the [Trinket acceptance](tests/acceptance/test_r20_trinket_pack.py) omits the shop and monster slots.

The bottom move of Cain's Eye emits no public event.

Card-specific incomplete effects and exact costs require their own rules before certification. R20.3 integrates pile abilities including We Need to Go Deeper! after R23 attack grants. R20.4–5 optional; R20.6 exit: short pile reorders preserve exact identities, buried cards have no active subscriptions, a previously covered ref becomes a fresh incarnation, a destroyed trinket goes to loot discard. Private “look”/continuous permission and public “reveal” have distinct views.

### Sprint 21 — Player interaction

R21.1–2 reuse R20 zone/ownership and R23 decision contracts for give, steal, swap, rotate, chooser-owned discard and compound costs. Include turn-relative neighbors, seeded random selection including self where printed, optional decisions and Remote Detonator ballots. R21.3 pack: Decoy, Incubus, Chaos or Remote Detonator after their own dependencies. R21.4–5 optional; R21.6 exit: exchange two items atomically with counters preserved, a previously activated ability resolves for its original controller, private hand selection goes to the proper seat, ties destroy nothing, failed costs leave all assets untouched.

**R21.1 item control scope.** The atomic item transfer and swap use R20
incarnations and preserve R23’s captured controller. Dry Baby and Meat! use
live controller queries pulled forward from R25 with maintainer approval.
The first card pack stays in R21.3.

**R21.2 private hand-discard scope.** The player instructed to discard chooses
the exact loot card at resolution through an owner-bound decision. The public
acceptance fixture checks private options, rejected submissions, physical
movement and an empty hand. Card wiring and the remaining Sprint 21 mechanics
retain their roadmap gates.

**R21.3 Base Game V2 interaction pack.** The maintainer approved delivery of
Decoy, Incubus, Chaos and Remote Detonator in one PR, with their needed hand
operations and voting implemented before the card wiring. The acceptance
scenarios exercise both Incubus modes, the exact-item exchange, clockwise
rotation, optional private choices, and ties and destruction through public
commands. R21.6 verifies the exit across the interaction pack and the shared
activation path. Compound costs may combine tap, cents, named counters, item
destruction and transfer to another seat. Payment binds exact controlled
copies before the activation enters the stack. A rejected payment preserves
every asset; cancellation after payment preserves the payment. Printed
card delivery continues under its existing roadmap assignments.

### Sprint 22 — Curses + rooms

**R22.1 curse lifecycle.** Revealed curses trigger an active-player recipient
choice. The engine moves the physical card out of the slot, restores the covered
monster or refills, and registers the curse under its controller. Transferring
control rebinds its subscriptions to a fresh incarnation. Owner death triggers
discard through the stack. Curse of Loss exercises destruction of the owner's
chosen soul and discard in either trigger order before the death penalty.
[Public acceptance](tests/acceptance/test_curse_lifecycle.py).

**R22.3 candidate scope at initial verification.** The optional Base Game V2 bonus-soul
supply, threshold evaluation, permanent retirement and victory boundaries are
implemented in the local candidate. Greed, Gluttony and Curse of Loss have
public-command acceptance, including Incubus drawing then returning a loot
card; Guppy acquisition and Decoy exchanges use test-only tags pending
printed item support. Contested simultaneous claims remain unresolved. The
Python 3.11/3.12 matrix, engineering quality and independent review
were required before delivery. R22.4 and R22.6 evidence follows below.

R22.1/R22.3–4 deliver curse entry, transfer, owner-bound subscriptions and removal on owner death, then optional outside-game bonus souls, threshold checks, permanent retirement and victory on any grant/transfer. Depends on R20 incarnation/origin, R23 timing and R24 death/soul value. R22.6 exit: Curse of Loss fires at the correct death stage and leaves once; Soul of Greed is claimed at the threshold and cannot be reclaimed after destruction. R22.2/R22.5 room deck/room pack explicitly deferred beyond Base V2. This frees the original room capacity for the three audited bonus souls.

**R22.4 Soul of Guppy.** The Base Game V2 Guppy’s Head and Guppy’s Paw
definitions supply their printed Guppy classification for public purchase and
Decoy exchange acceptance. Their activated abilities remain in R26. See
[acceptance tests](tests/acceptance/test_bonus_soul_claims.py).

**R22.6 exit verification.** Public-command acceptance covers Curse of Loss
destroying a soul before the death penalty and entering discard once in either
death-trigger order. Soul of Greed is claimed at 25¢ and stays retired after
Curse of Loss destroys it, even when another player reaches 25¢ through loot.
See the [curse lifecycle](tests/acceptance/test_curse_lifecycle.py) and
[bonus soul claims](tests/acceptance/test_bonus_soul_claims.py) tests.

**R22 curse pack.** [PR #85](https://github.com/alepiaz/FourSouls/pull/85) delivers the Base Game V2 Curse of Amnesia and Curse of Pain and adds certification evidence for Curse of Loss, using `StackSourceKind.for_zone`. On 19 December 2026 the maintainer certified the three curses for Base Game V2. Open in R22:
- Curse of Greed is registered and certified through the [R26 cents pack](EFFECT_INVENTORY.md#r26-cents-pack).
- Curse of the Blind needs a continuous aura whose source is a curse.
- Soul of Gluttony, Soul of Greed and Soul of Guppy still need certification.

Review nits from PR #85:
- The transfer test checks the rebound subscriptions but not that the curse then fires on the new controller's turn.
- The Amnesia opponent-view check uses a uniform hand, so a leaked card name would go undetected.

Not yet reachable through public commands: a Pain trigger whose source leaves while it is on the stack, two copies of one curse, and a control change between trigger and resolution.

### Sprint 23 — Trigger queue

**Manual-play acceptance:** See the [follow-up criteria](#manual-cli-follow-up-and-acceptance) for this milestone.

Pull R23.1 decision/context and R23.2 continuation contract forward, then integrate the R16.2 sequence adapter before completing R23.2. R23.3–4 supply timing/order interfaces before R24 producers; integrate their before/after-death windows with R24.3, not a circular release dependency. Add the event and producer through the shared dispatcher; extend registration from monsters to items, characters, curses and outside-game listeners as those zones ship. R23.3 orders simultaneous triggers by rules, including the appropriate player's ordering decision. R23.4 adds start/end, purchase/attack declaration before/after target selection, optional/mandatory allowances, future/skip turns, force-end cleanup and pre/post-reward timing with R24. R23.5 subscribes to the one R15 final-roll notification, including noncombat/off-turn rolls. R23 owns resolution-time group selection and temporary beneficiary deltas using R20 identities and the existing DurationManager; R25 owns source-dependent live queries, not duplicate expiry logic. R23.6 exit: no stale registration, no event doubled, no priority inside a single instruction sequence except rules-defined interruptions. Cursed Psy Horf listens to successful item activation, including a paid ability, and ignores a character tap. Verify observed roller, active seat and captured controller independently.

**R23.4 follow-up — Initial game profile and starting coins.** The current mixed-edition demo deals three loot cards per seat and starts each seat at 0¢. Standard setup calls for three loot cards and 3¢ per seat. Extract the existing demo into a shared profile before changing the starting balance. Include ordered deck contents and counts, character assignment, starting-seat policy, starting hand size, shop and monster slot counts, and starting coins. Preserve the existing `mixed-edition-demo` ID at 0¢ and give the 3¢ profile a separate ID. Use the same decks and seat configuration for both profiles. [Official setup](https://foursouls.com/rules/extended-rulebook/#setup) · [Current demo factory](foursouls/cli/app.py)

After the R18 replay compatibility check below passes, use the 3¢ profile for new CLI games. Set the balance when the profile creates each player. Direct callers of `setup_game()` retain their supplied balances. Accept through the CLI factory and the first player observation at two and four seats. Each seat has three loot cards and 3¢ before the first turn draw. After the draw, only the starting seat has four loot cards and all balances are still 3¢ in a fixture without other effects. Verify that a custom setup with 0¢ and 9¢ retains both balances. R26 retains ownership of Base Game V2 deck composition and character-specific setup. [R18 profile and replay acceptance](#sprint-18--statistics-pipeline)

**R23.5 delivery.** The shared final-roll listener, controlled-item lifecycle, resolution-time monster group and beneficiary expiry are implemented. Cursed Gaper is demo-wired. Charged Baby is deferred pending identity-safe targeting and recharge of in-play items, including shop items. Cursed Psy Horf uses the R16 successful activation producer. R23.3 supplies ordering for the shared final-roll notification. R23.4 retains responsibility for turn timing. R24 owns healing, damage and variable rewards. See [implementation evidence](IMPL_STATUS.md#cursed-gaper--which-roll-and-which-monsters) and [card inventory](EFFECT_INVENTORY.md).

### Sprint 24 — Replacement effects

**Manual-play acceptance:** See the [follow-up criteria](#manual-cli-follow-up-and-acceptance) for this milestone.

**R24.1 delivery.** Shared gain, loss, draw, acquisition, destruction and prevention proposal paths are implemented for the supported producers. [Implementation scope and evidence](IMPL_STATUS.md#r241-resource-transactions).

R24.1 extends selected combat interception to shared, observable amount/recipient transactions for gain/loot, loss, acquisition, destruction, prevention and replacement. Consume R20 draw/move results; share acquisition from setup/shop/rewards where rules match, distinguish paid costs from effects, and stage proposals versus committed results. R24.2 models pending damage with origin, cause, combat/ability and actual positive amount; R24.3 provides resumable monster/player death and cleanup, holding zone, exact destination, replaceable rewards, soul values and victory check. Death itself is a cancelable typed stack entry before resolution; after it resolves, stage movement → pre-reward triggers → rewards → post-reward triggers → soul or discard → refill, with priority only at rules-defined boundaries. If monster and player take lethal damage simultaneously, resolve monster death first. Check victory between completed stack resolutions, include simultaneous winners/ties, and test pre-/post-player-penalty triggers. Supersede the Demo Pack's narrow boss fix using the same conservation assertions and event-refill operation; hold the slot until rules-defined reward/death stages complete. R22 later plugs in bonus-soul retirement. R24.4 adds affected-player ordering and once-per-event application; depends on early R23 decisions and R16 metadata. R24.5 exit: Wizoob's two owners and loot-three order through normal play, a boss never in both discard and souls, lethal damage to a non-attacker, zero damage and direct kill differentiated. Variable/doubled rewards and rolled prevention also require R15. Test a short reward deck, simultaneous deaths and before/after penalty triggers separately.

### Sprint 25 — Continuous effects + static ability layer

**Manual-play acceptance:** See the [follow-up criteria](#manual-cli-follow-up-and-acceptance) for this milestone.

Start R25.1–2 after R20 identity to derive ordinary HP, ATK, evasion, roll modifiers, hand limits, loot/purchase/attack allowances and shop cost from current sources. R25.3 adds evolving conditions, targeting/attack restrictions and private top-card permission. R23.4 owns declaration and obligation consumption/forced-end sequencing; R25.3 supplies live eligibility predicates, not a second allowance system. R25.4 covers counters, first/every-N occurrence and effective characteristics for R26 copies. R25.5 exit: Stoney cannot be attacked but can be damaged, buffs vanish when it leaves; Cursed Gaper's already granted buffs persist on surviving recipients. Repeated queries never accumulate stats. A change of control/hand size refreshes conditions. Depends on R15 only for roll-dependent statics and on R24 only for replacement-dependent behavior. Death’s Head remains an out-of-set probe.

**R25.1 stat queries.** Query controller HP and ATK from controlled items and
monster HP, ATK and evasion from its own static abilities alongside temporary
bonuses. Combat, healing, recovery and observation use these values. The
[test fixture](tests/acceptance/test_r25_stats.py) transfers a stat-granting item
through Decoy and resolves a miss against a monster whose own static ability
changes its evasion and damage. R25.2 covers roll modifiers, hand limits,
turn allowances and shop price. Evolving conditions and restrictions remain in
R25.3. Stoney and arena-wide behavior remain in the R25.5 exit.

**R25.2 roll, turn and shop queries.** Controller items contribute live roll
modifiers, hand limits, ordinary turn allowances and shop price. Public
[acceptance tests](tests/acceptance/test_r25_limits.py) cover entering play
through purchase, transferring control through Decoy, actions gained and lost
in the same turn, payment, die finalization and end-phase discard.

**R25.3 live conditions and attack eligibility.** Item modifiers to attack
and attack rolls can use the current controller's hand size or coin total, as in
[Empty Vessel](https://foursouls.com/cards/b2-empty_vessel/).
A face-up monster can prohibit attacks
unconditionally or based on the attacker's current hand size. Eligibility is
recomputed when choosing ordinary or forced face-up targets. A restricted card
revealed by attacking the deck is placed and the attack ends before combat.
Public [acceptance tests](tests/acceptance/test_r25_restrictions.py) exercise a
loot play that changes eligibility and direct damage to a restricted monster.
R25.5 retains Stoney and the arena-wide acceptance.

**R25.4 attack-roll occurrence and item characteristics.** Combat counts
each finalized attack roll once per roller and turn, including misses. First
and every-N ATK conditions use that count. Continuous conditions can also
read named counters on the source item. Shared definition-level item
characteristics supply abilities and the Guppy trait independently of runtime
counters, charge, and physical identity. Card-specific copy effects remain in
R26.

**R25.5 arena modifier provider.** Face-up monster sources contribute live
evasion modifiers. New occupants receive the current total and covered or
departed sources cease contributing. Combat, the viewer and diagnostics read
the same effective evasion, bounded between one and six for registered monsters. Synthetic public
acceptance scenarios exercise these mechanics.

**R25.5 Stoney and exit verification.** Base Game V2 Stoney is registered from
existing mechanics: the arena evasion provider, the unconditional attack
restriction and a death trigger bound to its current incarnation. A typed
`event_source_is_not_ability_source` condition separates another monster's
death from its own and fails closed for events without a source. Public-command
acceptance verifies that Stoney is never offered as an attack target, that a
revealed Stoney is placed without combat, and that noncombat damage reduces its
HP. Its +1 DC reaches every monster including itself and ends when it dies or
is covered. Another monster's death places a respondable trigger that kills it
once with one loot reward. A covered Stoney neither contributes nor triggers.
Two copies stack their bonus and each die once. When Mama Mega kills Stoney and
another monster together, its trigger fizzles and each monster pays once.
Repeated queries return the same values without changing stored stats. A
departing Stoney removes its aura while a granted Cursed Gaper ATK bonus stays
on its recipient. A combat kill replays with identical events, public view and
physical locations. When its own trigger kills it, the active player receives
its loot, as the Base Game V2 audit records. Existing tests cover surviving recipients after Cursed Gaper
leaves ([roll listeners](tests/acceptance/test_universal_roll_listeners.py))
and live hand and controller conditions
([restrictions](tests/acceptance/test_r25_restrictions.py)). Stoney is available
in custom layouts outside the default demo.
[Acceptance](tests/acceptance/test_r25_stoney.py)

### Sprint 26 — Base Game V2 closure

**Manual-play acceptance:** See the [follow-up criteria](#manual-cli-follow-up-and-acceptance) for this milestone.

Deliver remaining audited items, loot, monsters, characters, curses and events in small packs as their capability families pass. Include copying an ability vs copying a loot/physical item, delayed/conditional effects, setup exceptions (Eden, Cain), vote and deck-search rulings, Guppy tags, optional bonus souls and catalog validation. Revisit original short entries as well as later detailed rows. R26 owns every residual test and card-specific edge case in [the 370-row routing index](EFFECT_INVENTORY.md#audit-row-routing), even if an earlier feature has shipped.

**Exit:** each of the 287 distinct designs has a matching edition-specific definition, normal setup/entry, every required ability and a reproducible normal-play test. Verify the 20 provisional representative IDs and reconcile 53 extra copies to reach 340 exact physical entries, filtering by player count/options. Reject missing, duplicate or unknown manifest IDs. Run mixed-deck seeded matches with conservation, winner rules, replay and cap diagnostics. Publish verified numerator, remaining open rulings and exact profile. Full V2 release requires closure of all blocking rulings; expansions and rooms stay outside it.

**R26 roll-trigger monster pack.** [PR #86](https://github.com/alepiaz/FourSouls/pull/86) registers the Base Game V2 Cursed Horf, Chub, Daddy Long Legs and Swarm of Flies outside the default demo. It extends `event_target_is_ability_source` to `CombatRollResult`, so "the attacking player" means the player attacking that monster. On 19 December 2026 the maintainer certified the four monsters for Base Game V2. [Implementation](IMPL_STATUS.md#r26-roll-trigger-monster-pack) · [Effect inventory](EFFECT_INVENTORY.md#r26-roll-trigger-monster-pack)
- Declared deviation: "they take N damage" uses the monster as the damage source, while the rulebook makes the game the source. No current card reads that source. A game-sourced damage primitive is needed before one does.
- Bony (Four Souls+ V2) still triggers on attack rolls against any monster. Under the same glossary rule it should trigger only on attacks against Bony.
- The CLI shows "Swarm Of Flies", following the official page heading, while the printed card reads "Swarm of Flies". This belongs to the R26 title audit.
- Covering a pack monster and the resulting new incarnation are tested at unit level only.

**R26 death-trigger monster pack.** [PR #90](https://github.com/alepiaz/FourSouls/pull/90) registers Mulliboom, Dank Globin, Hanger, Mulligan and Scolex as Base Game V2 monsters outside the default demo, with no new primitive, event payload, command shape or engine change. Four use a `MonsterDied` trigger on their own incarnation. Scolex uses `DamageDealt`. Following the rulebook's Refilling Slots rule literally, as the maintainer decided, Mulligan's new slot refills at the next priority, before its rewards, and its own slot after them, so an event drawn into the new slot resolves before the rewards. A new slot left vacant by empty supply is not revisited; this is a recorded limitation. Dead seats stay legal targets of "a player". On 19 December 2026 the maintainer certified the five monsters for Base Game V2. [Implementation](IMPL_STATUS.md#r26-death-trigger-monster-pack) · [Effect inventory](EFFECT_INVENTORY.md#r26-death-trigger-monster-pack)

**R26 no-primitive pack C.** [PR #92](https://github.com/alepiaz/FourSouls/pull/92) registers Troll Bombs, Dark Chest (the first printing, `b2-dark_chest`), Suicide King and Razor Blade as Base Game V2 cards outside the default demo, with no new primitive, event payload, command shape or engine change. The two events use the existing event machinery, the two treasures the existing triggered-ability and item-activation paths. Declared: an event's "you" is the active player; dead seats stay legal targets of "a player"; Suicide King's "loot 3" is three printed loot instructions in one ability, equivalent to one loot-3 action because no current replacement tells them apart; "take N damage" on an event uses the card (Dark Chest's inline branch damage events carry no source; its damage outcome names the card) rather than the game as the source, the same deviation as pack A. Limitation: Razor Blade is a 3+ player card and the engine has no player-count setup filter, so a custom two-player layout does not remove it. On 19 December 2026 the maintainer certified the four cards for Base Game V2. [Implementation](IMPL_STATUS.md#r26-no-primitive-pack-c) · [Effect inventory](EFFECT_INVENTORY.md#r26-no-primitive-pack-c)

**R26 ready designs pack A.** [PR #94](https://github.com/alepiaz/FourSouls/pull/94) registers Breakfast, Dinner, Synthoil, Steamy Sale!, Empty Vessel, Champion Belt and Polydactyly as Base Game V2 passive treasures outside the default demo, with no new primitive, schema field, event payload, command shape or engine change, by maintainer decision of 19 December 2026. All seven use existing statics read by the R25 continuous queries. Declared: "+1 HP" is +1 maximum HP, also raising current HP by 1 on gain and removing one marked damage on loss if there is any, neither counted as healing; "first attack roll each turn" counts every attack roll that turn, including a miss; the extra attack and loot play apply only on the controller's turn; Steamy Sale! floors the price at 0, so two copies make shop items free. Limitation: the engine has no purchase of the top treasure deck card, so Steamy Sale!'s shop-only discount cannot yet be tested against it. On 19 December 2026 the maintainer certified the seven treasures for Base Game V2. [Implementation](IMPL_STATUS.md#r26-ready-designs-pack-a) · [Effect inventory](EFFECT_INVENTORY.md#r26-ready-designs-pack-a)

**R26 ready designs pack B.** [PR #96](https://github.com/alepiaz/FourSouls/pull/96) registers Hopper, Pin, Shop Upgrade!, XL Floor!, Famine and Chest (the coins printing, `b2-chest`) as Base Game V2 monsters and events outside the default demo, with no new primitive, schema field, event payload, command shape or engine change, by maintainer decision of 19 December 2026. Hopper and Pin use the Carrion Queen replacement shape, the two slot events two existing event-entered triggers each (`expand_slots`, then `grant_attack`, as We Need to Go Deeper! does), Famine the death trigger with `skip_turn` on the active player, and Chest the `roll_branches` event effect. Declared (extended rulebook, https://foursouls.com/rules/extended-rulebook/): Hopper's and Pin's 6 is the final attack roll after modifiers, because abilities check a roll as it resolves, and only combat damage is prevented, so ability damage such as Bomb! still applies, and the combat preview lists the prevention while a 6 is pending; Famine's skips accumulate per seat and a pending skip consumes that seat's next turn, including an extra turn, because a skip replaces the event with nothing once per event, and "the active player" is whoever's turn it is when Famine dies, so an off-turn kill skips the then-active player; each printed ability of Shop Upgrade! and XL Floor! is its own event-entered trigger, as the card's dividing line shows, and the active player orders them; Shop Upgrade!'s "by 2" is two `expand_slots` instructions; slots left vacant together refill by slot index (the event's own monster slot before the new one) when the expansion resolves last, while an expansion that resolves first fills the new monster slot at the next priority; the extra attack is optional and additive; Chest's roll and cents belong to the active player. Limitations: no registered card grants an extra turn, so that interaction is covered with a queued extra turn only; the empty-deck recycling of the discard is the existing rule, not new; "Xl Floor!" keeps the current name capitalization (a title audit is separate). On 20 December 2026 the maintainer certified the six cards for Base Game V2. [Implementation](IMPL_STATUS.md#r26-ready-designs-pack-b) · [Effect inventory](EFFECT_INVENTORY.md#r26-ready-designs-pack-b)

**R26 ready designs pack C.** [PR #98](https://github.com/alepiaz/FourSouls/pull/98) registers Spoon Bender, Mini Mush, The Compass, The Map, The Blue Map, Sack Head and I Can See Forever! as Base Game V2 cards outside the default demo, with no new primitive, schema field, event payload or command shape, by maintainer decision of 21 December 2026. The roll items use `control_roll`, the maps a `TurnEnding` trigger with a private reorder, the event a reorder followed by one loot, and Sack Head one `look_and_bottom` activation per deck. One presentation line changes so that Mini Mush's choices keep their minus sign. Declared (extended rulebook, https://foursouls.com/rules/extended-rulebook/): "up to 2" includes 0; the reorder of The Compass and The Map is mandatory and keeping the order is legal, while The Blue Map's may also be declined before the first pick, following its page ("You may put them back") rather than the printed card, by maintainer decision; Sack Head's deck is chosen on activation, which is the rulebook's timing for a target named before the first period and not a deviation; a short deck shows the cards it has. Limitation: a look never recycles, so cards discarded after a deck and its discard were both empty are not seen until the next draw. On 21 December 2026 the maintainer certified the seven cards for Base Game V2. [Implementation](IMPL_STATUS.md#r26-ready-designs-pack-c) · [Effect inventory](EFFECT_INVENTORY.md#r26-ready-designs-pack-c)

**R26 cents pack.** Registers Eye of Greed, The Midas Touch, Shiny Rock, Greed's Gullet, Holy Dip, Greedling, Keeper Head, Cursed Keeper Head, Holy Keeper Head and Curse of Greed as Base Game V2 cards outside the default demo, by maintainer decision of 21 December 2026. One new pair of ability effects, `gain_cents` and `lose_cents`, changes the cents of the one player that a triggered ability or an item activation targets, through the existing coin transactions and replacements. The rolled rewards of the Keeper Heads use the existing `reward_coin_roll`. No command shape or event payload changes; the event log now words a loss as "loses 2c". Declared (extended rulebook, https://foursouls.com/rules/extended-rulebook/): a player with fewer cents than a loss asks for loses what they have; a loss is neither a payment nor a theft; Shiny Rock pays before the activated ability resolves; Greedling's loss comes before its reward. On 21 December 2026 the maintainer certified the ten cards for Base Game V2. [Implementation](IMPL_STATUS.md#r26-cents-pack) · [Effect inventory](EFFECT_INVENTORY.md#r26-cents-pack)

**R26 Combattimento, morte e ricompense: remaining designs.** The other 50 designs of this destination were checked against their official Base Game V2 pages on 18 December 2026. None is registered on main.

The four that needed no new primitive (Troll Bombs, Dark Chest, Suicide King and Razor Blade) are pack C above.

Re-verification on 18 December corrected two earlier entries. Satan needs a living-player filter on `chosen_player`, which is a new primitive. Dark Chest 2 (`b2-dark_chest_2`) needs an inline `draw_loot` count; the first printing needs none.

Checking pack C's neighbours on 19 December found three more selection corrections. Cursed Mom's Hand also needs a "the roller is the active player" condition. Mr. Boom also needs an activation `target_type` for monsters. Pride cannot read the attacked monster from `AttackDeclared`, which fires before the target is chosen.

The rest wait for the capabilities below. A design appears under each capability it needs.

| Missing capability | Designs |
|---|---|
| Damage target is the ability source on `DamageDealt` | Dark One, War, Lust (with a combat-damage condition), The Haunt (with a per-turn count), Gluttony |
| Each-player, non-active-player and left-player selectors through the damage pipeline | The Bloat, Mega Troll Bomb, Wrath (with a roll after death), XVI The Tower, Gluttony, Greed |
| `deal_damage` to a monster | Mr. Boom (with an activation `target_type` for monsters), Golden Razor Blade, II The High Priestess (variable damage), Bob's Brain (passive roll trigger), Pestilence (divided damage) |
| Declarative gain and lose cents (triggered abilities delivered by the R26 cents pack, with Keeper Head, Cursed Keeper Head, Holy Keeper Head, Holy Dip, Greedling, Greed's Gullet and The Midas Touch) | Greed (with an each-player selector), X Wheel of Fortune (with rolled branches) |
| Mandatory additional attack against any target | Conquest, Envy, Portal |
| Killer attribution | Black Bony (with a rolled loot X reward), Sloth (with discarding the whole hand) |
| Cancel everything not yet resolved | Mom's Hand, Cursed Mom's Hand (with a "the roller is the active player" condition) |
| Item recharge | Psy Horf, The Habit |
| Damage-to-controller condition | Fanny Pack, The Habit, Cambion Conception (with variable counters and gaining a treasure) |
| Other single capabilities | Satan (living-player filter on `chosen_player`), Pride (the attacked slot; `AttackDeclared` payload must stay unchanged), Holy Squirt (loot to the roller), XIV Temperance (modal loot), XIII Death (loot kill effect), Pills 3 (temporary player stats), Gurdy Jr (activator is the attacker), Mom's Razor (optional trigger), Mom's Eye (optional hand look), Mom's Bra (limit one instance to 1), Dark Bum (passive roll branches), Dark Chest 2 (multi-card inline loot), Secret Room (discard and treasure branches), Rag Man (roll after rewards and return to the deck), Chaos Card (modal target and "if you do"), Pandora's Box (item becomes a soul) |

**R26 remaining designs by missing capability.** This map covers the other routed designs not registered on main at `8470328`, on 19 December 2026. Card data uses keys such as `CHAOS`, not `b2-…` IDs, so designs were matched by name. Of the 241 routed designs, 207 remained at that point: 59 combat designs (54 after the death-trigger pack and 50 above after pack C), the five [R20 open Trinkets](#sprint-20--trinkets--pile-targeting) and 143 others. Chaos, Decoy, Incubus and Remote Detonator are registered through [PR #53](https://github.com/alepiaz/FourSouls/pull/53) and are not counted. The Bloat has a demo definition but stays in the combat table.

Each design was read from the timing, target and effect columns of the [audit](BASE_GAME_V2_AUDIT.md) and compared with the current card schema in [abilities.py](foursouls/model/abilities.py) and the treasure and loot handlers. The audit's own engine assessments date from Sprint 14 and were not used. This is a planning map, not a certification. Official card text, edition and rulings are still checked when a pack is selected. The 37 audit designs that already exist under legacy keys, such as Isaac, The D6 and Bomb!, need V2 verification rather than new primitives and are not listed.

The schema appears to support these 28 designs, subject to the checks in brackets:
- Static stats and limits: Breakfast, Dinner, Synthoil, Steamy Sale, Empty Vessel.
- Deck permission and purchases: There's Options.
- Prevention on an attack roll of 6: Hopper, Pin.
- Slots, attacks and turns: Shop Upgrade!, XL Floor!, Ambush!, Monster Manual, Famine.
- Piles: Sack Head, The Blue Map, The Compass, The Map, I Can See Forever!.
- Item costs and theft: Pay to Play, Contract from Below, Mom's Dead Hand (an optional theft).
- Rolled events through the loot handlers: Chest (coins), Chest (loot).
- Roll control: Spoon Bender, Mini Mush (whether `control_roll add` accepts negative values).
- End-of-turn trigger with a hand condition: The Polaroid.
- Loot plays and attacks with a first-attack-roll bonus: Champion Belt, Polydactyly (whether the +1 ATK applies to that roll only).

Corrected readiness of these 28 designs, checked against the production code on 19 December 2026: 20 are eligible with no new primitive and 7 need a primitive or a ruling. Monster Manual is excluded as a 3+ player card. The seven that are not ready:
- Chest (`b2-chest_2`): needs the inline `draw_loot` count, which builds a one-card draw.
- Pay To Play and Contract From Below: `transfer_item` needs a destination of the controller.
- Mom's Dead Hand: needs `chosen_item` over other players' items.
- The Polaroid: needs a hand-size condition on triggered abilities.
- There's Options: needs an own-turn condition on `look_at_deck_top`.
- Ambush!: needs a ruling on "2 more" or "2 total" deck attacks.

Pack A registers seven of the 20 eligible designs: Breakfast, Dinner, Synthoil, Steamy Sale!, Empty Vessel, Champion Belt and Polydactyly. Pack B registers six more: Hopper, Pin, Shop Upgrade!, XL Floor!, Famine and Chest (coins). Pack C registers the last seven: Spoon Bender, Mini Mush, The Compass, The Map, The Blue Map, I Can See Forever! and Sack Head (no deviation: its deck is chosen on activation).

The others wait for the capabilities below. A design appears under each capability it needs. The last column counts the combat designs above that need the same capability.

| Missing capability | Designs | Combat |
|---|---|---:|
| Gain, lose and steal cents in abilities (one player's gain or loss in a triggered ability or a targeted item activation delivered by the R26 cents pack, with Eye of Greed, Shiny Rock and Curse of Greed; each design left needs at least one more part, such as a theft, a computed amount or a cost) | Eden's Blessing, Smelter, Sack of Pennies, Book of Sin, Mystery Sack, Portable Slot Machine, The D100, Pills! yellow/orange (losing cents), Greed! (event), Jawbone, Forever Alone, Donation Machine, VIII Justice (computed amounts), Bum-Bo! (a gain replacement), Swallowed Penny, Counterfeit Penny | 2 |
| Pile and slot variants | IV The Emperor, IX The Hermit, XVIII The Moon (one card on top, the rest on the bottom), Potato Peeler (each deck top to its discard), Cheese Grater (reveal, then top or discard), Flush! and XII The Hanged Man (several cards to the bottom), The Shovel (discard to deck top), Spider Mod, The D10 and Ehwaz (replace or cover monsters), Restock (shop items to discard and refill), Peep (search by name into a slot), Devil Deal (search for a Guppy item), Delirium (back into the deck six cards from the top) | 0 |
| Item recharge as an effect | Charged Baby, Battery Bum, The Battery, Lil Battery, Mega Battery, Holy Mom's Eye, Sack of Pennies, Glass Cannon, Forever Alone, Belly Button (the character) | 2 |
| Transfers between players | Boomerang and Ring of Flies (a random loot card), Dead Bird (a chosen loot card after a look), Tarot Cloth (the roller gives a card), Finger! (swap two chosen items), Baby Haunt and Daddy Haunt (give this item on death), The Lamb and Mom's Shovel (a soul) | 0 |
| Characters with a starting item | Blue Baby, Eden (choice among the top three treasures, instance-level Eternal), Judas, Lazarus, Lilith, Samson, The Forgotten. Each also needs its starting item: Book of Belial, Forever Alone, Blood Lust, Lazarus' Rags, The Bone | 0 |
| Temporary player stats until the end of the turn | Blood Lust (a player or a monster), VI The Lovers, VII The Chariot, XI Strength, III The Empress (with dice), Book of Sin, The D100 | 1 |
| Damage-to-controller condition | Forever Alone, Belly Button, Curse of the Tower, The Poop, Guppy's Hairball, Swallowed Penny | 3 |
| An outcome that depends on a successful destruction or move ("if you do") | Box!, Mom's Shovel, XV The Devil, XIX The Sun, The D4, The D20 | 1 |
| Each-other-player and neighbour selectors, damage duplication | Dople, Evil Twin, Rage Creep, Ipecac, Curse of the Tower | 6 |
| Loot replacements and turn restrictions | Two of Clubs (loot twice as many), Compost (next loot from the discard), Box! (unlimited loot plays), Mom's Purse and Mom's Coin Purse (an extra loot-step card), Trinity Shield (no loot plays or item activations by other players) | 0 |
| Gaining counters, and effects that spend them (the cost and condition exist) | The Bone, Tech X, The Poop, The Dead Cat, Bum-Bo! | 1 |
| Gain a treasure as an effect | Lazarus' Rags, XVII The Stars, Gold Chest (loot), Gold Chest (coins), The D20 | 1 |
| A shield against the next damage this turn | V The Hierophant (whether `prevent_damage_to_target` already covers it), Dagaz, The Poop, Host Hat | 0 |
| Copy an ability or an item | Blank Card, Diplopia, Modeling Clay, Placebo | 0 |
| Cancel everything not yet resolved | 0 The Fool, Guppy's Collar, Broken Ankh | 2 |
| Item becomes a soul | The Chest, The Bone, Lost Soul | 1 |
| Death and death-penalty replacements | Guppy's Collar and Broken Ankh (a rolled prevention), Shadow (redirect the penalty) | 0 |
| Monster statics conditioned on its own HP (continuous conditions accept item sources only) | Gemini, Larry Jr., Mask of Infamy | 0 |
| A trigger before a roll would resolve as 1, and a prediction | Sacred Heart, Dad's Lost Coin, Crystal Ball | 0 |
| Players tied for the most, and a random player including the controller | XX Judgement, Greed! (event), Monstro's Tooth | 0 |
| Double outgoing combat damage on an attack roll of 1 | Leaper, Mom! | 0 |
| Reroll an item (destroy and replace) | The D20, The D4 | 0 |
| Modal loot and event cards | Dagaz, Devil Deal | 1 |
| Other single capabilities | Book of Belial (a chosen +1 or −1), Goat Head (discard any number, then loot as many), Starter Deck (hand of 8 or more; the condition accepts equality only), Brimstone (a trigger on combat damage dealt to a monster), Curse of the Blind (a bonus on its owner's turn only), Glass Cannon (destroy another item, then roll branches), Mom! (a monster slot after its death), Lazarus' Rags (a trigger after death penalties) | 0 |

Many designs need more than one capability, so a row's design count overstates what it unlocks alone. Suggested order: the ready designs above with the combat designs that need no new primitive (four after the death-trigger pack), then cents, pile variants, recharge, temporary stats and the damage-to-controller condition. Counters, "if you do", cancellation and item-to-soul come before the characters, which depend on their starting items. Copies come last.


### Sprint 27 — Player vs AI interactive graphical client

**Goal:** a local, playable digital Four Souls experience using authentic edition-specific card images and the same deterministic rules engine as the CLI, AI and research simulator. The client is also a manual rules-testing and debugging surface. R27 is an additional delivery lane, not a replacement for R15–26 or the engineering checks. Priorities below apply within R27; eligible GUI work may run alongside engine/content delivery, without delaying mandatory correctness work.

| Task | Deliverable and acceptance |
|---|---|
| R27.1 — Client foundation (P0) | Evaluate PySide6 (custom scene) and pygame-ce in a small prototype; select on interaction, portability, testability and packaging evidence. Isolate optional GUI dependencies and launch path. Consume R17 viewer DTOs, legal actions and decisions, with trusted seat binding at the session boundary. No GUI-owned rules, hidden state, RNG or mutable Game in renderer/policy inputs. |
| R27.2 — Authentic card artwork (P0) | Map immutable edition/design IDs to real card fronts and correct deck backs, distinct from physical instance IDs. Cache locally, preserve aspect ratio/readability, offer enlarged previews and safe fallback for absent assets. Verify artwork acquisition, attribution and redistribution permissions before bundling; keep a user-supplied asset path if necessary. Never fetch/render hidden faces from privileged state. |
| R27.3 — Interactive board (P0) | Render player characters, health/ATK, coins, souls, items, own loot hand, concealed opponent hands, decks/discards, monster/shop slots and covered cards, and optional supported zones. Support inspect, select, target, activate, attack, purchase, play, pass and end turn via offered engine actions, not client legality. Use stable instance/incarnation identity; clear or refresh stale selections. |
| R27.4 — Human vs AI (P0) | Start a seeded local game with one human against one AI, then multiple AI seats. Use the shared public action/decision interface and viewer-specific observations for both; no privileged diagnostic bot in fair mode. Present optional/mandatory choices to the entitled seat, including off-turn responses; allow AI pacing without affecting RNG or skipping priority. Complete a supported demo game from setup to victory without CLI or state edits. |
| R27.5 — Stack, priority and decisions (P0) | Display ordered typed stack entries, source/controller, targets, dice and response windows. Distinguish active player, priority holder and decision owner. Render engine-provided options for delegated and multi-stage choices, including pass/decline only when legal. Reject stale/unauthorized actions through the engine and refresh the view. |
| R27.6 — Card states and active effects (P1) | Show selectable/legal-action auras, selected outline, eligible targets and incoming effects, charged/exhausted/eternal state, active buffs/debuffs, counters and temporary/continuous modifiers with source and duration when observable. Consume typed public effects/events and effective characteristics from R23–25; refresh on expiry, control/zone change and cancellation. Proposed colour vocabulary: green available, gold selected, red targeted, purple affected; use icons/text as well and support overlapping states. Never imply unavailable legal options or expose hidden effect sources. |
| R27.7 — Visual quality of life (P1) | Readable card hover/click inspection, tooltips, target links, floating damage/heal/coin indicators, card movement and dice animations, turn/priority indicators, event history, keyboard navigation and reduced-motion/colour-independent cues. Animation is a presentation of committed or explicitly pending engine events; skipping or disabling it must leave decisions, event order and outcomes unchanged. |
| R27.8 — Match setup and AI selection (P2) | Choose supported card profile, seed, seats, AI policies and pacing; label incomplete/demo profiles and unavailable cards clearly. Difficulty labels require measured behaviour, not an assumed strength claim (R19). No unsupported expansions, rooms or online multiplayer required. |
| R27.9 — Replay and developer tools (P2) | Consume R18.6 recorded actor/command/decision/event traces and canonical snapshots; step through actions, inspect stack/effect lifecycles, identify divergence, and export a reproducible bug report. Explicitly separate privileged debug/replay views from ordinary player and agent views; do not re-run AI to reconstruct recorded matches. |
| R27.10 — Playable release (P1 within R27) | Integrate the certified R26 Base V2 profile, validate packaging and artwork permissions, publish supported-platform instructions, run automated adapter/interaction regressions and manual UI acceptance. Headless installation, CLI and batch simulations must remain independent of GUI imports/assets. |

**Release slices:** Alpha — R27.1–5, real artwork and end-to-end human vs AI on a supported demo profile; Beta — R27.6–8, visual feedback, responsive interaction, accessibility and configuration; V1.0 — R27.9–10, certified Base V2 gameplay, replay/debug tooling and packaging. Demo support does not imply full card certification. R26 and the research lanes retain their own independent exit criteria.

**Exit:** a human can configure, start and finish local games against AI using actual permitted card art, inspect the board and active effects, play all legal actions and make all required responses without using the CLI. Cover at least a normal purchase/attack, off-turn loot/item response, pending die modification, cancellation, target invalidation, exhausted/recharged item, delegated choice and modifier application/expiry through normal public commands. Verify stable selection through card moves, private-hand/deck noninterference, absence of GUI dependencies in the headless install, and identical seeded command/decision/event traces and final digests with GUI animations enabled/disabled and headless replay. A failing engine rule remains owned by its original capability release; no client workaround may count as certification. Framework and artwork rights remain open until the corresponding task is verified.

## Verification of engineering findings and release acceptance

Source review at `main@a8c9aa2`. PR #7 already routes these families; the table specifies additional evidence, boundaries and regressions rather than opening duplicate tasks. P0/P1 fixes are assigned above; the tests here refine the owning release's exit. Status means source-inspected, with existing tests where stated, not newly executed.

| Finding / current status and root cause | Owner and dependencies | Required regression / audit impact |
|---|---|---|
| Boss duplication confirmed: [combat.py L415–476](foursouls/rulesets/common/combat.py#L415-L476) writes discard then souls. Existing kill-reward tests check soul and discard separately. | Demo P0; generalized death/destination R24.3 after R20 movement and R23 continuation. | One physical boss destination in combat and off-turn kill; basic discard and refill. R24 tests replacement/held slot/multi-value souls. Gurdy, Little Horn, bosses/soul family. |
| Unknown IDs confirmed: [monsters.py L117–140](foursouls/cards/monsters.py#L117-L140) and [characters.py](foursouls/cards/characters.py) fall back; loot factory already rejects missing definition, treasure paths need boundary validation. | Demo P0 production input checks, R26 edition/multiplicity certification. | Unknown/missing/wrong-type IDs rejected before dealing; explicit synthetic fixtures; known registered stub still not verified. All catalog families. |
| Multi-card reward shortfall confirmed: [combat.py L445–467](foursouls/rulesets/common/combat.py#L445-L467) checks nonempty only, [zones.py L36–45](foursouls/engine/zones.py#L36-L45) raises for oversized draw after death already mutated board. | R20.1 public draw provider → R24.1 reward/resource transaction and R24.3 staged consumer. | One available + discard, one available without recycle, both empty, exact draw and one reward completion; no exception/duplicate. Conjoined Fatty, Trite, Wizoob. |
| Controller mutation confirmed: [ability_engine.py L109–114, L186–193](foursouls/engine/ability_engine.py#L109-L193) replaces context but also writes runtime controller, then uses that instance on push. Existing context tests cover narrower cases. | R23.1 capture (producer) → R16.1 metadata / R16.2 consumer; metadata structure may precede capture. | Queue across a turn/ownership change; original controller remains, actual decision owner may differ. Decoy, Wizoob, Cursed Psy Horf. |
| Eager target binding confirmed: [ability_engine.py](foursouls/engine/ability_engine.py) advances all selectors before stack; `test_trigger_pipeline.py` is a direct Wizoob probe, not a public command. | R23.1–2 with R20 identity and R16.2 sequence. | Two owners at two stages, change eligible souls in response, resolve group on current board, reject stale/unauthorized commands. Wizoob, Cursed Gaper, Remote Detonator. |
| Physical identity partial: [target.py](foursouls/model/target.py) monster target is a slot; [zone_identity.py](foursouls/engine/zone_identity.py) has deterministic generation, current registration limited. Boss duplication directly proves conservation failure; other potential duplicates require reproduction. | R20.1 generalizes Demo checker and registry. | Conservation through covered slots, deck/search, trinket origin, transfer and soul conversion; stale Bomb cannot hit replacement. Bomb!, Lost Soul, Decoy. |
| CPU termination partial: [EventCardEffect](foursouls/rulesets/common/effects.py#L424-L456) restores covered slot but never draws into vacant slot; [combat bot](agents/combat_bot.py) prefers EndTurn over optional deck attack. Historical 20-seed results in IMPL_STATUS. | Demo P0 refill + reusable diagnostics → R18 bounded runner. | Available/empty supply, consecutive events, cap reproducers; no unexplained engine stalls. All demo monsters/events. |
| Private observations missing: [combat_bot.py](agents/combat_bot.py) accepts Game and [render_hand](foursouls/cli/render.py#L102-L115) renders active rather than entitled viewer. Not proof of deliberate bot cheating. | R17 viewer slice + completion, R23 decision owner. | Hidden-state noninterference, CLI handoff, no privileged object in policy input. Incubus, Sleight of Hand, private piles. |
| Replay partial: seeded RNG and existing deterministic tests, no public decisions in [commands.py](foursouls/model/commands.py) or batch package. `Game.step` clears per-command log. | R15.8 local dice/decision replay; R18.6 full replay after stable decision/observation protocol. | Exact command/decision/event order, replay without re-running policy, independent seeds and shard equivalence. All random/choice families. |
| Fragmented damage/resources partial: [effects.py](foursouls/rulesets/common/effects.py), [combat.py](foursouls/rulesets/common/combat.py) and [turn.py](foursouls/rulesets/common/turn.py) mutate directly; some events only log; selected replacement hooks exist. | R24.1–2 with R20 movement and R23 timing; R15 for rolled replacement. | Same semantic operation across combat/ability/shop/reward, actual positive damage once, zero/direct kill/HP payment distinguished, whole-instance prevention. Carrion Queen, Host Hat, gain modifiers. |
| Synchronous death confirmed: combat function calls `activate_next_trigger` then immediately pays and refills; pending choice can prevent queue activation. | R24.3–5 after R23 continuation/ordering, R24.1–2 and R20 draws. | Public Wizoob scenario, simultaneous deaths, non-attacker kill, before/after reward and penalty, one reward even on canceled trigger; Holy Dinga rolled reward. |
| Restrictions/obligations partial: [legality.py L40–54, L144–153](foursouls/rulesets/common/legality.py#L40-L153) checks specific forced slot/deck and attack flag, no composable predicate/obligation model. | R23.4 declaration/consumption; R25.3 live restrictions after identity/basic queries. | Portal vs Monster Manual, Stoney cannot be attacked but damageable, impossible forced grant and force-end cleanup, multiple simultaneous grants. |
| Temporary/live modifiers partial: [duration.py](foursouls/engine/duration.py) expires registered deltas; [effect_registry.py](foursouls/engine/effect_registry.py) source-only builder; legacy stat hooks mutate directly. | R23 temporary group selection/expiry using R20 identity; R25.1–5 derived live modifiers. | Cursed Gaper buffs only current beneficiaries, persists after source leaves, expires once; Stoney affects new entrants and vanishes on source exit. |
| Research bias: no measured batch/causal comparison package at baseline; correlation goal in README is descriptive, not causal evidence. | R18 instrumentation, R19 controlled comparison after fair viewer API. | Paired seeds/reversed seats, uncertainty, capped-game sensitivity and reproducible controlled intervention. All card-strength studies. |

### Test layers and certification gate

| Layer | Mandatory evidence where applicable |
|---|---|
| Unit | Pure selector/condition/cost/effect and draw/move operations; no hidden randomness; short/exhausted supply; invalid operations leave state unchanged. |
| Integration | Public actor/priority/decision flow, one entry per printed ability, cancel/fizzle and cost persistence, stable identity, exactly-once emit/subscribe/unsubscribe, staged death/rewards, simultaneous triggers/deaths, duration and derived stat cleanup. Test negative cases before migrating next producer. |
| Printed-card acceptance | Real edition-specific YAML and normal setup/entry; legal commands and responses, all printed modes/targets and relevant cross-mechanic interactions. Wizoob, Cursed Gaper, Holy Dinga, Stoney, Decoy and The D6/Dice Shard are vertical-slice anchors, not synthetic proof of completion. Decoy tests atomic swap, original activated controller and Eternal/eligibility per ruling; Holy Dinga distinguishes roller healing from reward roll. |
| Invariants / property tests | Generate deterministic bounded command/zone sequences (seeded loops first, optional property-test dependency when useful). Check conservation, no stale targets/subscriptions, priority and actor validity, once-only outcomes, progress/caps. Save minimized or replayable failing seed/commands. |
| Fixed-seed panels | Demo 20 seeds; R18 larger versioned panel. Check determinism and classify wins/caps/errors; no unsupported throughput/completion threshold. |
| Research/performance | Separate experiments with revision/profile/seed/policy metadata, comparable machine/log settings, paired seat comparisons and uncertainty. Never count a benchmark or correlation as printed-card verification. |

**Audit accounting:** retain all existing inventory families and routing unchanged. The 370 row indices 24–393 form a complete union over 14 capability families; 287 distinct representative IDs, zero certified at baseline, 20 provisional IDs and 53 additional physical entries to reach 340. Track registered matching definitions, demo-wired designs (including incorrect/stubs), partial designs, fully verified designs, catalog entries and unresolved rulings as separate sets/counters. R26 verifies every row and inherited integration before promoting a design; do not increment counts for a documentation change, a primitive or a fixture. Rooms/expansions remain out of scope.

## Open rules and operating assumptions

| Decision to settle | Owner and gate |
|---|---|
| Which obligation is consumed when several restricted and unrestricted attack grants can satisfy one declaration? What if none is legal? | R23.4 before certifying Portal/Conquest/Ambush. Resolve against declaration rules and test multiple simultaneous grants, optionality, cancel and forced end. |
| At which damage stage and amount do Dople/Evil Twin/Rage Creep duplicate, and how are linked instances prevented or replaced? | R24 before these cards. Preserve cause/recipient links and test two seats, both neighbor directions and shields without recursive duplication. |
| R25.4 ruling. A canceled attack roll does not consume the ordinal. Count finalized attack rolls per roller each turn, including misses. A reroll retains the original roll identity. | R15 captures stable roll identity; R25 resolves the ruling before granting either design credit. Rerolling the same die never creates a second identity. |
| Per-card ambiguities on optional choices, costs, source movement and alternate destinations | Each audit assessment records the disputed case. The owning capability milestone supplies a ruling or retains it in R26. Add the official citation and a discriminating test; keep unresolved cases out of verified totals. |

The [extended rulebook](https://foursouls.com/rules/extended-rulebook/) governs timing, refills, targets, rolls, damage and zone changes. The [historical proposed R15–25 breakdown](https://github.com/alepiaz/FourSouls/blob/0e668c1a524288e3fdebb24eca03f9471178641c/ROADMAP.md#L196-L487) preserves the original detail. History below is the completed scope at the relevant release, with PR #6 status called out separately.

## Status at a glance

Historical releases through Sprint 14.5. Future release IDs, outcomes and dependencies are listed above.

| Sprint | Name | Status |
|--------|------|--------|
| 0 | Priority kernel | ✅ done |
| 1 | Setup + phases + EndTurn | ✅ done |
| 2 | Loot play + character abilities | ✅ done |
| 3 | Shop | ✅ done |
| 4 | Combat — attack, roll, death, rewards, souls | ✅ done |
| 5 | CLI + legal actions API + event enrichment | ✅ done |
| 6 | Win condition & game termination | ✅ done |
| 7 | Correct player death penalty | ✅ done |
| 8 | ATK stat & correct combat damage | ✅ done |
| 9 | Event cards in monster deck | ✅ done |
| 10 | Loot card diversity + targeting system | ✅ done |
| 11 | Treasure card effects + starting eternal items | ✅ done |
| 12 | Character stats and ability window | ✅ done |
| 13 | Monster abilities + expansion pack | ✅ R13.1–R13.7 merged via PR #4 |
| 13.5 | Ability architecture refactoring | ✅ done — R13.5.1–R13.5.8 complete |
| 14 | Combat miss on stack + cancel | R14.1–4 and R14.6 merged. R14.5 is an optional card slot. |
| 14.5 | Stabilization & integration | ✅ done — merged PR #3; CI passed |

## Sprint 12 — Character stats and ability window
**Goal:** Correct character HP to 2 for all four characters and fix the legality window for the character tap ability.

All four base characters share the same stats and the same ↷ ability:

| Character | HP | ATK | Tap ability |
|---|---|---|---|
| ISAAC | 2 | 1 | Play an additional loot card this turn |
| MAGDALENE | 2 | 1 | Play an additional loot card this turn |
| CAIN | 2 | 1 | Play an additional loot card this turn |
| EVE | 2 | 1 | Play an additional loot card this turn |

The card text reads: *"This can be done on any player's turn in response to any action."* The `GrantExtraLootPlayEffect` resolution is already correct (implemented Sprint 2); what changes here is the legality gate and the HP values.

**Changes:**
- `CharacterDef.base_hp` corrected to 2 for ISAAC, MAGDALENE, CAIN (EVE was already 2); `_DEFAULT.base_hp` updated to 2.
- `legal_commands()` emits `ActivateCharacterAbility` for every player whose character is untapped, regardless of whose turn it is and whether the stack is empty (i.e. removed the `phase == ACTION and stack.empty()` guard for this specific command).

**Releases:**
- R12.1 — Character stat correction
- R12.2 — Character ability legality window
- R12.3 — Regression + acceptance

**Key files:** `foursouls/cards/characters.py`, `foursouls/rulesets/common/legality.py`

---

## Sprint 13 — Monster abilities + expansion pack
**Goal:** Add reusable monster trigger infrastructure, then implement the first wave of printed monster-text abilities.

| Monster | Trigger | Condition | Effect |
|---|---|---|---|
| GAPER | on_death | roll == 6 | Active player must make one additional attack on the monster deck |
| HORF | on_miss | roll == 2 | Combat damage dealt to attacker is increased by 1 |
| BIG_SPIDER | on_death | always | Active player may attack the monster deck an additional time |
| CARRION_QUEEN | on_would_take_combat_damage | roll == 4 or 5 | Prevent that combat damage |
| HEADLESS_HORSEMAN | on_would_die | first time per turn | Prevent death; heal 2 HP; gain +1 DC and −1 ATK until end of turn |
| BONY | on_attack_roll | roll == 1 | Gain +2 ATK until end of turn while in play |
| MEGA_FATTY | on_combat_damage_dealt | positive damage dealt | Heal 1 HP |

**New monster cards this sprint:**

| Card | Type | HP | DC | ATK | Potential Rewards | Effect |
|---|---|---:|---:|---:|---|---|
| BIG_SPIDER | Basic | 3 | 4 | 1 | 1 Loot | When this dies, the active player may attack the monster deck an additional time |
| CARRION_QUEEN | Boss | 3 | 4 | 1 | 1 Soul, 1 Treasure | This takes no combat damage on attack rolls of 4 or 5 |
| BONY | Basic | 2 | 3 | 1 | 1 Loot | Gain +2 ATK on each attack roll of 1 |
| MEGA_FATTY | Boss | 3 | 3 | 1 | 1 Soul, 2 Loot | Heal 1 HP whenever it deals combat damage |

**Historical Sprint 13 infrastructure (the callback fields below were retired by PR #5):**
- Store `last_combat_roll: int` on `CombatState` so ability checks can read the triggering roll value.
- `on_death: Optional[Callable[[Game, int], None]]` on `MonsterDef` (second arg = the roll); called from `resolve_monster_death` when set.
- `on_miss: Optional[Callable[[Game, int], int]]` on `MonsterDef` — returns modified damage amount; called in `resolve_roll` before applying miss damage.
- `on_would_take_combat_damage: Optional[Callable[[Game, int, int], int]]` on `MonsterDef` — called before combat damage is applied to the monster; returns the final damage amount.
- `on_would_die: Optional[Callable[[Game], bool]]` on `MonsterDef` — called before death resolves; returns `True` if death is prevented.
- `prevent_death_used: bool = False` on `MonsterInPlay`; set to `True` when triggered; reset at `EndTurn` for all monsters in play.
- `evade_bonus: int = 0` and `attack_bonus: int = 0` on `MonsterInPlay` for temporary modifiers; reset at `EndTurn`.
- GAPER `on_death`: if roll == 6, push a forced attack on the monster deck (no cost to attacker's `attack_used`).
- HORF `on_miss`: if roll == 2, return `monster.attack + 1`.
- BIG_SPIDER `on_death`: active player may attack the monster deck an additional time.
- CARRION_QUEEN `on_would_take_combat_damage`: if roll is 4 or 5, return 0 damage.
- HEADLESS_HORSEMAN `on_would_die`: if not `prevent_death_used`, heal +2 HP (capped at `base_hp`), apply `evade_bonus += 1` and `attack_bonus -= 1`, set flag; return `True` (prevent death). Combat continues.
- `MonsterTriggerFired` event with fields `card_id`, `trigger`, `roll`.

**Releases:**
- ✅ R13.1 — Monster trigger substrate
- ✅ R13.2 — Combat integration
- ✅ R13.3 — Printed monster abilities pack A (`GAPER`, `HORF`)
- ✅ R13.4 — Printed monster abilities pack B (`BIG_SPIDER`, `CARRION_QUEEN`)
- ✅ R13.5 — Boss trigger pattern (`HEADLESS_HORSEMAN`)
- ✅ R13.6 — Bony (Four Souls+ V2; attack-roll trigger)
- ✅ R13.7 — Mega Fatty (Base Game V2; combat-damage trigger)

**Completion note:** Separate forced and optional deck-attack allowances, reveal then select a slot, covered monster restoration and out-of-combat death prevention are implemented. The full declaration/priority timing, generalized triggers and zone identity rules remain separate roadmap work.

**Key files:** `foursouls/cards/monsters.py`, `foursouls/model/combat_state.py`, `foursouls/model/monster_in_play.py`, `foursouls/rulesets/common/combat.py`, `foursouls/engine/events.py`

---

## Sprint 13.5 — Ability architecture refactoring

**Goal:** Make common card abilities composable, data-driven and event-driven without replacing the existing command/priority/stack kernel. Introduce a shared ability foundation before completing Sprint 14 or starting Sprint 15. This sprint is distinct from release R13.5 (Headless Horseman).

**Depends on:** Sprint 13 merged and regression suite green; Sprint 14.5 already merged.

**Architecture:**
- Shared typed, immutable `AbilityDefinition` and runtime `AbilityInstance` / `AbilityContext` (source identity, controller, triggering event, selected targets, per-instance usage).
- Separate trigger, condition, cost, target selector, atomic effect and duration definitions. Use Pydantic discriminated schemas; no executable strings or arbitrary attribute traversal in YAML.
- Distinguish triggered, activated, static and replacement/prevention abilities; loot resolution may reuse effect primitives without being treated as a permanent ability.
- Typed domain events and an `EventDispatcher` / subscription registry keyed by event type. Keep the existing `EventLog` as an observation/replay surface, not the trigger mechanism. Emit events once from rule/effect resolution; record actual damage after prevention, resolved rolls and source/target identity.
- Zone-aware registration and removal of subscriptions; capture source/controller context when an ability triggers, including leave-play/death events. Use a stable per-zone-entry identity for target validity where required by migrated abilities.
- Generic condition, selector and effect registries; compose sequences of existing effects, with explicit duration and usage limits. Preserve custom Python handlers for genuinely exceptional behavior, not card-specific combinations of existing primitives.
- Minimal pending-trigger queue and deterministic ordering compatible with current priority windows; no recursive stack resolution. Minimal typed pre-event replacement/prevention pipeline for the existing monster abilities only. General simultaneous-order choices, universal replacement hooks and full static/continuous stats remain Sprints 23–25.
- Migrate incrementally, preserving existing public commands, bot behavior and tests. No card expansion in this sprint.

**Releases:**

| Release | Deliverable | Status |
|---|---|---|
| R13.5.1 | Shared ability definitions, runtime context and validated YAML schema | ✅ complete |
| R13.5.2 | Domain event dispatcher and zone-aware subscriptions | ✅ complete |
| R13.5.3 | Typed condition evaluator and event/source matching | ✅ complete |
| R13.5.4 | Shared effect registry and composable atomic effects | ✅ complete |
| R13.5.5 | Target resolution, identity, costs, durations and usage limits for current scope | ✅ complete |
| R13.5.6 | Minimal trigger queue and replacement/prevention adapter | ✅ complete |
| R13.5.7 | Migrate all seven Sprint 13 monsters; remove superseded specialized handlers and direct monster-ability dispatch from core | ✅ complete |
| R13.5.8 | Regression, composition and deterministic integration tests | ✅ complete |

**Acceptance criteria:**
- Gaper, Horf, Big Spider, Carrion Queen, Headless Horseman, Bony and Mega Fatty retain their existing verified behavior.
- A new combination of an existing trigger, condition and effect can be expressed in YAML without a new Python handler or changes to the game loop.
- Tests exercise multiple simultaneous subscriptions, covered/uncovered sources, death triggers, cancellation/fizzle, independent per-instance usage and duration cleanup.
- No duplicate dispatch or recursive resolution; same seed and commands yield the same state/events; all existing regression tests remain green on Python 3.11 and 3.12.
- Loot and treasure legacy paths remain compatible; migrate them when touched by later releases rather than broadening the sprint into a rewrite.

**Implementation files:** `foursouls/model/abilities.py`, `foursouls/engine/ability_engine.py`, `foursouls/engine/event_dispatcher.py`, existing effect/target/stack models and card YAML loaders.

---

## Sprint 14 — Combat miss on stack + cancel
**Branch status:** R14.1–3 shipped first. PR #6 merged the R14.4 effects and R14.6 inventory and acceptance tests at `c7e8ff7`. R14.5 is optional.

**Goal:** Make combat miss damage a first-class stack item so players can respond before it resolves; introduce `StackItemTarget` and stack-item cancellation via Butter Bean.

**New cards this sprint:**

| Card | Type | Effect |
|---|---|---|
| BUTTER_BEAN | Loot | Cancel a stack item (loot being played, or item/loot ability on the stack) |

**New mechanics:**
- `CombatMissDamageEffect` pushed onto the stack when a roll misses instead of being applied synchronously; its `validate()` checks that combat is still active — if not, it fizzles.
- `StackItemTarget` — a new target type that identifies a live stack item by its stack ID; used by cancel effects.
- `prevent_damage: int` field on `MonsterInPlay`; `Soul Heart` can target a monster slot to grant `prevent_damage = 1`; `DealDamageToMonsterEffect` (Bomb) consumes `prevent_damage` before dealing damage.
- `CancelStackItemEffect(target: StackItemTarget)` — removes the targeted item from the stack without resolving it; fires `StackItemCancelled` event.
- Easy gap fills (from IMPL_STATUS [Easy]): `DestroyItemEffect`, `HealEffect`, `HealMonsterEffect`, `ForceAttackEffect` / `forced_attack_slot` on `TurnFlags`.

**Releases:**
- ✅ R14.1 — `CombatMissDamageEffect` on stack; fizzles if combat ends before it resolves
- ✅ R14.2 — `StackItemTarget`; `Soul Heart` targets monster slot (`prevent_damage`); `DealDamageToMonsterEffect` consumes `prevent_damage` first
- ✅ R14.3 — `BUTTER_BEAN` + `CancelStackItemEffect` + `StackItemCancelled` event
- ✅ R14.4 — `DestroyItemEffect` + `HealEffect` + `ForceAttackEffect` (remaining gap fills); `HealMonsterEffect` implemented in R13.7, integrate with shared effect registry
- R14.5 — Optional card insertion slot remains reserved
- ✅ R14.6 — Acceptance tests and [first effect inventory snapshot](EFFECT_INVENTORY.md)

**Effect inventory milestone:** Use Base Game V2 as the initial corpus. Track one row per ability with card ID and source, trigger, conditions, cost, chooser and target, atomic effects, duration and usage limit, implementation status, and regression test. Distinguish shared YAML support, legacy-only support, and missing primitives or timing. Start with the effects shipped in Sprint 14 and publish the coverage boundary of the first snapshot. Track remaining corpus coverage separately from engine implementation.

**Dependency:** The R14.4 implementation uses the merged Sprint 13.5 foundation.

**Key files:** `foursouls/rulesets/common/combat.py`, `foursouls/rulesets/common/effects.py`, `foursouls/model/target.py`, `foursouls/engine/actions.py`, `foursouls/cards/loot.py`

---

## Sprint 14.5 — Stabilization & integration

- Fix active-player vs priority-holder legality and item ownership.
- Discard cancelled and fizzled loot, including defensive stack cleanup.
- Populate demo decks with registered cards and remove duplicate effect class.
- Explicit package discovery and YAML package data.
- Add regression tests; require a passing full suite before declaring completion.
- Completed and merged via PR #3 (`c38b712`); CI passed. Mandatory deck attacks are addressed by Sprint 13; the Sprint 13.5 foundation subsequently merged via PR #5.

## Tasks

The R24.2 damage stack and the R24.4 damage-ordering slice are prerequisites merged on main. Verify them with `python -m pytest tests/acceptance/test_v2_demo_pack.py tests/acceptance/test_dice_on_stack.py`. They consume R24.1, R20 movement, R23 continuation and R16 metadata.

### Group 1 — Complete R24.3 staged death

- *Depends on* the delivered damage and resource transactions, R20 movement, and R23 ordering and continuation.
- *Try it* Run the focused public-command acceptance tests below.

- [x] **1.1 Complete resumable player death penalties** — R24.3 player death and cleanup.
  - *Done when* `python -m pytest tests/acceptance/test_sprint7_acceptance.py tests/unit/test_player_death.py tests/acceptance/test_v2_demo_pack.py -k "death or penalty"` passes.
  - *Satisfies* The victim chooses through offered commands, pre- and post-penalty triggers resolve in order, the penalty applies once, and active-player end cleanup waits for completion.
  - *Commit* `Resume player death through penalty choices and triggers`
- [x] **1.2 Complete soul values and victory checks** — R24.3 destination, refill, souls and victory.
  - *Done when* `python -m pytest tests/unit/test_kill_rewards.py tests/unit/test_monster_death.py tests/unit/test_game_over.py tests/acceptance/test_v2_demo_pack.py` passes with focused soul-value and tie cases.
  - *Satisfies* A defeated monster reaches a single destination, its slot refills after the reward windows, souls contribute their values, and victory is checked between completed resolutions, including ties.
  - *Commit* `Count soul values at completed resolution boundaries`

### Group 2 — Complete R24.4 replacement ordering

- *Depends on* Group 1, R24.1, R23 decisions and R16 metadata.

- [x] **2.1 Complete affected-player replacement ordering** — remaining R24.4 operations.
  - *Done when* `python -m pytest -k "replacement or yum_heart"` passes with cases for the integrated operations.
  - *Satisfies* The affected player chooses among competing replacements, eligibility is reevaluated, and each eligible instance applies at most once per event.
  - *Commit* `Order competing replacements by affected player`

### Group 3 — Verify the R24.5 exit

- *Depends on* Groups 1–2 and R15 for rolled rewards and prevention.

- [x] **3.1 Verify integrated public-command scenarios** — R24.5 exit.
  - *Done when* `python -m pytest tests/acceptance -k "wizoob or reward or death or damage or yum_heart"` passes with the listed cases.
  - *Satisfies* Wizoob's two owners and loot-three order, bounded reward supply, simultaneous deaths, lethal damage to a non-attacker, zero damage versus direct kill, unique boss destination, both penalty windows, variable and doubled rewards, and rolled prevention.
  - *Commit* `Verify integrated Sprint 24 acceptance scenarios`

### R23.6 — Verify cross-window timing

- [x] **R23.6 Verify cross-window timing** — close the timing acceptance gate after R24.5.
  - *Depends on* R15 rolls, R16 stack metadata, R23.1–5 timing and continuations, and R24 damage and death stages.
  - *Done when* the [2–4 seat timing scenario](tests/acceptance/test_r23_timing.py), existing [roll listeners](tests/acceptance/test_universal_roll_listeners.py), and [decision and continuation cases](tests/acceptance/test_player_decisions.py) pass.
  - *Satisfies* Off-turn placement starts a fresh pass cycle at the placing seat. The roll-control decision stays with its owner, replay agrees on commands, events and final state, and the once-only finalized-roll trigger resolves before the underlying loot.

### R17.2 — Finish CLI card and ability menus

- [x] **R17.2 Finish CLI card and ability menus** — completed before integrated R17.6 CLI acceptance.
  - *Depends on* the shipped seat-specific viewer, R16 activation metadata and integrated timing from R23.6/R24.5.
  - *Done when* [viewer and CLI acceptance](tests/acceptance/test_viewer_cli.py) verifies distinct copies, one or several targets, tap and paid modes, backing out, stale targets and exact offered commands.
  - *Satisfies* Selecting a card with one legal action submits that action. A sole ability with several targets moves straight to the target menu. Multiple legal modes keep distinct readable cost and effect labels.

### R26 — Fixed-reward monster pack

- [x] **R26 fixed-reward monster pack** — register Cod Worm, Conjoined Fatty, Fat Bat, Fatty, Gurdy, Leech, Little Horn, Pooter, Squirt and Trite using Base Game V2 definitions.
  - *Depends on* the existing R20.1 setup and draw paths and R24.2–5 combat, damage, death and reward handling.
  - *Done when* `python -m pytest tests/acceptance/test_v2_demo_pack.py -k r26_fixed` passes for all ten monsters.
  - *Satisfies* Printed stats, threshold hits, zero-damage misses, one reward for the active player, an exclusive soul or discard destination, and refill with card conservation. The pack is available in custom layouts, outside the default demo.

### R17.6 — Integrated CLI exit

- [x] **R17.6 Close the CLI exit** — verify the terminal, seat-specific observation, and public command path as one interaction.
  - *Depends on* the shipped R17.2–3 viewer and menus, R23.6/R24.5 timing, and available R25 combat queries.
  - *Done when* the viewer/CLI, player-decision, cross-window timing, and universal roll-listener acceptance tests pass, along with full engineering checks and a CLI smoke.
  - *Satisfies* private hand and deck-order noninterference; exact menu leaves from the entitled viewer's legal actions; direct-command equivalence for a selected terminal loot action; own-turn and off-turn item responses; pending dice and owner-bound delegated choices; stale target rejection without state changes; pass-only advancement; inspection/back navigation without RNG or game-state changes; and private reward projection.

### R26 — I. The Magician

- [x] **R26 I. The Magician** — implement the Base Game V2 loot card using R15 roll control and the R23 owner-bound resolution decision.
  - *Done when* [public dice acceptance](tests/acceptance/test_dice_on_stack.py) verifies both attack and non-attack targets, six offered faces, rejection of the wrong actor, the same finalized die identity and one physical discard.
  - *Satisfies* The player chooses a pending die when playing the loot, then chooses a replacement face as the loot resolves. Custom decks can use the card.
