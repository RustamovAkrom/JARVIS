# Phase 2 plan: a backend that stands on its own

Status: **approved by the owner on 2026-12-23, with the amendments included below. In progress.** Results of each step are at the end.

**Order changed by the owner on 2026-12-24.** Windows comes first. After step 5 follows step 9, then the first Rust window (Phase 3) starts on the live core. Steps 6 to 8 are done beside it. Until step 7 is done, the new window cannot approve protected actions; the Qt window does that. Waiting for GitHub's macOS machines no longer holds up a step: a step counts as **done on Windows** when the Windows and Ubuntu jobs pass, and macOS stays unconfirmed until its jobs have run.

## Goal

The Python core starts, holds a conversation and runs tools without Qt, on Windows, macOS and Linux. The current application keeps working throughout.

## Starting point, measured 2026-12-23

| Fact | Value |
| --- | --- |
| Members of the Qt window used by `main.py` | 44, in 186 places; 15 are callbacks |
| Files outside `gui/` that reach the inner window (`_win`), besides `main.py` | 12 |
| System checks | 119 lines in 56 files |
| `main.py` | about 5,000 lines |
| Tool descriptions sent per session | 69 tools, about 26,000 tokens |
| Tests | 902 passed, 0 failed, 7 skipped on Windows (837809b) |

## Steps

Each step is one or more commits that work on their own. The full suite passes locally before a push, and **a step is complete only when the branch CI is green on Windows, macOS and Linux**. The first commit that switches CI on is the one exception. Order matters: every step uses the one before.

| # | Step | Result | Check |
| --- | --- | --- | --- |
| 1 | **CI for this branch** | Tests run on the three systems for every push here | The run is green, or its failures are listed and fixed first |
| 2 | **`UiPort`** | The 44 members become one typed interface with five parts: conversation, status and audio, confirmations, panels, settings events. The Qt window is its first implementation | Tests with a recording fake; no direct window access left in `main.py` |
| 3 | **Start without Qt** | `python -m jarvis_core` runs with a console interface. One running copy per profile no longer depends on Qt | A CI job without PyQt6 installed starts the core and holds a conversation with a fake AI, on the three systems |
| 4 | **Platform adapters** | `core/system/` and the `Capabilities` object. Existing code is moved, not rewritten. Unavailable tools are not offered to the model | Contract tests on the three systems; the list of old system checks only shrinks |
| 5 | **Divide `main.py`** | Separate parts for tool calls, the AI session, and monitors. A failing monitor no longer ends the conversation | Tests of today's behaviour written first; a test that breaks a monitor on purpose |
| 6 | **Settings and credentials** | A typed settings file with a version. All credentials follow "Credentials" below. One plugin switch instead of two | Migration, backup and rollback tests on copies: old file, damaged file, interrupted write, way back. No credential is ever written in readable form |
| 7 | **Fewer questions** | The levels, session trust and single computer control from `PRODUCT.md`; one Stop everything; see "Session trust" below | All present approval tests stay. New tests: trust ends on lock, quit, time and stop; is never given by Telegram, the model or outside content; never covers destructive or privileged actions; is not offered where a lock cannot be detected; migration never widens access |
| 8 | **Smaller tool list** | A base set, and others found by search. Plugin information cached, so plugins load when first used | Tokens per session and start time before and after; a fixed set of requests still picks the right tool |
| 9 | **Connection for the Rust interface** | Named pipe or Unix socket with versioned messages from one schema. Control messages only; the handshake can open the separate media channel (ADR-016), which is defined here and built in Phase 3. Off by default. A closed list of commands and none that runs a tool directly. The clap listener's own channel moves to the same connection (planned for step 3, moved here so that it is not written twice) | Tests for another user, wrong secret, wrong version, oversized and broken messages, and reconnecting |

## Credentials (step 6)

**Today's defect.** Windows uses DPAPI. Elsewhere `core/oskey.py` writes its key to a file readable by the user whenever the Secret Service is missing. That is always the case on macOS, and on Linux because `secretstorage` is not in `requirements.txt`. If no key can be had, `core/config_secrets.py` stores the credential unprotected and only prints a warning. Both must go.

| System | Store |
| --- | --- |
| Windows | DPAPI, as now |
| macOS | Keychain |
| Linux | Secret Service (GNOME Keyring, KWallet, KeePassXC) |
| None available or locked | Never a file in readable form. The person chooses: a passphrase that protects the values (key derived with scrypt, passphrase never stored), or entering the credential at each start, kept in memory only |

- First candidate: the `keyring` library (25.7, MIT, stable, all three systems). Only its named system backends are allowed; its automatic choice is not used, because it can pick an insecure third-party backend.
- To check before adoption: Keychain questions after an update of an unsigned application, and size limits for tokens. Only our one key is kept there, so size should not matter.
- An existing key file is moved into the system store, read back, and only then deleted. If there is no store, the person is told and chooses.

