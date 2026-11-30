# Technical architecture

**Confirmed client.** HTML declares an Astro island with `component-export="App"`, `client="load"`, an SSR marker and hashed component/renderer URLs. The component imports a shared module, references React's element/fragment symbols, invokes context and state hooks, and renders ordinary DOM elements. The observed board had no canvas. CSS and images carry much of the visual treatment. The install manifest is separate. This proves an Astro/React front end and PWA metadata. Deployment topology and offline runtime remain unknown. [E1–E3](SOURCE_EVIDENCE.md)

**Confirmed transport.** The client bundles Socket.IO/Engine.IO code, configures WebSocket transport, reconnect delays of 500 ms to 5 s and a 10 s connection timeout. Console logs show outgoing actions and incoming `on:room:changed`. Listeners include connection errors, disconnect, user assignment, broadcasts, room changes, quit and game-over events. Static code shows callback handling for 400 statuses and a branch for incomplete activation responses that carry options. Status handling belongs to the socket callback application contract. [E2](SOURCE_EVIDENCE.md)

**Confirmed action examples.** `declareAttack`, `attackRoll`, `resolve` and `rollback` are emitted without gameplay arguments in the excerpted UI handlers. `attackMonster` can carry the top-deck choice and a slot to cover. Hand activation sends a positional index, effect selection, target choices and hand type. The transport does not establish how the server binds positional choices to a particular instance or room revision. The bundle exposes save and load emits, and includes a browser local-storage adapter. Neither proves server database storage or snapshot format. [E2](SOURCE_EVIDENCE.md)

**Inferred authority.** Distinct commands, callback options/errors and subsequent inbound updates strongly support remote room arbitration and presentation state in the browser. The roll command carries no face, supporting remote determination of the observed roll. The client also provides input controls and local feedback. Room update payload granularity, complete validation, cross-session persistence and rules-engine internals remain unknown. Browser reconnection observation establishes the UX outcome for one active room. [E1–E2](SOURCE_EVIDENCE.md)

**Documented persistence boundary.** The privacy policy names browser storage of nickname, room ID for automatic rejoin after refresh and user ID for associating actions with the player. It describes server-side processing for room synchronization and says rooms are deleted after three hours of inactivity or when the host leaves. Anonymized game records are reportedly archived indefinitely for diagnosis, separately from submitted bug report data, which has a stated six-month maximum. Storage engine, save encoding, archive contents and outcomes across service restarts remain unknown. [E13](SOURCE_EVIDENCE.md)

```mermaid
flowchart LR
  Browser["Astro shell / React board"]
  Socket["Browser Socket.IO client"]
  Room["Remote room service (inferred boundary)"]
  Rules["Validation, state and RNG internals (unknown)"]
  Browser -->|UI actions| Socket
  Socket -->|WebSocket emits| Room
  Room -->|acknowledgments and room updates| Socket
  Socket -->|render and prompts| Browser
  Room -.-> Rules
```

```mermaid
sequenceDiagram
  actor User as Controlled seat
  participant UI as React board
  participant Room as Remote room boundary
  User->>UI: Declare and choose Nerve Ending
  UI->>Room: declareAttack, then attackMonster
  Room-->>UI: Room updates
  User->>UI: Roll
  UI->>Room: attackRoll()
  Room-->>UI: Attack Roll, face 4
  User->>UI: Resolve
  UI->>Room: resolve()
  Room-->>UI: Pending 1 damage
  User->>UI: Resolve, then Rollback
  UI->>Room: resolve(), then rollback()
  Room-->>UI: Restore pending damage and HP 4
```

**Unknown.** Server language/framework, DB, snapshot implementation, hosting operator, scheduling, concurrency, observability and deployment pipeline. The presence of a vendor library or an error string in the bundle establishes only the inspected client artifact.
