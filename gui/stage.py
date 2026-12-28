"""The window for what the core draws itself: boards, camera, video, pictures.

The new interface draws in its own process, but plugins with a board of their
own and the video player need a Qt surface. This is that surface: a window that
looks like the other ones (ADR-037), can be moved and pulled larger, appears when
there is something in it, and hides when the last thing is gone.

Plugins know the middle of the old window by the names `_hud_cam_stack`,
`_cam_stream_sig`, `_cam_frame_sig` and so on. `Stage` has the same names, and
`jarvis_core.display.Door` hands them out, so a plugin works in both without a change.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from core.qt.QtCore import QEvent, QSize, Qt, QTimer, Signal
from core.qt.QtGui import QPixmap
from core.qt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from core.system.window_frame import soften
from gui.stage_look import StageLook, Tool
from jarvis_core.setting import _t

EDGE = 6  # px around the content, to pull the window larger or smaller


class _Picture(QLabel):
    """A picture as large as its place allows, never distorted."""

    def __init__(self) -> None:
        super().__init__()
        self._whole = QPixmap()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def show_bytes(self, data: bytes) -> bool:
        picture = QPixmap()
        if not picture.loadFromData(data):
            return False
        self._whole = picture
        self._fit()
        return True

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        if self._whole.isNull() or self.width() < 2 or self.height() < 2:
            return
        ratio = self.devicePixelRatioF()
        room = QSize(int(self.width() * ratio), int(self.height() * ratio))
        shown = self._whole.scaled(
            room,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        shown.setDevicePixelRatio(ratio)
        self.setPixmap(shown)


class _Pages(QStackedWidget):
    """Pages, and the boards that plugins lay over them. Tells when one of
    either comes or goes, also while the window itself is hidden."""

    changed = Signal()

    def childEvent(self, event) -> None:
        super().childEvent(event)
        child = event.child()
        if event.type() == QEvent.Type.ChildAdded and child.isWidgetType():
            child.installEventFilter(self)

    def eventFilter(self, _watched, event) -> bool:
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.changed.emit()
        return False

    def boards(self) -> list[QWidget]:
        pages = [self.widget(i) for i in range(self.count())]
        found = self.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        )
        return [one for one in found if one not in pages and one.isVisibleTo(self)]


class _Bar(QWidget):
    """The top: what is shown, and the window is moved by it."""

    def __init__(self, stage: Stage, look: StageLook):
        super().__init__()
        self._stage = stage
        self.title = QLabel("JARVIS")
        self.title.setObjectName("title")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        # A long title must not make the window wide.
        self.title.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.pin = Tool("pin", _t("Keep above other windows"), look)
        self.pin.setCheckable(True)
        self.pin.toggled.connect(stage.keep_above)
        self.whole = Tool("whole", _t("Full screen"), look)
        self.whole.clicked.connect(stage.turn_whole)
        self.shut = Tool("close", _t("Close"), look)
        self.shut.clicked.connect(stage.clear)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 4, 4, 4)
        row.setSpacing(2)
        row.addWidget(self.title, 1)
        for tool in (self.pin, self.whole, self.shut):
            # Reached with Tab; the other keys belong to what is shown.
            tool.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            row.addWidget(tool)

    def mousePressEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not self._stage.isFullScreen()
        ):
            self._stage.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, _event) -> None:
        self._stage.turn_whole()


class Stage(QWidget):
    BOARDS, CAMERA, VIDEO, PICTURE, QUIZ = range(5)

    _cam_stream_sig = Signal(bool)
    _cam_frame_sig = Signal(bytes)

    def __init__(self, sound: Callable[[bool], None], tell: Callable[[str], None]):
        super().__init__()
        from gui.stage_quiz import Quiz

        self.setWindowTitle("JARVIS")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)  # the pointer shows where it can be pulled
        self.look = StageLook.now()
        # Somebody may be typing elsewhere.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumSize(420, 300)
        self.resize(self.look.px(1100), self.look.px(720))
        self._cam_stop = threading.Event()
        self._cam_preview_dismissed = threading.Event()
        self._cam_thread: threading.Thread | None = None

        self._hud_cam_stack = _Pages()
        self._camera, self._still = _Picture(), _Picture()
        self.video: Any = None  # QtMultimedia is loaded for the first video
        self._sound, self._video_place = sound, QVBoxLayout()
        self.quiz = Quiz(tell, self._page_done)
        self.bar = _Bar(self, self.look)
        self.windowTitleChanged.connect(self.bar.title.setText)
        video = QWidget()
        video.setLayout(self._video_place)
        self._video_place.setContentsMargins(0, 0, 0, 0)
        for page in (QWidget(), self._camera, video, self._still, self.quiz):
            self._hud_cam_stack.addWidget(page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        layout.setSpacing(EDGE)
        layout.addWidget(self.bar)
        layout.addWidget(self._hud_cam_stack, 1)
        self.setStyleSheet(self.look.sheet())

        self._hud_cam_stack.changed.connect(self._look_again)
        self._hud_cam_stack.currentChanged.connect(self._page_changed)
        self._cam_stream_sig.connect(self._camera_on)
        self._cam_frame_sig.connect(self._camera.show_bytes)
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.timeout.connect(self._show_or_hide)

    # -- the window itself -----------------------------------------------------
    def _wear(self) -> None:
        """The look that the person has chosen, which may have changed."""
        look = StageLook.now()
        if look != self.look:
            self.look = look
            self.setStyleSheet(look.sheet())
            for tool in self.findChildren(Tool):
                tool.wears(look)
        soften(int(self.winId()), look.rule)

    def keep_above(self, on: bool) -> None:
        self.winId()  # there is no handle before it was shown
        self.windowHandle().setFlag(Qt.WindowType.WindowStaysOnTopHint, on)

    def turn_whole(self) -> None:
        """All of the screen, or back."""
        whole = not self.isFullScreen()
        edge = 0 if whole else EDGE
        self.layout().setContentsMargins(edge, edge, edge, edge)
        self.showFullScreen() if whole else self.showNormal()

    def _sides(self, point) -> Qt.Edge:
        near, sides = EDGE + 2, Qt.Edge(0)
        if not self.isFullScreen():
            for close, side in (
                (point.x() < near, Qt.Edge.LeftEdge),
                (point.x() >= self.width() - near, Qt.Edge.RightEdge),
                (point.y() < near, Qt.Edge.TopEdge),
                (point.y() >= self.height() - near, Qt.Edge.BottomEdge),
            ):
                sides |= side if close else Qt.Edge(0)
        return sides

    def mouseMoveEvent(self, event) -> None:
        shape, sides = Qt.CursorShape, self._sides(event.position())
        level = bool(sides & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        upright = bool(sides & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        falling = sides in (
            Qt.Edge.LeftEdge | Qt.Edge.TopEdge,
            Qt.Edge.RightEdge | Qt.Edge.BottomEdge,
        )
        if level and upright:
            self.setCursor(shape.SizeFDiagCursor if falling else shape.SizeBDiagCursor)
        elif level or upright:
            self.setCursor(shape.SizeHorCursor if level else shape.SizeVerCursor)
        else:
            self.unsetCursor()

    def leaveEvent(self, _event) -> None:
        self.unsetCursor()

    def mousePressEvent(self, event) -> None:
        sides = self._sides(event.position())
        if sides and event.button() == Qt.MouseButton.LeftButton:
            self.windowHandle().startSystemResize(sides)

    def keyPressEvent(self, event) -> None:
        key, video = event.key(), self.video
        if key == Qt.Key.Key_Escape:
            self.turn_whole() if self.isFullScreen() else self.clear()
        elif key == Qt.Key.Key_F11:
            self.turn_whole()
        elif self._hud_cam_stack.currentIndex() == self.VIDEO and video is not None:
            video.press(key)

    # -- there is something to see, or not -----------------------------------
    def _look_again(self) -> None:
        self._later.start(0)

    def _show_or_hide(self) -> None:
        page = self._hud_cam_stack.currentIndex()
        if page == self.BOARDS and not self._hud_cam_stack.boards():
            self.hide()
        elif not self.isVisible():
            self._wear()
            self.setFocus()
            self.show()
            self.raise_()

    def _page_changed(self, page: int) -> None:
        if page != self.VIDEO:
            self._stop_video()
        if page != self.CAMERA:
            self._cam_stop.set()
        self._look_again()

    def take_away(self) -> None:
        """The video or picture goes; the boards of plugins stay."""
        self._stop_video()
        self._page_done()

    def _page_done(self) -> None:
        self._hud_cam_stack.setCurrentIndex(self.BOARDS)

    def _stop_video(self) -> None:
        if self.video is not None:
            self.video.stop()

    def _video_gone(self) -> None:
        if self._hud_cam_stack.currentIndex() == self.VIDEO:
            self._page_done()

    def clear(self) -> None:
        """Nothing is shown any more, and nothing plays or films for it."""
        if self._hud_cam_stack.currentIndex() == self.CAMERA:
            self._cam_preview_dismissed.set()
        self._cam_stop.set()
        self._stop_video()
        for board in self._hud_cam_stack.boards():
            getattr(board, "close_view", board.close)()
            board.hide()
        self._page_done()
        if self.isFullScreen():
            self.turn_whole()
        self.hide()

    def closeEvent(self, event) -> None:
        event.ignore()
        self.clear()

    # -- what is shown --------------------------------------------------------
    def show_picture(self, data: bytes, title: str) -> bool:
        if not self._still.show_bytes(data):
            return False
        self.setWindowTitle(title or "JARVIS")
        self._hud_cam_stack.setCurrentIndex(self.PICTURE)
        return True

    def show_video(self, source: str, title: str, muted: bool, audio: str) -> None:
        if self.video is None:
            from gui.stage_video import Video

            self.video = Video(self._sound, self._video_gone, self.look)
            self._video_place.addWidget(self.video)
        self.setWindowTitle(title or "JARVIS")
        self._hud_cam_stack.setCurrentIndex(self.VIDEO)
        self.video.play(source, muted, audio)

    def show_quiz(self, topic: str, questions: list, grade: Any) -> None:
        self.setWindowTitle(topic or "JARVIS")
        self.quiz.begin(topic, questions, grade)
        self._hud_cam_stack.setCurrentIndex(self.QUIZ)

    def hide_quiz(self) -> None:
        if self._hud_cam_stack.currentIndex() == self.QUIZ:
            self._page_done()

    def showing_picture(self) -> bool:
        return self._hud_cam_stack.currentIndex() == self.PICTURE

    # -- camera ---------------------------------------------------------------
    def _camera_on(self, on: bool) -> None:
        if on:
            self.setWindowTitle("JARVIS")
            self._hud_cam_stack.setCurrentIndex(self.CAMERA)
        elif self._hud_cam_stack.currentIndex() == self.CAMERA:
            self._page_done()

    def start_camera_stream(self) -> None:
        if self._cam_thread is not None and self._cam_thread.is_alive():
            return
        self._cam_stop.clear()
        self._cam_preview_dismissed.clear()
        self._cam_stream_sig.emit(True)
        self._cam_thread = threading.Thread(
            target=self._film, daemon=True, name="cam-stream"
        )
        self._cam_thread.start()

    def _film(self) -> None:
        import cv2

        from core.cameras import Camera, chosen

        # Shared with the other users of the camera, see core.cameras.
        camera = Camera(chosen())
        try:
            if not camera.open():
                print(f"[Camera] Stream unavailable: {camera.last_error}")
                return
            while not self._cam_stop.is_set():
                frame = camera.read()
                if frame is None:
                    self._cam_stop.wait(0.1)
                    continue
                ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    self._cam_frame_sig.emit(data.tobytes())
        except Exception as exc:
            print(f"[Camera] Stream error: {type(exc).__name__}: {exc}")
        finally:
            camera.close()
            self._cam_stream_sig.emit(False)
