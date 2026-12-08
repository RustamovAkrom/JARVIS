# Configuration schema and migration

## Current storage model

JARVIS already uses JSON for mutable user configuration. `core.runtime_paths`
chooses the user-data root; `memory.config_manager` exposes preference-specific
getters and setters; and `core.user_data.update_json` takes a process lock and
atomically replaces a JSON object. `config/api_keys.json` remains a legacy name
for the main configuration file. It contains both credentials and preferences,
so it must remain private and must not be copied into ordinary defaults files.

This project does not currently depend on Pydantic. The existing configuration
boundary is retained instead of adding a second configuration engine. Validation
is performed by accessors and save functions; it is not yet a strict schema for
the complete root document. Unknown root keys are preserved for plugin and
backward compatibility.

## Versioned configuration schema

`config_schema_version` is now `1`. A legacy unversioned object migrates
additively on first load or successful save: it receives the existing
`tasks_max_parallel` default (`2`) and the version marker. Existing values,
credentials, and unknown extension keys are retained. Malformed task limits are
not rewritten by migration; the accessor continues to clamp them safely.
Versions newer than this application are returned without downgrade or rewrite.
If migration cannot write a read-only profile, loading falls back to the legacy
object and existing accessors supply safe defaults; the next successful save
can persist the migration.

This is a migration runner for the narrowly defined v0-to-v1 change, not a
strict schema for every root key. It does not validate arbitrary provider
payloads or move credentials.

## Validated settings in this slice

| Key | Type | Default | Accepted range / behavior |
| --- | --- | --- | --- |
| `tasks_max_parallel` | integer | `2` | `1` through `4`; reads clamp out-of-range values and use the default for invalid values; writes reject invalid values. |
| `camera_index` | optional integer | automatic selection | Non-negative integer; invalid legacy values are ignored and writes reject them. |
| `os_system` | enum string | detected host OS | Normalized to `windows`, `mac`, or `linux`; unknown values use host detection. |

Both the legacy desktop task-engine helper and the current `TaskRuntime`
bootstrap now use `get_tasks_max_parallel()`. Existing configuration without
the key keeps the previous two-worker behavior. The setting is sampled when the
engine is created; changing the JSON while an engine is running does not resize
its worker pool.

Other configuration keys remain validated by their existing focused
accessors, including UI language, presence, wake-word threshold, provider
selection, update preferences, workspace paths, and computer permissions. This
table is intentionally scoped to settings with a schema change in this phase;
it is not a claim that every stored key has been inventoried.

The vision module now uses the typed camera/OS accessors rather than reading
and rewriting `api_keys.json` directly. Camera index saves go through the
shared lock and atomic writer, preserving credentials and unrelated extension
settings.

## Secrets and compatibility

- API keys, OAuth tokens, and other credentials stay in their existing private
  credential stores/configuration areas. They are never emitted to defaults or
  locale files.
- Existing single-file configuration remains readable. Version 1 adds only the
  task concurrency default during migration; other settings retain their
  existing defaults and accessors.
- The root document still lacks comprehensive field validation and complete
  versioned migrations for every historical setting group.
- Atomic read-modify-write and preservation of unknown keys are compatibility
  requirements for future schema work.

## Next schema work

Inventory stable user-preference groups (appearance, audio, task runtime,
updates, and provider selection), then add typed validation and numbered
migrations group by group with fixtures for missing, malformed, legacy, and
valid data. Do not validate or rewrite secret/provider payloads through a
generic schema until their dynamic provider fields and migration behavior are
explicitly modeled.

## Verification

Migration/configuration/notification regressions: **28 passed, 3 subtests
passed**. At the time of the schema/configuration increment, the full suite was
**736 passed, 8 skipped, 0 failed, 67
subtests passed** with a
workspace-local profile. Coverage remains intentionally narrow: this does not
validate every persisted setting. A partial metadata-triggered reload path
supports only UI language and task parallelism; see `configuration-reload.md`
for apply boundaries.
