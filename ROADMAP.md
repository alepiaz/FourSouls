# Delivery roadmap

This file is the only source for priorities, status and execution order. It replaced the sprint-by-sprint roadmap on 21 December 2026 by maintainer decision. The [previous version][prev] keeps the full history, and the [roadmap history](docs/ROADMAP_HISTORY.md) lists the finished work.

**To pick work:** take the first open task under [NOW](#now) whose prerequisites pass on current `main`. Read [Maintenance and agent handoff](#roadmap-maintenance-and-agent-handoff) before editing anything. To build a task you do not need the whole file: [AGENTS.md](AGENTS.md#read-by-section) lists the sections to read.

| Document | Owns |
|---|---|
| ROADMAP.md | Strategy, priorities, dependencies, acceptance and status |
| [IMPL_STATUS.md](IMPL_STATUS.md) | Architecture, [shared execution contracts](IMPL_STATUS.md#shared-execution-contracts), declared rules interpretations and implementation evidence |
| [EFFECT_INVENTORY.md](EFFECT_INVENTORY.md) | Capabilities, card wiring, [design routing](EFFECT_INVENTORY.md#base-game-v2-delivery-routing), [missing capabilities](EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) and card evidence |
| [docs/PYTEST_CICD_ROADMAP.md](docs/PYTEST_CICD_ROADMAP.md) | Pytest and packaging procedures, benchmarks and past CI decisions |
| [CODE_QUALITY.md](CODE_QUALITY.md) | Quality checks, ratchet and measured debt |
| [BASE_GAME_V2_AUDIT.md](BASE_GAME_V2_AUDIT.md) | Immutable card audit at the Sprint 14 baseline |
| [docs/ROADMAP_HISTORY.md](docs/ROADMAP_HISTORY.md) | Finished work and its pull requests. No open task |

## Product vision and engineering goals

The project asks one question: can gameplay and statistics show that some cards give a measurable advantage? Answering it needs a rules-faithful engine, reproducible games, bots that actually use the cards, and a controlled comparison.

Two delivery tracks run in parallel, supported by a third:

- **Track A. Reproducible simulation and research.** Identify a game configuration, replay it, find where two runs diverge, then compare cards under a stated protocol.
- **Track B. Rules fidelity and Base Game V2.** Deliver correct mechanics and verified cards until the 287 designs are closed.
- **Track C. Engineering quality.** Testing, CI/CD and packaging that keep both tracks trustworthy.

Tracks A and B meet at the complete Base V2 profile. The first experiments do not wait for the full catalog, a graphical client or strong bots. An experiment states which profile it used, because mixing editions without saying so makes a result impossible to interpret.

## Current verified baseline

Measured on 21 December 2026 at [`d594306`](https://github.com/alepiaz/FourSouls/commit/d594306d673b98e6244fca9a09bcd732e187e634), the merge of [PR #100](https://github.com/alepiaz/FourSouls/pull/100). The replay and the fixed panel of that day were repeated with the same results at [`c4abc65`](https://github.com/alepiaz/FourSouls/commit/c4abc652c4d99e8ba67e709599991a67147fa73d), whose code is identical. The panel still gave them after [#111](https://github.com/alepiaz/FourSouls/pull/111), [#112](https://github.com/alepiaz/FourSouls/pull/112), [#113](https://github.com/alepiaz/FourSouls/pull/113), [#114](https://github.com/alepiaz/FourSouls/pull/114), [#119](https://github.com/alepiaz/FourSouls/pull/119), [#121](https://github.com/alepiaz/FourSouls/pull/121), [#122](https://github.com/alepiaz/FourSouls/pull/122), [#123](https://github.com/alepiaz/FourSouls/pull/123), [#126](https://github.com/alepiaz/FourSouls/pull/126), [#127](https://github.com/alepiaz/FourSouls/pull/127), [#128](https://github.com/alepiaz/FourSouls/pull/128) and [#129](https://github.com/alepiaz/FourSouls/pull/129). The [end-of-turn discard](IMPL_STATUS.md#r234-end-of-turn-discard) changed the panel values below, with the same winners. They did not change after [#131](https://github.com/alepiaz/FourSouls/pull/131), [#132](https://github.com/alepiaz/FourSouls/pull/132), [#133](https://github.com/alepiaz/FourSouls/pull/133) and [#134](https://github.com/alepiaz/FourSouls/pull/134). [#136](https://github.com/alepiaz/FourSouls/pull/136), [#137](https://github.com/alepiaz/FourSouls/pull/137) and [#138](https://github.com/alepiaz/FourSouls/pull/138) change no code of the game. The [trial deck](IMPL_STATUS.md#r26-trial-deck) of [#139](https://github.com/alepiaz/FourSouls/pull/139) and the first part of [card pack 2](IMPL_STATUS.md#r26-card-pack-2) left the panels and the reference batches as they were. Its second part changed both on purpose, with the three corrected cards of the demo deck. Update this table when a merged PR changes it.

| Area | Evidence |
|---|---|
| Tests | 2,839 passed, on Python 3.12, with one of them skipped on a Windows account that cannot make a link, and with the [package check](CODE_QUALITY.md#package-check) (R27.2-3, the cards and the players). There were 2,827 with the card images, 2,815 in [#150](https://github.com/alepiaz/FourSouls/pull/150). In CI the serial suite of 1,851 tests took about 40 s in the [xdist comparison](docs/PYTEST_CICD_ROADMAP.md#nuova-misura-del-24-dicembre-2026). With coverage, 1,972 tests take about 147 s in series and 79 s with [two workers](docs/PYTEST_CICD_ROADMAP.md#esito-del-passaggio-di-copertura-in-parallelo) |
| Fixed panel | Seeds 0–19, two seats, combat policy, `mixed-edition-demo` at 0¢, 4,000-command cap. 18 wins (P1 8, P2 10), 2 caps, 50,170 commands, zero ties, errors and replay divergences, conservation on. The two capped games, seeds 1 and 14, are long and not stalled: with a higher cap they end in a win after 5,424 and 6,810 commands. |
| Panel digest | `c39135a91ce0f77bec5ee4e6216f8e6fc2934b9490f08d8dac7bfe13b1d78618`, the SHA-256 of the compact JSON list of `[seed, commands, trace_sha256, final_sha256]` rows from `report.json`. |
| Expected panel | [fixed_panel.json](foursouls/data/fixed_panel.json) holds the commands, winner and digests of each seed. The panel command compares every full fixed panel with it, so CI fails when a game changes and nobody declared it. It runs in a job of its own. |
| Panel coverage | 45,588 of 50,170 commands (90.9%) are PASS. The rest are attacks, target choices, end-of-turn discards, revealed-monster placement and end of turn. **No command buys, activates or plays loot**, so the panel proves repeatability on that path and says nothing about card strength. The [second panel](IMPL_STATUS.md#second-panel-with-the-scoring-bot) covers the other paths. |
| Second panel | Seeds 1–10, two seats, scoring bot, `mixed-edition-demo-3c`, 4,000-command cap. 10 wins (P1 8, P2 2), 12,689 commands, with 86 purchases, 368 item activations and 317 loot plays. CI compares it with [scoring_panel.json](foursouls/data/scoring_panel.json), in a job of its own. |
| Batch runs | 100 games of master seed 0 with the combat bot on both seats: 77 wins, 23 caps, no ties or errors. With a higher cap those 23 also end in a win. Peak memory is 44 MiB and does not grow with the number of games. The speed is about 1,400 commands per second. [Totals, digest, cause and measurements](IMPL_STATUS.md#r1813-and-r186-batch-runs)<br>With the scoring bot on both seats, the same 100 seeds all end in a win, with 858 purchases, 3,849 item activations and 3,232 loot plays. [Totals and limits](IMPL_STATUS.md#r19-scoring-policy)<br>Over 500 games at 3¢, the scoring bot met every card of the three decks and used every one that has a use. [Counts for each card](IMPL_STATUS.md#r19-exposure-pilot) |
| Replay | [`foursouls/scenario.py`](foursouls/scenario.py) captures and replays a profile chosen by ID. It rejects an unknown profile and reports the first mismatching boundary. The suite replays [demo-v1.json](tests/unit/fixtures/demo-v1.json), 60 commands of seed 0 captured at `c4abc65`, with `final_state` `a52d13175f217390b35eed59511344a5972600f532146ce54a8d3432c9606e0f`. A mismatch needs an explanation from the commits in between before anyone captures again. The fixture names hidden cards, so do not present it as player-visible data. |
| Playable game | Two or more seats play the seeded CLI demo to four souls through seat-specific views. Each seat is a person or a [bot](IMPL_STATUS.md#r17-bot-seats-in-the-cli), with at least one person. A game [saves itself at the end of every turn](IMPL_STATUS.md#r17-and-r186-save-and-resume) and can be continued. One person can also play a [whole game against the scoring bot in the browser](IMPL_STATUS.md#r273-5-whole-game-in-the-page), without saves. New games start at 3¢, with `mixed-edition-demo-3c` or, by choice, with the [trial deck](IMPL_STATUS.md#r26-trial-deck) of complete Base Game V2 cards, where a person also chooses their character. The four CPU policies receive an `Observation`, not the mutable `Game`. Demo decks are hand-built and mix editions. |
| Catalog scope | 370 audit rows and 287 distinct designs. 241 have a delivery destination and 46 do not. 20 representative IDs are provisional, and 53 more copies are needed to reach 340 physical entries. |
| Cards in the game | **122 of the 287 designs are [complete](#definition-of-done) (42.5%).** 6 more are in the game but not complete, and 159 are not in the game. `python scripts/card_coverage.py` prints the number, the missing designs and the reason for each of the 6, and CI fails when a counted card is lost. [What it counts](IMPL_STATUS.md#r26-card-coverage) |

**Changing the panel.** A candidate that changes the panel on purpose updates the expected values in the same PR and explains the change. Never update them only to pass. [How to update them](IMPL_STATUS.md#expected-values-of-the-fixed-panel)

## Delivery principles

1. **One contract, one owner.** Extend the [shared execution contracts](IMPL_STATUS.md#shared-execution-contracts). Do not add a second zone engine, event path, observation API or legality check.
2. **Engine first, presentation last.** Rules stay in the engine and rulesets. The CLI, bots and any client use the same viewer and the same offered commands.
3. **Real path before credit.** Keep three states apart: a primitive exists, a card is wired, public-command tests pass on the whole design. A shared name does not identify a design. Use the `b2-…` ID.
4. **Never mix a rules change with a parity refactor** in one candidate. The refactor proves identical traces, and the rules change explains its deltas.
5. **Serialize shared surfaces.** Run one candidate at a time on setup, the stack, or [effects.py](foursouls/rulesets/common/effects.py), and verify again on the updated base. Independent lanes may overlap.
6. **Add an abstraction on its second use.** Pick the smallest set of capabilities that closes a real design.
7. **IDs are ownership keys, not a schedule.** Milestone IDs keep their original meaning. New IDs, reordering and wider scope need the maintainer.

Complexity is relative: **S** is one local path, **M** several modules under an existing contract, **L** several timing windows or consumers, **XL** a line that must be split before it starts.

## NOW

This section holds open work only, in order. Finished tasks move to the [roadmap history](docs/ROADMAP_HISTORY.md).

### R27.2 + R27.3 — Look of the table

**Status:** ready · **Complexity:** M to L

In NOW since 28 December 2026, after CI 5e, by the order that the maintainer had set.

| Field | Content |
|---|---|
| Outcome | The page looks like a table of The Binding of Isaac: Four Souls, with the real card images, a themed background and a clearer layout. A player can also see why something happened, such as a death. |
| Priority | Requested by the maintainer on 27 December 2026. By maintainer decision of 28 December it also fixes the places where the page does not say what happened or why. The two in [#146](https://github.com/alepiaz/FourSouls/issues/146), found while playing, are examples and not the whole list. It brings forward a part of the [graphical alpha](#r2715--graphical-alpha). |
| Prerequisites | Met: the [playable page](IMPL_STATUS.md#r273-5-whole-game-in-the-page), and the [card coverage](IMPL_STATUS.md#r26-card-coverage), which links each registered card to its `b2-…` design. |
| Current state | The page draws the cards as text, or with the images of a folder, with the numbers on them and the souls under the character. The stack, the log and the choices are in one column, and the table has a plain dark background. |
| Finished: what happened | The first PR. The page tells the last turns [in plain sentences](IMPL_STATUS.md#r272-3-what-happened-in-the-page), one at a time and with a die on the screen. A death names its cause, a die says what it does, and the buttons of a choice say what each one does. It met the three acceptance rows on deaths, dice and the other defects. |
| Finished: the choices | The second PR. [Before a choice](IMPL_STATUS.md#r272-3-the-choices-in-the-page), the page says what it does, or why a card cannot be used. Pass names the next step, and is not shown beside End turn when it changes nothing. It fixed the seven defects left by the first PR. |
| Finished: the layout | Moved before the images by the maintainer on 29 December 2026, and delivered after the browser test. [The table is set like the real game](IMPL_STATUS.md#r272-3-the-layout-of-the-table-in-the-page): each deck beside its cards, cards in the proportions of the official images, exhausted cards turned, souls counted on the character, and numbers with icons. Dice, moved cards and changed numbers are animated. |
| Finished: the images | [Card images from a folder](IMPL_STATUS.md#r272-3-the-card-images-in-the-page) that the player names with `--images`. A manifest matches them by printed ID, such as `b2-jawbone`. The details box enlarges them, with the rules text below. Decks show their back and a discard shows the card on top. |
| Decided: missing image | By maintainer decision on 29 December 2026, a card without an image stays in the game on a blank card with its name, and the program lists these cards when it starts. It replaces the decision of 28 December to take the card out of the decks. |
| Finished: browser test | [#151](https://github.com/alepiaz/FourSouls/pull/151). Every night a test [plays whole games in the page](IMPL_STATUS.md#r272-3-the-browser-test-of-the-page) of `main` with a real browser, by keyboard. It is the first step of the [graphical alpha](#r2715--graphical-alpha), moved here by the maintainer on 28 December 2026. By maintainer decision on 29 December 2026 it runs only at night, not on every PR, so a PR that changes the page runs it by hand. |
| Scope: ideas of 29 December 2026 | Nine ideas of the maintainer, after seeing the images. They replace the earlier two rows on less text and on the souls, and they come before the background. **1.** The stack, the log and the choices are in separate areas, not in one column. **2.** Nothing is written over a card. "charged" and "exhausted" go, because the card shows it. A card that can be chosen is lit, not labelled. The keys 1, 2 and 3 are a dot at the corner of the card, not over the art. **3.** The numbers are inside the card. No text lies over text on a character or a monster: the current HP, die and attack are written where the printed number is, so reading the card is enough. **4.** No four ghosts. Each won soul shows under the character, with a count and the soul symbol. **5.** Decks and discards show how many cards they hold by their depth: the deck gets lower and the discard grows. **6.** A window shows the cards to choose from. With a single possibility, such as one die, no choice appears. **7.** The turn number is always in sight on the table, not only in the status line. **8.** The coins of each player are a pile that grows and shrinks, with the number beside it. **9.** The box of each player is removed. HP and attack are read on the character card, the coins are beside the character, and the hand count is beside that player's loot as x/limit, red only when it is strictly over the limit. |
| Changed after the first trial | By maintainer decision on 29 December 2026, for ideas 3, 4 and 8. **Souls:** the won cards lie behind the character, as wide as it and upright, each a little lower than the one before, so only its bottom strip shows. A player without a soul gets no room for them. **Symbol:** the one of the game, copied from a card image that the table already shows, else a white ghost drawn for this project. **Coins:** a pile seen a little from above, each coin on top of the one below. **Numbers:** the printed box stays, and only each printed number is covered, by paper copied from the same card, and written again in its place. On the table the whole box is drawn 1.4 times as large, its foot where it was, so that the numbers can be read. The enlarged card keeps the printed size. |
| Decided: font | By maintainer decision on 29 December 2026, a font for these numbers stays in the folder of images, as `font/numbers.ttf`, and is never part of the repository or the package. Without it the page uses a font of the system. For it the Content-Security-Policy of the page gained `font-src 'self'`, and nothing else. |
| Order of the delivery | Four PRs, decided by the maintainer on 29 December 2026. **A:** this list and ideas 2, 3, 4, 5, 8 and 9. **B:** ideas 1, 6 and 7. The areas follow the maintainer's reference for the arrangement: a panel for the stack with Pass at its bottom and End turn beside it in a constant place, the log as a narrow strip of thumbnails with a button for the text, a die with the turn number, each deck beside its cards with the space of its discard on the left, a window for a choice of cards, and the other choices above Pass. **C:** more animations, which never delay a command or cover a number, and stop when less motion is asked for. **D:** the themed background. |
| Decided: souls | Without a folder of images, a soul is a small card with a soul symbol, "x2" for a soul that counts two, and the name for a bonus soul. The count is the sum of the soul values. |
| Decided: the players | The name of a player is beside the character, with a token for the owner of the turn and a light on who must act. Priority, when it differs from who must act, is told only to a screen reader. The exact number of cards of a deck is only in the card details and for a screen reader. A screen reader still gets the words that leave the cards. |
| Decided for PR B | A choice that can be declined still asks. A card with one target lights the target: a click confirms and Esc goes back. Priority is never passed automatically. In a window 1366 by 657 or 1280 by 720 the hand is below the fold, so this PR has to bring it into sight. |
| Acceptance: less text and souls | No card says in words what its position, its light or a sign already shows. The number on a card is always the current one. Each soul of a player is visible under the character, and their value adds up to the soul total of the game. The box of the player is gone and none of its information is lost. Coins and hand counts are always current. The hand count is red only over the limit, not at it. Everything can still be played with the keyboard. |
| Acceptance: areas and choices | For PR B. The stack, the log and the choices are in separate areas. End turn and Pass keep their place. A window shows the cards of a choice, no choice appears when only one thing is possible, and the turn number is in sight on the table. |
| Finished: the cards and the players | PR A. [The cards and the players](IMPL_STATUS.md#r272-3-the-cards-and-the-players-in-the-page): ideas 2, 3, 4, 5, 8 and 9, and End turn that keeps its place. It met the acceptance row on less text and souls. |
| Scope: background | A themed background, the part of the table that is still open. |
| Optional | More animations. They can be left to [R27.7](#r27610--graphical-beta-and-release). Skipping one changes no outcome. |
| Decided: folder | By maintainer decision on 29 December 2026: without a folder the page starts with the text cards, a folder without a manifest is an error, and `mixed-edition-demo-3c` stays in the page, with its six cards of other editions on blank cards. |
| Non-goals | Images in the repository or in the package, downloads by the game, and any change to the rules, the named profiles, the panels or the batches. |
| Acceptance: images | Met. With a full folder, every face-up card shows its image. A card without one shows its name on a blank card. The same seed gives the same game with and without images. A hidden card shows only its back, and the page never receives its ID or image. The server gives out only the matched images, never another file of the computer. |
| Acceptance: cause of a death | After a player dies, the page names the cause, for example "P1 dies: 3 damage from Blank Rune". The events of the last turns are still readable after the next choices. |
| Acceptance: other defects | The PR lists every defect of this kind that was found. Each one is fixed with a test, or has an owner in [Open follow-ups](#open-follow-ups) with the reason. |
| Acceptance: result of a die | For each of the six faces of Blank Rune, one line gives the die and its effect, for example "Blank Rune: rolled 3. Each player takes 3 damage." The other cards that roll a die do the same. The page shows no technical line, such as "pushed to stack", "resolves" or "loot damage". |
| Verify | A whole game played in the page, and both panels, which do not change. |
| Risks | No check of a PR runs the script of the page, so a break shows the night after the merge, unless the test was run by hand. |
| Complexity and evidence | M to L. The maintainer chose the order on 28 December 2026 and moved the layout before the images on 29 December: what happened (finished), the choices (finished), the browser test (finished), the layout of the table (finished), the images (finished), less text, the souls and the players (PR A, finished), the areas and choices (PR B), the animations (PR C), the themed background (PR D). |

## NEXT

Tasks are in order, as approved by the maintainer on 23 December 2026: quality and playable work first, then the path to the first comparison, then rooms. R28.1–R28.3 joined the order on the same day, with the maintainer's approval of R28. On 24 December 2026 the maintainer moved the rulebook coverage check before the rules corrections, moved the bot seats ahead of the verified package, and added CI 5c before the second panel. In the review of the same day, after the bot seats, the maintainer moved optional passing and save and resume from LATER to the places after R17.3. In the reviews after the verified package and after the decision prompts, on the same day, the maintainer confirmed this order. Later that day the maintainer moved optional passing back to LATER, and save and resume was delivered. In the review that followed, the maintainer moved the end-of-turn discard to the place after the purchase declaration, added a response timer to R27.8, and confirmed the rest of the order. After that, the maintainer asked for automatic saves, which were delivered before R27.1. In the review after the prototype, the maintainer added the first playable table after the end-of-turn discard and confirmed the rest of the order. In the reviews of 25 December 2026, after CI 5c, after the second panel and after the purchase declaration, the maintainer confirmed the order. In the review of 26 December 2026, after the end-of-turn discard, the maintainer confirmed it again. In the review of 27 December 2026, after the first playable table, the maintainer confirmed it once more, asked for faster CI, and asked for at least one batch of cards in every three items of NEXT. In the review of the same day after the exposure pilot, the maintainer moved the first card pack to NOW, added the card coverage after the faster checks, and added a fifth pack. Before that PR closed, the maintainer added the look of the table after the second pack, so packs 3 to 5 moved to keep the pace. In the review of the same day after the first card pack, the maintainer added the trial deck before the second pack, and chose the demo cards that differ from the official text as the start of that pack. In the review of the same day after the faster checks, the maintainer confirmed the order. In the review of the same day after the card coverage, the maintainer confirmed it again, raised the goal before the first comparison from 115 to 144 designs, added The Curse and Sleight of Hand to the second pack, and gave the bonus-soul ruling and Cain's first turn a place among the rules corrections. In the review of the same day after the trial deck, the maintainer confirmed the order, split the second pack into two PRs, and added the cards of the trial deck to the card reader. In the review of 28 December 2026 after the second pack, the maintainer moved the third pack to NOW, before the look of the table, chose Guppy's Head and Guppy's Paw as its start, and confirmed the rest. On the same day the maintainer asked for CI 5e. In the review of the same day after the third pack, the maintainer moved CI 5e to NOW, put the fourth pack right after the look of the table, and added two re-evaluations at turning points, before the bot work and after the first comparison. On the same day the maintainer moved the fifth pack right after the card reader, so there is a pack in every three tasks. In the review of the same day after CI 5e, the maintainer confirmed the order and split the look of the table into four PRs. The packs, and then the cards of the comparison profile, keep the pace of the cards up to the first comparison. The last two sections, R26 and the residual card families, are continuous lanes. They run in parallel, so they never hold back a task above them and do not wait for one. The card packs are the part of the R26 lane that has a fixed place.

### R26 — Card pack 4

One package of complete cards, under the fields and rules of the [R26 increments](#r26--next-base-game-v2-increments).

### Re-evaluation before the bot work

| Field | Content |
|---|---|
| Outcome | An answer to "what is missing?", written as decisions and as new entries of this roadmap. |
| Priority | Requested by the maintainer on 28 December 2026, at a turning point: the table can be seen and played, and the work on the bots has not started. |
| Prerequisites | The [look of the table](#r272--r273--look-of-the-table) and [card pack 4](#r26--card-pack-4). |
| Scope | The maintainer and the AI stop and look at the whole project, not only at the queue. Play at least one game in the page first. Then ask what is missing: new bots, a refactoring, parts of the rules without an owner, or an idea for the final project. For each idea write what it gives, what it costs and what it would delay. |
| Non-goals | Code, a new design document for each idea, and the usual [review of the order](#roadmap-maintenance-and-agent-handoff) after each task, which stays. |
| Acceptance | The maintainer has accepted, deferred or refused each idea. Every accepted idea is an entry with an outcome, prerequisites, acceptance and a place in the order. The refused ones are recorded with the reason in one line. If nothing is missing, the entry says so. |
| Verify | The roadmap check, and the maintainer's approval of the changed order. |
| Risks | An open discussion can grow without end. One session and one PR of documents are the limit. |
| Complexity and evidence | S. The decisions, in this roadmap. |

### R28.1 — Table facts in the view

| Field | Content |
|---|---|
| Outcome | A seat's `Observation` holds every public fact that decides what can happen next. |
| Priority | Approved by the maintainer with R28 on 23 December 2026, after the exposure pilot. The card reader and the look-ahead need these facts. |
| Prerequisites | Met: the [purchase declaration](IMPL_STATUS.md#r234-purchase-declaration), which changed the purchase facts. |
| Current state | The view lacks the turn allowances, a declared attack or purchase, the abilities already used, queued extra and skipped turns, and the order in which cards entered play. It gives the cost of an ability with its own ID only as text. |
| Scope | Add those facts as typed fields, and give those costs and effects as data. |
| Non-goals | Deck lists, a new bot, and any change to what a card does. |
| Acceptance | A public-command test shows each fact before and after it changes. Two games that differ only in hidden cards still give equal views. The CLI text, both panels and the reference batches do not change. |
| Verify | The new tests, both panels, and the reference batches of the [scoring policy](IMPL_STATUS.md#r19-scoring-policy). |
| Risks | The CLI prints the same card text that the bots read. |
| Complexity and evidence | S to M. One PR. |

### R28.2 — Card reader

| Field | Content |
|---|---|
| Outcome | A `reader` policy that knows what a card gives to or takes from each player in the current position. |
| Priority | Approved by the maintainer with R28. Correct reading is the requirement. Strength only has to be no worse. |
| Prerequisites | [R28.1](#r281--table-facts-in-the-view). The [exposure pilot](IMPL_STATUS.md#r19-exposure-pilot) is delivered: the scoring bot uses every card of the demo that can be used. |
| Current state | The scoring bot prices 8 of 43 effect types and ignores monster abilities. In 100 games with the trial deck it never used nine of the cards that can be used. It attacked Carrion Queen in 34 of 36 sampled positions, where the engine gives a 5% chance to win. |
| Scope | Read each effect by type into outcomes. Each outcome has a chance, a time, and the change for every seat in cents, loot, items, souls, HP and death. Cover the immediate effects of the demo profiles and, by maintainer decision on 27 December 2026, of the [trial deck](IMPL_STATUS.md#r26-trial-deck), monster abilities in fights, rerolls, shields and the choice of a player. Value every outcome with one position value, which counts how close each seat is to winning. List each effect that is not read, with its reason. |
| Non-goals | Any change to `scoring`, which stays the yardstick. Votes, a price for each shop item, and legality, which stays in the engine. |
| Acceptance: agreement | For each effect read, the outcomes match the engine for every die face and every seat, with two and three seats. For each monster ability read, the chance to win is within 3 points of 1,600 seeded engine fights. CI runs a smaller fixed sample. |
| Acceptance: coverage | A test fails when a registered card is neither read nor listed as unread. |
| Acceptance: strength | In 1,000 paired games against `scoring` on `mixed-edition-demo-3c`, with new seeds, the lower end of the 95% interval is above 47%. |
| Verify | The new tests, the published duel, both panels and the reference batches, which do not change. |
| Risks | The reader is a second model of the rules. The agreement tests catch a difference. In a prototype it won 55.5% ± 3.6 on the demo, but 46.8% ± 5.1 with every registered card, most of them unread. |
| Complexity and evidence | M to L. Two PRs, by maintainer decision on 27 December 2026. The first reads loot and treasures, with their agreement and coverage tests. The second adds the abilities of monsters, the duel and the final list of unread effects, and closes the task. |

### R26 — Card pack 5

One package of complete cards, under the fields and rules of the [R26 increments](#r26--next-base-game-v2-increments). A package made for the comparison profile counts as this pack.

### R28.3 — Look-ahead on imagined games

| Field | Content |
|---|---|
| Outcome | A `lookahead` policy that tries its moves to the end of its turn before it chooses. |
| Priority | Approved by the maintainer with R28, right after the reader. The first comparison does not wait for it. |
| Prerequisites | [R28.2](#r282--card-reader). |
| Scope | Build a playable game from one `Observation`, beside the engine. Visible cards keep their place, and so do hidden cards that the seat has looked at. The policy's own RNG draws the others from the designs seen in this game, and also from the registered designs while fewer than four cards of that kind are visible. On the seat's own turn with an empty stack, try each different offer on the same imagined games. The reader plays every seat there and makes all other choices. |
| Limits | Counted in games and commands, never in seconds: 4 games for each offer, 200 commands for each game, 64 games for each decision. |
| Deck lists | A second policy may know which cards the decks contain, for the highest difficulty level. An optional field of the view carries the list and is empty for every other seat. It never shows order or hands. |
| Non-goals | Choices with something on the stack, the turn of a rival, reinforcement learning, and a copy of the real game. |
| Acceptance: fidelity | With the true hidden cards restored by the test, the imagined game makes the same offers and continues identically for 80 commands, on the demo and on a test deck with every registered card. |
| Acceptance: secrecy | Two games that differ only in hidden cards give the same choice. The same seeds give the same game. |
| Acceptance: strength | In 500 paired games against `reader`, with new seeds, the lower end of the 95% interval is above 50%. If not, do not deliver the policy, and record the result. This is an exception to the rule that bot strength is not a gate, and it covers this task only. |
| Verify | The new tests, the published duels with time for each game, and both panels, which do not change. |
| Risks | Games are much slower: in a prototype, about 16 seconds of processor time with one look-ahead seat against 1.4 without. Each new zone or turn fact must join the imagined game, and the fidelity test shows when one is missing. |
| Complexity and evidence | L. One PR. Prototype: 64.0% ± 6.5 against the reader prototype in 200 games. |

### R18.1–3 + R18.6 — Failure injection and generated sequences

| Field | Content |
|---|---|
| Outcome | Batch runs stay trustworthy when a game fails, and tests reach states that no bot reaches. |
| Priority | Split from the batch runs by maintainer decision on 22 December 2026. The pilot does not wait for it. The 500-game comparison does. |
| Prerequisites | Met: the [batch runs](IMPL_STATUS.md#r1813-and-r186-batch-runs). |
| Scope | A small seeded generator of bounded command sequences that checks invariants beyond what a bot reaches, the failure cases below, and a higher command cap for batch runs. The generator also runs in the [night checks](CODE_QUALITY.md#night-checks), by maintainer decision on 28 December 2026. |
| Non-goals | Engine corrections. A defect found here gets its own candidate. |
| Acceptance: generated sequences | They check conservation, stale targets and subscriptions, priority and actor validity, once-only outcomes and progress. A failure saves its seed and commands so it can be replayed. |
| Higher cap | Added by maintainer decision on 23 December 2026. Batch runs and replay refuse more than 4,000 commands, so the comparison could not test its cap. With a higher cap, the 15 capped games of the [reference batch](IMPL_STATUS.md#r1813-and-r186-batch-runs) end and their traces replay. The fixed panel and the default cap stay at 4,000. |
| Failure cases | Inject a stall, an illegal command, a logical timeout and an altered trace. Classify referee no-progress as an engine error, and separate the observed reason from its diagnosis. Replay a selected failure without running the policy again. |
| Verify | New generator and failure tests, and the fixed panel. |
| Complexity and evidence | M. PR with the injected failures and one replayed generated failure. |

### Rulebook coverage check

| Field | Content |
|---|---|
| Outcome | A current list of where the engine differs from the rulebook, so the comparison states its limits. |
| Priority | Approved by the maintainer on 23 December 2026. The known differences come from single reviews. The only [rule-by-rule list](IMPL_STATUS.md#historical-rule-by-rule-assessment) predates most of the engine. |
| Prerequisites | None. It can start at any time. It comes before the [rules corrections](#rules-corrections-before-the-first-comparison), because it may add some, and must end before the first comparison. |
| Scope | Check each rule of the [extended rulebook](https://foursouls.com/rules/extended-rulebook/) against code and tests. Mark it as followed, different, or not needed by any registered card. Replace the historical list with the result. Until then that list keeps statements that are no longer true, for example that attack rolls are not stack items or that the top of the monster deck cannot be attacked. Lines still to check, numbered as in [`41db251`](https://github.com/alepiaz/FourSouls/blob/41db2519a6c172da8c6fc9b1dceb703c2294fce8/IMPL_STATUS.md): 937 and following, 1084, 1112, 1310, 1312, 1313, 1391, 1512, 1526, 1557, 1740, 1743, 1746, 1749, 1755, 1760, 1782, 1783 and 1786. They are not corrected one by one, by maintainer decision on 24 December 2026. |
| Non-goals | Engine corrections, solitaire and co-op rules, and other expansions. |
| Acceptance | Each rule has a citation and a test or code link. Each difference has an owner in [Open follow-ups](#open-follow-ups) or a stated reason to accept it. The maintainer decides which ones block the comparison. |
| Verify | Working links and anchors. |
| Complexity and evidence | M. Documentation PR. |

### Rules corrections before the first comparison

| Field | Content |
|---|---|
| Outcome | The engine follows the rulebook in the known places where it does not, so a comparison measures the real game. |
| Priority | Scheduled by maintainer decision on 22 December 2026. Before, these items had no place in the order. |
| Prerequisites | None in the engine. Each correction needs its rule citation, and a ruling where the text is unclear. |
| Scope | The rows marked **Rules change** in [Open follow-ups](#open-follow-ups), under their original owners. The [end-of-turn discard](IMPL_STATUS.md#r234-end-of-turn-discard) came first and is completed. Proposed order: a fair choice of the first player, actions between a death trigger and its rewards, the game as damage source, the player-count filter at setup, the mandatory extra attack, and Bony. By maintainer decision on 27 December 2026, two more belong here: who claims a bonus soul when two players qualify at the same time, and Cain going first, which goes with the choice of the first player. With the player-count filter and the effect of Sleight of Hand, they complete six designs. The [coverage check](#rulebook-coverage-check) may add more. |
| Non-goals | New cards, and parity refactors in the same candidate. |
| Acceptance | Each correction has a public-command test that failed before it, covers the wrong actor and an invalid choice, and explains every seeded change in the panel. Recapture the replay baseline only with that explanation. |
| Verify | The new tests, then the [delivery checks](#definition-of-done). |
| Risks | They touch the stack, setup and turn end, which are shared surfaces. Run one at a time. |
| Complexity and evidence | L as a line. One candidate for each correction. |

### R19 — Comparison profile

| Field | Content |
|---|---|
| Outcome | A versioned profile of [complete](#definition-of-done) cards from one edition, which the `reader` policy can play. |
| Priority | Approved by the maintainer on 23 December 2026. The comparison needs this profile, and no task built it. |
| Prerequisites | Met for the list. The [game profiles](IMPL_STATUS.md#r234-and-r18-game-profiles) exist. The [per-card record](IMPL_STATUS.md#r19-exposure-pilot) is delivered. The check of the bot also needs the [card reader](#r282--card-reader). |
| Current state | The demo mixes editions and has three treasure designs. The Base Game V2 designs with public tests are mostly Trinkets, curses, monsters, events and treasures. The [first card pack](EFFECT_INVENTORY.md#r26-card-pack-1) completed twelve loot designs and four characters with their starting items. |
| Scope | Propose the exact list of cards and copies, and wait for the maintainer's approval. Complete the designs that are missing, under the rules of [R26](#r26--next-base-game-v2-increments). Check the list against the unread effects of [R28.2](#r282--card-reader), including monster abilities. Each package adds the readings that its cards need, with their agreement tests. |
| Non-goals | The full Base V2 catalog, a change to the default demo, and bot strength as a requirement. |
| Acceptance | The maintainer has approved the list, and every design in it is complete. Whole seeded games end without errors and replay. The [per-card record](IMPL_STATUS.md#r19-exposure-pilot), repeated on this profile, shows which cards are used, and each card that never is has a stated reason. |
| Verify | The public tests of each card, a seeded batch on the profile, and both panels. |
| Risks | The missing designs may be the largest part of the work. New readings change `reader` only, so the second panel does not move. |
| Complexity and evidence | M to L. The approved list, then one PR for each package. |

### R19.1–3 + R19.6 — First controlled comparison

| Field | Content |
|---|---|
| Outcome | One reproducible 500-game comparison with stated uncertainty. |
| Priority | First direct attempt at the project's question. |
| Prerequisites | Met: the [exposure pilot](IMPL_STATUS.md#r19-exposure-pilot). Still needed: 144 complete designs, as the [card coverage](IMPL_STATUS.md#r26-card-coverage) counts them, the failure cases of the batch runs, the [rules corrections](#rules-corrections-before-the-first-comparison), the [coverage check](#rulebook-coverage-check) and the [comparison profile](#r19--comparison-profile). |
| Profile | Not the mixed-edition demo. Use the comparison profile, which is closer to the real game. It is labelled as partial until [Base V2 closes](#r26--base-game-v2-closure). |
| Scope | Run paired seeds with reversed seats. Fix the intervention, comparator, legal profile, policy, outcome and estimand before running. State also the smallest effect that the planned number of games can show, and plan more games if it is larger than the effect sought. Added by the maintainer on 27 December 2026: with 500 independent games, the 95% interval of a win rate is about ±4.4 points, and one card may move it less. If [R28.3](#r283--look-ahead-on-imagined-games) is merged, the protocol may repeat the comparison with `lookahead` as a second policy. |
| Non-goals | Reinforcement learning, bot strength as a release gate, and general claims about a card. |
| Acceptance | Publish the protocol, wins, losses, ties, caps and errors, the seat split, uncertainty per pair, and sensitivity to caps and errors. A second run reproduces the totals. The old plan's 55% target stays an experiment, not a pass mark. |
| Risks | Ownership follows from winning as much as it causes it, so correlation is not evidence of strength. Paired seeds reduce variance but do not match later draws once commands differ. Comparing two bots is a different question from comparing a card. |
| Verify | Rerun the published protocol from its revision, profile, seeds and policies. |
| Complexity and evidence | M. Versioned protocol and aggregates. |

### Re-evaluation after the first comparison

| Field | Content |
|---|---|
| Outcome | A second answer to "what is missing?", now with the first measured result. |
| Priority | Requested by the maintainer on 28 December 2026, at a turning point: the project has tried its main question once, and the rooms have not started. |
| Prerequisites | The [first controlled comparison](#r1913--r196--first-controlled-comparison) is published. |
| Scope | As in the [first re-evaluation](#re-evaluation-before-the-bot-work). Start from what the comparison could and could not show. Decide whether rooms, stronger bots, more cards or another idea for the final project comes next. |
| Non-goals | Those of the first re-evaluation. |
| Acceptance | That of the first re-evaluation. In addition, the maintainer has confirmed or changed the place of each entry of NEXT and [LATER](#later) that follows from the comparison. |
| Verify | The roadmap check, and the maintainer's approval of the changed order. |
| Risks | One comparison is weak evidence for a change of direction. State its uncertainty beside each decision. |
| Complexity and evidence | S. The decisions, in this roadmap. |

### R22.2 and R22.5 — Room deck and first room cards

| Field | Content |
|---|---|
| Outcome | A game can use the optional room deck, and a first set of room cards works end to end. |
| Priority | Brought into scope by the maintainer on 22 December 2026. It follows the game profiles, because a profile must say whether a game uses rooms. It does not block Base V2. |
| Prerequisites | Met for R22.2: the game profiles are delivered. R22.5 needs R22.2. |
| Source | [Setup, Room Cards and The End Phase](https://foursouls.com/rules/extended-rulebook/#setup) in the rulebook. The official card search lists 68 current room cards, 61 of them from Requiem (22 December 2026). |
| Scope of R22.2 | A fourth deck with its discard, and one room slot filled at setup. The topmost room is public, in play and controlled by the game. The slot refills like the other slots. Only the active player may activate a room, and "you" on a room means the active player. After the hand limit in the end phase, if a monster died that turn, the active player may discard a room. |
| Scope of R22.5 | A small first pack with at least one static, one triggered and one activated room. Candidates to check: Blessing of Greed, Samson's Blessing and Slot Machine. The [R26 selection rule](#r26--next-base-game-v2-increments) applies, and the maintainer chooses before coding. |
| Non-goals | Rooms that can be attacked (Gus, Daily Run), player-against-player rooms (Battle Royale), other expansion cards, and the solitaire and co-op rules. The default demo stays without rooms. |
| Deliverables | A room definition and loader, the deck, discard and slot, the end-phase choice, the room area in the seat's view and in the CLI, and an inventory section for rooms that is separate from the 287 designs. |
| Acceptance: off | With no room deck, setup, commands, events, digests and the fixed panel match the parent for every seed. |
| Acceptance: on | Every room is in one place and replay matches. A non-active seat cannot activate a room, and a rejected command changes nothing. The end-phase choice appears only after a monster died, belongs to the active player and can be declined. The slot refills once, and an empty deck recycles its discard. |
| Acceptance: other cards | Cards that name each deck or let a player choose a deck, such as Potato Peeler, Sack Head and XII. The Hanged Man, include the room deck only when the game uses it. |
| Verify | New public-command tests at two and four seats, `python -m pytest tests/acceptance/test_deck_recycling.py tests/unit/test_scenario.py`, then the [delivery checks](#definition-of-done). |
| Risks | It touches setup, zones and the end phase, which are shared surfaces, so run it alone on them. The end-phase choice comes right after the [hand-limit choice](IMPL_STATUS.md#r234-end-of-turn-discard). |
| Complexity and evidence | L for R22.2, S to L for each pack. One PR for the deck, then one for each pack. |

### R26 — Next Base Game V2 increments

| Field | Content |
|---|---|
| Outcome | More [complete](#definition-of-done) designs, each closed end to end. |
| Priority | Continuous lane on track B, in parallel with the numbered tasks. At least one package in every three items of NEXT, through the card packs in the order. The [first](IMPL_STATUS.md#r26-card-pack-1) is delivered. Chest identity and group damage are delivered, so neither blocks a design. By maintainer decision on 24 December 2026, the basic loot and the characters that the [comparison profile](#r19--comparison-profile) needs come first. |
| Prerequisites | All other requirements of the chosen design are proven in code. The identity check used for the two [Chest printings](EFFECT_INVENTORY.md#r26-chest-variants) applies to every card, including the [46 designs without a destination](EFFECT_INVENTORY.md#base-game-v2-delivery-routing). |
| Selection rule | Count only designs whose other conditions are all met. On a tie, prefer the higher correctness risk, then a second user of the same capability, then the smaller surface. Propose the smallest coherent set and wait for the maintainer's choice before coding. |
| Non-goals | Default demo changes, a language that can express every card, and designs whose other needs are missing. |
| Goals | Set by the maintainer: 144 designs, half of the 287, before the [first comparison](#r1913--r196--first-controlled-comparison), and all 287 before the [graphical release](#r27610--graphical-beta-and-release). There are 122 now, and the [rules corrections](#rules-corrections-before-the-first-comparison) bring 6. So packs 4 and 5 need about 8 each for the first goal. |
| Deliverables | YAML definitions, the smallest shared primitive, public acceptance, updated inventory rows, and the design in the [card list](CODE_QUALITY.md#card-coverage). |
| Acceptance | One card end to end per capability, with costs, response, cancellation and an invalid case. In a card pack, every chosen design is [complete](#definition-of-done) and has these four tests. Test a second consumer before claiming reuse. |
| Complexity | XL as a line. Each package is S to L. |
| Verify | The card's public acceptance file, then the [delivery checks](#definition-of-done). |
| Evidence | What the tests of the card do not cover, recorded in the PR that registers it. |

**Capability order.** Checked against the [maps](EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) at `d594306`. PR #100 shipped the gain or loss of cents by one player and closed Curse of Greed. A capability not listed here follows the selection rule. That covers the single missing parts of Mom's Dead Hand, The Polaroid and There's Options, and the mandatory extra attack of Conquest, Envy and Portal, which stays under R23.4.

1. **A controller destination for `transfer_item`**, for Pay To Play and Contract From Below. The effect requires two bound targets today. Test control, the exact copy, counters, and both paid costs.
2. **The remaining cents parts:** theft, computed amounts, costs and an each-player selector. Most of these designs need another capability too, so apply the selection rule before choosing.
3. **Pile and slot variants.** The shared "one on top, the rest on the bottom" operation of IV. The Emperor, IX. The Hermit and XVIII. The Moon is [delivered](IMPL_STATUS.md#r26-card-pack-3).
4. **Item recharge, temporary player stats, and the damage-to-controller condition.**
5. **Group damage selectors**, unblocked by the [group-damage migrations](IMPL_STATUS.md#r24-and-r173-group-damage-diagnosis).
6. **Counters, "if you do", cancelling everything unresolved, and item-to-soul.** These come before the characters, which depend on their starting items.
7. **Characters**, then **copies** last.

### R20, R21, R22 and R25 — Residual card families

Continuous lane, in parallel with the numbered tasks. Finish the remaining cases without reopening the delivered providers. Each family is L and follows the R26 selection rule and fields above, plus the requirements below. Some cases need a capability from the [R26 order](#r26--next-base-game-v2-increments), which builds it once for every user:

- the damage-to-controller condition, for Guppy's Hairball and Swallowed Penny
- cancelling everything unresolved, for Broken Ankh, and item-to-soul, for Lost Soul

Curse of the Blind waits for the curse aura listed under R25. The other cases do not wait for each other.

| Family | Remaining work | Acceptance specific to the family |
|---|---|---|
| R20 Trinkets | **Broken Ankh:** a player would-die event, rolled prevention, and cancelling everything unresolved. **Counterfeit Penny:** the triggering player on `CoinsWouldBeGained`. **Guppy's Hairball:** damage-to-controller condition and a rolled partial prevention of 1, plus the untested Guppy tag on Trinkets. **Lost Soul:** turning an item into a soul, with a soul destination for a loot-origin card. **Swallowed Penny:** only the damage-to-controller condition, now that `gain_cents` exists. | Private look and public reveal stay distinct. Buried cards have no active subscriptions. A destroyed Trinket goes to loot discard. Lost Soul becomes exactly one soul. |
| R21 Interaction | Card-specific transfers, votes and payments still routed to R21 or R26. | Exchange is atomic and keeps counters. A stacked ability keeps its original controller. A tied vote destroys nothing. A failed cost changes nothing. Test an opponent's hand with different cards. |
| R22 Curses and souls | **Curse of the Blind:** a continuous aura whose source is a curse. A check of the three bonus souls against their whole text. | A curse fires for its new owner after a transfer. A bonus soul is claimed and retired once. |
| R25 Continuous effects | Add source kinds only for a real card, such as a curse aura or a monster static that depends on its own HP (Gemini, Larry Jr., Mask of Infamy). | The aura ends when its source leaves. Repeated queries never accumulate. |

R16 cards still waiting for effects: Battery Bum and The Bone, with their [requirements](EFFECT_INVENTORY.md#r1637-content-decisions). Uniform test hands and boards can hide a leak or a wrong target, so use distinct cards.

## LATER

Each item has an entry condition. Before starting one, expand it to the same fields as a NEXT milestone.

### R26 — Base Game V2 closure

XL. **Enter when** the needed families, open rulings and profiles are done.

- **Deliver** an exact manifest, characters with their starting items, the Eden and Cain setup exceptions, and selection by player count and options.
- **Designs.** Each of the 287 has a matching edition-specific definition, normal setup or entry, every required ability and a repeatable normal-play test. R26 owns every residual case in the [370-row index](EFFECT_INVENTORY.md#audit-row-routing), even where an earlier feature shipped.
- **Entries.** Verify the 20 provisional IDs and reconcile the 53 extra copies to reach 340 physical entries before filters. Reject missing, duplicate and unknown IDs.
- **Matches.** Mixed V2 decks pass victory, cap, replay and conservation checks.
- **Accounting.** Report registered, demo-wired, partial, complete, physical entries and open rulings separately. These sets overlap. A primitive, a fixture or a documentation change adds no credit.
- **Scope.** Every blocking ruling is closed. A design needed only at three or more players, such as Monster Manual or Razor Blade, still counts. Leaving one out needs maintainer approval. Rooms have [their own lane](#r222-and-r225--room-deck-and-first-room-cards) and do not count towards the 287. Other expansion cards stay outside.

### R17.1 and R17.2 — All-human table options

L. **Enter when** the maintainer prioritizes them. Timing and replay are ready. The maintainer requested table talk and undo on 18 December 2026. These two apply only when **every seat is human**. Tables with a CPU or AI seat, diagnostics and simulations keep explicit passing, no undo and unchanged traces.

**Table-talk priority (R17.1).** After an action, the priority holder chooses one option:

- **Resolve** records `PassPriority` for each remaining seat in turn order until the top entry resolves. With an empty stack it reads **Close window / continue**.
- **Give priority to** takes every seat that asked aloud. Priority goes to the first in turn order, and the seats before it pass. The list always shows every other seat, so it reveals nothing about hidden hands.

Skipped seats get no handoff, so the mode relies on fair play. It is a presentation shortcut and submits only offered commands, so commands, events and replay match explicit passing. Stop at a pending decision, a new stack entry, game end, or wherever a pass is not offered. Keep it out of the engine rules and CPU policies.

*Test* two to four seats with a non-first active seat, an off-turn request, two simultaneous requests, nested responses, the empty-stack label, a pending decision, and one table with a CPU seat.

**Optional passing (R17.1).** A person lets the client pass for them in the windows where they do not want to respond. **Enter when** a graphical client with a response timer exists ([R27.8](#r27610--graphical-beta-and-release)). On 24 December 2026 the maintainer decided not to build it for the CLI, which keeps asking at every window where a response is possible. A game against a bot does not show what people need against each other, and correct play comes before a shortcut that adds complexity. A preference must submit only the offered `PassPriority` of its own seat, be checked again at each window, stop for mandatory choices, and be revocable. It is not limited to all-human tables.

**Undo (R17.2).** **u undo** joins back, inspect and quit in the CLI. One undo takes back the last table action: the chosen command and every pass recorded after it, including table-talk and forced passes. Repeating it goes further back.

- Rebuild the game from its profile and seed by replaying the remaining commands, and check the rebuilt digest. Do not reverse state in place.
- Refuse to undo a command that rolled, drew, revealed or shuffled, because the same seed would repeat a known outcome.
- Undone commands leave the trace. Clear the private view and hand the terminal to the seat that was acting.

*Test* undo after an action, after a Resolve or Give priority batch, repeated undo, nothing to undo, refusal at a roll, draw, reveal and shuffle, equal digests, conservation, and the same outcome when the same command is chosen again.

### R27 — Tutorial

L. **Enter when** the graphical alpha is done. Requested by the maintainer on 22 December 2026.

- **Deliver** a guided first game for someone who does not know the rules: turn, loot, purchase, attack, priority and souls.
- Use a fixed profile and seed with the normal engine and offered commands. The tutorial adds no rules.
- Each step cites the rule it teaches. The player can skip or leave at any time.

*Test* the whole guided game from start to end, a wrong action at each step, and leaving in the middle.

### R17.3 and R27 — Languages

L. **Enter when** the maintainer gives it a place in the order. The [texts of the client](IMPL_STATUS.md#r273-5-texts-of-the-cards-and-of-the-page) already come from keys. The technology is [chosen](docs/GUI_TECHNOLOGY.md#decision). Requested by the maintainer on 22 December 2026.

- **Deliver** the interface in English, Italian and Spanish, for the CLI and the graphical client.
- Keep each language in its own file. Adding a language means adding one file, with no code change.
- A missing text falls back to English, and a check lists missing or unused keys.
- Convert the [decision prompts](IMPL_STATUS.md#r173-damage-targets-chosen-modes-and-decision-prompts) too. Today they are English sentences written in [engine code](foursouls/engine/decision_prompts.py). Added by the maintainer on 24 December 2026.
- Convert the texts of the offered actions, written in [actions.py](foursouls/engine/actions.py), and the CLI texts that are still in its code: menus, board rows and setup. The maintainer left the action texts to this task on 27 December 2026. The events, the card sentences and the page already read [en.json](foursouls/text/en.json).
- The language never reaches the engine: commands, events, traces and digests are identical in every language.
- Card names and card text stay in English until a translation source and its rights are approved.

*Test* complete files for the three languages, plurals and values inside sentences, long labels, and one seeded game with equal digests in each language.

### R18.4–5 and R19.4–5 — Performance and variants

M. **Enter when** correctness contracts are stable and there is a measurable question.

- Add a larger, versioned correctness panel beside the fixed 20 seeds and the [second panel](IMPL_STATUS.md#second-panel-with-the-scoring-bot). Choose seeds that exercise long games, other starting seats and policies, short piles, decisions and known failures. Publish the composition and cap rationale first. It adds to card acceptance and never replaces it.
- Million-game runs and multiprocessing belong here. The first comparison does not need them: at the [measured speed](IMPL_STATUS.md#r1813-and-r186-batch-runs), 500 games take about 16 minutes in one process with the combat bot and about 7 with the scoring bot, and shards can run side by side.
- Measure on controlled hardware, log settings and profiles. Adopt only measured gains with identical outcomes and digests.

### R19 — Expected card value in cents

XL, split into the three steps below. **Enter when** the [first controlled comparison](#r1913--r196--first-controlled-comparison) is published. Requested by the maintainer on 23 December 2026.

**Goal.** Give every card a value in one unit, where A Penny! (`b2-a_penny`) is worth 1¢. The idea comes from expected goals (xG) in football: estimate what a card should be worth in a situation, then compare it with what the card produced.

- **Working definition,** which the study must test: a card is worth the number of cents that would raise its owner's chance of winning by the same amount.
- **Record.** For each card, save the expected value, the value produced, the sample size and the uncertainty, split by situation, for example turn, cents and souls. Each value names its profile, bot and number of seats, because it can change with them. Build on the [per-card record](IMPL_STATUS.md#r19-exposure-pilot).
- **Method.** Compare games with and without the card on paired seeds. A win rate among the games where the card appeared is not enough, because owning cards also follows from winning. A [paper on Magic drafts](https://arxiv.org/abs/2604.18314) explains why such win rates can be heavily biased, even though players find them useful. A ranking built from correlation alone stays [out of scope](#out-of-scope).
- **Bot prices are not evidence.** The [scoring bot](IMPL_STATUS.md#r19-scoring-policy) already uses prices in cents, such as 10 for a purchase. They are assumptions and never show what a card is worth.

The steps, in order:

1. **Loot and treasure items.**
2. **Monsters and events,** after [deciding](#decisions) whose value is measured and how to count rewards, souls and the risk of death.
3. **Rooms,** after [R22.5](#r222-and-r225--room-deck-and-first-room-cards). A room affects the whole table for a variable time, so "no single number is meaningful" is a valid result.

*Test* that A Penny! gives 1¢ and 2 Cents! gives 2¢ within the stated uncertainty, or explain the gap, for example by the loot play they use. A second run reproduces the values. Recording changes no command, event or digest.

### R19 — Learned and language-model bots

XL, split by bot. **Enter when** the [first controlled comparison](#r1913--r196--first-controlled-comparison) is published. Requested by the maintainer on 23 December 2026.

**Goal.** Stronger bots, as separate deliveries in this order: a learned evaluation bot, then one driven by a language model (LLM). The Monte Carlo bot is [R28.4](#r284--longer-look-ahead). Both bots here read only their seat's `Observation` and choose only among the offered commands.

- **Learned evaluation.** A simple statistical model, such as a regression, estimates the chance of winning from what the seat can see. The bot picks the command that raises it most. Train the model on recorded batch games and test it on games it has not seen. Save its version and a reference to its training data. The same seed and model give the same game.
- **Limit of the learned model.** It may support the [card values](#r19--expected-card-value-in-cents), but its estimates come from correlation, so on their own they are not evidence of a card's value.
- **LLM.** Its answers are not reproducible, so save the model version, the prompt and every choice, and replay from the saved commands without calling the model. An invalid answer falls back to the scoring bot and is counted. This bot is optional and stays out of CI and the panels. It has a cost limit per game, and API keys never enter the repository or the traces.
- **Options, only if a measured need appears.** Tune the scoring bot's prices by playing variants against each other, as a cheap baseline. Calculate dice outcomes exactly for short decisions such as attacks, as a component of another bot. Tuned prices are not evidence of a card's value either.
- **Reinforcement learning** stays [out of scope](#out-of-scope). The learned bot trains on recorded games of existing bots, not by playing against itself.

**Exit.** Compare each bot with the scoring bot on paired seeds with reversed seats. Publish the result and the cost per decision, even if the bot is weaker. Then repeat the card values with the strongest reproducible bot, to see which ones depend on the bot.

### R28.4 — Longer look-ahead

XL. This is the Monte Carlo bot. Split it before it starts. **Enter when** [R28.3](#r283--look-ahead-on-imagined-games) is merged and a measured case shows that the end of the turn is too early to stop. Approved by the maintainer with R28 on 23 December 2026.

- Try answers while something is on the stack. The imagined game must then rebuild the stack and its pending choices.
- Look through the turn of a rival. A prototype with 4 games for each offer won 42% ± 15 of 52 games against `scoring`, so it needs more games or a better value at the end.
- Reuse the imagined games of R28.3, without a second simulator. Hidden cards still come from what the seat can know, never from a copy of the real game. The policy keeps its own seeded RNG and a budget counted in simulations, not in time, so the same seed gives the same game.
- Measure the cost first. One full game takes [about a second](IMPL_STATUS.md#r19-scoring-policy) today with the scoring bot, so consider short simulations that end with the estimate of the [learned model](#r19--learned-and-language-model-bots), if it exists by then.

**Exit.** Compare it with `scoring` and `lookahead` on paired seeds with reversed seats. Publish the result and the cost per decision, even if the bot is weaker.

### R27.1–5 — Graphical alpha

L. **Enter when** a stable profile exists and the human value is confirmed. The [first playable table](IMPL_STATUS.md#r273-5-whole-game-in-the-page) is delivered. It needs no full catalog. Licence checks may start earlier. The [prototype](IMPL_STATUS.md#r271-local-web-client) sets the layout, and [what comes from the reference](docs/GUI_TECHNOLOGY.md#what-to-take-from-the-reference) is decided. Full task wording is in the [previous roadmap][prev-r27].

| Task | Must deliver |
|---|---|
| First step: browser test in CI | Moved to the [look of the table](#r272--r273--look-of-the-table) by the maintainer on 28 December 2026. Delivered there: a test that [plays whole games in the page](IMPL_STATUS.md#r272-3-the-browser-test-of-the-page) with a real browser, by keyboard. Added by the maintainer on 27 December 2026. It runs at night on `main`, not on every PR (maintainer decision, 29 December 2026). |
| R27.1 Foundation | Delivered with the [prototype](IMPL_STATUS.md#r271-local-web-client): a local web page, without new dependencies. No rules, hidden state, RNG or mutable `Game` in the client. |
| R27.2 Artwork | The [look of the table](#r272--r273--look-of-the-table) delivers the images from a folder of the user. Still open: the images of the cards of other editions, which the maintainer left for a future version on 29 December 2026, the right image when a card has several printings, and a permission check before any image is bundled. Never render a hidden face from privileged state. |
| R27.3 Board | The [look of the table](#r272--r273--look-of-the-table) delivers the background and the layout. Still open: all public zones and own hand, driven by offered engine actions, with stable identity and stale-selection handling. Basic keys, and the available, unavailable, charged and exhausted states with an icon or text as well as colour. |
| R27.4 Human against AI | Delivered for [one human against one AI](IMPL_STATUS.md#r273-5-whole-game-in-the-page), from setup to victory without the CLI. Still open: more AI seats. Both use the same viewer. AI pacing changes neither RNG nor priority. |
| R27.5 Stack and decisions | An always visible stack with one readable sentence per entry, its targets, dice and windows, and a short history of what resolved. Active player, priority holder and decision owner stay distinct. |

**Exit.** The same commands as the CLI, no private leak, and startup still works without the GUI. Without artwork rights, distribute no artwork.

### R27.6–10 — Graphical beta and release

XL. **Enter when** the alpha is done and effect feedback, accessibility and configuration are ready. Difficulty labels also need R19 results. The release also needs R18.6 replay, the complete R26 profile and tested packaging. Full task wording is in the [previous roadmap][prev-r27].

| Task | Must deliver |
|---|---|
| R27.6 Card states | Beyond the basic states of R27.3: selected, targeted and affected states with icons or text as well as colour. Eternal state, counters, modifiers and their durations. No hidden effect sources. |
| R27.7 Usability | Inspection, tooltips, target links, animations, full history, complete keyboard use, reduced motion and colour-independent cues. Skipping animation changes no outcome. |
| R27.8 Match setup | Profile, seats, policies and pacing. The page already asks for a name and a seed. Continue a game from the same [file](IMPL_STATUS.md#r17-and-r186-save-and-resume) as the CLI, and save at the end of every turn in the same way. An optional response timer, off by default, added by the maintainer on 24 December 2026: when it runs out, the client submits the offered `PassPriority` of that seat, and never answers a mandatory choice. The clock stays in the client, so the engine and replay never read it. Label incomplete profiles. Difficulty labels need measured behaviour (R19). Only the highest level may know the deck lists ([R28.3](#r283--look-ahead-on-imagined-games)). |
| R27.9 Replay tools | Step through R18.6 traces, find a divergence and export a bug report. Privileged views stay separate, and the AI is not run again. |
| R27.10 Release | Complete Base V2 profile, packaging and licences checked, platform instructions, automated and manual UI acceptance. |

**Exit.** A person completes local games against AI without the CLI. Cover purchase, attack, off-turn response, pending die, cancellation, invalid target, recharge, delegated choice and modifier expiry. Traces and digests are identical with animations on, off and headless. Headless installs contain no GUI dependency. A failing engine rule returns to its original owner. A client workaround never completes a card.

### CI 6b — `src/` layout

L. **Enter when** 6a and 1c are done **and** a documented benefit justifies the move. One atomic PR moves `foursouls` and `agents` and aligns setuptools, package data, Pyright, tests, scripts, helpers and the quality runner. Editable install and wheel pass, thresholds stay equivalent, fingerprints change only by path, and the panel matches for every seed.

### Four Souls Rebalanced — Feasibility study

XL. **Enter when** the [R27.10 release](#r27610--graphical-beta-and-release) is done and [card values](#r19--expected-card-value-in-cents) exist with at least two different bots. Requested by the maintainer on 23 December 2026. It has no milestone ID, like the Engineering quality tasks.

**Goal.** At the very end of the project, use the collected statistics to decide whether a rebalanced version of Four Souls is worth making.

- **Deliver first** a report for the maintainer's decision: which cards or rules are out of line, by how much and with what uncertainty. "Change nothing" is a valid outcome.
- **If the maintainer approves,** propose small changes to the text or numbers of single cards, or to single gameplay rules. Each has its evidence and expected effect, and is tested alone before being combined.
- **Official cards and rules stay unchanged.** Variants use the existing loaders and rulesets, with their own IDs and profile. They never count towards the 287 designs and are never presented as official.
- **Publishing** it outside the repository needs a rights check and a separate decision.

*Test* each change on new seeds, not those that revealed the problem, and check its effect on other cards. Add games between people, because statistics do not measure fun.

## OUT OF SCOPE

These create no work until a concrete case and maintainer approval exist:

- Expansion cards other than [rooms](#r222-and-r225--room-deck-and-first-room-cards), online multiplayer and reinforcement learning.
- An engine rewrite, a new rules framework, a second CI system and unmeasured optimization.
- Publishing artwork or packages without rights or a separate decision.
- A causal card ranking built from correlation alone.
- Reserved optional slots: R14.5, R15.6–7, R16.5–6, R17.4–5, R20.4–5 and R21.4–5. R18.4–5 and R19.4–5 follow their LATER entry condition.

## Dependency map and critical path

```mermaid
flowchart LR
  CP[R19: comparison profile] --> C[R19: 500-game comparison]
  FI[R18: failure injection] --> C
  RF[Rules corrections] --> C
  AU[Rulebook coverage check] --> C
  AU -.may add corrections.-> RF

  V1[R28.1: table facts in the view] --> KR[R28.2: card reader]
  KR --> CP
  KR --> LA[R28.3: look-ahead]
  LA -.second policy.-> C
  LA --> LL[R28.4: longer look-ahead]

  I[R26: increments] --> F[R20-R22, R25: residual families]
  I --> Z[R26: Base V2 closure]
  I -.144 designs.-> C
  G[R26: group-damage designs] --> Z
  F --> Z

  RD[R22.2: room deck] --> RC[R22.5: room cards]

  LT[R27.2-3: look of the table] --> E1[Re-evaluation 1]
  E1 -.may add entries.-> V1
  C --> E2[Re-evaluation 2]
  E2 -.may add entries.-> RD
  LT --> GA[R27.1-5: alpha]
  GA --> GB[R27.6-8: beta]
  GA --> TU[R27: tutorial]
  LG[R17.3 + R27: languages]
  GB --> GR[R27.9-10: release]
  C -.difficulty labels.-> GB
  LA -.highest difficulty level.-> GB
  Z --> GR

  C --> CV[R19: card values]
  C --> SB[R19: stronger bots]
  RC -.rooms step.-> CV
  CV --> RB[Rebalanced: feasibility study]
  SB --> RB
  GR --> RB
```

| Goal | Critical path | Free to run in parallel |
|---|---|---|
| First comparison | R28.1 → R28.2 → comparison profile → comparison. The comparison also needs failure injection, the rules corrections, the rulebook coverage check and 144 complete designs | R28.3, the rules corrections, the coverage check, and the list and missing cards of the comparison profile. No GUI or full catalog is needed. |
| Base V2 release | Identity per design → missing contracts → entry and public proof → full reconciliation and profile matches | Copy mapping, rulings and group-damage cards |
| Rooms | Room deck → room cards | Choosing the first pack |
| Package | Delivered. Only 6b is left, if justified | None |
| Client | Look of the table → alpha, which needs a stable profile → beta → release with R18.6, R26 and packaging | Licence checks |
| Card values and rebalancing | Comparison → card values and stronger bots → feasibility study, which also needs the R27 release. The rooms step of the card values needs the room cards | Card values and stronger bots, once the comparison is published |

This is an order of dependencies, not a time estimate. Delivered foundations (the replay baseline, the game profiles, the batch runs, the scoring policy, the exposure pilot, the first three card packs, the card coverage, the trial deck, the faster checks, the verified package, the second panel, the purchase declaration, the end-of-turn discard, the damage targets and decision prompts, save and resume, the graphical prototype, the first playable table, Chest identity, the group-damage migrations, R15, R16, R17.6, R20.1, R21.1–3, R22.1, R23.1–3, R24, R25) are left out of the graph.

## Engineering quality and CI/CD

Python 3.12 is the only supported and tested interpreter since [PR #84](https://github.com/alepiaz/FourSouls/pull/84). Older 3.11 and 3.12 comparisons are historical. The [technical reference](docs/PYTEST_CICD_ROADMAP.md) keeps procedures and measurements. The step names below are local to that plan and are not milestone IDs.

| Step | Status | Result, or exit still owed |
|---|---|---|
| 1a Strict configuration | Done, [#66](https://github.com/alepiaz/FourSouls/pull/66) | Unknown markers and bad keys fail. |
| 1b Empty parameters | Done, [#67](https://github.com/alepiaz/FourSouls/pull/67) | An empty parameter set fails at collection. |
| 1c `importlib` mode | Done, [#68](https://github.com/alepiaz/FourSouls/pull/68) | Test helpers resolve locally and in CI. |
| 2a Shared setup fixture | Done, [#69](https://github.com/alepiaz/FourSouls/pull/69) | Each test builds its own state. |
| 2b Scope and teardown | Done without a code change, [#120](https://github.com/alepiaz/FourSouls/pull/120) | Every test gets its own state and RNG. [Evidence](docs/PYTEST_CICD_ROADMAP.md#esito-del-passo-2b) |
| 3a Case names | Done, [#70](https://github.com/alepiaz/FourSouls/pull/70) | One readable ID per case for the chosen group. |
| 3b Verified duplication | Done, [#71](https://github.com/alepiaz/FourSouls/pull/71) | Merge cases only when setup, action and assertions match. |
| 4a Local smoke | Done, [#72](https://github.com/alepiaz/FourSouls/pull/72) | `python -m pytest -m smoke` selects 3 tests. |
| 4b Smoke in CI | Decided, [#73](https://github.com/alepiaz/FourSouls/pull/73) | Smoke stays local. No dedicated CI step. |
| 5a Random order | Done as a manual experiment, [#74](https://github.com/alepiaz/FourSouls/pull/74) | Pytest seeds 104729 and 130363 passed. They are not game seeds. |
| 5b Parallel run | Done as a manual experiment, [#75](https://github.com/alepiaz/FourSouls/pull/75) | On 3.12 with 1,050 cases: 3.65 s serial against 3.13 s with two workers plus 0.63 s to install. With 1,851 cases: about 40 s against 25 s plus 0.5–1.0 s. |
| 5c Decision | Decided, [#76](https://github.com/alepiaz/FourSouls/pull/76). Coverage pass done, [#127](https://github.com/alepiaz/FourSouls/pull/127) | Serial stays the reference in the Tests job. The coverage pass of the quality job uses two workers and saves about a minute. Both experiments start by hand. [Evidence](docs/PYTEST_CICD_ROADMAP.md#esito-del-passaggio-di-copertura-in-parallelo) |
| 5d Faster checks on every PR | Done, [#136](https://github.com/alepiaz/FourSouls/pull/136) | The fixed panel has a job of its own. Over five runs, the median of the slowest job fell from 194 s to 139 s. Four workers for the coverage pass were tried and not adopted. [Evidence](docs/PYTEST_CICD_ROADMAP.md#esito-del-passo-5d) |
| 5e Early stop on a static failure | Done, [#147](https://github.com/alepiaz/FourSouls/pull/147) | A verification that fails a static check stops its tests and panel, in about 45 s. Checks and thresholds do not change. [Evidence](docs/PYTEST_CICD_ROADMAP.md#esito-del-passo-5e) |
| 6a Wheel test | Done, [#122](https://github.com/alepiaz/FourSouls/pull/122) | The wheel is built, installed and played outside the checkout on every PR and on `main`. [Evidence](docs/PYTEST_CICD_ROADMAP.md#esito-dei-passi-6a-e-6c) |
| 6b `src/` layout | **Deferred**, [LATER](#ci-6b--src-layout) | Needs a documented benefit. 6a and 1c are done. |
| 6c Verified artifact | Done, [#122](https://github.com/alepiaz/FourSouls/pull/122) | CI uploads the wheel that it tested, and a second job checks the hash after download. [Evidence](docs/PYTEST_CICD_ROADMAP.md#esito-dei-passi-6a-e-6c) |

**Measured again on 24 December 2026.** Installing xdist no longer cancels what two workers save. The Tests job was then seldom the one a PR waited for, so the maintainer reopened 5c only for the coverage pass, which now uses two workers. Decision 4b stands. [Times of the suite](docs/PYTEST_CICD_ROADMAP.md#nuova-misura-del-24-dicembre-2026), [times with coverage](docs/PYTEST_CICD_ROADMAP.md#esito-del-passaggio-di-copertura-in-parallelo)

**Controls to keep.** Changing any of these needs a stated reason in the PR and maintainer approval:

- The full serial suite, the fixed panel and the second panel on every PR to `main`.
- The engineering quality ratchet, with coverage floors, complexity limits and fingerprints.
- The dependency audit and the Git history secret scan.
- Smoke as a local shortcut only. It never replaces the suite.
- Random order and xdist as manual experiments. The one exception is the coverage pass of the quality job, which uses [two workers](docs/PYTEST_CICD_ROADMAP.md#esito-del-passaggio-di-copertura-in-parallelo).
- [Mutation review](CODE_QUALITY.md#mutation-review) and the other [night checks](CODE_QUALITY.md#night-checks) as separate checks, which run on `main` and never hold back a PR. The suite only checks that the mutation targets still match the code.

## Open decisions and risks

### Decisions

| Question | Owner and gate |
|---|---|
| Which obligation is consumed when several restricted and unrestricted attack grants fit one declaration, and what if none is legal? | R23.4, before Portal, Conquest, Envy or Ambush!. Test several grants, optionality, cancellation and a forced end. |
| Does Ambush! grant two more deck attacks, or two in total? | R23.4 ruling, before the card. |
| At what stage and amount do Dople, Evil Twin and Rage Creep duplicate damage, and how are linked instances prevented? | R24, before these cards. Test two seats, both neighbours and shields, with no recursive copy. |
| What happens when a deck and its discard cannot supply a full draw and the card does not say? | R20, before the first card that needs it. |
| Who claims a bonus soul when two players qualify at the same time? | R22, in the [rules corrections](#rules-corrections-before-the-first-comparison). The three bonus souls count as complete only after it. |
| Does an "enters play" ability of the starting room trigger during setup, and does it resolve before the first turn? | R22.2, before a room such as Dice Room 1. The rulebook does not say. |
| Who are the attacker and defender in Satan!'s text? | R26, before the card. |
| Whose value is measured for a monster, an event or a room? | R19, before step 2 of the [card values](#r19--expected-card-value-in-cents). Decide also how to count rewards, souls and the risk of death. |

For other per-card ambiguities the audit row records the dispute. Add the official citation and a test that tells the readings apart. Unresolved designs stay out of the count of complete cards.

**Settled ruling (R24, 22 December 2026).** When one ability damages each monster and each player, as Mama Mega does, the monsters take their damage before the players. The rulebook settles the order inside each half but not between them. The maintainer followed its rule for "each player and each monster dies", which puts monsters first.

**Settled ruling (R25.4).** A cancelled attack roll does not use up "first attack roll". Count finalized attack rolls per roller each turn, including misses. A reroll keeps the original roll's identity.

**Settled decision (R28, 23 December 2026).** The [rulebook](https://foursouls.com/rules/extended-rulebook/) does not say whether players may know which cards the decks contain. A bot imagines hidden cards from those it has seen. Only the highest difficulty level may know the deck lists, and never their order or a rival's hand.

**Settled decisions (R26, 27 December 2026).** Conjoined Fatty is a Base Game V2 design, because it has an [official page](https://foursouls.com/cards/b2-conjoined_fatty/) of that set. A 3+ player card counts as complete only when setup removes it from a game of two. A character counts only when its starting item is complete too. Mega Fatty, Keeper Head and Scolex counted before their text named the kind of damage. Since the [second card pack](IMPL_STATUS.md#r26-card-pack-2) they react only to combat damage.

### Risks

| Risk | Signal | Response |
|---|---|---|
| Incompatible replay | Divergence at setup or at a command | R18 blocks the change that caused it, keeps the first difference and compares state, events, legal actions and configuration. Never recompute the expected value. |
| Hidden information leak | A private source enters `DamageOutcome.used`, or an unauthorized seat can tell two secret states apart | R17 checks serialization, logs and legal actions before that source is enabled. |
| Wrong denominator | One name with several keys, or a 3+ card counted as missing at two seats | R26 separates design status from profile inclusion. |
| Biased inference | No use of the card, a large seat gap or many caps. The combat bot reaches the cap in [23 games of 100](IMPL_STATUS.md#r1813-and-r186-batch-runs) | R19 publishes exposure and denominators, and fixes unit, precision and censoring rules in advance. |
| Growing debt | More complexity in `run_seed`, or new imports from the CLI | R18 checks the [baseline](CODE_QUALITY.md) and extracts only the changed path. |
| Conflicting work | `main`, an open PR or a delivery checkpoint disagree | Stop before writing and reconcile. |

A conservation or privacy defect stops the affected path until it is fixed.

### Open follow-ups

Items kept from earlier reviews. None blocks NOW. Display and test items can join a PR that already opens the same file. **Rules changes**, marked below, need their own candidate and a panel comparison, because they can change seeded traces.

| Owner | Item |
|---|---|
| CI | The coverage job is now usually the slowest of a PR, and the suite grows. Look at it again when the median of that job is above 180 s in at least five runs. Splitting the coverage pass over two jobs needs a third one that joins the results before the ratchet. [Measurements](docs/PYTEST_CICD_ROADMAP.md#esito-del-passo-5d) |
| R17.3 | `DamageOutcome.used` is not filtered to public sources. All current sources are public. |
| R17.3 | Hand-card and soul target labels carry no copy number, so equal copies give duplicate menu entries ([actions.py](foursouls/engine/actions.py)). |
| R17.3 | The label scan matches only `(slot N`, `[slot N`, `slot 0` and `#N`. Extend it or narrow the claim. Its sample also predates the "added" damage wording ([test](tests/acceptance/test_viewer_cli.py)). |
| R17.3 | Debug shows no physical copy ID for a source that has left the board ([render.py](foursouls/cli/render.py)). |
| R17.3 | The CLI text can say "A roll was cancelled" without naming its owner. It happens when the attacker falls to 0 HP with the attack roll on the stack and the roll is cancelled after the next choice. Rare, with or without bots ([app.py](foursouls/cli/app.py)). |
| R17.3 | The CLI still says "decline" for every refusal, "provisional miss" for a roll, and technical lines such as "pushed to stack". The page has sentences for all of them ([story.py](foursouls/gui/story.py), [choices.py](foursouls/gui/choices.py)). |
| R17.3 | The combat preview does not show when a shield expires. |
| R17.3 | Two people with the same name stop the CLI setup with an error, instead of a new question ([app.py](foursouls/cli/app.py)). |
| R17.3 | The hand discard in printed sequences records display names in its event payload. No production card uses it yet. |
| R18 | A batch or scenario file does not always name the code that made it. In a game installed from the wheel, the revision is `unavailable`, or the commit of any repository that contains the environment ([diagnostics.py](foursouls/diagnostics.py)). [Saved games](IMPL_STATUS.md#r17-and-r186-save-and-resume) use a fingerprint of the files instead. |
| R19 | The scoring bot's [description](IMPL_STATUS.md#r19-scoring-policy) of damage from its own cards leaves out two parts of the price. Damage that does not kill a monster counts as 1 cent, and on a rival's turn the rewards of a killed monster count as a loss. |
| R19 | The combat preview that the [scoring bot](agents/scoring_bot.py) and the CLI read leaves out the bonus of the attacker's items, such as Meat!. With it a waiting 2 can hit, and they still count a miss. The page reads `combat_forecast`, which has it. Moving the bot to it changes its games. |
| R19 | No test covers a rival's attack roll that hits on all six faces, which the [scoring bot](agents/scoring_bot.py) must not reroll. Current behavior is correct. |
| R20 | The rejection snapshot in the [Trinket tests](tests/acceptance/test_r20_trinket_pack.py) omits shop and monster slots. |
| R20 | Moving a card to the bottom with Cain's Eye emits no public event. The same goes for the player who gets a curse, a curse that leaves with its controller, the card that recharges, the owner of a destroyed soul, and the cards that change hands with Chaos or Incubus. So the page cannot tell them, or gives only the rule of the card. |
| R22 | **Rules change.** When two players qualify for the same bonus soul at the same time, the engine stops with an error ([bonus_souls.py](foursouls/engine/bonus_souls.py)). No game with the registered cards is known to reach it. |
| R22 | Tests do not show a transferred curse firing on its new owner's turn, or an opponent's view of a mixed hand during Curse of Amnesia. |
| R22 | Not reachable through public commands yet: Curse of Pain's source leaving while its trigger waits, two copies of one curse, and a control change between trigger and resolution. |
| R23.4 | **Rules change.** The mandatory unrestricted extra attack is not implemented. Test Portal against Monster Manual, an impossible forced grant with forced end of turn, and several grants at once. |
| R23.4 | **Rules change.** The first seat always starts. The rulebook gives the first turn to the saddest player, or to a random one, and Cain's card gives it to its player. Choose fairly in new CLI games. The fixed panel and `mixed-edition-demo` keep their first seat and RNG order. |
| R24 | **Rules change.** The rulebook makes the game the source of "take damage". Several events and monsters record the card instead. Add a game-sourced primitive before a card reads that source. |
| R24 | `PlayerDied` names the attacked monster also when something else kills the attacker, such as a bomb. The CLI then gives the wrong cause, while the page reads the damage. A fix changes the recorded events. |
| R24 | A player at 0 HP still takes damage, but none is marked (rulebook, Damage). `DamageOutcome.committed` reports the full amount instead of zero. Keep `DamageDealt`, because the player did take damage. |
| R24 | **Rules change.** No player can act between a death trigger resolving and the rewards. An added slot left empty by an empty supply is not refilled later. |
| R24 and R26 | Wizoob lacks a test for a changed soul area and for a cancelled trigger. Holy Dinga lacks healing tests during pending, prevented and committed death. |
| R26 | Attack Fly and Mulliboil have no official page. They stay in the demo decks for now. |
| R26 | **Rules change.** Who would take damage chooses the order of the effects that prevent it. With a shield for up to 2 damage the game asks. Once that shield is used up, the rest of the same damage follows the old order without a question. Without such a shield, a shield for a whole instance, such as Yum Heart's, still applies before a Soul Heart without a question. |
| R26 | **Rules change.** Bony (Four Souls+ V2) triggers on attacks against any monster. By the same rule it should react only to attacks against itself. Check also a roll of 1 against the rulebook: the damage of that same miss stays 1, although Bony's bonus resolves before it. |
| R26 | **Rules change.** Setup has no player-count filter, so a two-player layout keeps 3+ player cards. Razor Blade and Remote Detonator are the two in the game. |
| R26 | A monster definition whose `roll_branches` holds an empty branch is rejected with a bare `AttributeError` that does not name the face ([monsters.py](foursouls/cards/monsters.py)). |
| R26 | Title audit for all implemented cards, including "Swarm Of Flies", "Xl Floor!" and the mixed-demo printings. |
| R26 | Covering a roll-trigger pack monster is tested at unit level only. No registered card grants an extra turn, so Famine's interaction uses a queued one. |
| R27.7 | Left for later by the maintainer on 29 December 2026: turning off the single-key shortcuts of the page. |
| R27.7 | Left for later by the maintainer on 29 December 2026: the text of a card and the lines of the story as a screen reader hears them. |
| R27.7 | Left for later by the maintainer on 29 December 2026: the page in a narrow or a zoomed window. |
| R27.7 | Found by the accessibility audit of the cards and the players, and not fixed there: the page has many Tab stops, the box of details cannot be reached with the pointer, there is no level-one heading during play, the error of the seed is not tied to its field, the first key during a story only ends it, and the text has a fixed size in pixels. |
| R27.5 | For a heal or a bonus until the end of the turn, the page gives the rule of the ability and not the new number, because no event holds it. |
| R27.5 | A played loot card that has a target, such as Bomb!, does not show it on the stack until its damage is there. So neither the stack nor the Pass button names it, in the page and in the CLI. |

## Definition of Done

A candidate is done when every applicable line has evidence on its exact SHA.

**Behaviour**

- [ ] Real YAML where practical, through `setup_game()`, `Game.get_legal_actions()` and actor-bound `Game.step()`.
- [ ] Valid command, wrong actor, invalid or stale choice, and cancellation where legal. A rejected command leaves state, passes and RNG unchanged.
- [ ] Event order, costs, prevention and once-only outcomes match the official text. Deviations are declared with a citation.
- [ ] Every physical card is in one place, and listeners register and retire once.
- [ ] Other seats learn nothing new. States that differ only in secrets look the same to them.
- [ ] Replay reproduces commands, events and final state.

**Checks** (Python 3.12 with the `dev` and `quality` extras)

```bash
python scripts/quality.py
python -m foursouls.diagnostics --output diagnostic-report
python -m foursouls.diagnostics --panel scoring --output scoring-report
git diff --check
```

- [ ] The quality runner passes. Its coverage pass counts as the full suite.
- [ ] For gameplay or simulation, both panels are compared with their parent for every seed. Explain each intended change, update the [expected values](IMPL_STATUS.md#expected-values-of-the-fixed-panel) in the same PR, and investigate any error, cap or divergence.
- [ ] The CLI is exercised when interaction changes.
- [ ] The full diff is reviewed with [CODE_REVIEW.md](CODE_REVIEW.md), with a disposition for each critical finding.
- [ ] CI passes on the PR head. Local and CI results are reported separately.

**Complete card.** A design is complete when it is in the game with the data of its edition and public-command tests cover its printed abilities. A known difference from the official text keeps it out of the count. The PR that registers the card records what its tests do not cover. The [card list](CODE_QUALITY.md#card-coverage) names every design that counts, with its tests. The maintainer chooses the cards and settles unclear texts, but does not certify each card (maintainer decision of 27 December 2026). No test layer replaces another: unit, integration, printed-card acceptance, invariants, fixed seeds and research each prove a different thing.

**Documentation-only PRs** need `git diff --check`, working links and anchors, no non-documentation change, and CI.

## Roadmap maintenance and agent handoff

**Before starting**

1. Read [AGENTS.md](AGENTS.md). Check `main` and open PRs. The `delivery-state` branch on `origin` holds the coordination journal and shows whether another session owns a delivery. If you use the delivery plugin, also read its private checkpoint.
2. Take the first open NOW task whose prerequisites pass. If none is available, take the highest NEXT task that does not cross a dependency. The continuous lanes at the end of NEXT run in parallel and are not in that order.
3. Look for its exit evidence in code and tests. **If it is already met, update the documents instead of building it again.**
4. If a prerequisite fails, record the first failing case and suspend only what depends on it.
5. Work on a dedicated branch. Never push to `main` or merge without authorization.

**Ask the maintainer when**

- a new ID, a different order, a wider scope or a changed quality threshold is needed
- the rulebook and the printed card leave a ruling open
- a card selection or a default-demo change is due
- publishing outside the repository, or committing generated evidence, is proposed

**Record for each delivery, in the PR description:** task ID, source, base and head SHA, commands with results, local and CI status, deviations and the next blocker.

**After each PR**

- Update only the documents that own the changed facts, in the same PR.
- Move a task only when all its exit criteria have evidence, and keep one line with the PR in the [roadmap history](docs/ROADMAP_HISTORY.md), which is the traceability table for finished work. Remove finished detail from the queue. Git keeps it.
- **Never leave NOW without an open task.** When a PR closes the last one, first review the whole roadmap for tasks to split, changes of direction, big gaps and priority. Then discuss the findings with the maintainer: which wanted tasks or milestones are missing, and what to remove or reorder. Then the same PR adds what was approved and moves the first NEXT item whose prerequisites pass into NOW, with `**Status:** ready`. This follows the existing order, so it needs no separate approval (maintainer directive, 22 December 2026).
- If a test contradicts a closed item, reopen the smallest failing case.
- Refresh the baseline table when its values change.
- Do not start a second queue in another document. The [Four Online Souls study](docs/research/four-online-souls/README.md) stays historical research. What the client takes from it is decided in the [technology document](docs/GUI_TECHNOLOGY.md#what-to-take-from-the-reference).

## Historical milestone traceability

Rows with work that is still open. Finished work is in the [roadmap history](docs/ROADMAP_HISTORY.md), which you do not need to pick or build a task.

Dispositions: **Retained**, **Modified**, **Split**, **Consolidated**, **Deferred**, **Superseded**. Older detail is in the [previous roadmap][prev] and in Git.

| Original initiative | Disposition | Where it is now |
|---|---|---|
| R17.1 table talk, R17.2 undo and optional passing | Split. All three deferred | [LATER](#r171-and-r172--all-human-table-options) |
| Human-playability integration and manual CLI follow-up | P0 and P1 completed through #30, #33–#42 and #78–#81. P2 deferred | [Original criteria][prev-cli], LATER |
| R18 statistics pipeline | Split into baseline, profiles, batch, failure injection and performance. The first three are completed | [NEXT](#r1813--r186--failure-injection-and-generated-sequences), [LATER](#r1845-and-r1945--performance-and-variants) |
| R19 heuristic bot and comparison | Modified: scoring policy, exposure pilot, comparison profile, then the comparison. The first two are completed. Card reading moved to R28 | [Counts](IMPL_STATUS.md#r19-exposure-pilot), [NEXT](#r19--comparison-profile) |
| R20 Trinkets | Five completed in [#82](https://github.com/alepiaz/FourSouls/pull/82). Five retained | [NEXT](#r20-r21-r22-and-r25--residual-card-families) |
| R22 curses | Amnesia, Pain and Loss completed in [#85](https://github.com/alepiaz/FourSouls/pull/85), Greed on [#100](https://github.com/alepiaz/FourSouls/pull/100). The Blind retained | NEXT |
| R22.2 and R22.5 rooms | Modified: back in scope by maintainer decision on 22 December 2026, as an optional deck outside Base V2 | [NEXT](#r222-and-r225--room-deck-and-first-room-cards) |
| R23.4 timing | Completed for scheduling, setup and combat, [#26](https://github.com/alepiaz/FourSouls/pull/26) and [#30](https://github.com/alepiaz/FourSouls/pull/30). Purchase declaration completed, [#129](https://github.com/alepiaz/FourSouls/pull/129). Hand-limit choice completed, [#130](https://github.com/alepiaz/FourSouls/pull/130). The mandatory extra attack and the obligation ruling retained | [Follow-ups](#open-follow-ups), [decisions](#decisions) |
| Seven designs not ready, and Monster Manual | Retained. Chest (loot) completed, Pay To Play and Contract From Below first in NEXT, the others under the selection rule | [Readiness list](EFFECT_INVENTORY.md#other-designs) |
| R26 closure exit | Retained | [LATER](#r26--base-game-v2-closure) |
| R27 graphical client | Retained as alpha, beta and release. The interaction prototype moved ahead of the alpha and is completed. The first playable table was split from the alpha and is completed. The look of the table was split from it too and is planned | [Evidence](IMPL_STATUS.md#r273-5-whole-game-in-the-page), [NEXT](#r272--r273--look-of-the-table), [LATER](#r2715--graphical-alpha) |
| R28 card reading and look-ahead | New, with the maintainer's approval. Split into R28.1–R28.3 in NEXT and R28.4 in LATER. The hand-written turn plan of the draft was dropped, because R28.3 covers it | [NEXT](#r281--table-facts-in-the-view), [LATER](#r284--longer-look-ahead) |
| Engineering findings table | Superseded. The engine findings went to R17 and R20–R25, now delivered. Replay and research gaps stay under R18 and R19, group damage is completed | [Previous table][prev-find] |
| Test layers, regression gate and audit accounting | Consolidated. Generated command sequences moved to R18 | [Definition of Done](#definition-of-done), [generated sequences](#r1813--r186--failure-injection-and-generated-sequences), R26 closure |
| Open rules and assumptions | Retained | [Decisions](#decisions) |
| Pytest and CI/CD plan, steps 1a–6c | Consolidated for status and order. 6c modified to follow 6a | [CI table](#engineering-quality-and-cicd) |

[prev]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md
[prev-cli]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#manual-cli-follow-up-and-acceptance
[prev-r27]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-27--player-vs-ai-interactive-graphical-client
[prev-find]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#verification-of-engineering-findings-and-release-acceptance
