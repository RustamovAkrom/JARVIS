# Product direction

Decided by the owner on 2026-12-23: JARVIS becomes a redesigned, light, cross-platform native application. The Rust interface is a new product, not a copy of the Qt one.

Extended on 2026-12-24: JARVIS is a **voice-first desktop operator**. It listens, sees the application in use when asked to, does the work and stays quiet about it. Conversation in text remains complete, but is one way to use JARVIS and not its centre.

Everything marked *(proposed)* still needs approval.

## Principles

1. Works after installation without opening settings.
2. Detect before asking. A setting exists only when the right answer differs between people and cannot be detected.
3. One control for each capability.
4. Ask only when the answer matters, and say exactly what will happen.
5. The window never waits for the AI, voice or a background task.
6. Quiet, never hidden. JARVIS does not talk about routine work, but the person always sees that it is working, on what, and how to stop it.
7. The person's hands come first. Mouse or keyboard input pauses JARVIS, and it stays paused until the person resumes it.

## Interface *(proposed)*

A clickable prototype, its design decisions and the open questions are in `PROTOTYPE.md`.

### Two experiences

**Compact assistant.** What opens first, and all of JARVIS most of the time: the orb, a one-line input, microphone, Computer use, and Stop while something runs. It floats over other applications, folds to the orb alone, and opens from the shortcut or the tray. It replaces the quick bar and the control indicator proposed earlier, the mini orb and the cursor assistant.

**Full JARVIS.** One window with a narrow sidebar and one main area, opened when there is something to read or manage.

| Place | Contains | Replaces |
| --- | --- | --- |
| **Conversation** | Messages, results shown inline, one input with voice, computer, file and stop | HUD, chat panel, content panels |
| **Computer** | Whether JARVIS sees the screen, start and end of a session, earlier tasks | Screen agent panels |
| **Activity** | Running and finished tasks, routines, what JARVIS did, undo | Tasks, activity and reminder panels, activity log |
| **Library** | Memory, files and earlier conversations, with one search | Memory and history windows |
| **Extensions** | Connected apps and plugins in one list | Connected Apps, Plugin manager, Plugin settings |
| **Settings** | Six short sections and Advanced | 15 categories |

The tray icon shows the state and offers Talk, Pause, Stop everything and Quit.

### The orb

The orb is the face of JARVIS: today's sphere of joined points, kept and refined. Satellites, trails and outer glow are gone, and it draws only while it moves. Each state has its own shape, so it can be read without colour, and always a word next to it.

| State | Shape |
| --- | --- |
| Idle | Still sphere |
| Listening | Its surface follows the voice |
| Thinking | Draws together and turns faster |
| Speaking | Swells with speech |
| Working | Opens into a ring with a runner |
| Needs you | Still, inside a closed circle |
| Paused | The ring stands still |

### Silent by default

One setting, "When a task is done":

| Choice | Behaviour |
| --- | --- |
| **Silent** (default) | Shows progress and the result |
| In writing | Also explains in the conversation |
| Aloud | Also says the result |
| Conversation | Talks while it works |

A question, a problem and a stop are always shown, whatever the choice. A task never waits for narration to finish.

### Computer use

- A session starts and ends visibly. Outside a session nothing is captured. During one, the screen has a coloured edge and JARVIS names the application it sees.
- It ends on Stop, lock, quit, or after one hour, like all trust for a session.
- JARVIS shows the current step and marks its target. New instructions are accepted while it works.
- Mouse or keyboard input pauses it at once. It never takes the pointer back by itself.
- Asked "show me", it points and explains without pressing anything.
- Stop works even if the interface or the model does not answer.
- Destructive and privileged actions ask at this computer every time.

### Visual language

| Element | Direction |
| --- | --- |
| Surfaces | Two flat levels and thin dividers. No cards inside cards. Glass behind a window is the default since ADR-027, at the wish of the owner; an opaque surface can be chosen. Only the orb has a soft light |
| Colour | Neutral greys and one accent. Red only for destructive actions |
| Type | The system font; four sizes; monospace only for code |
| Spacing | 4 px grid; reading width limited to about 72 characters |
| Motion | 120 to 200 ms, only to explain a change of place or state. Off when the system asks for reduced motion |
| Themes | Follow the system; light, dark and high contrast designed together |
| Layout | Sidebar collapses to icons below 900 px, single column below 600 px |

### System conventions

| Topic | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Shortcuts | Ctrl | Cmd | Ctrl |
| Menu | In the window | System menu bar | In the window |
| Window buttons | Right | Left, native | As the desktop sets them |
| Closing the window | Tray, explained once | Stays in the Dock | Tray if there is one, otherwise quits |

### First start

One screen: language (already detected), how to connect the AI, and a microphone check. Everything else is asked when first needed.

### Acceptance

- Full use by keyboard, and with Narrator, VoiceOver and Orca.
- Text contrast of at least 4.5:1 in every theme.
- English, Russian and Uzbek without clipped text; usable at 200% scale.
- The targets in `PERFORMANCE_REPORT.md`.

## Settings audit *(proposed)*

Counted in `gui/settings/registry.py`: 48 settings in 15 categories. Proposal: 20 in 6 sections, the rest automatic or in Advanced. An existing choice is migrated, never silently dropped.

