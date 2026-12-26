# Interface prototype

A clickable browser prototype for judging the new JARVIS before it is built. It is a design study: not the production interface, not connected to JARVIS, and not a choice of GUI framework. GPUI Kit and Slint are still compared on their own in Phase 3.

**Status:** second version, 2026-12-24, for the voice-first direction (ADR-015). Waiting for the owner's review. Phase 2 does not wait for it.

## Open it

Open `prototype/index.html` in a browser. There is nothing to install. The dark strip at the top is a test bench, not part of JARVIS: it switches the system, theme, width, text size and language, and starts situations such as a request from Telegram, a muted microphone or no internet. All content is made up.

## Try

It opens as the compact assistant over a sample spreadsheet.

| Do | See |
| --- | --- |
| Turn on **Computer use**, then press the orb | You speak, JARVIS works silently without asking again: the session is already open |
| "Fix the venue total" | Asked once for the task, then steps, target and progress. A window gets in the way and JARVIS deals with it |
| Move the mouse over the table while it works | Pause. It stays paused until you press Resume |
| "Also highlight the total" while it works | A new instruction joins the running task |
| `Esc` while it works | Stops and ends the session |
| "Show me how to add a chart" | Points and explains, presses nothing |
| "How much is left?" | A short answer without opening the window |
| "Delete the old exports" | A protected action: asks every time, no "don't ask again" |
| Arrow down, or `Esc` when idle | Folds to the orb alone |
| Expand button | Full JARVIS, with the same conversation |
| Settings, "When a task is done" | Silent, in writing, aloud, conversation |

`Alt+Space` opens and folds the assistant (the browser may take it). In the window, `Ctrl+1` to `Ctrl+6` and `Ctrl+K` go to places and search.

## Design decisions

1. **The orb is back, as the face of JARVIS.** It is today's sphere of joined points with fewer points and without satellites, trails and outer glow. Each state has a shape of its own: the surface follows the voice, thinking draws together, work opens it into a ring, a question closes it in a circle. A word is always next to it.
2. **It draws only while something happens.** At rest it is a still picture. Today's orb is most of the idle load.
3. **The assistant is one small object**, not a small chat. It shows the current step, one answer or one question. Anything longer opens in the window.
4. **Computer use is a switch, not a mode of the chat.** While it is on, the screen has a coloured edge and JARVIS names the application it sees. Off means nothing is captured.
5. **Silent work, visible work.** Progress, step and target are always shown. Speech is a choice.
6. **The person's hands win.** Skydive may take the pointer back when the mouse rests. JARVIS does not.
7. **Showing is separate from doing.** "Show me" never presses anything.
8. **Colour means JARVIS.** The accent is a calmer form of today's cyan. Everything else is neutral. Red is only for deleting and stopping computer control.
9. **Buttons say what happens**: "Send" and "Don't send", not "Yes" and "No". **Undo sits next to the action.**
10. **The system decides the frame**: its own font, window buttons, menu place and shortcuts.

## Navigation

```mermaid
flowchart LR
  Shortcut & Tray --> Compact[Compact assistant]
  Compact -->|fold| Orb[Orb alone] -->|press| Compact
  Compact -->|task| Work[Working on the computer]
  Work -->|done, stopped| Compact
  Compact -->|expand| Window[Full JARVIS]
  Window -->|close| Orb
  Window --> Conversation & Computer & Activity & Library & Extensions & Settings
  Computer -->|start a task| Work
  Conversation -->|voice| Voice -->|End| Conversation
```

## What the core must provide first

| Shown | Today | Planned |
| --- | --- | --- |
| Trust for a session, Off / Ask / On, Stop everything | Separate stops; asks every time | Phase 2, step 7 |
| Silent, in writing, aloud, conversation | Speaks by default | Core in Phase 4 |
| Compact assistant above other windows | Mini orb and cursor assistant, Qt | Tested in Phase 3, built in Phase 4 |
| Undo for calendar, files and volume | Not in one place | Phase 4, only where it is really possible |
| Pausing a background task | Cancel only | Phase 4. Without support in a task, only Stop is shown |
| One search over memory, files and conversations | Separate | Phase 4 |
| Batched steps, steering while working, unexpected windows | One step at a time from screenshots | Phase 5 |
| Outlines over other applications, pause on input | None | Tested in Phase 3, complete in Phase 5. Wayland may not allow all of it |
| Interrupting by voice | `Esc` or a button | Phase 5 |

The speed of work in the prototype is made up. It says nothing about the speed JARVIS will reach.

## Checked

In Chromium on Windows, on 2026-12-24:

- 1,000 views (light and dark, three languages, several sizes up to 200% text, three system styles in Russian): nothing outside its frame, no clipped headings or buttons, text contrast at least 4.5:1, every control has a name.
- 29 steps by script: consent, pause and resume, a new instruction during work, an unexpected window, undo, a spoken task, `Esc`, guidance, a protected action, Stop everything, computer use switched off. No errors in the console.
- At rest the orb painted nothing for two seconds.

Not checked: frames per second and processor load of the orb in a real window, screen readers, Safari and Firefox, a real macOS or Linux desktop, and reading of the Uzbek text by a native speaker.

## Questions for the owner

1. Does the orb still look like JARVIS to you, or should some of the satellites return?
2. Bottom centre is where the assistant opens. Is that right, or the top, or where you last left it?
3. After closing the window, the orb stays on the screen. Or should only the tray icon remain?
4. A computer session lasts until you stop it, lock, quit, or for an hour. Is an hour right?
