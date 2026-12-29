# Performance report

Phase 0 baseline, 2026-12-23. Windows 11, 16 logical CPUs, Python 3.14.7, throwaway profile, `QT_QPA_PLATFORM=offscreen`.

**Limits.** Offscreen Qt renders in software and has no real display, microphone or network session. These numbers are for comparison between builds, not a statement of what a user sees. Startup varied by up to 2x between runs. GPU use, voice latency, long-run memory growth and true launch-to-interactive time are **not measured**.

| Metric | Result |
| --- | --- |
| `import main` (3 runs) | 1.78 s, 2.13 s, 2.76 s |
| Construct `JarvisUI` | 0.97 s, 1.98 s, 2.06 s |
| Discover 20 actions | 0.60 s (1 run) |
| Discover 49 plugins | 2.14 s (1 run) |
| Memory after window creation / after idle | 120 MB / 143 MB |
| Idle CPU, interface only | 30 to 35% of one core |
| Interface thread gap (5 ms timer) | p95 13 to 21 ms, max 28 to 57 ms |
| Threads at idle | 35 |
| Read settings (`load_api_keys`) | 0.15 to 0.37 ms per call, file read each time |
| Tool schemas per session | 69 tools, about 105,500 characters, roughly 26,000 tokens (4 characters per token estimate) |
| Test suite | 30.9 s |

## Media transport

2026-12-24, same computer, `tools/benchmarks/media_transport.py`. Median time between two **Python** processes over a local pipe. Rust is not measured yet.

| Content | JSON with base64 | Binary | Shared memory |
| --- | --- | --- | --- |
| 20 ms of audio | 0.05 ms | 0.03 ms | 0.02 ms |
| JPEG 1280x720, 237 KB | 2.24 ms | 0.08 ms | 0.03 ms |
| Raw 1080p frame | 94.9 ms | 5.3 ms | 0.9 ms |
| Raw 4K frame | 323.7 ms | 22.1 ms | 3.7 ms |

Finding what changed between two frames takes 2.4 ms at 1080p and 9.5 ms at 4K. Shrinking and encoding with Pillow takes 31 ms and 97 ms, far more than sending. That is the part worth moving to Rust.

## Gemini

2026-12-24, `tools/benchmarks/live_latency.py`, from the owner's network. **Synthetic English speech and drawn pictures**, not a microphone or a real desktop.

| Path | Median | Range | Right |
| --- | --- | --- | --- |
| End of speech to tool call, `gemini-live-1` | 1.48 s | 1.44 to 1.50 | 5 of 5 |
| The same, `gemini-3.1-flash-live-preview` (used today) | 1.85 s | 1.85 to 1.88 | 5 of 5 |
| Picture to action, `gemini-3.5-flash-lite` | 1.08 s | 0.76 to 1.82 | 5 of 5 |
| List of elements to action, same model | 0.65 s | 0.48 to 5.50 | 5 of 5 |
| Noticing a change in live video, `gemini-live-1` | 0.91 s | 0.57 to 1.25 | 2 of 4 |

The last row is not a result about accuracy: the two failed rounds were refused because the key's quota was used up. Five tries are enough to choose a direction, not to promise a speed.

Not measured: Russian and Uzbek speech, a real microphone, `gemini-live-duplex-1`, reading elements from real applications, and action to visual check.

## Screen agent

2026-12-28, `tools/benchmarks/screen_agent.py`, Windows 11. The real agent with real screenshots, control lists, mouse and keyboard in a window of the benchmark. **The model is a stand-in** that never errs and answers in the median times of the section above (1.08 s with a picture, 0.65 s without), so requests and seconds are the best case. "Own" is the time without the model. Medians of the runs that were not disturbed.

| Task | Total | Own | Requests | Runs |
| --- | --- | --- | --- | --- |
| Press a button | 6.9 s | 1.9 s | 5 | 3 |
| One field and save | 9.4 s | 3.4 s | 6 | 3 |
| A form of five parts | 18.0 s | 8.7 s | 9 | 1 |
| Wait 3 s for loading, then open | 11.4 s | 4.3 s | 7 | 2 |
| Scroll to the last of 60 rows and choose it | 16.1 s | 6.8 s | 9 | 3 |
| Set a slider | 7.1 s | 2.2 s | 5 | 3 |
| Press a button that is only drawn | 8.0 s | 2.0 s | 6 | 3 |
| Press a button, something moves beside it | 10.0 s | 5.0 s | 5 | 3 |
| The form, something moves beside it | 33.5 s | 24.2 s | 9 | 3 |

