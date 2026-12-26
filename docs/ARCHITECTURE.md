# Architecture

[Main page](../README.md) · Decisions with their reasons: [DECISIONS.md](modernization/DECISIONS.md)

JARVIS is two programs. The **window** in Rust draws, plays the small sounds of the interface and takes what the person does. The **core** in Python hears, speaks, thinks through a model, and runs every tool. There is one core, whichever window is in front of it.

```mermaid
flowchart LR
    YOU["You<br/>voice · text · files"] --> WINDOW["Window<br/>JARVIS.exe, Rust"]
    WINDOW <-->|"messages on this computer"| CORE["Core<br/>jarvis-core.exe, Python"]
    CLASSIC["Previous window<br/>Qt, in the same process"] --- CORE
    CORE <--> MODEL["Model<br/>Gemini Live, or hearing → model → voice"]
    MODEL -->|"asks for a tool"| GATE["Gate<br/>checks · permissions · questions"]
    GATE --> TOOLS["Actions · plugins · connected apps"]
    TOOLS --> OS["Computer and services"]
    CORE --> DATA["Profile<br/>settings · chats · memory · tasks"]
```

## The two programs

- The window starts the core, invites it over a private channel and starts it again when it fails. The core ends when the window does.
- They exchange typed messages. The Python side defines them (`core/ipc/messages.py`); the Rust types are generated from them.
- The window never waits for the model, the voice or a tool.
- An installed JARVIS is updated by the window, so a release can also repair a core that does not start.
- The core runs without Qt. The previous window implements the same interface (`core/ui_port.py`) inside the process of the core.

## Where things are

| Path | What it does |
|---|---|
| `desktop/crates/app/` | The new window: the drop, talk, panels, lessons, settings, tour, updates |
| `desktop/crates/protocol/` | The messages in Rust, and starting and restarting the core |
| `jarvis_core/` | The core without a window, and what it offers to one: first setup, settings, chats, tasks |
| `main.py` | Puts the core together: tool declarations, dispatch, life cycle |
| `core/` | Conversation, gate and permissions, confirmations, tasks, lessons, panels, updates |
| `core/system/` | The only place that asks which operating system this is |
| `core/connected_apps/` | Accounts and MCP servers: connection, credentials, tools |
| `actions/` | Built-in tools |
| `plugins/` | Optional tools |
| `providers/` | Models other than Gemini Live, speech recognition and voices |
| `memory/` | Settings, conversations and long-term memory |
| `dashboard/` | The page for a paired phone |
| `gui/`, `ui.py` | The previous window (Qt) |
| `cli/` | The `jarvis` command |
| `locales/` | Texts in English, Russian and Uzbek |

## Two ways to talk

**Gemini Live** hears and speaks by itself, over one connection.

**The pipeline** joins three parts that are chosen one by one: speech recognition, a language model, and a voice. Each can be a service or run on this computer. A local model alone does not make the rest local. `providers/dialects.py` learns from the answers of a service what it accepts. See [other and local models](local-llm.md).

Models differ in what they can do: tools, pictures, sound. JARVIS offers a model only the tools that it can use.

## How a tool is run

1. At the start JARVIS collects its own tools, the actions, the plugins that are switched on, and the tools of connected apps. Names, descriptions and handlers are checked.
2. The model asks for a tool with arguments. It has no other way to the computer.
3. The gate (`core/tool_gateway.py`, `core/tool_policy.py`) looks up the risk, the setting for computer control and the rules for single programs.
4. When it needs a yes, a question with the exact arguments appears in the window (`core/confirm.py`).
5. The permissions are looked at again, the tool runs, and the result goes to the conversation.

### Who may say yes

The code that asks sets the risk. What is not stated counts as destructive.

| Risk | For example | Telegram, same chat, with a code | The window |
|---|---|---|---|
| Low | Volume, brightness | Yes | Yes |
| Medium | Opening a program, a calendar entry | Yes | Yes |
| High | Sending, running code, MCP tools, added plugins | No | Yes |
| Destructive | Deleting, overwriting, clearing the history | No | Yes |
| Privileged | Shutting down, Wi-Fi, traffic capture | No | Yes |

An approval covers one run. It is tied to the action, its arguments and the session that asked, and it expires after 90 seconds. Trust "until I lock or quit" can be given to one chat, plugin or connected tool for an hour at most, and never covers destructive or privileged actions. Web pages, files and other foreign text cannot give rights.

## Three kinds of extensions

| | For | Contract |
|---|---|---|
| **Action** | A tool that belongs to JARVIS | A `TOOL` declaration with a handler |
| **Plugin** | Something optional | A `PLUGIN` declaration, `run()`, and settings if needed |
| **Connected app** | An account or an MCP server | An adapter, or STDIO, HTTP or SSE of MCP |

[How to write them](development.md#add-a-tool)

### Plugins in a process of their own

Plugins that come with JARVIS run inside it, unless they declare `PLUGIN["isolation"] = "process"`. Plugins that a person added run in a separate process. Until then only their literal declarations are read, without running their code. The process has a time limit, and limits for processor and memory on macOS and Linux where the system supports them. Results come back as JSON of a limited size; neither windows nor settings with credentials are passed in. Such a plugin cannot use `on_app_start`.

This protects against crashes and endless loops. It is **not** a complete sandbox: the process has the rights of the user for files and the network.

## Files that are kept

Everything that changes lies in the [profile](user-guide.md#your-data), never beside the program. Paths come from `core/runtime_paths.py`. Keys of models are protected by the system: DPAPI on Windows, the key store elsewhere (`core/secretstore.py`).
