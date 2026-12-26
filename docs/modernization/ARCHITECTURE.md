# JARVIS modernization: architecture assessment and target

Phase 0 assessment, revised 2026-12-23 for the new product direction (`PRODUCT.md`, `CROSS_PLATFORM.md`, `COMPONENTS.md`), branch `modernization/v2` (based on `origin/main` 539fd36).
Findings come from reading and running the code. Items marked *(proposed)* do not exist yet.

## 1. Current architecture

```mermaid
flowchart TB
  subgraph P["One Python process"]
    QT["Qt GUI thread<br/>gui/app/main_window.py (20.7k lines)<br/>MainWindow: 318 methods"]
    FAC["JarvisUI facade<br/>~60 callbacks and methods"]
    LIVE["JarvisLive (main.py)<br/>asyncio thread: session, audio,<br/>tool dispatch, policy, monitors"]
    ACT["actions/ (20 tools)"]
    PLG["plugins/ (49 tools, 68.6k lines)<br/>17 files reference Qt"]
    PROV["providers/ (STT/LLM/TTS pipeline)"]
    TASK["core/tasks (persistent engine)"]
    MEM["memory/ (JSON + lexical search)"]
    DASH["dashboard/ (FastAPI on LAN IP)"]
    MCP["core/connected_apps (MCP)"]
  end
  WRK["User plugin worker processes"]
  GEM["Gemini Live"]
  QT <--> FAC <--> LIVE
  LIVE --> ACT & PLG & PROV & TASK & MEM & DASH & MCP
  LIVE <--> GEM
  PLG -->|"player._win"| QT
  PLG --> WRK
```

### Size

| Area | Python files | Lines |
| --- | ---: | ---: |
| plugins | 71 | 68,579 |
| core | 103 | 34,218 |
| gui | 36 | 31,131 |
| tests | 134 | 16,669 |
| actions | 24 | 12,131 |
| providers | 12 | 6,565 |
| main.py | 1 | 5,012 |
| Repository total | 401 | 181,339 |

### Cross-package imports (statement counts, tests excluded)

| From | To | Count | Comment |
| --- | --- | ---: | --- |
| plugins | core | 225 | Expected direction |
| gui | memory | 99 | UI reads and writes config and memory directly |
| plugins | memory | 58 | Config access |
| actions | core | 56 | Expected |
| core | memory | 35 | Cycle with `memory -> core` (6) |
| gui | core | 35 | Acceptable today, must become IPC calls |
| core | actions | 6 | Inverted dependency |

## 2. What works and should be preserved

- **Provider contract**: `providers/base.py` defines typed `Engine`, `LLM`, `STT`, `TTS` protocols; local pipeline and Gemini Live share an interface.
- **Confirmation gate** (`core/confirm.py`): issued by the interface; the model cannot forge it.
- **Background task policy** (`core/tasks/security.py`): fail-closed allowlist. This is the model for the whole application.
- **Persistence**: cross-process locks and atomic replacement in `core/user_data.py`.
- **Screen agent**: look, decide, aim, act, measure, check loop with verification (`plugins/_screen_loop.py`, `core/screenact.py`, `core/screenview.py`).
- **Task engine**: checkpointed, cancellable, with a tool ledger.
- **Live session handling**: resumption, model fallback on quota, echo-aware barge-in, stall watchdog.
- **Tests**: 778 tests run in 31 s (770 passed, 1 failed, 7 skipped).

## 3. Structural problems

| # | Problem | Evidence | Consequence |
| --- | --- | --- | --- |
| A1 | Tool policy is inline in a 590-line method and keyed on 8 tool names | `main.py` `_execute_tool`, plugin branch at line 2544 | 49 plugin tools skip central permission checks |
| A2 | The backend cannot run without Qt | `JarvisLive(ui)`, `core/single_instance.py`, `core/clap_ipc.py` | Blocks any other frontend |
| A3 | Plugins draw their own Qt windows | 17 plugin files (~27.7k lines) reference Qt; at least 8 reach `player._win` | Largest single migration cost |
| A4 | God objects | `MainWindow` 11.6k lines; `JarvisLive` 4.2k; `run()` 650 lines | Changes are hard to review or test |
| A5 | All session services share one `TaskGroup` | `main.py` `run()` | An unhandled error in a monitor ends the voice session |
| A6 | Every tool schema is sent every session | 69 tools, about 105k characters, roughly 26k tokens | Cost, context use, tool-choice accuracy |
| A7 | Config, preferences and credentials share one JSON file with no root schema | `memory/config_manager.py` (1,778 lines) | Weak validation and ownership |
| A8 | Failures are hidden | 1,727 broad `except`, 449 `except: pass`; 697 `print` calls vs 5 `getLogger` | Real defects stay invisible (see bug B2) |
| A9 | Dead and duplicate code | `core/connected_apps.py` (301 lines) is shadowed by the package of the same name; two "dev agent" tools (`dev_agent`, `project_builder`) | Confusion for the model and developers |

## 4. Target architecture *(proposed)*

A modular monolith in Python plus one native Rust process. No microservices.

