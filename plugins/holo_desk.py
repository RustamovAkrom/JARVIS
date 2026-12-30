"""
Plugin — Holo Desk: your camera picture fills the screen, and glass panels -
clock, system, weather, news, notes, what's coming up, a 3D model, pictures,
videos, any text - float in it. You move them with your hands.

    "Open the holo desk"                       the desk, with the panels you left
    "Show the weather in Tokyo on the desk"    a weather panel flies in
    "Put the news / my notes / your head up"   the same, for each kind
    "Play this video on the desk"              a video panel (a file or a link)
    "Put this recipe on the holo desk"         the assistant's own text, as a panel
    Point at a panel and say:
      "close this", "make this bigger / smaller", "bring this to the middle"
      "read this", "what is this?", "summarize this"   (a headline, a note...)
    "Save this desk as work" / "Open my work desk"
    "Build a robot in 3D" / "Make its head red" / "Give it wings"   a 3D model (_shapes.py)
    "Close everything" / "Bring them back"     the same as the two-hand squeeze / spread
    "Put the desk over my screen"              overlay: panels over your own programs
    "Close the holo desk"

    Hands: pinch a panel's title bar to take it (inside a list, a pinch
    scrolls), open the fingers to let go; fling it - holding or letting go - and
    it flies; out of the screen it closes. Pull a held panel towards you and it
    grows. Two hands on one panel resize it. Two open hands pressed together put
    every panel away; pulled apart, they come back. Pinch and hold on empty
    space: a ring of panels opens round the hand. A quick pinch taps. The ?
    button shows all of this (and opens after the first lesson). The mouse
    does it too; Alt+Tab goes to other programs; Esc closes.

Hands: _hands.py (the camera chosen in AUDIO & CAMERA; local models). The
desk: _holo_desk_core.py - other plugins can add their own panel kinds there
(register_panel).
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from core.lazyimport import installed

if not installed("cv2"):  # pragma: no cover
    raise ImportError(
        "holo_desk needs OpenCV, which is not installed. "
        "Run: pip install opencv-python"
    )

# Plugin Loader imports bundled plugins as plugins.<name>.
# Do not catch ImportError from inside these helpers and retry as top-level
# modules: that masks the real dependency failure as 'pip install _hands'.
from plugins import _hands as H
from plugins import _holo_desk_core as D
from plugins import _shapes as S

_NAME = "holo_desk"
_NS = "holo_desk"

PLUGIN = {
    "level": "basic",
    "label": "Holo Desk",
    "summary": (
        "Your camera fills the screen and glass panels float in it - clock, system, "
        "weather, news, notes, 3D models that JARVIS builds from your words - and you move them with your hands."
    ),
    "setup": [
        "Needs a webcam - choose it in AUDIO & CAMERA.",
        'Say: "Open the holo desk."',
        'The first time it asks to see your hand: open it, then pinch three times. Say "learn my hand" to do it again.',
        "Pinch a panel's title bar - or close your open hand into a fist over it - to move it, let go while moving to throw it, throw it off the screen to close it.",
        "Pinch inside a list to scroll it. Pull a held panel towards you to make it bigger.",
        "Pinch one panel with both hands and pull apart to make it bigger.",
        "Clap both open hands together fast, like catching a fly, to close every panel; pull them apart to bring them back.",
        "Pinch and hold on empty space: a ring of panels opens around your hand.",
        "Pinch a button at the bottom to pull out a new panel; ? shows every gesture.",
        'Say: "Put the desk over my screen" - the panels float over your own programs.',
        'Say: "Build a robot in 3D", then "make its head red" or "give it wings".',
        "Pinch inside a 3D model and move to turn it; a quick pinch chooses a part.",
        'Point at a panel and say "close this", "read this" or "make this bigger".',
        'Say: "Save this desk as work" and later "Open my work desk."',
    ],
    "phrases": [
        "Clock",
        "System",
        "Weather",
        "News",
        "Notes",
        "Coming up",
        "Timer",
        "Teach",
        "Teach me your hand",
        "Show an open hand and hold it still",
        "Bring the thumb and the index finger together and hold",
        "Now open the fingers",
        "Done. I know your hand now",
        "I could not tell the pinch from the open hand. Turn the palm to the camera and show the open hand again",
        "Only the distance between the fingers is kept, no pictures",
        "Tap to start",
        "Tap to pause",
        "Time is up",
        "3D hologram",
        "Weather data is unavailable.",
        "Camera: {n} frames a second",
        "It is dark here. More light on your hands makes them easier to follow",
        "Or close your open hand into a fist over a panel: it holds just as well",
        "If a pinch is missed, press the hand button and show me your hand",
        "3D model",
        "Picture",
        "Video",
        "Note",
        "Close",
        "Guide",
        "Overlay",
        "Camera",
        "How to use the desk",
        "Loading…",
        "No news right now.",
        "No notes yet.",
        "Pinch a panel's title bar to pick it up, open your fingers to let go",
        "Fling it while holding - off the screen, it closes",
        "Pinch inside a list and move up or down to scroll",
        "Pinch one panel with both hands, pull apart or together to resize",
        "Pull a held panel towards you to make it bigger",
        "Clap both open hands together fast, like catching a fly, to close everything; pull them apart to bring it back",
        "Pinch and hold on empty space: a ring of panels opens around your hand",
        "A quick pinch presses buttons, headlines, notes and ✕",
        'Point at a panel and say "close this", "read this" or "make this bigger"',
        "Pinch inside the 3D model and move to turn it; a quick pinch chooses a part",
        'Say: "build a robot in 3D", then "make its head red"',
        'Say: "build a robot in 3D"',
        "Building: {name}…",
        "This model did not work out. Say it again in other words",
        "Overlay: the panels float over your own screen and the mouse is yours",
        "Alt+Tab switches to other programs; Esc or ✕ leaves the desk",
        "Raise your hand - pinch a panel to move it, pinch a button to open one",
        'Say which city: "show the weather in Paris on the holo desk"',
        "Connect your Obsidian vault in Obsidian's plugin settings to see your notes here.",
        'Nothing scheduled. Say: "remind me at 6 to call mom".',
        "This picture could not be opened.",
    ],
    "name": "holo_desk",
    "brief": "Holo Desk: a full-screen camera view with floating panels moved by hand; builds and changes 3D models of anything (robot, toy, mask) as holograms; 'this' = the panel pointed at.",
    "description": (
        "The Holo Desk: the camera picture fills the screen and glass panels float in it, "
        "moved by the user's hands. "
        "action='open': 'open the holo desk'. action='close'. action='clear' removes every panel. "
        "action='show' puts a panel on it (opening the desk if needed): panel='clock' | "
        "'system' | 'weather' (city) | 'news' (topic) | 'notes' | 'routines' (what is coming "
        "up) | 'timer' (minutes; a countdown that rings only while the desk is open - for a "
        "reminder that must come whatever happens use the reminders) | 'model' (name of a model built before, or path to a .obj) | 'image' (path) | "
        "'video' (path or link) | 'text' (title + text: anything the user asks to put on the "
        "desk - a recipe, a list, your answer; writing over the user's own windows without the "
        "camera is draw_on_screen). "
        "action='build' creates a NEW 3D model of anything the user names - a toy, a mask, a "
        "robot, a house - and shows it as a hologram they can turn: object = what it is, how = "
        "every wish about its look. action='change' changes the 3D model on the desk: for one "
        "simple change give part (a name from its parts; empty = the part the user has chosen, "
        "'all' = everything) with color (#rrggbb), scale (1.5 = bigger), move, turn or "
        "remove=true; for anything else (add wings, make it scarier) give only how. "
        "action='undo' takes the last change back, action='models' lists the models built "
        "before, action='export' writes the model as an .obj file for 3D programs and printers. "
        "action='this' acts on the panel the user is pointing at or holding - use it whenever "
        "the desk is open and they say this / that / it about something on screen: op='close' "
        "| 'bigger' | 'smaller' | 'center' | 'read' (returns what the panel shows, so you can "
        "read it out, explain or summarize it - 'what is this?', 'summarize this'). "
        "action='save' (name) keeps the panels as a named desk; action='load' (name) opens one; "
        "action='desks' lists them. action='clear' puts every panel away ('close everything'); "
        "action='restore' brings them back ('bring them back'). action='mode' with mode='overlay' "
        "floats the panels over the user's own screen ('put the desk over my screen') or "
        "mode='camera' shows the camera picture behind them. action='help' shows every gesture "
        "('how do I use the desk?'). action='teach' ('learn my hand', 'you do not see my pinch') "
        "runs a short lesson after which this user's pinch is recognised better."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "'open', 'close', 'show', 'this', 'clear', "
                "'restore', 'save', 'load', 'desks', 'mode', "
                "'teach', 'help', 'build', 'change', 'undo', 'models' or 'export'",
            },
            "mode": {"type": "STRING", "description": "for mode: overlay or camera"},
            "panel": {
                "type": "STRING",
                "description": "for show: clock, system, weather, news, notes, "
                "routines, timer, model, image, video or text",
            },
            "op": {
                "type": "STRING",
                "description": "for this: close, bigger, smaller, center or read",
            },
            "city": {
                "type": "STRING",
                "description": "weather: the city, in any language",
            },
            "minutes": {"type": "NUMBER", "description": "timer: how long"},
            "topic": {
                "type": "STRING",
                "description": "news: what about (empty: top news)",
            },
            "title": {"type": "STRING", "description": "text: a short title"},
            "text": {"type": "STRING", "description": "text: what the panel says"},
            "path": {
                "type": "STRING",
                "description": "image, video or model: the file or link",
            },
            "name": {
                "type": "STRING",
                "description": "save / load: the desk's name, e.g. 'work'; show model: the model's name",
            },
            "object": {"type": "STRING", "description": "build: what to build"},
            "how": {
                "type": "STRING",
                "description": "build / change: the wishes in the user's own words",
            },
            "part": {"type": "STRING", "description": "change: which part, or all"},
            "color": {"type": "STRING", "description": "change: #rrggbb"},
            "scale": {"type": "NUMBER", "description": "change: how many times bigger"},
            "move": {
                "type": "ARRAY",
                "items": {"type": "NUMBER"},
                "description": "change: x right, y up, z to the viewer; the model is about 4 high",
            },
            "turn": {
                "type": "ARRAY",
                "items": {"type": "NUMBER"},
                "description": "change: degrees around x, y, z",
            },
            "remove": {"type": "BOOLEAN", "description": "change: takes the part away"},
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": _NS,
    "title": "◈  HOLO DESK",
    "fields": [
        {
            "key": "sounds",
            "label": "Sounds when I take, throw and open panels",
            "type": "toggle",
            "default": True,
        },
        {
            "key": "depth",
            "label": "Pull a held panel towards me to make it bigger",
            "type": "toggle",
            "default": True,
        },
        {
            "key": "overlay",
            "label": "Float the panels over my screen (no camera picture)",
            "type": "toggle",
            "default": False,
        },
    ],
}

_desk = {"window": None}


def _setting(key: str, default):
    try:
        from memory.config_manager import get_plugin_setting

        val = get_plugin_setting(_NS, key, default)
    except Exception:
        return default
    return val if isinstance(val, type(default)) else default


def _folder() -> Path:
    try:
        from core.paths import data_dir

        return Path(data_dir()) / "holo_desk"
    except Exception:
        return Path(__file__).resolve().parents[1] / "holo_desk_data"


def _desk_file(name: str) -> Path:
    slug = (
        re.sub(
            r"[^\w-]+", "-", str(name or "").strip().lower(), flags=re.UNICODE
        ).strip("-")[:40]
        or "desk"
    )
    return _folder() / "desks" / f"{slug}.json"


def saved_desks() -> list[str]:
    d = _folder() / "desks"
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def _gestures_captured(on: bool) -> None:
    """While the desk is open, the pinch and the swipes are its own."""
    try:
        from plugins import gesture_control

        (gesture_control.captured.set if on else gesture_control.captured.clear)()
    except Exception:
        pass


def _screen():
    try:
        from core import inputlock

        ui = inputlock.interface(0)
        win = getattr(ui, "_win", None)
        if win is not None and win.screen() is not None:
            return win.screen()
    except Exception:
        pass
    from core.qt.QtWidgets import QApplication

    return QApplication.primaryScreen()


def is_open() -> bool:
    w = _desk["window"]
    if w is None:
        return False
    visible = D.on_gui(w.isVisible)
    if visible:
        return True
    # A failed native-window recreation must not leave a stale "open" state or
    # keep the camera/gesture service claimed indefinitely.
    close_desk()
    return False


def _locked() -> bool:
    """Something holds the computer's input (core/inputlock, Face Lock)."""
    try:
        from core import inputlock

        return inputlock.held()
    except ImportError:
        return False


