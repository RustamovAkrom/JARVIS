# Security assessment

Phase 0, 2026-12-23. Method: code reading, `ruff --select S`, and local checks with a throwaway profile. No destructive tests were run and no secret values were displayed. This is not a penetration test, and dependency CVE scanning has not been run.

## Findings

**Phase 1 status (2026-12-23):** S1, S2, S3, S5, S6 and S7 are fixed. S4 is fixed for the Gemini key only. The table describes the code as it was at the audit; see `MIGRATION_STATUS.md` for what changed and what remains.

| ID | Severity | Finding | Evidence | Fix | Phase |
| --- | --- | --- | --- | --- | --- |
| S1 | High | **Plugin tools bypass central permissions.** Policy applies to 8 named tools; other actions and all 49 plugin tools go straight to execution (Plan mode and the identity lock still apply). Some plugins ask for confirmation themselves, others do not. | `main.py:2544`; list at `main.py:2315` | `ToolGateway` with declared effects, deny by default | 1 |
| S2 | High | **The screen agent ignores Computer Permissions.** Mouse, click and typing default to off and the mode defaults to Chat, but the screen agent never reads either setting. | No permission reference in `screen_agent.py`, `_screen_loop.py`, `screenact.py`; defaults at `memory/config_manager.py:750` | Enforce in the actuator, so no caller can skip it | 1 |
| S3 | High | **Automatic replies without approval.** `chat_takeover` types and sends messages to other people. No confirmation gate or permission check was found, although `send_message` always asks. | `plugins/chat_takeover.py:464` | Session-scoped consent naming the chat and duration | 1 |
| S4 | High | **Gemini API key stored in plaintext** although a DPAPI-backed store exists. `secretstore.py` documents `protect_stored_secrets`, which was never written. Plugin settings, including the Telegram bot token, use the same file. | `config/api_keys.json`; `core/secretstore.py:43` | Encrypt on write, migrate on read, keep a backup | 1 |
| S5 | High | **Remote dashboard starts automatically over plain HTTP** on the LAN address. Tokens and session keys can be observed on the network. | `main.py:4351`, `dashboard/server.py:1436` | Start only when the user opens Remote Control; HTTPS by default | 1 |
| S6 | Medium | **Tool arguments are logged.** Every call prints its full arguments, and console output is copied to `jarvis.log`. Redaction covers credential patterns, not messages or memories. | `main.py:2103`, `core/runtime_paths.py:337` | Log names, sizes and outcome only | 1 |
| S7 | Medium | **Elevated script in a temp folder.** A batch file is written to `%TEMP%` and then run as administrator. A process already running as the user could swap it before elevation. | `dashboard/server.py:437-471` | Run `netsh` directly with fixed arguments | 1 |
| S8 | Medium | **Bundled plugins run inside the main process** with full user rights. User plugins get a separate process, which limits crashes and time but is not a sandbox. | `core/plugin_isolation.py` docstring | Capability manifest; restricted Windows token later | 6 |
| S9 | Medium | **Prompt-injection marking is uneven.** Web, screen, mail and file content is marked as untrusted. No marking call was found in several other readers, including notifications, WhatsApp, browser page reads and connected apps. | `outcome.untrusted` usage | Apply in `ToolGateway` by declared source; raise confirmation level after untrusted input | 2 |
| S10 | Medium | **No central audit history** of actions. | No implementation found | Append-only local log with retention and a viewer | 2 |
| S11 | Medium | **Risk is partly judged by the acting model.** The screen agent has a separate check and a closer look, but if that check errors it adds no protection. | `_screen_loop.py:545` | Deterministic rules by control and app; errors must ask | 5 |
| S12 | Low | Certificate verification disabled for local 3D printers | `plugins/_printer_core.py:270`, `:643` | Pin the certificate on first use | 6 |
| S13 | Low | `shell=True` with fixed strings on Linux brightness paths (no user input reaches them) | `actions/computer_settings.py:387`, `:426` | Argument lists | 6 |
| S14 | Low | Releases have checksums, but no code signing step was found in the release workflow | `.github/workflows/release.yml` | Signing and provenance | 7 |

## Existing strengths

Interface-issued confirmations; fail-closed background tasks; read-only enforcement for direct MCP tools; DPAPI for connected apps and face profiles; Telegram allowlist, pairing window and rate limits; read-only CI permissions; and `open_app` no longer uses a shell.

## Permission model

Implemented for approvals; the exact levels are in `MIGRATION_STATUS.md`, "Approval policy".

| Class | Examples | Default |
| --- | --- | --- |
| Read-only | Weather, system status, search | Allow |
| Low-risk | Volume, open app, start timer | Allow in Agent mode, with undo where possible |
| Sensitive | Read mail or screen, send a message, create an event | Ask every time; sending is desk only |
| Destructive | Delete, overwrite, uninstall, purchase | Always ask, desk only |
| Privileged | Elevation, firewall, shutdown | Always ask, desk only |

Rules: undeclared means denied; a class is decided by code, never by the model; content from the screen or the web can only raise the required approval; remote channels cannot approve destructive or privileged actions; credentials are never typed.
