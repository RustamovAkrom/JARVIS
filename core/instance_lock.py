"""One running JARVIS per profile, whichever interface it was started with.

The kernel holds the claim and drops it when the process ends, also after a
crash: a named mutex on Windows, a locked file in the profile on macOS and
Linux. Needs no Qt.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

from core.runtime_paths import PATHS

_ERROR_ALREADY_EXISTS = 183
_LOCK_FILE = ".instance.lock"


def endpoint_name(app_id: str, profile_root: Path | None = None) -> str:
    """The same for every start folder and interpreter that opens one profile."""
    root = Path(profile_root or PATHS.user_data_root).resolve()
    digest = hashlib.sha256(f"{app_id}:{root}".casefold().encode("utf-8")).hexdigest()
    return f"jarvis-{digest[:24]}"


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel32


class InstanceLock:
    """`owned` says whether this process is the one that may use the profile."""

    def __init__(
        self, app_id: str = "jarvis-desktop", profile_root: Path | None = None
    ) -> None:
        self.name = endpoint_name(app_id, profile_root)
        self._handle: int | None = None
        if sys.platform == "win32":
            self.owned = self._claim_mutex()
        else:
            root = Path(profile_root or PATHS.user_data_root)
            self.owned = self._claim_file(root / _LOCK_FILE)

    def _claim_mutex(self) -> bool:
        import ctypes

        kernel32 = _kernel32()
        handle = kernel32.CreateMutexW(None, False, f"Local\\{self.name}")
        error = ctypes.get_last_error()
        if not handle:
            # Access denied means somebody else already holds the name.
            return False
        if error == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def _claim_file(self, path: Path) -> bool:
        import fcntl

        path.parent.mkdir(parents=True, exist_ok=True)
        # The file stays behind on purpose: removing it would let two processes
        # lock two different files with the same name.
        handle = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        handle, self._handle = self._handle, None
        self.owned = False
        if handle is None:
            return
        if sys.platform == "win32":
            _kernel32().CloseHandle(handle)
        else:
            os.close(handle)
