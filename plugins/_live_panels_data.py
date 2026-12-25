"""What the live panels show: the computer's load and the weather, without Qt.

Read by the boards of the Qt window (_live_panels_core.py) and by the panels of
an interface that draws them itself (core/panels.py).
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Optional

import psutil

_errors: set = set()


def system_drive() -> str:
    """The drive the system is on — not always C:."""
    if os.name == "nt":
        return (os.environ.get("SystemDrive") or "C:").rstrip("\\") + "\\"
    return "/"


def compiled() -> bool:
    """The packaged program: sys.executable is the program itself, not a
    Python. A helper started as `[sys.executable, "-c", ...]` would start a
    second copy of the program, so the work is done in this process instead."""
    try:
        from core.paths import is_compiled

        return bool(is_compiled())
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Data: GPU load, weather
# ─────────────────────────────────────────────────────────────────────────────

_nvml: Any = None  # None = untried, False = unavailable, else (lib, handle, kind)


def gpu_load() -> Optional[float]:
    """NVIDIA GPU utilisation in %, None without an NVIDIA GPU. Initialised once."""
    global _nvml
    if _nvml is False:
        return None
    try:
        if _nvml is None:
            try:
                import warnings

                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    import pynvml  # type: ignore
                pynvml.nvmlInit()
                _nvml = (pynvml, pynvml.nvmlDeviceGetHandleByIndex(0), "py")
            except Exception:
                load = ctypes.WinDLL if hasattr(ctypes, "WinDLL") else ctypes.CDLL
                lib = None
                for name in (
                    "nvml",
                    r"C:\Windows\System32\nvml.dll",
                    "libnvidia-ml.so.1",
                ):
                    try:
                        lib = load(name)
                        lib.nvmlInit_v2()
                        break
                    except Exception:
                        lib = None
                if lib is None:
                    _nvml = False
                    return None
                dev = ctypes.c_void_p()
                lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
                _nvml = (lib, dev, "c")
        lib, dev, kind = _nvml
        if kind == "py":
            return float(lib.nvmlDeviceGetUtilizationRates(dev).gpu)

        class _Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        u = _Util()
        lib.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
        return float(u.gpu)
    except Exception:
        _nvml = False
        return None


# The weather: MET Norway (open data, CC BY 4.0 - allowed in a paid product
# with its credit), the place from OpenStreetMap, through core/cloud - the
# same numbers the assistant's weather tool says. Open-Meteo was dropped: its
# free service is for non-commercial use, so the product had no weather panel.
WEATHER_CREDIT = "MET Norway · OpenStreetMap"


def met_to_wmo(symbol: str) -> int:
    """MET's symbol code ("lightrainshowers") as the WMO weather code the
    board draws its icons from."""
    s = (symbol or "").lower()
    for tail in ("_day", "_night", "_polartwilight"):
        s = s.removesuffix(tail)
    light, heavy = s.startswith("light"), s.startswith("heavy")
    showers = "showers" in s
    if "thunder" in s:
        return 95
    if "snow" in s:
        return (
            (85 if light else 86) if showers else (71 if light else 75 if heavy else 73)
        )
    if "sleet" in s:
        return 66 if light else 67
    if "rain" in s:
        return (
            (80 if light else 82 if heavy else 81)
            if showers
            else (61 if light else 65 if heavy else 63)
        )
    return {"fog": 45, "cloudy": 3, "partlycloudy": 2, "fair": 1, "clearsky": 0}.get(
        s, 3
    )


def weather_for(city: str) -> tuple[dict, dict]:
    """(place, forecast) for the board, in the shape it draws: "current",
    "hourly" from local midnight, "daily", "utc_offset_seconds". Rain is in
    millimetres; a chance in percent only where MET publishes one."""
    from core import cloud

    fc = cloud.forecast_days(city)
    now, hours, days = fc["now"], fc["hourly"], fc["daily"]
    name, _, country = str(fc["place"]).partition(", ")
    place = {
        "name": name,
        "country": country,
        "query": city,
        "latitude": fc["lat"],
        "longitude": fc["lon"],
    }
    data = {
        "utc_offset_seconds": fc["utc_offset_s"],
        "current": {
            "time": now["time"],
            "temperature_2m": now["temp_c"] or 0.0,
            "apparent_temperature": (
                now["feels_c"] if now["feels_c"] is not None else (now["temp_c"] or 0.0)
            ),
            "relative_humidity_2m": round(now["humidity"] or 0),
            "weather_code": met_to_wmo(now["symbol"]),
            "wind_speed_10m": now["wind_kmh"] or 0,
            "wind_direction_10m": now["wind_from"] or 0,
            "is_day": 1 if now["is_day"] else 0,
            "pressure_msl": now["pressure_hpa"] or 0.0,
        },
        "hourly": {
            "time": [h["time"] for h in hours],
            "temperature_2m": [
                h["temp_c"] if h["temp_c"] is not None else 0.0 for h in hours
            ],
            "precipitation_probability": [h["rain_pct"] for h in hours],
            "precipitation": [h["rain_mm"] or 0.0 for h in hours],
        },
        "daily": {
            "time": [d["date"] for d in days],
            "weather_code": [met_to_wmo(d["symbol"]) for d in days],
            "temperature_2m_max": [d["max_c"] for d in days],
            "temperature_2m_min": [d["min_c"] for d in days],
            "precipitation_probability_max": [d["rain_pct"] for d in days],
            "precipitation_sum": [d["rain_mm"] for d in days],
            "sunrise": [
                f"{d['date']}T{d['sunrise']}" if d["sunrise"] else "" for d in days
            ],
            "sunset": [
                f"{d['date']}T{d['sunset']}" if d["sunset"] else "" for d in days
            ],
            "uv_index_max": [d["uv"] for d in days],
        },
    }
    return place, data


def _rain_text(pct, mm) -> str:
    """A chance where one is published, else the amount."""
    if pct is not None:
        return f"{round(pct)}%"
    return f"{mm:.1f} mm" if mm else "0 mm"


def _once(where: str, exc: BaseException) -> None:
    if where not in _errors:
        _errors.add(where)
        print(f"[HUD live] {where}: {type(exc).__name__}: {exc}")


# WHY THE PROCESS LIST IS READ BY ANOTHER PROCESS
#     psutil keeps Python's interpreter lock while Windows answers it, and a few
#     processes (antivirus, protected services) take 20-30 ms each. the assistant's
#     voice is written to the speaker from Python too, so a walk over ~300
#     processes inside the assistant was heard as the voice stuttering. A separate
#     process has its own interpreter lock: it can take as long as it likes.
#     It prints one JSON line of the five busiest processes every 2.5 s and ends
#     by itself when the assistant does (or when the board closes and it is killed).
_PROC_SCRIPT = r"""
import json, sys, time, psutil
parent = int(sys.argv[1]); ncpu = psutil.cpu_count() or 1
prev = {}; cache = {}
while psutil.pid_exists(parent):
    now = time.time(); rows = []; nxt = {}
    for pid in psutil.pids():
        if pid == 0:
            continue
        try:
            p = cache.get(pid) or cache.setdefault(pid, psutil.Process(pid))
            with p.oneshot():
                name = p.name(); ct = p.cpu_times(); mi = p.memory_info()
        except Exception:
            cache.pop(pid, None); continue
        if not name or name.lower() in ("system idle process", "idle"):
            continue
        tot = ct.user + ct.system; nxt[pid] = (tot, now); last = prev.get(pid); cpu = None
        if last and now > last[1]:
            cpu = max(0.0, (tot - last[0]) / (now - last[1]) * 100 / ncpu)
        rows.append({"pid": pid, "name": name, "cpu": cpu, "mb": mi.rss / 1048576})
    first = not prev; prev = nxt
    for pid in list(cache):
        if pid not in nxt:
            cache.pop(pid, None)
    rows.sort(key=(lambda r: r["mb"]) if first else (lambda r: (r["cpu"] or 0.0, r["mb"])), reverse=True)
    try:
        print(json.dumps(rows[:5]), flush=True)
    except Exception:
        break
    time.sleep(0.3 if first else 2.5)
