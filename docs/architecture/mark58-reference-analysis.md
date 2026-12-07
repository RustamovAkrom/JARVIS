# Mark-LVIII reference analysis

## Source and licensing

Reference reviewed: [FatihMakes/Mark-LVIII](https://github.com/FatihMakes/Mark-LVIII),
especially its repository overview and documented `gui/` organization. The
repository exposes a `LICENSE` file, but its text was not available through the
read-only source view used for this review. No code was copied or adapted, so
there is no incorporated-code license dependency. The JARVIS repository itself
is MIT licensed.

## Relevant patterns

The Mark-LVIII README describes a split GUI package (`theme`, `metrics`, HUD,
widgets, overlays, provider panel, window, style/reactor) while retaining a
top-level `ui.py` compatibility facade. It also emphasizes a single popup at a
time, resizing the popup to the usable window area, and optional visual modes
that preserve user choices. The documented design keeps the GUI framework and
runtime in Python and advertises cross-platform fallbacks rather than implying
identical OS capabilities everywhere.

These are project-reported design choices, not independently measured
performance claims. See the upstream [README](https://github.com/FatihMakes/Mark-LVIII#readme)
and [repository tree](https://github.com/FatihMakes/Mark-LVIII/tree/main/gui).

## Comparison with JARVIS

JARVIS already has a larger functional surface and established seams:
`gui/components/`, `gui/panels/`, `gui/settings/`, `gui/themes/`, the `ui.py`
facade, `gui/app/chat_store.py`, runtime services, plugin/provider registries,
and cross-platform Qt compatibility. It also has chat/workspace/terminal and
connected-app workflows that should not be collapsed into a HUD-only model.

The remaining architectural contrast is concentration: most window lifecycle
and UI composition still live in `gui/app/main_window.py`, while runtime session
coordination is concentrated in `main.py`. JARVIS also has a task engine,
provider pipeline, and configuration boundaries that Mark-LVIII's README does
not claim to solve in the same way.

## Improvements selected

- Keep `ui.py` as a compatibility facade while moving only cohesive,
  independently testable UI responsibilities into existing packages.
- Prefer explicit panels and runtime adapters over direct widget access to Core
  internals; keep state-changing commands behind existing callbacks/signals.
- Preserve a single clear owner for transient popups and verify their geometry
  on resize/fullscreen changes, where the current product has equivalent
  overlays.
- Retain optional appearance modes and user preferences; measure paint and
  startup costs before adding animated HUD effects.
- Keep OS capability checks explicit and communicate unsupported actions
  instead of faking success.

## Patterns deliberately rejected

- Do not transplant the Arc Core, animated backgrounds, dock, or numbered HUD
  aesthetic merely because the reference uses them. JARVIS has an established
  interface and these additions need user value and measured rendering cost.
- Do not replace the task/chat/workspace interface with a single-screen HUD.
- Do not copy source code until the upstream license terms are independently
  checked and compatible with the intended use.
- Do not add a marketplace, new dependency-injection framework, event bus, or
  service locator. These are excluded or unsupported by the current needs.

## Next validation

Any UI extraction should be compared against current JARVIS behavior and covered
by its Qt facade, settings, chat, and panel tests. Reference claims about speed
or model accuracy should not be used as JARVIS metrics; collect JARVIS-specific
measurements instead.
