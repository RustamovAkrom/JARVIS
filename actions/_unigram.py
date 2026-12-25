"""Telegram through Unigram, its app from the Microsoft Store (Windows).

Not blind keystrokes: every control is asked for by its own name in the
accessibility tree, the open chat is compared with the person meant, and
"sent" is said only after the message is in the chat.

Its search also offers public channels and people who are not the user's. The
word for one contact brought up a stranger's channel of that name (2026-12-26),
so only the user's own chats and contacts are taken, and a name that does not
fit is asked about.
"""

from __future__ import annotations

import ctypes
import struct
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from core import installed_apps
from core.names import plain

_APP = "Unigram"
_FRAME = "ApplicationFrameWindow"
_ID, _TYPE = 30011, 30003  # UIA: AutomationId, ControlType
_LIST, _ITEM = 50008, 50007
_VALUE, _INVOKE, _TEXT = 10002, 10000, 10014
_CHILDREN, _BELOW = 2, 4
_CF_HDROP = 15

_one_at_a_time = threading.Lock()


class Refused(RuntimeError):
    """Nothing was sent; the text says why, for the model."""


def send(receiver: str, message: str, file: Path | None = None) -> str:
    """ "" when it is in the chat, else why it is not."""
    import comtypes

    comtypes.CoInitialize()
    try:
        with _one_at_a_time:
            window = _Window()
            window.open_chat(receiver)
            if file:
                window.attach(file, message)
            else:
                window.write(message)
            return ""
    except Refused as why:
        return str(why)
    except Exception as error:  # a control that went away under our hands
        print(f"[Unigram] {type(error).__name__}: {error}")
        return (
            "Unigram stopped answering midway, and it is not known whether it was "
            "sent. Ask the user to look at the chat; do not send it again"
        )
    finally:
        comtypes.CoUninitialize()


# -- names --------------------------------------------------------------------
def fits(said: str, shown: str) -> bool:
    """Every said word begins a word of the shown name."""
    words, names = plain(said).split(), plain(shown).split()
    return bool(words) and all(any(n.startswith(w) for n in names) for w in words)


def choose(receiver: str, rows: list[tuple[str, str]]) -> int:
    """Which of (title, subtitle) is meant. Raises Refused rather than guess."""
    own = [i for i, (_, below) in enumerate(rows) if not below.startswith("@")]
    if receiver.startswith("@"):
        named = [
            i
            for i, (_, below) in enumerate(rows)
            if below.split(",")[0].casefold() == receiver.casefold()
        ]
        if len(named) == 1:
            return named[0]
    exact = [i for i in own if rows[i][0].casefold() == receiver.casefold()]
    same = [i for i in own if plain(rows[i][0]) == plain(receiver)]
    begun = [i for i in own if fits(receiver, rows[i][0])]
    for found in (exact, same, begun):
        if len(found) == 1:
            return found[0]
        if found:
            own = found
            break
    if not own:
        raise Refused(
            f"There is no chat or contact '{receiver}' among the user's own in "
            f"Unigram, so nothing was sent. Ask how the contact is saved there"
        )
    names = "; ".join(rows[i][0] for i in own[:5])
    raise Refused(
        f"Nothing was sent: it is not sure who '{receiver}' is. Unigram offers: "
        f"{names}. Ask the user which one, then call again with exactly that name"
    )


# -- the window ---------------------------------------------------------------
def _until(check, seconds: float, step: float = 0.1):
    end = time.monotonic() + seconds
    while True:
        found = check()
        if found or time.monotonic() > end:
            return found
        time.sleep(step)


def _user32():
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    return user32


