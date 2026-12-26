# Reusable components

Checked on 2026-12-23 and 24 in crates.io, GitHub and the projects' own documentation. Nothing here has been integrated. Before one is added: run it in the spike, check its dependency tree with `cargo deny` and `cargo audit`, and pin the version.

## Interface framework

| | GPUI Kit 1.1 | Slint 1.19 | Iced 0.14 | egui 0.38 | Tauri 2 |
| --- | --- | --- | --- | --- | --- |
| Licence | Apache-2.0 | GPLv3, commercial, or free with attribution | MIT | MIT or Apache-2.0 | MIT or Apache-2.0 |
| Maturity | 1.0 on 2026-12-14; a release almost every week | 1.x since 2023; regular | Last release a year ago | Before 1.0, active | Stable, large community |
| Components | 75+: chat-length virtual lists, Markdown, editor, tables | 24 standard widgets | About 35 modules | About 16 widgets | Web libraries |
| Accessibility | AccessKit, with tests | AccessKit | Weak in the surveys found | AccessKit | From the web view |
| Tray | Not found; separate crate | Built in | Separate crate | Separate crate | Built in |
| Drawing without a graphics card | Not verified | Software renderer | Yes | Partly | From the web view |
| Main doubt | Very new 1.0, tied to one exact GPUI version | Rich text and long chats | Accessibility | Style of a tool, not a product | A web view on each system, not native |

GPUI Kit licence as stated on crates.io; GitHub did not recognise the licence file, so read it before adoption. GPUI Kit counts are its own; Longbridge ships a commercial desktop application with it. **Choice: ADR-008.**

## Other parts

| Need | Candidate | Licence | Decision |
| --- | --- | --- | --- |
| Reading and controlling applications | `agent-desktop` 1.4 (Vercel Labs): Rust, UI Automation, AX, AT-SPI; library and command line; read-only mode | Apache-2.0 | **Evaluate first**, ADR-010 |
| The same | `cua` | MIT | Second choice |
| The same | `terminator` | MIT | No: no change since June 2026 |
| The same | `xa11y` 0.17: Rust with Python bindings, UI Automation, AX, AT-SPI2; since March 2026 | MIT | Compare with `agent-desktop` in Phase 5 |
| Capturing the screen | `pinray` 0.2: Desktop Duplication, Graphics Capture, ScreenCaptureKit, PipeWire; since June 2026 | MIT | Try in Phase 3; young, its API still changes |
| The same | `xcap` 0.11, widely used | Apache-2.0 | Second choice; its recording is marked unfinished |
| Pipes and sockets | `interprocess` 2.4 with `tokio` | 0BSD or Apache-2.0, MIT | Use |
| Shared message types | Pydantic to JSON Schema to `typify` | Apache-2.0 | Use; no hand-written copies |
| Tray and menus | `tray-icon`, `muda` | MIT or Apache-2.0 | Use with GPUI Kit |
| Global shortcuts | `global-hotkey`; `ashpd` for Wayland portals | MIT or Apache-2.0, MIT | Use |
| Notifications | `notify-rust` | MIT or Apache-2.0 | Use; check action buttons on each system |
| Start with the system | `auto-launch` | MIT | Use |
| Translations | `fluent` | Apache-2.0 or MIT | Use |
| Credentials in Python | `keyring` 25.7 under the existing `core/secretstore.py` | MIT | Evaluate first (ADR-014); DPAPI stays on Windows |
| Audio | Existing `sounddevice` | MIT | Keep |
| System monitoring | Existing `psutil` | BSD | Keep; a second reader in Rust is not needed |
| Installer and updates | Existing Velopack | MIT | Keep; has macOS and Linux support to test in Phase 7 |
| Animation | Included in the framework | | No library |

## Agent frameworks

LangGraph, CrewAI and similar are **not** adopted. JARVIS already has a task engine with checkpoints, cancellation and a policy check before each tool. A framework would bring its own tool execution next to that policy. To be reconsidered only for a task the present engine cannot do. MCP remains the way to connect other tools.

## Rules for a new dependency

1. It replaces more code than it adds, or solves something we cannot maintain.
2. Its licence allows distribution under the project's licence (ADR-007).
3. It had a release within a year, or is small enough to maintain here.
4. It works on all three systems, or stays inside one adapter.
5. It sits behind our own interface, so it can be replaced.

## Sources

[GPUI Kit](https://github.com/longbridge/gpui-kit) and its [comparison](https://gpui-kit.com/docs/comparison), [Slint changelog](https://github.com/slint-ui/slint/blob/master/CHANGELOG.md), [agent-desktop](https://github.com/vercel-labs/agent-desktop) and its [Linux notes](https://agent-browser.dev/desktop/platforms/linux), [libei](https://gitlab.freedesktop.org/libinput/libei), [crates.io](https://crates.io).
