"""JARVIS's built-in double-clap listener.

This module runs as a background mode of the main JARVIS executable. It owns
the microphone only while the main assistant is closed, exposes a per-user
local IPC endpoint, and opens JARVIS after a clap pattern: the new window where
it is built, otherwise the previous one.

Audio is analysed in memory in short blocks. It is never recorded, stored, or
uploaded. The listener is managed from JARVIS Settings, the CLI, or its tray.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from core.runtime_paths import PATHS
from core.system import window_program
from core.system.process import HIDDEN

FROZEN = bool(getattr(sys, "frozen", False))
ROOT = PATHS.app_root
RESOURCE_ROOT = PATHS.resource_root
sys.path.insert(0, str(ROOT))

LOG_DIR = PATHS.logs_dir
LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOG = LOG_DIR / "clap_listener.log"
_REARM_S = 3.0
_APP_ID = "JARVIS_ClapListener"


def log(msg: str) -> None:
    from core.security_logging import redact_sensitive_text

    safe_msg = redact_sensitive_text(msg)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {safe_msg}"
    try:
        with open(_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:
            pass


def _open_jarvis_log(source: str):
    """Open the child-process log and write a launch separator."""
    path = LOG_DIR / "jarvis.log"
    out = open(path, "a", encoding="utf-8")
    try:
        out.write(f"\n===== {source} at {time.ctime()} =====\n")
        out.flush()
    except Exception:
        out.close()
        raise
    return out


# ── platform ──────────────────────────────────────────────────────────────────
def python_exe() -> str:
    """Return the executable used to launch the normal JARVIS GUI."""
    if FROZEN:
        return str(Path(sys.executable).resolve())
    executable = Path(sys.executable)
    if sys.platform == "win32":
        windowless = executable.with_name("pythonw.exe")
        if windowless.exists():
            return str(windowless)
    return str(executable)


def start_command() -> list[str]:
    if program := window_program.find(ROOT):
        return [str(program)]
    return [python_exe()] if FROZEN else [python_exe(), str(ROOT / "main.py")]


def _is_listener(process) -> bool:
    """On Windows the Python of a virtual environment is two processes with the
    same command, so leaving out our own number is not enough."""
    try:
        return "--clap-listener" in process.cmdline()
    except Exception:
        return False


def jarvis_running(exclude=()) -> bool:
    """Is the main JARVIS GUI from THIS folder running?

    The listener's own PID must always be excluded: it is now started through
    the same main.py/JARVIS.exe entrypoint as the GUI.
    """
    import psutil

    if window_program.is_running(ROOT):
        return True
    exclude = set(exclude)
    exclude.add(os.getpid())
    main = os.path.normcase(str(ROOT / "main.py"))
    frozen_executable = os.path.normcase(str(Path(sys.executable).resolve()))
    frozen_name = Path(frozen_executable).name.lower()
    root = os.path.normcase(str(ROOT))
    # Names first: asking every process for its command line and folder took
    # 1.6 s on Windows; only the Python processes are asked.
    for p in psutil.process_iter(["name"]):
        try:
            if p.pid in exclude:
                continue
            name = (p.info.get("name") or "").lower()
            if FROZEN and name == frozen_name:
                try:
                    if os.path.normcase(
                        p.exe()
                    ) == frozen_executable and not _is_listener(p):
                        return True
                except Exception:
                    pass
                continue
            if not name.startswith("python") or _is_listener(p):
                continue
            cmd = [os.path.normcase(str(c)) for c in p.cmdline()]
            if main in cmd:
                return True
            if (
                "jarvis_core" in cmd or any(c.endswith("main.py") for c in cmd)
            ) and os.path.normcase(p.cwd()) == root:
                return True
        except Exception:
            continue
    return False


class Autostart:
    """Manage per-user startup registration for JARVIS's built-in listener."""

    _run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    _plist = Path.home() / "Library" / "LaunchAgents" / "com.jarvis.claplistener.plist"
    _legacy_plist = (
        Path.home() / "Library" / "LaunchAgents" / "com.jarvis.claplauncher.plist"
    )
    _desktop = Path.home() / ".config" / "autostart" / "jarvis-clap-listener.desktop"
    _legacy_desktop = (
        Path.home() / ".config" / "autostart" / "jarvis-clap-launcher.desktop"
    )
    _legacy_app_id = "JARVIS_ClapLauncher"

    @classmethod
    def command(cls) -> list[str]:
        if FROZEN:
            return [str(Path(sys.executable).resolve()), "--clap-listener"]
        return [python_exe(), str(ROOT / "main.py"), "--clap-listener"]

    @classmethod
    def _windows_values(cls) -> set[str]:
        import winreg

        values = set()
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, cls._run_key, 0, winreg.KEY_READ
            ) as key:
                for name in (_APP_ID, cls._legacy_app_id):
                    try:
                        winreg.QueryValueEx(key, name)
                        values.add(name)
                    except OSError:
                        pass
        except OSError:
            pass
        return values

    @classmethod
    def enabled(cls) -> bool:
        if sys.platform == "win32":
            return bool(cls._windows_values())
        if sys.platform == "darwin":
            return cls._plist.exists() or cls._legacy_plist.exists()
        return cls._desktop.exists() or cls._legacy_desktop.exists()

    @classmethod
    def migrate_legacy(cls) -> bool:
        """Replace any previous companion startup entry with JARVIS CLI."""
        if sys.platform == "win32":
            legacy = cls._legacy_app_id in cls._windows_values()
        elif sys.platform == "darwin":
            legacy = cls._legacy_plist.exists()
        else:
            legacy = cls._legacy_desktop.exists()
        if not legacy:
            return False
        cls.set(True)
        return True

    @classmethod
    def set(cls, on: bool) -> None:
        command = cls.command()
        if sys.platform == "win32":
            import winreg

            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                cls._run_key,
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                if on:
                    winreg.SetValueEx(
                        key,
                        _APP_ID,
                        0,
                        winreg.REG_SZ,
                        subprocess.list2cmdline(command),
                    )
                for name in (_APP_ID, cls._legacy_app_id):
                    if not on or name == cls._legacy_app_id:
                        try:
                            winreg.DeleteValue(key, name)
                        except OSError:
                            pass
            return

        if sys.platform == "darwin":
            if on:
                from xml.sax.saxutils import escape

                cls._plist.parent.mkdir(parents=True, exist_ok=True)
                args = "".join(
                    f"    <string>{escape(str(part))}</string>\n" for part in command
                )
                cls._plist.write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0"><dict>\n'
                    "  <key>Label</key><string>com.jarvis.claplistener</string>\n"
                    "  <key>ProgramArguments</key><array>\n"
                    f"{args}"
                    "  </array>\n"
                    f"  <key>WorkingDirectory</key><string>{escape(str(ROOT))}</string>\n"
                    "  <key>RunAtLoad</key><true/>\n"
                    "</dict></plist>\n",
                    encoding="utf-8",
                )
            else:
                cls._plist.unlink(missing_ok=True)
            cls._legacy_plist.unlink(missing_ok=True)
            return

        if on:
            cls._desktop.parent.mkdir(parents=True, exist_ok=True)
            executable = " ".join(_desktop_entry_quote(part) for part in command)
            cls._desktop.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=JARVIS Double-clap Listener\n"
                f"Exec={executable}\n"
                f"Path={ROOT}\n"
                "X-GNOME-Autostart-enabled=true\n"
                "Terminal=false\n",
                encoding="utf-8",
            )
        else:
            cls._desktop.unlink(missing_ok=True)
        cls._legacy_desktop.unlink(missing_ok=True)


