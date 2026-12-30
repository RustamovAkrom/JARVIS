"""Hear the words that wake JARVIS, on this computer and without the internet.

Two ways, alone or together: "Hey Jarvis", which a small model of openWakeWord
knows, and words of the person's own in any language, compared with three
recordings of them. The sound goes nowhere and is not kept: of the recordings
only the numbers stay that the model makes of them.

The microphone's thread only puts blocks into a queue; the models run in a
thread of their own, about a tenth of one core. Nothing is loaded while the
wake word is off. The three models (3.7 MB) are fetched when it is switched on:
those of openWakeWord may not be sold (CC BY-NC-SA 4.0), so they are not part
of the program.
"""

from __future__ import annotations

import hashlib
import os
import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from pathlib import Path

from core.paths import data

DEFAULT_THRESHOLD = 0.5
SAMPLE_RATE = 16000
STEP = 1280  # samples: 80 ms, one step of the models
WORDS = ("hey", "own", "both")

_SOURCE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
_MODELS = {
    "melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    "hey_jarvis_v0.1.onnx": "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
}
# While the words are recorded or tried, JARVIS itself does not listen.
trying = threading.Event()


# ── the models on the disk ───────────────────────────────────────────────────


def _folder() -> Path:
    return data("wake_word")


def is_ready() -> bool:
    """Whether the models are here. They were checked when they were fetched."""
    return all((_folder() / name).is_file() for name in _MODELS)


def _fetch(name: str) -> bytes:
    import urllib.request

    with urllib.request.urlopen(_SOURCE + name, timeout=30) as answer:
        return answer.read(20_000_000)


def install_and_download(
    logger: Callable[[str], None] = print, notify: Callable[[str], None] | None = None
) -> tuple[bool, str]:
    """Fetch what is missing. Returns (ok, message) and never raises."""
    try:
        folder = _folder()
        folder.mkdir(parents=True, exist_ok=True)
        for name, digest in _MODELS.items():
            if (folder / name).is_file():
                continue
            logger(f"Wake word: downloading {name}")
            content = _fetch(name)
            if hashlib.sha256(content).hexdigest() != digest:
                return False, "The downloaded file is damaged. Try again."
            part = folder / (name + ".part")
            part.write_bytes(content)
            os.replace(part, folder / name)
    except Exception as exc:
        logger(f"Wake word: download failed: {type(exc).__name__}: {exc}")
        return False, "The listening model could not be downloaded. Check the internet."
    return True, "The wake word is ready."


# ── hearing ──────────────────────────────────────────────────────────────────


class Ear:
    """Turns sound into what the models hear, 80 ms at a time."""

    def __init__(self, hey: bool = True) -> None:
        import numpy as np
        import onnxruntime

        def model(name: str):
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = options.inter_op_num_threads = 1
            options.log_severity_level = 3
            session = onnxruntime.InferenceSession(
                str(_folder() / name), options, providers=["CPUExecutionProvider"]
            )
            entry = session.get_inputs()[0].name
            return lambda value: session.run(None, {entry: value})[0]

        self._np = np
        names = list(_MODELS)
        self._spectrum, self._embed = model(names[0]), model(names[1])
        self._hey = model(names[2]) if hey else None
        self.clear()

    def clear(self) -> None:
        np = self._np
        self._sound = np.zeros(480, np.float32)
        self._bands = np.ones((76, 32), np.float32)
        self._heard = np.zeros((16, 96), np.float32)
        self._steps = 0

    def hear(self, block) -> tuple[object, float]:
        """What the last 0.8 s sound like, and how sure "Hey Jarvis" was said."""
        np = self._np
        sound = np.concatenate([self._sound, block.astype(np.float32)])
        self._sound = sound[-480:]
        bands = self._spectrum(sound[None]).reshape(-1, 32) / 10 + 2
        self._bands = np.concatenate([self._bands, bands])[-76:]
        likeness = self._embed(self._bands[None, :, :, None]).reshape(96)
        self._heard = np.concatenate([self._heard[1:], likeness[None]])
        self._steps += 1
        if self._hey is None or self._steps <= 5:  # the first ones are guesses
            return likeness, 0.0
        return likeness, float(self._hey(self._heard[None]).ravel()[0])


