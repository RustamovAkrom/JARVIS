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

None yet. Each entry records original behaviour, bottleneck, change, measured result and trade-offs.
