"""The one Qt application of a test process.

A test that drops the last reference to it also destroys Qt objects that other
modules keep, and whichever Qt test runs next fails.
"""

from PyQt6.QtCore import QCoreApplication, Qt
from PyQt6.QtWidgets import QApplication

_app = None


def qt_app() -> QApplication:
    global _app
    if QApplication.instance() is None:
        # Lets a later test import QtWebEngine, as the desktop application does.
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    _app = QApplication.instance() or QApplication([])
    return _app
