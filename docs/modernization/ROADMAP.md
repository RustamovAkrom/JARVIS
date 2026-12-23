# Modernization roadmap

Branch `modernization/v2`. Revised 2026-12-23 for the owner's new product direction. A task is ticked only after its check has been run. The earlier `docs/architecture/modernization-roadmap.md` remains as history.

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

Details, checks and results in `PHASE_2_PLAN.md`.

- [ ] 1 CI for this branch
- [ ] 2 `UiPort`
- [ ] 3 Start without Qt
- [ ] 4 Platform adapters
- [ ] 5 Divide `main.py`
- [ ] 6 Settings and credentials
- [ ] 7 Fewer questions, session trust, Stop everything
- [ ] 8 Smaller tool list
- [ ] 9 Connection for the Rust interface

Exit: the core starts and answers without Qt installed, on all three systems in CI; the Qt application still does everything it did, except for listed and approved changes.

Beside Phase 2, without holding it up: a clickable design prototype (`PROTOTYPE.md`), waiting for the owner's review.

## Phase 3: Rust foundation

- [ ] Prototype in GPUI Kit and Slint on the three systems. **Decision on ADR-008**
- [ ] Connection to the core with generated types; start, health check and restart of the core
- [ ] Native adapters: tray, notifications, shortcuts, theme, displays, autostart
- [ ] Design tokens and base components; en, ru, uz; keyboard and screen reader from the first screen

Exit: the prototype holds a text conversation with the real core on real Windows, macOS and Linux desktops, and meets the limits in ADR-008.

## Phase 4: Redesigned interface

- [ ] Conversation and voice; confirmations and Stop everything; Activity; Library; Settings; Extensions; quick bar
- [ ] Feature merges from `PRODUCT.md`; optional extensions
- [ ] Opt-in preview, then default, with the Qt interface selectable for one release

Exit: every task kept in the feature audit can be done in the new interface; accessibility criteria met.

## Phase 5: Computer Use and advanced AI

- [ ] Benchmark first: success, time and wrong actions of today's agent
- [ ] `agent-desktop` evaluation (ADR-010); elements first, vision second
- [ ] Control indicator, pause when the person moves the mouse, history
- [ ] Hints over the screen: outline a control, point at it, explain it
- [ ] Interrupt JARVIS by voice, on speakers as well as headphones
- [ ] Memory search measured, then ADR-013 reviewed

## Phase 6: Security, reliability, performance

- [ ] Restricted plugins; dependency scan; tests with hostile content; eight-hour run; optimisation against the targets

## Phase 7: Packaging and release

- [ ] Signed installers and updates for the three systems; Rust and Python checks in CI; licence decision ADR-007 carried out

## Phase 8: Production readiness

- [ ] The full validation list of `CROSS_PLATFORM.md` on each system; upgrade and rollback; final report. A system that does not pass is released as a preview, or not at all
