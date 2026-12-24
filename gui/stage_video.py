"""A video on the stage, see gui.stage. Sound may come as a stream of its own."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from core.qt.QtCore import Qt, QTimer, QUrl
from core.qt.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
from core.qt.QtMultimediaWidgets import QVideoWidget
from core.qt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from jarvis_core.setting import _t

DRIFT = 300  # ms between picture and sound that can be heard


def clock(milliseconds: int) -> str:
    minutes, seconds = divmod(max(0, milliseconds) // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return (
        f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"
    )


class Video(QWidget):
    def __init__(self, sound: Callable[[bool], None], gone: Callable[[], None]):
        super().__init__()
        self._sound, self._gone = sound, gone
        self.on = False  # read by other threads
        self._split = False
        self._heard = False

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

        self._pause, self._mute = QPushButton(), QPushButton()
        self._pause.clicked.connect(self._press_pause)
        self._mute.clicked.connect(lambda: self.mute(self._heard))
        self._line = QSlider(Qt.Orientation.Horizontal)
        self._line.sliderReleased.connect(lambda: self._go_to(self._line.value()))
        self._time = QLabel()
        self._time.setObjectName("soft")
        bar = QHBoxLayout()
        bar.setContentsMargins(12, 8, 12, 12)
        bar.setSpacing(10)
        bar.addWidget(self._pause)
        bar.addWidget(self._line, 1)
        bar.addWidget(self._time)
        bar.addWidget(self._mute)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(picture, 1)
        layout.addLayout(bar)

    def play(self, source: str, muted: bool, audio: str) -> None:
        url = QUrl.fromLocalFile(source) if Path(source).exists() else QUrl(source)
        self._split = bool(audio)
        self._line.setRange(0, 0)
        self._moved(0)
        self._player.setSource(url)
        self._voice.setSource(QUrl(audio))
        self.on = True
        self.mute(muted)
        self._player.play()
        if self._split:
            self._voice.play()
            self._together.start()

    def stop(self) -> None:
        if not self.on:
            return
        self.on = False
        self._together.stop()
        for player in (self._player, self._voice):
            player.stop()
            player.setSource(QUrl())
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
        playing = self._playing()
        for player in (self._player, *((self._voice,) if self._split else ())):
            player.pause() if playing else player.play()

    def _label(self, *_state) -> None:
        self._pause.setText(_t("Pause") if self._playing() else _t("Play"))
        self._mute.setText(
            _t("Turn the sound off") if self._heard else _t("Turn the sound on")
        )

    def _length(self, duration: int) -> None:
        self._line.setRange(0, max(0, duration))

    def _moved(self, position: int) -> None:
        if not self._line.isSliderDown():
            self._line.setValue(position)
        self._time.setText(f"{clock(position)} / {clock(self._player.duration())}")

    def _go_to(self, position: int) -> None:
        self._player.setPosition(position)
        if self._split:
            self._voice.setPosition(position)

    def _keep_together(self) -> None:
        """Two players buffer on their own and drift apart."""
        if self._playing():
            position = self._player.position()
            if abs(self._voice.position() - position) > DRIFT:
                self._voice.setPosition(position)

    def _new_output(self) -> None:
        for output in self._outputs:
            output.setDevice(QMediaDevices.defaultAudioOutput())

    def _failed(self, *_error) -> None:
        print(f"[Video] could not be played: {self._player.errorString()}")
        self.stop()
