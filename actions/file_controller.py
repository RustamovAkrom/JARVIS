import os
import shutil
import platform
import time
from collections import deque
from pathlib import Path
from datetime import datetime

try:
    import send2trash

    _SEND2TRASH = True
except ImportError:
    _SEND2TRASH = False

from core.undo import push_undo

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"

# Undo keeps a file's previous contents in memory so `write` can be reversed.
# Above this size it does not — a 200 MB log would sit in RAM for the rest of
# the session to protect an edit nobody is going to take back.
_UNDO_CONTENT_LIMIT = 1_000_000

# A search looks for so long, and says so when that was not enough.
_SEARCH_SECONDS = 10.0
# Full of files nobody made by hand, so they are looked through last.
_LAST_TO_SEARCH = {"appdata", "node_modules", "__pycache__", "site-packages"}


def _undo_move(src: Path, dst: Path):
    """Reverse of a move: put it back where it came from."""

    def _fn():
        if not dst.exists():
            return f"'{dst.name}' is no longer there — nothing moved back."
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(src))
        return f"'{src.name}' is back in {src.parent.name}/."

    return _fn


def _undo_create(target: Path):
    """Reverse of a create: remove what we made — and only if we still made it.

    Deliberately refuses to touch a directory that has since been filled: the
    undo for 'create a folder' is not 'delete whatever ended up in it'."""

    def _fn():
        if not target.exists():
            return f"'{target.name}' is already gone."
        if target.is_dir():
            if any(target.iterdir()):
                return (
                    f"'{target.name}' is not empty any more — "
                    f"leaving it alone rather than deleting your files."
                )
            target.rmdir()
        else:
            target.unlink()
        return f"Removed '{target.name}'."

    return _fn


def _undo_write(target: Path, previous: bytes | None):
    """Reverse of a write: restore the old contents, or remove a file that did
    not exist before the write created it."""

    def _fn():
        if previous is None:
            if target.exists():
                target.unlink()
                return f"Removed '{target.name}' — it did not exist before."
            return f"'{target.name}' is already gone."
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(previous)
        return f"Restored the previous contents of '{target.name}'."

    return _fn


def _restore_from_trash(original: Path) -> str:
    """Best-effort undelete.

    delete_file uses send2trash, which is the right call: the file lands in the
    Recycle Bin / Trash where the person can also find it themselves. Getting it
    back out again is shell work and only reliable on Windows, where pywin32 is
    already a dependency. Everywhere else this says where the file is instead of
    pretending it failed — the file is not lost either way."""
    if _OS == "Windows":
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()  # an answered question runs in a new thread
            shell = win32com.client.Dispatch("Shell.Application")
            bin_folder = shell.NameSpace(10)  # ssfBITBUCKET
            found = []
            for item in bin_folder.Items():
                if (
                    str(bin_folder.GetDetailsOf(item, 1)).strip().lower()
                    == str(original.parent).strip().lower()
                ):
                    name = str(item.Name).strip().lower()
                    # Explorer may be set to hide the extension here too.
                    ending = Path(str(item.Path)).suffix.lower()
                    if original.name.lower() in (name, name + ending):
                        when = item.ExtendedProperty("System.Recycle.DateDeleted")
                        found.append((str(when or ""), item))
            if found:
                # An earlier file of this name may be there as well.
                max(found, key=lambda one: one[0])[1].InvokeVerb("UNDELETE")
                if original.exists():
                    return f"'{original.name}' restored from the Recycle Bin."
        except Exception as e:
            print(f"[file] Recycle Bin restore failed: {e}")
    return (
        f"'{original.name}' is in the Recycle Bin — I could not pull it back "
        f"automatically, but it is there and can be restored by hand."
    )


def _and_the_old_one(undo, place: Path):
    """The undo of a change that also replaced a file: that one returns too."""

    def _fn():
        done = undo()
        if place.exists():
            return done
        return f"{done} {_restore_from_trash(place)}"

    return _fn


_SAFE_ROOTS: list[Path] = [
    Path.home(),
]


def _is_safe_path(target: Path) -> bool:
    """Is the given path inside _SAFE_ROOTS? If not, reject the operation."""
    try:
        resolved = target.resolve()
        return any(
            resolved == root.resolve() or resolved.is_relative_to(root.resolve())
            for root in _SAFE_ROOTS
        )
    except Exception:
        return False