def _even(steps):
    """Loudness and the microphone's colour taken out, so that angles compare."""
    import numpy as np

    steps = np.asarray(steps, np.float32)
    steps = steps - steps.mean(axis=1, keepdims=True)
    return steps / np.maximum(np.linalg.norm(steps, axis=1, keepdims=True), 1e-6)


def _distance(example, heard) -> float:
    """How far the end of `heard` is from the example, said faster or slower."""
    cost = 1 - example @ heard.T
    before = [(float(c), 1) for c in cost[0]]  # it may begin at any moment
    for row in cost[1:]:
        now: list[tuple[float, int]] = []
        for at, c in enumerate(row):
            ways = [before[at]]
            if at:
                ways += [before[at - 1], now[at - 1]]
            total, length = min(ways, key=lambda way: way[0] / way[1])
            now.append((total + float(c), length + 1))
        before = now
    total, length = before[-1]
    return total / length


class OwnWords:
    """Three recordings of the words. Measured with synthetic voices: the same
    words are 0.03 to 0.09 away, other words of the same voice 0.10 and more."""

    # Between what one voice varies by and what other words are away.
    _NEAR, _FAR = 0.095, 0.11

    def __init__(self, examples: list) -> None:
        self.examples = examples
        apart = [
            _distance(a, b) for a in examples for b in examples if a is not b
        ] or [0.0]
        self.spread = max(apart)
        self._limit = min(max(self.spread * 1.25, self._NEAR), self._FAR)
        self._last: deque = deque(maxlen=max(len(e) for e in examples) + 8)

    def limit(self, threshold: float) -> float:
        """0.5, the middle, takes it as measured; a lower one hears more."""
        return self._limit * (1.5 - threshold)

    def hear(self, likeness) -> float:
        import numpy as np

        self._last.append(_even(likeness[None])[0])
        heard = np.stack(self._last)
        near = sorted(_distance(example, heard) for example in self.examples)
        return sum(near[:2]) / len(near[:2])

    def clear(self) -> None:
        self._last.clear()

    @staticmethod
    def _file() -> Path:
        return _folder() / "own_words.npz"

    def save(self) -> None:
        import numpy as np

        self._file().parent.mkdir(parents=True, exist_ok=True)
        part = self._file().with_suffix(".part")
        with part.open("wb") as file:
            np.savez(file, *self.examples)
        os.replace(part, self._file())

    @classmethod
    def load(cls) -> OwnWords | None:
        import numpy as np

        try:
            with np.load(cls._file(), allow_pickle=False) as stored:
                examples = [stored[name] for name in stored.files]
            right = examples and all(e.ndim == 2 and e.shape[1] == 96 for e in examples)
            return cls(examples) if right else None
        except (OSError, ValueError, KeyError, EOFError):
            return None

    @classmethod
    def recorded(cls) -> bool:
        return cls._file().is_file()

    @classmethod
    def forget(cls) -> None:
        cls._file().unlink(missing_ok=True)


# ── recording and trying, from the settings ──────────────────────────────────


class Problem(Exception):
    """What the person should do. The text is translated by the settings."""


NO_SOUND = "The microphone gives no sound. Check that it is on and chosen above."
NO_WORDS = "I heard no speech. Come closer to the microphone and try again."
FEWER = "I heard the words fewer than three times. Try again, with a pause after each."
DIFFERENT = "The three times sounded too different. Say the same words in the same way."


