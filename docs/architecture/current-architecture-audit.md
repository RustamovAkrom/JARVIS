# Current architecture audit

## Scope and baseline

This audit describes the `glm-ui-ux-modernization` working tree as inspected on
2026-12-05. It includes substantial pre-existing uncommitted work; that work was
reviewed but is not attributed to this modernization. No user changes were
discarded or reset.

Baseline command:

```powershell
$env:JARVIS_PROFILE_DIR = Join-Path $env:TEMP "jarvis-modernization-baseline-<pid>"
python -m pytest -q -p no:cacheprovider --basetemp .pytest-tmp --tb=short
```

Initial result: **698 passed, 8 skipped, 1 failed**. The failure was
`tests/test_monochrome_theme.py::test_theme_mode_is_persisted_independently`:
the test expects `QSettings` to persist its value to the Windows-native
settings backend, which is not writable in this managed environment. The test
now injects an INI-backed settings store in a temporary directory, avoiding
host registry access while exercising the same persistence path. The
after isolating that test, the full-suite result was **699 passed, 8 skipped,
0 failed, 67 subtests passed**. After adding task configuration and external
locale catalogs, the current full suite is **704 passed, 8 skipped, 0 failed,
67 subtests passed**. This run explicitly set `JARVIS_PROFILE_DIR` to a
workspace-local directory; without it, five tests attempted writes under the
restricted real Windows user profile. The project venv does not contain Ruff (`python -m ruff
check .` reports `No module named ruff`). An earlier baseline attempt using
pytest's default cache/temp paths also hit sandbox permission errors; subsequent
runs use workspace-local temporary storage and disable the cache provider.

Application startup, time-to-interactive, idle CPU, and idle memory were not
measured. Running the full desktop application requires interactive audio,
display, network, and user-profile access not available in this audit. No
application-level performance improvement is claimed. Several existing
self-tests contain microbenchmarks, but those are not a substitute for
application-level measurements. A separate five-run import-only baseline now
exists in `performance-baseline.md`; it isolates Python imports and should not be
interpreted as interactive startup timing.

## Runtime and dependency map

- `main.py` is the executable entry point and owns the live assistant
  orchestration, Gemini session loop, audio/session coordination, and shutdown.
  CLI dispatch runs before the desktop runtime.
- `gui/app/main_window.py` owns the main Qt window, most panel construction,
  Qt-thread state updates, and UI-facing callbacks. `ui.py` is a compatibility
  facade and `gui/app/chat_store.py` owns persistent chat history.
- `core/` holds runtime paths, persistence helpers, permissions, plugin
  lifecycle/isolation, sensors, desktop services, and background task engines.
- `actions/` self-describe runtime tools; `plugins/` provide optional extension
  integrations; `providers/` implements the optional STT/LLM/TTS pipeline.
- `memory/config_manager.py` owns most preference access. `core/user_data.py`
  provides locked, atomic JSON updates. `core/runtime_paths.py` resolves
  resource and user-data roots. The config writer publishes changed-key-only
  in-process notifications after successful writes. The desktop checks file
  metadata and reloads a validated snapshot of UI language and task parallelism;
  invalid candidates retain the previous snapshot.
- `memory/translations.py` loads phrase-keyed English/Russian/Uzbek catalogs
  from `locales/ui/`; `core/i18n.py` supplies a stable lookup wrapper. The
  literal-call/settings scanner covers 398 opted-in call sites (340 unique
  phrases) with no untranslated phrases. General Settings retranslates its
  active page after a language change; most other screens still need migration
  and direct widget text remains outside the scan.
- The Qt UI and runtime communicate through signals and narrow callbacks in
  several places. `core/sensor_registry.py` has a scoped subscription model.
  There is no single application-wide event bus; introducing one is not
  justified by the current evidence.
- Background work uses a mix of asyncio, named threads, subprocesses, and the
  task engine's scheduler/workers. `core/plugin_isolation.py` and
  `core/plugin_runtime.py` own process-worker lifecycle for isolated plugins.
- Assistant-facing task command validation and dispatch now live in the
  Qt-free `core/tasks/commands.py` service. `gui/app/main_window.py` remains a
  compatibility adapter that supplies the UI-thread refresh signal and log
  callback; task panel CRUD and refresh wiring still live in that large module.

## Findings

### Strengths to preserve

- The application already has distinct Core, UI, action, plugin, provider, and
  connected-app areas. Dynamic discovery is part of the public extension
  behavior and should remain compatible.
- Optional imports are deferred in high-cost paths, including model/audio
  dependencies and provider panel setup.
- Mutable JSON writes use a cross-process lock and atomic replacement, and
  malformed existing JSON is not silently overwritten.
- Task storage is checkpointed and its engine has explicit cancellation and
  shutdown controls. Plugin isolation has bounded process cleanup.
