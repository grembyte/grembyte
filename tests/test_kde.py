"""KDE Plasma's on-screen display, without contacting the user's session bus."""

import json
import sys
from types import SimpleNamespace

import pytest

from grembyte.platform import kde
from tests.test_hotkeys import fixture_qt_app  # pylint: disable=unused-import


def test_plasma_session(monkeypatch):
    monkeypatch.setattr(kde.sys, "platform", "linux")
    monkeypatch.delenv("KDE_FULL_SESSION", raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert kde.is_plasma()
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    assert not kde.is_plasma()
    monkeypatch.delenv("XDG_CURRENT_DESKTOP")
    monkeypatch.setenv("KDE_FULL_SESSION", "true")
    assert kde.is_plasma()
    monkeypatch.setattr(kde.sys, "platform", "win32")
    assert not kde.is_plasma()


def test_missing_qt_dbus_is_harmless(monkeypatch):
    monkeypatch.setattr(kde, "is_plasma", lambda: True)
    monkeypatch.setitem(sys.modules, "PySide6.QtDBus", None)
    kde.show_osd("Gold")


def test_osd_sends_text_without_starting_plasma_or_waiting_for_a_reply(monkeypatch):
    dbus = pytest.importorskip("PySide6.QtDBus")
    sent = []
    bus = SimpleNamespace(isConnected=lambda: True, send=sent.append)
    monkeypatch.setattr(dbus, "QDBusConnection", SimpleNamespace(sessionBus=lambda: bus))
    monkeypatch.setattr(kde, "is_plasma", lambda: True)
    kde.show_osd("Gold – Ausgeführt")
    message, = sent
    assert message.service() == "org.kde.plasmashell"
    assert message.path() == "/org/kde/osdService"
    assert message.interface() == "org.kde.osdService"
    assert message.member() == "showText"
    assert not message.autoStartService()
    assert message.arguments() == ["", "Gold – Ausgeführt"]

    bus.isConnected = lambda: False
    kde.show_osd("Gold")
    bus.isConnected = lambda: True
    monkeypatch.setattr(kde, "is_plasma", lambda: False)
    kde.show_osd("Gold")
    assert len(sent) == 1


def test_custom_positions_on_a_screen_left_of_the_primary():
    # pylint: disable=import-outside-toplevel
    from PySide6.QtCore import QPoint, QRect, QSize  # pylint: disable=import-error,no-name-in-module
    from grembyte.core import settings
    from grembyte.ui.hotkey_overlay import overlay_origin

    area = QRect(-1200, 40, 1200, 800)
    size = QSize(200, 40)
    positions = {
        "top_left": (-1176, 64), "top_center": (-700, 64), "top_right": (-224, 64),
        "middle_left": (-1176, 420), "middle_right": (-224, 420),
        "bottom_left": (-1176, 776), "bottom_center": (-700, 776), "bottom_right": (-224, 776),
    }
    assert set(settings.BY_KEY["hotkey_overlay_position"].choices) == {"plasma", *positions}
    for position, expected in positions.items():
        assert overlay_origin(area, size, position) == QPoint(*expected)
    assert overlay_origin(area, size, "middle_center") == QPoint(-700, 420)
    assert overlay_origin(area, area.size(), "bottom_right") == area.topLeft()


def test_overlay_reuses_its_window_and_keeps_input_with_the_game(qt_app):
    # pylint: disable=import-outside-toplevel,protected-access
    from PySide6.QtCore import Qt  # pylint: disable=import-error,no-name-in-module
    from PySide6.QtTest import QTest  # pylint: disable=import-error,no-name-in-module
    from grembyte.ui import hotkey_overlay

    overlay = hotkey_overlay.HotkeyOverlay()
    try:
        overlay.display("A long script name – Completed", "top_left")
        qt_app.processEvents()
        assert overlay.isVisible()
        assert overlay._timeout.interval() == 1800
        assert overlay.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput
        assert overlay.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert overlay.label.textFormat() == Qt.TextFormat.PlainText
        assert overlay.grab().toImage().pixelColor(12, 12).alpha() > 0
        width = overlay.width()
        overlay.display("Progress – " + "W" * 1000, "top_right", 4700)
        assert overlay._timeout.interval() == 4700
        assert overlay.label.text().endswith("…")
        assert overlay.width() <= overlay.screen().availableGeometry().width()
        overlay.display("Boost – Enabled\n6 of 6 enabled", "bottom_left", 3500, "success")
        assert overlay.label.text().splitlines() == ["Boost – Enabled", "6 of 6 enabled"]
        assert overlay.height() >= 2 * overlay.label.fontMetrics().height()
        assert "border-left" in overlay.label.styleSheet()
        overlay.display("A – Failed", "bottom_right", 20)
        assert "border-left" not in overlay.label.styleSheet()
        assert overlay.label.text() == "A – Failed" and overlay.width() < width
        assert overlay._timeout.isActive()
        QTest.qWait(80)
        assert not overlay.isVisible()
    finally:
        overlay.close()
        overlay.deleteLater()


def test_custom_duration_uses_the_helper_even_at_the_default_position(qt_app, monkeypatch):
    # pylint: disable=protected-access
    native, sent = [], []
    monkeypatch.setattr(kde, "is_plasma", lambda: True)
    monkeypatch.setattr(kde, "_plasma_osd", native.append)
    monkeypatch.setenv("DISPLAY", ":0")
    process = kde._OverlayProcess(qt_app)
    monkeypatch.setattr(process, "state", lambda: kde.QProcess.ProcessState.Running)
    monkeypatch.setattr(process, "write", lambda data: sent.append(json.loads(data)))
    try:
        kde.show_osd("Heal", "bottom_left")
        kde.show_osd("Progress", duration_ms=4200)
        kde.show_osd("Gold", "top_right", 3200)
        assert sent == [["Heal", "bottom_left", 1800], ["Progress", "middle_center", 4200],
                        ["Gold", "top_right", 3200]]
        assert not native
        kde.show_osd("Boost – Enabled\n6 of 6 enabled", tone="success")
        assert sent[-1] == ["Boost – Enabled\n6 of 6 enabled", "middle_center", 1800, "success"]
        kde.show_osd("Speed")
        assert sent[-1] is None and native == ["Speed"]
    finally:
        process.setParent(None)
        process.deleteLater()


def test_custom_position_falls_back_to_plasma_without_a_display(qt_app, monkeypatch):
    # pylint: disable=protected-access,unused-argument
    shown = []
    monkeypatch.setattr(kde, "is_plasma", lambda: True)
    monkeypatch.setattr(kde, "_plasma_osd", shown.append)
    monkeypatch.delenv("DISPLAY", raising=False)
    kde.show_osd("Gold", "top_left")
    kde.show_osd("Progress", duration_ms=4500)
    assert shown == ["Gold", "Progress"]


def test_helper_start_failure_falls_back_once(qt_app, monkeypatch, tmp_path):
    # pylint: disable=protected-access
    shown = []
    monkeypatch.setattr(kde, "_plasma_osd", shown.append)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "missing"))
    process = kde._OverlayProcess(qt_app)
    try:
        process.display("Heal", "top_right", 4000)
        assert not process.waitForStarted(2000)
        assert shown == ["Heal"]
    finally:
        process.deleteLater()
