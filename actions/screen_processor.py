"""
Screen & webcam capture for JARVIS vision.

Provides the two capture entry points main.py uses — `_capture_screen()` and
`_capture_camera()` — plus their helpers (compression, camera auto-detection,
config access). main.py grabs a frame here on demand, then injects it into the
main Gemini Live session; there is no separate vision session here.
"""

from __future__ import annotations

import io
import time

import numpy as np

from core.lazyimport import LazyModule, installed

# OpenCV is 224 ms and is only ever touched by the webcam path — see
# core/lazyimport.py. Screen capture, which is what this action does on almost
# every call, never reaches it. numpy above stays eager: main.py already
# imports it for audio, so it is in memory before this file is read.
_CV2 = installed("cv2")

cv2 = LazyModule("cv2")

try:
    import mss
    import mss.tools

    _MSS = True
except ImportError:
    _MSS = False

try:
    import PIL.Image

    _PIL = True
except ImportError:
    _PIL = False


def _get_os() -> str:
    from memory.config_manager import get_os_system

    return get_os_system()


_IMG_MAX_W = 1280
_IMG_MAX_H = 720
_JPEG_Q = 82


def _compress(img_bytes: bytes, source_format: str = "PNG") -> tuple[bytes, str]:
    if not _PIL:
        return img_bytes, f"image/{source_format.lower()}"

    try:
        img = PIL.Image.open(io.BytesIO(img_bytes)).convert("RGB")
        img.thumbnail((_IMG_MAX_W, _IMG_MAX_H), PIL.Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_Q, optimize=False)
        return buf.getvalue(), "image/jpeg"
    except Exception as e:
        print(f"[Vision] ⚠️  Image compress failed: {e}")
        return img_bytes, f"image/{source_format.lower()}"


def _capture_screen() -> tuple[bytes, str]:

    if not _MSS:
        raise RuntimeError("mss is not installed. Run: pip install mss")

    with mss.mss() as sct:
        monitors = sct.monitors  # [0] = all combined, [1..n] = real screens
        target = monitors[1] if len(monitors) > 1 else monitors[0]
        shot = sct.grab(target)
        png = mss.tools.to_png(shot.rgb, shot.size)

    return _compress(png, "PNG")


def _cv2_backend() -> int:
    """Return the best OpenCV camera backend for the current OS."""
    if not _CV2:
        return 0
    os_name = _get_os()
    if os_name == "windows":
        return cv2.CAP_DSHOW
    if os_name == "mac":
        return cv2.CAP_AVFOUNDATION
    return cv2.CAP_ANY


def _probe_camera(index: int, backend: int, warmup: int = 5) -> bool:
    """Probe through the shared camera manager instead of stealing the webcam."""
    if not _CV2:
        return False

    from core.cameras import Camera

    camera = Camera(index)
    try:
        if not camera.open():
            return False
        frame = None
        deadline = time.monotonic() + max(1.0, warmup * 0.25)
        while time.monotonic() < deadline and frame is None:
            frame = camera.read()
        return frame is not None and bool(np.mean(frame) > 8)
    finally:
        camera.close()


def _detect_camera_index() -> int:

    backend = _cv2_backend()
    print("[Vision] 🔍 Auto-detecting camera...")
    for idx in range(6):
        if _probe_camera(idx, backend):
            print(f"[Vision] ✅ Camera found at index {idx}")
            _remember_camera_index(idx)
            return idx
        print(f"[Vision] ⚠️  Camera index {idx}: no usable frame")

    print("[Vision] ⚠️  No camera found — defaulting to index 0")
    _remember_camera_index(0)
    return 0


def _remember_camera_index(index: int) -> None:
    """Persist the detected camera without making capture depend on storage."""
    from memory.config_manager import save_camera_index

    try:
        save_camera_index(index)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"[Vision] Could not save camera selection: {type(exc).__name__}")


def _get_camera_index() -> int:
    from memory.config_manager import get_camera_index

    index = get_camera_index()
    if index is not None:
        return index
    return _detect_camera_index()


def _capture_camera() -> tuple[bytes, str]:
    if not _CV2:
        raise RuntimeError(
            "OpenCV (cv2) is not installed. Run: pip install opencv-python"
        )

    from core.cameras import Camera

    index = _get_camera_index()
    camera = Camera(index)
    frame = None
    try:
        if not camera.open():
            reason = camera.last_error or "the device is unavailable"
            raise RuntimeError(f"Camera index {index} could not be opened: {reason}")

        # Warm up with fresh frames from the shared stream. Other consumers
        # keep their leases and continue reading from the same physical device.
        deadline = time.monotonic() + 3.0
        for _ in range(5):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            candidate = camera.read()
            if candidate is not None:
                frame = candidate
        if frame is None:
            frame = camera.read()
        if frame is None:
            frame = camera.read()
    finally:
        camera.close()

    if frame is None:
        raise RuntimeError("Camera opened but returned no frame.")

    if _PIL:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = PIL.Image.fromarray(rgb)
        img.thumbnail((_IMG_MAX_W, _IMG_MAX_H), PIL.Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_Q)
        return buf.getvalue(), "image/jpeg"

    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, _JPEG_Q])
    return buf.tobytes(), "image/jpeg"
