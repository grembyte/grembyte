"""Hotkey messages on KDE Plasma, with per-script timing and custom positions."""

import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import (  # pylint: disable=import-error,no-name-in-module
    QCoreApplication, QProcess, QThread, QTimer,
)

from grembyte.core.settings import DEFAULT_OVERLAY_MS


def is_plasma():
    """Whether this is a Plasma desktop session, on Wayland or X11."""
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    return sys.platform.startswith("linux") and (
        "KDE" in desktops or os.environ.get("KDE_FULL_SESSION") == "true")


def show_osd(text, position="plasma", duration_ms=DEFAULT_OVERLAY_MS, tone=None):
    """Keep Plasma's showText for the defaults. It accepts neither position nor duration."""
    if not is_plasma():
        return
    app = QCoreApplication.instance()
    if not os.environ.get("DISPLAY") or app is None:
        _plasma_osd(text)
        return

    def show():
        process = app.findChild(_OverlayProcess)
        if position == "plasma" and duration_ms == DEFAULT_OVERLAY_MS and "\n" not in text:
            if process is not None:
                process.dismiss()
            _plasma_osd(text)
            return
        location = "middle_center" if position == "plasma" else position
        (process or _OverlayProcess(app)).display(text, location, duration_ms, tone)

    # A worker can report the result from a different thread.
    if QThread.currentThread() == app.thread():
        show()
    else:
        QTimer.singleShot(0, app, show)


class _OverlayProcess(QProcess):
    """One X11 helper per GUI or CLI, started for a custom position or duration.

    Qt selects the window system at startup. The GUI may be using Wayland,
    and the CLI has no GUI at all. The helper uses the same X display as
    the hotkey reader and exits when our end of the pipe closes.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.setWorkingDirectory(str(Path(__file__).resolve().parents[2]))
        self.setStandardErrorFile(QProcess.nullDevice())
        self._pending = None
        self.readyReadStandardOutput.connect(self._shown)
        self.errorOccurred.connect(self._fallback)
        self.finished.connect(self._fallback)

    def display(self, text, position, duration_ms, tone=None):
        self._pending = text
        if self.state() == QProcess.ProcessState.NotRunning:
            self.start(sys.executable, ["-m", "grembyte.ui.hotkey_overlay"])
        message = [text, position, duration_ms]
        if tone:
            message.append(tone)
        self.write((json.dumps(message) + "\n").encode())

    def dismiss(self):
        """Clear a long-running custom overlay when the next hotkey uses Plasma."""
        self._pending = None
        if self.state() != QProcess.ProcessState.NotRunning:
            self.write(b"null\n")

    def _shown(self):
        self.readAllStandardOutput()
        self._pending = None

    def _fallback(self):
        # A missing xcb plugin or an inaccessible display must not lose feedback.
        if self._pending is not None:
            text, self._pending = self._pending, None
            _plasma_osd(text)


def _plasma_osd(text):
    """Send text to the running shell without waiting for it or starting one."""
    # pylint: disable=import-outside-toplevel
    try:
        # Optional, and usable with just the QCoreApplication of grembyte-cli.
        from PySide6.QtDBus import QDBusConnection, QDBusMessage  # pylint: disable=import-error,no-name-in-module

        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        message = QDBusMessage.createMethodCall(
            "org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText")
        message.setAutoStartService(False)
        message.setArguments(["", text])  # icon name, text
        bus.send(message)
    except (ImportError, OSError, RuntimeError):
        pass  # The script already ran. Feedback is optional.
