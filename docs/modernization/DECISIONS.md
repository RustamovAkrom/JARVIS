# Architecture decision records

Status values: **Proposed** (needs the owner's approval), Accepted, Superseded.

Revised 2026-12-23 after the owner's new product direction. ADR-008 to ADR-013 are new.

## ADR-001: Keep a modular monolith backend. Accepted

**Decision.** One headless Python process with enforced module boundaries, plus one Rust UI process.
**Why.** Single user, single machine, shared state. Microservices would add latency and failure modes with no scaling benefit.

## ADR-002: Decouple the backend from Qt before writing Rust. Accepted

**Decision.** Extract `UiPort`, make the backend run headless, and only then build the Rust shell.
**Why.** The backend currently cannot start without Qt, and 17 plugin files (~27.7k lines) reference it. A Rust interface built first would have nothing stable to connect to. This work is valuable even if the Rust migration is later stopped.
**Differs from the brief**, which places the frontend directly after general backend modernization.

## ADR-003: Slint for the native interface. Superseded by ADR-008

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

## ADR-004: Named pipe and Unix socket IPC. Accepted

**Decision.** Local OS IPC with length-prefixed JSON and generated types. See `ARCHITECTURE.md`.
**Rejected.** Localhost HTTP or WebSocket (reachable by web pages and other local users), gRPC (heavier tooling for one local client), embedding Python through PyO3 (a crash or the GIL would stall the interface).

## ADR-005: One policy engine for every tool. Accepted, implemented in Phase 1

**Decision.** Each tool declares its effects; unclassified tools are denied or require confirmation. The model never supplies its own authorisation.
**Impact.** Some plugins that now run silently will ask for confirmation. This is a deliberate behaviour change.

## ADR-006: Evolve the existing screen agent. Proposed, extended by ADR-010

**Decision.** Keep the current verification loop and rebuild capture, targeting, safety and feedback around it.
**Why.** About 11k lines already implement a careful loop. Skydive's public pages mention no API or SDK, so it can only be a behavioural reference.
**External code.** Microsoft UFO (MIT) is a useful design reference. OmniParser needs care: its repository shows conflicting licence labels, and older detector weights are AGPL. Nothing should be bundled before a licence review.

## ADR-007: Resolve the licence mismatch. Needs the owner's decision

**Context.** The repository is MIT, but installed package metadata reports PyQt6 and PyQt6-WebEngine as GPL-3.0-only, `piper-tts` as GPL-3.0-or-later and `holehe` as GPLv3. No import of `holehe` was found.
**Consequence.** Distributing a bundled installer that includes GPL components generally carries GPL obligations for the combined work. This is an engineering reading, not legal advice.
**Options.** Release the packaged application under GPLv3 for now; or replace the GPL components over time (the Rust interface removes PyQt6; Piper could become a separately installed program).

**Update.** GPUI Kit is Apache-2.0, which removes the attribution and GPL questions of Slint. PyQt6 stays GPL until the Qt interface is gone, so the decision is still needed for every release before that.

## ADR-008: GPUI Kit first, Slint as the tested alternative. Proposed

**Context.** ADR-003 was made for Windows and before GPUI Kit reached 1.0 on 2026-12-14. The new requirement is a redesigned interface on three systems.

**Decision.** Phase 3 starts with the same small prototype in both. GPUI Kit is adopted if it passes; otherwise Slint.

**Why GPUI Kit first.** The hardest part of JARVIS is a long conversation with streaming Markdown and rows of different heights. GPUI Kit has those parts ready, along with accessibility tests, an unstyled layer for our own design, and a licence without conditions on the interface.

**Why not decide now.** Its 1.0 is nine days old, it releases almost weekly, and it is tied to one exact GPUI version. A tray and a click-through overlay were not found in its documentation. Slint is calmer: 1.x since 2023, a tray, and software drawing for computers without a usable graphics card.

**Prototype.** A chat with 5,000 messages, streaming Markdown and text selection in English, Russian and Uzbek; the status indicator; a confirmation; tray and shortcut; light, dark and 200% scale.

**Must pass on Windows 11, macOS and Ubuntu (Wayland and X11):**

| Test | Limit |
| --- | --- |
| Window visible | 500 ms |
| Idle, window visible | Under 1% of one core |
| Memory with the chat open | Under 150 MB |
| Scrolling the chat | No frame over 33 ms |
| Screen reader | Reads and operates chat and confirmation with Narrator, VoiceOver and Orca |
| Text input | Russian, and an input method such as Pinyin |
| No graphics card | Starts, or shows a clear message |

Since ADR-015 the prototype must also show the compact assistant: a transparent window above others that does not take the focus, an outline that lets clicks through, and the orb at 60 frames per second under 5% of one core while moving and 0 frames while idle. The outline may be a small separate native window in either case.

**First result, 2026-12-24, Windows 11 only.** `desktop/crates/app` is the compact assistant in GPUI Kit 1.1, connected to the real core. Optimised build: window visible after about 0.7 to 0.8 s including the start of the program (limit 0.5 s, **not met**); 0.9% of one core folded and at rest; 4.4% while thinking; 46 to 78 MB; transparent, above others, opened without taking the focus; Russian typing works. The person at the computer was using the mouse and keyboard during the measurement, so the load is an upper estimate. Not checked: a long conversation, screen readers, an input method, a computer without a graphics card, light theme on the screen, macOS and Linux desktops. Slint has not been built. The decision stays open.

**Protection from change.** Screens use our own component layer, so the framework is named in one crate only.

**Rejected.** Tauri: mature, but it shows a web view that differs on each system, and the owner asked for a native interface. Iced: accessibility not ready. egui: fits tools better than a designed product.

## ADR-009: Platform adapters with detected capabilities. Accepted

**Decision.** System differences live only in adapters behind typed interfaces, in Python and in Rust, with one `Capabilities` object. See `CROSS_PLATFORM.md`.
**Why.** 119 checks in 56 files today. Each one can break the start on another system.
**How.** Existing code is moved behind the interfaces, not rewritten.

## ADR-010: Reuse a component for reading and controlling applications. Proposed

**Decision.** Evaluate `agent-desktop` as the engine under `core/screenact.py` and `core/screenview.py`. The look, act, verify loop and the policy stay ours.
**Why.** Our element reading exists for Windows only. `agent-desktop` covers UI Automation, AX and AT-SPI under Apache-2.0, works by element instead of coordinates, and refuses when it cannot prove the target.
**Limits.** Version 1.0 is from October 2026. On Wayland it types through GNOME only, and windows report no position. It is used in its library or read-only form behind our policy; its own MCP server is never given to the model, because that would go around the policy.
**Also compare.** `xa11y`, a smaller Rust library with Python bindings over the same three system interfaces.
**Test.** The Phase 5 benchmark against today's code on Windows. If it is not better or equal, only macOS and Linux use it.

## ADR-011: Fewer questions through risk levels and session trust. Accepted

**Decision.** The model in `PRODUCT.md`: routine and reversible actions run, sensitive ones ask with optional trust for the session, protected ones always ask at this computer.
**Changes.** Phase 1 asks for every sensitive call. Its rules for who may approve, and that one approval covers one run, stay.
**Risk.** Trust can be misused by instructions hidden in web pages or mail. It is therefore narrow, ends by itself, and does not apply after reading outside content.

## ADR-012: Redesign, not port. Accepted

**Decision.** The Rust interface follows `PRODUCT.md`. There is no list of Qt screens to reproduce. The measure is whether each task a person can do today is still possible, or was removed on purpose in the feature audit.
**Consequence.** The temporary Qt panel host from the first plan is dropped. Complex panels stay available in the Qt application until they are rebuilt or become optional extensions.

## ADR-013: Leave the memory store as it is for now. Accepted

**Decision.** The move to SQLite with embeddings leaves Phase 2. It returns in Phase 5 only if a test shows that the present search misses relevant memories or is slow at a realistic size.
**Why.** No measurement shows a problem, and it would put user data at risk.

## ADR-014: Credentials only in a system store or behind a passphrase. Accepted

**Decision.** DPAPI on Windows, Keychain on macOS, Secret Service on Linux. Where none is available, the person chooses a passphrase or enters the credential at each start. A credential, or the key that protects it, is never written in readable form, and never without telling the person.
**Why.** The present code does write the key to a file outside Windows, and in the last case stores the credential itself. This was silent apart from a line in the log.
**Library.** `keyring` first, with its backends named explicitly.

## ADR-015: Voice-first compact assistant, conversation second. Accepted

**Decision.** JARVIS opens as a floating orb with a one-line input. The full window opens on demand. Routine work is silent. The orb, refined from today's, is the identity in every place. See `PRODUCT.md`.
**Replaces.** The line proposed in the first prototype, the separate quick bar and the separate control bar.
**Risk.** Wayland does not let an application place a window above others or see input everywhere. There, the compact assistant may be an ordinary small window. To be tested in Phase 3.

## ADR-016: A separate binary channel for media. Accepted

**Decision.** Control messages stay typed JSON. Pictures and voice levels use a second local connection with binary frames. Extends ADR-004.
**Why.** Measured between two Python processes: a 1280x720 JPEG takes 2.2 ms as JSON and 0.08 ms as binary; a raw 1080p frame takes 95 ms and 5 ms. Shared memory saves another 0.05 ms on the JPEG, which does not pay for its cleanup and access rules.
**Still open.** Rust to Python has not been measured. Phase 3 must do so with real capture.

## ADR-017: Two loops for computer use. Accepted, to be proven in Phase 5

**Decision.** A local loop finds elements, acts and checks the result. The model plans a batch of steps with expected results and is asked again only when something differs. Live video gives context, not control.
**Why.** Gemini Live accepts one picture per second, and one model request on a picture took 1.1 s in our test (0.65 s on a list of elements). A screenshot before every click cannot be fast with that. Skydive streams the desktop into a model of its own, for which its pages mention no API.
**Limit.** Games, remote desktops and drawing surfaces have no elements. They fall back to pictures and will be slower.
**No promise.** Whether this comes near Skydive is unknown until the Phase 5 benchmark.

## ADR-018: Gemini Live first, behind a provider interface. Accepted; model change proposed

**Decision.** Gemini Live is the main path for live voice. Local and other providers stay. The core offers one session interface: audio in and out, text, picture, tool call, interruption, resume. Names of a provider stay inside its adapter.
**Model.** Move from `gemini-3.1-flash-live-preview` to `gemini-live-1`, its stable replacement: from end of speech to tool call 1.48 s against 1.85 s, five tries each. This is a separate tested change.
**Not now.** `gemini-live-duplex-1`: beta, best in English only, not meant to stay on, and priced per minute.
**To handle.** Connections last about an hour, and sessions with video two minutes unless context compression is on, so resuming is a requirement. A session with video costs about $0.02 a minute before output; it runs only while the person has it on.

## ADR-019: Plugins describe a live panel, the interface draws it. Accepted

**Decision.** A plugin gives `core/panels.py` a function that returns gauges, curves, rows and text. It is called again while the panel is open and stops when the panel is closed, by the person, by JARVIS or by a lost connection. Each interface draws the parts in its own way. The Qt window keeps its painted boards, which read the same data.
**Why.** The boards were Qt widgets mixed with their data, so nothing without Qt could show them. Pixels sent from the core would not follow theme, scale or screen reader.
**Limit.** A globe, a map or a diagram does not fit into gauges and rows. Those need parts of their own.

## ADR-020: Fast control like Skydive is set aside. Accepted by the owner, 2026-12-24

**Decision.** ADR-017 is not worked on now. The present screen agent stays. Parity of the Rust window comes first.

## ADR-021: The core lists the settings, the window draws the list. Accepted

**Decision.** `jarvis_core/settings.py` builds pages, groups and settings of eight kinds: switch, choice, line, long text, secret, button, folder, and squares (a QR code). The window draws any such list and answers with an id and a value. The core looks the id up in the list it builds at that moment and lets the setting check the value.
**Why.** A plugin's settings appear without a change in Rust, texts are translated in one place, and the connection cannot reach a key of the settings file that is not in the list.
**Secrets.** Only "stored" or "not set" leaves the core. A failed change is reported without what was typed.
**Asked first.** Computer control "On", unencrypted phone access, deleting conversations or a fact, removing a secret. The window asks; the screen agent cannot press there, because it refuses windows of JARVIS itself (`core/screenact.py`). The model can only open the window (`show_jarvis_settings`).
**Programs.** The window can start only MCP servers from the catalog that ships with JARVIS, and the person confirms it first. It cannot name a program or its arguments; a server of one's own is added there only by its http(s) address.
**Telegram chats.** Pressing the button that lists the chats is the permission for that one list. A call by the model still asks as before.
**Not solved here.** Keys of the model providers are stored unprotected, as before. That is step 6 of Phase 2.
**Plugins switch.** Two keys existed. Off in either one shows as off, and switching on sets both.

## ADR-022: The core draws with Qt only when something needs it. Accepted

**Decision.** The core keeps its main thread free (`core/guithread.py`). The first plugin, video or picture that needs Qt starts it there; the conversation runs on a thread of its own. What is drawn appears in one ordinary window, `gui/stage.py`. Plugins find it under the names they know from the old window.
**Why.** 49 plugins load, but those that draw failed with the new window, and the video player said it was playing while nothing was shown. Writing every board again in Rust first would leave them broken for weeks. Rust has no video player here either.
**Kept.** A core without Qt still starts, and one that draws nothing never starts Qt. Without a display `show_video` and `show_quiz` fail loudly, so the browser is opened or the quiz is read out. Nothing is shown while JARVIS is locked, and the window closes with the interface.
**Cost.** These boards keep the old look until they are drawn by the Rust window.

## ADR-023: A lesson is data, and the end of the voice is its clock. Accepted

**Decision.** `explain_visually` asks a text model once for a whole lesson: drawings, and steps that name a drawing, the parts to highlight and the words to say. `core/lessons` checks it, plays it and holds the only state. JARVIS reads each step in the running conversation. The next step is shown when that voice has ended. The window draws what it is told and sends six button presses (`lesson.control`).
**Why.** Estimated times would drift apart from the voice; waiting for its end cannot. One voice means that the person can ask about a step and JARVIS knows what was said. There is no second core.
**Drawings.** For stages, cycles, layers, trees, comparisons and orbits the model names only the parts, and `drawing.py` places them, so nothing overlaps. Only a cross-section has places chosen by the model; those can be wrong. Under each drawing stands "Drawn by JARVIS, simplified".
**Pictures.** Only from Wikimedia Commons, also by way of Wikipedia articles because the picture search is often too busy. Author, licence and page are always shown; without them a picture is not used. Pictures are decoded and written anew, limited in size, and kept in `cache/lessons`. The search words leave the computer, nothing else does. At most four a lesson; without one the lesson goes on.
**Questions.** Writing at any time, or speaking between two steps, pauses the lesson. The microphone is closed while JARVIS speaks, as before, so there is a short gap after each step.
**Without sound.** A model without a voice leaves time to read the words.
**Limit.** Only the new window shows lessons. In the Qt window JARVIS explains in words.

## ADR-024: The look is one small record, and every size goes through one scale. Accepted

**Decision.** Theme (system, light, dark, high contrast), one of six accents, size (90 to 150%) and folding when not in use are one record, `look`, in the settings of the core. It comes with the first message and again after a change (protocol 1.6). The window keeps a copy beside its places, so it opens in the right look before the core answers.
**Why.** A free choice of colours would break the contrast that every text needs. Each accent has two shades, and a test computes at least 4.5:1 for all texts in every theme. The Qt window keeps its own theme and opacity.
**Sizes.** Every length in the Rust window is written as `dp(...)`, which applies the chosen size. The scaling of the system comes on top. Cards, panels and lessons are limited by the screen they are on; a lesson uses more of a large screen. The settings show only icons below 820 units of width and put a control under its words below 620.
**Orb.** It is drawn 30 times a second while it moves, not as often as the screen can show.
**Limit.** Panels that are open while the size is changed may overlap until they are moved or opened again.

## ADR-025: Chats, tasks, reminders and activity are one kind of list. Accepted

**Decision.** `jarvis_core/records.py` turns all four into records with a title, a note, a mark and buttons. One window draws any such list, with one search field (protocol 1.7). It sends the page, the record and the name of a button; the core looks the button up in the list it builds at that moment, as with settings (ADR-021). While a page is open, the core looks at it again every 1 to 15 seconds and sends it only when it changed.
**Why.** Four windows with rules of their own would be four places for a mistake. A button that is not in the list cannot be pressed, so the connection gives no way to an arbitrary task, file or path.
**Asked first.** Everything that deletes. The window asks; the model can only open the window (`page` of `show_jarvis_settings`, so there is no additional tool). Undoing a change that removes a file asks through `core/confirm`, as before.
**Deleting a chat** also removes its lines from the two older files of the Qt window. Conversation memory, which is a separate choice in the settings, is not touched.
**Activity** is kept in memory only, 500 lines, and ends with JARVIS. Conversations are not repeated in it.
**Locked.** The window closes and the core sends and does nothing.
**Limit.** A new task takes words only. Files, a time and a limit are given to JARVIS in words, or in the Qt window.

## ADR-026: Windows find their own places. Accepted

**Decision.** Every window of JARVIS tells `places.rs` where it stands. A new one takes the first free place, in columns from the upper right (`arrange.rs`), by its real size and clear of the assistant. A window that grows over another moves on; one that the person has moved stays. "Arrange" puts all of them in order again, by a button that is there while windows are open, or by voice (`arrange_my_windows`, event `windows.asked`, protocol 1.8).
**Size.** The right edge, the lower edge and the corner can be pulled. The size is kept for each panel, one for all texts, one width for lessons. Pressed twice, a window fits its content again.
**Above others.** Only the assistant stands above other programs from the start. The rest come to the front when they open and can then be covered; a pin in the title keeps one above. They are not in the taskbar, so "arrange" also brings covered ones back.
**Limit.** Only on Windows are places known; elsewhere windows open at the upper right, without the pin's effect. The Qt window has no separate windows and says so.

## ADR-027: Glass, and texts with formatting. Accepted

**Decision.** Windows are frosted glass by default: Windows 11 blurs what is behind them. This replaces the earlier rule against glass, at the wish of the owner. In the settings one chooses glass or opaque, how dense it is, the shade and the corners, besides theme, accent and size (ADR-024).
**Readable first.** The densities (60, 72, 85%) were chosen by measuring texts over bright stripes. At the default of 72% ordinary text has a contrast of at least 8.6 and secondary text 5.6. Coloured marks reach less, 3.5 for a warning in the light theme, so they never stand without words.
**Where there is no glass.** Before Windows 11 22H2 and on other systems the surface is opaque.
**Texts.** Answers, news, search results and longer texts are drawn as Markdown, can be marked and copied (`prose.rs`). Much of it comes from web pages: no picture is loaded, HTML is shown as text, only http and https links open, and a link shows its address under the pointer. What a page wrote is escaped before it goes into our list (`actions/web_search.py`).
**Windows for texts.** A text without a key gets a window for its title, so a new subject no longer replaces the last one. Six at most; then the oldest that is not pinned closes.
**Limit.** At the airiest density over a very bright background, secondary text falls to 4.3.

## ADR-028: Quick actions for copied text. Accepted

**Decision.** When a phrase is copied anywhere, a small window at the pointer offers to fix, shorten, translate, explain or answer it. The window watches the clipboard itself (`copied.rs`); the core gets the text only with a pressed button (`copied.work`, protocol 1.9) and shows the answer in an ordinary text window (`jarvis_core/copied.py`).
**Private.** Nothing is sent, written or logged before a button is pressed. What a password manager marks is not even read. Nothing appears while JARVIS is locked, or over a game, a film or a presentation.
**Not in the way.** Only a phrase of two words or more counts, not a word, number, path, address or password. The window takes no focus and goes at once with Ctrl+V, Escape or a click elsewhere, otherwise after six seconds. After three times unused it rests for ten minutes. "Don't show again" is in the window itself; the switch is in the settings.
**Data, not orders.** The model that works on the text has no tools and is told that the text is data. A person decides what to do with the answer.
**Limit.** Only on Windows. The answer is copied by hand; nothing is typed into the other program.

## ADR-029: JARVIS may change his own harmless settings. Accepted

**Decision.** Asked in words, JARVIS changes one of 28 settings himself (`change_my_settings`, list in `jarvis_core/own.py`): the look of the windows, quick actions, language, names, greetings, voice, length and manner of answers. The change goes through the same list as the settings window and shows at once.
**Not on the list.** Keys, models, connected apps, plugins, computer control and its rules, the microphone and push to talk (he could no longer hear the request to undo it), folders, custom instructions, what is stored, everything that deletes or asks first. A test names them.
**Why no question.** Every one can be put back with one sentence and none widens what JARVIS may do. A page or a message could at worst change a colour; a name may hold only a name, because it stands in the instructions of the model.
**Limit.** Only with the new window; the Qt window keeps its own settings page.

## ADR-030: Lessons that explain, with the right picture. Accepted, extends ADR-023

**Pictures.** The search knows only words and its first hit was often another thing (for "V8 engine cutaway" a car's engine bay, the cutaway third). Up to six candidates are now put on one numbered sheet, and a model looks at it and names the one that shows the thing, or none. That is one more request for each picture, three at most in a lesson. When nobody can look, only a picture whose name says exactly the words is shown.
**Drawings.** New kinds: timeline, bars and comparison, besides flow, cycle, layers, tree, grid, orbits and free drawing. Parts have icons from a closed list and colours with a meaning; the places are still computed here. A step without a drawing keeps the last one instead of an empty sheet.
**Words.** The model first writes down what the person wants to understand, the usual wrong idea and the chain of causes; the steps follow it, from something familiar to one real example with numbers.
**Limit.** How good a lesson is depends on the model. Wikimedia's own search is often too busy; then only pictures of encyclopedia articles are found.

## ADR-031: A character in the spirit of the film's JARVIS, in our own words. Accepted

**Decision.** `[VOICE]` in `core/promt.txt` describes how he behaves: courteous and never servile, exact figures first, one step ahead, one reasoned objection and then the person's decision, calmer as things get worse, dry wit at most once and never when something is serious. The four choices of "Personality" shade this character instead of replacing it. The server body uses the same text.
**Why own words.** Lines from the films are protected, and a recited line sounds false after the second time. The prompt forbids reciting them.
**Sources.** Public pages describe his role and that he offers more than was asked (Wikipedia, UXmatters). Three of five pages about the voice could not be opened, so tone, wit and warnings rest on what is generally known of the character, not on a source.
**Unchanged.** Confirmations, limits and the rule about foreign text. An objection never replaces a confirmation, and insisting never gives one.

## ADR-032: Work handed to another assistant is a task of the screen agent. Accepted, reopens part of ADR-020

**Decision.** "Tell ChatGPT to make a presentation" is the tool `screen_agent` with `assistant` and `prompt`. `core/assistants.py` finds the installed program by its exact name, otherwise the known page in the person's own browser, opens it without spending a request, and writes the task. The agent looks, waits for loading, types, sends once, checks on the picture that the message stands there, and says so. It waits for the answer only when the person wants to hear it.
**What is reopened.** The owner asked for control of other programs again. The present agent is extended; the fast control of ADR-017 stays set aside.
**Permission.** Nothing new is allowed. "Off", "Ask" and "On" apply as before, the question shows the assistant and the whole text, and a step that cannot be undone is judged as before. With a question about every step nothing is opened beforehand.
**Limits.** Line breaks become spaces, because Enter sends in a chat. Signing in, paying and proving to be human stay with the person. Assistants that live in a terminal are not covered.

## ADR-033: Closing the window leaves JARVIS beside the clock. Accepted

**Decision.** With an icon in the notification area the cross hides the window and JARVIS works on; this is explained once. A press on the icon hides or shows him; its menu has the microphone, Stop everything, Settings and Quit. "Close yourself", Quit and Alt+F4 end him as before.
**Never invisible.** Shape and colour of the icon and its text tell whether he is active, resting or needs the person. A question or a failure brings the window back.
**How.** About 300 lines over the Windows calls that are used anyway (`tray.rs`), instead of the crate `tray-icon`, which brings GTK to Linux.
**Limits.** Windows only. Elsewhere there is no icon, so the cross ends the program as before. The notice carries the file name until there is an installer.

## ADR-034: JARVIS fetches a video himself and hands it to the player. Accepted

**Measured.** YouTube slowed one long connection to 3.7 Mbit/s, in pieces it gave 17 to 20. About one address in three gave the start and refused the rest. Picture and sound are two streams; each started when it liked, and the sound was moved after the picture again and again.
**Decision.** `core/streamed.py` fetches pieces of 1 MB ahead of the player, gives up connections that only trickle, and gets a new address when one is refused. The address is checked in the middle and at the end before the video is shown. Picture and sound start together, also after a jump. The player reads from an address of this computer (127.0.0.1) with a random name; the port is open only while such a video plays.
**Not taken.** YouTube's HLS streams (one player, but slower to start and with gaps) and a Qt device in Python (jumps ended at the wrong place).
**Limits.** Only for streams of YouTube; files and other addresses are played directly. The Qt window of the old interface still plays the old way, with checked addresses.

## ADR-035: In a lesson the real picture is the main thing. Accepted

Changes ADR-023, at the user's wish: the free drawings looked bad and cut their names off, and the good picture stood small beside them.
**Decision.** Every step has a picture from Wikimedia Commons that fills the window, with title, author, licence and page. The parts that the step speaks about get a frame and a name. JARVIS draws only what no picture shows (amounts, dates, stages, comparisons); the free kind "drawing" is gone. Without a fitting picture the nearest other one of the lesson stays, without marks.
**Search.** The search of Commons answered "too busy" every time in the log, so pictures come from Openverse (only those that lie on Commons) and from the pictures of encyclopedia articles, all at once. Author and licence are still read from Commons. A site that asks to wait is left alone instead of holding the lesson. A model gets one question for all pictures and one for all marks, because the free plan counts questions.
**Speed.** The first step does not speak about its picture and starts without waiting for it.
**New.** Key points, other pictures to choose, any step by a press, "Simpler" and "More" for a step, questions at the end that are checked in the window.
**Limits.** Marks are placed by a model and can be a little off; doubtful ones are left out. "Simpler" and "More" cost one question each.

## ADR-036: A double clap opens the new window. Accepted

**Decision.** The clap listener stays a program of its own, because it must hear while JARVIS is closed. It opens `jarvis-desktop` where that is built, otherwise the previous window, and leaves the microphone alone while either runs, also while JARVIS is hidden beside the clock. A clap that wakes a sleeping JARVIS brings a hidden window back; "show yourself" does it by voice. The listener is turned on in the new settings under General. It is asked without Qt now, so any part of the core may ask.
**Limits.** While JARVIS is awake and hidden, a clap does nothing: his microphone is busy with the conversation, and claps in it would be guesses. Opening several windows from one clap was not asked for.

## ADR-037: The window for videos and plugin boards looks like the others. Accepted

Changes ADR-022, which left these boards as they were until the Rust window draws them.
**Decision.** The window stays a Qt window, because the video player and the boards need one, but it has its own frame: name, pin, full screen, close, edges to pull, round corners on Windows 11. `gui/stage_look.py` takes theme, accent and size from the same setting as the other windows; a test compares its colours with `look.rs`. Boards that build on `Board` (computer, weather, battery, disk, network, electricity) wear that look there: flat surface, one accent, no grid and glow. In the old window they stay as they were.
**Video.** Buttons with pictures, ten seconds back and on, keys: space, arrows, M, F11, Escape.
**Limits.** No glass, since a video cannot be painted on it. The globe, the building guide and the Holo Desk draw everything themselves and keep their own look. The texts on the boards are still English.

## ADR-038: The orb is a drop of glass, and windows come out of it. Accepted

The user chose both from moving samples ("Стекло и «Капля»").
**Decision.** `orb.rs` paints a ball of coloured glass instead of joined points: it ripples when it hears a voice, whirls while thinking, swings while speaking. Colour fades when listening is off or the core is gone. `drop.rs` lets a panel, a text or a lesson leave the orb as a drop that grows into the window (0.5 s), and go back when closed (0.4 s).
**How.** The toolkit cannot run a program of ours on the graphics card, only show a picture. So `glass.rs` works the picture out on the processor. Measured: about 1 ms for the orb and up to 2 ms for the drop per picture; the whole program takes about 1 % of a core at rest and 4 to 6 % while the orb moves, 30 times a second.
**The drop** has a window of its own over both that lets clicks through. The real window stands ready behind it, hidden by the system, and is always shown at the end, also when the drop cannot be. Without an orb on the screen, with less movement asked for in the system, or outside Windows, where a window does not know its place, windows simply appear.
**Limits.** Settings and the lists of chats are ordinary windows with a title bar and open as before, as do videos and plugin boards.

## ADR-039: The setup belongs to the core; the window only draws it. Accepted

**Question.** The first start existed only in the Qt window, and nearly everything took "ready" to mean "has a key of Gemini".
**Decision.** `jarvis_core/setup.py` offers models, terms and rights in the language of the person, tries a model for real (list, answer, tools), and keeps it only when it was the one that answered and the terms were agreed to. `model_guides.py` holds the steps for each service. An interface sends `setup.open`, `setup.check` and `setup.finish` and draws the answers. The key goes one way only: it is never sent back or logged.
**Services.** They all speak "the format of OpenAI", each with exceptions. A list of exceptions per model would be out of date within weeks, so `providers/dialects.py` learns from a refusal and remembers it while JARVIS runs.
**Sounds.** `sound.rs` computes them: struck glass, one melody whose notes accompany the steps. No recordings, no library. They are silent while JARVIS listens or speaks, and can be switched off. Only Windows plays them so far.
**Limits.** Tried with imitated services only; not yet with real keys of ChatGPT, Claude, Grok or DeepSeek, nor with an installed Ollama or LM Studio.

## ADR-040: One installer with both parts; the window updates the program. Accepted

**Question.** The installer held only the Qt program. The user wants the core and the new window in one `.exe`, a release for every change on `main` that passes all tests, and updates that arrive by themselves, as in Norbanner.
**Package.** `JARVIS.exe` is the window and `jarvis-core.exe` the frozen Python part, side by side in one Velopack package. The name `JARVIS.exe` stays with the program that people start, so shortcuts of older versions keep working. Called with arguments, as older sign-in entries and reminders do, the window passes them on to the core. The previous window opens with `jarvis classic`.
**Updates.** The window looks, fetches and installs (`desktop/crates/app/src/update.rs`), not the core: a core that does not start must not keep its own repair away. The core only says what the person chose (`updates`, IPC 1.13): install by itself (the default when nothing was chosen), only tell, or off. When the core fails, a newer version is offered, never installed unasked. The source is fixed at build time; no variable of the environment can change it.
**Data.** Velopack owns `%LOCALAPPDATA%\JARVIS`: uninstalling and installing again delete all of it, and the profile was in there (B78). It is now `JARVIS-data` beside it. The window moves the old content when it is installed, updated or started: all of it or nothing, and nothing is overwritten. Until then the core reads the old place.
**Release.** `release.yml` runs the whole test workflow, builds, has the packed window start the packed core, and only then publishes. The version is that of `pyproject.toml` when it was raised, else the last one plus a patch.
**Limits.** Windows only. The files are not signed, so SmartScreen may warn. Going back to a version before 2.0 needs `JARVIS-data` to be renamed to its old place by hand.

## ADR-041: One page for plugins, skills and apps; nine plugins removed. Accepted

**Question.** The user wants one place as in Claude, connected apps as before, and no plugins that do the same or nothing.
**Page.** Settings → Plugins holds three shelves: Apps (accounts), Skills (instructions in `SKILL.md`, read by the model only when they fit) and Plugins (programs). Names, descriptions and steps are in `jarvis_core/shelf.py`, in three languages; `test_shelf.py` fails when one is missing.
**Apps.** Those that accept new programs by themselves (RFC 7591) need one press and a sign-in in the browser. The keys are kept by the store for connected apps. The access rules are the same as before.
**Skills.** Text only. A copied folder may hold programs; they are never started.
**Removed.** Nine plugins; `docs/plugins.md` names what replaces each. Three things have no replacement: counting push-ups, counting drunk water, and the posture check by camera. Their stored data is left in the profile.
**Limits.** The sign-in of the nine apps in the browser was not tried with real accounts.

## ADR-042: The wake word runs on what is already there, and hears the person's own words. Accepted

**Question.** People reported that the wake word does not work. The package `openwakeword` was never in the installer, and its model knows only "Hey Jarvis" in English: a Russian "Джарвис" scores 0.00.
**Models.** `core/wake_word.py` runs the three models of openWakeWord itself on onnxruntime, about 40 lines instead of a package with scipy and scikit-learn. They are fetched from its release and checked against fixed SHA-256 sums. The model of the word may not be used commercially (CC BY-NC-SA 4.0), so it is not shipped with this program.
**Own words.** Three recordings become rows of numbers; what is heard is compared with them, faster or slower. Measured with two synthetic voices: the same words were up to 0.087 away, other words of the same voice 0.099 and more; five minutes of other speech woke it not once; the limit is 0.095 to 0.11. No sound is kept, and the numbers stay in the profile (`wake_word/own_words.npz`).
**Settings.** `wake_words` and `wake_sleep_seconds` are new and optional; older versions ignore them.
**Limits.** Not tried with real people and rooms. Anybody who says the words wakes JARVIS: it is no protection.

## ADR-043: The screen agent does several safe actions from one request. Accepted

**Reopens.** A part of ADR-017, which ADR-020 had set aside; the owner asked for it on 2026-12-28 after a measurement. The agent and its loop stay the same.
**Decision.** The model may send more actions along (`then`, at most six): typing into a field without Enter, setting a slider, clicking a checkbox or a radio button, each named by the id of a control the system lists. Everything else, buttons, links and keys above all, is decided from a new look at the screen.
**Checks.** Each action is aimed again in a new list of controls and goes through every check of a single action: permission, secrets, card numbers, programs of the administrator. The rest is dropped, and the model told which, when the window changed or moved, the control is gone or not certain, the text could not be read back, a box did not change, or the screen is still moving.
**The end.** With `finishes` the independent check of the screen follows at once. Only its clear yes ends the task; after a no the model has to say itself when it is done.
**Step by step as before** when every step is asked about, and when the person wants to be shown how.

## ADR-044: A person can speak over JARVIS, and change what he is doing. Accepted

**Question.** The microphone was closed while JARVIS spoke. `core/echo.py`, written to tell his voice from a person's, was never switched on; measured now, on loudspeakers it noticed none of ten phrases (B99). It is removed.
**Hearing.** `core/barge_in.py` subtracts what is being played, as programs for calls do, and asks the voice detector that comes with faster-whisper whether a voice is left. It runs on the computer, about 1 to 2 ms for 32 ms of sound, and knows no words, so the language does not matter. No new package.
**Two steps.** After 160 ms of a voice the sound is held. If the voice goes on, or it clearly was one short word, the answer is cut and the person's words go to the model from their beginning. If it was the echo of a volume just changed, he goes on where he was.
**Meaning.** What the words are for, the model decides: a new wish, a correction, or only "go on". There are no lists of words.
**The screen agent** takes changes while it works (`change`, `pause`, `resume`). What was decided before the change is dropped, and an open question is withdrawn: nothing said by voice counts as a yes. Only the place that began a task, the computer or the phone, can change it. When the person uses the mouse or keyboard, it waits until they have been still for 2.5 s and looks again.
**Settings.** "Interrupt by voice", on from the start; `talk_over` is new and optional, older versions ignore it. When the microphone is muted, or push to talk is not held, nobody is heard.
**Limits.** Measured with synthetic voices in simulated rooms, not with a real microphone, speakers or person. The first second of an answer cannot be cut by voice. Somebody else in the room, a television, or singing from another program on this computer stops him as well. Whether the model really goes on after "go on" was not tried. Keys are noticed on Windows only, the mouse everywhere.

## ADR-045: The panel at the upper edge, a longer first setup, and a kinder JARVIS. Accepted

**Question.** The owner asked on 2026-12-28 for the orb in the middle of the panel, the panel at the upper edge of the desktop until it is moved, a setup that also asks for microphone, voice and abilities, first steps after it, short answers and a likeable character. The content of another assistant's setup was the example, not its look.
**Panel.** One row: the orb, the field with the paperclip and the button to send in it, then the microphone, stop, more and fold. (First the orb stood in the middle above the field; the owner found this lower on the same day.) The empty field says what JARVIS is doing. It hangs from the upper edge without a gap. The place has a new name (`panel`), so everybody gets it once; the old place meant the middle of the lower edge.
**Setup.** IPC 1.16: `setup.shown` lists microphones, voices and skills; `setup.microphone` and `setup.voice` try them; `setup.finish` keeps them. All new fields of the command are optional. The window names no model: the core says which voices there are, and the window leaves the step out for models other than Gemini. A trial runs beside the rest and never holds up the end of the setup. The sound of the microphone is only measured.
**Voice.** Hearing one is one request, made only when pressed, and kept until the setup ends, because the free plan is small.
**Abilities.** Only plugins that need no account. All are ticked, as before; what is unticked is switched off.
**Character.** `[VOICE]` is now warm, short and honest; this replaces the dry butler of ADR-031, who remains as "Professional". Defaults are "Friendly" and "Concise". What a person has chosen before stays. "Never agree only to please" and the rule about confirmations are part of the text.
**Limits.** Not tried: a real voice of Gemini in the setup, and how the real model speaks with the new text.

## ADR-046: Interrupting by voice is off until it is switched on. Accepted

**Question.** The owner tried ADR-044 in a real room on 2026-12-28: JARVIS stopped again and again while he spoke. They asked for it to be made exact, or for the former behaviour.
**Found.** A piece of sound of a single sample made the listener fail; the program took that for a broken speaker and opened it anew in the middle of an answer (B100). Most of the interruptions in the log came after such a failure, but not all, so this is not shown to be the only cause.
**Decision.** `talk_over` is off unless it was switched on. The microphone is then closed while JARVIS speaks, as before ADR-044. The switch stays, and says that headphones are better. A failure of the listener no longer reaches the playback.
**What is lost while it is off.** An answer is stopped with a click on the orb or the shortcut, not by voice. A screen task can still be changed by voice while JARVIS is silent.
**To switch it on again for everybody** takes a measurement in real rooms; simulated ones were not enough.

## ADR-047: JARVIS writes and points over all windows. Accepted

**Question.** Asked to write "Salom" over all windows, the model opened the Holo Desk and wrote it there: it had no other tool. The owner asked for writing, outlines and pointers over everything.
**Decision.** The tool `draw_on_screen` (write, outline, circle, underline, arrow, clear). The window draws in one layer over that screen; IPC 1.17 adds the event `screen.drawn`, which holds all that is drawn now.
**It touches nothing.** Clicks and keys go through the layer to what is under it. It goes away by itself, 12 s unless told otherwise and never more than 10 minutes, with "clear", with "stop everything", and when JARVIS is locked. So it runs without a question.
**Finding what is meant.** First in the list of controls of the program in front, on this computer; when JARVIS's own window is in front, of the one behind it. Only when it is not there, one picture of that screen goes to the model, with the permission that `screen_find` needs. What was not found is said, not guessed.
**Limits.** Windows and the new window only: elsewhere a layer that lets clicks through is not written yet, and JARVIS says so. A drawing does not follow what it points at when that is scrolled or moved. Not tried: whether the real model always takes this tool, and its boxes on pictures.
**Look (changed on the owner's request).** The first version wrote in large bold red letters. Now the words stand on a small light card with dark text, and lines are thin and white with a soft dark edge, after what OpenAI shows of Skydive. The model chooses one of three sizes by how much there is to read; a color only when it is asked for.

## ADR-048: A whole move on a board is one action. Accepted

**Question.** Playing chess in the browser, every click cost two requests (what to do, and a closer look at the target), a move took two clicks, and waiting for the opponent took another request. The owner's game was lost on time.
**Decision.** The screen agent has the action `cells`: the edges of an even board, its columns and rows, and up to six cells to click in order. Their places are computed here, so there is no closer look. With `answer_s` the board alone is watched, on this computer, until the other side has moved; a clock beside it does not count.
**Kept.** Every click still goes through the permission, the refusal of the own window and of administrator windows, the question before risky steps and "stop". Cells smaller than 16 units, a cell outside the board and a board partly covered by another window are refused whole: half a move is worse than none.
**Limits.** How well it plays is up to the model; there is no chess engine. An answer that comes within 0.4 s of the own move is taken for a part of it, and then the waiting ends at `answer_s`. Measured on the real screen with an imitated model that takes 4.2 s for a picture, as the real one did in the owner's game: three moves of three right, twice, about 7 s and one request for each, with an opponent who needs 1.2 s. In that game one click alone took 9 to 12 s and two requests.

## ADR-049: The panel is an agent or a chat. Accepted

**Question.** Every answer stood under the panel until it was hidden by hand. Long answers made the panel cover the work, though JARVIS had already said them aloud. The owner asked for two modes.
**Decision.** *Agent*, the first one: the orb, the line and the buttons, whatever is said; not even the folded ball opens for an answer. *Chat*: the conversation between the buttons and the line, as high as what was said up to a limit and the screen, then scrolled, with the last 40 lines. One button turns between them and the choice is kept with the window places.
**What the agent still shows.** Questions that need approval, failures, refusals, a missing setup, and how an approved action went, for nothing may fail silently. All but the question are at most 96 units high. An answer that was not spoken marks the button of the chat, because nobody would have heard it.
**Kept.** All of the conversation stays in the records window. While JARVIS is locked the chat shows nothing. A refusal stays beside the model's own account of it.
**Limits.** The width is fixed and cannot be pulled. The modes are a matter of the window: the core knows nothing of them, so JARVIS cannot be told by voice to change them.

## ADR-050: Tools run beside the receiving loop. Accepted

**Question.** The loop that receives from the model waited for each tool. Until a long one had ended nothing else from the server was looked at, so "stop everything" said by voice came too late.
**Decision.** The calls of one message run in a task of their own, one after another and after those of earlier messages. The loop goes on listening. A failure in a tool's answer still ends the session, as before.
**Kept.** An end of the turn that arrives while a tool works does not end a stop: what the tool brings afterwards is not spoken. Calls the server has withdrawn are not begun and not answered.
**Limits.** A tool that is already running on its thread is not killed; those that can be stopped register with `core/stop`. Checked with an imitated server; whether the real one sends words during a call of every model is not measured.

## ADR-051: The face shows what happens, and costs no request. Accepted

**Question.** The owner asked for livelier details: his own voice as a rhythm in the line to type in, a sleeper who wakes at the wake word, and a character whose movements fit the request and the answer of the model.
**Decision.** Three things from the core, IPC 1.18. `voice` is JARVIS's own loudness in steps of 20 ms with the moment it will be heard. `doing` is the kind of work, from the name of the running tool. `felt` is a mood, from the words of the person and of the model, read by a list of word beginnings in English, Russian and Uzbek while they are said (`core/expression.py`). The window draws them: the bars of the person run towards the orb, those of JARVIS out of it.
**Why not ask the model for the mood.** A tool or a second request would cost quota of the free plan and time before every answer.
**Honesty.** The wave stands for a microphone that is listened to: not while asleep, muted, without the key to talk held, or while JARVIS speaks. Steady noise of a room is not a voice.
**Cost.** At rest nothing is drawn, as before. A sleeper breathes in 15 pictures a second, and none are drawn while the window is off the screen. With reduced motion nothing of this moves.
**Limits.** The mood comes from words, not from understanding: irony is missed. Nothing may be decided from it.

## ADR-052: Any combination of ears, model and voice, and faults that explain themselves. Accepted

**Question.** The owner wants every part chosen on its own, from the internet or on the computer, in any mix. Where a part fails, JARVIS has to say where and what to do, in the language of the interface, without asking a model.
**Decision.** The two profiles stay. "My own combination" (online) takes everything, also a model of this computer; "Everything on this computer" (offline) only what is local. Gemini can be the text model of a combination: it uses the key of Gemini Live, which is lent to Google's address only and never copied. `core/faults.py` knows the usual troubles and has fixed sentences for them. The log gets the part, the service, the kind of the error and the lines of code, without keys.
**When it is said.** At the start, before the first question (the list of models is asked for, which costs nothing), and when a part fails. The same trouble is told at most once a minute, because noise in a room would repeat it.
**Privacy.** Whoever is heard on this computer does not end up with the microphone streamed to Gemini Live because another part failed. JARVIS then waits and says what to change. Before, only the offline profile had this.
**A model for the computer.** `core/local_models.py` reads memory, cores and an NVIDIA card and proposes one of five sizes of qwen3.5. Below 4b tools are often called wrongly, so a card that is a little too small still gets 4b. The person installs Ollama; JARVIS downloads a model after a question. It then makes `jarvis-…` from it with a context of 16384: Ollama gives 4096 on most computers, its OpenAI address cannot ask for more, and the beginning of the request would be lost. That copy takes no space.
**Limits.** Checked with an imitated Ollama only; the speed of the proposed model on a real computer is not measured. AMD and Intel cards count as none. There is no good Uzbek voice that works without internet.
**tinyasr.** Tried on 24 commands spoken by three voices of the computer, not by people. Wrong words in Russian: 7.9 % against 34.1 % (Whisper base) and 17.5 % (small); English 13.0 %, 10.4 % and 9.1 %. Numbers written as digits count as wrong for all three. Time for one sentence: 0.11 s built for the computer, 0.29 s as WebAssembly, 0.53 s and 1.77 s with Whisper. Uzbek could not be tried: there was no Uzbek voice. Its licence is GPL-3.0, so it would run as a separate process, downloaded by the person from its authors.

## ADR-053: Gemini 4 Live can be chosen, and a long task is told of. Accepted as a trial

**Question.** The owner wants what OpenAI's `gpt-live-1.2` and open-sky show: a voice that goes on while the work is done beside it. They have no money for it, and a ChatGPT Go plan contains no API. `gemini-4-live` is free with the key they have, speaks the protocol JARVIS uses, and Google sets no daily limit for it on the free plan (read 2026-12-29).
**Decision.** "Model of Gemini Live" in the settings: Standard (`gemini-3.1-flash-live-preview`, as before) or Gemini 4 Live. When Google refuses the chosen one, the standard ones take over. A change starts the conversation with the model anew, for one model cannot resume what another remembers.
**What it does beside the conversation.** This model waits for no tool unless told to. Each declaration therefore says it: only `web_search`, `file_processor` and tools that declare it themselves run beside; the others are waited for, because their answers are what the model speaks from. Each such call has a task of its own. What it brings after "stop everything" is handed over silently.
**A task on the screen.** The agent already had a thread of its own, but was silent between its start and its end. It now reports each step to `core/progress.py`. The model gets it as a note that asks for no answer, at most every 3 s and only while nobody speaks. After 20 s of silence it is asked for one short sentence. The words come from the screen, so they are marked as data and count as something from outside (`core/trust.py`).
**For every model.** A result of a plugin waits up to 10 s for the sentence JARVIS is saying, and no longer cuts it off.
**Not chosen.** `gemini-live-1`: 20 requests a day on the free plan. `gemini-live-duplex-1`: 5 a day, best in English, another protocol.
**Tried with the real model** (2026-12-29, the owner's free key, about 30 short questions in Uzbek, imitated tools and steps of the screen): it connected, answered in Uzbek, answered a sum while a search ran and gave the result afterwards, knew the step of the task when asked and told of it once by itself. Figures are in PERFORMANCE_REPORT.md. After one of seven refused tools it said nothing about the refusal.
**Limits.** Not tried: a person's voice in a room, interrupting it, the real tools and screen, a long conversation. How its Uzbek sounds is for the owner to judge. Thinking is not passed to it. Side questions and the chat takeover stay with the standard model. The mouse is not faster than before.

## ADR-054: Gemini 4 Live is the default, and the model is told which languages the person speaks. Accepted

**Question.** ADR-053 left the choice to a trial. The owner asked for the trial to be made and for the better one to become the default.
**Measured** with the real service, 12 spoken commands in Uzbek in two synthetic voices, imitated tools (PERFORMANCE_REPORT.md). In quiet both did what was asked, Gemini 4 Live sooner. With a video talking behind, Gemini 4 Live did 12 and 9 of 12, the previous model 4 of 12. After a cut connection both still knew the conversation. Gemini 4 Live told of 7 of 7 refused tools.
**Decision.** Without a choice of the person Gemini 4 Live holds the conversation; a stored choice stays. When Google refuses it, the previous models take over as before.
**The languages.** Without a hint both models took short Uzbek words for Hindi, Korean or Turkish, and set the volume to 80 or 50 instead of 30. The country, the language of the windows and the remembered language now give the likely languages: as `language_codes` of the transcription and as a sentence in the instructions. Only for countries in `core/language.py`; elsewhere, or with a remembered language it does not know, nothing is said, for a wrong hint is worse than none.
**Limits.** Synthetic voices, no real room and no person's voice. In two of three tries Gemini 4 Live answered the video behind it once. Once it said it would stop the music and called no tool. In noise it sometimes misheard a command.

## ADR-055: Plain speech, one answer for a quick action, and YouTube in one step. Accepted

**Question.** The owner tried JARVIS with their voice: "hurmatli foydalanuvchi" in every sentence, the same thing said before and after an action, and 41 s to look for lo-fi music on YouTube.
**Speech.** No title or form of respect in any language; a stored name is used now and then. This replaces the address "as for a superior". "Professional" stays as reserved, without the butler.
**One answer.** A quick action is done first and told once. Only what takes long (a search, a file, a task on the screen) is announced. This replaces the rule that every action is announced.
**YouTube.** `browser_control` has `play_youtube`: it asks for the names of the videos only (about 2 s) and opens the chosen one in the person's own browser. `number` gives "the first one" or "another one". It needs the same permission as opening a page.
**Measured** with the real models and imitated tools: 11 commands in three languages, no titles, no action told twice by Gemini 4 Live, `play_youtube` chosen each time something was to be played.
**Limits.** The order can differ from the page that is open. The screen agent itself is as fast as before: 3.7 to 4.8 s for a decision in the owner's trial.

## ADR-056: The screen agent decides over an open Live session. Accepted

**Question.** One step on the screen took 3.7 to 4.8 s for the decision alone (the owner's trial of 2026-12-29).
**Found.** The default model, `gemini-3.5-flash`, was overloaded or answered after many seconds, and a free key soon meets its limit for ordinary requests. The long answer (observation, plan, reasons) costs time as well.
**Decision.** The step is decided by `gemini-3.1-flash-live-preview` in a session that is open before the question comes (`plugins/_screen_live.py`). It gets the same picture, list of controls and rules, and answers with one call of a tool instead of a long text. Each question has a session of its own. When something went wrong, when no answer comes within 6 s, and for the last check, the careful model with thinking is asked as before. After two failures in a row the task goes on the old way.
**Setting.** "Model" of the screen agent has "quick" and that is the default. A model somebody chose stays, and so does another provider put first.
**Safety.** The quick way once called "Empty trash" safe. So every press that it calls safe (button, menu item, link, Enter, Delete) is read once more by a light model, which can only raise a doubt. Whether the task allows a step is still decided by the careful model alone: the light one took "order the cable" for a permission to pay. No answer counts as a doubt.
**Not taken.** The list of controls without the picture was faster (0.7 s) but wrong where the page says more than its controls. `gemini-4-live` was slower here (1.9 s) and often spoke instead of answering.
**Limits.** Measured on made-up screens, not yet on the owner's. Reading the screen, waiting for it to settle and the final check are as slow as before.

## ADR-057: Asking only about what is dangerous, until the person changes it. Accepted

**Question.** The owner speaks to JARVIS instead of using their hands, and had to press a button for ordinary work: "ask only for very dangerous things; when the settings say Ask first, show the panel".
**Decision.** The third choice of "Computer control" is now "Ask only about what is dangerous" and lasts until it is changed; 5 to 60 minutes can still be picked. "Ask first" is as before and stays the choice of everybody who has not changed it. JARVIS cannot change it himself.
**Still asked, also then:** deleting, sending, payments, running or writing code, restart, shutdown and Wi-Fi, foreign plugins, keys and clicks in terminals, password managers and system tools, Shift+Delete, the Run window (also by Win+R and Win+X), text that looks like a command in the Start search or a folder window, Enter in a messenger or mail program, and clicks described with words such as pay, send or delete, in English, Russian and Uzbek, in the browser as well and there with "Ask first" too. The screen agent asks before each of its steps that pay or cannot be undone.
**No longer asked then:** closing programs (each asks itself about unsaved work, nothing is killed) and sorting the desktop (undone with a word).
**Limits.** From a phone this choice counts as "Ask first": through Telegram, the cloud and the page in the local network. A request stays the phone's until somebody says or types something at the computer, however long the work takes. The screen agent is asked about before it starts for a phone too. Tasks that work alone in the background need the choice with a set time. The choice with a set time asks before closing, as the setup promises.
**After the button.** What came of it is always told to the conversation. The same question is not put twice while it waits.
**Changes** the hour that ADR and settings gave "On" as the longest time, by the owner's word of 2026-12-29. "Allow until I lock or quit" for one tool keeps its hour.
