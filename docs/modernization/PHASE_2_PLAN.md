# Phase 2 plan: a backend that stands on its own

Status: **waiting for the owner's approval. No code has been written.**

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
| Tests | 882 passed, 7 skipped on Windows |

## Steps

Each step is one or more commits that work on their own, with the full suite passing before the push. Order matters: every step uses the one before.

| # | Step | Result | Check |
| --- | --- | --- | --- |
| 1 | **CI for this branch** | Tests run on the three systems for every push here | The run is green, or its failures are listed and fixed first |
| 2 | **`UiPort`** | The 44 members become one typed interface with five parts: conversation, status and audio, confirmations, panels, settings events. The Qt window is its first implementation | Tests with a recording fake; no direct window access left in `main.py` |
| 3 | **Start without Qt** | `python -m jarvis_core` runs with a console interface. Single instance and the clap listener no longer need Qt | A CI job without PyQt6 installed starts the core and holds a conversation with a fake AI, on the three systems |
| 4 | **Platform adapters** | `core/platform/` and the `Capabilities` object. Existing code is moved, not rewritten. Unavailable tools are not offered to the model | Contract tests on the three systems; the list of old system checks only shrinks |
| 5 | **Divide `main.py`** | Separate parts for tool calls, the AI session, and monitors. A failing monitor no longer ends the conversation | Tests of today's behaviour written first; a test that breaks a monitor on purpose |
| 6 | **Settings and credentials** | A typed settings file with a version, and all credentials protected as the Gemini key is. One plugin switch instead of two | Migration tests on copies: old file, damaged file, interrupted write, and the way back |
| 7 | **Fewer questions** | The levels, session trust and single computer control from `PRODUCT.md`; one Stop everything | All present approval tests stay. New tests: trust ends on lock, quit, time and stop; never from Telegram; never after outside content; migration never widens access |
| 8 | **Smaller tool list** | A base set, and others found by search. Plugin information cached, so plugins load when first used | Tokens per session and start time before and after; a fixed set of requests still picks the right tool |
| 9 | **Connection for the Rust interface** | Named pipe or Unix socket with versioned messages from one schema. Off by default. A closed list of commands and none that runs a tool directly | Tests for another user, wrong secret, wrong version, oversized and broken messages, and reconnecting |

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
- [ ] Full suite passes on the three systems
- [ ] No new system check outside the adapters
- [ ] Credentials are protected, and migration and return were tested
- [ ] Approval tests from Phase 1 still pass unchanged, except where ADR-011 replaces a rule, each listed
- [ ] Start time, idle load and tokens measured again and recorded
- [ ] Documents updated, committed and pushed

## Decisions needed

1. This plan.
2. ADR-011: session trust replaces "every sensitive call asks again".
3. ADR-007, the licence, before the next public release. It does not stop Phase 2.

ADR-008 and ADR-010 are tested before they bind, in Phases 3 and 5.