def _frame() -> int:
    """The window of the running app: a frame of Windows' own with Unigram's
    content in it. A title can be anything; the process cannot."""
    user32, found = _user32(), []
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def is_unigram(window) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value in pids

    def child(window, _):
        if is_unigram(window):
            found.append(True)
            return False
        return True

    def top(window, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(window, name, 64)
        if name.value == _FRAME and user32.IsWindowVisible(window):
            user32.EnumChildWindows(window, kind(child), 0)
            if found:
                found[0] = int(window)
                return False
        return True

    pids = _processes()
    if pids:
        user32.EnumWindows(kind(top), 0)
    return found[0] if found else 0


def _processes() -> set[int]:
    import psutil

    pids = set()
    for process in psutil.process_iter(["name", "exe"]):
        if "unigram" in str(process.info["exe"] or "").casefold():
            pids.add(process.pid)
    return pids


class _Window:
    def __init__(self) -> None:
        app = installed_apps.find(_APP)
        # Also when it runs: this is what brings a hidden or minimised one back.
        if app is None or not installed_apps.launch(app):
            raise Refused("Unigram could not be opened, so nothing was sent")
        self.handle = _until(_frame, 15, 0.3)
        if not self.handle:
            raise Refused("Unigram did not open its window, so nothing was sent")
        from pywinauto.uia_defines import IUIA
        from pywinauto.uia_element_info import UIAElementInfo

        self._uia = IUIA()
        self._root = UIAElementInfo(self.handle).element
        if not _until(lambda: self.find("SearchField"), 15, 0.3):
            raise Refused(
                "Unigram shows no chats (is the user signed in there?), so "
                "nothing was sent"
            )

    # -- asking the tree
    def find(self, name: str, root=None):
        same = self._uia.iuia.CreatePropertyCondition(_ID, name)
        found = (root or self._root).FindFirst(_BELOW, same)
        return found or None  # a null pointer is not None

    def _all(self, kind: int, root, scope: int) -> list:
        same = self._uia.iuia.CreatePropertyCondition(_TYPE, kind)
        found = root.FindAll(scope, same)
        return [found.GetElement(i) for i in range(found.Length)]

    def _pattern(self, element, number: int, interface: str):
        return element.GetCurrentPattern(number).QueryInterface(
            getattr(self._uia.UIA_dll, interface)
        )

    def press(self, element) -> None:
        self._pattern(element, _INVOKE, "IUIAutomationInvokePattern").Invoke()

    def text_of(self, name: str, root=None) -> str:
        element = self.find(name, root)
        return str(element.CurrentName or "") if element else ""

    # -- the keyboard
    def _front(self) -> None:
        """The keys go to Unigram, or they are not pressed."""
        user32 = _user32()

        def there() -> bool:
            return user32.GetForegroundWindow() == self.handle

        if not there():
            user32.SetForegroundWindow(self.handle)
            if not _until(there, 1):
                app = installed_apps.find(_APP)
                installed_apps.launch(app)
        if not _until(there, 3):
            raise Refused("Unigram did not come to the front, so nothing was sent")

    def _paste(self) -> None:
        import pyautogui

        self._front()
        pyautogui.hotkey("ctrl", "v")

    # -- the steps
    def open_chat(self, receiver: str) -> None:
        self._front()
        self.find("SearchField").SetFocus()
        time.sleep(0.4)  # the box is replaced by the search page's own
        self._search(receiver)
        rows, items = [], []

        def results() -> bool:
            rows[:], items[:] = [], []
            for item in self._results():
                title = self.text_of("TitleLabel", item)
                # A row with a time is a found message, not a chat.
                if title and not self.find("TimeLabel", item):
                    rows.append((title, self.text_of("SubtitleLabel", item)))
                    items.append(item)
            return any(not below.startswith("@") for _, below in rows)

        _until(results, 5, 0.4)
        try:
            place = choose(receiver, rows)
        except Refused:
            self._search("")
            raise
        self.title = rows[place][0]
        self.press(items[place])
        self._search("")
        if not _until(self._is_open, 6):
            raise Refused(
                f"The chat with {self.title} did not open, so nothing was sent"
            )

    def _is_open(self) -> bool:
        profile = self.find("Profile")
        shown = self.text_of("Title", profile) if profile else ""
        return bool(shown) and shown.casefold() == self.title.casefold()

    def _search(self, text: str) -> None:
        box = self.find("SearchField")
        if box:
            self._pattern(box, _VALUE, "IUIAutomationValuePattern").SetValue(text)

    def _results(self) -> list:
        for found in self._all(_LIST, self._root, _BELOW):
            if found.CurrentAutomationId == "ItemsHost":
                return self._all(_ITEM, found, _CHILDREN)[:25]
        return []

    def _written(self, name: str) -> str:
        box = self.find(name)
        if not box:
            return ""
        pattern = self._pattern(box, _TEXT, "IUIAutomationTextPattern")
        return str(pattern.DocumentRange.GetText(-1) or "").strip()

    def _ready_box(self):
        """The box for a message, with nothing of the user's own in it."""
        box = self.find("TextField")
        if not box:
            raise Refused(
                f"Nobody can write in the chat with {self.title}, so nothing was sent"
            )
        if self._written("TextField"):
            raise Refused(
                f"There is an unfinished message in the chat with {self.title}. "
                f"Ask the user to send or clear it first; nothing was sent"
            )
        return box

    def _fill(self, name: str, text: str) -> None:
        """Paste the text and read it back; it is taken out again if it is not
        there as it was given."""
        with _clipboard(text):
            self.find(name).SetFocus()
            self._paste()
            same = _until(lambda: _bare(self._written(name)) == _bare(text), 3)
        if not same:
            self._drop()
            raise Refused("Unigram did not take the text, so nothing was sent")

    def _drop(self) -> None:
        """Leave the chat as it was found."""
        if cancel := self.find("DismissButton"):
            self.press(cancel)
        elif self._written("TextField"):
            import pyautogui

            self.find("TextField").SetFocus()
            self._front()
            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("delete")

    def write(self, message: str) -> None:
        self._ready_box()
        self._fill("TextField", message)
        self._send("btnSendMessage", lambda: not self._written("TextField"))

    def attach(self, file: Path, words: str) -> None:
        box = self._ready_box()
        with _clipboard(file):
            box.SetFocus()
            self._paste()
            shown = _until(lambda: self.find("CaptionInput"), 10, 0.2)
        if not shown:
            raise Refused(
                f"Unigram did not take the file for {self.title}, so nothing was sent"
            )
        if words:
            self._fill("CaptionInput", words)
        self._send("SendMessage", lambda: not self.find("CaptionInput"))

    def _send(self, button: str, gone) -> None:
        """Press it, in the right chat only, and see the message in the chat."""
        press = _until(lambda: self.find(button), 3)
        if not press or not self._is_open():
            self._drop()
            raise Refused(
                f"The chat with {self.title} is not open any more, so nothing was sent"
            )
        before = self._last()
        self.press(press)
        if not _until(lambda: gone() and self._last() != before, 12, 0.2):
            raise Refused(
                f"Send was pressed in the chat with {self.title}, but the message "
                f"was not seen in it. Ask the user to look; do not send it again"
            )

    def _last(self):
        chat = self.find("Messages")
        messages = self._all(_ITEM, chat, _CHILDREN) if chat else []
        return messages[-1].GetRuntimeId() if messages else None


def _bare(text: str) -> str:
    return "".join(text.split())


@contextmanager
def _clipboard(content: str | Path):
    """The text or the file is on the clipboard for as long as this lasts, and
    then what the user had copied is there again."""
    import win32clipboard as cb

    from core import openpages

    saved = openpages._clipboard_save()
    openpages._open_clipboard(cb)
    try:
        cb.EmptyClipboard()
        if isinstance(content, Path):
            head = struct.pack("<IiiII", 20, 0, 0, 0, 1)  # DROPFILES, wide names
            names = (str(content) + "\0\0").encode("utf-16-le")
            cb.SetClipboardData(_CF_HDROP, head + names)
        else:
            cb.SetClipboardData(cb.CF_UNICODETEXT, content)
    finally:
        cb.CloseClipboard()
    try:
        yield
    finally:
        time.sleep(0.3)  # a slow program still reads it
        openpages._clipboard_restore(saved)