"""


class _Sampler:
    """psutil in two threads while the board is open: the vitals once a second,
    and the process list on its own — walking ~300 processes takes 1-2 s on
    Windows, which must never hold the rings back."""

    def __init__(self):
        self.lock = threading.Lock()
        self.data: dict = {}
        self.top: list = []
        self.hist = {
            k: deque([0.0] * 60, maxlen=60)
            for k in ("cpu", "ram", "gpu", "disk", "down", "up")
        }
        self.stop = threading.Event()
        self.threads: list = []
        self.prev: dict = {}  # pid -> (cpu seconds, when)
        self.procs: dict = {}  # pid -> psutil.Process, reused between walks
        self.slow: set = set()  # pids too slow to ask (see _scan)

    def start(self) -> None:
        if not self.stop.is_set() and any(t.is_alive() for t in self.threads):
            return
        self.stop = stop = (
            threading.Event()
        )  # threads of an earlier open keep their own
        self.threads = [
            threading.Thread(
                target=self._run, args=(stop,), name="hud-vitals", daemon=True
            ),
            threading.Thread(
                target=self._run_procs, args=(stop,), name="hud-procs", daemon=True
            ),
        ]
        for t in self.threads:
            t.start()

    def _run(self, stop: threading.Event) -> None:
        psutil.cpu_percent(None)
        psutil.cpu_percent(None, percpu=True)
        net0, t0 = psutil.net_io_counters(), time.time()
        stop.wait(0.35)  # a short first window: numbers at once
        tick = 0
        disk: dict = {}
        while not stop.is_set():
            try:
                if tick % 10 == 0:
                    du = psutil.disk_usage(system_drive())
                    disk = {"disk": du.percent, "disk_free": du.free / 1024**3}
                cpu = psutil.cpu_percent(None)
                cores = psutil.cpu_percent(None, percpu=True)
                vm = psutil.virtual_memory()
                g = gpu_load()
                gpu = g if g is not None else -1.0
                net1, t1 = psutil.net_io_counters(), time.time()
                dt = max(0.2, t1 - t0)
                down = (net1.bytes_recv - net0.bytes_recv) * 8 / dt / 1e6
                up = (net1.bytes_sent - net0.bytes_sent) * 8 / dt / 1e6
                net0, t0 = net1, t1
                freq = psutil.cpu_freq()
                d = {
                    "cpu": cpu,
                    "cores": cores,
                    "ram": vm.percent,
                    "ram_used": vm.used / 1024**3,
                    "ram_total": vm.total / 1024**3,
                    "gpu": gpu if gpu >= 0 else None,
                    "down": down,
                    "up": up,
                    "ghz": freq.current / 1000 if freq else None,
                    "nproc": len(psutil.pids()),
                    "uptime": time.time() - psutil.boot_time(),
                    **disk,
                }
                try:
                    b = psutil.sensors_battery()
                    if b:
                        d["batt"], d["plugged"] = b.percent, b.power_plugged
                except Exception:
                    pass
                with self.lock:
                    self.data = d
                    if tick == 0:  # start the history level, not from zero
                        for k, v in (
                            ("cpu", cpu),
                            ("ram", vm.percent),
                            ("gpu", max(gpu, 0)),
                            ("disk", disk.get("disk", 0)),
                        ):
                            self.hist[k].extend([v] * 59)
                    self.hist["cpu"].append(cpu)
                    self.hist["ram"].append(vm.percent)
                    self.hist["gpu"].append(gpu if gpu >= 0 else 0)
                    self.hist["disk"].append(disk.get("disk", 0))
                    self.hist["down"].append(down)
                    self.hist["up"].append(up)
            except Exception as exc:
                _once("sampler", exc)
            tick += 1
            stop.wait(1.0)

    def _run_procs(self, stop: threading.Event) -> None:
        """The process list comes from a small helper process (see _PROC_SCRIPT);
        this thread only reads its lines. If the helper cannot start, the walk
        runs here instead, pausing often so the voice still gets through."""
        import json as _json
        import subprocess
        import sys

        child = None
        try:
            if compiled():
                raise RuntimeError("packaged program: no Python to start a helper with")
            exe = sys.executable
            if exe.lower().endswith("pythonw.exe"):
                alt = exe[: -len("pythonw.exe")] + "python.exe"
                exe = alt if Path(alt).exists() else exe
            flags = 0x08000000 if psutil.WINDOWS else 0  # CREATE_NO_WINDOW
            child = subprocess.Popen(
                [exe, "-c", _PROC_SCRIPT, str(psutil.Process().pid)],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=flags,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

            def reap():
                stop.wait()
                try:
                    child.kill()
                except Exception:
                    pass

            threading.Thread(target=reap, name="hud-procs-reaper", daemon=True).start()
            for line in child.stdout:
                if stop.is_set():
                    break
                try:
                    rows = _json.loads(line)
                    with self.lock:
                        self.top = rows
                except Exception:
                    continue
            if stop.is_set():
                return
        except Exception as exc:
            _once("process helper", exc)
        finally:
            if child is not None and child.poll() is None:
                try:
                    child.kill()
                except Exception:
                    pass
        # fallback: in this process, politely
        while not stop.is_set():
            try:
                rows = self._scan(stop)
                with self.lock:
                    self.top = rows
            except Exception as exc:
                _once("processes", exc)
            stop.wait(2.5)

    def _scan(self, stop: Optional[threading.Event] = None) -> list:
        """The five busiest processes.

        WHY IT IS WRITTEN LIKE THIS
            psutil keeps the interpreter locked while it asks Windows about a
            process, and a few processes (antivirus, protected services) take
            20-30 ms each to answer. Walked in one go, the ~300 of them held
            the assistant's voice thread off the speaker long enough to be heard. So
            the walk pauses every few processes to let the voice through, and a
            process that is slow to answer once is not asked again.

        CPU % comes from the change in each process's CPU time since the last
        walk, so the very first walk (no history yet) is ordered by memory, and
        shows at once.
        """
        ncpu = psutil.cpu_count() or 1
        rows, prev, seen = [], {}, set()
        for n, pid in enumerate(psutil.pids()):
            if stop is not None and stop.is_set():
                return self.top
            if n % 8 == 7:
                time.sleep(0.002)  # let the voice thread in
            if pid == 0 or pid in self.slow:
                continue
            seen.add(pid)
            t0 = time.perf_counter()
            try:
                proc = self.procs.get(pid)
                if proc is None:
                    proc = self.procs[pid] = psutil.Process(pid)
                with proc.oneshot():
                    name = proc.name()
                    ct = proc.cpu_times()
                    mi = proc.memory_info()
            except Exception:
                self.procs.pop(pid, None)
                continue
            finally:
                if time.perf_counter() - t0 > 0.006:
                    self.slow.add(pid)
            if not name or name.lower() in ("system idle process", "idle"):
                continue
            now = time.time()
            total = ct.user + ct.system
            prev[pid] = (total, now)
            last = self.prev.get(pid)
            cpu = None
            if last and now > last[1]:
                cpu = max(0.0, (total - last[0]) / (now - last[1]) * 100 / ncpu)
            rows.append({"pid": pid, "name": name, "cpu": cpu, "mb": mi.rss / 1024**2})
        for pid in list(self.procs):
            if pid not in seen:
                self.procs.pop(pid, None)
        first = not self.prev
        self.prev = prev
        if first:
            rows.sort(key=lambda r: r["mb"], reverse=True)
        else:
            rows.sort(key=lambda r: (r["cpu"] or 0.0, r["mb"]), reverse=True)
        return rows[:5]

    def snapshot(self) -> tuple[dict, dict]:
        with self.lock:
            return {**self.data, "top": list(self.top)}, {
                k: list(v) for k, v in self.hist.items()
            }


_WMO = {
    0: ("Clear", "sun"),
    1: ("Mostly clear", "sun"),
    2: ("Partly cloudy", "partly"),
    3: ("Overcast", "cloud"),
    45: ("Fog", "fog"),
    48: ("Rime fog", "fog"),
    51: ("Light drizzle", "rain"),
    53: ("Drizzle", "rain"),
    55: ("Heavy drizzle", "rain"),
    56: ("Freezing drizzle", "rain"),
    57: ("Freezing drizzle", "rain"),
    61: ("Light rain", "rain"),
    63: ("Rain", "rain"),
    65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"),
    67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"),
    80: ("Showers", "rain"),
    81: ("Showers", "rain"),
    82: ("Violent showers", "rain"),
    85: ("Snow showers", "snow"),
    86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "storm"),
    96: ("Thunderstorm, hail", "storm"),
    99: ("Thunderstorm, hail", "storm"),
}

# ─────────────────────────────────────────────────────────────────────────────
# The same facts as panels for an interface that draws them itself
# ─────────────────────────────────────────────────────────────────────────────
_WORDS = {
    "en": {
        "system": "Computer",
        "cpu": "Processor",
        "ram": "Memory",
        "gpu": "Graphics",
        "disk": "Disk",
        "minute": "last minute",
        "download": "Download",
        "upload": "Upload",
        "mbit": "Mbit/s",
        "gb": "GB",
        "mb": "MB",
        "free": "free",
        "uptime": "Running for {h} h {m} min",
        "feels": "Feels like",
        "wind": "Wind",
        "kmh": "km/h",
        "mm": "mm",
        "humidity": "Humidity",
        "day": "Next 24 hours",
        "battery": "Battery",
        "none": "This computer reports no battery.",
        "charging": "Plugged in",
        "discharging": "On battery",
        "left": "Time left",
        "hm": "{h} h {m} min",
        "health": "Battery health",
        "sun": "Clear",
        "partly": "Partly cloudy",
        "cloud": "Cloudy",
        "fog": "Fog",
        "rain": "Rain",
        "snow": "Snow",
        "storm": "Thunderstorm",
        "days": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    },
    "ru": {
        "system": "Компьютер",
        "cpu": "Процессор",
        "ram": "Память",
        "gpu": "Видеокарта",
        "disk": "Диск",
        "minute": "последняя минута",
        "download": "Загрузка",
        "upload": "Отдача",
        "mbit": "Мбит/с",
        "gb": "ГБ",
        "mb": "МБ",
        "free": "свободно",
        "uptime": "Работает {h} ч {m} мин",
        "feels": "Ощущается как",
        "wind": "Ветер",
        "kmh": "км/ч",
        "mm": "мм",
        "humidity": "Влажность",
        "day": "Ближайшие 24 часа",
        "battery": "Батарея",
        "none": "Компьютер не сообщает о батарее.",
        "charging": "Подключено к сети",
        "discharging": "Работает от батареи",
        "left": "Осталось",
        "hm": "{h} ч {m} мин",
        "health": "Состояние батареи",
        "sun": "Ясно",
        "partly": "Переменная облачность",
        "cloud": "Облачно",
        "fog": "Туман",
        "rain": "Дождь",
        "snow": "Снег",
        "storm": "Гроза",
        "days": ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"),
    },
    "uz": {
        "system": "Kompyuter",
        "cpu": "Protsessor",
        "ram": "Xotira",
        "gpu": "Videokarta",
        "disk": "Disk",
        "minute": "oxirgi daqiqa",
        "download": "Yuklab olish",
        "upload": "Yuborish",
        "mbit": "Mbit/s",
        "gb": "GB",
        "mb": "MB",
        "free": "boʻsh",
        "uptime": "{h} soat {m} daqiqadan beri ishlayapti",
        "feels": "Tuyulishi",
        "wind": "Shamol",
        "kmh": "km/soat",
        "mm": "mm",
        "humidity": "Namlik",
        "day": "Keyingi 24 soat",
        "battery": "Batareya",
        "none": "Kompyuter batareya haqida xabar bermayapti.",
        "charging": "Tarmoqqa ulangan",
        "discharging": "Batareyadan ishlayapti",
        "left": "Qolgan vaqt",
        "hm": "{h} soat {m} daqiqa",
        "health": "Batareya holati",
        "sun": "Ochiq",
        "partly": "Qisman bulutli",
        "cloud": "Bulutli",
        "fog": "Tuman",
        "rain": "Yomgʻir",
        "snow": "Qor",
        "storm": "Momaqaldiroq",
        "days": ("Du", "Se", "Cho", "Pa", "Ju", "Sha", "Ya"),
    },
}


def _words() -> dict:
    from memory.config_manager import get_ui_language

    return _WORDS.get(get_ui_language(), _WORDS["en"])


def _span(seconds: float, words: dict, form: str = "hm") -> str:
    return words[form].format(h=int(seconds // 3600), m=int(seconds % 3600 // 60))


def system_panel(sampler: _Sampler):
    """The computer's load now, and over the last minute."""
    from core.panels import Curve, Meter, Panel, Row, level

    w = _words()
    d, history = sampler.snapshot()

    def meter(key: str) -> Meter:
        return Meter(w[key], d[key], f"{d[key]:.0f}%", level(d[key]))

    if "cpu" not in d:  # the first measurement is on its way
        return Panel("system", w["system"])
    peak = max(1.0, *history["down"], *history["up"])
    return Panel(
        key="system",
        title=w["system"],
        subtitle=_span(d["uptime"], w, "uptime"),
        meters=tuple(
            meter(key)
            for key in ("cpu", "ram", "gpu", "disk")
            if d.get(key) is not None
        ),
        curves=(
            Curve(
                f"{w['cpu']}, {w['minute']}",
                f"{d['cpu']:.0f}%",
                tuple(history["cpu"]),
                0,
                100,
            ),
            *(
                Curve(
                    w[label],
                    f"{d[key]:.1f} {w['mbit']}",
                    tuple(history[key]),
                    0,
                    peak,
                )
                for label, key in (("download", "down"), ("upload", "up"))
            ),
        ),
        rows=(
            Row(w["ram"], f"{d['ram_used']:.1f} / {d['ram_total']:.1f} {w['gb']}"),
            *(
                [Row(w["disk"], f"{d['disk_free']:.0f} {w['gb']} {w['free']}")]
                if "disk_free" in d
                else []
            ),
            *(
                Row(
                    str(p["name"]),
                    "" if p["cpu"] is None else f"{p['cpu']:.0f}%",
                    f"{p['mb']:.0f} {w['mb']}",
                )
                for p in d["top"]
            ),
        ),
    )