def _blocks(seconds: float) -> Iterable:
    """The chosen microphone, 80 ms at a time."""
    import sounddevice as sd

    from core import audio_devices
    from memory.config_manager import get_input_device

    heard: queue.Queue = queue.Queue()

    def listen(device):
        return sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=STEP,
            device=device,
            callback=lambda sound, *_: heard.put(sound[:, 0].copy()),
        )

    try:
        chosen = audio_devices.resolve(get_input_device(), "input")
        try:
            stream = listen(chosen)
        except Exception:
            if chosen is None:
                raise
            stream = listen(None)
        with stream:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                yield heard.get(timeout=3)
    except (queue.Empty, sd.PortAudioError) as exc:
        raise Problem(NO_SOUND) from exc


class _Speech:
    """Finds where somebody speaks, by loudness against the quiet of the room."""

    _PAUSE = 5  # steps of silence that end the words

    def __init__(self) -> None:
        self._loud: list[float] = []
        self._begin: int | None = None
        self.peak = 0

    def hear(self, block) -> tuple[int, int] | None:
        """The first and the last step of words that have just ended."""
        import numpy as np

        self.peak = max(self.peak, int(np.abs(block.astype(np.int32)).max()))
        self._loud.append(float(np.sqrt(np.mean(block.astype(np.float32) ** 2))))
        quiet = float(np.percentile(self._loud, 10))
        at, limit = len(self._loud) - 1, max(quiet * 2.5, 40.0)
        if self._loud[-1] > limit:
            if self._begin is None:
                self._begin = at
            self._end = at
            return None
        if self._begin is None or at - self._end < self._PAUSE:
            return None
        begin, self._begin = self._begin, None
        return begin, self._end


def record_own_words(blocks: Iterable | None = None) -> OwnWords:
    """Listen until the words were said three times. Raises Problem."""
    ear, speech = Ear(hey=False), _Speech()
    heard: list = []
    examples: list = []
    trying.set()
    try:
        for block in blocks if blocks is not None else _blocks(20):
            heard.append(ear.hear(block)[0])
            said = speech.hear(block)
            # Shorter is a click or a cough, longer a conversation.
            if said is None or not 3 <= said[1] - said[0] + 1 <= 30:
                continue
            # The models look 0.8 s back, so the end of the words lies later.
            examples.append(_even(heard[said[0] + 2 : said[1] + 5]))
            if len(examples) == 3:
                break
    finally:
        trying.clear()
    if speech.peak <= 2:
        raise Problem(NO_SOUND)
    if not examples:
        raise Problem(NO_WORDS)
    if len(examples) < 3:
        raise Problem(FEWER)
    own = OwnWords(examples)
    if own.spread > 0.13:
        raise Problem(DIFFERENT)
    own.save()
    return own


def try_words(words: str, threshold: float, blocks: Iterable | None = None) -> str:
    """Listen for 8 s: "heard", "missed" (speech, but not the words)."""
    ears, speech = Ears(words), _Speech()
    trying.set()
    try:
        spoke = False
        for block in blocks if blocks is not None else _blocks(8):
            if ears.hear(block, threshold):
                return "heard"
            spoke = speech.hear(block) is not None or spoke
    finally:
        trying.clear()
    if speech.peak <= 2:
        raise Problem(NO_SOUND)
    if not spoke:
        raise Problem(NO_WORDS)
    return "missed"


class Ears:
    """Listens for "Hey Jarvis", for the person's own words, or for both."""

    def __init__(self, words: str) -> None:
        self._own = OwnWords.load() if words != "hey" else None
        # Without a recording there is nothing else to listen for.
        self._hey = words != "own" or self._own is None
        self._ear = Ear(self._hey)

    def hear(self, block, threshold: float) -> bool:
        likeness, sure = self._ear.hear(block)
        if self._hey and sure >= threshold:
            return True
        return self._own is not None and (
            self._own.hear(likeness) <= self._own.limit(threshold)
        )

    def clear(self) -> None:
        self._ear.clear()
        if self._own is not None:
            self._own.clear()


