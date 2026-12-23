"""An interface with no window, which refuses anything UiPort does not declare."""

from core import ui_port


class RecordingUi:
    """Implements UiPort. `calls` holds (method, args, kwargs) in order."""

    def __init__(self):
        self.calls = []
        self.muted = False
        self.current_file = None
        self.auth_locked = False
        self.plan_mode = False
        self.configured = True
        self.active_chat_id = "chat-1"
        for name in ui_port.members(ui_port.UiEvents):
            setattr(self, name, None)

    def get_chat_context(self, chat_id=None, *, limit=24):
        return []

    def get_chat_resume_handle(self, chat_id=None):
        return None

    def video_is_playing(self):
        return False

    def video_state(self):
        return {"kind": ""}

    def __getattr__(self, name):
        if name.startswith("_") or name not in ui_port.all_members():
            raise AttributeError(f"UiPort has no member {name!r}")

        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return record

    def logged(self) -> str:
        return "\n".join(str(a[0]) for n, a, _k in self.calls if n == "write_log")