def _get_desktop() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DESKTOP_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Desktop"


def _get_downloads() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DOWNLOAD_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Downloads"


def _get_documents() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DOCUMENTS_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Documents"


def _get_pictures() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_PICTURES_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Pictures"


def _get_music() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_MUSIC_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Music"


def _get_videos() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_VIDEOS_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Videos"


def _resolve_path(raw: str) -> Path:
    shortcuts: dict[str, Path] = {
        "desktop": _get_desktop(),
        "downloads": _get_downloads(),
        "documents": _get_documents(),
        "pictures": _get_pictures(),
        "music": _get_music(),
        "videos": _get_videos(),
        "home": Path.home(),
    }
    raw = raw.strip().strip('"').strip("'")
    lower = raw.lower()
    if lower in shortcuts:
        return shortcuts[lower]

    # "desktop/notes/a.md" and "desktop\notes\a.md" — a shortcut followed by a
    # sub-path.  Without this branch the whole string falls through to the
    # relative-path return below and is resolved against the process CWD instead
    # of the real Desktop: an "Access denied" when the project lives outside the
    # home directory, or — worse — a silent write into a stray "desktop" folder
    # inside the project when it lives inside it.
    head, sep, rest = raw.replace("\\", "/").partition("/")
    if sep and head.lower() in shortcuts:
        rest = rest.strip("/")
        return shortcuts[head.lower()] / rest if rest else shortcuts[head.lower()]

    return Path(raw).expanduser()


def _format_size(b: int) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"


def _safe_trash(target: Path) -> str:

    if not _SEND2TRASH:
        return (
            "send2trash is not installed. "
            "Run: pip install send2trash — "
            "Permanent deletion is disabled for safety."
        )
    send2trash.send2trash(str(target))
    return f"Moved to Trash: {target.name}"


def list_files(path: str = "desktop", show_hidden: bool = False) -> str:
    try:
        target = _resolve_path(path)
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Path not found: {target}"
        if not target.is_dir():
            return f"Not a directory: {target}"

        items = []
        for item in sorted(target.iterdir()):
            if not show_hidden and item.name.startswith("."):
                continue
            if item.is_dir():
                items.append(f"📁 {item.name}/")
            else:
                size = _format_size(item.stat().st_size)
                items.append(f"📄 {item.name} ({size})")

        if not items:
            return f"Directory is empty: {target.name}/"

        return f"Contents of {target.name}/ ({len(items)} items):\n" + "\n".join(items)

    except PermissionError:
        return f"Permission denied: {path}"
    except Exception as e:
        return f"Error listing files: {e}"


def create_file(path: str, name: str = "", content: str = "") -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if target.exists():
            return write_file(path, name=name, content=content)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        push_undo(f"created {target.name}", _undo_create(target), destructive=True)
        return f"File created: {target.name}"
    except Exception as e:
        return f"Could not create file: {e}"


def create_folder(path: str, name: str = "") -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        already = target.exists()
        target.mkdir(parents=True, exist_ok=True)
        # Only offer to undo a folder we actually made. "mkdir -p" on something
        # that was already there is not a change, and undoing it would delete a
        # directory the user has had for years.
        if not already:
            push_undo(f"created folder {target.name}", _undo_create(target))
        return f"Folder created: {target.name}"
    except Exception as e:
        return f"Could not create folder: {e}"


def delete_file(path: str, name: str = "") -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Not found: {target.name}"

        # Safe-directory check — protect critical user folders
        protected = {
            _get_desktop(),
            _get_downloads(),
            _get_documents(),
            _get_pictures(),
            _get_music(),
            _get_videos(),
            Path.home(),
        }
        if target.resolve() in {p.resolve() for p in protected}:
            return f"Protected directory, cannot delete: {target.name}"

        original = target.resolve()
        result = _safe_trash(target)
        if result.startswith("Moved to Trash"):
            push_undo(
                f"deleted {original.name}", lambda p=original: _restore_from_trash(p)
            )
        return result

    except PermissionError:
        return f"Permission denied: {path}"
    except Exception as e:
        return f"Could not delete: {e}"


