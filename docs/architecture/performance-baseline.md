# Import-time baseline

## Scope

These measurements isolate Python module imports, starting the timer after the
interpreter has initialized. They do not measure process launch, Qt window
construction, first paint, API connection, time-to-interactive, idle CPU, or
memory. The desktop startup path needs an interactive audio/display session for
reliable end-to-end measurements, which was not available in this run.

## Measurement

Environment: Windows workspace venv, Python 3.14, `QT_QPA_PLATFORM=offscreen`,
and a fresh subprocess for each sample. Each path was measured five times with
`time.perf_counter()` around imports only.

The eager path simulates the prior import order: `numpy`,
`actions.screen_processor`, then `main`. The lazy path imports `main`; the
vision module is now imported only inside the explicit `screen_process` action.

| Import path | Samples (ms) | Median |
| --- | --- | ---: |
| Eager vision import | 1769, 1726, 1669, 1771, 1720 | 1726 ms |
| Lazy vision import | 1641, 1648, 1643, 1615, 1644 | 1643 ms |

The median import-only reduction is **83 ms (4.8%)** in this environment. This
is a module import result, not a claim about end-to-end application startup.
`tests/test_startup_imports.py` verifies in a fresh process that ordinary
`import main` leaves `actions.screen_processor` unloaded. The first explicit
vision action now pays that import cost instead.

## Remaining measurements

Measure actual launch-to-first-paint and launch-to-interactive time on a
supported desktop, then profile panel construction, idle CPU, and memory. Keep
those results separate from import-only timings and repeat them under the same
hardware, profile, and optional-service conditions before claiming further
gains.
