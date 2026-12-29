# Modernization roadmap

Work happened on the branch `modernization/v2`, which was merged into `main` on 2026-12-26 (pull request 105). Revised 2026-12-23 for the owner's new product direction. A task is ticked only after its check has been run. The earlier `docs/architecture/modernization-roadmap.md` remains as history.

Direction: `PRODUCT.md` · Systems: `CROSS_PLATFORM.md` · Reuse: `COMPONENTS.md` · Decisions: `DECISIONS.md` · Next: `PHASE_2_PLAN.md`

## Every phase

1. Tests for the change, and the full suite on Windows, macOS and Linux.
2. Documents updated, including what users will notice and how to go back.
3. Staged files read and scanned for credentials and personal data.
4. Conventional commits and a normal push to `origin/modernization/v2`. Never a forced push. Nothing failing is pushed.

## Phase 0: Discovery. Complete

- [x] Repository audit, baselines, security and dependency review

## Phase 1: Stabilization. Complete, pushed as 24684b8

- [x] Confirmed bugs fixed with regression tests; one policy for all tools; approval policy
- [x] Gemini key protected; dashboard on request over HTTPS; no tool arguments in the log
- [ ] Check by hand: phone pairing, a screen-agent task, live voice, `/approve` and `/deny` from a real Telegram chat

Moved to Phase 2: CI on this branch, protection of the other credentials.

## Before Phase 2: Direction

- [x] Roadmap, framework reassessment, capability matrix, interface direction, settings and feature audit, permission model, component research
- [x] Owner's approval of `PHASE_2_PLAN.md`, ADR-009, ADR-011, ADR-013 and ADR-014 (2026-12-23)

## Phase 2: Decouple and modernize the Python backend. In progress

Details, checks and results in `PHASE_2_PLAN.md`. Since 2026-12-24 Windows comes first: after step 9 the first Rust window starts, and steps 6 to 8 are done beside it.

- [ ] 1 CI for this branch
- [ ] 2 `UiPort`
- [ ] 3 Start without Qt
- [ ] 4 Platform adapters
- [ ] 5 Divide `main.py` (code done; CI on macOS and a live voice check are open)
- [ ] 6 Settings and credentials
- [ ] 7 Fewer questions, session trust, Stop everything (code done; checks by hand and CI are open)
- [ ] 8 Smaller tool list
- [ ] 9 Connection for the Rust interface (code done; CI passed on Windows and Ubuntu, macOS is open)

Exit: the core starts and answers without Qt installed, on all three systems in CI; the Qt application still does everything it did, except for listed and approved changes.

Beside Phase 2, without holding it up: a clickable design prototype (`PROTOTYPE.md`), revised for the voice-first direction (ADR-015), and measurements for the media channel and Gemini Live (`PERFORMANCE_REPORT.md`).

## Phase 3: Rust foundation

- [ ] Prototype in GPUI Kit and Slint on the three systems. **Decision on ADR-008.** The GPUI Kit one runs on Windows
- [x] Connection to the core with generated types; start and restart of the core (checked on Windows)
- [ ] Media channel (ADR-016) with real capture: picture, voice levels and Stop at the same time
- [ ] Compact assistant window: transparent, above others, without taking the focus (first version runs on Windows, `desktop/crates/app`); outline over other applications
- [ ] Pause on the person's input and emergency stop, tested on each system including Wayland
- [ ] Native adapters: tray, notifications, shortcuts, theme, displays, autostart
- [ ] Design tokens and base components; en, ru, uz; keyboard and screen reader from the first screen

Exit, on real Windows, macOS and Linux desktops:

1. The prototype holds a **spoken** and a text conversation with the real core.
2. During it, the core receives the captured screen over the media channel, ten pictures a second for ten minutes, without growing memory. Capture to core has a measured median and 95th percentile.
3. Stop arrives within 50 ms (95th percentile) while that runs.
4. The limits in ADR-008 are met. What a system does not allow is written down, not hidden.

## Now: the old functions in the new window

The owner's order of 2026-12-24: no Skydive-like mode for now. First the Rust window gets what the Qt window can do, on Windows. The parts of Phase 5 about fast control waited until 2026-12-28; see "Fast control" below.

