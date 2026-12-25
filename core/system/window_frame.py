"""The frame that the system draws around a window without a title bar."""

from __future__ import annotations

import os

_CORNERS, _ROUND = 33, 2  # DWMWA_WINDOW_CORNER_PREFERENCE, from Windows 11 on
_BORDER = 34  # DWMWA_BORDER_COLOR


def soften(handle: int, border: tuple[int, int, int]) -> None:
    """Round corners and a line in this colour, where the system can."""
    if os.name != "nt":
        return
    import ctypes

    red, green, blue = border
    for attribute, value in (
        (_CORNERS, _ROUND),
        (_BORDER, red | green << 8 | blue << 16),
    ):
        number = ctypes.c_uint(value)
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(handle), attribute, ctypes.byref(number), 4
            )
        except OSError:
            return