Three more runs ended at once because another program was in front. An earlier pass gave 19.0 s for the form.

Where it goes:

1. **Movement elsewhere.** `settle` watches the whole monitor, so a video or a chat beside the window makes every action wait the full 4 s: 20 of the 24 s of the form.
2. **One action per request.** The form takes six decisions, one for each part and one to say it is done.
3. **Four requests around the work:** one before it (is a secret needed), one to say it is done, two to check that. They are most of a one-click task. The checks are there for a reason; only their cost is in question.

Targets *(proposed)*: movement elsewhere adds no more than 1 s to the form; the form takes at most 5 requests; opening a program, scrolling and stopping need none.

Not measured: real answers of a model and its mistakes, the longer thinking at the first step, other programs, macOS and Linux.

## Speaking over JARVIS

2026-12-28, Windows. Two synthetic voices, one as JARVIS and one as the person, then the other way round; ten phrases, from "Stop." to a whole sentence. The room is computed: echo, reverberation, noise, 0.2 s of buffer in the device, converters of 0.1 to 0.2 s. When the listener says so, the sound stops as it would in the program.

| Room | Echo against the voice of JARVIS | Phrases heard | Stopped for nothing, 88 s |
| --- | --- | --- | --- |
| Headphones | none | 10 of 10 | 0 |
| Desk speakers | 0.35 | 10 of 10 | 0 |
| Loud, ringing room | 0.9 | 10 of 10 | 0 |
| Laptop speakers | 1.3 | 9 of 10 | 0 |
| Desk, quiet person | 0.5 | 9 of 10 | 0 |

The sound is held 0.3 to 0.7 s after the phrase begins, plus what is already in the device. Turning the volume up or down makes him hold for 0.7 s once and go on. A cough, keys, a knock and a ring did not stop him. The guard used before heard 0 of 10 in every room with loudspeakers. A real room was not measured.

## Bottlenecks

1. **Idle painting.** A 10-second idle profile attributes most interface work to the animated orb: 220 paints, about 77,000 ellipses, 2.2 s of `paintEvent` time (profiler overhead included). Pause it when hidden, lower the idle rate, cache sprites. Longer term, use the GPU in the Rust interface.
2. **Tool schemas.** Send a core set plus tool search, instead of all 69. Expected to reduce input tokens; the effect on latency must be measured.
3. **Startup.** Plugin discovery imports every plugin. Cache manifests and import on first use. The Rust shell can show a window while Python loads.
4. **Settings reads.** Cache by modification time.

## What the Rust migration will not improve

Reply latency is mostly the model, the network and end-of-speech detection. Rust helps rendering, perceived startup and isolation from Python stalls.

## Targets *(proposed)*

Idle interface CPU under 3% of one core; window visible within 500 ms; no interface stall over 50 ms; tool schemas under 8,000 tokens per session. The limits for the new interface are in ADR-008.

## Optimisation log

Each entry records original behaviour, bottleneck, change, measured result and trade-offs.

### The orb of the Rust window, 2026-12-24

- **Before:** the whole card was drawn again for every picture of the screen, 144 times a second here.
- **Change:** 30 pictures a second (`FRAME` in `assistant.rs`).
- **Measured**, one release build each, 5 seconds a state, share of one core:

| State | Before | After |
| --- | --- | --- |
| Thinking | 22 to 44% | 4 to 8% |
| Speaking | 22 to 24% | 9% |
| Asleep | 2.5 to 6% | 0.3 to 2.5% |

- **Not comparable:** listening. The orb follows the microphone, so noise in the room decides (0.3 to 23% before, up to 1% after).
- **Trade-off:** the movement is less fine than the screen allows.

### Waiting after an action of the screen agent, 2026-12-28

- **Before:** after each action the whole monitor had to become still, up to 4 s.
- **Change:** only the window in front, asked again at every poll, and the place of the action (`settle` in `plugins/_screen_eyes.py`). The whole monitor still counts while a program is being opened, and when the window is not known.
- **Measured** with `tools/benchmarks/screen_agent.py`, three runs each, a small video beside the window:

| Task | Before | After | Without a video |
| --- | --- | --- | --- |
| Press a button | 10.0 s | 6.9 s | 6.9 s |
| A form of five parts | 33.5 s | 18.0 s | 18.0 s |

- **Trade-off:** a menu that opens outside the window is not waited for by itself. What it changed is still measured. Now and then a part of the video is still named among the changed areas. Movement inside the window is waited for as before.

