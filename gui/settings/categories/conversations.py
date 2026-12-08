"""Privacy controls for local conversation recall and chat history."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QLabel,
    QSpinBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QMessageBox,
)

from gui.components.settings import SettingRow, SettingsSection
from gui.themes.tokens import C, Space
from memory.config_manager import get_conversation_memory, save_conversation_memory
from memory import conversations
from memory.config_manager import get_ui_language
from memory.translations import translate


class ConversationMemoryPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._status_source: tuple[str, dict[str, object]] | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.LG)

        privacy = SettingsSection(
            "Conversation recall",
            "Local transcript storage is opt-in. Stored files remain on this device; "
            "when you ask JARVIS to recall something, matching excerpts are sent "
            "to the active AI provider to answer.",
            translator=self._tr,
        )
        self.enabled = QCheckBox(self._tr("Store new conversations locally"))
        self.enabled.setObjectName("conversation_memory_enabled")
        self.enabled.setAccessibleName(self._tr("Store new conversations locally"))
        self.enabled.setChecked(get_conversation_memory()["enabled"])
        self.enabled.toggled.connect(self._toggle)
        privacy.add_row(
            SettingRow(
                "Local history",
                "Save user and JARVIS transcript text for later search.",
                self.enabled,
                translator=self._tr,
            )
        )

        self.days = QSpinBox()
        self.days.setObjectName("conversation_memory_retention")
        self.days.setRange(1, 3650)
        self.days.setSuffix(self._tr(" days"))
        self.days.setValue(get_conversation_memory()["days"])
        self.days.valueChanged.connect(self._retention)
        privacy.add_row(
            SettingRow(
                "Retention period",
                "Older conversation files are automatically deleted.",
                self.days,
                translator=self._tr,
            )
        )
        layout.addWidget(privacy)

        management = SettingsSection(
            "Stored history",
            "Review storage statistics or permanently remove all conversation history.",
            translator=self._tr,
        )
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color:{C.TEXT_MED};")
        management.add_row(
            SettingRow("Storage", "", self.status, translator=self._tr)
        )

        self.delete_button = QPushButton(self._tr("Delete all conversation history"))
        self.delete_button.setObjectName("conversation_memory_delete_all")
        self.delete_button.clicked.connect(self._delete_all)
        management.add_row(
            SettingRow(
                "Privacy",
                "Delete archived chats, the active chat, legacy history, and local recall transcripts. Saved memory is not affected.",
                self.delete_button,
                translator=self._tr,
            )
        )
        layout.addWidget(management)
        self.refresh()
        layout.addStretch(1)
        self.retranslate()

    @staticmethod
    def _tr(text: str, **values: object) -> str:
        return translate(text, get_ui_language(), **values)

    def retranslate(self) -> None:
        """Refresh static copy and dynamic status without losing status values."""
        for section in self.findChildren(SettingsSection):
            section.retranslate()
        self.enabled.setText(self._tr("Store new conversations locally"))
        self.enabled.setAccessibleName(self._tr("Store new conversations locally"))
        self.days.setSuffix(self._tr(" days"))
        self.delete_button.setText(self._tr("Delete all conversation history"))
        if self._status_source is not None:
            source, values = self._status_source
            self.status.setText(self._tr(source, **values))

    def _set_status(self, source: str, **values: object) -> None:
        self._status_source = source, values
        self.status.setText(self._tr(source, **values))

    def _toggle(self, enabled: bool) -> None:
        save_conversation_memory(enabled=enabled)
        conversations.refresh_settings()
        self.refresh()

    def _retention(self, days: int) -> None:
        save_conversation_memory(days=days)
        conversations.refresh_settings()
        conversations.flush()
        conversations.prune(days)
        self.refresh()

    def _delete_all(self) -> None:
        result = QMessageBox.question(
            self,
            self._tr("Delete local conversation history"),
            self._tr(
                "Delete all locally stored conversation-recall transcript files? Chat archive and saved memories will remain."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return

        if not conversations.flush(timeout=10.0):
            QMessageBox.warning(
                self,
                self._tr("Deletion incomplete"),
                self._tr("Conversation writes are still pending. Please try again."),
            )
            return

        try:
            deleted = conversations.forget(everything=True)
        except Exception as exc:
            QMessageBox.critical(
                self,
                self._tr("Could not delete local history"),
                self._tr(
                    "Deletion failed: {error}",
                    error=f"{type(exc).__name__}: {exc}",
                ),
            )
            self.refresh()
            return

        self.refresh()
        self._set_status(
            "Deleted {count} local history file(s). Chat archive is unchanged.",
            count=deleted,
        )

    def refresh(self) -> None:
        stats = conversations.stats()
        values: dict[str, object] = {
            "exchanges": stats["exchanges"],
            "days": stats["days_with_conversations"],
            "dropped": stats.get("dropped_writes", 0),
        }
        if stats["first"]:
            values.update(first=stats["first"], last=stats["last"])
        self._set_status(
            "{exchanges} recall exchanges across {days} days; dropped writes: {dropped}. First: {first}; last: {last}."
            if stats["first"]
            else "{exchanges} recall exchanges across {days} days; dropped writes: {dropped}. No stored history.",
            **values,
        )