def _taken(src: Path, dst: Path) -> str:
    """Why nothing may be put at `dst`, "" when a file there may be replaced."""
    if dst.exists() and src.resolve() == dst.resolve():
        return f"'{src.name}' is already there. Nothing was changed."
    if src.is_dir() and dst.resolve().is_relative_to(src.resolve()):
        return f"'{src.name}' cannot be put into itself. Nothing was changed."
    if dst.exists() and (dst.is_dir() or src.is_dir()):
        return (
            f"'{dst.name}' already exists in {dst.parent.name}/. Nothing was changed."
        )
    return ""


def _ask_to_replace(dst: Path, action: str, source: Path, put) -> str:
    """Another file is there already. A person decides, and it is kept."""
    from core import confirm
    from core.i18n import t

    def run() -> str:
        if problem := _taken(source, dst):
            return problem
        if dst.exists():
            kept = _safe_trash(dst)
            if not kept.startswith("Moved to Trash"):
                return f"Nothing was changed. {kept}"
        try:
            return put()
        except Exception as e:
            failed = f"Could not replace '{dst.name}': {e}."
            try:
                if dst.exists() and source.exists():
                    dst.unlink()  # a part of a copy; the whole is still there
            except OSError:
                pass
            if dst.exists():
                return f"{failed} The old file is in the Recycle Bin."
            return f"{failed} {_restore_from_trash(dst)}"

    return confirm.request(
        key=f"file_controller.replace:{dst}",
        title=t("Replace {name}?", name=dst.name),
        detail=f"{dst}\n"
        + t("A file with this name is already there. It goes to the Recycle Bin."),
        run=run,
        risk=confirm.Risk.DESTRUCTIVE,
        action=f"file_controller.{action}",
        args={"path": str(source), "destination": str(dst)},
    )


def move_file(path: str, name: str = "", destination: str = "") -> str:
    try:
        base = _resolve_path(path)
        src = (base / name) if name else base
        dst = _resolve_path(destination) if destination else None

        if not src.exists():
            return f"Source not found: {src.name}"
        if dst is None:
            return "No destination specified."
        if not _is_safe_path(src):
            return f"Access denied (source): {src}"
        if not _is_safe_path(dst):
            return f"Access denied (destination): {dst}"

        if dst.is_dir():
            dst = dst / src.name

        if problem := _taken(src, dst):
            return problem

        def move(replaced: bool = False) -> str:
            dst.parent.mkdir(parents=True, exist_ok=True)
            origin = src.resolve()
            shutil.move(str(src), str(dst))
            back = _undo_move(origin, dst.resolve())
            push_undo(
                f"moved {origin.name} to {dst.parent.name}/",
                _and_the_old_one(back, dst.resolve()) if replaced else back,
            )
            return f"Moved: {src.name} → {dst.parent.name}/"

        if dst.exists():
            return _ask_to_replace(dst, "move", src, lambda: move(True))
        return move()

    except Exception as e:
        return f"Could not move: {e}"


def copy_file(path: str, name: str = "", destination: str = "") -> str:
    try:
        base = _resolve_path(path)
        src = (base / name) if name else base
        dst = _resolve_path(destination) if destination else None

        if not src.exists():
            return f"Source not found: {src.name}"
        if dst is None:
            return "No destination specified."
        if not _is_safe_path(src):
            return f"Access denied (source): {src}"
        if not _is_safe_path(dst):
            return f"Access denied (destination): {dst}"

        if dst.is_dir():
            dst = dst / src.name

        if problem := _taken(src, dst):
            return problem

        def copy(replaced: bool = False) -> str:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(str(src), str(dst))
            else:
                shutil.copy2(str(src), str(dst))

            # The undo for a copy is deleting the copy — never the original.
            _copy = dst.resolve()

            def _undo_copy():
                if not _copy.exists():
                    return f"The copy '{_copy.name}' is already gone."
                if _copy.is_dir():
                    shutil.rmtree(_copy)
                else:
                    _copy.unlink()
                return f"Removed the copy in {_copy.parent.name}/."

            push_undo(
                f"copied {src.name} to {dst.parent.name}/",
                _and_the_old_one(_undo_copy, _copy) if replaced else _undo_copy,
                destructive=True,
            )
            return f"Copied: {src.name} → {dst.parent.name}/"

        if dst.exists():
            return _ask_to_replace(dst, "copy", src, lambda: copy(True))
        return copy()

    except Exception as e:
        return f"Could not copy: {e}"