## Session trust (step 7)

- "Allow until I lock or quit" covers one tool, integration or application, for one hour at most. Kept in memory only, so quitting always ends it.
- Ends on system lock, sleep, switching the user, JARVIS lock, quit, one hour, or Stop everything.
- Never for destructive or privileged actions. Given only by the window's own approval token, so Telegram, the model, gestures and outside content cannot give it.

**Detecting the lock.** Today's `core/presence.py` asks on Windows and on some Linux sessions, and has no answer on macOS.

| System | Event | Question asked again before each use of trust |
| --- | --- | --- |
| Windows | `WTSRegisterSessionNotification` | Session lock flag from `WTSQuerySessionInformation` |
| macOS | `com.apple.screenIsLocked` | `CGSessionCopyCurrentDictionary` |
| Linux | `Lock` and `PrepareForSleep` from logind; screen saver signal of the desktop | `LockedHint`, screen saver state |

Two independent ways are used, so one missed event is not enough. **If the state is unknown, trust is not offered and present trust ends**; the person is asked each time as today.

## The Qt application in this phase

It keeps its layout and all its functions. Only three things change on screen, all in step 7: the present computer mode, access level and permission switches become one control (Off, Ask, On); the confirmation gets "Allow until I lock or quit"; Stop everything is added. No new settings page or switch. The inner checks for each kind of action stay in code. The layout and feature merges in `PRODUCT.md` remain proposals for later phases.

## Not in this phase

- Rust code and new screens (Phases 3 and 4).
- Feature merges and optional extensions. They change what people see and belong with the new interface.
- A new memory store (ADR-013).
- Rewriting audio, the task engine, the screen agent or MCP. They work.
- Plugin windows in Qt. Without Qt their tools say that the picture is not available and still return the facts.

## What users will notice

- Fewer questions, and one computer control instead of three settings (step 7).
- Nothing else is intended. Any other change is listed in `MIGRATION_STATUS.md`.

## Risks

| Risk | Protection |
| --- | --- |
| Dividing `main.py` breaks voice, which tests cannot fully cover | Tests of behaviour first, small commits, and a live voice check by the owner after steps 2 and 5 |
| A settings migration loses something | Backup, read back before replacing, tested way back |
| Session trust is misused by hidden instructions | Narrow scope, automatic end, not after outside content |
| Tool search picks worse tools | Measured before and after; the full list stays available as a switch |
| macOS and Linux behave differently on real desktops than in CI | No support is claimed in this phase |

## Going back

Each step is a separate commit that can be reverted. Steps 3, 8 and 9 are behind a switch. Step 6 keeps the old file as a protected backup until the next release.

## Finished when

- [ ] The core runs without Qt on the three systems in CI
- [ ] Full suite passes on the three systems. This is not a claim of support: the desktop validation in `CROSS_PLATFORM.md` stays part of the final acceptance
- [ ] No new system check outside the adapters
- [ ] Credentials are protected, and migration and return were tested
- [ ] Approval tests from Phase 1 still pass unchanged, except where ADR-011 replaces a rule, each listed
- [ ] No function was removed without a documented replacement or approval
- [ ] Every user data format that changed has a tested migration, backup and way back
- [ ] Start time, idle load and tokens measured again and recorded
- [ ] Documents updated, committed and pushed

## Decisions

Approved on 2026-12-23: this plan, ADR-009, ADR-011 and ADR-013. Open: ADR-007, the licence, before the next public release. ADR-008 and ADR-010 are tested before they bind, in Phases 3 and 5.

## Results

