"""core/names.py - names of people and files, however they are written."""

from __future__ import annotations

import re

_LATIN = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщыэюяқғҳў",
        "a b v g d e e j z i i k l m n o p r s t u f h c ch sh sh i e yu ya k g h u".split(),
        strict=True,
    )
) | {"ь": "", "ъ": ""}


def plain(name: str) -> str:
    """How a name sounds, more or less: people say it in one alphabet and have
    it saved in another ("Камила", "Kamila", "Qamila")."""
    text = "".join(_LATIN.get(c, c) for c in name.casefold())
    for longer, shorter in (
        ("kh", "h"),
        ("x", "h"),
        ("zh", "j"),
        ("y", "i"),
        ("q", "k"),
    ):
        text = text.replace(longer, shorter)
    return " ".join(re.findall(r"[^\W_]+", text))