| Section | Setting | Decision |
| --- | --- | --- |
| **General** | Language | Keep; starts from the system language |
| | Start with the system | Keep |
| | Keep running in the tray (`background_mode`) | Keep |
| | Theme | Keep: System, Light, Dark, accent |
| **Assistant** | Assistant name, your name | Keep both |
| | Voice | Keep; one place instead of two |
| | Personality, response style, custom instructions | Merge: one style choice with a free text field |
| | AI engine (`gemini_api_key`, `providers`) | Merge: Gemini or on this computer |
| **Voice** | Microphone, speaker | Keep both; follow the system by default |
| | Wake word, push-to-talk | Merge: "How to start talking" |
| **Control and privacy** | `computer_mode`, `computer_access_level`, six `computer_permissions` | Merge: one control with Off, Ask, On |
| | App lock (`auth`) | Keep |
| | Phone and Telegram (`remote_control`) | Merge: one page for remote access |
| **Memory** | Saved memory, conversation memory | Merge |
| **More** | Quick bar (`cursor_actions`) | Simplify: on or off, and a shortcut |
| | Plugins, plugin system, plugin configuration | Merge into Extensions |
| | Routines, morning brief | Merge: the brief is a ready-made routine |
| | Presence, away threshold, greeting | Merge: on or off |

**Automatic, with an override in Advanced:** country, typed-language detection, quiet hours (follow the system's Do Not Disturb), turn tuning, camera image quality, thinking, proactive audio, workspace folder, how projects open, developer mode. An existing list of blocked applications stays in force.

**Automatic, without a control:** updates (a button stays in About), fullscreen (the window remembers it), HTTPS for the dashboard (someone who turned it off keeps that choice in Advanced).

**Removed:** window opacity and panel visibility, which belong to the old layout; the desktop shortcut switch, which belongs to the installer.

**Defect found:** two different keys switch the whole plugin system. The Settings switch writes `plugins_system_enabled`; `main.py` also checks `plugins_subsystem_enabled`, which no screen can change. They become one key, and "off" in either counts as off.

## Feature audit *(proposed)*

This was written for 20 actions and 49 plugins; since ADR-041 there are 40 plugins. The numbers of uses are not collected, so nothing is removed on the claim that nobody uses it.

| Decision | Features | How the purpose is preserved |
| --- | --- | --- |
| Removed | `core/connected_apps.py` | Dead: the package with the same name hides it |
| Merged | `project_builder` into `dev_agent` | Two tools for the same job confuse the model; the one that stays asks before it runs |
| Merge | `weather_report` and `weather_dashboard` | One weather tool; the picture appears when asked for |
| Merge | `media_downloader`, `audio_ripper`, `video_summarizer` | One media tool with three actions |
| Merge | `planet_watch`, `gods_eye_view` | One globe with layers |
| Merge | Water reminder, posture guard, auto-pause, countdowns, pomodoro | Wellbeing and timers become ready-made routines |
| Optional extension, not in the base install | Network radar and packet analysis, 3D printing, game updates, trading, shopping, flights, push-ups, calories, electricity cost, holo desk, planet, gestures | Same code, installed with one click. Kept installed for existing users |
| Keep in the base | Conversation, voice, memory, tasks, reminders, routines, files, browser, web search, screen agent, connected apps, mail, calendar, code helper, Telegram remote | |

A smaller base also shortens startup and the tool list, now about 26,000 tokens in every session.

## Permission model

Approved on 2026-12-23 for Phase 2. Phase 1 made approvals safe. This changes how often JARVIS asks, not who may approve.

| Level | Examples | What happens |
| --- | --- | --- |
| **Routine** | Search, weather, reading files, status, opening an app | Runs |
| **Reversible** | Volume, windows, calendar entry, creating or moving a file | Runs, appears in Activity with Undo |
| **Sensitive** | Sending a message or mail, running code, an installed plugin, controlling the computer | Asks. For some, offers "Allow until I lock or quit" |
| **Protected** | Deleting, overwriting, shutdown, Wi-Fi, pairing a device, permission changes | Asks at this computer every time |

### Trust for a session

This replaces the rule that every call of a sensitive tool asks again. It is a separate permission that the person chooses, not a reused approval; an approval still covers one run.

- Narrow: one chat, one connected-app tool, one plugin, or computer control in one application.
- Given only in the JARVIS window. Never by Telegram, a gesture, the model or outside content.
- Ends on system lock, sleep, quit, after one hour, or with Stop everything. Not offered where a system lock cannot be detected.
- Not offered for running code, for a new mail recipient, for payments, or for anything Protected.
- Does not apply when the request follows content from the web, mail or a file that JARVIS has just read. Such content can carry instructions from someone else.
- Every use is logged.

### One control for the computer

| Choice | Meaning |
| --- | --- |
| Off | Cannot use mouse, keyboard or screen control |
| Ask (default) | Asks once for each task, naming the application |
| On | Works without asking; Sensitive and Protected still ask. Ends as Full Access does today |

Migration never widens access: Chat mode, or a needed permission that is off, becomes Off until the person chooses Ask or On. The old values are kept for going back. There is no second page of switches; checks for each kind of action stay in code.

### What does not change

- Remote clients cannot approve sensitive or protected actions.
- An unknown tool counts as Sensitive.
- Stopping never needs a permission.

### Stop everything

Today there are separate stops: interrupting speech, stopping the screen agent, cancelling a task, `/stop` and `/panic` in Telegram. They stay, and one command is added that does all of it: stops speech, the screen agent and background tasks, cancels the waiting question and ends session trust. It is reachable from a shortcut, the tray, the window, voice and Telegram, and does not go through the model.
