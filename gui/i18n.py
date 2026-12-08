"""Qt widget translation helpers for live interface language changes."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPlainTextEdit,
    QTabBar,
    QTabWidget,
    QTextEdit,
    QWidget,
)

from PyQt6.QtGui import QAction

from memory.translations import translate_from


def retranslate_widget_tree(
    root: QWidget, source_language: str, target_language: str
) -> None:
    """Translate catalog-backed text in a live widget tree, preserving state."""
    widgets = [root, *root.findChildren(QWidget)]
    for widget in widgets:
        if isinstance(widget, QLabel):
            widget.setText(
                translate_from(widget.text(), source_language, target_language)
            )
        elif isinstance(widget, (QAbstractButton, QGroupBox)):
            widget.setText(
                translate_from(widget.text(), source_language, target_language)
            )
        elif isinstance(widget, QMenu):
            widget.setTitle(
                translate_from(widget.title(), source_language, target_language)
            )

        for current, setter in (
            (widget.toolTip(), widget.setToolTip),
            (widget.accessibleName(), widget.setAccessibleName),
            (widget.accessibleDescription(), widget.setAccessibleDescription),
            (widget.windowTitle(), widget.setWindowTitle),
        ):
            if current:
                setter(translate_from(current, source_language, target_language))

        if isinstance(widget, QLineEdit):
            widget.setPlaceholderText(
                translate_from(
                    widget.placeholderText(), source_language, target_language
                )
            )
        elif isinstance(widget, (QPlainTextEdit, QTextEdit)):
            widget.setPlaceholderText(
                translate_from(
                    widget.placeholderText(), source_language, target_language
                )
            )

        if isinstance(widget, QComboBox):
            blocked = widget.blockSignals(True)
            for index in range(widget.count()):
                widget.setItemText(
                    index,
                    translate_from(
                        widget.itemText(index), source_language, target_language
                    ),
                )
            widget.blockSignals(blocked)
        elif isinstance(widget, QTabBar):
            blocked = widget.blockSignals(True)
            for index in range(widget.count()):
                widget.setTabText(
                    index,
                    translate_from(
                        widget.tabText(index), source_language, target_language
                    ),
                )
            widget.blockSignals(blocked)
        elif isinstance(widget, QTabWidget):
            for index in range(widget.count()):
                widget.setTabText(
                    index,
                    translate_from(
                        widget.tabText(index), source_language, target_language
                    ),
                )
        elif isinstance(widget, QListWidget):
            for index in range(widget.count()):
                item = widget.item(index)
                item.setText(
                    translate_from(item.text(), source_language, target_language)
                )
                item.setToolTip(
                    translate_from(item.toolTip(), source_language, target_language)
                )

        if widget.__class__.__name__ == "ProvidersOverlay":
            widget._ui_language = target_language

    for action in root.findChildren(QAction):
        action.setText(translate_from(action.text(), source_language, target_language))
        if action.toolTip():
            action.setToolTip(
                translate_from(action.toolTip(), source_language, target_language)
            )
