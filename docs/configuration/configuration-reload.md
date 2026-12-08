# Configuration reload behavior

## Current behavior

`memory.config_manager` reads the current JSON file when a getter is called;
there is no process-wide parsed-config cache. The desktop now checks config
file metadata every 1.5 seconds, and only reads the file when its fingerprint
changes. The shared write path also offers a scoped in-process notification
API: `subscribe_config_changes(callback)` reports a frozen `ConfigChange`
containing changed key names after an atomic write succeeds. It never includes
values. Callbacks run on the writer's thread, should be unsubscribed when their
owner is disposed, and should queue UI work to the UI thread. Observer exceptions
do not affect persistence. A small validated snapshot accepts only the UI
language and task parallelism for reload. Malformed or unsupported candidates
leave the previous snapshot active. Direct edits by another process do not emit
the in-process notification; metadata polling detects those edits in the
desktop runtime.

| Setting class | Current application behavior |
| --- | --- |
| UI language | General and Voice & Audio settings copy and accessibility names retranslate after a local or external change. Other active screens remain incomplete and may require reopening/restarting. |
| Theme/accent | Applied through the theme token and manager APIs while the UI is running. |
| Provider profile | Saved as one atomic operation; the active session is reconnected through the provider panel callback. |
| In-process config observers | Receive changed key names after a successful save; each owner decides whether a safe live apply is available. |
| Background task parallelism | External changes are validated and observed; the active limit still applies only when `TaskEngine` is created. Recreate that engine to apply it. |
| Audio devices and live-session tuning | Applied at the owning session boundary; some changes restart streams or reconnect the model. |
| Plugin/runtime paths | Read during subsystem initialization; restart the owning subsystem or application. |

Direct edits to JSON are seen by later getters but do not automatically invoke
the corresponding runtime action. Invalid JSON is not silently overwritten by
`update_json`; loading APIs that provide safe defaults may still report a
fallback while the write path refuses to replace the unreadable file.

## Remaining reload work

The current snapshot covers only `ui_language` and `tasks_max_parallel`. Extend
it by settings group with strict validation, consumer ownership, and explicit
apply/reinitialize behavior. Subsystems that cannot apply changes safely should
declare restart requirements. The desktop timer polls metadata only and the
snapshot store reads file contents after a change; do not expand this into
repeated full-file parsing from UI code.

## Notification verification

Tests cover changed-key notifications, unsubscribe behavior, observer error
isolation, suppression of notifications after failed writes, metadata-based
reload, validation failure recovery, and MainWindow language application.
Reload remains intentionally partial; provider, audio, theme, task engine, and
other runtime settings have their own apply/restart boundaries.

Focused snapshot, MainWindow, migration, camera-config, task-setting, and
startup-import tests: **28 passed**. At that increment, the full suite was **736 passed, 8
skipped, 0 failed, 67 subtests passed** in 28.61 seconds with a workspace-local
profile.