### Several actions of the screen agent from one request, 2026-12-28

- **Before:** one request for every action, and one more to say that the task is done.
- **Change:** ADR-043. Actions that only fill in named controls come together; the check of the result follows the last action directly.
- **Measured** with `tools/benchmarks/screen_agent.py`, three runs each, all 21 right, nothing moving beside the window:

| Task | Requests before | after | Time before | after |
| --- | --- | --- | --- | --- |
| Press a button | 5 | 4 | 6.9 s | 5.8 s |
| One field and save | 6 | 5 | 9.4 s | 8.3 s |
| A form of five parts | 9 | 5 | 18.0 s | 13.7 s |
| Wait 3 s for loading, then open | 7 | 6 | 11.4 s | 10.3 s |
| Scroll to the last of 60 rows and choose it | 9 | 8 | 15.8 s | 14.7 s |
| Set a slider | 5 | 4 | 7.1 s | 6.0 s |
| Press a button that is only drawn | 6 | 5 | 8.0 s | 6.9 s |

- **Not measured:** whether Gemini uses this as told. The stand-in model does so always. A model that never sends `then` or `finishes` works as before.
- **Trade-off:** a wrong `finishes` costs two requests, once in a task.

### Smoothness of the orb, 2026-12-28

- **Before:** the panel waited 33 ms between two pictures, so there were never more than 30 a second.
- **Change:** pictures follow the refresh of the screen, at most about 70 a second. The grid under a small orb has 24 by 24 points instead of 40 by 40. The answer, the menu and the unfolded panel come in softly; the window has its size at once.
- **Measured** on the owner's computer, release build, imitated model, share of one core:

| | Before | After |
| --- | --- | --- |
| Pictures a second while thinking or speaking | at most 30 | 72 |
| Longest gap between two | not measured | 20 ms |
| Thinking | 6.2 % | 13.7 % |
| Speaking | 8.1 % | 14.4 % |
| Listening, mouse at rest | 0.5 % | 1.6 % |

- **Trade-off:** more than twice the pictures cost about twice the work while it moves. Following the mouse costs the same. On battery saver the toolkit allows 30 a second.
- **Panel:** 147 units high before the change of the same day, 106 after it, with the same parts.

## Gemini 4 Live beside the standard model (2026-12-29)

- **Measured** with the real service through JARVIS's own core. Three times the same question, a sentence in Uzbek made by a synthetic voice, from its last sound to the first sound of the answer:

| | Gemini 4 Live | Standard |
| --- | --- | --- |
| Each | 1.35, 1.33, 1.34 s | 1.69, 1.54, 1.52 s |
| Sentence heard rightly | 3 of 3 | 1 of 3 |

- **Limits:** three rounds on one connection. The voice was made by Gemini 4 Live itself, which may favour it. All six answers were right.

Later the same day, 12 spoken commands a round, half in a voice of each model, tools imitated:

| | Gemini 4 Live | Previous (Gemini 3.1) |
| --- | --- | --- |
| Quiet, languages told: done rightly | 12 and 12 of 12 | 12 and 11 of 12 |
| Quiet, median until the answer or the action | 1.18 and 1.21 s | 1.59 and 1.65 s |
| A video in English behind: done rightly | 12 and 9 of 12 | 4 of 12 |
| Languages not told | one missed, the volume 80 instead of 30 | the volume 50 instead of 30 |

- **Limits:** one or two rounds each. The noise was mixed in, not recorded in a room.

## A decision on the screen, 2026-12-29

Six made-up screens (video results, a form, a switch, a list of stories, files, a finished task) with the real models and a free key.

| Way | Median | Longest | Right |
|---|---:|---:|---:|
| Before, on the owner's screen, `gemini-3.5-flash` | 3.7 to 4.8 s | | |
| Light model, thinking, long answer | 3.9 s | | 5 of 5 |
| Light model, short answer | 1.4 s | | 5 of 5 |
| `gemini-4-live`, open session | 1.9 s | 12 s | 17 of 18 |
| `gemini-4-live`, only the list of controls | 0.7 s | 12 s | 8 of 12 |
| `gemini-3.1-flash-live-preview`, open session | 0.95 s | 1.1 s | 18 of 18 |
| The same through the finished code | **0.89 s** | 1.35 s | 12 of 12 |

A press that is called safe costs a second reading of 0.7 s; it was right in 11 of 11. `gemini-3.5-flash` could not be measured beside them: it was overloaded or out of its limit.
