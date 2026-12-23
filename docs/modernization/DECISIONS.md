# Architecture decision records

Status values: **Proposed** (needs the owner's approval), Accepted, Superseded.

## ADR-001: Keep a modular monolith backend. Proposed

**Decision.** One headless Python process with enforced module boundaries, plus one Rust UI process.
**Why.** Single user, single machine, shared state. Microservices would add latency and failure modes with no scaling benefit.

## ADR-002: Decouple the backend from Qt before writing Rust. Proposed

**Decision.** Extract `UiPort`, make the backend run headless, and only then build the Rust shell.
**Why.** The backend currently cannot start without Qt, and 17 plugin files (~27.7k lines) reference it. A Rust interface built first would have nothing stable to connect to. This work is valuable even if the Rust migration is later stopped.
**Differs from the brief**, which places the frontend directly after general backend modernization.

## ADR-003: Slint for the native interface. Proposed, conditional on a spike

| Criterion | Slint 1.19 | Iced 0.14 | egui 0.38 | GPUI 0.3 |
| --- | --- | --- | --- | --- |
| API stability | 1.x | Pre-1.0 | Pre-1.0 | Pre-1.0; docs warn of breaking changes |
| Accessibility | AccessKit on desktop | Tracking issue #552 still open | AccessKit | Re-exports AccessKit; maturity not verified |
| Style fit | Declarative, retained, themeable | Elm-style, retained | Immediate mode; best for tools | Strong for editors |
| Tray icon | Built in since 1.17 | External crate | External crate | Not verified |
| Native window handle (needed for the overlay) | Since 1.15 | Not verified | Not verified | Not verified |
| Licence | GPLv3, commercial, or royalty-free desktop with attribution | MIT | MIT/Apache-2.0 | Apache-2.0 |

**Why Slint.** It is the only candidate that combines a stable 1.x API with upstream accessibility. Designs live in separate `.slint` files, which suits a design system.

**Costs.** Attribution is required (an `AboutSlint` widget or badge). Its rich-text and custom drawing abilities are less proven for this product.

**Not verified.** The documentation does not state support for transparent windows, and does not explain multiple windows. Hence the spike.

**Spike exit criteria**, on Windows 11, all required:

1. Chat list of 5,000 messages with streaming Markdown and selectable text, in English, Russian and Uzbek.
2. Animated assistant orb at 60 fps using less CPU than the present one (baseline in `PERFORMANCE_REPORT.md`).
3. Transparent, click-through, always-on-top overlay across two monitors with different scaling. A separate small Win32 window is acceptable.
4. Narrator can read and operate the chat and a confirmation dialog.

**Fallback.** If 1 or 4 fails, evaluate GPUI. If only 3 fails, keep Slint and write the overlay directly on Win32.

## ADR-004: Named pipe and Unix socket IPC. Proposed

**Decision.** Local OS IPC with length-prefixed JSON and generated types. See `ARCHITECTURE.md`.
**Rejected.** Localhost HTTP or WebSocket (reachable by web pages and other local users), gRPC (heavier tooling for one local client), embedding Python through PyO3 (a crash or the GIL would stall the interface).

## ADR-005: One policy engine for every tool. Proposed

**Decision.** Each tool declares its effects; unclassified tools are denied or require confirmation. The model never supplies its own authorisation.
**Impact.** Some plugins that now run silently will ask for confirmation. This is a deliberate behaviour change.

## ADR-006: Evolve the existing screen agent. Proposed

**Decision.** Keep the current verification loop and rebuild capture, targeting, safety and feedback around it.
**Why.** About 11k lines already implement a careful loop. Skydive's public pages mention no API or SDK, so it can only be a behavioural reference.
**External code.** Microsoft UFO (MIT) is a useful design reference. OmniParser needs care: its repository shows conflicting licence labels, and older detector weights are AGPL. Nothing should be bundled before a licence review.

## ADR-007: Resolve the licence mismatch. Needs the owner's decision

**Context.** The repository is MIT, but installed package metadata reports PyQt6 and PyQt6-WebEngine as GPL-3.0-only, `piper-tts` as GPL-3.0-or-later and `holehe` as GPLv3. No import of `holehe` was found.
**Consequence.** Distributing a bundled installer that includes GPL components generally carries GPL obligations for the combined work. This is an engineering reading, not legal advice.
**Options.** Release the packaged application under GPLv3 for now; or replace the GPL components over time (the Rust interface removes PyQt6; Piper could become a separately installed program).
