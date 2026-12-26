# PyInstaller onedir build consumed by Velopack. User config and data are
# intentionally excluded: all mutable state lives in LocalAppData/JARVIS-data.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

root = Path(SPECPATH)
datas = []
# Ship only runtime assets. Fonts are not registered or used by the UI, while
# the banner and desktop PNG are documentation/source artwork (the app icon is
# already embedded as config/jarvis.ico).
for folder in (
    "assets/icons",
    "assets/vendor",
    "agents",
    "models",
    "dashboard",
    "actions",
    "locales",
    "skills",
):
    candidate = root / folder
    if candidate.exists():
        datas.append((str(candidate), folder))

brand_logo = root / "assets" / "desktop" / "interfays_icon.png"
if brand_logo.exists():
    datas.append((str(brand_logo), "assets/desktop"))

# These packages are discovered from source at runtime. Stage their files one
# by one so development-only modules are not shipped with the desktop app.
for folder in ("providers", "plugins"):
    candidate = root / folder
    if not candidate.exists():
        continue
    for path in candidate.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        # Voices that this computer has downloaded; everybody gets their own.
        if path.relative_to(candidate).parts[0] == "voices":
            continue
        if (folder, path.name) in {
            ("providers", "_tests.py"),
            ("plugins", "_template.py"),
        }:
            continue
        datas.append((str(path), str(path.relative_to(root).parent)))
datas.extend(collect_data_files("py3langid"))
datas.extend([
    (str(root / "core" / "promt.txt"), "core"),
    (str(root / "pyproject.toml"), "."),
    (str(root / "config" / "jarvis.ico"), "config"),
])

def runtime_submodules(package):
    """Collect runtime modules while filtering tests before hidden-import analysis."""
    excluded_parts = {"tests", "testing"}

    def include(name):
        return not any(
            part in excluded_parts or part.startswith(("test_", "_test"))
            for part in name.split(".")
        )

    # Filtering at collection time prevents test-only modules (notably the
    # large google.genai.tests tree) from entering PyInstaller's analysis.
    return collect_submodules(package, filter=include)


# Playwright is imported dynamically by browser actions. Collect its Python
# modules and the bundled Node driver assets explicitly; collecting only
# submodules leaves frozen builds without the "playwright" package at runtime.
playwright_datas, playwright_binaries, playwright_hiddenimports = collect_all(
    "playwright",
    include_py_files=False,
)
datas.extend(playwright_datas)
binaries = list(playwright_binaries)

# Both local speech engines are first-party settings choices and are declared
# as project dependencies. Their imports are dynamic, so collect package
# modules and native runtime libraries explicitly for the frozen release.
speech_hiddenimports = []
for package in ("faster_whisper", "ctranslate2", "piper"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas.extend(package_datas)
    binaries.extend(package_binaries)
    speech_hiddenimports.extend(package_hiddenimports)

# "main" is this program itself; the core of the new window and some plugins
# import it by that name.
hiddenimports = ["PyQt6.QtNetwork", "main", *playwright_hiddenimports, *speech_hiddenimports]
# Named only in strings, see core/lazyimport.py.
hiddenimports += ["cv2", "psutil", "pyautogui", "pyperclip"]
for package in ("core", "jarvis_core", "memory", "cli", "actions", "plugins", "providers", "google.genai", "sounddevice"):
    try:
        hiddenimports += runtime_submodules(package)
    except (ImportError, ModuleNotFoundError):
        # Optional integrations are guarded at runtime; a missing optional
        # package must not prevent a build for the current target platform.
        pass

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tests", "tkinter", "google.genai.tests"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="jarvis-core",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    icon=str(root / "config" / "jarvis.ico"),
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="JARVIS",
)