- Existing tests cover permissions, tool schemas, task persistence, plugin
  lifecycle, provider calls, Qt facades, and UI settings.

### Risks and bottlenecks

- `main.py` and `gui/app/main_window.py` are large ownership surfaces. Their
  size makes unrelated changes difficult to review and increases the cost of
  understanding thread/UI interactions. Refactor by moving cohesive units
  behind existing interfaces, not by replacing either file wholesale.
- Config is JSON, but operational preferences and credentials still share a
  large `api_keys.json` structure and numerous getter/setter functions. Atomic
  persistence is strong; validation and ownership boundaries are inconsistent.
  A v0-to-v1 additive migration now preserves unknown keys and secrets, plus a
  narrow validated reload snapshot for UI language and task parallelism. There
  is still no comprehensive root schema. No Pydantic dependency is present.
- Localization now has external JSON catalogs and a coverage scanner for
  literal helper calls. Phrase-key fallback can still leave English text in a
  translated interface when strings are dynamic or bypass the helpers, and
  runtime language application is not uniformly reactive.
- UI components sometimes read and mutate config/Core modules directly. The
  existing callbacks, Qt signals, runtime adapters, and registries should be
  used to reduce this coupling incrementally.
- Worker ownership varies by subsystem. Named threads and bounded shutdowns
  exist, but daemon threads and fire-and-forget tasks require continued review
  for cancellation, error reporting, and owner cleanup.
- Ruff is declared/configured in the project but absent from the active venv;
  therefore static-check coverage is currently incomplete in this environment.
- Theme persistence is backed by Qt `QSettings`; tests now isolate it with an
  INI file instead of requiring access to the host registry.

## Localization and UI review

Supported languages are English (`en`), Russian (`ru`), and Uzbek (`uz`). The
translation layer has safe fallback behavior for unknown phrases and preserves
missing format placeholders through `core.i18n`. `locales/ui/*.json` is now the
catalog source and `tools.i18n_coverage` detects missing literal helper calls.
The General Settings page refreshes its labels, country placeholder, and
accessibility names immediately after a language change. Other widget state,
tooltips, dialogs, dynamic text, and app-wide live switching still need review.

The UI already has a token/theme system, settings registry, panels, components,
and chat/task stores. The main window remains a large module, so new work should
be placed in existing focused packages where ownership is clear. Keep
PyQt6/PySide6 compatibility behavior and the existing visual identity; do not
copy a different product's HUD wholesale.

## Risk assessment

| Area | Risk | Reason |
| --- | --- | --- |
| Config migration | High | Credentials, user settings, and legacy config compatibility share persisted state. |
| Localization extraction | High | Hundreds of existing phrase lookups and live widget updates may depend on exact text. |
| Runtime/thread lifecycle | High | Voice, Qt, asyncio, subprocess, and plugin workers cross ownership boundaries. |
| UI modularization | Medium-high | The main window is large, but seams and panel packages already exist. |
| Task engine cleanup | Medium | Existing persistence and shutdown tests provide a useful safety net. |
| Documentation and audit tooling | Low | Can be added without changing runtime behavior. |

## Recommended sequence

1. Keep the current branch and protect the uncommitted tree; establish repeatable
   tests with workspace-local temporary data and isolate host-specific settings.
2. Add measurable startup/import and panel-construction baselines before
   attempting performance refactors.
3. Define validated schemas at narrow config boundaries, starting with
   non-secret preferences; retain existing JSON paths and migrate old values
   without moving secrets.
4. Continue localization by moving dynamic and direct widget strings to the
   external catalogs, preserving the existing translation API.
5. Extract cohesive UI panels and service interfaces from `main_window.py` only
   when their current owners and signal contracts are covered by tests.
6. Review worker/task lifecycle by owner, then add targeted cancellation and
   shutdown regressions before changing scheduling behavior.
7. Compare final measurements with the baseline and document limits rather than
   claiming unmeasured gains.

## First implementation slice

During this modernization, the provider panel's Apply path was updated to save
the explicitly selected Online/Offline runtime selection along with its
profile. Its regression test now counts the shared atomic config writer rather
than monkeypatching `Path.write_text`, which the current persistence layer does
not call. The Qt provider self-test also imports QtWebEngine before creating a
`QApplication`. Verification: `python -m providers._tests` with an isolated
temporary profile: **103 passed, 0 failed**.

The theme persistence test was also isolated from host settings storage.
Verification after these changes: full pytest suite, **699 passed, 8 skipped,
0 failed, 67 subtests passed** in 22.06 seconds. Two upstream deprecation
warnings remain, from `google.genai` typing compatibility and MCP's deprecated
HTTP transport factory.

## Configuration and localization slice