def rename_file(path: str, name: str = "", new_name: str = "") -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Not found: {target.name}"
        if not new_name:
            return "No new name provided."

        new_path = target.parent / new_name
        if new_path.exists():
            return f"A file named '{new_name}' already exists here."

        old_path = target.resolve()
        target.rename(new_path)
        push_undo(
            f"renamed {old_path.name} to {new_name}",
            _undo_move(old_path, new_path.resolve()),
        )
        return f"Renamed: {target.name} → {new_name}"

    except Exception as e:
        return f"Could not rename: {e}"


def read_file(path: str, name: str = "", max_chars: int = 4000) -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"File not found: {target.name}"
        if not target.is_file():
            return f"Not a file: {target.name}"

        content = target.read_text(encoding="utf-8", errors="ignore")
        if len(content) > max_chars:
            content = (
                content[:max_chars] + f"\n\n[Truncated — {len(content)} total chars]"
            )
        return content

    except Exception as e:
        return f"Could not read file: {e}"


def write_file(
    path: str, name: str = "", content: str = "", append: bool = False
) -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        target.parent.mkdir(parents=True, exist_ok=True)

        # Snapshot before writing. None means "did not exist", which is a
        # different undo (delete it) from "existed and had this in it".
        previous: bytes | None = None
        undoable = True
        if target.exists():
            try:
                if target.stat().st_size > _UNDO_CONTENT_LIMIT:
                    undoable = False  # too large to hold in memory
                else:
                    previous = target.read_bytes()
            except Exception:
                undoable = False  # locked, unreadable

        mode = "a" if append else "w"

        def write() -> str:
            with open(target, mode, encoding="utf-8") as f:
                f.write(content)

            action = "Appended to" if append else "Written to"
            if undoable:
                push_undo(
                    f"wrote to {target.name}",
                    _undo_write(target, previous),
                    destructive=True,
                )
                return f"{action}: {target.name}"
            return (
                f"{action}: {target.name}. "
                f"(Too large to keep a copy of the old contents, so this one "
                f"cannot be undone.)"
            )

        if undoable or append:
            return write()
        # The old contents would be gone for good, so a person decides.
        from core import confirm
        from core.i18n import t

        return confirm.request(
            key=f"file_controller.overwrite:{target}",
            title=t("Replace {name}?", name=target.name),
            detail=f"{target}\n"
            + t(
                "The current contents are too large to keep a copy of, so "
                "replacing them cannot be undone."
            ),
            run=write,
            risk=confirm.Risk.DESTRUCTIVE,
            action="file_controller.write",
            args={"path": str(target), "content": content},
        )
    except Exception as e:
        return f"Could not write file: {e}"


def find_files(
    name: str = "", extension: str = "", path: str = "home", max_results: int = 20
) -> str:
    try:
        search_path = _resolve_path(path)
        if not _is_safe_path(search_path):
            return f"Access denied: {search_path}"
        if not search_path.exists():
            return f"Search path not found: {path}"

        extension = extension.strip().lower()
        if extension and not extension.startswith("."):
            extension = f".{extension}"
        results = []
        until = time.monotonic() + _SEARCH_SECONDS
        # The folders nearest to the start first, the ones of programs last.
        folders, later = deque([search_path]), deque()
        while (folders or later) and len(results) < max_results:
            if time.monotonic() > until:
                break
            folder = (folders or later).popleft()
            try:
                items = list(os.scandir(folder))
            except OSError:
                continue  # not ours to read
            for item in items:
                try:
                    if item.is_dir(follow_symlinks=False):
                        if item.is_junction():
                            continue  # another name of a folder, or a circle
                        low = item.name.lower()
                        hidden = low.startswith(".") or low in _LAST_TO_SEARCH
                        (later if hidden else folders).append(item.path)
                        continue
                    if not item.is_file():
                        continue
                    if extension and Path(item.name).suffix.lower() != extension:
                        continue
                    if name and name.lower() not in item.name.lower():
                        continue
                    size = _format_size(item.stat().st_size)
                except OSError:
                    continue
                results.append(f"📄 {item.name} ({size}) — {Path(item.path).parent}")
                if len(results) >= max_results:
                    break

        unfinished = ""
        if (folders or later) and len(results) < max_results:
            unfinished = (
                f"The search was stopped after {_SEARCH_SECONDS:.0f} seconds and did "
                f"not reach every folder. Say so, and offer to search in a narrower "
                f"folder."
            )
        if not results:
            query = name or extension or "files"
            if unfinished:
                return f"No {query} found so far in {search_path.name}/. {unfinished}"
            return f"No {query} found in {search_path.name}/"

        found = f"Found {len(results)} file(s):\n" + "\n".join(results)
        return f"{found}\n{unfinished}" if unfinished else found

    except Exception as e:
        return f"Search error: {e}"


