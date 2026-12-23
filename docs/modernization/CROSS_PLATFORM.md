# Cross-platform plan and capability matrix

Targets: Windows 10 and 11, macOS, Linux. **Full support is not claimed for any system until it passes the validation at the end of this page.**

## What is known today (2026-12-23)

- During this work the application was started only on Windows 11, mostly without a visible display.
- Unit tests pass on Windows, macOS and Ubuntu runners for `main` at 539fd36, with Python 3.12 to 3.14 (macOS and Ubuntu too). They show that the code imports and its logic works there. They do not show that voice, screen control or the window works.
- The release workflow builds for Windows only.
- System checks are spread out. `tests/test_system_checks.py` counts 139 in 63 files, more than the first count of 119 because it also finds renamed imports. `core/system/session.py` (before: `core/platform_support.py`) detects what a session allows and tells the user and the model; it is the base for the adapters.

## Capability matrix

**W** works in today's code and was run. **C** code exists, not verified on a real machine. **P** partial. **–** missing.

| Capability | Windows | macOS | Linux X11 | Linux Wayland | Target and fallback |
| --- | --- | --- | --- | --- | --- |
| Start, chat, settings | W | C | C | C | Same application everywhere |
| Audio in and out | C | C | C | C | Python `sounddevice`; without a microphone, text still works |
| Protected credentials | W, DPAPI | – | P | P | Today the key lies in a readable file on macOS and usually on Linux. Target: Keychain and Secret Service; otherwise a passphrase, or entry at each start (ADR-014) |
| Detecting a system lock | C | – | P | P | Two ways on each system; where unknown, no session trust |
| Tray icon | C, Qt | C, Qt | C, Qt | P | Some Linux desktops have no tray: keep a window or the background service |
| Notifications | P | P | P | P | Today a Qt balloon, and separate scripts for reminders. Target: system notifications with actions; otherwise in the window |
| Global shortcut | C, polled | C | C | P | Wayland: the GlobalShortcuts portal where the desktop has it, otherwise a system shortcut that starts a command |
| Start with the system | C | C | C | C | Linux: XDG autostart file, already written by the Qt window |
| Reminders | C, Task Scheduler | C, launchd | C, systemd or `at` | C | One schedule in JARVIS, system task only to wake it |
| Screenshot | C | C, needs permission | C | – | Wayland: ScreenCast portal, the user consents |
| Read interface elements | C, UI Automation | – | – | – | macOS AX, Linux AT-SPI, through a shared component (`COMPONENTS.md`) |
| Mouse and keyboard | C | C, needs permission | C | – | Wayland: element actions first; the RemoteDesktop portal where present; otherwise say it is not possible |
| Move and list windows | C | P | P | – | Wayland does not let an application position others |
| Read other apps' notifications | C | – | – | – | Windows only; hidden elsewhere |
| Volume of one application | C | – | C | C | Whole-system volume elsewhere |
| Shutdown, Wi-Fi | C | C | C | C | Always confirmed; the system may ask for a password |
| Automatic updates | C, Velopack | – | – | – | macOS and Linux packages in Phase 7 |

Facts about Wayland come from the libei and portal documentation; support differs by desktop and version and must be detected on the machine.

## Detection

Done once at start, repeated when the system reports a change. The result is one `Capabilities` object that the interface, the tools and the model all read.

| Detected | Used for |
| --- | --- |
| System, version, desktop, X11 or Wayland | Choosing the adapter |
| Displays, scale, theme, contrast, reduced motion | Appearance |
| Audio devices and changes | Voice, without a restart |
| Memory, processor, graphics, battery | Local model size, animation level, background work |
| Granted system permissions | Asking for one only when first needed |
| Notification, tray and shortcut support | Choosing the fallback |

Each capability is `available`, `needs_permission` with the way to grant it, or `unavailable` with a reason in plain words. A tool that cannot work is not offered to the model.

## Adapters

Python keeps its adapters in `core/system/`, chosen once at start. (Planned as `core/platform/`. Some files in `core/` also run as scripts, and would then import it in place of Python's own `platform`.) Rust has the matching modules for what the window owns.

| Interface | Owner | Reason |
| --- | --- | --- |
| Files, processes, power, network, volume | Python | Used by tools |
| Audio | Python | Echo handling and interruption are tuned there |
| System monitoring | Python | `psutil` covers all three systems |
| Reading and controlling other applications | Python service using a native component | Must pass the policy |
| Credentials | Python | Used by the AI core |
| Windows, tray, notifications, shortcuts, theme, displays | Rust | Belong to the visible application |

Rules:

1. Only the adapters test which system is running. A test fails if a new check appears elsewhere; the existing ones are on a list that may only shrink.
2. System-specific packages are imported inside their adapter, so a missing one never stops the start.
3. All implementations pass the same contract tests, including the "not available" answers.

## Validation before support is claimed

On a real machine or a full virtual desktop, not only a test runner:

- [ ] Install, start, update, uninstall
- [ ] Voice conversation with a changed audio device
- [ ] Screen reader, high contrast, 200% scale, two displays
- [ ] Tray, notification, shortcut and autostart, or their fallback
- [ ] A screen-control task, or a clear message why it is not possible
- [ ] Refusing and granting each system permission
- [ ] Sleep and wake, network loss, eight hours of running

Systems: Windows 10 22H2 and 11; the two latest macOS versions on Apple silicon; Ubuntu LTS (GNOME, Wayland and X11) and Fedora KDE.
