"""The scripts tab: its dialog and texts (running scripts: see test_unreal)."""

import itertools
import json
import os
from pathlib import Path

import pytest

from grembyte.features.scripts import ScriptSpec
from grembyte.ui.localization import language_code, load_translations


@pytest.fixture(name="qt_app", scope="module")
def fixture_qt_app():
    # pylint: disable=import-outside-toplevel
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication  # pylint: disable=import-error,no-name-in-module
    return QApplication.instance() or QApplication([])


def test_both_languages_name_the_same_script_texts():
    folder = Path(__file__).parent.parent / "grembyte" / "ui" / "localization"
    keys = {language: {key for key in json.loads((folder / f"{language}.json").read_text("utf-8"))
                       if key.startswith("scripts.")}
            for language in ("en", "de")}
    assert keys["en"] == keys["de"]


@pytest.mark.parametrize("language, expected", [("de-DE", "de"), ("en_US", "en"),
                                                  ("fr", "en")])
def test_language_code_resolves_supported_script_languages(language, expected):
    assert language_code(language) == expected


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_dialog_builds_a_script_and_rejects_busy_loops(qt_app, language):
    # pylint: disable=import-outside-toplevel,unused-argument
    from grembyte.ui.widgets.scripts import ScriptDialog, timing_text

    translations = load_translations(language)
    dialog = ScriptDialog(translations)
    dialog.label_edit.setText("Heal")
    dialog.code_edit.setPlainText("ctx.find('AlabamaCheatManager').call('GiveHealth', 50);")
    dialog.mode_combo.setCurrentIndex(dialog.mode_combo.findData("repeat"))
    dialog.seconds_spin.setValue(0)
    dialog._accept()  # pylint: disable=protected-access
    assert dialog.spec is None and dialog.error_label.text()

    dialog.seconds_spin.setValue(30)
    dialog._accept()  # pylint: disable=protected-access
    assert dialog.spec == ScriptSpec("ctx.find('AlabamaCheatManager').call('GiveHealth', 50);",
                                     "repeat", 30, True, "Heal")
    assert "30" in timing_text(translations, dialog.spec)

    # Editing keeps whether the script is paused; manual scripts have no delay.
    paused = ScriptSpec("return 1;", "once", 5, False, "Later")
    dialog = ScriptDialog(translations, spec=paused)
    dialog.mode_combo.setCurrentIndex(dialog.mode_combo.findData("manual"))
    assert not dialog.seconds_spin.isEnabled()
    dialog._accept()  # pylint: disable=protected-access
    assert dialog.spec == ScriptSpec("return 1;", "manual", 0.0, False, "Later")


@pytest.mark.parametrize("duration", [None, "bad value", 0, -1, 10**12])
def test_invalid_overlay_times_default_to_the_original_duration(duration):
    assert ScriptSpec("return 1;", overlay_duration_ms=duration).overlay_duration_ms == 1800


def test_manual_and_repeating_scripts_keep_a_hotkey(qt_app):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from PySide6.QtGui import QKeySequence  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui.widgets.scripts import ScriptDialog, timing_text

    # A repeating script's hotkey pauses and resumes it; one that runs once has none
    assert ScriptSpec("return 1;", "repeat", 5, hotkey="F9").hotkey == "F9"
    assert ScriptSpec("return 1;", "once", 5, hotkey="F9").hotkey == ""
    assert ScriptSpec("return 1;", hotkey="shift+ctrl+g").hotkey == "Ctrl+Shift+G"
    translations = load_translations("en")
    dialog = ScriptDialog(translations)
    dialog.code_edit.setPlainText("return 1;")
    dialog.mode_combo.setCurrentIndex(dialog.mode_combo.findData("manual"))
    assert dialog.hotkey_edit.isEnabled()
    dialog.hotkey_edit.setKeySequence(QKeySequence("Ctrl+Shift+G"))
    dialog._accept()
    assert dialog.spec.hotkey == "Ctrl+Shift+G"
    assert "Ctrl+Shift+G" in timing_text(translations, dialog.spec)

    dialog = ScriptDialog(translations, spec=dialog.spec)
    assert dialog.hotkey() == "Ctrl+Shift+G"
    dialog.hotkey_edit.setKeySequence(QKeySequence("Ctrl+Tab"))
    dialog._accept()
    assert dialog.spec is None and "Tab" in dialog.error_label.text()
    dialog.hotkey_edit.setKeySequence(QKeySequence("F9"))
    dialog.mode_combo.setCurrentIndex(dialog.mode_combo.findData("repeat"))
    dialog.seconds_spin.setValue(30)
    assert dialog.hotkey_edit.isEnabled()
    dialog._accept()
    assert dialog.spec.hotkey == "F9"
    assert timing_text(translations, dialog.spec) == "Every 30 s, F9"
    dialog = ScriptDialog(translations, spec=dialog.spec)
    dialog.mode_combo.setCurrentIndex(dialog.mode_combo.findData("once"))
    assert not dialog.hotkey_edit.isEnabled()
    dialog._accept()
    assert dialog.spec.hotkey == ""