Task concurrency now reads from one validated configuration getter shared by
both task startup paths. The default remains 2, accepted values are clamped to
1–4 on read, and the save API rejects invalid values. External English,
Russian, and Uzbek catalogs are packaged through `JARVIS.spec`; the scanner
reports zero untranslated literal helper phrases and no catalog/placeholder
issues. Verification: focused configuration/localization tests **10 passed**;
strict localization scan clean; full pytest suite **704 passed, 8 skipped, 0
failed, 67 subtests passed** in 24.81 seconds with a workspace-local profile.

The main JSON config now has a narrow `config_schema_version` v1 migration.
Legacy configs gain the existing task concurrency default and version marker
without changing credentials or unknown extension keys. Future versions are
left untouched; read-only profiles continue using safe accessor defaults.
Focused migration/configuration regressions passed **34 tests and 7
subtests**. The current full-suite result after configuration migration and
reactive settings changes is **715 passed, 8 skipped, 0 failed, 67 subtests
passed** in 23.72 seconds with a workspace-local profile.

The shared writer now publishes a frozen `ConfigChange` with changed key names
only. Listener failures are isolated, unsubscribe is explicit, and failed
writes emit no notification. These notifications are in-process; external file
edits still have no watcher or validated snapshot. Config migration and
notification tests: **28 passed, 3 subtests passed**. At this point in the
incremental history, the full suite was **719 passed, 8 skipped, 0 failed, 67
subtests passed** in 24.26 seconds with a workspace-local profile.

## Task command boundary slice

Assistant-facing task actions were moved from the UI facade into
`core/tasks/commands.py`. The service accepts an engine through a protocol,
validates and dispatches commands without Qt, and reports changed snapshots
through an optional callback. The existing facade method remains as a
compatibility adapter and queues those snapshots using the existing Qt signal.
This extracts command policy but does not yet move task panel lifecycle and
direct panel actions out of `main_window.py`. Verification: focused task tests
**17 passed**; full pytest suite **709 passed, 8 skipped, 0 failed, 67
subtests passed** in 24.57 seconds with a workspace-local profile.

## Reactive localization slice

Settings rows and sections can retain source phrases and retranslate visible
labels and control accessibility text through an injected translator. General
Settings and Voice & Audio opt into that behavior; their visible copy updates
after a language selection. The coverage scanner includes translator-enabled
setting rows and sections. At this stage the catalogs covered 351 discovered
phrases; other settings pages and the rest of the application still need
reactive retranslation support. The focused current regression is recorded in
the localization coverage document; this historical full-suite result was
**710 passed, 8 skipped, 0 failed, 67 subtests passed** in 27.70 seconds.

## Startup import slice

The measured import trace showed `actions.screen_processor` was loaded
eagerly despite being used only by the explicit screen/camera vision action.
Its import now occurs in that action branch. Five fresh-process runs measured
median import-only time falling from 1726 ms (simulated prior eager order) to
1643 ms (lazy order), an 83 ms / 4.8% reduction. A subprocess regression
verifies that `import main` leaves the screen processor unloaded. End-to-end
desktop launch and time-to-interactive remain unmeasured. Verification: lazy
import regression passed; full pytest suite **720 passed, 8 skipped, 0 failed,
67 subtests passed** in 27.95 seconds with a workspace-local profile.

## External configuration reload slice

The desktop starts a 1.5-second metadata timer after window construction. It
reads the config file only when its fingerprint changes and validates a small
immutable snapshot containing `ui_language` and `tasks_max_parallel`. Invalid
JSON, unsupported languages, future schema versions, and out-of-range worker
limits leave the previous snapshot active. External language changes update
the MainWindow language state and General Settings page; external worker-limit
changes are reported as requiring TaskEngine recreation. Camera index and OS
settings now use typed accessors and the atomic config writer instead of direct
file rewrites in the vision module. Focused config, camera, notification,
migration, task-setting, and startup-import tests: **28 passed**. Current full
suite: **736 passed, 8 skipped, 0 failed, 67 subtests passed** in 28.61 seconds
with a workspace-local profile. This is not
a comprehensive config schema or a live-reload path for every setting.

Subsequent localization increments make General, Voice & Audio, and Assistant
Identity and Conversation Memory settings copy react to language changes,
including dynamic feedback while retaining user-entered values. A shared Qt
widget-tree translator also updates catalog-backed live text when manual or
external config changes the language. Locale loading rejects duplicate JSON
keys instead of silently accepting the last value. Focused localization tests
passed; strict i18n scan reports **487 call sites / 417 phrases** with no
missing catalog coverage. The final widget-tree increment passed the full suite:
**741 passed, 8 skipped, 67 subtests passed** in 26.60 seconds. `compileall`
passed for the touched UI and test modules.
