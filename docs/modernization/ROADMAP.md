# Modernization roadmap

Branch `modernization/v2`. A task is ticked only after its check has been run. The earlier `docs/architecture/modernization-roadmap.md` remains as history.

## Phase 0: Discovery. Complete

- [x] Repository audit, baselines, security and dependency review
- [x] Skydive and Rust framework research
- [ ] Owner's decisions on ADR-001 to ADR-007

## Phase 1: Stabilization. Implemented, awaiting review and CI

- [x] Fix confirmed bugs B1 to B6 (`MIGRATION_STATUS.md`), each with a regression test
- [x] One policy gate (`core/tool_policy.py`) for all tools, and enforcement in Computer Use (S1, S2, S3)
- [x] Encrypt the Gemini key with migration and rollback (S4)
- [x] Approval policy: desktop-only for high risk, destructive and privileged actions, with tests
- [ ] Encrypt plugin and provider credentials (rest of S4)
- [x] Dashboard on demand with HTTPS (S5); fix logging and elevation (S6, S7)
- [ ] Check by hand: phone pairing, a screen-agent task, live voice, `/approve` and `/deny` from a real Telegram chat
- [ ] CI: Ruff error rules as a gate, run on this branch

Exit: suite green on all CI platforms; every tool classified; no plaintext key after migration.

## Phase 2: Backend modernization

- [ ] `UiPort` protocol; Qt adapter; headless start
- [ ] `SessionSupervisor`; isolate monitors from the voice session
- [ ] Split `main.py` behind characterization tests
- [ ] Typed settings schema separate from secrets
- [ ] Tool search and smaller schemas; cached plugin manifests
- [ ] Memory: SQLite with full-text and optional local embeddings, provenance and expiry
- [ ] Audit log and structured logging

Exit: backend runs and passes tests with no Qt import.

## Phase 3: Rust foundation

- [ ] Slint spike against ADR-003 criteria. **Stop or go decision**
- [ ] IPC gateway, generated types, contract tests on both sides
- [ ] Shell, supervisor, design tokens, themes, translations (en, ru, uz)

## Phase 4: Frontend migration

Order: status and voice, chat, confirmations, tasks and activity, settings, memory, plugins, monitoring, then visual plugins.

- [ ] Declarative panel format and Qt panel host
- [ ] Parity checklist; opt-in preview; new default with fallback

## Phase 5: Computer use

- [ ] Instant stop key; pause when the user moves the mouse or types
- [ ] Windows UI Automation first, vision second
- [ ] Changed-region capture for faster perception
- [ ] Overlay: target highlight, agent cursor, guide mode
- [ ] Per-app rules; deterministic risk rules; replayable history
- [ ] Task benchmark on test apps: success rate, time, false actions

## Phase 6: Security and performance

- [ ] Plugin capabilities and restricted workers; dependency CVE scan; injection test set; optimisation against targets

## Phase 7: CI and release

- [ ] Rust format, lint, test and audit; type checking on new modules; coverage floor; signing; locked dependencies

## Phase 8: Production readiness

- [ ] Full regression, clean install, upgrade and rollback tests; documentation; final report

## Dependencies

Phase 3 needs `UiPort` from Phase 2. Phase 5 safety work needs the tool gate from Phase 1, and its overlay needs Phase 3. Stop, pause and per-app rules can ship earlier in Qt.
