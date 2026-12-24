# Technology for the graphical client

Comparison for [R27.1](../ROADMAP.md#r271--graphical-interaction-prototype), measured on 24 December 2026 on Windows 11 with Python 3.12.16. Scores go from 1 (poor) to 5 (good) and are a judgement. The evidence next to each one is what was measured or tried.

## Options

- **Local web page.** The Python engine runs on the player's computer and serves one page to the browser there. The browser only draws. It uses the standard library alone.
- **PySide6** 6.12.1, the Qt widgets, from the `PySide6-Essentials` package.
- **pygame-ce** 2.5.9, a drawing and input library for games.

| | Local web page | PySide6 | pygame-ce |
|---|---|---|---|
| **Interaction** | **5.** The whole scene works from the keyboard in Edge. Buttons, focus, names for screen readers, wrapping text and scrolling come with the browser. | **4.** The same scene works from the keyboard. Buttons have a role and a name that Qt gives to screen readers. Rows of cards do not wrap by themselves. | **2.** It has no button or other control, and its type stubs never mention accessibility. Focus, wrapping, scrolling and names would be our own code. |
| **Portability** | **5.** Any system with Python and a browser. Tried only on Windows with Edge. | **4.** Packages for Windows, macOS 14 or later, and Linux with glibc 2.34 or later (x86-64). Tried only on Windows. | **5.** Packages for Windows, macOS 10.13 or later, and Linux with glibc 2.17 or later. Not tried. |
| **Testability** | **4.** pytest checks the scene, the session and the real server without a browser. The script of the page needs a browser, and CI has no test for it yet. | **4.** Qt can run without a screen, so a test can press the real buttons. CI would have to install Qt. | **2.** It can run without a screen, but a test sees only pixels and coordinates. |
| **Package** | **5.** No new dependency. Three small page files join the wheel. | **2.** An 82 MB download for Windows that takes 217 MB on disk. LGPL. The [package check](../CODE_QUALITY.md#package-check) imports every module, so it fails without Qt until it learns to skip that one. | **4.** A 10 MB download for Windows that takes 23 MB on disk. LGPL. |

`pip-audit` found no known vulnerability in PySide6-Essentials, shiboken6 or pygame-ce.

## Prototypes

The web page and PySide6 were built. **pygame-ce was left out** because the scene must work from the keyboard and give every control a readable name, and pygame-ce offers neither.

Both draw the same [scene](../foursouls/gui/scene.py), which is text computed from one seat's `Observation`, and send the number of an offered action to the same [session](../foursouls/gui/session.py). The two clients differ only in how they draw.

## Costs of each choice

- **Web page.** A local server is a door that must stay closed. It listens on `127.0.0.1` only, refuses other origins and host names, and binds each link to a seat with a secret. Closing the tab does not stop the game, which ends in the terminal. Browsers can differ.
- **PySide6.** The large download, a second kind of installation to explain and test, and the LGPL terms when we distribute the game.