- [x] The orb and every panel can be moved and come back to their place. On Windows this was marked done too early: pulling did nothing until B30 was repaired
- [x] Live panels opened and closed by voice: system, weather, battery
- [x] Texts JARVIS writes open in a window of their own
- [x] The panel as an agent (no answers under it) or as a small chat (ADR-049)
- [x] The voice as a wave in the line, a face that sleeps, wakes, works and has moods (ADR-051)
- [x] Hearing, model and voice in any combination, a model of Ollama that suits the computer, one check of everything, faults explained without a model (ADR-052)
- [x] Gemini 4 Live, free, now the default: it talks on beside slow tools, tells of a task on the screen (ADR-053) and knows which languages the person speaks (ADR-054)
- [ ] tinyasr as hearing without internet: tried on 2026-12-29 and better than Whisper, see ADR-052; it waits for the owner's word on one more package
- [x] One Settings window, by its button or by voice: general, assistant, voice, computer control, memory, plugins with their own settings
- [x] The remaining settings: connected apps, the local model and other providers, schedules and quiet hours, project folder, pairing a phone, camera, start with the system, looking for updates, safeguards, restoring all defaults
- [ ] Settings that come together with their function, which only the Qt window has: cursor assistant, developer mode with diagnostics, the built-in editor
- [ ] Double clap: its listener starts the old window, so it moves when it can start the new one
- [x] Installing an update from the new window, by itself or when asked (ADR-040)
- Only in Qt on purpose: adding an own MCP program by its command (ADR-021), and the PostgreSQL template, whose connection string with the password would be stored unprotected
- [x] The other plugins that draw work with the new window: disk map, network radar, planet watch, diagrams, electricity cost, Holo Desk, network intelligence. The core shows their own Qt boards in one window (ADR-022)
- [ ] The same boards drawn in the new style, by the Rust window
- [x] Pictures, video, quiz and the camera picture, in the same window of the core
- [ ] Document review as more than a text
- [x] Lessons that JARVIS draws himself: "explain how an engine works" shows labelled drawings and pictures with their sources, step by step with the voice (ADR-023). Not tried yet: with the real model and voice
- [x] The person chooses theme, accent, size and folding when not in use; windows fit the screen, settings also narrow ones (ADR-024)
- [x] Tasks, reminders, activity, list of chats, in one window with search (ADR-025)
- [x] Panels, texts and lessons change size at their edges, stand above others only when pinned, and find free places by themselves; "arrange the windows" by button or voice (ADR-026)
- [x] Glass windows with a choice of density, shade and corners; news, search and answers with headings, lists, tables and links (ADR-027)
- [x] Quick actions for copied text: fix, shorten, translate, explain, reply; can be switched off in the window itself (ADR-028)
- [x] JARVIS changes his own harmless settings when asked; everything that touches safety stays with the person (ADR-029)
- [x] Lessons with more kinds of drawings, icons, and pictures that a model has looked at (ADR-030). Not tried yet: with the real model
- [x] Videos play without stops (ADR-034)
- [x] Lessons with large real pictures, marked parts, "Simpler" and "More", questions at the end (ADR-035). Not tried yet: with the real model
- [x] A double clap opens the new window (ADR-036). Not tried yet: with a real clap
- [x] Videos and plugin boards in the look of the new window (ADR-037)
- [x] The orb is a drop of glass, and windows come out of it (ADR-038)
- [x] A character in the spirit of the film's JARVIS, in our own words (ADR-031). Not tried yet: with the real voice
- [x] Work handed to another assistant, in its program or on its page (ADR-032). Not tried yet: on a real page
- [x] Panel at the upper edge with the orb in the middle; setup asks for microphone, voice and abilities; first steps; kinder and shorter answers; twice the pictures a second (ADR-045). Not tried yet: a voice of Gemini in the setup, the character with the real model
- [x] Icon beside the clock and working in the background, on Windows (ADR-033)

## Fast control and talking over JARVIS. Next

The owner's order of 2026-12-28, which replaces "no Skydive-like mode for now". Sources read that day: OpenAI's announcement of Skydive, FlashCUA (Carnegie Mellon), Google's documentation of the Live and Decisions APIs. Speed is described only with our own measurements.

