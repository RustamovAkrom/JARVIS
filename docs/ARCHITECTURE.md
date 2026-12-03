# JARVIS architecture

JARVIS separates the desktop UI, runtime orchestration, tool registries, providers,
memory and external integrations.

## Runtime layers

- `gui/app/main_window.py` owns Qt presentation and window lifecycle.
- `core/plugin_loader.py` discovers and validates plugins.
- `core/plugin_isolation.py` provides bounded process-worker execution for
  explicitly isolated or user plugins.
- `core/tasks/engine.py` persists background tasks and resumes checkpoints.
- `core/connected_apps/` manages external app connections and credential-backed
  lifecycle operations.
- `memory/memory_manager.py` owns long-term memory, lexical recall and memory
  maintenance helpers.

## Security boundaries

The model proposes tool calls. Runtime code validates schemas and permissions,
confirms destructive operations, dispatches the tool and records the outcome.
Untrusted web content or files cannot expand agent permissions.

Trusted built-in plugins execute in-process. User plugins execute in a separate
worker process by default; explicit process isolation is also available for
bundled plugins. Process isolation is a crash/time limit boundary, not a complete
OS sandbox. Restricted filesystem/network access requires platform-native policy
and is not implied by process isolation.
