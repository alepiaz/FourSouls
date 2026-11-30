# Black-box tests

30 November 2026 · browser build `app.8IYTa3tA.js`. Pass/fail scores apply only to the listed assertion. The official oracle is the [extended rulebook](https://foursouls.com/rules/extended-rulebook/) and linked edition text. The room was self-created and its link was kept private. No seed control was established. Test setup may use the supported Cheat View where stated. This record contains observations transcribed from the live browser, console and accessibility tree.

## Executed

| ID | Initial state and actions | Expected and observed | Result and relevance |
|---|---|---|---|
| B01 | Create Room, submit nickname with a space, then letters and underscore. Add Copy, Start. | Product expectation is clear rejection and recoverability. First attempt showed an allowed-character error, second created the room and the copy allowed starting. Azazel and The Hoarder were assigned. | **Pass** product check. Useful setup validation pattern. |
| B02 | Two seats, initial three cards, [Dice Room!!](https://foursouls.com/cards/r-dice_room_2/) on opening stack. Resolve, then resolve next loot entry. | Printed trigger discards hands and redraws three. Browser showed original Azazel loot in discard display, different hand of three, then Hoarder hand count four after the separate active-seat loot entry. No check of the room's second ability. | **Pass** for observed entry trigger and draw order in this sample. Seed a synthetic room fixture when R22 permits. |
| B03 | Hoarder active, Cursed Mulligan and [Nerve Ending](https://foursouls.com/cards/fsp2-nerve_ending/) in slots. Switch to copy, declare attack and select Nerve Ending. | Official priority interval before target choice. Console emitted `declareAttack` and `attackMonster`, and the empty-stack display accompanied target selection. About documents social coordination. | **Fail** for explicit priority as a product contract, by design. **Ambiguous** on any unexposed declaration representation. |
| B04 | Continue B03, Nerve Ending HP 4, evasion 2, Hoarder ATK 1. Roll, resolve die, resolve damage. | 4 hits. Observed roll 4 entry, then pending 1 damage entry, then HP 3. | **Pass** for separate stages and sampled hit. Use intermediate snapshots in R24.2 integration. |
| B05 | Continue B04, use stack sidebar rollback. | Product promise is undo of last action. Banner confirmed rollback and Nerve Ending returned to HP 4 with the pending damage restored. | **Pass** product check. Preserve both queued operation and board when restoring a checkpoint. |
| B06 | After B05, 3 coins and [3 Cents!](https://foursouls.com/cards/b2-three_cents-10/) in Hoarder hand. Play it above pending damage, then resolve. | LIFO and printed gain 3. Observed loot above damage, then coins 6 with damage still pending. Later Resolve returned HP to 3. | **Pass** for top-first execution and amount. Useful portable scenario. |
| B07 | Two copied seats with different hands. Inspect Azazel view and switch to Hoarder. | Opponent sees back/count; controlled seat sees own faces. Before switch, Azazel faces and Hoarder backs. After switch, Hoarder faces and Azazel backs. | **Pass** for rendered view. Spectator payload visibility and independent sessions untested. |
| B08 | After B06, same room tab and active copy, reload. | Product check for resuming observable state. Current copy, coins 6, HP 3, empty stack and prior history returned. Cheat View was off after reload. | **Pass** single same-browser recovery. No claims about host migration, independent reconnect races or snapshot determinism. |
| B09 | Magic Marker in Azazel hand during Hoarder's turn. Click card. | Full effect requires a legal loot play and a valid target. Client emitted activation, no visible Magic Marker entry or confirmed mutation. | **Ambiguous** as a legality test without verified allowance/context or callback. Effect mechanics remain **Not tested**. |

## Recorded checkpoints

The main timeline below uses retained action and board observations. Timestamps are from the observed client console where available. Nerve Ending's printed page did not return usable text in the source fetch. Its stats in B04 are the observed app values, and the outcome was checked against the rulebook's general attack rule.

| Checkpoint | Observable evidence |
|---|---|
| Opening Resolve at 22:48:13.974 UTC | Outgoing `resolve`, subsequent incoming `on:room:changed`. Stack advanced from Dice Room!! to looting one card. |
| Combat roll | Outgoing `attackRoll`. Board shows Attack Roll and face 4; the Cheat View adds Change dice value. |
| First damage resolution | Pending item names Nerve Ending and 1 damage. Second Resolve commits HP 3. |
| Rollback | Outgoing `rollback` and visible rollback banner. HP 4 and its pending damage restored. |
| Loot response | 3 Cents! above pending damage. First Resolve raises coins from 3 to 6 while damage remains pending. |
| Same-browser refresh | Hoarder selected, coins 6, Nerve Ending HP 3, empty stack, previous damage and loot in history. |

## Proposed

For each case use a fresh self-created room, record exact card IDs/settings and ordinary actions, and use debug placement only before the checkpoint unless specifically testing a debug control. Record ordered entries, actor/target identity, permitted views, before/after state and the first mismatch. Every row below is **Not tested**.

| ID | Setup and action | Official expectation or product assertion | Local relevance |
|---|---|---|---|
| P01 | Two independent seats, open declaration. Give off-turn player a legal effect and have both try to act. | Follow official priority; resolve only after the successive passes. Compare cooldown 0 and positive. Record actor acceptance and visible window. | R17/R23 explicit scheduling. |
| P02 | Stack [Butter Bean!](https://foursouls.com/cards/b2-butter_bean/) above loot play, then try against a pending roll. | Only eligible entry cancels; no canceled payout; loot reaches discard once. | R16 kind/filter invariants. |
| P03 | Guaranteed pending attack die one below evasion; respond with an edition-correct die modifier. | Final modified roll drives combat and any final-roll trigger. Same entry and correct attribution. | R15, R23.5. |
| P04 | Several eligible triggers from one event under different controllers. Try both legal orderings and an illegal relocation. | Apply official controller/order rule and LIFO execution. | R23.3. |
| P05 | Multi-stage card with a later delegated choice or embedded roll; have an unentitled seat try a choice first. | Correct decision owner and timing, no early continuation, resume once. | R23.1–2. |
| P06 | Stack target-specific ability, then remove selected card and put a second copy in the same slot. | Old target fails under applicable fizzle rules; replacement object unaffected. | R20.1. |
| P07 | Attacker at 1 HP and appropriate prevention in hand, force a combat miss. Then repeat without prevention. | Prevention applies in its response window. Unprevented lethal case follows death, penalty, end-turn sequence. | R24.2–4. |
| P08 | Boss with 1 HP and death trigger, verified reward box, an available covered monster. Kill it while approaching fourth soul. | Compare death triggers, rewards, soul destination and victory under official order. A physical soul card has one destination. | R24.3–5/R26. |
| P09 | Arrange known top cards, take a private look/reorder, refresh both seats and a spectator. | Entitled user sees information, others see permitted counts or public actions only. Draw order matches accepted reorder. | R20/R17. |
| P10 | Transfer a counter-bearing item before a queued ability resolves, then modify a live characteristic with a static effect. | Correct captured ability controller, physical item and counters preserved, derived values update on source exit. | R21/R25. |
| P11 | Legal [Magic Marker](https://foursouls.com/cards/r-magic_marker/) play, same design in two physical copies. Edit a 5, attempt invalid bounds, end turn. | Selected instance's chosen number changes by one within 1–6, correct duration, no effect on sibling copy. | Scratch test for R25-style scoped definition overlays. |
| P12 | Export a save using test data with a pending roll, load it in a fresh self-created room and repeat fixed inputs. Compare original and restored timelines, including undo past random draw. | Product recovery assertion. Record whether future randomness and pending choice coincide. No official rule for debug restore. | R18.6 round-trip. |
| P13 | Self-created room with optional two independent browser sessions, one spectator. Lock joining, attempt sanctioned Watch and reconnect with the existing guest. | Compare [announced semantics](https://www.reddit.com/r/FourSouls/comments/1wh8adv/four_online_streaming/) including viewer counts, membership, visible board and read-only view. | Future session/viewer boundaries. |