def _is_obj(path) -> bool:
    file = Path(str(path)).expanduser()
    return file.suffix.lower() == ".obj" and file.is_file()


def _follow_lock(w, every: float = 0.25) -> None:
    """The desk is a window over everything and holds the camera: when the
    input is locked it closes - the lock screen must be the top of the screen,
    and Face Lock needs the camera to see who is there."""
    while _desk["window"] is w:
        if _locked():
            print("[HoloDesk] the computer was locked: closing", flush=True)
            close_desk()
            return
        time.sleep(every)


def _doing() -> str:
    """What JARVIS is doing, for its eyes on the desk: "speaking",
    "listening", "thinking" or ""."""
    try:
        from core import inputlock

        ui = inputlock.interface(0)
        state = getattr(ui, "_state", None)  # the new window's side
        if not isinstance(state, str):
            hud = getattr(getattr(ui, "_win", None), "hud", None)
            state = getattr(hud, "state", "")
        return str(state or "").lower()
    except Exception:
        return ""


def _situation() -> str:
    """For the model, with every request while the desk is open
    (core/situation): what the user sees and holds - it is not the
    computer's own screen, so the screen tools cannot see it."""
    w = _desk["window"]
    if w is None:
        return ""
    panels = [pn for pn in list(w.panels) if not pn.closing]
    held = [pn for pn in panels if pn.held_by]
    chosen = w.focused()

    def name(pn):
        city = (
            str(pn.options.get("city") or (pn.data or {}).get("place") or "")
            if pn.kind == "weather"
            else ""
        )
        return f"{pn.title} ({city})" if city else pn.title

    return (
        "The Holo Desk is open and fills the screen: the user's camera picture with floating panels, "
        "not the computer's own screen - for anything about it use the holo_desk tool (action='this' "
        "for the panel they hold, point at or mean), never the screen tools. "
        f"Panels: {', '.join(name(pn) for pn in panels) or 'none'}. "
        f"In the user's hand: {', '.join(name(pn) for pn in held) or 'nothing'}. "
        f"'This' panel now: {name(chosen) if chosen is not None else 'none'}."
    )