| Step | Commit | Local suite (Windows) | Branch CI |
| --- | --- | --- | --- |
| Before the start | 837809b | 902 passed, 0 failed, 7 skipped | Not set up |
| 1 CI | b16706f | not changed | Failed: see below |
| 2 `UiPort` | 435408f, d8013de | 929 passed, 0 failed, 7 skipped | Covered by the run for step 3 |
| 3 Without Qt | 30d74da | 944 passed, 0 failed, 7 skipped | [Run 51411276040](https://github.com/RustamovAkrom/JARVIS/actions/runs/51411276040): 10 of 13 jobs passed, 3 never ran |
| Muted microphone message | 3a0af39 | 954 passed, 0 failed, 7 skipped | [Run 51417387609](https://github.com/RustamovAkrom/JARVIS/actions/runs/51417387609): 9 of 13 jobs passed, the 4 macOS jobs never ran |
| 4 Adapters, part 1 | 90f8222 | 971 passed, 0 failed, 7 skipped | [Run 51421349710](https://github.com/RustamovAkrom/JARVIS/actions/runs/51421349710): Windows, Ubuntu, PySide6 and the full suite on macOS with Python 3.12 passed; 3 macOS jobs were cancelled by the next push |
| 4 Adapters, part 2: opening files | 55e56d3 | 980 passed, 0 failed, 7 skipped | Covered by the run for part 3 |
| 4 Adapters, part 3: volume | 8e72ce4 | 989 passed, 0 failed, 7 skipped | [Run 51424209937](https://github.com/RustamovAkrom/JARVIS/actions/runs/51424209937): 9 of 13 jobs passed, the 4 macOS jobs never got a machine |
| 4 Adapters, part 4: power, Wi-Fi, processes | 4346bec | 1010 passed, 0 failed, 7 skipped | [Run 51427755278](https://github.com/RustamovAkrom/JARVIS/actions/runs/51427755278): 9 of 13 jobs passed, the 4 macOS jobs never got a machine |
| 5 Divide `main.py`, part 1: monitors | 61b3c30 | 1037 passed, 0 failed, 7 skipped | Run 1644: 9 of 13 jobs passed, the 4 macOS jobs never got a machine |
| 5, review of part 1: one recovery rule | 4dcc73a | 1062 passed, 0 failed, 7 skipped | Covered by the run for part 2 |
| 5 Divide `main.py`, part 2: `ToolGateway` | e4e00ee | 1124 passed, 0 failed, 7 skipped | Run 1645: 10 of 13 jobs passed, among them the full suite on macOS with Python 3.13; 3 macOS jobs never got a machine |
| Separate profiles receive no real data | 5c94e47 | 1190 passed, 0 failed, 7 skipped | Run 1646: 11 of 13 jobs finished without an error, all of Windows and Ubuntu and the full suite on macOS with Python 3.12 and 3.14; 2 macOS jobs never got a machine |
| 5 Divide `main.py`, part 3: the session | see `git log` | 1212 passed, 0 failed, 7 skipped | Run 1647 **failed** on all systems, see below; repaired after step 9 |
| 9 Connection for the Rust interface; repair of run 1647 | up to 8472357 | 1254 passed, 0 failed, 8 skipped | Run 1649: all Windows and Ubuntu jobs and PySide6 passed. The run counts as failed because 5 macOS jobs never got a machine |
| 7, part 1: approving in the new window | 287383c | 1264 passed, 0 failed, 8 skipped | Pushed with 4e85ab5 |
| 7, part 2: session trust | 62abcb8 | 1298 passed, 0 failed, 9 skipped | Pushed with 4e85ab5 |
| 7, part 3: Stop everything | 4e85ab5 | 1322 passed, 0 failed, 9 skipped | Run 1650 **failed**: one test on Ubuntu with Python 3.12, two on macOS with Python 3.12; 4 macOS jobs never got a machine. See below |
| 7, part 4: one setting for the computer | f1f837b | 1390 passed, 0 failed, 9 skipped | Run 1651: all Windows and Ubuntu jobs and PySide6 passed. **Failed** on macOS with Python 3.13: `test_an_interface_that_returns_gets_the_state_again` and `test_busy_port_is_reported_and_can_be_retried`, both open; 4 macOS jobs never got a machine |
| Repair of the screen agent (B26) | 78e2639 | 1395 passed, 0 failed, 9 skipped | Run 1652: all Windows jobs and Ubuntu 3.12 and 3.14 passed. **Failed**: `test_an_interface_that_returns_gets_the_state_again` on Ubuntu 3.13 (the test looked a moment too early; it now waits, and still expects the same number) and `test_busy_port_is_reported_and_can_be_retried` on macOS 3.12 (open); 4 macOS jobs never got a machine. A task with the real model has not been tried |
| Panels, texts and a movable orb in the new window | `3af2d2c` | 1413 passed, 0 failed, 9 skipped; Rust 34 passed | Run 1653: everything that ran passed, macOS 3.12 and 3.14 included; three macOS jobs were cancelled before they started |
| Settings in the new window | `eb03d14` | 1475 passed, 0 failed, 9 skipped; Rust 39 passed | Run 1654: all Windows jobs, Ubuntu 3.13 and 3.14, macOS 3.14 and Rust on Windows and Ubuntu passed. **Failed**: `test_shutdown_terminates_an_active_plugin_worker` on Ubuntu 3.12 and `test_busy_port_is_reported_and_can_be_retried` on macOS 3.12. Both waited too short a time; they now wait longer and expect the same. Three macOS jobs were cancelled before they started |
| The remaining settings in the new window | `ab21773` | 1519 passed, 0 failed, 9 skipped; Rust 40 passed | Run 1655: everything that ran passed; macOS 3.14 was cancelled before it started. Not tried by hand: a real phone, a real sign-in to an app, the folder dialog, a real local model, real start with the system |
| Moving the window; plugins, video and pictures with the new window | `f0d8077` | 1536 passed, 0 failed, 9 skipped; Rust 40 passed | Run 1656 **failed** in every unit-test job: `test_qt_starts_on_the_main_thread_when_first_asked`. Qt takes the thread that loads it first for the main one. Repaired in `64330c3`. The owner has moved the window with the mouse and used Holo Desk with the camera |
| Qt starts on the main thread | `64330c3` | 1536 passed, 0 failed, 9 skipped | Run 1657: all Windows jobs, Ubuntu 3.12 and 3.13, macOS 3.14, PySide6, the core without Qt and Rust on Windows and Ubuntu passed. **Failed**: the tests on Ubuntu 3.14 did not end within 30 minutes; which one is unknown, so from now on a test that hangs is named after 5 minutes (`tests/conftest.py`). Four macOS jobs never got a machine |
| Visual lessons in the new window | `14f5a28` | 1602 passed, 0 failed, 9 skipped; Rust 41 passed | Run 1658: no Windows or Ubuntu job reported an error, and Ubuntu 3.14, which hung before, passed. Four macOS jobs never got a machine, so the run counts as failed. Run 1659, for the pull request, **failed** on macOS 3.12: `test_an_interface_in_another_process` waited for a notice that had come before the answer to its own approval. A fault of the test; repeated here by delaying that answer, and corrected. A made-up lesson was played with the real core and window on a hidden desktop, with real pictures. Not tried: a lesson written by the real model and read by the real voice |
| The look: theme, accent, size; windows that fit the screen; a calmer orb | `ea4b520` | 1605 passed, 0 failed, 9 skipped; Rust 47 passed | Runs 1660 and 1661: every job that ran passed, on Windows, Ubuntu and macOS (3.13 and 3.14); macOS 3.12 never got a machine, so both runs count as failed. Looked at in the real window on a hidden desktop: dark, light and high contrast, 100, 115 and 150%, settings at three widths, a lesson. Not tried: a second screen with another scaling |
| Chats, tasks, reminders and activity in the new window | `7d4d407` | 1640 passed, 0 failed, 9 skipped; Rust 51 passed | Runs 1662 and 1663 **failed** on Ubuntu and macOS: `test_a_list_stays_up_to_date_until_it_is_closed` waited for a list that had come before the answer to its request. A fault of the test; repeated here by delaying that answer, and corrected. Everything passed on Windows. Four macOS jobs in the first run and four in the second never got a machine. Used in the real window on a hidden desktop with made-up data: the button and the request by voice, all four pages, a narrow window, light theme at 115%, reading and deleting a chat, a refused reminder time. Not tried by hand: a real reminder set or removed from this window, a task with the real model |
| The battery charge is said; told to close, JARVIS closes with its window and speaks of itself as "I" | `a2c0da0` | 1650 passed, 0 failed, 9 skipped; Rust 52 passed | Unit tests passed on Windows, Ubuntu and macOS, with Python 3.12 to 3.14, and the Windows distribution was built. In the second of the two runs two macOS jobs (Rust, core without Qt) were cancelled; the same jobs passed in the other. The separate CodeQL check failed; its findings are not read yet. The closing was tried with the real core and a made-up model, and with the window in a test. Not tried: the real model and voice |
| Windows that change size, are pinned or covered, and arrange themselves | `c1481aa` | 1650 passed, 0 failed, 9 skipped; Rust 58 passed | Not run yet. Tried in the real window on a hidden desktop: four windows opened without covering each other, one pulled by its corner, two pushed over others, arranged, closed. Not tried: a second screen, a real mouse |
| Glass windows with a style of one's own; news, search and answers with formatting | `19fe389` | 1655 passed, 0 failed, 9 skipped; Rust 58 passed | Unit tests and the Rust client passed on Windows, unit tests on Ubuntu. The Rust client **failed** on Ubuntu and macOS: code that only Windows uses was an unused function there, since `c1481aa`. Corrected with the next commit, and a copy is now checked here as if it were another system before each push. The macOS unit tests had not all run. Real blur looked at on Windows 11 in dark and light, contrast measured over bright stripes; news, a table, code and a plain list looked at in the real window; arranging tried again with the new window frame. A test now finds names that nobody defined, after one had slipped into the news briefing unseen. Not tried: Windows 10, a real search, a link pressed with a real mouse |
| Quick actions for copied text | `06be51d` | 1662 passed, 0 failed, 9 skipped; Rust 61 passed | Not run yet. The window was looked at on a hidden desktop with a given text; pressing, switching off and locking are covered by a test, which also found a crash on pressing. Not tried: copying in a real program (the check would have replaced what the user had copied), Ctrl+V while the window is open, a real answer of the model |
| JARVIS changes his own harmless settings | `8f93cab` | 1673 passed, 0 failed, 9 skipped; Rust 61 passed | Not run yet. Not tried: the real model and voice |
| Lessons that explain, with the right picture | `87d4dd5` | 1690 passed, 0 failed, 9 skipped; Rust 61 passed | Not run yet. All new kinds of drawings looked at in the real window with a made-up lesson; the search and the sheet tried with Wikimedia for two subjects. Not tried: a lesson and the choice of a picture by the real model |
| A character of his own; the server reads its prompt again (B42) | `fbc2a40` | 1694 passed, 0 failed, 9 skipped | Not run yet. Not tried: how the real model speaks with it |
| Work handed to another assistant | `1c25cb3` | 1702 passed, 0 failed, 9 skipped | Not run yet. Tried with a made-up loop, browser and program list; the search for installed programs also on this computer. Not tried: sending to a real assistant |
| Icon beside the clock, working in the background | `69908a4` | Rust 64 and 4 passed, as "not Windows" clippy clean; Python 1702 passed before, nothing changed there | Not run yet. Tried on the real desktop: hide, show, notice, menu. Not tried: the menu with a real mouse, a restart of the taskbar |
| Videos play without stops (B43) | `b17af34` | 1716 passed, 0 failed, 9 skipped | Not run yet. Measured with a real video, without sound: no gap over 0.12 s before the first jump, 0.5 to 1.9 s for a jump, picture and sound at most 66 ms apart |
| Lessons with real pictures (ADR-035) | `803b04d` | 1728 passed, 0 failed, 9 skipped; Rust 64 + 4 | Not run yet. Search tried on real subjects (about 8 s for three pictures), the window with real pictures and made-up words. Not tried: a whole lesson written by the real model, how exact its marks are |
| Double clap opens the new window (ADR-036) | `a457088` | 1731 passed, 0 failed; Rust 64 + 4 | Not run yet. Checked that this computer finds the new program; not tried with a real clap |
| Window for videos and boards in the new look (ADR-037) | `a98247e` | 1734 passed, 0 failed | Not run yet. Seen with a real video, full screen, dark and light; not tried: pulling it with a real mouse, the weather and disk boards |
| Glass orb, windows come out of it (ADR-038) | `87c2824` | Rust 66 + 4 passed | Not run yet. Seen on the real desktop with three windows, opened and closed; not tried: a lesson, two screens, clicks through the drop |
| Every function tried through the real core (B45 to B59) | `b0f17f2` | 1765 passed, 0 failed, 8 skipped | About 260 calls with a made-up model and a temporary profile; a short live conversation with the real one (greeting, news, a lesson, a quiz). Not tried: mouse and keyboard on the real desktop, the camera views, and what needs an account or a device: Gmail, Calendar, Telegram, WhatsApp, printer, smart light |
| Files to people, and the paths of what was saved (B60 to B65) | `14138b4` | 1778 passed, 0 failed, 9 skipped | In Unigram everything up to the Send button; a real message was not sent |
| First start: greeting, setup with any model, tour, eyes, sounds (B66 to B73, ADR-039) | `266d9fe` | Python 1821 passed, 0 failed, 9 skipped; Rust 83 passed | The whole way seen in the real window with an imitated Ollama, in three languages. Not tried: real keys of the other services, an installed Ollama or LM Studio, the sounds by ear |
| After the setup: introduction in the middle, three choices with what they allow (B74 to B77) | `3f3c666`, `e685a7a`, `b877952` | Python 1829 passed, 0 failed, 9 skipped; Rust 83 passed | The whole way seen in the real window with an imitated Ollama, in Russian and Uzbek. Not tried: the first hello with a real voice |
| One installer with both parts, a release for every change on `main`, updates by themselves (ADR-040, B78 to B82) | the commit with this line | Python 1845 passed, 0 failed, 9 skipped; Rust 91 passed | A real installer of a trial name on Windows 11: installed over a folder with made-up data, updated itself twice (by difference and in full), uninstalled; the data stayed. Not tried: the workflow on `main`, an update from GitHub, the move from an installed 1.8 |

**Steps 1 to 3 are not complete yet.** In run 51411276040 the full suite passed on Windows and Ubuntu with Python 3.12 to 3.14, and the core without Qt passed on Windows, Ubuntu and macOS. The three full macOS jobs were cancelled because GitHub supplied no machine. In run 51421349710 the full suite passed on macOS for the first time, with Python 3.12. The failure of run 1636 was on 3.13, where the full suite passed in run 1645. On macOS with Python 3.14 the full suite has not run yet.

### Step 1: what the first run found

Run 1636 on b16706f: Windows passed on Python 3.12 to 3.14 and the PySide6 job passed. Ubuntu failed on all three versions and macOS on 3.13. GitHub never supplied a machine for the other two macOS jobs.

The Linux failure was reproduced locally on Ubuntu (WSL, Python 3.13). It is a defect of the application: a second JARVIS on the same profile could also consider itself the first. The fix is a lock held by the kernel, `core/instance_lock.py`.

### Step 3: what works without a window

- `python -m jarvis_core` converses in writing and runs tools. Voice uses the same code as before but has not been tried live. It needs a profile that is already set up, and refuses one that a running JARVIS uses.
- **It cannot approve anything.** An action that needs an approval is refused, because a terminal may belong to someone connected from elsewhere. A requested identity lock stays locked.
- Panels, videos, quizzes and images need the window. The battery, weather and system panels have since been moved to `core/panels.py` and show in the new window. Holo desk is still unavailable there.
- Without a microphone or speaker the conversation goes on in writing. Before, JARVIS kept reconnecting and never answered. This also applies to the Qt application.

### Step 4, first part: capabilities

- One `Capabilities` object says what this machine allows, with a reason in plain words.
- Four tools are no longer offered where they can do nothing. Outside Windows: reading notifications and pausing media when the person leaves. On Wayland or without a graphical session also: the screen agent and the chat takeover. On Windows nothing changes. On macOS, tools that only lack a permission stay.
- A new system check outside `core/system/` fails a test; older ones are listed, 139 at first, and may only become fewer.
- Opening a file, folder or address goes through `core/system/opening.py`. It replaces six copies in the browser tool, task panel, disk map, Obsidian plugin and clap listener. A name that looks like an option is refused. On macOS a refusal is now reported by the task panel, disk map and clap listener too. The older checks went from 139 to 127.
- The system volume moved unchanged to `core/system/volume.py`. The core no longer calls the tool above it to read the volume. Read and set on a real Windows computer; macOS and Linux only with simulated programs.
- Lock, screen off, restart and shutdown are in `core/system/power.py`, Wi-Fi in `network.py`, starting hidden programs and stopping them in `process.py`. The older checks went to 120.
- **Changed on purpose:** a refused restart, shutdown, lock or Wi-Fi change is now an error. Before, JARVIS said "done" even when the system had refused. On Windows the screen is locked by asking Windows, not by pressing Win+L, which Windows may ignore from a program.
- Not tried for real, because it would interrupt the person: restart, shutdown, lock, screen off and Wi-Fi. Tests replace the system commands. Stopping a program with its child is tested with real programs.
- Audio devices, cameras, presence, credentials and the single-copy lock stay where they are. Each is already one module with one interface for all systems, so moving them would change names and nothing else.
- With that the code of step 4 is done. It is complete when a full macOS run passes.

### Step 5, first part: monitors

- The five monitors (routines, presence, computer health, watched topics, own remarks) moved from `main.py` to `core/monitors.py`. The 20 tests of what they may say were written first and passed on the old code.
- **Corrected after review.** The first version said that every failed job was tried again after 5, 15, 60 and 300 seconds. That was true only for computer health: the other monitors caught their own errors and tried again at a fixed pace, without telling anyone. Now each monitor is one step, and `core/supervisor.py` alone does the repeating.

| Question | Answer |
|---|---|
| Handled on the spot | A message the session did not take is kept and delivered later (an own remark is dropped). One routine or one topic of several does not stop the others. A line the window cannot show is dropped |
| Goes to the supervisor | Every other failure of a step |
| Tried again after | 5, 15, 60, then every 300 seconds, but never sooner than the usual pace. Growing waits: presence and routines from 5, computer health and sleep from 10 and 5, provider choice from 15, own remarks from 60. **Watched topics have no growing waits**: always half an hour |
| The person sees | One line when a job fails, one when it works again, at most one failure line per job and hour, also across reconnects. The console has every failure |
| Session ends | The job is cancelled at once: no retry, no message. A cancelled answer inside a job counts as a failure, otherwise the job would vanish silently |

- A routine that is due while the scheduler keeps failing can start up to five minutes late. Before, the scheduler tried every five seconds for ever.
- The greeting, the briefing, the voice preparation and the removal of old conversations are tried once.
- Shown with the real main loop, a fake model and a monitor broken on purpose, 34 seconds: the old code opened 3 sessions, the new code 1. Both stop in 1.3 seconds.
- The monitors still live as long as one session, as before, so a routine cannot start while there is no connection to run it.

### Step 5, second part: `ToolGateway`

`core/tool_gateway.py` takes every call through the same stages: resolve the name in a trusted registry, normalise the arguments into a private copy, identify the caller, decide, ask a person when needed, run once, record. The places that finally run something ask it for a permit for exactly this tool and these arguments. Code that calls them directly fails and the attempt is recorded.

| Path | Before | Now |
|---|---|---|
| Built-in tools, actions, plugins | Checked in `_execute_tool` | Gateway; the registries refuse without a permit |
| Tools of connected apps (MCP and native), from the model, the plugin or the settings page | Only the service's own check | Gateway inside the service; `runtime.call` refuses without a permit |
| Tasks of connected apps | Own check | Gateway |
| Background agents, also research | Own list, handler called directly | Gateway with the same list; a question counts as no |
| Server body and its tasks | Own list, handler called directly | Gateway with the same list |
| Screen agent, chat takeover | Settings read before every action | Also a right that only their approved start gives, checked and recorded at each action |
| Telegram `/screen`, `/cam`, `/file`, `/undo` and the rest | Ran directly, past the computer permissions | Gateway |
| Flight search using the browser, reminders set by the cloud tool | Called the other tool's code directly | Gateway; the other tool's rules apply |

**Changed on purpose**

- With "observe screen" off, Telegram no longer gets pictures of the screen or the camera.
- While JARVIS is locked, Telegram gets only the status and what is waiting. A screen task or chat takeover stops when JARVIS is locked or plan mode begins.
- The flight search is refused in Chat mode and asks at the "ask" level, because it drives the browser.
- An argument of the wrong type is corrected when the meaning is clear ("5" for 5), otherwise refused with the reason.

**Bug fixed on the way (B15):** since the approval policy of phase 1, two functions in `telegram_remote.py` had the same name. The second hid the first, so the bridge could not open a connection.

**Record:** `logs/tool_calls.jsonl` holds tool, source, channel, action, argument names, a digest, duration and result status. No values. It is separate from `approvals.jsonl`, which would otherwise be pushed out by its size limit.

**Limits**

- One process: the gateway binds JARVIS's own code and what a model can ask for. It is no sandbox against hostile code in a plugin that the person installed and approved.
- Not tool calls, so not in the gateway: the person's own clicks in the window, media keys by hand gesture, and what a plugin does when the program starts.
- A tool that asks by itself (for example sending mail) is let through and then stopped by its own question in `core/confirm`, as before.
- The real screen agent, a real Telegram chat and a real MCP service on the internet were not tried. A local MCP server as a separate program was.

### Step 5, third part: the session

- `core/live_session.py` opens the connection, notices that it died and brings it back. `core/engine_choice.py` decides between Gemini Live and a local pipeline. `main.py` keeps what JARVIS does inside a session and went from 4,663 to 3,751 lines.
- 19 tests of today's behaviour were written first and passed on the old code. They run the real main loop; only the network client is replaced.
- **Fixed (B21):** a message typed while JARVIS waited, muted, for an expired session was lost. It now ends the wait and is answered.
- **Fixed (B22):** in the same situation JARVIS did not close.
- Changed besides: a message that waited for its chat to connect is now also watched for an answer.
- Still in `main.py`: sound, the reading of the model's answers, and the prompt. They are not needed apart for step 9.
- Not tried: a real voice conversation. That is the owner's check.

- Run 1647 failed in `test_situation.py`. The product was not at fault: the new session tests left a list filled for the tests after them. It was not seen here because the tests ran in four separate parts. They now clean up, and the whole suite is also run in one process before a push, as CI does.

### Step 9: connection for the Rust interface

- `python -m jarvis_core --connect` starts the core for an interface in another process. Nothing else opens the connection, so it is off by default.
- `core/system/endpoint.py` is the private pipe or socket, `core/ipc/messages.py` the closed list of messages, `core/ipc/gateway.py` the server, `jarvis_core/remote.py` the interface port behind it. `desktop/crates/protocol` is the Rust side; its types are written by `python -m core.ipc.rust` and a test fails when they are out of date.
- The interface starts the core and passes the endpoint and a random secret on stdin. When stdin closes, also after a crash, the core ends.
- **At this step it could not approve anything** (changed by step 7, below). A question is refused at once, the model is told, and the interface shows what was refused. There is no command that approves or runs a tool. Step 7 changes the first, never the second.
- **Fixed (B23):** a message typed in the first seconds, before the core had connected, was lost in silence. It now waits. The Qt window had the same fault.
- Failures that happen while no interface is connected are kept (the last 50) and shown to the next one.
- A round trip takes 0.2 ms on Windows.
- The media channel is designed (ADR-016) and not built.
- **Postponed:** the clap listener keeps its own Qt channel. It works, and the new window does not need it. It moves when Qt is removed.
- Not tested: a second Windows account trying to open the pipe. The test reads the access rules of the real pipe instead: one entry, this account.

### Step 7: approvals, session trust, Stop everything

Code done on Windows. Open: a check by hand with a real program, live voice, and a real lock of the computer.

**Approving in the new window**

- The core sends the question with an id and a one-time value. An answer must carry both; it says yes to that question only and never names a tool. The approval token stays in the core.
- The question is withdrawn when the window leaves or is replaced. Allow does nothing in the first 0.7 seconds, so a click meant for something else approves nothing. `Esc` refuses.
- JARVIS neither sees nor clicks its own new window.

**Allow until I lock or quit** (`core/trust.py`, `core/system/lock.py`)

- One chat, one plugin or one connected tool, one hour at most, in memory only. Never for destructive or privileged actions, and not from Telegram, the model or outside content.
- After JARVIS has read outside content, trust pauses for the rest of that request and the next one.
- Offered on Windows only. On macOS and Linux the lock state counts as unknown, so the person is asked each time.
- Lock and sleep messages were simulated. A real lock of the computer was not tested.

**Stop everything** (`core/stop.py`)

- Ends the answer, the open question, trust, running and waiting background tasks, connected apps, the screen agent and the chat takeover. Tasks planned for later stay planned. After it the interrupted answer can call no more tools.
- Reached from both windows, the tray, `Ctrl+Alt+F9` (Windows), a typed or spoken phrase in English, Russian or Uzbek, and `/stopall` in Telegram. It does not go through the model. What could not be stopped is named.
- A step already handed to the system, such as a file being moved, ends by itself.
- A spoken phrase acts as soon as it is recognised, so "stop everything except..." also stops everything.

**Also fixed (B24):** started by the new window, the core could not run plugins that a person had added: on Windows the new process waited for the core's input pipe and never began. Found by driving the real window.

**Checked in the real window** with a made-up model and a temporary profile: question, Allow, trust, a second call without a question, the typed stop, and a question again after it. The stop buttons were pressed in tests and in the Qt window without a screen; the shortcut was registered but not pressed. Live voice was not tested.

**Linux** (local Ubuntu): all passed but one test, which needs a display that this environment could not start; it passed separately with a display.

Texts of the questions come from the core in English.

**One setting for the computer** (`memory/computer_control.py`)

- Off, Ask or On instead of a mode, an access level and six switches, in the settings, beside the message field and at the first start. A new profile starts with Ask unless the person picks Off.
- **Off**: JARVIS answers and reads. **Ask**: opening programs, files, volume and windows run; the mouse and keyboard ask. **On**: they do not ask, for 60 minutes at most, then Ask. What always asked still asks in On.
- The question names the program. One answer holds until the next request, in that program only. "Until I lock or quit" is offered too. Both follow the rules of session trust: after JARVIS has read the screen or a page, each step asks again.
- Every step asks in terminals, the file manager, code editors, system settings and password managers; for keys that leave or close a program; for the clipboard; and for a described button that pays, sends or deletes.
- An answer is not used if another program is in front by then. JARVIS does not type into its own window: it gives the keyboard to the window behind.
- The screen agent asks once at the start of a task. Started from Telegram it asks at each step, as before.

**Migration**

| Before | After |
| --- | --- |
| Chat mode, or any switch off | Off |
| Agent, "Ask for approval" | Ask, and still about every action until the person picks Ask again |
| Agent, "Approve for me" | Ask |
| Agent, Full access still running | On, until the same moment |

A test goes through all combinations and checks that none allows more than before. The old values stay in the settings and are copied to `config/backups/computer-control-before.json`; the copy holds no key. To go back to an older version, close JARVIS and run:

```powershell
.venv\Scripts\python -c "from memory.config_manager import restore_old_computer_control as r; print(r())"
```

**What is lost on purpose:** the six separate switches. Looking at the screen on request cannot be switched off alone any more; whoever had it off keeps it off while the setting is Off.

**What is stricter:** with Ask, using the mouse and keyboard from Telegram needs an answer at the computer. Before, "Approve for me" let it run.

**Also fixed (B25):** the window title in `focus_window` was put into a PowerShell command, so text from the model could run any command. It is now passed as data; the same on macOS.

**Limits:** a click at given coordinates cannot be judged by its meaning, so an answer for a program covers all ordinary clicks in it. JARVIS's own browser runs without questions, as before. Where a lock cannot be detected (macOS, Linux), each step asks.

**What run 1650 found**

- Ubuntu, 3.12: a test asked its question before the connection had become the interface, so the question was refused, as it should be. The test now waits for the first state.
- macOS, 3.12: the queue for new connections held one entry, and the sixth visitor was turned away. It now holds 16; how many may stay is still limited in `core/ipc/gateway.py`.
- macOS, 3.12, open: `test_busy_port_is_reported_and_can_be_retried` found the port of the phone dashboard still taken right after it was released. Likely cause: the system keeps a closed connection for a while. Not reproduced here, not changed.

**Part 4 on Linux** (local Ubuntu): all passed but `test_screen_find_scales_image_pixels_to_virtual_desktop`, which needs a display that this environment does not provide reliably. CI has one.
