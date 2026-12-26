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
