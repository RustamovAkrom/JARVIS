"""What the assistant core may ask of an interface, and nothing else.

The core (main.py, actions, plugins, background tasks) talks to `UiPort`. The Qt
window implements it in `gui.app.main_window.JarvisUI`; other interfaces can do
the same without the core knowing which one it has.

RULES
    * Methods may be called from any thread. The implementation moves the work
      to its own thread and returns at once.
    * `on_*` and the other callables in `UiEvents` are set by the core and called
      by the interface when the person does something.
    * An interface shows state and passes on decisions. It never decides whether
      a tool may run: that is core/tool_policy and core/confirm.
    * There is no way to run a tool through it, and none may be added. Some
      plugins look for `run_tool`, `tool_catalog` or `last_user_words`, which
      other host programs offer; here they are absent and the plugins go on
      without them.
"""

from __future__ import annotations

from typing import Any, Callable, Protocol


class UiConversation(Protocol):
    """Messages and the conversations they belong to."""

    current_file: str | None

    @property
    def active_chat_id(self) -> str: ...
    def write_log(self, text: str) -> None: ...
    def write_chat_log(self, text: str, chat_id: str | None = None) -> None: ...
    def get_chat_context(
        self, chat_id: str | None = None, *, limit: int = 24
    ) -> list[dict[str, str]]: ...
    def get_chat_resume_handle(self, chat_id: str | None = None) -> str | None: ...
    def save_chat_resume_handle(
        self, handle: str | None, chat_id: str | None = None
    ) -> bool: ...


class UiStatus(Protocol):
    """What the assistant is doing, and what the person has switched on."""

    muted: bool

    @property
    def auth_locked(self) -> bool: ...
    @property
    def plan_mode(self) -> bool: ...
    @property
    def configured(self) -> bool:
        """False while the person still has to enter an API key."""

    def set_state(self, state: str) -> None: ...
    def set_audio_level(self, level: float, *, taken: bool = True) -> None:
        """How loud the microphone is; `taken` is False while nothing of it is
        listened to, though a meter may still show it."""

    def push_visemes(self, frames: Any, hop: float, at: float) -> None: ...
    def overhear(self, role: str, words: str) -> None:
        """What "you" or the "assistant" has said so far, while it is being said.
        For a face that reacts at once; the finished line comes later."""

    def notify_phone_connected(self) -> None: ...


class UiConfirmations(Protocol):
    """The question before an action; core/confirm owns the answer."""

    def set_confirm_approver(self, approver: Any) -> None: ...
    def show_confirm(self, title: str, detail: str, request_id: str = "") -> None: ...
    def hide_confirm(self) -> None: ...
    def show_auth_lock(self, verifier: Any, mode: str = "jarvis") -> None: ...


class UiPanels(Protocol):
    """Results that are more than a sentence."""

    def show_content(self, title: str, text: str, key: str = "") -> None: ...
    def show_image(self, path: str, title: str = "") -> None: ...
    def show_image_bytes(self, image_bytes: bytes, title: str = "") -> None: ...
    def show_video(
        self, source: str, title: str = "", muted: bool = True, audio_source: str = ""
    ) -> None: ...
    def stop_video(self) -> None: ...
    def set_video_muted(self, muted: bool) -> None: ...
    def video_is_playing(self) -> bool: ...
    def video_state(self) -> dict: ...
    def show_quiz(self, topic: str, questions: Any, grade: Any = None) -> None: ...
    def hide_quiz(self) -> None: ...
    def show_review(
        self, title: str, summary: str, findings: Any, unclear: Any = None
    ) -> None: ...
    def open_project(self, path: str, entry_file: str = "") -> None: ...
    def start_camera_stream(self) -> None: ...
    def stop_camera_stream(self) -> None: ...


class UiLivePanels(Protocol):
    """Only of an interface that draws panels itself, so not one of PARTS. Plugins
    ask `core.panels.can_show` first; in the Qt window they paint their own."""

    def show_panel(self, panel: Any) -> bool: ...
    def hide_panel(self, key: str) -> None: ...
    def show_lesson(self, view: Any) -> bool: ...
    def hide_lesson(self) -> None: ...
    def draw_on_screen(self, screen: Any, marks: list, seconds: int) -> bool: ...


class UiLifecycle(Protocol):
    """Start, settings and end."""

    def wait_for_api_key(self) -> None: ...
    def prompt_reconfig(self) -> None: ...
    def show_settings(self) -> None: ...
    def show_records(self, page: str) -> None: ...
    def arrange_windows(self, act: str) -> bool: ...
    def change_own_setting(self, id: str, value: str) -> str: ...
    def restore_window(self) -> None: ...
    def bind_task_engine(self, engine: Any) -> None: ...
    def task_engine_command(self, action: str, payload: dict | None = None) -> dict: ...
    def shutdown_services(self, timeout: float = 5.0) -> None: ...
    def request_assistant_shutdown(self) -> None: ...


class UiEvents(Protocol):
    """Set by the core, called by the interface. None until the core sets them."""

    on_text_command: Callable[..., Any] | None
    on_interrupt: Callable[[], None] | None
    on_stop_everything: Callable[[], str] | None
    on_chat_switch: Callable[..., None] | None
    on_plan_mode_change: Callable[[bool], None] | None
    on_auth_lock: Callable[[], None] | None
    on_push_to_talk: Callable[..., Any] | None
    ptt_hold: Callable[..., Any] | None
    on_voice_change: Callable[..., Any] | None
    on_audio_device_change: Callable[..., Any] | None
    on_remote_clicked: Callable[..., Any] | None
    on_connected_apps_changed: Callable[[], None] | None
    on_presence_settings_changed: Callable[..., Any] | None
    on_wake_toggle: Callable[[bool], str] | None
    on_wake_manual: Callable[[], Any] | None
    on_wake_threshold_changed: Callable[..., Any] | None
    on_wake_settings_changed: Callable[[], Any] | None
    wake_get_state: Callable[[], dict] | None
    get_plugins: Callable[[], Any] | None
    get_plugin_settings: Callable[..., Any] | None
    # How actions, plugins and tasks have the assistant say something.
    request_say: Callable[[str], None] | None


PARTS = (
    UiConversation,
    UiStatus,
    UiConfirmations,
    UiPanels,
    UiLifecycle,
    UiEvents,
)


class UiPort(
    UiConversation,
    UiStatus,
    UiConfirmations,
    UiPanels,
    UiLifecycle,
    UiEvents,
    Protocol,
):
    """The whole interface, as the core sees it."""


def members(part: type) -> frozenset[str]:
    """Names one part declares."""
    names = set(getattr(part, "__annotations__", {}))
    names.update(name for name in vars(part) if not name.startswith("_"))
    return frozenset(name for name in names if not name.startswith("_"))


def all_members() -> frozenset[str]:
    return frozenset().union(*(members(part) for part in PARTS))