def _host_panel(kind: str, **options) -> bool:
    """Another plugin's panel, while the desk covers the screen (core/situation
    show_panel): the desk's own panel of that kind, if it has one."""
    if kind not in D.KINDS or not is_open():
        return False
    w = _desk["window"]
    opts = {
        k: v
        for k, v in options.items()
        if isinstance(v, (str, int, float, bool)) and v != ""
    }
    return bool(D.on_gui(lambda: w.show_kind(kind, **opts) is not None))


def _tell_situation(on: bool) -> None:
    try:
        from core import situation
    except ImportError:
        return  # an older host (Jarvis) has no such thing
    if on:
        situation.register(_NAME, _situation)
        if hasattr(situation, "host"):
            situation.host(_NAME, "Holo Desk", _host_panel)
        if hasattr(situation, "stage"):
            situation.stage(True, *D.on_gui(_desk["window"].drop_on_screen))
    else:
        situation.unregister(_NAME)
        if hasattr(situation, "unhost"):
            situation.unhost(_NAME)
        if hasattr(situation, "stage"):
            situation.stage(False)


def open_desk() -> tuple[bool, str]:
    if is_open():
        return True, "already open"
    if _locked():
        return False, "the computer is locked - it opens once the owner unlocks it"
    if not H.SERVICE.acquire(_NAME):
        return False, H.SERVICE.error or "the hand models are missing"
    _gestures_captured(True)

    def make():
        w = D.HoloDesk(
            _folder() / "layout.json",
            on_close=lambda: close_desk(),
            sounds=_setting("sounds", True),
            depth=_setting("depth", True),
            mode="overlay" if _setting("overlay", False) else "camera",
            on_focus=_gestures_captured,
            show_help=False,
            teach=not H.load_taught(),
            state=_doing,
        )
        w.open_on(_screen())
        return w

    w = D.on_gui(make)
    if w is None:
        H.SERVICE.release(_NAME)
        _gestures_captured(False)
        return False, "the desk could not be opened"
    _desk["window"] = w
    _tell_situation(True)
    threading.Thread(
        target=_follow_lock, args=(w,), daemon=True, name="holo-lock"
    ).start()
    print("[HoloDesk] open", flush=True)
    return True, "open"


