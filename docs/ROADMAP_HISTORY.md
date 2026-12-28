# Roadmap history

Finished work, one line for each initiative with its pull requests. This file holds no open task, priority or order: the [roadmap](../ROADMAP.md) is the only source for those.

Dispositions: **Completed**, **Modified**, **Consolidated**, **Removed**, **Superseded**. Completed work keeps its regression tests. Older detail is in the [previous roadmap][prev] and in Git.

| Original initiative | Disposition | Where it is now |
|---|---|---|
| Sprints 0–11 | Completed | [Status table][prev-status] and [sprint records](../changelogs/) |
| Sprint 12, characters and ability window | Completed | [Previous section][prev-s12] |
| Sprint 13, monster abilities. Its release R13.5 is Headless Horseman | Completed, [#4](https://github.com/alepiaz/FourSouls/pull/4) | [Previous section][prev-s13] |
| Sprint 13.5, ability architecture | Completed, [#5](https://github.com/alepiaz/FourSouls/pull/5) | [Previous section][prev-s135] |
| Sprint 14, cancellation | Completed, [#6](https://github.com/alepiaz/FourSouls/pull/6). R14.5 stays reserved | [Previous section][prev-s14] |
| Sprint 14.5, stabilization | Completed, [#3](https://github.com/alepiaz/FourSouls/pull/3) | [Previous section][prev-s145] |
| V2 Demo Pack | Completed, [#9](https://github.com/alepiaz/FourSouls/pull/9) | [Evidence](../IMPL_STATUS.md#demo-pack-diagnostic-results) |
| R15 dice | Completed, [#17](https://github.com/alepiaz/FourSouls/pull/17). R15.6–7 reserved | [Evidence](../IMPL_STATUS.md#r15-dice-on-stack-and-roll-control) |
| Engineering quality checkpoint | Completed, [#18](https://github.com/alepiaz/FourSouls/pull/18). Mutation repair split out | [Quality section](../ROADMAP.md#engineering-quality-and-cicd) |
| Engineering quality, expected panel digest | Completed, [#113](https://github.com/alepiaz/FourSouls/pull/113) | [Baseline](../ROADMAP.md#current-verified-baseline), [evidence](../IMPL_STATUS.md#expected-values-of-the-fixed-panel) |
| Engineering quality, second panel with the scoring bot | Completed, [#128](https://github.com/alepiaz/FourSouls/pull/128) | [Evidence](../IMPL_STATUS.md#second-panel-with-the-scoring-bot) |
| Engineering quality, mutation targets | Completed, [#119](https://github.com/alepiaz/FourSouls/pull/119) | [Mutation review](../CODE_QUALITY.md#mutation-review) |
| CI 2b and 5c, fixture scope and suite timing | Completed, [#120](https://github.com/alepiaz/FourSouls/pull/120): 2b closed without a code change, 5c measured again and reopened for the coverage pass only | [2b](PYTEST_CICD_ROADMAP.md#esito-del-passo-2b), [times](PYTEST_CICD_ROADMAP.md#nuova-misura-del-24-dicembre-2026) |
| CI 5c, parallel coverage pass | Completed, [#127](https://github.com/alepiaz/FourSouls/pull/127). The quality job uses two workers, with the same covered lines and branches | [Evidence](PYTEST_CICD_ROADMAP.md#esito-del-passaggio-di-copertura-in-parallelo) |
| CI 5d, faster checks on every PR | Completed, [#136](https://github.com/alepiaz/FourSouls/pull/136). The fixed panel runs in a job of its own, beside the suite | [Evidence](PYTEST_CICD_ROADMAP.md#esito-del-passo-5d) |
| CI 5e, early stop on a static failure | Completed, [#147](https://github.com/alepiaz/FourSouls/pull/147). A verification that fails a static check stops its tests and panel | [Evidence](PYTEST_CICD_ROADMAP.md#esito-del-passo-5e) |
| CI 6a and 6c, verified package | Completed, [#122](https://github.com/alepiaz/FourSouls/pull/122) | [Evidence](PYTEST_CICD_ROADMAP.md#esito-dei-passi-6a-e-6c), [package check](../CODE_QUALITY.md#package-check) |
| R16 metadata, sequences and cancellation | Completed, [#11](https://github.com/alepiaz/FourSouls/pull/11), [#15](https://github.com/alepiaz/FourSouls/pull/15), [#19](https://github.com/alepiaz/FourSouls/pull/19). R16.5–6 reserved | [Evidence](../IMPL_STATUS.md#r1637-cancellation-and-item-activation), Battery Bum and The Bone in NEXT |
| R17.1–3 viewer, menus and passing | Completed, [#23](https://github.com/alepiaz/FourSouls/pull/23), [#30](https://github.com/alepiaz/FourSouls/pull/30), [#42](https://github.com/alepiaz/FourSouls/pull/42) | [Evidence](../IMPL_STATUS.md#r17-early-viewer-and-cli-slice) |
| R17.3 names, labels, preview and damage outcome | Completed, [#78](https://github.com/alepiaz/FourSouls/pull/78)–[#81](https://github.com/alepiaz/FourSouls/pull/81). Review items split out | [Open follow-ups](../ROADMAP.md#open-follow-ups) |
| R17.3 note on area damage | Modified: from a display note to a rules investigation. Completed: diagnosis [#104](https://github.com/alepiaz/FourSouls/pull/104), Blank Rune [#105](https://github.com/alepiaz/FourSouls/pull/105), Mama Mega [#106](https://github.com/alepiaz/FourSouls/pull/106) | [Evidence](../IMPL_STATUS.md#r24-and-r173-group-damage-diagnosis) |
| R17.6 integrated CLI exit | Completed, [#47](https://github.com/alepiaz/FourSouls/pull/47) | [Evidence](../IMPL_STATUS.md#r176-integrated-cli-exit) |
| R17.3 damage targets, chosen modes and decision prompts | Completed, [#123](https://github.com/alepiaz/FourSouls/pull/123) | [Evidence](../IMPL_STATUS.md#r173-damage-targets-chosen-modes-and-decision-prompts) |
| R17 bot seats in the CLI | Completed, [#121](https://github.com/alepiaz/FourSouls/pull/121) | [Evidence](../IMPL_STATUS.md#r17-bot-seats-in-the-cli) |
| R17 automatic saves in the CLI | Completed, [#125](https://github.com/alepiaz/FourSouls/pull/125). Requested by the maintainer on 24 December 2026 and delivered before R27.1 | [Evidence](../IMPL_STATUS.md#r17-and-r186-save-and-resume) |
| R17 and R18.6 save and resume in the CLI | Completed, [#124](https://github.com/alepiaz/FourSouls/pull/124) | [Evidence](../IMPL_STATUS.md#r17-and-r186-save-and-resume) |
| R18.1–3 and R18.6 batch runs | Completed: runner, seeds, totals and merge [#111](https://github.com/alepiaz/FourSouls/pull/111), then the summary mode with its measurements [#112](https://github.com/alepiaz/FourSouls/pull/112) | [Evidence](../IMPL_STATUS.md#r1813-and-r186-batch-runs) |
| R23.4 starting coins and profile, with R18.1–3 and R18.6 | Completed: baseline [#102](https://github.com/alepiaz/FourSouls/pull/102), extraction [#109](https://github.com/alepiaz/FourSouls/pull/109), then the 3¢ profile and CLI default [#110](https://github.com/alepiaz/FourSouls/pull/110) | [Evidence](../IMPL_STATUS.md#r234-and-r18-game-profiles) |
| R23.4 purchase declaration | Completed, [#129](https://github.com/alepiaz/FourSouls/pull/129) | [Evidence](../IMPL_STATUS.md#r234-purchase-declaration) |
| R23.4 end-of-turn discard | Completed, [#130](https://github.com/alepiaz/FourSouls/pull/130) | [Evidence](../IMPL_STATUS.md#r234-end-of-turn-discard) |
| R18.6 and R23.4 replay compatibility baseline | Completed, [#102](https://github.com/alepiaz/FourSouls/pull/102) | [Baseline](../ROADMAP.md#current-verified-baseline), [replay test](../tests/unit/test_scenario.py) |
| R19 scoring policy | Completed, [#114](https://github.com/alepiaz/FourSouls/pull/114) | [Evidence](../IMPL_STATUS.md#r19-scoring-policy) |
| R19 exposure pilot | Completed, [#133](https://github.com/alepiaz/FourSouls/pull/133). Every card of the three decks of the 3¢ demo profile is met in 500 games, and every one with a use is used | [Protocol and counts](../IMPL_STATUS.md#r19-exposure-pilot) |
| R20.1, R20.2, R20.3 and R20.6 | Completed, [#12](https://github.com/alepiaz/FourSouls/pull/12), [#24](https://github.com/alepiaz/FourSouls/pull/24), [#48](https://github.com/alepiaz/FourSouls/pull/48)–[#50](https://github.com/alepiaz/FourSouls/pull/50) | [Evidence](../IMPL_STATUS.md#r201-movement-and-pile-operations) |
| R21.1–3 and R21.6 | Completed, [#51](https://github.com/alepiaz/FourSouls/pull/51)–[#54](https://github.com/alepiaz/FourSouls/pull/54) | [Evidence](../IMPL_STATUS.md#r213-base-game-v2-interaction-pack) |
| R22.1, R22.3, R22.4 and R22.6 | Completed, [#55](https://github.com/alepiaz/FourSouls/pull/55)–[#58](https://github.com/alepiaz/FourSouls/pull/58) | [Lifecycle tests](../tests/acceptance/test_curse_lifecycle.py), [bonus soul tests](../tests/acceptance/test_bonus_soul_claims.py) |
| R23.1–3, R23.5 and R23.6 | Completed, [#13](https://github.com/alepiaz/FourSouls/pull/13), [#14](https://github.com/alepiaz/FourSouls/pull/14), [#16](https://github.com/alepiaz/FourSouls/pull/16), [#21](https://github.com/alepiaz/FourSouls/pull/21), [#25](https://github.com/alepiaz/FourSouls/pull/25), [#41](https://github.com/alepiaz/FourSouls/pull/41) | [Timing](../IMPL_STATUS.md#r236-cross-window-timing) |
| R24.1–5 and Tasks groups 1–3 | Completed, [#27](https://github.com/alepiaz/FourSouls/pull/27), [#28](https://github.com/alepiaz/FourSouls/pull/28), [#33](https://github.com/alepiaz/FourSouls/pull/33)–[#36](https://github.com/alepiaz/FourSouls/pull/36), [#39](https://github.com/alepiaz/FourSouls/pull/39), [#40](https://github.com/alepiaz/FourSouls/pull/40) | [Evidence](../IMPL_STATUS.md#r245-integrated-combat-and-death-scenarios) |
| R26 packs A, B and C | Completed and certified, [#86](https://github.com/alepiaz/FourSouls/pull/86), [#90](https://github.com/alepiaz/FourSouls/pull/90), [#92](https://github.com/alepiaz/FourSouls/pull/92) | [Inventory](../EFFECT_INVENTORY.md#r26-roll-trigger-monster-pack) |
| R26 ready designs A, B and C | Completed and certified, [#94](https://github.com/alepiaz/FourSouls/pull/94), [#96](https://github.com/alepiaz/FourSouls/pull/96), [#98](https://github.com/alepiaz/FourSouls/pull/98). All 20 eligible designs used | [Inventory](../EFFECT_INVENTORY.md#r26-ready-designs-pack-a) |
| R26 cents pack | Completed and certified, [#100](https://github.com/alepiaz/FourSouls/pull/100) | [Inventory](../EFFECT_INVENTORY.md#r26-cents-pack) |
| R26 card pack 1 | Completed, [#134](https://github.com/alepiaz/FourSouls/pull/134): 20 designs, with the correction of Soul Heart | [Inventory](../EFFECT_INVENTORY.md#r26-card-pack-1) |
| R26 card pack 2 | Completed: Eve, The Curse and Sleight of Hand [#140](https://github.com/alepiaz/FourSouls/pull/140), then Boom Fly, Dinga and Cursed Chest, with the combat damage of Mega Fatty, Keeper Head and Scolex [#141](https://github.com/alepiaz/FourSouls/pull/141) | [Inventory](../EFFECT_INVENTORY.md#r26-card-pack-2) |
| R26 card pack 3 | Completed: Guppy's Head, Guppy's Paw, V. The Hierophant, Tarot Cloth and Boomerang [#142](https://github.com/alepiaz/FourSouls/pull/142), then IV. The Emperor, IX. The Hermit and XVIII. The Moon [#145](https://github.com/alepiaz/FourSouls/pull/145) | [Inventory](../EFFECT_INVENTORY.md#r26-card-pack-3) |
| R26 card coverage | Completed, [#138](https://github.com/alepiaz/FourSouls/pull/138): 108 of 287 designs, with a command and a check in CI | [Evidence](../IMPL_STATUS.md#r26-card-coverage), [how to change the list](../CODE_QUALITY.md#card-coverage) |
| R26 trial deck of complete cards | Completed, [#139](https://github.com/alepiaz/FourSouls/pull/139): `base-game-v2-trial`, chosen with a character in the CLI and in the page | [Evidence](../IMPL_STATUS.md#r26-trial-deck) |
| R25.1–5 and Stoney | Completed, [#45](https://github.com/alepiaz/FourSouls/pull/45), [#59](https://github.com/alepiaz/FourSouls/pull/59)–[#63](https://github.com/alepiaz/FourSouls/pull/63). Stoney checked in the card coverage | [Previous section][prev-r25] |
| R26 fixed-reward pack and I. The Magician | Completed, [#43](https://github.com/alepiaz/FourSouls/pull/43), [#44](https://github.com/alepiaz/FourSouls/pull/44). Checked in the card coverage | [Inventory](../EFFECT_INVENTORY.md#r26-fixed-reward-monster-pack) |
| Replay baseline | Completed, [#102](https://github.com/alepiaz/FourSouls/pull/102) | [Baseline](../ROADMAP.md#current-verified-baseline) |
| R26 Chest variant and identity | Completed and certified, [#103](https://github.com/alepiaz/FourSouls/pull/103) | [Inventory](../EFFECT_INVENTORY.md#r26-chest-variants) |
| Routing of 241 designs | Consolidated in the inventory. 46 unrouted IDs added | [Routing](../EFFECT_INVENTORY.md#base-game-v2-delivery-routing) |
| R26 maps by missing capability | Consolidated in the inventory. Order stays in the roadmap | [Maps](../EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) |
| R27.3–5 first playable table | Completed: readable card texts and text keys [#131](https://github.com/alepiaz/FourSouls/pull/131), then the whole game in the page [#132](https://github.com/alepiaz/FourSouls/pull/132) | [Texts](../IMPL_STATUS.md#r273-5-texts-of-the-cards-and-of-the-page), [whole game](../IMPL_STATUS.md#r273-5-whole-game-in-the-page) |
| R27.1 graphical interaction prototype | Completed, [#126](https://github.com/alepiaz/FourSouls/pull/126). The maintainer chose the local web page on 24 December 2026, and the PySide6 scene was discarded | [Comparison](GUI_TECHNOLOGY.md), [evidence](../IMPL_STATUS.md#r271-local-web-client) |
| Shared execution contracts and migration choice | Consolidated in IMPL_STATUS | [Contracts](../IMPL_STATUS.md#shared-execution-contracts) |
| Dependency order and graph | Superseded | [Dependency map](../ROADMAP.md#dependency-map-and-critical-path), [previous graph][prev-dep] |
| Status snapshots of 28 and 30 November | Removed as current status | [Baseline](../ROADMAP.md#current-verified-baseline), [old snapshot][prev-snap] |

[prev]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md
[prev-status]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#status-at-a-glance
[prev-snap]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#historical-main-status-snapshot
[prev-s12]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-12--character-stats-and-ability-window
[prev-s13]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-13--monster-abilities--expansion-pack
[prev-s135]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-135--ability-architecture-refactoring
[prev-s14]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-14--combat-miss-on-stack--cancel
[prev-s145]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-145--stabilization--integration
[prev-r25]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-25--continuous-effects--static-ability-layer
[prev-dep]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#dependency-order