def get_largest_files(path: str = "downloads", count: int = 10) -> str:
    count = min(count, 50)  # maksimum 50
    try:
        search_path = _resolve_path(path)
        if not _is_safe_path(search_path):
            return f"Access denied: {search_path}"
        if not search_path.exists():
            return f"Path not found: {path}"

        files = []
        for item in search_path.rglob("*"):
            if item.is_file():
                try:
                    files.append((item.stat().st_size, item))
                except Exception:
                    continue

        files.sort(reverse=True)
        top = files[:count]

        if not top:
            return "No files found."

        lines = [f"Top {len(top)} largest files in {search_path.name}/:"]
        for size, f in top:
            lines.append(f"  {_format_size(size):>10}  {f.name}  ({f.parent})")

        return "\n".join(lines)

    except Exception as e:
        return f"Error: {e}"


def get_disk_usage(path: str = "home") -> str:
    try:
        target = _resolve_path(path)
        usage = shutil.disk_usage(target)
        pct = usage.used / usage.total * 100
        return (
            f"Disk usage ({target}):\n"
            f"  Total : {_format_size(usage.total)}\n"
            f"  Used  : {_format_size(usage.used)} ({pct:.1f}%)\n"
            f"  Free  : {_format_size(usage.free)}"
        )
    except Exception as e:
        return f"Could not get disk usage: {e}"


def organize_desktop() -> str:
    type_map = {
        "Images": {
            ".jpg",
            ".jpeg",
            ".png",
            ".gif",
            ".bmp",
            ".webp",
            ".svg",
            ".ico",
            ".heic",
        },
        "Documents": {
            ".pdf",
            ".doc",
            ".docx",
            ".txt",
            ".xls",
            ".xlsx",
            ".ppt",
            ".pptx",
            ".csv",
            ".odt",
            ".ods",
            ".odp",
        },
        "Videos": {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
        "Music": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
        "Code": {
            ".py",
            ".js",
            ".ts",
            ".html",
            ".css",
            ".json",
            ".xml",
            ".cpp",
            ".java",
            ".cs",
            ".go",
            ".rs",
            ".sh",
        },
    }

    desktop = _get_desktop()
    moved, skipped = [], []
    journal: list[tuple[Path, Path]] = []  # (where it was, where it went)

    try:
        for item in desktop.iterdir():
            # Leave folders, hidden files and organize-folders untouched
            if item.is_dir() or item.name.startswith("."):
                continue
            if item.name in {k for k in type_map}:
                continue

            ext = item.suffix.lower()
            target_dir = desktop / "Others"
            for folder, exts in type_map.items():
                if ext in exts:
                    target_dir = desktop / folder
                    break

            target_dir.mkdir(exist_ok=True)
            new_path = target_dir / item.name

            if new_path.exists():
                skipped.append(item.name)
                continue

            origin = item.resolve()
            shutil.move(str(item), str(new_path))
            journal.append((origin, new_path.resolve()))
            moved.append(f"{item.name} → {target_dir.name}/")

        # One command, dozens of moves — so one undo that reverses all of them.
        # Without this, "organize my desktop" is the single least reversible
        # thing the assistant can do to a person's files, and it was completely
        # ungated.
        if journal:

            def _undo_organize(entries=tuple(journal)):
                restored = 0
                for origin, moved_to in entries:
                    try:
                        if moved_to.exists():
                            origin.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(moved_to), str(origin))
                            restored += 1
                    except Exception as e:
                        print(f"[file] undo organize: {moved_to.name}: {e}")
                # Clear away the folders we created, but only while they are
                # empty — anything the user put in since stays.
                for folder in {m.parent for _o, m in entries}:
                    try:
                        if (
                            folder.exists()
                            and folder.is_dir()
                            and not any(folder.iterdir())
                        ):
                            folder.rmdir()
                    except Exception:
                        pass
                return f"{restored} file(s) put back on the desktop."

            push_undo(f"organized the desktop ({len(journal)} files)", _undo_organize)

        result = f"Desktop organized: {len(moved)} files moved."
        if moved:
            preview = moved[:8]
            result += "\n" + "\n".join(preview)
            if len(moved) > 8:
                result += f"\n... and {len(moved) - 8} more."
        if skipped:
            result += f"\n{len(skipped)} file(s) skipped (name conflict)."
        return result

    except Exception as e:
        return f"Could not organize desktop: {e}"


