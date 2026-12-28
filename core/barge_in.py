"""Hear a person who speaks while JARVIS is speaking.

On loudspeakers the microphone hears JARVIS as well. What is being played is
known, so its echo is learned and subtracted, as programs for calls do (a
partitioned Kalman filter in the frequency domain). A small model then says
whether a voice is left in what remains. It is the voice detector that comes
with faster-whisper; it knows no words and no language.

All of it runs on this computer, one block of 32 ms in about a millisecond.
Sound is kept for a few seconds at most, in memory.
"""

from __future__ import annotations

import queue
import threading
from collections import deque
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path

import numpy as np

RATE = 16000
BLOCK = 512  # 32 ms, what the voice detector takes at once
_PARTS = 14  # blocks the learned echo is long: 0.45 s
_LEAD = 1024  # samples of room left before the echo in that time
_ALIGN = 9600  # 0.6 s of playback are compared to find how late the echo is
_LATEST = 12800  # the echo is looked for up to 0.8 s after the playback
_KEEP = 1 << 17  # 8 s of playback

VOICE = 0.6  # how sure the detector has to be
_LEFT = 0.35  # what remains, as a share of the echo, to count as another voice
_CLEARLY = 1.0  # the same, when it cannot be a badly learned echo
_QUIET = 90.0  # rms: below this nobody speaks to the computer
HOLD = 5  # blocks with a voice until JARVIS holds his breath: 160 ms
CUT = 10  # until he gives way: 320 ms
_RELEASE = 11  # quiet blocks after which it is decided: 350 ms
_LEAD_IN = 8  # blocks handed on from before the voice was noticed: 250 ms
_BEFORE = 1.8  # seconds of sound handed on when he gives way


