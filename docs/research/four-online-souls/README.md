# Four Online Souls engineering investigation

30 November 2026 · External browser build `app.8IYTa3tA.js` · FourSouls main `0cb58e5db5fd4f32c379e608965e36c8a6307aad`

Four Online Souls is a playable fan-made browser adaptation for people sharing an online table. A live guest match verified an automated room trigger, stacked attack rolls and damage, a loot response, rollback and same-browser recovery. The client uses an Astro-hydrated React UI and exchanges room commands over Socket.IO. Its About panel explicitly delegates priority coordination to players, which materially limits its usefulness as an oracle for timing and simultaneous responses.

The aspects most worth adapting are the board-based scenario tools, public history that identifies what actually resolved, and bug capture tied to the match. FourSouls already has useful foundations for a stronger engineering workflow through typed commands, explicit priority, seat-specific observations and deterministic traces. The proposed next investment is a portable scenario fixture and first-divergence workflow within R18.6, with R26 certification and an eventual R27.9 UI consuming it.

| Topic | File |
|---|---|
| Product and ecosystem | [Project overview](PROJECT_OVERVIEW.md), [development history](DEVELOPMENT_HISTORY.md) |
| Evidence and reproduction | [Source evidence](SOURCE_EVIDENCE.md), [black-box tests](BLACK_BOX_TESTS.md) |
| Architecture and rules | [Technical architecture](TECHNICAL_ARCHITECTURE.md), [card implementation](CARD_IMPLEMENTATION.md), [rules engine](RULES_ENGINE.md) |
| Human and engineering comparison | [UX](UX_ANALYSIS.md), [comparative analysis](COMPARATIVE_ANALYSIS.md) |
| Proposals and unknowns | [Engineering opportunities](ENGINEERING_OPPORTUNITIES.md), [roadmap proposal](ROADMAP_PROPOSAL.md), [open questions](OPEN_QUESTIONS.md) |
