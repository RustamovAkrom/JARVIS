# The website of JARVIS

<https://rustamovakrom.github.io/JARVIS/> in English, Russian and Uzbek. This branch holds only the site; the program is in [`main`](https://github.com/RustamovAkrom/JARVIS).

- `src/texts.py`, `src/more.py`: all texts, the three languages side by side.
- `src/page.html`: the page. `assets/`: styles, behaviour, and the drop (`orb.js`, the formulas of the program on the graphics card).
- `python build.py` makes `index.html`, `ru/`, `uz/` and `404.html`. Do not edit those by hand.

To look at it: `python -m http.server`, then <http://localhost:8000>.

GitHub Pages serves this branch from its root (**Settings → Pages → Deploy from a branch → `website`, `/ (root)`**). A push is published by itself.