What it is held against: Skydive about 0.5 s for one reaction (FlashCUA's measurement); JARVIS 1.08 s for one decision from a picture and 0.65 s from a list of controls, plus what is around it.

**Part 1. Talking over JARVIS**

- [x] The microphone listens while JARVIS speaks; a person's voice stops him, his own voice from the speakers does not; can be switched off (ADR-044)
- [ ] Reliable in a real room. The owner tried it on 2026-12-28: he stopped again and again without a reason, so it is off until switched on (ADR-046). Next: measure in the owner's room, with their consent
- [x] A cough, keys or a knock do not stop him, in the simulation
- [ ] After a short "yes, go on" he goes on: the model is told to, not tried with the real one
- [x] New words change the running screen task: carry on, change, wait or stop. What was typed into a confirmation is never changed by voice
- [x] Mouse or keyboard used by the person pauses the task (keys on Windows only)

**Part 2. A faster decision**

- [ ] The list of controls as text where the application names them; the picture where it does not, when the list is not enough, and for the final check. Chosen for each step; no application or site is left out
- [ ] Gemini Decision 2 tried for "which control" and "is it done". Used only if it is faster than today's model and not less right
- [x] A whole move on a board of even cells in one request, the answer awaited without one (ADR-048)
- [x] A warm connection and a short form for actions: 0.9 s for a decision on made-up screens (ADR-056). Not tried yet: on the owner's screen
- [ ] Only the changed part of the picture

**Part 3. Without pauses**

- [ ] The next picture is taken and sent while the action before it runs
- [ ] Text is typed while the model is still writing it
- [ ] The first safe step begins while the person is still speaking

**Part 4. Live screen, switched on by the person**

- [ ] A visible session in which the voice model sees the screen (Google takes one picture a second), with its limit shown
- [x] Drawing over the screen: words, frame, ring, line, arrow; "show me where" (ADR-047), Windows only

**Part 5. From other assistants**

- [ ] A sequence shown once becomes a skill, offered by JARVIS and kept only after the person agrees
- [ ] Morning summary and watching what the person asked to watch, silent in quiet hours

To be discussed first, not started: simple commands without a model.

## Phase 4: Redesigned interface

- [ ] Compact assistant first: orb, voice, input, Stop, confirmations, silent results
- [ ] Then the full window: Conversation, Activity, Library, Extensions, Settings
- [ ] Feature merges from `PRODUCT.md`; optional extensions
- [ ] Opt-in preview, then default, with the Qt interface selectable for one release

Exit: JARVIS can be used by voice without opening the full window; every task kept in the feature audit can be done in the new interface; accessibility criteria met.

The Qt interface is removed only after equal function and real tests on the three systems.

## Phase 5: Computer Use and advanced AI

- [ ] Benchmark first: success, time and wrong actions of today's agent. Also end of speech to first useful action, and each action to its visual check
- [ ] Local loop with batched steps and expected results (ADR-017)
- [ ] Live session with steering while work runs, resuming after a lost connection, and concurrent tools
- [ ] `agent-desktop` evaluation (ADR-010); elements first, vision second
- [ ] Session with visible start and end; nothing captured outside it
- [ ] Pause on mouse or keyboard until the person resumes; emergency stop outside the model and the interface
- [ ] History of tasks with undo where possible
- [ ] Hints over the screen: outline a control, point at it, explain it
- [ ] Interrupt JARVIS by voice, on speakers as well as headphones (written and measured in simulated rooms, ADR-044)
- [ ] Memory search measured, then ADR-013 reviewed

Exit: a task set on real desktops of the three systems, with results published beside today's agent. Speed is described only with those numbers.

## Phase 6: Security, reliability, performance

- [ ] Restricted plugins; dependency scan; tests with hostile content; eight-hour run; optimisation against the targets

## Phase 7: Packaging and release

- [ ] Signed installers and updates for the three systems; Rust and Python checks in CI; licence decision ADR-007 carried out

## Phase 8: Production readiness

- [ ] The full validation list of `CROSS_PLATFORM.md` on each system; upgrade and rollback; final report. A system that does not pass is released as a preview, or not at all