def weather_panel(place: dict, fc: dict):
    """Now, the next 24 hours and the days after, from `weather_for`."""
    from datetime import date

    from core.panels import Curve, Panel, Row

    w = _words()
    now, hourly, daily = fc["current"], fc["hourly"], fc["daily"]

    def sky(code: int) -> str:
        return w[_WMO.get(code, ("", "cloud"))[1]]

    # Hours are given from local midnight, "now" with the minutes.
    first = next(
        (i for i, hour in enumerate(hourly["time"]) if hour[:13] >= now["time"][:13]),
        0,
    )
    hours = hourly["temperature_2m"][first : first + 24]
    curves = ()
    if len(hours) > 1:
        low, high = min(hours), max(hours)
        curves = (
            Curve(
                w["day"],
                f"{low:z.0f}° … {high:z.0f}°",
                tuple(hours),
                low - 1,
                high + 1,
            ),
        )
    days = []
    for i, day in enumerate(daily["time"]):
        low, high = daily["temperature_2m_min"][i], daily["temperature_2m_max"][i]
        if low is None or high is None:
            continue
        rain = _rain_text(
            daily["precipitation_probability_max"][i], daily["precipitation_sum"][i]
        ).replace("mm", w["mm"])
        name = f"{w['days'][date.fromisoformat(day).weekday()]} {day[8:10]}.{day[5:7]}"
        days.append(
            Row(
                name,
                f"{low:z.0f}° … {high:z.0f}°",
                f"{sky(daily['weather_code'][i])}, {rain}",
            )
        )
    return Panel(
        key="weather",
        title=", ".join(filter(None, (place.get("name"), place.get("country")))),
        subtitle=f"{now['temperature_2m']:z.0f}°C, {sky(now['weather_code'])}",
        curves=curves,
        rows=(
            Row(w["feels"], f"{now['apparent_temperature']:z.0f}°C"),
            Row(w["wind"], f"{now['wind_speed_10m']:.0f} {w['kmh']}"),
            Row(w["humidity"], f"{now['relative_humidity_2m']}%"),
            *days,
        ),
        source=WEATHER_CREDIT,
    )


