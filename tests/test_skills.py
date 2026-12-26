"""Skills: instructions that are read when needed. Those of the person are
theirs to change; a folder is copied, never run, and never leads outside."""

import pytest

from core import skills


@pytest.fixture(autouse=True)
def own(tmp_path, monkeypatch):
    folder, off = tmp_path / "own", {}
    monkeypatch.setattr(skills, "own_dir", lambda: folder)
    monkeypatch.setattr(skills, "_off", lambda: off)
    return off


def test_the_shipped_ones_are_complete_and_told_to_the_model(own):
    every = skills.every()
    assert len(every) >= 7 and all(one.name and one.about and one.text for one in every)
    first = every[0]
    assert f"- {first.id}: {first.name}." in skills.for_prompt()
    assert first.text in skills.read(first.id)
    own[first.id] = False
    assert f"- {first.id}:" not in skills.for_prompt()
    assert skills.read(first.id).startswith("status=failed")
    with pytest.raises(skills.SkillError):
        skills.remove(first.id)


def test_a_skill_is_written_changed_and_removed():
    made = skills.create("Отчёт", 'когда нужен "отчёт"', "1. Собери.\n2. Напиши.")
    assert made.own and made.name == "Отчёт" and made.id.startswith("skill-")
    assert skills.create("Отчёт", "ещё", "x").id == f"{made.id}-2"
    skills.change(made.id, text="Иначе.")
    assert skills.get(made.id).text == "Иначе." and skills.get(made.id).name == "Отчёт"
    skills.remove(made.id)
    assert skills.get(made.id) is None
    for empty in (("", "a", "b"), ("a", " ", "b"), ("a", "b", "\n")):
        with pytest.raises(skills.SkillError):
            skills.create(*empty)


def test_a_folder_is_copied_and_never_left(tmp_path):
    source = tmp_path / "from"
    (source / "more").mkdir(parents=True)
    (source / "SKILL.md").write_text(
        "---\nname: Brand\ndescription: >\n  When a text\n  is ours.\n---\nBe kind.",
        encoding="utf-8",
    )
    (source / "more" / "words.md").write_text("hello", encoding="utf-8")
    (tmp_path / "secret.md").write_text("private", encoding="utf-8")
    made = skills.add_folder(str(source))
    assert (made.about, made.text) == ("When a text is ours.", "Be kind.")
    assert "more/words.md" in skills.read(made.id)
    assert "hello" in skills.read(made.id, "more/words.md")
    for outside in ("../../secret.md", str(tmp_path / "secret.md"), "more"):
        assert skills.read(made.id, outside).startswith("status=failed")
    for wrong in ("from", str(tmp_path / "nothing")):
        with pytest.raises(skills.SkillError):
            skills.add_folder(wrong)