# ── while JARVIS sleeps ──────────────────────────────────────────────────────


class WakeWordDetector:
    """Takes sound from the microphone's thread by feed() and calls on_detect()
    from a thread of its own."""

    def __init__(
        self,
        on_detect: Callable[[], None],
        threshold: float = DEFAULT_THRESHOLD,
        logger: Callable[[str], None] = print,
        notify: Callable[[str], None] | None = None,
        words: str = "hey",
    ):
        self._on_detect = on_detect
        self._threshold = self._validate_threshold(threshold)
        self._words = words
        self._cooldown_seconds = 2.0
        self._last_detection = 0.0
        self._logger = logger
        self._notify = notify or (lambda _msg: None)
        self._queue: queue.Queue = queue.Queue(maxsize=50)
        self._thread: threading.Thread | None = None
        self._running = False

    @staticmethod
    def _validate_threshold(value: float) -> float:
        value = float(value)
        if not 0.1 <= value <= 0.95:
            raise ValueError("Wake word threshold must be between 0.10 and 0.95")
        return value

    @property
    def threshold(self) -> float:
        return self._threshold

    def set_threshold(self, value: float) -> None:
        self._threshold = self._validate_threshold(value)

    @property
    def ready(self) -> bool:
        return self._running

    def start(self) -> bool:
        """Load the models and listen. Returns whether it listens; never raises."""
        if self._running:
            return True
        if self._thread is not None and self._thread.is_alive():
            self._logger("Wake word: the previous thread is still stopping.")
            return False
        try:
            ears = Ears(self._words)
        except Exception as exc:
            self._logger(f"Wake word: could not load the models: {exc}")
            return False
        self._drain()
        self._running = True
        self._thread = threading.Thread(
            target=self._loop, args=(ears,), daemon=True, name="WakeWordThread"
        )
        self._thread.start()
        self._logger("Wake word: listening.")
        return True

    def stop(self) -> None:
        self._running = False
        self._put(None)
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)
            if thread.is_alive():
                self._logger("Wake word: the thread is still stopping.")
                return
        self._thread = None
        self._drain()

    def feed(self, frame_int16) -> None:
        """Called from the microphone's thread, so it must never wait."""
        if self._running:
            many = getattr(frame_int16, "ndim", 1) > 1
            self._put((frame_int16[:, 0] if many else frame_int16).copy())

    def _put(self, block) -> None:
        for _ in range(2):
            try:
                self._queue.put_nowait(block)
                return
            except queue.Full:  # fresh sound is worth more than old
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass

    def _loop(self, ears) -> None:
        import numpy as np

        rest = np.zeros(0, np.int16)
        fed_at = time.monotonic()
        while self._running:
            block = self._queue.get()
            if block is None or not self._running:
                break
            now = time.monotonic()
            if now - fed_at > 1.0:  # it was awake meanwhile: old sound is over
                rest = rest[:0]
                ears.clear()
            fed_at = now
            rest = np.concatenate([rest, np.asarray(block, np.int16)])
            while len(rest) >= STEP:
                step, rest = rest[:STEP], rest[STEP:]
                try:
                    heard = ears.hear(step, self._threshold)
                except Exception as exc:
                    self._logger(f"Wake word: {type(exc).__name__}: {exc}")
                    self._running = False  # the core sees it and stays awake
                    self._notify("The wake word stopped. Switch it on again.")
                    return
                if heard and now - self._last_detection >= self._cooldown_seconds:
                    self._last_detection = now
                    self._drain()
                    ears.clear()
                    rest = rest[:0]
                    try:
                        self._on_detect()
                    except Exception as exc:
                        self._logger(f"Wake word: on_detect failed: {exc}")

    def _drain(self) -> None:
        try:
            while True:
                self._queue.get_nowait()
        except queue.Empty:
            pass
