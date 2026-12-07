"""General settings migrated from the legacy controls drawer."""

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QComboBox, QLabel, QVBoxLayout, QWidget

from gui.components.settings import SettingRow, SettingsSection
from gui.themes.tokens import C, Space
from gui.themes.typography import TypeScale, ui_font
from gui.components.country_options import country_options
from memory.translations import translate


class GeneralSettingsPage(QWidget):
    """Uses injected state readers and existing owner handlers."""

    def __init__(
        self,
        state: dict[str, Callable[[], bool]],
        actions: dict[str, Callable[[], None]],
        languages: dict[str, str],
        current_language: Callable[[], str],
        language_changed: Callable,
        countries: list[tuple[str, str]] | None = None,
        current_country: Callable[[], str] | None = None,
        country_changed: Callable | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._state = state
        self._actions = actions
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.LG)
        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet(f"color:{C.RED};")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        basics = SettingsSection(
            "Application behavior",
            "Startup and everyday application preferences.",
            translator=self._tr,
        )
        layout.addWidget(basics)
        self._add_toggle(
            basics,
            "Auto-start",
            "Launch JARVIS when you sign in to this computer.",
            "autostart",
            "autostart",
        )
        self._add_toggle(
            basics,
            "Morning brief",
            "Enable the scheduled daily brief.",
            "morning_brief",
            "morning_brief",
        )
        self._add_toggle(
            basics,
            "Fullscreen",
            "Use the full screen for the JARVIS workspace. Shortcut: F11.",
            "fullscreen",
            "fullscreen",
        )

        language = SettingsSection(
            "Language & region",
            "Choose your interface language and preferred country or region in one place.",
            translator=self._tr,
        )
        self.language_combo = QComboBox()
        self.language_combo.setObjectName("app_language")
        self.language_combo.setAccessibleName(self._tr("Interface language"))
        self.language_combo.setAccessibleDescription(
            self._tr("Choose the interface language. Changes apply as you navigate.")
        )
        for code, name in languages.items():
            self.language_combo.addItem(name, code)
        self.language_combo.currentIndexChanged.connect(language_changed)
        language.add_row(
            SettingRow(
                "Interface language",
                "Choose a supported language. Changes apply as you navigate.",
                self.language_combo,
                translator=self._tr,
            )
        )
        self._current_language = current_language
        self._current_country = current_country or (lambda: "")
        self.country_combo = QComboBox()
        self.country_combo.setObjectName("country_code")
        self.country_combo.setAccessibleName(self._tr("Country or region"))
        self.country_combo.addItem(self._tr("Select your country or region"), "")
        for code, name in countries or country_options():
            self.country_combo.addItem(name, code)
        selected_country = (current_country() if current_country else "") or ""
        country_index = self.country_combo.findData(selected_country)
        self.country_combo.setCurrentIndex(country_index if country_index >= 0 else 0)
        if country_changed is not None:
            self.country_combo.currentIndexChanged.connect(country_changed)
        language.add_row(
            SettingRow(
                "Country or region",
                "Your country or region is saved separately from your interface language. You can change it at any time.",
                self.country_combo,
                translator=self._tr,
            )
        )
        layout.addWidget(language)

        shortcuts = SettingsSection(
            "Keyboard shortcuts",
            "Available throughout the main JARVIS window.",
            translator=self._tr,
        )
        for name, shortcut in (
            ("Mute microphone", "F4"),
            ("Fullscreen", "F11"),
            ("Interrupt response", "Esc"),
            ("Command palette", "Ctrl+K"),
        ):
            value = QLabel(shortcut)
            value.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            value.setStyleSheet(
                f"color:{C.TEXT}; background:{C.PANEL2}; border:1px solid {C.BORDER}; border-radius:5px; padding:5px 9px;"
            )
            shortcuts.add_row(SettingRow(name, "", value, translator=self._tr))
        layout.addWidget(shortcuts)
        layout.addStretch(1)
        self.refresh_state()

    @staticmethod
    def _tr(text: str) -> str:
        from memory.config_manager import get_ui_language

        return translate(text, get_ui_language())

    def retranslate(self) -> None:
        """Refresh the visible General Settings copy after a language change."""
        for section in self.findChildren(SettingsSection):
            section.retranslate()
        self.language_combo.setAccessibleDescription(
            self._tr("Choose the interface language. Changes apply as you navigate.")
        )
        placeholder = self.country_combo.findData("")
        if placeholder >= 0:
            self.country_combo.setItemText(
                placeholder, self._tr("Select your country or region")
            )

    def _add_toggle(self, section, title, description, setting_id, state_id):
        control = QCheckBox()
        control.setObjectName(setting_id)
        control.setCursor(Qt.CursorShape.PointingHandCursor)
        control.setAccessibleName(title)
        control.setAccessibleDescription(description)
        control.setStyleSheet(
            f"QCheckBox {{ spacing:6px; color:{C.TEXT}; }}"
            f"QCheckBox::indicator {{ width:18px; height:18px; border:1px solid {C.BORDER_B}; border-radius:5px; background:{C.PANEL2}; }}"
            f"QCheckBox::indicator:checked {{ background:{C.PRI}; border-color:{C.PRI}; }}"
            f"QCheckBox:focus {{ color:{C.PRI}; }}"
        )
        control.toggled.connect(
            lambda checked, key=state_id, action=setting_id: self._apply_toggle(
                key, action
            )
        )
        section.add_row(
            SettingRow(title, description, control, translator=self._tr)
        )

    def _apply_toggle(self, state_id: str, action_id: str):
        control = self.findChild(QCheckBox, action_id)
        desired = bool(control.isChecked()) if control is not None else False
        action = self._actions.get(action_id)
        error = ""
        try:
            if action:
                action()
        except Exception as exc:
            error = f"Could not update {action_id.replace('_', ' ')}: {exc}"
        actual = bool(self._state[state_id]())
        if control is not None:
            control.blockSignals(True)
            control.setChecked(actual)
            control.blockSignals(False)
        if not error and actual != desired:
            error = "The requested change was not applied. Check the system permissions and diagnostic log."
        self.error_label.setText(error)
        self.error_label.setVisible(bool(error))

    def refresh_state(self):
        for setting_id, control in (
            ("autostart", "autostart"),
            ("morning_brief", "morning_brief"),
            ("fullscreen", "fullscreen"),
        ):
            widget = self.findChild(QCheckBox, control)
            if widget is not None:
                widget.blockSignals(True)
                widget.setChecked(bool(self._state[setting_id]()))
                widget.blockSignals(False)
        # Keep the region selector synchronized with the persisted profile.
        if hasattr(self, "country_combo"):
            country_index = self.country_combo.findData(self._current_country())
            if (
                country_index >= 0
                and country_index != self.country_combo.currentIndex()
            ):
                self.country_combo.blockSignals(True)
                self.country_combo.setCurrentIndex(country_index)
                self.country_combo.blockSignals(False)
        language_index = self.language_combo.findData(self._current_language())
        if language_index >= 0 and language_index != self.language_combo.currentIndex():
            self.language_combo.blockSignals(True)
            self.language_combo.setCurrentIndex(language_index)
            self.language_combo.blockSignals(False)
