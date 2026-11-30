# Development history and maturity

| Date in 2026 | Documented progression | What the evidence supports |
|---|---|---|
| 19 Jun | Four Souls+ V2; copies, co-op teams, threshold and round variation; rollback repairs | Group play and rule variants early. Earlier launch date remains unknown. [E4](SOURCE_EVIDENCE.md) |
| 7 Aug | Spanish and French, effect selection in card text, cooldown and Discord, Gold Box beta | Community localization, beta recruiting, and Requiem took longer than expected. [E5](SOURCE_EVIDENCE.md) |
| 26 Aug | Gold Box, Portuguese, UI icons, quit fix | Public acknowledgment of a reliability issue and tester contributions. [E6](SOURCE_EVIDENCE.md) |
| 15 Sep | Spectating and room preview, filtered deck editing, revised cheat interface, Requiem beta | Beta-to-release staging plus improvements in scenario creation and sharing. [E7](SOURCE_EVIDENCE.md) |
| 23 Oct | Requiem release, 269 additions reported, mobile controls and ending screen | Feature slice includes rules and UI work. In-game bug reports include game data according to developers. [E8](SOURCE_EVIDENCE.md) |
| 30 Nov | Live sample across sets | Core paths in this investigation worked. About still gave a base-only description. [E1](SOURCE_EVIDENCE.md) |

**Documented historical issues.** June acknowledged unreliable rollback and an intended fix. One user reported intermittent missing card artwork across Chrome and Firefox, developers reported similar feedback and discussed caching. Their artwork processing description said that converting official PNGs to 1024-pixel WebP reduced their measured total from 376 MiB to 24 MiB. Those are historical developer-reported sizes. Current download size and caching effectiveness were not measured. August acknowledged quitting failures, and October acknowledged missing victory closure. [E4, E6, E8](SOURCE_EVIDENCE.md)

**Inferred methodology.** Public milestones show expansion slices, successive beta stages and feedback-driven revisions. In-game context is a practical defect triage mechanism. Nothing here establishes CI, automated regression strategy, branching policy, release automation or recurring internal code defects. A successful rollback in November validates one current path, with no causal link to a particular June fix. No public commit-level architecture history was discovered.
