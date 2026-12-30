"""Measure how long the screen agent takes, and how often it asks the model.

    python tools/benchmarks/screen_agent.py [rounds] [task ...]

Opens a window of its own and lets the real agent work in it: real screenshots,
real control lists, the real mouse and keyboard. Only the model is replaced, by
one that always picks the right step and takes as long as Gemini did in
live_latency.py. So the number of requests is the best case: a real model makes
mistakes and needs more, and thinks longer at the first step. "own" is the time
without the model. Nothing is sent anywhere, and the profile is a temporary one.

BENCH_MOVING=1 leaves a small window beside it in which something always moves,
like a video or a chat. BENCH_JSON=file keeps every run. BENCH_PICTURE_S=4.2 lets
the stand-in take that long for a picture. The two "board" tasks play the same
moves against an opponent who needs 1.2 seconds: click by click, and whole moves.

It moves the mouse. Before each task it waits until nobody has used the mouse
or keyboard for a few seconds, and it gives up when another window comes in
front. Windows only.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IDLE_S = 10.0
# Medians from docs/modernization/PERFORMANCE_REPORT.md, in seconds.
PICTURE_S, TEXT_S = float(os.environ.get("BENCH_PICTURE_S", 1.08)), 0.65
MOVING = os.environ.get("BENCH_MOVING") == "1"
TITLE = "JARVIS benchmark"
ROWS = [f"Row {n}" for n in range(1, 61)]


# ── the window ───────────────────────────────────────────────────────────────


def window(state_file: str, board: bool = False) -> None:
    from PyQt6.QtCore import QPoint, Qt, QTimer
    from PyQt6.QtGui import QColor, QPainter
    from PyQt6.QtWidgets import (
        QApplication,
        QCheckBox,
        QFormLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QPushButton,
        QSlider,
        QVBoxLayout,
        QWidget,
    )

    app = QApplication([])
    state: dict = {}

    def note(**values) -> None:
        state.update(values)
        part = Path(state_file + ".part")
        part.write_text(json.dumps(state), encoding="utf-8")
        os.replace(part, state_file)

    class Drawing(QWidget):
        """A button that is only a picture: the system has no name for it."""

        def paintEvent(self, _event) -> None:
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor("#f4f4f4"))
            painter.setBrush(QColor("#c62828"))
            painter.drawEllipse(self.rect().center(), 22, 22)

        def mousePressEvent(self, event) -> None:
            away = event.position().toPoint() - self.rect().center()
            if away.manhattanLength() <= 30:
                note(circle=True)

    class Game(QWidget):
        """Eight by eight. A click takes a piece, the next one puts it down; the
        other side answers after a moment."""

        def __init__(self) -> None:
            super().__init__()
            self.white = {(x, 7) for x in range(1, 9)}
            self.black = {(x, 2) for x in range(1, 9)}
            self.held, self.moves, self.mine = None, [], True

        def cell(self) -> float:
            return min(self.width(), self.height()) / 8

        def paintEvent(self, _event) -> None:
            painter, size = QPainter(self), self.cell()
            for x in range(1, 9):
                for y in range(1, 9):
                    dark = "#739552" if (x + y) % 2 else "#ebecd0"
                    color = "#f5f682" if (x, y) == self.held else dark
                    left, top = int((x - 1) * size), int((y - 1) * size)
                    painter.fillRect(left, top, int(size), int(size), QColor(color))
                    for side, ink in ((self.white, "white"), (self.black, "black")):
                        if (x, y) in side:
                            painter.setBrush(QColor(ink))
                            r = int(size * 0.3)
                            middle = QPoint(left + int(size / 2), top + int(size / 2))
                            painter.drawEllipse(middle, r, r)

        def mousePressEvent(self, event) -> None:
            at = event.position()
            cell = (int(at.x() / self.cell()) + 1, int(at.y() / self.cell()) + 1)
            if self.mine and cell in self.white:
                self.held = cell
            elif self.mine and self.held and self.held[0] == cell[0]:
                self.white.remove(self.held)
                self.white.add(cell)
                self.moves.append([*self.held, *cell])
                self.held, self.mine = None, False
                note(moves=self.moves)
                QTimer.singleShot(1200, self.answer)
            self.update()

        def answer(self) -> None:
            piece = next(one for one in sorted(self.black) if one[1] == 2)
            self.black.remove(piece)
            self.black.add((piece[0], 3))
            self.mine = True
            note(answers=len(self.moves))
            self.update()

    class Ticker(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.at = 0
            self.clock = QTimer(self, interval=100)
            self.clock.timeout.connect(self.move_on)
            self.clock.start()

        def move_on(self) -> None:
            self.at = (self.at + 1) % 5
            self.update()

        def paintEvent(self, _event) -> None:
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor("white"))
            painter.fillRect(self.at * 64, 0, 64, 240, QColor("#1565c0"))

    if board:
        game = Game()
        game.setWindowTitle(TITLE)
        game.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        game.setGeometry(500, 90, 640, 640)
        game.show()
        game.raise_()
        game.activateWindow()

        def begin() -> None:
            corner, scale = game.mapToGlobal(QPoint(0, 0)), game.devicePixelRatioF()
            left, top = corner.x() * scale, corner.y() * scale
            side = game.cell() * 8 * scale
            note(shown=True, board=[left, top, left + side, top + side])

        QTimer.singleShot(400, begin)
        app.exec()
        return
    main = QWidget(windowTitle=TITLE)
    main.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    column = QVBoxLayout(main)
    form = QFormLayout()
    for name in ("Name", "Email", "City"):
        field = QLineEdit()
        field.setAccessibleName(name)
        field.textChanged.connect(lambda text, name=name: note(**{name: text}))
        form.addRow(name, field)
    column.addLayout(form)
    agree = QCheckBox("Subscribe")
    agree.toggled.connect(lambda on: note(Subscribe=on))
    column.addWidget(agree)
    volume = QSlider(Qt.Orientation.Horizontal)
    volume.setAccessibleName("Volume")
    volume.setRange(0, 100)
    volume.valueChanged.connect(lambda value: note(Volume=value))
    column.addWidget(volume)
    rows = QListWidget()
    rows.setAccessibleName("Rows")
    rows.addItems(ROWS)
    rows.itemClicked.connect(lambda item: note(row=item.text()))
    column.addWidget(rows)
    drawing = Drawing()
    drawing.setFixedHeight(70)
    column.addWidget(drawing)
    message = QLabel("Ready")
    column.addWidget(message)

    def save() -> None:
        message.setText("All changes saved")
        note(saved=True)

    def load() -> None:
        message.setText("Loading, please wait")
        note(started=time.time())

        def finish() -> None:
            message.setText("Report is ready")
            opener.setEnabled(True)
            note(ready=time.time())

        QTimer.singleShot(3000, finish)

    for text, act in (("Save", save), ("Load report", load)):
        button = QPushButton(text)
        button.clicked.connect(act)
        column.addWidget(button)
    opener = QPushButton("Open report")
    opener.setEnabled(False)
    opener.clicked.connect(lambda: note(opened=True))
    column.addWidget(opener)
    if MOVING:
        beside = Ticker()
        beside.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        beside.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        beside.setGeometry(40, 120, 320, 240)
        beside.show()
        main.setGeometry(420, 80, 560, 640)
        main.show()
    else:
        main.showMaximized()  # nothing else on the screen can move
    main.raise_()
    main.activateWindow()

    def ready() -> None:
        middle = drawing.mapToGlobal(drawing.rect().center())
        scale = main.devicePixelRatioF()
        note(shown=True, circle_at=[middle.x() * scale, middle.y() * scale])

    QTimer.singleShot(400, ready)
    app.exec()


# ── the tasks: what a model that never errs would answer ─────────────────────


def click(label: str, role: str = "") -> dict:
    return {"action": "click", "label": label, "role": role}


def fill(label: str, text: str) -> dict:
    return {"action": "type", "label": label, "text": text, "role": "field"}


def when(label: str, step: dict) -> dict:
    """Wait, a second at a time, until the named control can be used."""
    return {**step, "until": label}


MOVES = [[5, 7, 5, 5], [4, 7, 4, 5], [7, 7, 7, 6]]


def played(state: dict) -> bool:
    return state.get("moves") == MOVES


TASKS = {
    "board click by click": (
        "Play three moves",
        [
            step
            for x, y, to_x, to_y in MOVES
            for step in (
                {"action": "click", "cell": (x, y)},
                {"action": "click", "cell": (to_x, to_y)},
                {"action": "wait", "seconds": 1},
            )
        ][:-1],
        played,
    ),
    "board whole moves": (
        "Play three moves",
        [
            {"action": "cells", "cells": [[x, y], [to_x, to_y]], "answer_s": 20}
            for x, y, to_x, to_y in MOVES
        ],
        played,
    ),
    "press a button": (
        "Press Save",
        [click("Save")],
        lambda s: s.get("saved"),
    ),
    "one field and save": (
        "Write Anna in the Name field and save",
        [fill("Name", "Anna"), click("Save")],
        lambda s: s.get("Name") == "Anna" and s.get("saved"),
    ),
    "a form of five parts": (
        "Fill in Anna, anna at example, Tashkent, subscribe, and save",
        [
            fill("Name", "Anna"),
            fill("Email", "anna at example"),
            fill("City", "Tashkent"),
            click("Subscribe"),
            click("Save"),
        ],
        lambda s: (
            s.get("Name") == "Anna"
            and s.get("Email") == "anna at example"
            and s.get("City") == "Tashkent"
            and s.get("Subscribe")
            and s.get("saved")
        ),
    ),
    "wait for loading": (
        "Load the report and open it when it is ready",
        [click("Load report"), when("Open report", click("Open report"))],
        lambda s: s.get("opened"),
    ),
    "scroll and choose": (
        "Choose the last row in the list",
        [{"action": "scroll", "label": "Row ", "until": "Row 60"}, click("Row 60")],
        lambda s: s.get("row") == "Row 60",
    ),
    "set a slider": (
        "Set Volume to 70",
        [{"action": "set_value", "label": "Volume", "value": 70}],
        lambda s: s.get("Volume") == 70,
    ),
    "press a drawn button": (
        "Press the red circle",
        [{"action": "click", "picture": True}],
        lambda s: s.get("circle"),
    ),
}


class Script:
    """Stands in for the model and counts what it is asked."""

    def __init__(self, loop, steps: list, state, pid: int) -> None:
        self.loop, self.steps, self.state, self.pid = loop, list(steps), state, pid
        self.asked: dict[str, int] = {}
        self.sent = 0  # characters of text
        self.pictures = 0
        self.thought = 0.0
        self.met = False
        self.frame = None

    def ask(self, system: str, prompt: str, pictures: list, think=False) -> str:
        loop = self.loop
        kind = {
            loop.GATE_SYSTEM: "secret?",
            loop.LOCATE_SYSTEM: "aim",
            loop.PERMIT_SYSTEM: "permit",
            loop.DESCRIBE_SYSTEM: "describe",
            loop.JUDGE_SYSTEM: "judge",
        }.get(system, "decide")
        self.asked[kind] = self.asked.get(kind, 0) + 1
        self.sent += len(system) + len(prompt)
        self.pictures += len(pictures)
        pause = PICTURE_S if pictures else TEXT_S
        self.thought += pause
        time.sleep(pause)
        return json.dumps(getattr(self, "_" + kind.strip("?"))())

    def _secret(self) -> dict:
        return {"needs_user": False}

    def _aim(self) -> dict:
        box = {"left": 460, "top": 460, "right": 540, "bottom": 540}
        return {"is_target": True, "found": True, "box": box, "pressing_it": "none"}

    def _permit(self) -> dict:
        return {"kind": "none", "allowed": True}

    def _describe(self) -> dict:
        return {"program": TITLE, "kind": "a form"}

    def _judge(self) -> dict:
        return {"done": self.met, "missing": "" if self.met else "the task is not done"}

    def _decide(self) -> dict:
        said = {"last_step": {"ok": True}, "status": "IN_PROGRESS", "risk": "safe"}
        if front_pid() != self.pid:
            return {**said, "action": "none", "status": "FAILED", "reason": in_front()}
        if not self.steps:
            return {**said, "action": "none", "status": "DONE", "evidence": "the window"}
        step = self.steps[0]
        until = step.get("until")
        if until and self._control(until) is None:
            if step["action"] == "scroll":
                target = self._target(step["label"])
                return {**said, "action": "scroll", "amount": 5, "target": target}
            return {**said, "action": "wait", "seconds": 1}
        self.steps.pop(0)
        if step["action"] == "scroll":  # already in view
            return self._decide()
        said["action"] = step["action"]
        if "cell" in step or "cells" in step:
            from core import screenview

            screen = screenview.monitor_rect(screenview.look())
            edges = [
                (value - screen["left" if i % 2 == 0 else "top"])
                / screen["width" if i % 2 == 0 else "height"]
                * 1000
                for i, value in enumerate(self.state()["board"])
            ]
            sides = dict(zip(("left", "top", "right", "bottom"), edges))
            board = self.loop.Board("board", *edges, 8, 8)
            if "cell" in step:
                middle = board.middle(step["cell"])
                said["target"] = {"what": middle.what, "x": middle.x, "y": middle.y}
            said["board"] = {**sides, "columns": 8, "rows": 8}
            said.update({k: step[k] for k in ("cells", "answer_s") if k in step})
        elif step["action"] == "wait":
            said["seconds"] = step["seconds"]
        elif step.get("picture"):
            x, y = self.state()["circle_at"]
            from core import screenview

            screen = screenview.monitor_rect(screenview.look())
            said["target"] = {
                "what": "the red circle",
                "x": (x - screen["left"]) / screen["width"] * 1000,
                "y": (y - screen["top"]) / screen["height"] * 1000,
            }
        else:
            said["target"] = self._target(step["label"], step.get("role", ""))
        said.update({k: step[k] for k in ("text", "value") if k in step})
        if self._fills_in(step):
            along = []
            while self.steps and self._fills_in(self.steps[0]):
                more = self.steps.pop(0)
                target = self._target(more["label"], more.get("role", ""))
                along.append(
                    {k: more[k] for k in ("action", "text", "value") if k in more}
                    | {"target": target}
                )
            said["then"] = along
        said["finishes"] = not self.steps
        return said

    def _fills_in(self, step: dict) -> bool:
        """May it be sent along with others? As the agent's instructions say."""
        if step["action"] in ("type", "set_value"):
            return True
        found = self._control(step.get("label", ""))
        return found is not None and found.role in ("checkbox", "radio")

    def _control(self, label: str, role: str = ""):
        """The control of that name which can be used now."""
        named = [
            el
            for el in self.loop._LAST_CONTROLS
            if el.label.strip() == label and el.enabled
        ]
        fields = [el for el in named if el.role in ("textbox", "edit", "field")]
        return next(iter((fields if role else []) or named), None)

    def _target(self, label: str, role: str = "") -> dict:
        found = self._control(label, role)
        if found is None:  # a part of a list: the row in its middle
            rows = [el for el in self.loop._LAST_CONTROLS if el.label.startswith(label)]
            found = rows[len(rows) // 2] if rows else None
        if found is None:
            return {"what": label, "id": -1}
        # The number the agent shows the model: the place in the list, from 1.
        return {"what": label, "id": self.loop._LAST_CONTROLS.index(found) + 1}


# ── running them ─────────────────────────────────────────────────────────────


def front_pid() -> int:
    user32 = ctypes.windll.user32
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def in_front() -> str:
    """The program that is in the way, for the terminal."""
    import psutil

    try:
        return f"another program is in front: {psutil.Process(front_pid()).name()}"
    except psutil.Error:
        return "another program is in front"


def wait_until_idle(limit: float = 1200) -> None:
    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]

    last = LastInput(ctypes.sizeof(LastInput))
    started = time.monotonic()
    while time.monotonic() - started < limit:
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        if ((now - last.time) & 0xFFFFFFFF) / 1000 >= IDLE_S:
            return
        time.sleep(0.25)
    raise SystemExit("The computer is in use; nothing was measured.")