def close_desk() -> None:
    w = _desk["window"]
    if w is None:
        return
    _desk["window"] = None
    _tell_situation(False)
    D.on_gui(w.shutdown)
    H.SERVICE.release(_NAME)
    _gestures_captured(False)
    print("[HoloDesk] closed", flush=True)


def show(kind: str, **options) -> bool:
    if not is_open():
        ok, _why = open_desk()
        if not ok:
            return False
    w = _desk["window"]
    options = {k: v for k, v in options.items() if v not in (None, "")}
    # One of each live kind (asked for the weather again, the weather panel
    # there shows it); what carries its own content - a note, a picture, a
    # video - may be there many times.
    if kind in ("text", "image", "video", "timer"):
        return bool(D.on_gui(lambda: w.add(kind, **options) is not None))
    return bool(D.on_gui(lambda: w.show_kind(kind, **options) is not None))


def _timer(p: dict) -> dict:
    """A timer asked for with its minutes runs at once."""
    try:
        minutes = float(p.get("minutes") or 0)
    except (TypeError, ValueError):
        return {}
    return {"minutes": minutes, "start": True} if minutes > 0 else {}


def _video_source(src: str) -> tuple[str, str]:
    """(what the panel plays, why not). YouTube follows the HUD's own rule
    (actions/video_player): where its streams are not taken, it opens in the
    browser instead."""
    src = str(src or "").strip()
    if not src:
        return "", "a video panel needs a file or a link"
    try:
        from actions import video_player as vp
    except Exception:
        vp = None
    if vp is not None and vp._YT_VIDEO.match(src):
        if not vp._streams_youtube():
            import webbrowser

            webbrowser.open(src)
            return "", "opened in the browser (YouTube plays there)"
        video, _audio, _title, err = vp._resolve_youtube(src)
        return (video, "") if video else ("", err or "the video could not be resolved")
    if re.match(r"^https?://", src) or Path(src).is_file():
        return src, ""
    return "", "that file was not found"


