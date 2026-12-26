"""A quiz on the stage, see gui.stage: one question at a time, then the result
goes to the assistant, which marks what cannot be marked here."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.qt.QtCore import Qt
from core.qt.QtWidgets import QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from jarvis_core.setting import _t

_MARK = (
    "Mark every question flagged NEEDS MARKING yourself: accept an answer that "
    "means the same thing. Then tell them how they did in their own language: "
    "the score, what they got wrong and why, in a couple of sentences. Offer "
    "another round only if it fits. Remember something only if it would still "
    "matter next week, such as the subject they are working through; not a score."
)


def report(topic: str, results: list[dict]) -> str:
    """What the assistant is told when the last question is answered."""
    states = {True: "correct", False: "wrong"}
    right = sum(one["correct"] is True for one in results)
    unsure = sum(one["correct"] is None for one in results)
    lines = [
        f"[QUIZ_DONE] topic={topic or 'general'} | "
        f"auto-marked {right}/{len(results)} correct"
        + (f", {unsure} still need your marking" if unsure else "")
    ]
    lines += [
        f"{i}. [{one['type']}] {one['question']} | they answered: "
        f"{one['given'] or '(blank)'} | expected: {one['answer']} | "
        f"{states.get(one['correct'], 'NEEDS MARKING')}"
        for i, one in enumerate(results, 1)
    ]
    return "\n".join([*lines, _MARK])


class Quiz(QWidget):
    def __init__(self, tell: Callable[[str], None], done: Callable[[], None]):
        super().__init__()
        self._tell, self._done = tell, done
        self._topic = ""
        self._questions: list[dict] = []
        self._grade: Any = None
        self._results: list[dict] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(48, 40, 48, 40)
        self._layout.setSpacing(12)

    def begin(self, topic: str, questions: list, grade: Any) -> None:
        self._topic, self._questions, self._grade = topic, list(questions), grade
        self._results = []
        self._ask()

    def _label(self, text: str, name: str = "") -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        self._layout.addWidget(label)
        return label

    def _ask(self) -> None:
        while item := self._layout.takeAt(0):
            if (old := item.widget()) is not None:
                old.hide()
                old.deleteLater()
        question = self._questions[len(self._results)]
        self._label(f"{len(self._results) + 1} / {len(self._questions)}", "soft")
        self._label(question.get("question", ""), "question")
        self._answers: list[QWidget] = []
        for text in question.get("options") or []:
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, given=text: self.answer(given))
            self._answers.append(button)
        if not self._answers:
            line = QLineEdit()
            line.setPlaceholderText(_t("Your answer"))
            line.returnPressed.connect(lambda: self.answer(line.text()))
            send = QPushButton(_t("Answer"))
            send.setObjectName("main")
            send.clicked.connect(lambda: self.answer(line.text()))
            self._answers = [line, send]
        for one in self._answers:
            self._layout.addWidget(one)
        self._layout.addStretch(1)

    @staticmethod
    def _name(one: QWidget, name: str) -> None:
        """Another name is another look, once the style is read again."""
        one.setObjectName(name)
        one.style().unpolish(one)
        one.style().polish(one)

    def answer(self, given: str) -> None:
        question = self._questions[len(self._results)]
        correct = None
        if callable(self._grade):
            try:
                correct = self._grade(question, given)
            except Exception as exc:
                print(f"[Quiz] not marked: {type(exc).__name__}")
        self._results.append(
            {
                "question": question.get("question", ""),
                "type": question.get("type", ""),
                "given": str(given or "").strip(),
                "answer": question.get("answer", ""),
                "correct": correct,
            }
        )
        for one in self._answers:
            one.setEnabled(False)
            text = one.text().strip().casefold()
            if question.get("options") and correct is not None:
                if text == str(question.get("answer", "")).strip().casefold():
                    self._name(one, "right")
                elif text == str(given or "").strip().casefold() and not correct:
                    self._name(one, "wrong")
        told = {
            True: _t("Correct"),
            False: _t("The answer is: {answer}", answer=question.get("answer", "")),
        }.get(correct, _t("JARVIS will go over this one with you."))
        self._layout.takeAt(self._layout.count() - 1)  # the empty room below
        self._label("\n".join(filter(None, [told, question.get("note")])))
        last = len(self._results) == len(self._questions)
        forward = QPushButton(_t("Finish") if last else _t("Next"))
        forward.setObjectName("main")
        forward.clicked.connect(self._finish if last else self._ask)
        self._layout.addWidget(forward)
        self._layout.addStretch(1)
        forward.setFocus()

    def _finish(self) -> None:
        self._done()
        self._tell(report(self._topic, self._results))
