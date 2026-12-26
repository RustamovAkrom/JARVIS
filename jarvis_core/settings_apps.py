"""The settings page of the connected apps.

What starts a program on this computer comes from the list that ships with
JARVIS (`core/connected_apps/catalog.py`). A window cannot name a program of
its own: that would let whoever speaks for the window run anything.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jarvis_core.app_directory import DIRECTORY, DirectoryApp, connection_id
from jarvis_core.setting import (
    Group,
    Refused,
    Setting,
    _choice,
    _first_sentence,
    _t,
    _text,
    _toggle,
)
from jarvis_core.shelf import ADD, CONNECTOR

_SIGN_IN = {"github": "github", "google_calendar": "google"}
_TELEGRAM = "telegram_personal"
_TELEGRAM_MAY = (
    ("list_chats", "List chat metadata"),
    ("search_messages", "Search messages"),
    ("read_recent_messages", "Read recent messages"),
    ("read_history", "Read full history"),
    ("read_media", "Read media"),
    ("send_messages", "Send messages"),
    ("reply_messages", "Reply to messages"),
    ("forward_messages", "Forward messages"),
    ("edit_messages", "Edit messages"),
    ("delete_messages", "Delete messages"),
    ("contacts", "Access contacts"),
)
_STATUS = {
    "connected": "Connected",
    "connecting": "Connecting…",
    "error": "Error",
    "disconnected": "Not connected",
    "auth_required": "Not connected",
}
# A connection string holds a password and would be stored as it was typed.
_LEFT_OUT = {"postgres"}
_ICONS = {"github": "git-branch", "google_calendar": "calendar", _TELEGRAM: "send"}
# The page where the first key is given out, and how to get there.
_FIRST = {
    "github": (
        "https://github.com/settings/personal-access-tokens/new",
        (
            "Press “Open the page” and sign in to GitHub.",
            "Give the token a name, choose the projects JARVIS may see and what it may do there, and press “Generate token”.",
            "Copy the token into the field “Or an access token”. The two OAuth fields may stay empty.",
        ),
    ),
    _TELEGRAM: (
        "https://my.telegram.org/apps",
        (
            "Press “Open the page”, sign in with your phone number and create an app with any name.",
            "Copy the API ID and the API hash into the fields below and add your phone number.",
            "Press “Send me a code” and enter the code that Telegram sends you.",
        ),
    ),
}
_ASKED = {
    "<allowed-path>": ("folder", "Folder it may use"),
    "<database-path>": ("text", "Database file"),
}


def _short(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _why(exc: Exception) -> str:
    from core.connected_apps.service import _safe_error

    return _plain(_safe_error(exc))


def _plain(error: str) -> str:
    if "MCP SDK is missing" in error or "No module named 'mcp'" in error:
        return _t("The part for connected apps is not installed.")
    if "FileNotFoundError" in error:
        return _t("The program that this needs is not installed.")
    if "timed out" in error.lower():
        return _t("There was no answer in time.")
    return error[:300]


def _sign_in_to(service, one: DirectoryApp) -> Any:
    from core.connected_apps.models import AppDescriptor, TransportType

    cid, headers = connection_id(one), {}
    if one.sign_in == "browser":
        from core.connected_apps.auth_service import OAuthService

        sign = OAuthService(service.store)
        sign.authorize_mcp_connection(cid, one.url, scopes=list(one.scopes) or None)
        kind = service.store.get_credential(cid, "token_type") or "Bearer"
        headers = {"Authorization": f"{kind} {sign.get_access_token(cid)}"}
    return service.connect_http(
        AppDescriptor(
            id=one.id,
            name=one.name,
            description=one.about,
            source="directory",
            transport=TransportType.HTTP,
            endpoint=one.url,
        ),
        connection_id=cid,
        headers=headers,
    )


class Typed:
    """Fields that are typed first and used by a button."""

    def __init__(self, changed: Callable[[], Any]) -> None:
        self._changed = changed  # the model learns of it
        self._typed: dict[str, str] = {}

    def _type(
        self, id: str, label: str, kind="text", help="", stored="", limit=4000
    ) -> Setting:
        value = self._typed.get(id, stored)

        def keep(text: str) -> str:
            self._typed[id] = text
            return _t("Kept until you connect.") if kind == "secret" else ""

        if kind == "secret":
            one = _text(id, label, "", keep, help, limit=limit, kind=kind)
            return Setting(
                id, kind, one.label, one.help, filled=bool(value), write=one.write
            )
        return _text(id, label, value, keep, help, limit=limit, kind=kind)

    def _need(self, id: str, stored: str = "") -> str:
        if not (value := self._typed.get(id, stored).strip()):
            raise Refused(_t("Fill in every field first."))
        return value

    def _forget(self, prefix: str) -> None:
        for id in [id for id in self._typed if id.startswith(prefix)]:
            del self._typed[id]


def page_button(id: str, address: str) -> Setting:
    """Opens one address that ships with JARVIS."""

    def show(_: str) -> None:
        import webbrowser

        webbrowser.open(address)

    return Setting(id, "action", _t("Open the page"), address, write=show)


class Apps(Typed):
    def __init__(self, changed: Callable[[], Any]) -> None:
        super().__init__(changed)
        self._chats: list[tuple[str, str]] = []
        self._code_sent = False

    @staticmethod
    def _service():
        from core.connected_apps.service import service

        return service

    def groups(self) -> tuple[Group, ...]:
        try:
            service = self._service()
            rows = service.connections()
        except Exception as exc:  # an optional part must not hide the other pages
            return (Group("", (), _why(exc)),)
        there = {str(row.get("app_id") or "").casefold(): row for row in rows}
        groups = [self._connection(service, row) for row in rows]
        for app in service.native_catalog():
            # Gmail and Calendar sign in to Google on cards of their own.
            if app.id == "google_calendar" and app.id not in there:
                continue
            ready = there.get(app.id, {}).get("status") == "connected"
            if not ready:
                groups.append(self._native(service, app, there.get(app.id)))
        known = {str(row["id"]) for row in rows}
        for one in DIRECTORY:
            if connection_id(one) not in known:
                groups.append(self._listed(service, one))
        groups.append(self._catalog(service))
        groups.append(self._address(service))
        return tuple(groups)

    def _connect(self, prefix: str, connect: Callable[[], Any]):
        def write(_: str) -> str:
            try:
                row = connect() or {}
            except Refused:
                raise
            except Exception as exc:
                raise Refused(_why(exc)) from None
            if row.get("status") != "connected":
                raise Refused(_plain(str(row.get("last_error") or _t("Not connected"))))
            self._forget(prefix)
            self._changed()
            return _t("Connected")

        return write

    # ── a connection that exists ─────────────────────────────────────────────

    def _connection(self, service, row: dict) -> Group:
        cid = row["id"]
        id = f"app:{_short(cid)}"
        about = row.get("metadata") or {}
        listed = next((one for one in DIRECTORY if connection_id(one) == cid), None)

        def enable(on: bool) -> str:
            done = service.set_enabled(cid, on) or {}
            self._changed()
            if on and done.get("status") != "connected":
                raise Refused(
                    _plain(str(done.get("last_error") or _t("Not connected")))
                )
            return ""

        def read_alone(on: bool) -> None:
            latest = service.store.get_connection(cid)
            if latest is None:
                raise Refused(_t("This connection no longer exists."))
            latest["metadata"] = {
                **(latest.get("metadata") or {}),
                "auto_approve_read_only": on,
            }
            service.store.upsert_connection(latest)

        def check(_: str) -> str:
            row = service.reconnect(cid, attempts=1) or {}
            if row.get("status") != "connected" and listed:
                return self._connect(id, lambda: _sign_in_to(service, listed))("")
            self._changed()
            if row.get("status") != "connected":
                raise Refused(_plain(str(row.get("last_error") or _t("Not connected"))))
            return _t("Connected")

        def remove(_: str) -> str:
            service.remove(cid)
            self._chats = []
            self._changed()
            return _t("Removed.")

        settings = [
            _toggle(id, "Switched on", row.get("enabled", True), enable, slow=True),
            Setting(
                f"{id}!check", "action", _t("Connect again"), write=check, slow=True
            ),
            _toggle(
                f"{id}:read",
                "Read without asking",
                about.get("auto_approve_read_only") is True,
                read_alone,
                "Its tools that only read then run by themselves.",
                confirm=_t(
                    "Everything this app calls “only reading” will run without a question. Turn it on only for an app you trust. Continue?"
                ),
                confirm_value="on",
            ),
        ]
        if str(row.get("app_id")).casefold() == _TELEGRAM:
            settings += self._telegram_may(service, id, row)
        blocked = set(about.get("blocked_tools") or ())
        for tool in service.tools(cid) if row.get("status") == "connected" else ():
            name = str(tool.get("name"))
            settings.append(
                _toggle(
                    f"{id}:tool:{_short(name)}",
                    name.replace("_", " "),
                    name not in blocked,
                    lambda on, name=name: self._block(service, cid, name, not on),
                    _first_sentence(tool.get("description") or ""),
                )
            )
        settings.append(
            Setting(
                f"{id}!remove",
                "action",
                _t("Remove"),
                confirm=_t(
                    "The connection and its stored sign-in will be deleted. Continue?"
                ),
                write=remove,
                slow=True,
            )
        )
        status = _t(_STATUS.get(str(row.get("status")), "Not connected"))
        error = _plain(str(row.get("last_error") or "")) if row.get("last_error") else ""
        mark = "on" if row.get("status") == "connected" else "problem"
        if not row.get("enabled", True):
            mark, error = "off", ""
        return Group(
            str(row.get("display_name") or row.get("app_id"))[:120],
            tuple(settings),
            error or (_t(listed.about) if listed else ""),
            folded=True,
            headed=True,
            shelf=CONNECTOR,
            state=status if row.get("enabled", True) else _t("Switched off"),
            mark=mark,
            icon=_ICONS.get(str(row.get("app_id")).casefold(), ""),
        )

    def _block(self, service, cid: str, name: str, blocked: bool) -> None:
        try:
            service.set_tool_blocked(cid, name, blocked)
        except ValueError:
            raise Refused(_t("This is no longer available.")) from None
        self._changed()

    def _telegram_may(self, service, id: str, row: dict):
        about = row.get("metadata") or {}
        may = about.get("telegram_permissions") or {}
        allowed = {str(chat) for chat in about.get("telegram_allowed_chats") or ()}

        def permit(key: str):
            return lambda on: (
                service.update_telegram_permissions(row["id"], permissions={key: on})
                and None
            )

        def chat(number: str):
            def write(on: bool) -> None:
                now = (service.store.get_connection(row["id"]) or {}).get("metadata")
                chats = {str(c) for c in (now or {}).get("telegram_allowed_chats", ())}
                chats = chats | {number} if on else chats - {number}
                service.update_telegram_permissions(row["id"], allowed_chats=chats)

            return write

        def load(_: str) -> str:
            try:
                found = service.telegram_chats(row["id"])
                self._chats = [(str(c["chat_id"]), str(c["name"])) for c in found]
            except Exception as exc:
                raise Refused(_why(exc)) from None
            return _t("Found: {count}. Choose above.", count=len(self._chats))

        for key, label in _TELEGRAM_MAY:
            yield _toggle(f"{id}:may:{key}", label, may.get(key), permit(key))
        names = dict(self._chats)
        for number in [*names, *sorted(allowed - set(names))]:
            yield _toggle(
                f"{id}:chat:{number}",
                _t("Chat: {name}", name=names.get(number) or number),
                number in allowed,
                chat(number),
            )
        yield Setting(
            f"{id}!chats",
            "action",
            _t("Load the chats"),
            _t("JARVIS may use only the chats you switch on."),
            write=load,
            slow=True,
        )

    # ── apps that JARVIS knows by itself ─────────────────────────────────────

    def _native(self, service, app, row: dict | None) -> Group:
        id = f"new:{app.id}"
        if app.id == _TELEGRAM:
            settings = self._telegram_login(service, id)
        else:
            settings = self._sign_in(service, id, app, row)
        page, steps = _FIRST.get(app.id, ("", ()))
        if page:
            settings = (page_button(f"{id}!page", page), *settings)
        return Group(
            app.name,
            tuple(settings),
            _t(app.description),
            folded=True,
            shelf=CONNECTOR,
            state=_t("Not connected"),
            icon=_ICONS.get(app.id, ""),
            steps=tuple(_t(one) for one in steps),
        )

    def _listed(self, service, one: DirectoryApp) -> Group:
        """An app of the directory, which one button connects."""
        id = f"new:{one.id}"
        browser = one.sign_in == "browser"
        return Group(
            one.name,
            (
                Setting(
                    f"{id}!",
                    "action",
                    _t("Connect"),
                    _t(
                        "The page of the app opens. Sign in there and allow JARVIS; nothing has to be copied."
                        if browser
                        else "No account is needed."
                    ),
                    write=self._connect(id, lambda: _sign_in_to(service, one)),
                    slow=True,
                ),
            ),
            _t(one.about),
            folded=True,
            shelf=CONNECTOR,
            state=_t("Not connected"),
        )

    def _sign_in(self, service, id: str, app, row: dict | None):
        cid = (row or {}).get("id") or f"{app.id.replace('_', '-')}-native"
        client = service.store.get_credential(cid, "oauth_client_id")
        secret = service.store.get_credential(cid, "oauth_client_secret")

        def connect() -> Any:
            return service.reauthorize_native_oauth(
                app.id,
                _SIGN_IN[app.id],
                client_id=self._need(f"{id}:client", client),
                client_secret=self._need(f"{id}:secret", secret)
                if app.id == "github"
                else self._typed.get(f"{id}:secret", secret),
                connection_id=cid,
            )

        yield self._type(f"{id}:client", "OAuth client ID", stored=client)
        yield self._type(f"{id}:secret", "OAuth client secret", "secret", stored=secret)
        yield Setting(
            f"{id}!",
            "action",
            _t("Sign in"),
            _t("The browser opens for it."),
            write=self._connect(id, connect),
            slow=True,
        )
        if app.id == "github":

            def with_token(token: str) -> str:
                if not token.strip():
                    return ""
                return self._connect(
                    id,
                    lambda: service.connect_native(
                        app.id, access_token=token.strip(), connection_id=cid
                    ),
                )("")

            yield Setting(
                f"{id}:token",
                "secret",
                _t("Or an access token"),
                _t("A fine-grained token is best. It is checked at once."),
                write=with_token,
                slow=True,
            )

    def _telegram_login(self, service, id: str):
        def send(_: str) -> str:
            phone = self._need(f"{id}:phone")
            number, secret = self._need(f"{id}:api"), self._need(f"{id}:hash")
            if not number.isdigit():
                raise Refused(_t("The API ID is a number."))
            try:
                service.begin_telegram_login(
                    api_id=number, api_hash=secret, phone=phone
                )
            except Exception as exc:
                raise Refused(_why(exc)) from None
            self._code_sent = True
            return _t("Telegram has sent you a code. Enter it below.")

        def connect() -> Any:
            done = service.finish_telegram_login(
                phone=self._need(f"{id}:phone"),
                code=self._need(f"{id}:code"),
                password=self._typed.get(f"{id}:password") or None,
            )
            if done.get("two_factor_required"):
                raise Refused(_t("Telegram also asks for your second password."))
            self._code_sent = False
            return done.get("connection")

        yield self._type(f"{id}:api", "API ID", help="You get it at my.telegram.org.")
        yield self._type(f"{id}:hash", "API hash", "secret")
        yield self._type(f"{id}:phone", "Phone number", help="With + and the country.")
        yield Setting(
            f"{id}!code", "action", _t("Send me a code"), write=send, slow=True
        )
        if self._code_sent:
            yield self._type(f"{id}:code", "Code from Telegram")
            yield self._type(
                f"{id}:password",
                "Second password",
                "secret",
                "Only if you have set one in Telegram.",
            )
            yield Setting(
                f"{id}!",
                "action",
                _t("Sign in"),
                write=self._connect(id, connect),
                slow=True,
            )

    # ── MCP servers ──────────────────────────────────────────────────────────

    def _catalog(self, service) -> Group:
        from core.connected_apps.catalog import list_templates
        from core.connected_apps.models import AppDescriptor, TransportType

        known = {one.id: one for one in list_templates() if one.id not in _LEFT_OUT}
        id = "new:ready"

        def pick(name: str) -> None:
            self._forget(id)
            self._typed[id] = name

        chosen = known.get(self._typed.get(id, ""))
        settings = [
            _choice(
                id,
                "Which one",
                chosen.id if chosen else "",
                [
                    ("", _t("Not chosen")),
                    *((one.id, one.name) for one in known.values()),
                ],
                pick,
                chosen.description if chosen else "",
                translated=False,
            )
        ]
        if chosen:
            asked = [arg for arg in chosen.args if arg in _ASKED]

            def connect() -> Any:
                values = {arg: self._need(f"{id}:{arg.strip('<>')}") for arg in asked}
                for arg, value in values.items():
                    path = Path(value)
                    right = path.is_dir() if arg == "<allowed-path>" else path.is_file()
                    if not (path.is_absolute() and right):
                        raise Refused(_t("“{path}” was not found.", path=value))
                args = [values.get(arg, arg) for arg in chosen.args]
                return service.connect_stdio(
                    AppDescriptor(
                        id=f"catalog-{chosen.id}",
                        name=chosen.name,
                        description=chosen.description,
                        source="catalog",
                        transport=TransportType.STDIO,
                        command=chosen.command,
                        args=args,
                        env={k: self._need(f"{id}:{k}") for k in chosen.env_keys},
                    ),
                    # The same one again replaces itself.
                    connection_id=f"catalog-{chosen.id}-{_short(repr(args))}",
                )

            for arg in asked:
                kind, label = _ASKED[arg]
                settings.append(self._type(f"{id}:{arg.strip('<>')}", label, kind))
            for key in chosen.env_keys:
                settings.append(self._type(f"{id}:{key}", key, "secret"))
            settings.append(
                Setting(
                    f"{id}!",
                    "action",
                    _t("Connect"),
                    confirm=_t(
                        "This starts a program on your computer and may download it first: {command}. Continue?",
                        command=" ".join((chosen.command, *chosen.args)),
                    ),
                    write=self._connect(id, connect),
                    slow=True,
                )
            )
        return Group(
            _t("Add one from the list"),
            tuple(settings),
            _t("Programs that give JARVIS more tools."),
            folded=True,
            shelf=ADD,
            icon="terminal",
        )

    def _address(self, service) -> Group:
        from core.connected_apps.models import AppDescriptor, TransportType
        from core.connected_apps.providers import list_providers

        id = "new:address"
        way = self._typed.get(f"{id}:way", "token")
        browser = way != "token"

        def pick(part: str):
            return lambda value: self._typed.__setitem__(f"{id}:{part}", value)

        def connect() -> Any:
            name, url = self._need(f"{id}:name"), self._need(f"{id}:url")
            if not re.fullmatch(r"https?://[^\s/@]+(/\S*)?", url):
                raise Refused(_t("An address that begins with https://."))
            sse = self._typed.get(f"{id}:kind") == "sse"
            cid = f"address-{_short(url)}"
            headers = {}
            if browser:
                from core.connected_apps.auth_service import OAuthService

                sign = OAuthService(service.store)
                client = self._need(f"{id}:client")
                more = {
                    "scopes": self._typed.get(f"{id}:scopes", "").split() or None,
                    "client_secret": self._typed.get(f"{id}:secret", ""),
                }
                if way == "mcp":
                    sign.authorize_mcp_connection(cid, url, client, **more)
                else:
                    sign.authorize_connection(cid, way, client, **more)
                token = sign.get_access_token(cid)
                kind = service.store.get_credential(cid, "token_type") or "Bearer"
                headers = {"Authorization": f"{kind} {token}"}
            elif token := self._typed.get(f"{id}:token"):
                headers = {"Authorization": f"Bearer {token}"}
            call = service.connect_sse if sse else service.connect_http
            return call(
                AppDescriptor(
                    id=cid,
                    name=name[:120],
                    description="Custom MCP server",
                    source="user",
                    transport=TransportType.SSE if sse else TransportType.HTTP,
                    endpoint=url,
                ),
                connection_id=cid,
                headers=headers,
            )

        settings = [
            self._type(f"{id}:name", "Name"),
            self._type(f"{id}:url", "Address", help="It begins with https://."),
            _choice(
                f"{id}:kind",
                "Connection",
                self._typed.get(f"{id}:kind", "http"),
                [("http", "HTTP"), ("sse", "SSE")],
                pick("kind"),
                translated=False,
            ),
            _choice(
                f"{id}:way",
                "How to sign in",
                way,
                [
                    ("token", _t("With a token, or not at all")),
                    ("mcp", _t("In the browser")),
                    *((p.id, p.name) for p in list_providers()),
                ],
                pick("way"),
                translated=False,
            ),
        ]
        if browser:
            settings += [
                self._type(f"{id}:client", "OAuth client ID"),
                self._type(f"{id}:secret", "OAuth client secret", "secret"),
                self._type(f"{id}:scopes", "Permissions", help="Separated by spaces."),
            ]
        else:
            settings.append(self._type(f"{id}:token", "Token", "secret"))
        settings.append(
            Setting(
                f"{id}!",
                "action",
                _t("Connect"),
                write=self._connect(id, connect),
                slow=True,
            )
        )
        return Group(
            _t("Add one by its address"),
            tuple(settings),
            _t("An MCP server in the network."),
            folded=True,
            shelf=ADD,
            icon="link",
        )