def measure(name: str, folder: Path) -> dict:
    from core import screenact, screenview
    from core.tool_gateway import Caller, Tool, ToolGateway, lease
    from core.tool_policy import ALLOW, Decision
    from plugins import _screen_loop as loop

    goal, steps, met = TASKS[name]
    state_file = folder / f"{time.monotonic_ns()}.json"

    def state() -> dict:
        try:
            return json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    wait_until_idle()
    # pythonw, not python: a child running the agent's own interpreter counts
    # as a window of JARVIS, which the agent refuses to touch.
    python = Path(sys.executable).with_name("pythonw.exe")
    kind = "--board" if name.startswith("board") else "--window"
    process = subprocess.Popen([python, __file__, kind, str(state_file)])
    try:
        deadline = time.monotonic() + 15
        while not state().get("shown"):
            if time.monotonic() > deadline:
                raise SystemExit("The test window did not open.")
            time.sleep(0.05)
        handle = ctypes.windll.user32.FindWindowW(None, TITLE)
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        script = Script(loop, steps, state, pid.value)
        real_judge = script._judge

        def judge() -> dict:
            script.met = bool(met(state()))
            return real_judge()

        script._judge = judge

        def work(_args: dict):
            task = lease()
            try:
                for _ in range(10):
                    if front_pid() == pid.value:
                        break
                    with task.step("focus"):
                        screenact.focus_window(pid.value, title=TITLE)
                    time.sleep(0.3)
                hooks = loop.Hooks(ask=script.ask, step=task.step)
                started = time.perf_counter()
                result = loop.run(goal, hooks, os_name="windows")
                return result, time.perf_counter() - started
            finally:
                task.end()

        tools = {"screen_agent": Tool("screen_agent", work)}
        gateway = ToolGateway(tools.get, lambda *_: Decision(ALLOW))
        screenview.forget_slow_windows()
        result, seconds = gateway.call("screen_agent", {}, Caller("window"))
        return {
            "task": name,
            "ok": result.status == "DONE" and bool(met(state())),
            "status": result.status,
            "message": result.message,
            "history": result.history,
            "seconds": round(seconds, 2),
            "own": round(seconds - script.thought, 2),
            "requests": result.requests,
            "asked": script.asked,
            "pictures": script.pictures,
            "characters": script.sent,
            "timing": result.timing,
            "listed": [(el.role, el.label, el.rect) for el in loop._LAST_CONTROLS],
            "state": state(),
        }
    finally:
        # The launcher of a virtual environment starts the real one below it.
        import psutil

        for child in psutil.Process(process.pid).children(recursive=True):
            child.kill()
        process.kill()