def get_file_info(path: str, name: str = "") -> str:
    try:
        base = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Not found: {target.name}"

        stat = target.stat()
        info = {
            "Name": target.name,
            "Type": "Folder" if target.is_dir() else "File",
            "Size": _format_size(stat.st_size),
            "Location": str(target.parent),
            "Created": datetime.fromtimestamp(stat.st_ctime).strftime("%Y-%m-%d %H:%M"),
            "Modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                "%Y-%m-%d %H:%M"
            ),
            "Extension": target.suffix or "—",
        }
        return "\n".join(f"  {k}: {v}" for k, v in info.items())

    except Exception as e:
        return f"Could not get file info: {e}"


def file_controller(
    parameters: dict = None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params = parameters or {}
    action = params.get("action", "").lower().strip()
    path = params.get("path", "desktop")
    name = params.get("name", "")

    if player:
        print(f"[File] {action} {name or path}")  # terminal, not the HUD

    try:
        if action == "list":
            return list_files(path)

        elif action == "create_file":
            return create_file(path, name=name, content=params.get("content", ""))

        elif action == "create_folder":
            return create_folder(path, name=name)

        elif action == "delete":
            return delete_file(path, name=name)

        elif action == "move":
            return move_file(path, name=name, destination=params.get("destination", ""))

        elif action == "copy":
            return copy_file(path, name=name, destination=params.get("destination", ""))

        elif action == "rename":
            return rename_file(path, name=name, new_name=params.get("new_name", ""))

        elif action == "read":
            return read_file(path, name=name)

        elif action == "write":
            return write_file(
                path,
                name=name,
                content=params.get("content", ""),
                append=params.get("append", False),
            )

        elif action == "find":
            return find_files(
                name=name or params.get("name", ""),
                extension=params.get("extension", ""),
                path=path,
                max_results=min(int(params.get("max_results", 20)), 50),
            )

        elif action == "largest":
            return get_largest_files(
                path=path,
                count=int(params.get("count", 10)),
            )

        elif action == "disk_usage":
            return get_disk_usage(path)

        elif action == "organize_desktop":
            return organize_desktop()

        elif action == "info":
            return get_file_info(path, name=name)

        else:
            return f"Unknown action: '{action}'"

    except Exception as e:
        return f"File controller error ({action}): {e}"


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "file_controller",
    "description": "Manages files and folders: list, create, delete, move, copy, rename, read, write, find, disk usage.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "list | create_file | create_folder | delete | move | copy | rename | read | write | find | largest | disk_usage | organize_desktop | info",
            },
            "path": {
                "type": "STRING",
                "description": "File/folder path or shortcut: desktop, downloads, documents, home",
            },
            "destination": {
                "type": "STRING",
                "description": "Destination path for move/copy",
            },
            "new_name": {"type": "STRING", "description": "New name for rename"},
            "content": {
                "type": "STRING",
                "description": "Content for create_file/write",
            },
            "append": {
                "type": "BOOLEAN",
                "description": "For write: add to the end instead of replacing",
            },
            "name": {"type": "STRING", "description": "File name to search for"},
            "extension": {
                "type": "STRING",
                "description": "File extension to search (e.g. .pdf)",
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of results for largest",
            },
        },
        "required": ["action"],
    },
    "handler": file_controller,
}