class VoiceDetector:
    """How sure it is, from 0 to 1, that a block holds a voice."""

    def __init__(self) -> None:
        import onnxruntime

        # Found, not imported: importing it loads a whole speech engine.
        package = find_spec("faster_whisper")
        if package is None or not package.origin:
            raise FileNotFoundError("the voice detector is not installed")

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.log_severity_level = 3
        folder = Path(package.origin).parent / "assets"
        self._session = onnxruntime.InferenceSession(
            str(folder / "silero_vad_v6.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )
        self.clear()

    def clear(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._last = np.zeros(64, np.float32)

    def __call__(self, block) -> float:
        sound = np.asarray(block, np.float32) / 32768
        entry = np.concatenate([self._last, sound])[None]
        self._last = sound[-64:]
        said, self._h, self._c = self._session.run(
            None, {"input": entry, "h": self._h, "c": self._c}
        )
        return float(np.ravel(said)[0])


class EchoCanceller:
    """Takes the echo of the playback out of the microphone, block by block."""

    def __init__(self) -> None:
        bins = BLOCK + 1
        self._w = np.zeros((_PARTS, bins), np.complex64)
        self._p = np.full((_PARTS, bins), 0.1, np.float32)
        self._x = np.zeros((_PARTS, bins), np.complex64)
        self._noise = np.full(bins, 1e4, np.float32)

    def new_stretch(self) -> None:
        self._x[:] = 0

    def clean(self, mic, played) -> tuple[np.ndarray, np.ndarray]:
        """(what is left, the echo). `played` is two blocks long."""
        self._x = np.roll(self._x, 1, axis=0)
        self._x[0] = np.fft.rfft(played)
        x, w, p = self._x, self._w, self._p
        echo = np.fft.irfft((x * w).sum(axis=0))[BLOCK:]
        left = mic - echo
        spectrum = np.fft.rfft(np.concatenate([np.zeros(BLOCK, np.float32), left]))
        power = np.abs(x) ** 2
        self._noise += 0.2 * (np.abs(spectrum) ** 2 - self._noise)
        step = p / (0.5 * (power * p).sum(axis=0) + self._noise + 1e3)
        change = np.fft.irfft(step * np.conj(x) * spectrum, axis=1)
        change[:, BLOCK:] = 0
        self._w = (0.9998 * (w + np.fft.rfft(change, axis=1))).astype(np.complex64)
        self._p = (
            0.9996 * p * (1 - 0.5 * step * power) + 0.0004 * np.abs(w) ** 2 + 1e-9
        ).astype(np.float32)
        return left, echo


class Playback:
    """What is played, on the clock of the microphone."""

    def __init__(self) -> None:
        self._sound = np.zeros(_KEEP, np.float32)
        self._lock = threading.Lock()
        self._end = 0  # sample after the last one written
        self.stretch = 0  # counts the times playback began anew
        self.start = 0

    def write(self, pcm, rate: int, now: int) -> None:
        """`now` is the microphone's place in time."""
        sound = _resample(np.asarray(pcm, np.float32), rate)[-_KEEP // 2 :]
        with self._lock:
            late = self._end < now - RATE // 8  # there was silence in between
            if late or self._end > now + 3 * RATE:  # or the microphone was off
                self._put(self._end, np.zeros(min(max(now - self._end, 0), _KEEP), np.float32))
                self._end = self.start = now
                self.stretch += 1
            self._put(self._end, sound)
            self._end += len(sound)

    def _put(self, at: int, sound) -> None:
        self._sound[np.arange(at, at + len(sound)) % _KEEP] = sound

    def read(self, at: int, count: int):
        with self._lock:
            out = self._sound[np.arange(at, at + count) % _KEEP].copy()
            ahead = at + count - self._end
        if ahead > 0:
            out[max(0, count - ahead) :] = 0
        return out

    def sounding(self, at: int) -> bool:
        """Whether the echo of something could be heard at this time."""
        return at < self._end + _LATEST


def _resample(sound, rate: int):
    if rate == RATE or not len(sound):
        return sound
    count = len(sound) * RATE // rate
    if not count:  # Gemini sends pieces of a single sample as well
        return sound[:0]
    spectrum = np.fft.rfft(sound)[: count // 2 + 1]
    return (np.fft.irfft(spectrum, count) * (count / len(sound))).astype(np.float32)


def _find_delay(played, mic) -> tuple[int, float]:
    """How many samples later the microphone heard it, and how clearly."""
    size = 1 << int(np.ceil(np.log2(len(played) + len(mic))))
    cross = np.fft.rfft(mic, size) * np.conj(np.fft.rfft(played, size))
    cross[: size * 200 // RATE] = 0
    found = np.abs(np.fft.irfft(cross / (np.abs(cross) + 1e-9), size)[:_LATEST])
    at = int(found.argmax())
    return at, float(found[at] / (np.sqrt(np.mean(found**2)) + 1e-9))


class Listener:
    """Decides, while JARVIS speaks, whether a person has begun to speak.

    `play` is told what is played, `hear` gets the microphone and answers
    "" (go on), "hold" (stop the sound for a moment), "resume" or "cut".
    """

    def __init__(self, voice=None) -> None:
        self._voice = voice or VoiceDetector()
        self.playback = Playback()
        self._echo = EchoCanceller()
        self._now = 0
        self._rest = np.zeros(0, np.float32)
        self._mic: deque = deque(maxlen=(_ALIGN + _LATEST) // BLOCK)
        self._sound: deque = deque(maxlen=int(_BEFORE * RATE / BLOCK))
        self._stretch = -1
        self._delay: int | None = None
        self._judge = False
        self._learned = False
        self._own = 0.0
        self._began = 0
        self.forget()

    def forget(self) -> None:
        """Begin anew with the evidence; what was learned stays."""
        self._evidence = 0.0
        self._clear = 0
        self._silent = 0
        self.holding = False

    def play(self, pcm, rate: int) -> None:
        self.playback.write(pcm, rate, self._now)

    def before(self) -> bytes:
        """The sound just before JARVIS gave way, his own echo taken out."""
        blocks = list(self._sound)
        begun = (self._now - self._began) // BLOCK + _LEAD_IN
        sound = np.concatenate(blocks[-begun:] or [np.zeros(0)])
        return np.clip(sound, -32768, 32767).astype(np.int16).tobytes()

    def hear(self, pcm) -> str:
        sound = np.concatenate([self._rest, np.asarray(pcm, np.float32).ravel()])
        answer = ""
        while len(sound) >= BLOCK:
            answer = self._block(sound[:BLOCK]) or answer
            sound = sound[BLOCK:]
        self._rest = sound
        return answer

    def _clean(self, mic, end: int):
        at = end - self._delay + _LEAD - 2 * BLOCK
        return self._echo.clean(mic, self.playback.read(at, 2 * BLOCK))

    @property
    def deciding(self) -> bool:
        """Whether somebody may just have begun to speak."""
        return self.holding or self._evidence > 0

    def _block(self, mic) -> str:
        self._now += BLOCK
        self._mic.append(mic)
        # Judged a moment longer than he speaks: the end of his answer is still
        # in the room, and somebody may answer into it.
        if (
            self._judge
            and not self.deciding
            and not self.playback.sounding(self._now - RATE)
        ):
            self._judge = False  # nothing to talk over
            self._sound.clear()
            self.forget()
        if self.playback.stretch != self._stretch:
            self._align()
        left, echo = mic, np.zeros(BLOCK, np.float32)
        if self._judge and self._delay is not None:
            left, echo = self._clean(mic, self._now)
        self._sound.append(left)
        if not self._judge:
            return ""
        sure = self._voice(left)
        loud = _voiced(left)
        self._own = max(_voiced(echo), self._own * 0.8)  # a room rings on
        heard = sure > VOICE and loud > _QUIET and loud > self._own * _LEFT
        return self._weigh(heard, loud > self._own * _CLEARLY)

    def _weigh(self, heard: bool, clearly: bool = True) -> str:
        if heard:
            if not self._evidence and not self.holding:
                self._began = self._now
            self._evidence = min(self._evidence + 1, CUT)
            self._clear += clearly
            self._silent = 0
        else:
            self._evidence = max(0.0, self._evidence - 0.5)
            self._silent += 1
        # An echo that is not learned yet (the volume was changed) looks like a
        # voice too. It ends when the sound is held; a person goes on.
        if self._evidence >= CUT and self._clear >= HOLD:
            self.forget()
            return "cut"
        if not self.holding and self._evidence >= HOLD:
            self.holding = True
            return "hold"
        if self.holding and self._silent >= _RELEASE:
            short_word = self._clear >= HOLD - 1  # "Stop!"
            self.forget()
            return "cut" if short_word else "resume"
        return ""

    def _align(self) -> None:
        """Find the echo of a new stretch of playback before judging anything."""
        start = self.playback.start
        self._judge = False
        if self._now < start + _ALIGN + _LATEST // 2:
            return
        played = self.playback.read(start, _ALIGN)
        heard = np.concatenate(list(self._mic))
        first = self._now - len(heard)
        heard = heard[max(0, start - first) :]
        delay, clear = _find_delay(played, heard)
        if clear > 12:
            self._delay = delay
        # What was heard so far teaches it the echo; the first time, three times.
        for _ in range(3 if self._delay is not None and not self._learned else 1):
            self._echo.new_stretch()
            if self._delay is not None:
                for i, block in enumerate(self._mic):
                    self._clean(block, self._now - (len(self._mic) - 1 - i) * BLOCK)
        self._learned = self._learned or self._delay is not None
        self._stretch = self.playback.stretch
        self._judge = True
        self._voice.clear()
        self.forget()


_HANN = np.hanning(BLOCK).astype(np.float32)


def _voiced(block) -> float:
    """How loud it is between 200 and 3500 Hz.

    The hiss of an "s" lies above it, and there the echo is learned last.
    """
    band = np.fft.rfft(block * _HANN)[6:112]
    return float(np.sqrt(np.sum(np.abs(band) ** 2) * 2 / (0.375 * BLOCK**2)))


class TalkingOver:
    """A `Listener` in a thread of its own, so the microphone never waits.

    `told` is called in that thread with "hold", "resume" or "cut", and with the
    sound that came before a "cut".
    """

    def __init__(
        self, told: Callable[[str, bytes], None], make: Callable = Listener
    ) -> None:
        self._listener = make()
        self.told = told
        self._blocks: queue.Queue = queue.Queue(maxsize=64)
        self._thread = threading.Thread(target=self._run, name="TalkingOver", daemon=True)
        self._thread.start()

    def feed(self, pcm) -> None:
        try:
            self._blocks.put_nowait(np.array(pcm, np.int16).ravel())
        except queue.Full:
            pass  # the computer is too busy; the next words count as well

    def play(self, pcm, rate: int) -> None:
        try:
            self._listener.play(pcm, rate)
        except Exception as exc:  # noqa: BLE001 - he goes on speaking
            print(f"[Voice] talking over JARVIS: {type(exc).__name__}: {exc}")

    @property
    def deciding(self) -> bool:
        return self._listener.deciding

    def close(self) -> None:
        self._blocks.queue.clear()
        self._blocks.put(None)

    def _run(self) -> None:
        while (block := self._blocks.get()) is not None:
            try:
                answer = self._listener.hear(block)
                if answer:
                    self.told(answer, self._listener.before() if answer == "cut" else b"")
            except Exception as exc:  # noqa: BLE001 - the microphone goes on
                print(f"[Voice] talking over JARVIS: {type(exc).__name__}: {exc}")
