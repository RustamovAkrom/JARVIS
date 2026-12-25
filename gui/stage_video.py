"""A video on the stage, see gui.stage. Sound may come as a stream of its own."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from core import streamed
from core.qt.QtCore import Qt, QTimer, QUrl
from core.qt.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
from core.qt.QtMultimediaWidgets import QVideoWidget
from core.qt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSlider,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from gui.stage_look import StageLook, Tool
from jarvis_core.setting import _t

DRIFT = 300  # ms between picture and sound that can be heard
STEP = 10_000  # ms that one press goes on or back
PATIENCE = 8000  # ms for both to have something, then whatever is there starts


def clock(milliseconds: int) -> str:
    minutes, seconds = divmod(max(0, milliseconds) // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return (
        f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"
    )


class Video(QWidget):
    def __init__(
        self,
        sound: Callable[[bool], None],
        gone: Callable[[], None],
        look: StageLook | None = None,
    ):
        super().__init__()
        self._sound, self._gone = sound, gone
        self.on = False  # read by other threads
        self._split = False
        self._heard = False
        self._here = streamed.Here()
        self._waiting = False  # for both to have something to play
        self._apart = False  # already at the last look

        picture = QVideoWidget()
        picture.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._player, self._voice = QMediaPlayer(self), QMediaPlayer(self)
        self._outputs = (QAudioOutput(self), QAudioOutput(self))
        self._player.setVideoOutput(picture)
        self._player.setAudioOutput(self._outputs[0])
        self._voice.setAudioOutput(self._outputs[1])
        self._player.errorOccurred.connect(self._failed)
        self._player.playbackStateChanged.connect(self._label)
        self._player.durationChanged.connect(self._length)
        self._player.positionChanged.connect(self._moved)
        # A headset plugged in while a video runs becomes the output.
        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(self._new_output)
        self._together = QTimer(self)
        self._together.setInterval(1000)
        self._together.timeout.connect(self._keep_together)

        self._patience = QTimer(self)
        self._patience.setSingleShot(True)
        self._patience.timeout.connect(self._begin)
        self._look, self._jumped = QTimer(self), False
        self._look.setInterval(150)
        self._look.timeout.connect(self._ready)

        look = look or StageLook.now()
        self._pause = Tool("play", _t("Play"), look)
        self._mute = Tool("silent", _t("Turn the sound on"), look)
        back = Tool("back", _t("10 seconds back"), look)
        on = Tool("on", _t("10 seconds on"), look)
        back.clicked.connect(lambda: self._skip(-STEP))
        on.clicked.connect(lambda: self._skip(STEP))
        self._pause.clicked.connect(self._press_pause)
        self._mute.clicked.connect(lambda: self.mute(self._heard))
        self._line = QSlider(Qt.Orientation.Horizontal)
        self._line.sliderReleased.connect(lambda: self._go_to(self._line.value()))
        self._time = QLabel()
        self._time.setObjectName("soft")
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 6, 6, 2)
        bar.setSpacing(4)
        for tool in (back, self._pause, on):
            tool.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the keys go to the video
            bar.addWidget(tool)
        self._mute.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._line.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        bar.addSpacing(8)
        bar.addWidget(self._line, 1)
        bar.addSpacing(8)
        bar.addWidget(self._time)
        bar.addWidget(self._mute)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(picture, 1)
        layout.addLayout(bar)

    def play(self, source: str, muted: bool, audio: str) -> None:
        self._let_go()
        self._split = bool(audio)
        self._line.setRange(0, 0)
        self._moved(0)
        self.on = True
        self.mute(muted)
        self._give(self._player, source)
        if self._split:
            self._give(self._voice, audio)
            # Both read ahead while they stand; then they start as one.
            self._player.pause()
            self._voice.pause()
            self._wait_for_both()
        else:
            self._player.play()

    def _give(self, player: QMediaPlayer, source: str) -> None:
        here = Path(source).exists()
        url = QUrl.fromLocalFile(source) if here else QUrl(self._here.give(source))
        player.setSource(url)

    def _wait_for_both(self, jumped: bool = False) -> None:
        self._waiting, self._jumped = True, jumped
        self._together.stop()
        self._patience.start(PATIENCE)
        self._look.start()

    def _ready(self) -> None:
        """A player that stands does not tell when it has loaded after a jump;
        then it counts that its data is here."""
        full = QMediaPlayer.MediaStatus.BufferedMedia
        loaded = self._jumped or all(
            player.mediaStatus() == full for player in (self._player, self._voice)
        )
        if loaded and self._here.ready():
            self._begin()

    def _begin(self) -> None:
        if not self._waiting:
            return
        self._waiting = self._apart = False
        self._patience.stop()
        self._look.stop()
        self._player.play()
        self._voice.play()
        self._together.start()

    def _let_go(self) -> None:
        # First: a player waits for its thread, which may wait for data.
        self._here.close()
        for player in (self._player, self._voice):
            player.stop()
            player.setSource(QUrl())

    def stop(self) -> None:
        if not self.on:
            return
        self.on = False
        self._waiting = False
        self._patience.stop()
        self._look.stop()
        self._together.stop()
        self._let_go()
        self._tell_sound(False)
        self._gone()

    def mute(self, muted: bool) -> None:
        for output in self._outputs:
            output.setMuted(muted)
        self._tell_sound(self.on and not muted)
        self._label()

    def _tell_sound(self, heard: bool) -> None:
        if heard != self._heard:
            self._heard = heard
            self._sound(heard)

    def _playing(self) -> bool:
        return self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def _press_pause(self) -> None:
        if self._waiting:
            return self._begin()
        playing = self._playing()
        for player in (self._player, *((self._voice,) if self._split else ())):
            player.pause() if playing else player.play()

    def _label(self, *_state) -> None:
        on, heard = self._playing(), self._heard
        self._pause.shows("pause" if on else "play", _t("Pause") if on else _t("Play"))
        self._mute.shows(
            "sound" if heard else "silent",
            _t("Turn the sound off") if heard else _t("Turn the sound on"),
        )

    def _skip(self, by: int) -> None:
        end = max(0, self._player.duration() - 1000)
        self._go_to(min(end, max(0, self._player.position() + by)))

    def press(self, key: int) -> None:
        if key == Qt.Key.Key_Space:
            self._press_pause()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._skip(STEP if key == Qt.Key.Key_Right else -STEP)
        elif key == Qt.Key.Key_M:
            self.mute(self._heard)

    def _length(self, duration: int) -> None:
        self._line.setRange(0, max(0, duration))

    def _moved(self, position: int) -> None:
        if not self._line.isSliderDown():
            self._line.setValue(position)
        length = self._player.duration()
        self._time.setText(
            f"{clock(position)} / {clock(length)}" if length > 0 else _t("Loading…")
        )

    def _go_to(self, position: int) -> None:
        going = self._playing() or self._waiting
        for player in (self._player, *((self._voice,) if self._split else ())):
            if self._split and going:
                player.pause()
            player.setPosition(position)
        if self._split and going:
            self._wait_for_both(jumped=True)

    def _keep_together(self) -> None:
        """Two players buffer on their own and drift apart."""
        if self._playing():
            position = self._player.position()
            apart = abs(self._voice.position() - position) > DRIFT
            # Once may be a wrong moment to look; a jump can be heard.
            if apart and self._apart:
                self._voice.setPosition(position)
                apart = False
            self._apart = apart

    def _new_output(self) -> None:
        for output in self._outputs:
            output.setDevice(QMediaDevices.defaultAudioOutput())

    def _failed(self, *_error) -> None:
        print(f"[Video] could not be played: {self._player.errorString()}")
        self.stop()
