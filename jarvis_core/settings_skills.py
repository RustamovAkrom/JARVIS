"""The skills in the settings: switched, written, taken from a folder, removed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core import skills
from jarvis_core.setting import Group, Refused, Setting, _t, _text, _toggle
from jarvis_core.settings_apps import Typed
from jarvis_core.shelf import ADD, SKILL


def _try(work: Callable[[], Any]) -> Any:
    try:
        return work()
    except skills.SkillError as exc:
        raise Refused(_t(str(exc))) from None


class Skills(Typed):
    def groups(self) -> tuple[Group, ...]:
        cards = [self._card(one) for one in skills.every()]
        return (*cards, self._new(), self._folder())

    def _card(self, skill: skills.Skill) -> Group:
        id = f"skill:{skill.id}"

        def switch(on: bool) -> None:
            skills.switch(skill.id, on)
            self._changed()

        def change(part: str):
            def write(text: str) -> None:
                _try(lambda: skills.change(skill.id, **{part: text}))
                self._changed()

            return write

        def remove(_: str) -> str:
            _try(lambda: skills.remove(skill.id))
            self._changed()
            return _t("Removed.")

        settings = [_toggle(id, "Switched on", skill.on, switch)]
        if skill.own:
            settings += [
                _text(f"{id}:name", "Name", skill.name, change("name")),
                _text(
                    f"{id}:about",
                    "When to use it",
                    skill.about,
                    change("about"),
                    limit=1000,
                ),
                _text(
                    f"{id}:text",
                    "What to do",
                    skill.text,
                    change("text"),
                    limit=skills.MOST_TEXT,
                    kind="long",
                ),
                Setting(
                    f"{id}!remove",
                    "action",
                    _t("Remove"),
                    confirm=_t("The skill and its files will be deleted. Continue?"),
                    write=remove,
                ),
            ]
        return Group(
            skill.name if skill.own else _t(skill.name),
            tuple(settings),
            skill.about if skill.own else _t(skill.about),
            folded=True,
            headed=True,
            shelf=SKILL,
            state=_t("Yours") if skill.own else "",
            mark="on" if skill.on else "off",
            icon="sparkles",
        )

    def _new(self) -> Group:
        id = "new:skill"

        def create(_: str) -> str:
            parts = [self._need(f"{id}:{one}") for one in ("name", "about", "text")]
            made = _try(lambda: skills.create(*parts))
            self._forget(id)
            self._changed()
            return _t("The skill “{name}” is ready.", name=made.name)

        return Group(
            _t("Write a skill"),
            (
                self._type(f"{id}:name", "Name", help="For example: Report for my boss."),
                self._type(
                    f"{id}:about",
                    "When to use it",
                    help="For example: when I ask for the weekly report.",
                ),
                self._type(
                    f"{id}:text",
                    "What to do",
                    "long",
                    "Step by step, in your own words.",
                    limit=skills.MOST_TEXT,
                ),
                Setting(f"{id}!", "action", _t("Create the skill"), write=create),
            ),
            _t("Explain to JARVIS once how you want some work done."),
            folded=True,
            shelf=ADD,
            icon="pen-line",
        )

    def _folder(self) -> Group:
        id = "new:skill-folder"

        def add(_: str) -> str:
            path = self._need(f"{id}:path")
            made = _try(lambda: skills.add_folder(path))
            self._forget(id)
            self._changed()
            return _t("The skill “{name}” is ready.", name=made.name)

        return Group(
            _t("Add a skill from a folder"),
            (
                self._type(
                    f"{id}:path",
                    "Folder of the skill",
                    "folder",
                    "The one with the file SKILL.md. JARVIS keeps a copy.",
                ),
                Setting(f"{id}!", "action", _t("Add the skill"), write=add),
            ),
            _t("Skills made for Claude work here too. Programs in them are not started."),
            folded=True,
            shelf=ADD,
            icon="folder",
        )
