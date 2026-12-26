"""One answer to "can this machine do that?" for the interface, tools and model."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from core.system import session

AVAILABLE = "available"
NEEDS_PERMISSION = "needs_permission"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Capability:
    state: str
    reason: str = ""  # plain words; for a missing permission, how to grant it

    @property
    def usable(self) -> bool:
        """False only where it certainly cannot work."""
        return self.state != UNAVAILABLE


_YES = Capability(AVAILABLE)

# Tools that can do nothing at all without the capability. A tool that only
# loses a part of its work stays, and reports that part itself.
TOOL_NEEDS: Mapping[str, str] = MappingProxyType(
    {
        "auto_pause_eyes": "media_key",
        "chat_takeover": "input",
        "notification_reader": "read_notifications",
        "screen_agent": "input",
    }
)


@dataclass(frozen=True)
class Capabilities:
    system: str  # "Windows", "macOS" or "Linux"
    items: Mapping[str, Capability] = field(default_factory=dict)

    def __getitem__(self, name: str) -> Capability:
        return self.items[name]

    def missing_for(self, tool: str) -> Capability | None:
        """Why a tool cannot work here, or None when it can be offered."""
        need = TOOL_NEEDS.get(tool)
        if need is None or self.items[need].usable:
            return None
        return self.items[need]

    def offered(self, declarations: list[dict]) -> list[dict]:
        """The declarations worth showing to the model on this machine."""
        return [d for d in declarations if self.missing_for(d.get("name", "")) is None]


def detect() -> Capabilities:
    """Look at this machine. Cheap, and never raises."""
    support = session.detect()
    why = " ".join(support.notes)

    def allowed(possible: bool) -> Capability:
        if not possible:
            return Capability(UNAVAILABLE, why)
        if support.os_name == "macOS":  # whether it was granted cannot be read
            return Capability(NEEDS_PERMISSION, why)
        return _YES

    windows_only = (
        _YES
        if support.os_name == "Windows"
        else Capability(UNAVAILABLE, "This works only on Windows.")
    )
    return Capabilities(
        support.os_name,
        MappingProxyType(
            {
                "input": allowed(support.can_control_input),
                "screen": allowed(support.can_capture_screen),
                "focus_windows": allowed(support.can_focus_windows),
                "media_key": windows_only,
                "read_notifications": windows_only,
            }
        ),
    )


_lock = threading.Lock()
_current: Capabilities | None = None


def current() -> Capabilities:
    global _current
    with _lock:
        if _current is None:
            _current = detect()
        return _current


def refresh() -> Capabilities:
    """Detect again, after the system reported a change."""
    global _current
    with _lock:
        _current = detect()
        return _current
