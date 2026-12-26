# Development

[Main page](../README.md) · [Architecture](ARCHITECTURE.md)

## Run from source

Needs Python 3.12 or newer; 3.14 is recommended and used for the release.

**Windows, PowerShell**

```powershell
git clone https://github.com/RustamovAkrom/JARVIS.git
cd JARVIS
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe setup.py
```

**macOS and Linux**

```bash
git clone https://github.com/RustamovAkrom/JARVIS.git
cd JARVIS
python3.14 -m venv .venv
.venv/bin/python setup.py
```

`setup.py` installs the packages of `requirements.txt`, the browsers for browser control, and the `jarvis` command. Open a new terminal afterwards; `jarvis` then opens the previous window.

### The new window

It needs [Rust](https://rustup.rs) and the `.venv` from above. Close JARVIS first: one profile, one JARVIS.

```powershell
cargo run --release --manifest-path desktop/Cargo.toml -p jarvis-desktop
```

It is made for Windows first. It is built and tested on macOS and Linux too, but has not been tried there on real desktops.

### Without a window

```powershell
.\.venv\Scripts\python.exe -m jarvis_core
```

This talks in the terminal. It cannot approve actions.

### Do not touch your own data

Use an empty profile for trying things out:

```powershell
$env:JARVIS_PROFILE_DIR = "$env:TEMP\jarvis-try"
```

## Tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m tools.i18n_coverage --strict
```

```powershell
cd desktop
cargo fmt --check
cargo clippy --all-targets
cargo test
```

Devices, networks and services are imitated in many tests. A passed test does not replace a look at the real thing.

## Add a tool

**An action**, for something that belongs to JARVIS:

1. Make a module in `actions/` with a `TOOL` dictionary: a unique name, a description, a schema of the parameters, and a handler.
2. Check all input, and use the shared services for permissions, questions, undo and paths.
3. Test that it works, and also wrong input, a refused permission and a failure.

**A plugin**, for something optional: start from [`plugins/_template.py`](../plugins/_template.py) and read [Developing a plugin](plugins.md#developing-a-plugin). Add it to the [catalogue](plugins.md); a test compares the two.

**A connected app**: see [Connected Apps](connected_apps.md).

### House rules

- Windows, conversation, models, actions and plugins stay in their own places. No request to a model in a window.
- No tool goes around the gate. Permission and question are part of a tool.
- Only `core/system/` asks which operating system this is.
- Data goes to the paths of `core/runtime_paths.py`.
- Requests to the network and other programs have a time limit.
- Texts for people go into `locales/ui/` in English, Russian and Uzbek.
- A repaired bug gets a test.
- No keys, tokens or private data in commits, logs or screenshots.

## Checks on GitHub

`tests.yml` runs once for a pull request and before every release:

| | |
|---|---|
| Python 3.14 | Windows, Ubuntu; also without Qt |
| Python 3.13 | macOS on Intel; also without Qt |
| Python 3.12 | Ubuntu |
| PySide6 instead of PyQt6 | Ubuntu |
| The window in Rust | Windows, Ubuntu, macOS |

Started by hand (**Actions → Tests → Run workflow**) it covers Python 3.12, 3.13 and 3.14 on all three systems, and also Macs with Apple's own processor. GitHub often has none of these free, so they are not part of the usual run. What Rust has built is kept between runs. A branch without a pull request is not checked by itself.

## Releases

`release.yml` makes a release from every change on `main`, except when only documents changed (`*.md`, `docs/`, `LICENSE`).

1. The tests and the installer run at the same time. If one of them fails, nothing is published. Only macOS is an exception: it is tested and shown, but GitHub often has no computer for it, and the installer is for Windows.
2. The version is the one in `pyproject.toml` when it was raised, otherwise the last released one plus a patch (`tools/release_version.py`).
3. PyInstaller freezes the core, Cargo builds the window, and Velopack packs both into one installer. Before that, the window has to start the core and hear from it.
4. **Re-run failed jobs** on the page of the run goes on with the installer that was already built.
5. The release gets `JARVIS-stable-Setup.exe`, the packages for updates and `SHA256SUMS.txt`.

Installed copies find it [by themselves](user-guide.md#updates). The installer is not signed yet.

A pull request builds the installer only when it changes how that is made. To try an installer and an update without publishing anything:

```powershell
python tools/build_release.py --trial trial/feed --id JARVISTrial --version 2.0.0 --output trial/feed
```

## Older plans and reports

[`docs/modernization/`](modernization/ROADMAP.md) holds the road map, decisions, repaired bugs and measurements of version 2. [`docs/architecture/`](architecture/current-architecture-audit.md) holds the audits from before it.
