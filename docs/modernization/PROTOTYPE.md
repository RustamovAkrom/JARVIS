# Interface prototype

A clickable browser prototype for judging the new JARVIS before it is built. It is a design study: not the production interface, not connected to JARVIS, and not a choice of GUI framework. GPUI Kit and Slint are still compared on their own in Phase 3.

**Status:** waiting for the owner's review. Phase 2 does not wait for it.

## Open it

Open `prototype/index.html` in a browser. There is nothing to install. The dark strip at the top is a test bench, not part of JARVIS: it switches the system, theme, width, text size and language, and starts situations such as a request from Telegram, a muted microphone or no internet. All content is made up.

## Try

| Do | See |
| --- | --- |
| Approve or refuse the email | A sensitive action, with "don't ask again" for this chat only |
| New conversation, "Delete the old exports" | A protected action: asks every time, no such offer |
| New conversation, "Fix the venue total" | Computer control. Move the mouse over the table: JARVIS pauses. `Esc` stops it |
| Microphone button, then Interrupt | Voice, and talking over JARVIS |
| Activity, Undo | What can be taken back, and what cannot |
| `Alt+Space` (the browser may take it; the test bench opens it too) | Quick bar over another application |
| `Ctrl+1` to `Ctrl+5`, `Ctrl+K` | Places and search |

## Design decisions

1. **One line instead of an orb.** A thin line above the input is flat at rest, ripples while listening, swells while speaking, carries a pulse while thinking or working, and shows a single peak when JARVIS needs an answer. The same line is in the sidebar, voice mode, quick bar and control indicator, always next to a word. It is drawn only while it moves and is visible. This replaces the orb proposed in `PRODUCT.md`.
2. **Colour means JARVIS is acting.** Everything else is neutral. Red is only for deleting and stopping computer control.
3. **Lists, not cards.** The one framed element in a conversation is a question that needs an answer, so it cannot be missed.
4. **Buttons say what happens.** "Send" and "Don't send", not "Yes" and "No".
5. **Undo sits next to the action**, in the conversation and in Activity. Where undo is impossible, Activity says so.
6. **Stop everything appears when there is something to stop**, in the sidebar, Activity and the tray.
7. **Computer control takes the main window away**, frames the application in use and keeps one small bar with the step, Pause and Stop.
8. **The system decides the frame**: its own font, window buttons, menu place and shortcuts. The content is the same everywhere.
9. **Problems say what to do.** A muted microphone is named instead of showing "Listening".

## Navigation

```mermaid
flowchart LR
  Tray --> Window & Quick[Quick bar]
  Quick -->|Continue in JARVIS| Conversation
  Window --> Conversation & Activity & Library & Extensions & Settings
  Conversation -->|voice| Voice -->|End| Conversation
  Conversation -->|task on the screen| Control[Computer control]
  Control -->|done or stopped| Conversation
  Control -->|control is off| Settings
  Activity -->|Answer| Conversation
  Library -->|open or ask about a file| Conversation
```

## What the core must provide first

Nothing on screen is outside the plan, but some of it does not exist yet.

| Shown | Today | Planned |
| --- | --- | --- |
| Trust for this chat, Off / Ask / On, Stop everything | Separate stops; asks every time | Phase 2, step 7 |
| Muted microphone message | Shows "Listening" | Phase 2 |
| Undo for calendar, files and volume | Not in one place | Phase 4, needs an undo record in the core. Offered only where it is really possible |
| Pausing a background task | Cancel only | Phase 4. Without support in a task, only Stop is shown |
| One search over memory, files and conversations | Separate | Phase 4 |
| Quick bar that knows the window below | Cursor assistant is similar | Phase 4 |
| Interrupting by voice | `Esc` or a button | Phase 5 |
| Outlines over other applications, pause on mouse movement | None | Phase 5, checked on each system. Wayland may not allow all of it |

## Checked

In Chromium on Windows, on 2026-12-24:

- 550 views (11 situations, light and dark, three languages, five size combinations up to 200% text, all three system styles in Russian): nothing outside its frame, no clipped headings or buttons, text contrast at least 4.5:1, every control has a name. The same check reported 624 problems on a deliberately broken version.
- The scenarios above, by script. No errors in the console.

Not checked: screen readers, Safari and Firefox, a real macOS or Linux desktop, and reading of the Uzbek text by a native speaker.

## Questions for the owner

1. Is the line the right face for JARVIS, or do you want the orb back in voice mode?
2. Should voice take the whole conversation area, as here, or stay a strip above the input?
3. Closing the window: keep running in the tray by default (as here), or quit?
4. When JARVIS controls the computer, should its window always hide?
5. Are five places right, or should Extensions move into Settings?
6. Is blue the right accent, or should it follow the system's accent colour?
