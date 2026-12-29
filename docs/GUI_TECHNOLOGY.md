# Technology for the graphical client

Comparison for the R27.1 prototype, measured on 24 December 2026 on Windows 11 with Python 3.12.16. Scores go from 1 (poor) to 5 (good) and are a judgement. The evidence next to each one is what was measured or tried.

## Decision

On 24 December 2026 the maintainer chose the **local web page**. It is the start of the client. The PySide6 scene was discarded and is not in the repository.

## Options

- **Local web page.** The Python engine runs on the player's computer and serves one page to the browser there. The browser only draws. It uses the standard library alone.
- **PySide6** 6.12.1, the Qt widgets, from the `PySide6-Essentials` package.
- **pygame-ce** 2.5.9, a drawing and input library for games.

| | Local web page | PySide6 | pygame-ce |
|---|---|---|---|
| **Interaction** | **5.** The whole scene works from the keyboard in Edge. Buttons, focus, names for screen readers, wrapping text and scrolling come with the browser. | **4.** The same scene works from the keyboard. Buttons have a role and a name that Qt gives to screen readers. Rows of cards do not wrap by themselves. | **2.** It has no button or other control, and its type stubs never mention accessibility. Focus, wrapping, scrolling and names would be our own code. |
| **Portability** | **5.** Any system with Python and a browser. Tried by hand only on Windows with Edge; the night test plays it in Chromium on Linux. | **4.** Packages for Windows, macOS 14 or later, and Linux with glibc 2.34 or later (x86-64). Tried only on Windows. | **5.** Packages for Windows, macOS 10.13 or later, and Linux with glibc 2.17 or later. Not tried. |
| **Testability** | **4.** pytest checks the scene, the session and the real server without a browser. The script of the page needs a browser: a test plays it in one every night, not on a PR. | **4.** Qt can run without a screen, so a test can press the real buttons. CI would have to install Qt. | **2.** It can run without a screen, but a test sees only pixels and coordinates. |
| **Package** | **5.** No new dependency. Three small page files join the wheel. | **2.** An 82 MB download for Windows that takes 217 MB on disk. LGPL. The [package check](../CODE_QUALITY.md#package-check) imports every module, so it fails without Qt until it learns to skip that one. | **4.** A 10 MB download for Windows that takes 23 MB on disk. LGPL. |

`pip-audit` found no known vulnerability in PySide6-Essentials, shiboken6 or pygame-ce.

## Prototypes

The web page and PySide6 were built. **pygame-ce was left out** because the scene must work from the keyboard and give every control a readable name, and pygame-ce offers neither.

Both drew the same [scene](../foursouls/gui/scene.py), which is text computed from one seat's `Observation`, and sent the number of an offered action to the same [session](../foursouls/gui/session.py). They differed only in how they drew.

## Costs of each choice

- **Web page.** A local server is a door that must stay closed. It listens on `127.0.0.1` only, refuses other origins and host names, and binds each link to a seat with a secret. Closing the tab does not stop the game, which ends in the terminal. Browsers can differ.
- **PySide6.** The large download, a second kind of installation to explain and test, and the LGPL terms when we distribute the game.

## What to take from the reference

The reference is [Four Online Souls](https://fouronlinesouls.net/), build `app.8IYTa3tA.js`, the same build as our [study](research/four-online-souls/README.md). It was observed on the live site, its own screenshots and its public client on 22 December 2026. Borrow layout and interaction ideas only. Its engine licence and artwork rights are unknown, so copy no code, images or fonts.

| In the reference | Here |
|---|---|
| Opponents at the top, shared board in the centre, own items and hand at the bottom. The board edge takes the active player's colour. | Same layout for two to four seats, with space for a room slot when the game uses rooms. Also name the active player, the priority holder and the acting seat in text. |
| The stack is always visible, with one sentence per entry and the resolve button below it. A side strip keeps what already resolved. | Same. Build the sentences from the typed stack entry, never from card text. |
| **Resolve** advances the table. Players talk to each other, and priority is not managed. | **Changed.** The button passes priority for its own seat and says so. The entry resolves only when every seat has passed. The [all-human shortcut](../ROADMAP.md#r171-and-r172--all-human-table-options) stays separate. |
| Fixed keys for resolve, end turn, purchase, attack, confirm and cancel. Digits appear only on the cards that can be chosen now. | Same idea, with our own keys. |
| Unavailable actions stay visible in grey, and a tooltip gives the reason. | Grey means the engine offers no such action. Show a reason only if the engine supplies one. The client never works it out. |
| A choice can be made on the board or from a list, with the number selected and the limits. | Same, driven by the pending decision. |
| Rollback, cheat tools, coin gifts and emotes. | Not in the alpha. Undo stays under R17.2 and scenario tools under R27.9. |