def main() -> None:
    words = sys.argv[1:]
    rounds = int(words.pop(0)) if words and words[0].isdigit() else 3
    unknown = [word for word in words if word not in TASKS]
    if unknown:
        raise SystemExit(f"Unknown task: {unknown[0]}. Known: {', '.join(TASKS)}")
    folder = Path(tempfile.mkdtemp(prefix="jarvis-bench-"))
    os.environ["JARVIS_PROFILE_DIR"] = os.environ["JARVIS_DATA_DIR"] = str(folder)
    sys.path.insert(0, str(ROOT))
    results = []
    try:
        from core import screenview

        from memory import config_manager

        if folder.resolve() not in Path(config_manager.CONFIG_DIR).resolve().parents:
            raise SystemExit("The profile is not the temporary one; stopped.")
        config_manager.save_computer_control("on")
        screenview.ensure_per_monitor_dpi()
        for name in words or TASKS:
            runs = []
            for _ in range(rounds):
                runs.append(measure(name, folder))
                results.append(runs[-1])
            good = [run for run in runs if run["ok"]]
            line = f"{name:22} right {len(good)} of {rounds}"
            if good:
                middle = statistics.median(run["seconds"] for run in good)
                phases: dict[str, float] = {}
                for run in good:
                    for phase, took in run["timing"].items():
                        phases[phase] = phases.get(phase, 0) + took / len(good)
                own = statistics.median(run["own"] for run in good)
                line += f" | {middle:5.1f} s, own {own:4.1f} s"
                line += f" | {good[0]['requests']} requests"
                line += f" {good[0]['asked']} | " + ", ".join(
                    f"{phase} {took:.1f}" for phase, took in phases.items()
                )
            else:
                line += f" | {runs[0]['status']}: {runs[0]['message'][:160]}"
            print(line, flush=True)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        if out := os.environ.get("BENCH_JSON"):
            Path(out).write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("This benchmark runs on Windows only.")
    if sys.argv[1:2] in (["--window"], ["--board"]):
        window(sys.argv[2], board=sys.argv[1] == "--board")
    else:
        main()