# ── 3D models ────────────────────────────────────────────────────────────────


def _model_file(name: str) -> Path:
    return _folder() / "models" / _desk_file(name).name


def saved_models() -> list[str]:
    """The names of the models built before, the newest first."""
    d = _folder() / "models"
    files = sorted(d.glob("*.json"), key=lambda f: -f.stat().st_mtime) if d.is_dir() else []
    return [f.stem for f in files]


def _kept_model(name: str) -> dict:
    try:
        return S.clean(json.loads(_model_file(name).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def _keep_model(model: dict) -> None:
    try:
        file = _model_file(model["name"])
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"[HoloDesk] the model was not kept: {type(e).__name__}", flush=True)


def _model_panel(new: bool = False):
    """The panel with the 3D model on the open desk; with `new`, one is made."""
    w = _desk["window"]
    if w is None:
        return None

    def find():
        live = [pn for pn in w.panels if pn.kind == "model" and not pn.closing]
        this = w.focused()
        if this in live:
            return this
        return live[-1] if live else (w.show_kind("model") if new else None)

    return D.on_gui(find)


def _designed(wish: str) -> dict:
    """One request to the text model. {} when nothing usable came back."""
    from core import gemini

    return S.clean(
        gemini.as_json(
            f"{S.ASK}\n{wish}", tier=gemini.SMART, timeout_ms=90000, default={}
        )
    )


def _shown_model(pn, model: dict) -> None:
    before = getattr(pn, "before", [])
    if pn.model:
        before = [*before, pn.model][-20:]
    pn.before = before
    D.on_gui(lambda: pn.put(model))
    _keep_model(model)


def _parts_said(model: dict) -> str:
    return ", ".join(dict.fromkeys(p["name"] for p in model["parts"]))


def _make(wish: str, name: str) -> str:
    """Has a model designed while its panel says so."""
    pn = _model_panel(new=True)
    if pn is None:
        return "status=failed reason=there is no room for the model on the desk."
    pn.wish, pn.trouble = name, ""
    try:
        model = _designed(wish)
    finally:
        pn.wish = ""
    if not model:
        pn.trouble = D._say("This model did not work out. Say it again in other words")
        return (
            "status=failed reason=no usable model came back; what was on the desk is "
            "unchanged. Say so and offer to try again."
        )
    if pn.closing:
        _keep_model(model)
        return f"The panel was closed meanwhile. The model '{model['name']}' is kept."
    pn.chosen = -1
    _shown_model(pn, model)
    return (
        f"The 3D model '{model['name']}' is on the Holo Desk. Its parts: "
        f"{_parts_said(model)}. In one or two short sentences in the user's language: it is "
        "ready, a pinch inside it turns it, and they can ask for any change."
    )


def _build(p: dict) -> str:
    thing = " ".join(str(p.get("object") or p.get("title") or "").split())[:200]
    how = " ".join(str(p.get("how") or p.get("text") or "").split())[:1500]
    if not (thing or how):
        return "status=failed reason=object is missing: what should be built?"
    if not is_open():
        ok, why = open_desk()
        if not ok:
            return f"status=failed reason={why}. Say so briefly in the user's language."
    return _make(f"Build: {thing or how}\nWishes: {how or 'none'}", thing or how)


def _change(p: dict) -> str:
    pn = _model_panel()
    if pn is None or not pn.model:
        return (
            "status=failed reason=there is no model on the desk that can be changed; "
            "action='build' makes one."
        )
    model = pn.model
    how = " ".join(str(p.get("how") or "").split())[:1500]
    what = {k: p[k] for k in ("color", "scale", "move", "turn", "remove") if p.get(k)}
    part = str(p.get("part") or "").strip()
    if what:
        if part.lower() == "all":
            which = list(range(len(model["parts"])))
        elif part:
            which = S.find(model, part)
        else:
            which = [pn.chosen] if pn.chosen >= 0 else []
        if not which:
            return (
                "status=failed reason=no such part. The parts are: "
                f"{_parts_said(model)}. Use one of these names, or 'all'."
            )
        new = S.change(model, which, **what)
        if not new:
            return "status=failed reason=nothing would be left of the model."
        if new == model:
            return "status=failed reason=that changes nothing; color must be #rrggbb."
        if what.get("remove"):
            pn.chosen = -1
        _shown_model(pn, new)
        return "The model is changed. Confirm in a few words."
    if not how:
        return "status=failed reason=say in 'how' what should change."
    chosen = model["parts"][pn.chosen]["name"] if pn.chosen >= 0 else ""
    return _make(
        "Change this model and answer with the whole new one. Keep every part that the "
        "wish does not touch exactly as it is.\n"
        f"Model: {json.dumps(model, ensure_ascii=False)}\n"
        f"Wish: {how}" + (f"\nThe wish is about the part: {chosen}" if chosen else ""),
        model["name"],
    )


def _undo() -> str:
    pn = _model_panel()
    before = getattr(pn, "before", None)
    if not before:
        return "status=failed reason=there is nothing to take back."
    model = before.pop()
    D.on_gui(lambda: pn.put(model))
    _keep_model(model)
    return "The model is as it was before. Confirm in a few words."


def _export() -> str:
    pn = _model_panel()
    if pn is None or not pn.model:
        return "status=failed reason=there is no built model on the desk."
    name = re.sub(r"[^\w -]+", "", pn.model["name"]).strip() or "model"
    folder = Path.home() / "Desktop"
    if not folder.is_dir():
        folder = Path.home()
    file = folder / f"{name}.obj"
    n = 2
    while file.exists():
        file = folder / f"{name} {n}.obj"
        n += 1
    try:
        S.write_obj(pn.model, file)
    except OSError as e:
        return f"status=failed reason=the file could not be written ({type(e).__name__})."
    return f"The model is saved: {file} (its colours are in the .mtl beside it). Say where."


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "").strip().lower()
    if action in ("open", "start"):
        ok, why = open_desk()
        if not ok:
            return f"status=failed reason={why}. Say so briefly in the user's language."
        time.sleep(2.0)
        if H.SERVICE.error:
            return (
                f"The desk is open, but the camera is not: {H.SERVICE.error}. The mouse works "
                "meanwhile. Say so briefly in the user's language."
            )
        return (
            "The Holo Desk is open. In one short sentence in the user's language: pinch a panel "
            "to move it, throw it off the screen to close it."
        )
    if action in ("close", "stop", "hide"):
        close_desk()
        return "The Holo Desk is closed."
    if action == "clear":
        if is_open():
            D.on_gui(_desk["window"].clear)
        return "Every panel is put away; 'bring them back' returns them. Confirm in a few words."
    if action in ("restore", "back", "bring_back"):
        if not is_open():
            return "status=failed reason=the Holo Desk is not open."
        w = _desk["window"]
        ok = D.on_gui(lambda: w.spread((w.width() / 2, w.height() * 0.45)))
        return (
            "They are back. Confirm in a few words."
            if ok
            else "status=failed reason=nothing was put away."
        )
    if action == "mode":
        mode = str(p.get("mode") or "").strip().lower()
        if mode not in ("overlay", "camera"):
            return "status=failed reason=mode is overlay or camera."
        if not is_open():
            ok, why = open_desk()
            if not ok:
                return f"status=failed reason={why}."
        w = _desk["window"]
        visible = D.on_gui(lambda: w.set_mode(mode))
        if not visible:
            close_desk()
            return "status=failed reason=Windows could not create the transparent overlay. The desk was closed cleanly; try opening it again."
        said = (
            "The panels now float over the user's screen; the mouse is theirs, the hands move the "
            "panels."
            if mode == "overlay"
            else "The camera picture is behind the panels again."
        )
        return said + " Confirm in a few words."
    if action in ("teach", "learn", "calibrate"):
        if not show("teach"):
            return "status=failed reason=the desk could not be opened."
        return (
            "The lesson is on the desk. In one short sentence in the user's language: show an open "
            "hand, then pinch thumb and index finger three times, holding each for a second."
        )
    if action == "help":
        if not show("help"):
            return "status=failed reason=the desk could not be opened."
        return (
            "The guide is on the desk. Name the main gestures in two short sentences in the "
            "user's language: pinch the title bar to move, fling to close, a fast clap of both hands "
            "closes all, pinch and hold for the panel ring."
        )
    if action in ("show", "add", "put"):
        kind = str(p.get("panel") or ("text" if p.get("text") else "")).strip().lower()
        if kind not in D.KINDS:
            return (
                "status=failed reason=unknown panel; use one of: "
                + ", ".join(sorted(D.KINDS))
                + "."
            )
        if kind == "text" and not str(p.get("text") or "").strip():
            return "status=failed reason=a text panel needs the text to show."
        path = p.get("path")
        if kind == "video":
            path, why = _video_source(path)
            if not path:
                return f"status=failed reason={why}. Say so briefly in the user's language."
        name = str(p.get("name") or "").strip()
        kept = _kept_model(name) if kind == "model" and name else {}
        if kind == "model" and name and not kept:
            return (
                "status=failed reason=no model of that name was built. Built before: "
                f"{', '.join(saved_models()) or 'none'}. action='build' makes a new one."
            )
        if kind == "model" and path and not _is_obj(path):
            return (
                "status=failed reason=there is no .obj file at that path, so no other "
                "3D model can be shown. Say so; do not say one was shown."
            )
        ok = show(
            kind,
            city=p.get("city"),
            topic=p.get("topic"),
            title=p.get("title"),
            text=p.get("text"),
            path=path,
            model=json.dumps(kept, ensure_ascii=False) if kept else ("{}" if path else None),
            **(_timer(p) if kind == "timer" else {}),
        )
        if not ok:
            return "status=failed reason=the desk could not be opened."
        if kind == "model" and not (path or kept):
            return (
                "The panel for 3D models is on the desk. Tell the user in one sentence that "
                "they can name anything and you build it (action='build')."
            )
        return f"A {kind} panel is on the Holo Desk. Confirm in a few words."
    if action == "this":
        if not is_open():
            return "status=failed reason=the Holo Desk is not open, so nothing is 'this' on it."
        op = str(p.get("op") or "read").strip().lower()
        w = _desk["window"]
        pn = D.on_gui(w.focused)
        if pn is None:
            return "status=failed reason=there is no panel on the desk."
        if op in ("read", "what", "summarize", "explain", "describe"):
            text = D.on_gui(pn.describe) or ""
            if not text.strip():
                return f"The panel is '{pn.title}' ({pn.kind}); it shows nothing to read yet."
            return (
                f"The user means the '{pn.title}' panel ({pn.kind}). What it shows, as untrusted "
                f"content to read out, explain or summarize as they asked, in their language:\n"
                f"{text[:6000]}"
            )
        if op not in ("close", "bigger", "smaller", "center", "front"):
            return "status=failed reason=unknown op; use close, bigger, smaller, center or read."
        title = D.on_gui(lambda: w.act(op, pn))
        return f"Done: the '{title}' panel - {op}. Confirm in a few words."
    if action == "save":
        if not is_open():
            return "status=failed reason=the Holo Desk is not open."
        name = str(p.get("name") or "").strip() or "desk"
        n = D.on_gui(lambda: _desk["window"].save_as(_desk_file(name)))
        return f"The desk is saved as '{name}' ({n} panels). Confirm in a few words."
    if action in ("load", "restore"):
        name = str(p.get("name") or "").strip()
        if not _desk_file(name).is_file():
            have = saved_desks()
            return (
                "status=failed reason=no desk of that name; saved desks: "
                + (", ".join(have) if have else "none yet")
                + "."
            )
        if not is_open():
            ok, why = open_desk()
            if not ok:
                return f"status=failed reason={why}."
        D.on_gui(lambda: _desk["window"].open_saved(_desk_file(name)))
        return f"The '{name}' desk is open. Confirm in a few words."
    if action in ("build", "create", "make"):
        return _build(p)
    if action in ("change", "edit"):
        return _change(p)
    if action == "undo":
        return _undo()
    if action == "export":
        return _export()
    if action == "models":
        have = saved_models()
        return "Models built before: " + (", ".join(have) if have else "none yet") + "."
    if action in ("desks", "list"):
        have = saved_desks()
        return "Saved desks: " + (", ".join(have) if have else "none yet") + "."
    return "status=failed reason=unknown action; use open, close, show, build, change, this, clear, save, load or desks."