```mermaid
flowchart LR
  subgraph R["jarvis-shell (Rust)"]
    UI["Main window, quick bar, tray"]
    OV["Overlay window<br/>highlights, agent cursor"]
    SUP["Supervisor<br/>start, health, restart, kill"]
    NAT["Native adapters<br/>tray, notifications, shortcuts, theme, displays"]
    STOP["Global stop hotkey"]
  end
  subgraph B["jarvis-core (Python, headless)"]
    GW["IPC gateway<br/>typed, versioned"]
    APP["Application services<br/>conversation, tasks, settings, memory"]
    POL["Policy engine<br/>every tool call"]
    TOOLS["Tools: actions, plugins, MCP"]
    CU["Computer-use service"]
    AI["Engines: Gemini Live, local pipeline"]
    AUD["Audit log"]
    PLAT["Platform adapters<br/>files, audio, power, credentials, capabilities"]
  end
  UI & OV <-->|"named pipe / Unix socket"| GW
  STOP -->|priority channel| GW
  SUP --> B
  GW <--> APP --> AI
  AI -->|proposed call| POL -->|authorised| TOOLS & CU
  POL --> AUD
  TOOLS & CU & AI --> PLAT
```

### Boundaries

1. **`UiPort`**: a typed protocol extracted from `JarvisUI`. The current Qt window becomes its first implementation, IPC the second. This happens before any Rust work.
2. **`ToolGateway`** (`core/tool_gateway.py`): the only path to execute a tool. The registries, connected apps and screen control refuse a call without its permit.
3. **`SessionSupervisor`**: owns the engine session. Monitors and routines run under `core/supervisor.py`, so their failures cannot end it.
4. **Declarative panels**: plugins return panel data (table, chart, map, form) and each frontend renders it. Plugins stop creating windows.
5. **Platform adapters**: the only place that tests which system is running (`CROSS_PLATFORM.md`).
6. **No AI logic in Rust**: the interface shows state and sends commands. It never decides whether an action is allowed.

### IPC contract

| Topic | Design |
| --- | --- |
| Transport | Windows named pipe with an ACL for the current user, remote clients rejected; Unix domain socket (0600) elsewhere. No TCP port. |
| Authentication | Per-launch random secret passed by the parent over inherited stdin, never on the command line |
| Framing | 4-byte length prefix, UTF-8 JSON, hard size limit. Control messages only: no images, no audio |
| Media | A second connection of the same kind, see below |
| Envelope | `{v, id, kind: request/response/event/error, type, ts, payload}` |
| Schema source | Pydantic models export JSON Schema; Rust types are generated; golden fixtures are tested on both sides |
| Versioning | `hello` handshake with major.minor. Major mismatch refuses with a clear message; minor is additive |
| Reconnection | Exponential backoff, then a state snapshot followed by events with sequence numbers |
| Backpressure | Audio levels and frames are latest-wins; log and conversation events are never dropped |
| Errors | Stable codes, user-safe message, correlation id |
| Commands | A closed list such as `conversation.send`, `task.cancel`, `confirm.resolve`. There is deliberately no `execute` or `run_tool` |
| Confirmation | `confirm.resolve` must carry the id and nonce of the displayed request |

#### Media channel

Control and media never share a connection, so a large picture cannot delay Stop.

| Topic | Design |
| --- | --- |
| Transport | A second pipe or socket with the same access rules, opened with a one-time token received over the control connection |
| Frame | Fixed binary header (version, kind, stream, sequence, capture time, size, format), then raw bytes. No JSON, no base64 |
| Pictures | Cropped, shrunk and encoded next to the capture, on the Rust side. The core receives ready JPEG or WebP |
| When late | Pictures and voice levels: the newest replaces the waiting one. Audio: in order, short bounded queue |
| Lifetime | Exists only during a voice or computer session. Closing the session closes it, on both sides |
| Shared memory | Not used at first. Measured gain for an encoded picture is 0.05 ms. It returns only if the core must read raw frames |

Measurements are in `PERFORMANCE_REPORT.md`.

Audio capture and playback stay in Python at first: that code is tuned for echo and barge-in, and moving 20 ms of sound costs 0.03 ms. The interface receives voice levels for the orb. Phase 3 measures whether moving capture to Rust is worth it.

#### Two loops for computer use

```mermaid
flowchart LR
  Voice[Speech or text] --> Live[Live session: understands, steers]
  Live --> Plan[Planner: a batch of steps, each with the expected result]
  Plan --> Gate[ToolGateway: policy]
  Gate --> Act[Find element, act]
  Act --> Check[Check locally: element state, changed area]
  Check -->|as expected| Act
  Check -->|different| Plan
  Hand[Mouse or keyboard of the person] -->|pause| Act
```

The inner loop runs on this computer without a model. The model is asked again only when the result differs from what it expected. Coordinates from a picture are used only where an application offers no elements. No provider's names or message formats appear in the interface: it sees sessions, states, steps and results.

Emergency stop and pause on input run outside the planner and the model connection, so neither can delay them.

## 5. Migration strategy

Step by step. The Qt interface remains the default until the new one can do every task kept in the feature audit (ADR-012).

| Step | Compatibility | Rollback |
| --- | --- | --- |
| Extract `UiPort` and `ToolGateway` | Same process, same behaviour | Revert the commit |
| Add a headless mode and IPC gateway | Off by default behind a flag | Turn the flag off |
| Rust shell as an opt-in preview | Same user data and config files | Launch the Qt interface |
| Build the redesigned screens | Each works on its own against the same core | Launch the Qt interface |
| Make Rust the default | Qt remains selectable for one release | Setting |
| Remove Qt | Only after the task checklist passes | Previous release |

User data stays in its present location. Every format change needs a version number, a backup and a tested downgrade path.