def test_the_panel_runs_manual_scripts_by_their_hotkeys(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.core import sounds
    from grembyte.platform import kde
    from grembyte.ui.widgets import scripts
    from tests.test_hotkeys import FakeKeyboard

    keyboard = FakeKeyboard(focused=4242)
    played = []
    monkeypatch.setattr(sounds, "play", played.append)
    shown = []
    monkeypatch.setattr(kde, "show_osd", lambda *args: shown.append(args))
    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    monkeypatch.setattr(scripts, "open_reader", lambda: keyboard)
    panel = scripts.ScriptPanel(load_translations("en"))
    try:
        panel.set_process(4242)
        assert panel._hotkeys is None  # no script has a hotkey
        gold = panel.add_script(ScriptSpec("return 1;", label="Gold", hotkey="Ctrl+G"))
        paused = panel.add_script(ScriptSpec("return 2;", label="Paused", enabled=False,
                                             hotkey="F9"))
        worker = panel._worker
        worker.script_added.emit(gold)
        worker.script_added.emit(paused)
        panel._hotkeys.poll()
        keyboard.down = {"ctrl", "G"}
        panel._hotkeys.poll()
        keyboard.down = {"F9"}
        panel._hotkeys.poll()
        assert [request for request in worker.requests if request[0] == "run"] == [
            ("run", gold, None)]
        assert "Ctrl+G" in panel.log_view.toPlainText()

        # Feedback once the result arrives, only for the run the hotkey started
        assert not shown
        worker.script_ran.emit(gold, {"result": "true", "error": None})
        assert played == [sounds.ON]
        assert shown == [("Gold – Enabled", "plasma", 1800)]
        worker.script_ran.emit(gold, {"result": "1", "error": None})
        assert played == [sounds.ON]
        assert shown == [("Gold – Enabled", "plasma", 1800)]
        keyboard.down = set()
        panel._hotkeys.poll()
        keyboard.down = {"ctrl", "G"}
        panel._hotkeys.poll()
        worker.script_failed.emit(gold, "ReferenceError: x")
        assert played == [sounds.ON, sounds.ERROR]
        assert shown[-1] == ("Gold – Failed", "plasma", 1800)

        # A repeating script's hotkey pauses it and resumes it, with the
        # sounds of switching off and on; listened for while it is paused
        heal = panel.add_script(ScriptSpec("return 3;", "repeat", 10, label="Heal",
                                           hotkey="F8", overlay_duration_ms=3100))
        worker.script_added.emit(heal)
        for down, enabled, sound in ((True, False, sounds.OFF), (False, True, sounds.ON)):
            keyboard.down = set()
            panel._hotkeys.poll()
            keyboard.down = {"F8"}
            panel._hotkeys.poll()
            assert panel._scripts[heal]["spec"].enabled == enabled
            assert worker.requests[-1] == ("update", heal, panel._scripts[heal]["spec"])
            assert played[-1] == sound
        assert "F8: \"Heal\" paused" in panel.log_view.toPlainText()
        assert "F8: \"Heal\" resumed" in panel.log_view.toPlainText()
        assert shown[2:] == [("Heal – Paused", "plasma", 3100), ("Heal – Resumed", "plasma", 3100)]
        # Never run by it
        assert ("run", heal, None) not in worker.requests

        # Without a script with a hotkey it stops listening
        panel.remove_script(gold)
        panel.remove_script(paused)
        panel.remove_script(heal)
        assert not panel._hotkeys._timer.isActive()
    finally:
        panel.shutdown()
        panel.deleteLater()
    assert keyboard.closed


def test_the_address_search_folds_away_and_stays_so(qt_app, tmp_path, monkeypatch):
    # pylint: disable=import-outside-toplevel,protected-access,unused-argument
    import shiboken6  # pylint: disable=import-error,no-name-in-module
    from PySide6.QtCore import QSettings  # pylint: disable=import-error,no-name-in-module
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from grembyte.db import models  # noqa: F401  pylint: disable=unused-import
    from grembyte.db.base import Base
    from grembyte.db.repository.addresses import AddressRepository
    from grembyte.db.repository.hooks import HookRepository
    from grembyte.db.repository.scripts import ScriptRepository
    from grembyte.ui import main_window

    engine = create_engine(f"sqlite:///{tmp_path / 'grembyte.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(main_window, "HookRepository", lambda: HookRepository(sessions))
    monkeypatch.setattr(main_window, "AddressRepository", lambda: AddressRepository(sessions))
    monkeypatch.setattr(main_window, "ScriptRepository", lambda: ScriptRepository(sessions))
    settings_file = str(tmp_path / "settings.ini")
    monkeypatch.setattr(main_window, "QSettings",
                        lambda *_args: QSettings(settings_file, QSettings.Format.IniFormat))

    def open_window():
        window = main_window.MainWindow("de")
        window._refresh_timer.stop()
        return window

    def close(window):
        window.close()
        shiboken6.delete(window)

    try:
        window = open_window()
        file_menu = window.menuBar().actions()[0].menu()
        file_actions = file_menu.actions()
        assert file_actions[-3].isSeparator()
        assert file_actions[-2:] == [window.act_check_gadget, window.act_launch_option]
        assert window.act_check_gadget.isEnabled() == (main_window.sys.platform != "win32")
        assert not window.act_check_gadget.icon().isNull()
        assert not window._scan_area.isHidden() and window.act_scan_area.isChecked()
        window.btn_scan_area.click()
        assert window._scan_area.isHidden() and not window.act_scan_area.isChecked()
        assert window.btn_scan_area.text() == "Adresssuche einblenden"
        assert not window.btn_scan_area.icon().isNull()

        # The tab of tracked addresses counts them, like those of hooks and scripts.
        tab = window.bottom_tabs.indexOf(window._address_box)
        assert window.bottom_tabs.tabText(tab) == "Gemerkte Adressen"
        address_buttons = (window.btn_write_value, window.btn_freeze, window.btn_remove_address)
        assert not any(button.isEnabled() for button in address_buttons)
        window.addr_table.insertRow(0)
        window.addr_table.insertRow(0)
        assert window.bottom_tabs.tabText(tab) == "Gemerkte Adressen (2)"
        # The address actions need a selected address.
        assert not any(button.isEnabled() for button in address_buttons)
        window.addr_table.selectRow(0)
        assert all(button.isEnabled() for button in address_buttons)
        window.addr_table.removeRow(0)
        assert window.bottom_tabs.tabText(tab) == "Gemerkte Adressen (1)"
        assert not any(button.isEnabled() for button in address_buttons)
        window.addr_table.setRowCount(0)
        assert window.bottom_tabs.tabText(tab) == "Gemerkte Adressen"
        close(window)

        # Started again: still folded away; the menu entry shows it again.
        window = open_window()
        assert window._scan_area.isHidden() and not window.act_scan_area.isChecked()
        window.act_scan_area.trigger()
        assert not window._scan_area.isHidden()
        assert window.btn_scan_area.text() == "Adresssuche ausblenden"
        close(window)
        assert QSettings(settings_file, QSettings.Format.IniFormat).value(
            "scan_area_visible", type=bool) is True
    finally:
        engine.dispose()


def test_native_tools_ask_first_in_mono_games(qt_app, tmp_path, monkeypatch):
    # pylint: disable=import-outside-toplevel,protected-access,unused-argument
    import shiboken6  # pylint: disable=import-error,no-name-in-module
    from PySide6.QtWidgets import QMessageBox  # pylint: disable=import-error,no-name-in-module
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from grembyte.db import models  # noqa: F401  pylint: disable=unused-import
    from grembyte.db.base import Base
    from grembyte.db.repository.addresses import AddressRepository
    from grembyte.db.repository.hooks import HookRepository
    from grembyte.db.repository.scripts import ScriptRepository
    from grembyte.engines.registry import engine_by_id
    from grembyte.ui import main_window

    engine = create_engine(f"sqlite:///{tmp_path / 'grembyte.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(main_window, "HookRepository", lambda: HookRepository(sessions))
    monkeypatch.setattr(main_window, "AddressRepository", lambda: AddressRepository(sessions))
    monkeypatch.setattr(main_window, "ScriptRepository", lambda: ScriptRepository(sessions))
    answers, asked = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes], []

    def warning(*args):
        asked.append(args[1])
        return answers.pop(0)

    monkeypatch.setattr(main_window.QMessageBox, "warning", warning)
    window = main_window.MainWindow("de")
    window._refresh_timer.stop()
    try:
        window._current_pid = 4242
        window._engine = engine_by_id("unreal")
        assert window._confirm_native_tools("Trace") and not asked

        window._engine = engine_by_id("mono")
        window._update_catalog_button()
        assert window.act_native_trace.isEnabled()
        assert "Mono-Spiel" in window.act_native_trace.toolTip()
        assert not window._confirm_native_tools("Trace")  # "No"
        assert window._confirm_native_tools("Trace")      # "Yes"
        assert window._confirm_native_tools("Monitor")    # not asked again
        assert asked == ["Trace", "Trace"]
    finally:
        window.close()
        shiboken6.delete(window)
        engine.dispose()


class _FakeScriptWorker:
    """Stands in for ScriptWorker: records the requests; the test answers."""

    # As ScriptWorker's: unique across workers
    _ids = itertools.count(1)

    def __init__(self, pid, _parent=None, _language="en"):
        # pylint: disable=import-outside-toplevel
        self.pid = pid
        from PySide6.QtCore import QObject, Signal  # pylint: disable=import-error,no-name-in-module

        class Signals(QObject):  # pylint: disable=too-few-public-methods
            script_added = Signal(int)
            script_updated = Signal(int)
            script_removed = Signal(int)
            script_failed = Signal(int, str)
            script_ran = Signal(int, object)
            group_step_finished = Signal(int, object)
            lookups_learned = Signal(int, object)
            worker_failed = Signal(str)
            inspected = Signal(int, object)
            inspect_failed = Signal(int, str)
            evaluated = Signal(int, object)
            evaluate_failed = Signal(int, str)
            methods_listed = Signal(int, object)
            methods_failed = Signal(int, str)
            text_fetched = Signal(int, object)
            text_failed = Signal(int, str)
            gas_listed = Signal(int, object)
            gas_failed = Signal(int, str)
            gas_set = Signal(int, object)
            gas_set_failed = Signal(int, str)
            options_listed = Signal(int, object)
            options_failed = Signal(int, str)
            classes_browsed = Signal(int, object)
            browse_failed = Signal(int, str)
            instances_browsed = Signal(int, object)
            instances_failed = Signal(int, str)
            references_resolved = Signal(int, object)
            references_failed = Signal(int, str)
            fields_located = Signal(int, object)
            fields_failed = Signal(int, str)
            statics_read = Signal(int, object)
            statics_failed = Signal(int, str)
            expression_inspected = Signal(int, object)
            expression_failed = Signal(int, str)
            finished = Signal()

        self.signals = Signals()
        self.script_added = self.signals.script_added
        self.script_updated = self.signals.script_updated
        self.script_removed = self.signals.script_removed
        self.script_failed = self.signals.script_failed
        self.script_ran = self.signals.script_ran
        self.group_step_finished = self.signals.group_step_finished
        self.lookups_learned = self.signals.lookups_learned
        self.worker_failed = self.signals.worker_failed
        self.inspected = self.signals.inspected
        self.inspect_failed = self.signals.inspect_failed
        self.evaluated = self.signals.evaluated
        self.evaluate_failed = self.signals.evaluate_failed
        self.methods_listed = self.signals.methods_listed
        self.methods_failed = self.signals.methods_failed
        self.text_fetched = self.signals.text_fetched
        self.text_failed = self.signals.text_failed
        self.gas_listed = self.signals.gas_listed
        self.gas_failed = self.signals.gas_failed
        self.gas_set = self.signals.gas_set
        self.gas_set_failed = self.signals.gas_set_failed
        self.options_listed = self.signals.options_listed
        self.options_failed = self.signals.options_failed
        self.classes_browsed = self.signals.classes_browsed
        self.browse_failed = self.signals.browse_failed
        self.instances_browsed = self.signals.instances_browsed
        self.instances_failed = self.signals.instances_failed
        self.references_resolved = self.signals.references_resolved
        self.references_failed = self.signals.references_failed
        self.fields_located = self.signals.fields_located
        self.fields_failed = self.signals.fields_failed
        self.statics_read = self.signals.statics_read
        self.statics_failed = self.signals.statics_failed
        self.expression_inspected = self.signals.expression_inspected
        self.expression_failed = self.signals.expression_failed
        self.finished = self.signals.finished
        self.requests = []

    def start(self):
        pass

    def isRunning(self):  # pylint: disable=invalid-name
        return True

    def requestInterruption(self):  # pylint: disable=invalid-name
        pass

    def wait(self, _timeout):
        return True

    def setParent(self, _parent):  # pylint: disable=invalid-name
        pass

    def deleteLater(self):  # pylint: disable=invalid-name
        pass

    def add_script(self, spec):
        self.requests.append(("add", spec))
        return next(self._ids)

    def update_script(self, script_id, spec):
        self.requests.append(("update", script_id, spec))

    def remove_script(self, script_id):
        self.requests.append(("remove", script_id))

    def run_now(self, script_id, args=None):
        self.requests.append(("run", script_id, args))

    def script_options(self, script_id, name):
        self.requests.append(("options", script_id, name))
        return len(self.requests)

    def inspect(self, target):
        self.requests.append(("inspect", target))
        return len(self.requests)

    def inspect_expression(self, expression):
        self.requests.append(("inspect_expression", expression))
        return len(self.requests)

    def gas_attributes(self):
        self.requests.append(("gas_attributes",))
        return len(self.requests)

    def gas_set_base(self, name, value):
        self.requests.append(("gas_set_base", name, value))
        return len(self.requests)

    def browse_classes(self, filter_text="", internal=False):
        self.requests.append(("browse_classes", filter_text, internal))
        return len(self.requests)

    def static_fields(self, class_name):
        self.requests.append(("static_fields", class_name))
        return len(self.requests)

    def browse_instances(self, klass, filter_text="", internal=False):
        self.requests.append(("browse_instances", klass, filter_text, internal))
        return len(self.requests)

    def resolve_references(self, locations, framework=()):
        self.requests.append(("resolve_references", list(locations), tuple(framework)))
        return len(self.requests)

    def locate_fields(self, targets):
        self.requests.append(("locate_fields", list(targets)))
        return len(self.requests)


def test_objects_scripts_return_open_in_the_inspector_from_the_log(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from PySide6.QtCore import QUrl  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui.widgets import scripts

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    panel = scripts.ScriptPanel(load_translations("de"))
    try:
        panel.set_process(4242)
        script_id = panel.add_script(ScriptSpec('return ctx.call("GameState:get_PlayerCharacter");',
                                                label="Spieler"))
        worker = panel._worker
        worker.script_added.emit(script_id)
        target = {"address": "0x7f82508577e0"}
        player = {"runs": 1, "time": 0, "result": 'Player "Player_New_Game(Clone)_1"@0x7f82508577e0',
                  "target": target, "logs": [{
                      "text": 'Player "Player_New_Game(Clone)_1"@0x7f82508577e0',
                      "targets": [target]}], "error": None}

        # Neither a timed run nor one by hand opens a window: the log links it.
        worker.script_ran.emit(script_id, player)
        panel.table.selectRow(0)
        panel.btn_run.click()
        worker.script_ran.emit(script_id, {**player, "runs": 2})
        assert not panel.inspections.inspectors
        assert panel.log_view.toPlainText().count("Inspizieren") == 4

        panel.log_view.anchorClicked.emit(QUrl("inspect:0"))
        assert len(panel.inspections.inspectors) == 1
        assert worker.requests[-1] == ("inspect", target)
        panel.log_view.anchorClicked.emit(QUrl("inspect:1"))
        assert len(panel.inspections.inspectors) == 2
        assert worker.requests[-1] == ("inspect", target)
        assert panel.table.item(0, 4).text().startswith("Player")
    finally:
        for inspector in list(panel.inspections.inspectors if panel.inspections else []):
            inspector.close()
        panel.shutdown()
        panel.deleteLater()


@pytest.mark.parametrize("language, suffix", [("en", "(copy)"), ("de", "(Kopie)")])
def test_context_menu_creates_a_localized_script_copy(qt_app, monkeypatch, language, suffix):
    # pylint: disable=import-outside-toplevel,protected-access,unused-argument
    from PySide6.QtCore import QPoint  # pylint: disable=import-error,no-name-in-module

    from grembyte.features.scripts import ScriptParam
    from grembyte.ui.widgets import scripts

    class FakeAction:
        def __init__(self, label, callback):
            self.label = label
            self.callback = callback
            self.enabled = True

        def setEnabled(self, enabled):
            self.enabled = enabled

    class FakeMenu:
        instances = []

        def __init__(self, _parent):
            self.actions = []
            self.instances.append(self)

        def addAction(self, _icon, label, callback):
            action = FakeAction(label, callback)
            self.actions.append(action)
            return action

        def exec(self, _position):
            pass

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    monkeypatch.setattr(scripts, "QMenu", FakeMenu)
    monkeypatch.setattr(scripts, "add_delete_action", lambda *_args: None)
    monkeypatch.setattr(scripts, "add_copy_actions", lambda *_args: None)
    translations = load_translations(language)
    panel = scripts.ScriptPanel(translations, language=language)
    spec = ScriptSpec("return ctx.lang;", "repeat", 3, True, "Language", (
        ScriptParam("choice", "Choice", "choice", "en", 'return ["en", "de"];'),
    ))
    try:
        panel.set_process(4242)
        original_id = panel.add_script(spec)
        worker = panel._worker
        position = panel.table.visualItemRect(panel.table.item(0, 0)).center()
        panel._show_context_menu(QPoint(position))

        menu = FakeMenu.instances[-1]
        assert [action.label for action in menu.actions] == [
            translations["scripts.edit"], translations["editor.open_window"],
            translations["editor.open_page"], translations["scripts.run"],
            translations["scripts.pause"], translations["scripts.copy"],
        ]
        menu.actions[-1].callback()

        copied_id = panel._selected_id()
        copied = panel._scripts[copied_id]
        assert copied_id != original_id
        assert copied["spec"] == ScriptSpec(
            spec.source, spec.mode, spec.seconds, spec.enabled, f"Language {suffix}", spec.params)
        assert copied["runs"] == 0 and copied["last"] == "" and copied["options"] == {}
        assert worker.requests[-1] == ("add", copied["spec"])
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_scripts_show_disconnected_when_their_session_ends(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.ui.widgets import scripts

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    panel = scripts.ScriptPanel(load_translations("de"))
    try:
        panel.set_process(4242)
        running = panel.add_script(ScriptSpec("return 1;", label="Läuft"))
        paused = panel.add_script(ScriptSpec("return 2;", label="Pausiert", enabled=False))
        worker = panel._worker
        worker.script_added.emit(running)
        worker.script_added.emit(paused)
        assert panel.table.cellWidget(0, 2).isChecked()

        # The session is ended in the sessions window: the worker just finishes.
        worker.finished.emit()
        assert panel._worker is None
        assert [panel.table.item(row, 2).text() for row in range(2)] == ["Getrennt"] * 2
        panel.table.selectRow(1)
        assert not panel.btn_run.isEnabled()
        assert panel.btn_toggle.text() == "Fortsetzen"

        # Resuming starts it anew in a new session, running.
        panel.btn_toggle.click()
        restarted = panel._worker
        assert restarted is not worker
        assert restarted.requests[-1][0] == "add" and restarted.requests[-1][1].enabled
        assert panel.table.item(0, 2).text() == "Getrennt"  # the other one stays
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_the_panel_keeps_what_a_script_looked_up(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from types import SimpleNamespace

    from grembyte.ui.widgets import scripts

    # The agent reports the classes and objects an Unreal script looked up;
    # the saved script keeps them, so the next session finds them before the
    # first run (see ScriptSpec.lookups).
    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    stored = []
    repository = SimpleNamespace(
        list_scripts=lambda _process_id: [],
        list_groups=lambda _process_id: [],
        add_script=lambda _process_id, **fields: stored.append(("add", fields)) or 7,
        update_script=lambda row_id, **fields: stored.append((row_id, fields)))
    panel = scripts.ScriptPanel(load_translations("en"), repository=repository)
    try:
        panel.set_process(4242, process_id=1)
        script_id = panel.add_script(ScriptSpec("return 1;", label="Tick"))
        assert stored[0][1]["lookups"] is None
        worker = panel._worker
        worker.script_added.emit(script_id)
        worker.lookups_learned.emit(script_id, [["object", "PlayerController", None]])
        assert stored[-1] == (7, {"lookups": '[["object", "PlayerController", null]]'})
        # Pausing hands them to the agent again with the same code
        panel.table.selectRow(0)
        panel.btn_toggle.click()
        assert worker.requests[-1][0] == "update"
        assert worker.requests[-1][2].lookups == (("object", "PlayerController", None),)
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_the_dialog_defines_parameters_and_their_options(qt_app):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.features.scripts import ScriptParam
    from grembyte.ui.widgets.scripts import ScriptDialog

    dialog = ScriptDialog(load_translations("de"))
    dialog.code_edit.setPlainText("return ctx.args.count;")
    editor = dialog.param_editor
    editor.btn_add.click()
    editor.table.item(0, 0).setText("item")
    editor.table.item(0, 1).setText("Item")
    editor.table.cellWidget(0, 2).setCurrentIndex(3)  # a choice: its code shows
    assert editor.options_edit.isEnabled() and "return" in editor.options_edit.toPlainText()
    editor.options_edit.setPlainText('return ["ItFo_Apple", "ItFo_Pear"];')
    editor.btn_add.click()
    editor.table.item(1, 0).setText("count")
    editor.table.cellWidget(1, 2).setCurrentIndex(1)
    editor.table.item(1, 3).setText("x")
    assert not editor.options_edit.isEnabled()  # a number has no options

    # A default that is no number keeps it open, on the parameters' tab.
    dialog.tabs.setCurrentIndex(0)
    dialog._accept()
    assert dialog.spec is None and "count" in dialog.error_label.text()
    assert dialog.tabs.currentIndex() == 1
    editor.table.item(1, 3).setText("20")
    dialog._accept()
    assert dialog.spec.params == (
        ScriptParam("item", "Item", "choice", "", 'return ["ItFo_Apple", "ItFo_Pear"];'),
        ScriptParam("count", "", "number", "20"))

    # Editing shows them again; removing the choice takes its code along.
    dialog = ScriptDialog(load_translations("de"), spec=dialog.spec)
    editor = dialog.param_editor
    assert editor.table.rowCount() == 2
    editor.table.selectRow(0)
    assert editor.options_edit.toPlainText() == 'return ["ItFo_Apple", "ItFo_Pear"];'
    editor.btn_remove.click()
    dialog._accept()
    assert [param.name for param in dialog.spec.params] == ["count"]


def test_running_by_hand_asks_for_the_parameters(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from PySide6.QtWidgets import QDialog  # pylint: disable=import-error,no-name-in-module

    from grembyte.features.scripts import ScriptParam
    from grembyte.ui.widgets import scripts
    from grembyte.ui.widgets.script_params import ScriptRunDialog

    translations = load_translations("de")
    spec = ScriptSpec("return 1;", label="Items", params=(
        ScriptParam("item", "Item", "choice", "ItFo_Apple", "return [];"),
        ScriptParam("count", "Anzahl", "number", "1"),
        ScriptParam("all", "Alle", "bool")))
    worker = _FakeScriptWorker(4242)
    cache = {}

    # The choice's options come from the game; the last run's values are preselected.
    dialog = ScriptRunDialog(translations, spec, worker=worker, script_id=7,
                             options_cache=cache, last={"item": "ItFo_Pear", "count": 5})
    assert worker.requests == [("options", 7, "item")]
    combo = dialog._inputs["item"]
    assert not combo.isEnabled()
    dialog._accept()
    assert dialog.args is None and dialog.error_label.text()  # nothing to pick yet
    worker.options_listed.emit(99, [{"label": "x", "value": "y"}])  # another request's
    assert not combo.isEnabled()
    options = [{"label": "Apfel", "value": "ItFo_Apple"}, {"label": "Birne", "value": "ItFo_Pear"},
               {"label": "ItFo_Plum", "value": "ItFo_Plum"}]
    worker.options_listed.emit(1, options)
    assert [combo.itemText(i) for i in range(3)] == [
        "Apfel  (ItFo_Apple)", "Birne  (ItFo_Pear)", "ItFo_Plum"]
    assert combo.currentText() == "Birne  (ItFo_Pear)"
    assert dialog._inputs["count"].text() == "5"
    dialog._inputs["all"].setChecked(True)
    dialog._accept()
    assert dialog.args == {"item": "ItFo_Pear", "count": 5, "all": True}

    # A text that is no option is refused; the options are asked for only once.
    dialog = ScriptRunDialog(translations, spec, worker=worker, script_id=7, options_cache=cache)
    assert len(worker.requests) == 1
    assert dialog._inputs["item"].currentText() == "Apfel  (ItFo_Apple)"  # the default
    dialog._inputs["item"].setEditText("Bir")
    dialog._accept()
    assert dialog.args is None and "Item" in dialog.error_label.text()
    dialog.close()

    # The panel runs it with the values typed in and keeps them for the next run.
    shown = []

    class _Accepting:  # pylint: disable=too-few-public-methods
        def __init__(self, _translations, spec, **kwargs):
            shown.append((spec, kwargs))
            self.args = {"item": "ItFo_Plum", "count": 2, "all": False}

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    monkeypatch.setattr(scripts, "ScriptRunDialog", _Accepting)
    panel = scripts.ScriptPanel(translations)
    try:
        panel.set_process(4242)
        script_id = panel.add_script(spec)
        panel._worker.script_added.emit(script_id)
        panel.table.selectRow(0)
        panel.btn_run.click()
        assert panel._worker.requests[-1] == ("run", script_id, shown[0][0].default_args()
                                              | {"item": "ItFo_Plum", "count": 2})
        panel.btn_run.click()
        assert shown[1][1]["last"] == {"item": "ItFo_Plum", "count": 2, "all": False}
        assert shown[1][1]["options_cache"] is shown[0][1]["options_cache"]
    finally:
        panel.shutdown()
        panel.deleteLater()
