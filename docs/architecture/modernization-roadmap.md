# JARVIS modernization roadmap

This is the working checklist for the `glm-ui-ux-modernization` branch. Check
off an item only after its implementation exists and its stated verification
has passed. Revisit the unchecked items in order, keeping each change narrow and
backward compatible. The project-wide scope and constraints remain in
`codex-promt.md`, which is no longer in the repository; architecture findings and historical
verification are in [`current-architecture-audit.md`](current-architecture-audit.md).

## 1. Establish safe working practices and baselines

- [x] Confirm the target branch and preserve the existing user worktree.
- [x] Record architecture, known risks, and repeatable test invocation.
- [x] Record an import-only baseline and explicitly note that it is not desktop
  time-to-interactive measurement.
- [ ] Measure end-to-end startup, panel construction, idle CPU, and memory on a
  repeatable supported Windows host.

## 2. Stabilize runtime and configuration boundaries

- [x] Add versioned, additive config migration that preserves unknown fields.
- [x] Validate and reload the supported language and task-parallelism snapshot.
- [x] Publish changed-key config notifications after successful atomic writes.
- [x] Extract assistant task command validation behind a Qt-free service.
- [x] Add bounded exponential reconnect backoff and focused regression tests.
- [ ] Continue reducing `main.py` and main-window ownership with behavior tests
  around each extracted service.
- [ ] Audit worker ownership, cancellation, and shutdown paths; fix only
  demonstrated leaks or races.

## 3. Finish localization and UI consistency

- [x] Move UI catalogs to external English, Russian, and Uzbek JSON files.
- [x] Add literal-string coverage scanning and catalog placeholder validation.
- [x] Retranslate catalog-backed widget text on language changes.
- [x] Add a CI gate that fails for untranslated strings and catalog integrity
  problems; focused verification: strict scan clean and `tests/test_i18n.py`
  **10 passed** (2026-12-06).
- [x] Include onboarding's `_t` helper in static coverage; add the one missed
  country prompt to all three catalogs and assert scanner visibility. Strict
  scan clean; localization tests **10 passed** (2026-12-06).
- [ ] Extend localization coverage to dynamic/direct widget strings and screens
  not yet catalog-backed; review visually in all supported languages.
- [ ] Add consistent loading, empty, error, and accessibility states to the
  remaining UI panels.

## 4. Improve startup and responsiveness

- [x] Defer the screen processor import until the vision action is invoked.
- [x] Record the measured import-only change and its limits in the architecture
  audit.
- [ ] Profile full application startup and identify the largest user-visible
  delays before optimizing further.
- [ ] Move demonstrated blocking I/O off the Qt thread and bound caches and
  background-worker lifetimes.
- [ ] Compare repeatable before/after measurements; report only measured gains.

## 5. Native dependency and release compatibility

- [x] Establish the documented CPU floor from the current declared release set:
  SSE4.1 due to prebuilt CTranslate2; document NumPy's source build option and
  the limitations of that evidence in the native dependency audit.
- [ ] Inventory and inspect the actual bundled native extensions and their
  binary CPU features, including NumPy, OpenCV, Qt, codecs, and CTranslate2.
- [ ] Validate the actual packaged binaries on a legacy x86-64 CPU or credible
  legacy CPU emulator; a successful build on a modern runner is insufficient.
- [x] Implement a standard-library startup probe that isolates critical native
  imports, recognizes Windows illegal-instruction child exits, and formats an
  actionable diagnostic; focused startup tests passed **9 tests**.
- [ ] Verify preflight behavior against the final frozen application and
  improve failure attribution when a child import terminates abnormally.
- [ ] Make the release build reproducible and inspect the final installer for
  dependency versions and intended binaries.
- [ ] Publish the minimum supported CPU requirement and remaining limitations
  in user-facing release documentation.

## 6. Regression and release readiness

- [x] Add targeted regression coverage alongside the configuration,
  localization, startup-import, task-command, and reconnect slices.
- [ ] Run the complete test suite and configured static checks after the final
  implementation changes.
- [ ] Exercise Windows packaging, Velopack update flow, installer startup, and
  clean upgrade behavior.
- [ ] Review the final diff for accidental scope changes and update all status
  entries with verification evidence.

## Working status

Latest full-suite verification: **766 passed, 8 skipped, 2 warnings, 67
subtests passed** (2026-12-06). `tests/test_i18n.py` passed **10 tests** and the
strict catalog scan was clean. Ruff is not installed in the active environment,
so the configured static-analysis check remains unverified.

The next work is to inspect actual Windows package binaries and improve the
native compatibility release checks. Localization coverage remains incomplete
for direct and dynamic UI text. The Athlon II is below the current documented
SSE4.1 floor while CTranslate2 ships as a prebuilt dependency; do not claim it
works until either the dependency build changes or a validated alternative is
packaged.