def _desktop_entry_quote(value: str | Path) -> str:
    """Quote one argument using the Desktop Entry Exec grammar, not shell rules."""
    escaped = (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
    )
    return f'"{escaped}"'


def open_file(path: Path) -> None:
    try:
        from core.system.opening import open_target

        open_target(path)
    except Exception as e:
        log(f"could not open {path.name}: {e!r}")


# ── the program ───────────────────────────────────────────────────────────────
def run_listener() -> int:
    from PyQt6.QtCore import QObject, QTimer, QLockFile, pyqtSignal
    from PyQt6.QtGui import QAction, QActionGroup, QIcon
    from PyQt6.QtNetwork import QLocalServer
    from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from core import clap_ipc

    app = QApplication(["JARVIS"])
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    app.setApplicationName("JARVIS")
    Autostart.migrate_legacy()

    # QLockFile provides a real singleton guarantee. A socket alone is not
    # enough: a slow/unresponsive active launcher must not be unlinked by a
    # second process and replaced with another microphone listener.
    lock = QLockFile(str(PATHS.user_data_root / "clap_launcher.lock"))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(0):
        clap_ipc.ask("show", timeout_ms=1200)
        log("another JARVIS listener instance owns the lock; this copy exits")
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(
        clap_ipc.server_name()
    )  # safe while holding the singleton lock
    if not server.listen(clap_ipc.server_name()):
        log(f"could not open the control channel: {server.errorString()}")
        lock.unlock()
        return 1

    import sounddevice as sd

    from core.clap import (
        RATE,
        SENSITIVITY,
        ClapDetector,
        StreamingResampler,
        learn_level,
    )
    from memory.config_manager import (
        get_clap_listener,
        get_input_device,
        save_clap_listener,
    )

    settings = get_clap_listener()

    class Bridge(QObject):
        clap = pyqtSignal()
        heard = pyqtSignal(str)  # a detector decision worth showing
        running = pyqtSignal(bool)  # from the process check's thread

    bridge = Bridge()

    state = {
        "stream": None,
        "audio_resampler": None,
        "last_audio_status": "",
        "paused": False,
        "child": None,
        "launched_at": 0.0,
        "running": False,
        "closed_at": 0.0,
        "learning": None,
    }

    def pattern() -> str:
        n = settings["claps"]
        return "a clap" if n == 1 else ("a double clap" if n == 2 else f"{n} claps")

    def make_detector():
        return ClapDetector(
            claps=settings["claps"],
            sensitivity=SENSITIVITY[settings["sensitivity"]],
            level=settings["level"],
        )

    detector = {"d": make_detector()}

    # ── tray icon and status ─────────────────────────────────────────────────
    icon_path = next(
        (
            path
            for path in (
                RESOURCE_ROOT / "config" / "jarvis.ico",
                RESOURCE_ROOT / "config" / "jarvis.png",
                ROOT / "config" / "jarvis.ico",
            )
            if path.exists()
        ),
        None,
    )
    base_icon = (
        QIcon(str(icon_path))
        if icon_path
        else app.style().standardIcon(app.style().StandardPixmap.SP_MediaPlay)
    )
    dim_icon = QIcon(base_icon.pixmap(64, 64, QIcon.Mode.Disabled))
    tray = QSystemTrayIcon(base_icon)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        log(
            "no system tray on this desktop: running without an icon "
            "(stop it from JARVIS Setup -> Double-clap activation)"
        )

    def notify(text: str, ms: int = 3000, critical: bool = False) -> None:
        tray.showMessage(
            "JARVIS",
            text,
            (
                QSystemTrayIcon.MessageIcon.Critical
                if critical
                else QSystemTrayIcon.MessageIcon.Information
            ),
            ms,
        )

    def status_text() -> str:
        if state["learning"] is not None:
            return "Learning your clap..."
        if state["paused"]:
            return "Paused - claps are ignored"
        if state["running"]:
            return "JARVIS is running - not listening"
        if state["stream"] is None:
            return "Microphone unavailable"
        return f"Listening for {pattern()}"

    a_status = QAction("")
    a_status.setEnabled(False)

    def refresh() -> None:
        text = status_text()
        a_status.setText("●  " + text if state["stream"] is not None else "○  " + text)
        tray.setIcon(base_icon if state["stream"] is not None else dim_icon)
        tray.setToolTip(
            f"JARVIS\n{text}\n"
            "Sound is analysed on this computer only; nothing is recorded."
        )

    # ── microphone ───────────────────────────────────────────────────────────
    shown = {"reason": ""}

    def callback(indata, frames, time_info, status):
        try:
            if status:
                message = str(status)
                if message != state["last_audio_status"]:
                    log(f"microphone stream warning: {message}")
                state["last_audio_status"] = message
            else:
                state["last_audio_status"] = ""

            samples = indata[:, 0]
            converter = state["audio_resampler"]
            if converter is not None:
                samples = converter.process(samples)
            if samples.size == 0:
                return

            d = detector["d"]
            fired = d.feed(samples)
            reason = d.last_reason
            if reason and reason != shown["reason"]:
                # Every detector decision is logged so missed or rejected
                # patterns can be diagnosed without recording microphone data.
                shown["reason"] = reason
                log(f"heard: {reason}")
                bridge.heard.emit(reason)
            if fired:
                shown["reason"] = ""
                d.last_reason = ""
                bridge.clap.emit()
        except Exception as e:
            log(f"detector error: {e!r}")

    def find_input_device():
        configured = ""
        try:
            configured = get_input_device() or ""
            if configured:
                for index, info in enumerate(sd.query_devices()):
                    device_name = str(info.get("name") or "")
                    if info.get("max_input_channels", 0) <= 0:
                        continue
                    if device_name == configured or (
                        device_name.startswith(configured[:24])
                        or configured.startswith(device_name[:24])
                    ):
                        return index, device_name
        except Exception as exc:
            log(f"configured microphone lookup failed: {exc!r}")

        try:
            default_device = sd.default.device[0]
            if default_device is not None and int(default_device) >= 0:
                info = sd.query_devices(int(default_device), "input")
                return int(default_device), str(info.get("name") or "system default")
        except Exception:
            pass
        return None, "system default"

    def open_mic() -> None:
        if state["stream"] is not None or state["paused"] or state["running"]:
            refresh()
            return

        device, name = find_input_device()
        try:
            info = sd.query_devices(device, "input")
            native_rate = int(round(float(info.get("default_samplerate") or RATE)))
        except Exception:
            native_rate = RATE

        # Try the detector's native rate first. If the host/device does not
        # expose 16 kHz, fall back to the microphone's native rate and resample
        # callback blocks in memory before feeding the detector.
        candidate_rates = [RATE]
        if native_rate > 0 and native_rate not in candidate_rates:
            candidate_rates.append(native_rate)

        errors = []
        for sample_rate in candidate_rates:
            stream = None
            try:
                sd.check_input_settings(
                    device=device,
                    channels=1,
                    dtype="float32",
                    samplerate=sample_rate,
                )
                converter = StreamingResampler(sample_rate, RATE)
                stream = sd.InputStream(
                    samplerate=sample_rate,
                    channels=1,
                    dtype="float32",
                    blocksize=512,
                    device=device,
                    callback=callback,
                )
                state["audio_resampler"] = converter
                stream.start()
                state["stream"] = stream
                state["last_audio_status"] = ""
                detector["d"].reset()
                log(
                    f"microphone ready: {name!r}, {sample_rate} Hz input "
                    f"({RATE} Hz detector), pattern={pattern()}"
                )
                break
            except Exception as exc:
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                errors.append(f"{sample_rate} Hz: {exc}")
                state["audio_resampler"] = None
        else:
            log(f"could not open microphone {name!r}; attempted " + "; ".join(errors))
            notify(
                "Microphone unavailable. Check OS microphone permission and "
                "the selected input device; see the JARVIS listener log.",
                6000,
                critical=True,
            )
        refresh()

    def close_mic(reason: str) -> None:
        s, state["stream"] = state["stream"], None
        state["audio_resampler"] = None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
            log(f"microphone released: {reason}")
        refresh()

    def _env(standby: bool = False) -> dict:
        # The legacy argument is retained for compatibility with the launch call.
        del standby
        env = dict(
            os.environ,
            JARVIS_WELCOME="1" if settings["greet"] else "0",
            JARVIS_CLAP_LAUNCH="1",
            PYTHONIOENCODING="utf-8",
            PYTHONUNBUFFERED="1",
        )
        env.pop("JARVIS_STANDBY", None)
        return env

    # Instant standby was never integrated with main.py's lifecycle and could
    # start a second live assistant. It remains disabled until a GUI-only
    # standby protocol exists.
    # ── starting JARVIS ──────────────────────────────────────────────────────
    def launch(source: str) -> None:
        if time.monotonic() - state["launched_at"] < 8.0:
            return
        if state["running"]:
            notify("JARVIS is already running.", 2500)
            return
        close_mic("starting JARVIS")
        try:
            out = _open_jarvis_log(f"started by {source}")
            command = start_command()
            state["child"] = subprocess.Popen(
                command,
                cwd=str(ROOT),
                env=_env(False),
                stdout=out,
                stderr=subprocess.STDOUT,
                **HIDDEN,
            )
            out.close()  # the child holds its own handle
            state["launched_at"] = time.monotonic()
            state["running"] = True
            log(f"JARVIS started ({source}), pid {state['child'].pid}")
            refresh()
            QTimer.singleShot(4000, check_started)
        except Exception as e:
            log(f"could not start JARVIS: {e!r}")
            notify(f"Could not start JARVIS: {e}", 5000, critical=True)
            open_mic()

    def check_started() -> None:
        # Never report success without checking: a JARVIS that dies during
        # start-up is said out loud, with where to look.
        child = state["child"]
        if child is not None and child.poll() is not None:
            log(
                f"JARVIS exited during start-up with code {child.returncode} - see logs/jarvis.log"
            )
            notify(
                f"JARVIS stopped while starting (code {child.returncode}). "
                f"Details: {LOG_DIR / 'jarvis.log'}",
                6000,
                critical=True,
            )
            state.update(child=None, running=False, launched_at=0.0)
            open_mic()

    def on_clap() -> None:
        log("pattern heard")
        if not state["running"]:
            notify("Clap heard - starting JARVIS.", 2000)
        launch("a clap")

    def on_heard(reason: str) -> None:
        if (
            settings["notify_heard"]
            and state["learning"] is None
            and (
                reason.startswith("clap")
                or reason.startswith("not quiet")
                or reason.startswith("too")
            )
        ):
            notify(f"Heard: {reason}", 1500)

    bridge.clap.connect(on_clap)
    bridge.heard.connect(on_heard)

    # ── keeping the microphone free while JARVIS runs ────────────────────────
    busy = {"checking": False}

    def poll() -> None:
        if busy["checking"]:
            return
        busy["checking"] = True
        exclude = set()

        def work():
            try:
                running = jarvis_running(exclude)
            except Exception:
                running = False
            bridge.running.emit(running)

        threading.Thread(target=work, daemon=True).start()

    def apply(running: bool) -> None:
        busy["checking"] = False
        was = state["running"]
        if running:
            state["running"] = True
            if state["stream"] is not None:
                close_mic("JARVIS is running")
            refresh()
            return
        if time.monotonic() - state["launched_at"] < 10.0:
            return  # just started: not visible to the check yet
        state["running"] = False
        child = state["child"]
        if (was or (child is not None and child.poll() is not None)) and not state[
            "closed_at"
        ]:
            state["closed_at"] = time.monotonic()
            state["child"] = None
        if time.monotonic() - (state["closed_at"] or 0.0) >= _REARM_S:
            state["closed_at"] = 0.0
            open_mic()
            refresh()

    bridge.running.connect(apply)
    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(2000)

    # ── learning this microphone's clap ──────────────────────────────────────
    def learn() -> None:
        if state["running"] or state["paused"] or state["stream"] is None:
            notify(
                "Learning needs the microphone: close JARVIS and un-pause first.", 4000
            )
            return
        state["learning"] = ClapDetector(learn=True)
        detector["d"] = state["learning"]
        refresh()
        notify("Clap 4 to 6 times, about a second apart, as you normally would.", 5000)
        log("learning the clap level")
        QTimer.singleShot(12000, finish_learning)

    def finish_learning() -> None:
        d, state["learning"] = state["learning"], None
        level = learn_level(d.heard_levels if d else [])
        if level:
            settings["level"] = level
            save_clap_listener(level=level)
            log(f"learned clap level {level:.4f} from {len(d.heard_levels)} claps")
            notify(
                f"Learned - {len(d.heard_levels)} claps heard. Quieter sharp sounds "
                f"will no longer count.",
                4000,
            )
        else:
            log(f"learning failed: {len(d.heard_levels) if d else 0} claps heard")
            notify(
                "I did not hear enough claps. Move closer to the microphone or "
                "raise its volume, then try again.",
                5000,
            )
        detector["d"] = make_detector()
        refresh()

    def forget() -> None:
        settings["level"] = None
        save_clap_listener(level=None)
        detector["d"] = make_detector()
        log("learned clap level forgotten")
        notify("Back to the default clap detection.", 2500)

    # ── control channel (JARVIS's SETUP drawer, a second copy) ───────────────
    def on_connection() -> None:
        sock = server.nextPendingConnection()
        if sock is None:
            return

        buffer = {"data": bytearray()}

        def answer():
            buffer["data"].extend(bytes(sock.readAll()))
            if b"\x0a" not in buffer["data"]:
                return
            line = (
                bytes(buffer["data"].split(b"\x0a", 1)[0])
                .decode("utf-8", "replace")
                .strip()
                .lower()
            )
            if line == "status":
                reply = json.dumps(
                    {
                        "listening": state["stream"] is not None,
                        "paused": state["paused"],
                        "jarvis": state["running"],
                        "pattern": pattern(),
                        "preloaded": False,
                        "text": status_text(),
                    }
                )
            elif line == "show":
                notify(
                    f"{status_text()}. To stop it: right-click this icon -> Quit, "
                    f"or in JARVIS: Setup -> Double-clap activation.",
                    5000,
                )
                reply = "ok"
            elif line == "quit":
                log("stopped from JARVIS")
                notify("Stopped. Start it again from JARVIS Settings or the CLI.", 2500)
                QTimer.singleShot(300, app.quit)
                reply = "ok"
            elif line == "ping":
                reply = "pong"
            else:
                reply = "?"
            sock.write((reply + "\n").encode("utf-8"))
            sock.flush()
            sock.disconnectFromServer()

        sock.readyRead.connect(answer)

    server.newConnection.connect(on_connection)

    # ── tray menu ────────────────────────────────────────────────────────────
    menu = QMenu()
    menu.addAction(a_status)
    menu.addSeparator()
    a_start = menu.addAction("Start JARVIS now")
    a_start.triggered.connect(lambda: launch("the tray menu"))
    a_pause = menu.addAction("Pause listening")
    a_pause.setCheckable(True)

    def toggle_pause(on: bool) -> None:
        state["paused"] = on
        if on:
            close_mic("paused")
        else:
            open_mic()

    a_pause.toggled.connect(toggle_pause)

    m_pattern = menu.addMenu("Clap pattern")
    g_pattern = QActionGroup(m_pattern)
    for n, label in ((1, "One clap"), (2, "Two claps (recommended)")):
        a = m_pattern.addAction(label)
        a.setCheckable(True)
        a.setChecked(settings["claps"] == n)
        g_pattern.addAction(a)
        a.triggered.connect(lambda _c=False, n=n: set_setting("claps", n))

    m_sens = menu.addMenu("Sensitivity")
    g_sens = QActionGroup(m_sens)
    for key, label in (
        ("low", "Low - only clear, close claps"),
        ("normal", "Normal"),
        ("high", "High - softer or distant claps"),
    ):
        a = m_sens.addAction(label)
        a.setCheckable(True)
        a.setChecked(settings["sensitivity"] == key)
        g_sens.addAction(a)
        a.triggered.connect(lambda _c=False, key=key: set_setting("sensitivity", key))

    a_learn = menu.addAction("Learn my clap...")
    a_learn.triggered.connect(learn)
    a_forget = menu.addAction("Forget the learned clap")
    a_forget.triggered.connect(forget)
    a_notify = menu.addAction("Show each clap it hears")
    a_notify.setCheckable(True)
    a_notify.setChecked(settings["notify_heard"])
    a_notify.toggled.connect(lambda on: set_setting("notify_heard", on))
    menu.addSeparator()
    a_greet = menu.addAction("Greet me when it starts")
    a_greet.setCheckable(True)
    a_greet.setChecked(settings["greet"])
    a_greet.toggled.connect(lambda on: set_setting("greet", on))
    a_auto = menu.addAction("Start when I log in")
    a_auto.setCheckable(True)
    a_auto.setChecked(Autostart.enabled())

    def toggle_auto(on: bool) -> None:
        try:
            Autostart.set(on)
            log(f"start at login: {'on' if on else 'off'}")
        except Exception as e:
            log(f"could not change start-at-login: {e!r}")
            a_auto.setChecked(Autostart.enabled())

    a_auto.toggled.connect(toggle_auto)
    a_log = menu.addAction("Open the log")
    a_log.triggered.connect(lambda: open_file(_LOG))
    menu.addSeparator()
    a_quit = menu.addAction("Quit")
    a_quit.triggered.connect(app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: (
            launch("a double-click on the tray icon")
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
    )

    def set_setting(key: str, value) -> None:
        settings[key] = value
        try:
            save_clap_listener(**{key: value})
        except Exception as e:
            log(f"setting not saved: {e!r}")
        log(f"setting {key} = {value}")
        if key in ("claps", "sensitivity") and state["learning"] is None:
            detector["d"] = make_detector()
        if key == "greet":
            # Greeting is evaluated by main.py on a fresh launch.
            pass
        refresh()

    tray.show()

    state["running"] = jarvis_running()
    if not state["running"]:
        open_mic()
        notify(
            f"Listening. {pattern()[0].upper() + pattern()[1:]} starts JARVIS. "
            "Sound is analysed on this computer only."
        )
    refresh()

    code = app.exec()
    close_mic("quitting")
    server.close()
    lock.unlock()
    log("listener stopped")
    return code