def battery_panel(d: dict):
    """`d` is what the battery sampler of battery_dashboard.py measured."""
    from core.panels import Meter, Panel, Row, level

    w = _words()
    if not d.get("present"):
        return Panel("battery", w["battery"], w["none"] if d else "")
    # A battery runs out downwards.
    danger = "normal" if d["plugged"] else level(100 - d["percent"], 80, 90)
    rows = []
    if d.get("secsleft"):
        rows.append(Row(w["left"], _span(d["secsleft"], w)))
    if d.get("health"):
        rows.append(Row(w["health"], f"{d['health']:.0f}%"))
    return Panel(
        key="battery",
        title=w["battery"],
        subtitle=w["charging" if d["plugged"] else "discharging"],
        meters=(Meter(w["battery"], d["percent"], f"{d['percent']:.0f}%", danger),),
        rows=tuple(rows),
    )


def show_system(player) -> bool:
    from core import panels

    sampler = _Sampler()
    sampler.start()
    deadline = time.monotonic() + 1.0
    while "cpu" not in sampler.snapshot()[0]:
        if time.monotonic() > deadline:
            break
        time.sleep(0.05)
    return panels.show(
        player, lambda: system_panel(sampler), every=1.0, ended=sampler.stop.set
    )


def show_weather(player, place: dict, fc: dict) -> bool:
    from core import panels

    latest = [(place, fc)]
    city = place.get("query") or place["name"]

    def draw():
        if latest:
            return weather_panel(*latest.pop())
        return weather_panel(*weather_for(city))

    return panels.show(player, draw, every=600.0)
