"""A click-through hotkey overlay for X11 and XWayland.

Run by grembyte.platform.kde. Each line on stdin carries the translated text,
position and duration, or null to dismiss the overlay. Reuse the window and
restart the timer on subsequent presses.
"""

import json
import os
import sys

from PySide6.QtCore import QPoint, QSocketNotifier, Qt, QTimer  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import QCursor  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QApplication, QHBoxLayout, QLabel, QWidget,
)

from grembyte.core.settings import DEFAULT_OVERLAY_MS
from grembyte.ui.styles.themes import ThemeManager


MARGIN = 24


def overlay_origin(area, size, position):
    """Top left of the overlay in the given screen's logical coordinates."""
    vertical, horizontal = position.split("_")
    width = max(0, area.width() - size.width())
    height = max(0, area.height() - size.height())
    x = {"left": MARGIN, "center": width // 2, "right": width - MARGIN}[horizontal]
    y = {"top": MARGIN, "middle": height // 2, "bottom": height - MARGIN}[vertical]
    return area.topLeft() + QPoint(max(0, min(x, width)), max(0, min(y, height)))


class HotkeyOverlay(QWidget):
    """A message above the game that never takes focus or pointer input."""

    def __init__(self):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint
                         | flags.X11BypassWindowManagerHint | flags.WindowStaysOnTopHint
                         | flags.WindowDoesNotAcceptFocus | flags.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # A translucent top-level label would skip its own background.
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.label)
        self._themes = ThemeManager()
        self._timeout = QTimer(self)
        self._timeout.setTimerType(Qt.TimerType.PreciseTimer)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self.hide)

    def display(self, text, position, duration_ms=DEFAULT_OVERLAY_MS, tone=None):
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        colors = self._themes.load_theme()["colors"]
        stripe = f"border-left: 6px solid {colors[tone]};" if tone else ""
        self.label.setStyleSheet(
            f"background: {colors['surface']}; color: {colors['text']};"
            f"border: 1px solid {colors['border']}; border-radius: 10px;"
            f"font-size: 16px; font-weight: 600; padding: 11px 18px; {stripe}")
        self.label.ensurePolished()
        margins = self.label.contentsMargins()
        available = area.width() - 2 * MARGIN - margins.left() - margins.right()
        metrics = self.label.fontMetrics()
        height = area.height() - 2 * MARGIN - margins.top() - margins.bottom()
        limit = max(1, height // metrics.lineSpacing())
        lines = text.split("\n")
        if len(lines) > limit:
            lines = lines[:limit - 1] + ["…"]
        self.label.setText("\n".join(metrics.elidedText(
            line, Qt.TextElideMode.ElideRight, max(0, available)) for line in lines))
        self.setFixedSize(self.label.sizeHint())
        self.move(overlay_origin(area, self.size(), position))
        self.show()
        self.raise_()
        self._timeout.start(duration_ms)


def main():
    """Use xcb even when the main window uses Wayland. Exit on end of input."""
    app = QApplication([sys.argv[0], "-platform", "xcb;offscreen"])
    if app.platformName() != "xcb":
        return 1
    app.setQuitOnLastWindowClosed(False)
    overlay = HotkeyOverlay()
    notifier = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Type.Read)
    buffer = bytearray()

    def read_messages():
        chunk = os.read(sys.stdin.fileno(), 4096)
        if not chunk:
            notifier.setEnabled(False)
            app.quit()
            return
        buffer.extend(chunk)
        while b"\n" in buffer:
            line, _, rest = buffer.partition(b"\n")
            buffer[:] = rest
            message = json.loads(line)
            if message is None:
                overlay.hide()
                continue
            overlay.display(*message)
            sys.stdout.buffer.write(b"\n")
            sys.stdout.buffer.flush()

    notifier.activated.connect(read_messages)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
