# Product direction

Decided by the owner on 2026-12-23: JARVIS becomes a redesigned, light, cross-platform native application. The Rust interface is a new product, not a copy of the Qt one. Everything marked *(proposed)* still needs approval.

## Principles

1. Works after installation without opening settings.
2. Detect before asking. A setting exists only when the right answer differs between people and cannot be detected.
3. One control for each capability.
4. Ask only when the answer matters, and say exactly what will happen.
5. The window never waits for the AI, voice or a background task.

## Interface *(proposed)*

A clickable prototype, its design decisions and the open questions are in `PROTOTYPE.md`. It proposes a line in place of the orb described below.

### Structure

One window with a narrow sidebar and one main area. No permanent side panels.

| Place | Contains | Replaces |
| --- | --- | --- |
| **Conversation** (home) | Messages, results shown inline, one input with voice, file and stop | HUD, chat panel, content panels |
| **Activity** | Running and finished tasks, routines, what JARVIS did, undo | Tasks, activity and reminder panels, activity log |
| **Library** | Memory, files and earlier conversations, with one search | Memory and history windows |
| **Extensions** | Connected apps and plugins in one list | Connected Apps, Plugin manager, Plugin settings |
| **Settings** | Six short sections and Advanced | 15 categories |

Three small surfaces live outside the window:

- **Quick bar**: opens with a shortcut over any application, takes one request, closes. Takes over the cursor assistant.
- **Tray icon**: shows the state; menu with Talk, Pause, Stop everything, Quit.
- **Control indicator**: while JARVIS uses the computer, shows the current step, the target and a Stop button.

### Assistant status

One indicator with six states: idle, listening, thinking, speaking, working, needs you. Each has a word next to it, because colour and motion alone are not accessible. The animated orb stays as the identity of the voice mode only, stands still when idle and stops when hidden. Today it causes most of the idle load (`PERFORMANCE_REPORT.md`).

### Visual language

| Element | Direction |
| --- | --- |
| Surfaces | Two flat levels and thin dividers. No cards inside cards, no glass panels, no glow |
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

69 tools: 20 actions and 49 plugins. The numbers of uses are not collected, so nothing is removed on the claim that nobody uses it.

| Decision | Features | How the purpose is preserved |
| --- | --- | --- |
| Remove | `core/connected_apps.py` | Dead: the package with the same name hides it |
| Merge | `project_builder` and `dev_agent` | Two tools for the same job confuse the model; keep the plugin, which asks before it runs |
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
