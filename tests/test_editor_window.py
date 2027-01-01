"""Editors that stay open beside the rest (see grembyte.ui.widgets.editor_window)."""

import itertools
from types import SimpleNamespace

from grembyte.features.scripts import ScriptSpec
from grembyte.ui.localization import load_translations
from tests.test_hooks import fixture_qt_app  # pylint: disable=unused-import
from tests.test_scripts import _FakeScriptWorker


def _answer(monkeypatch, button):
    """Let QMessageBox.question answer ``button``; returns the questions asked."""
    # pylint: disable=import-outside-toplevel
    from PySide6.QtWidgets import QMessageBox  # pylint: disable=import-error,no-name-in-module

    asked = []

    def question(_parent, title, _text, *_args):
        asked.append(title)
        return getattr(QMessageBox.StandardButton, button)

    monkeypatch.setattr(QMessageBox, "question", question)
    return asked


def test_an_editor_asks_before_discarding_changes(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument
    from grembyte.ui.widgets.scripts import ScriptDialog

    dialog = ScriptDialog(load_translations("en"), spec=ScriptSpec("return 1;"))
    assert not dialog.isModal() and dialog.pin_button is not None
    asked = _answer(monkeypatch, "Cancel")
    dialog.show()
    dialog.reject()  # nothing changed: closes without asking
    assert asked == [] and not dialog.isVisible()

    dialog = ScriptDialog(load_translations("en"), spec=ScriptSpec("return 1;"))
    dialog.show()
    dialog.code_edit.setPlainText("return 2;")
    assert dialog.is_dirty()
    dialog.reject()  # Cancel: it stays open
    assert asked == ["Discard changes?"] and dialog.isVisible()
    assert not dialog.close()
    _answer(monkeypatch, "Discard")
    dialog.reject()
    assert not dialog.isVisible()

    # Saving is not discarding: no question
    dialog = ScriptDialog(load_translations("en"))
    asked = _answer(monkeypatch, "Cancel")
    dialog.show()
    dialog.code_edit.setPlainText("return 3;")
    dialog._accept()  # pylint: disable=protected-access
    assert asked == [] and dialog.spec.source == "return 3;" and not dialog.is_dirty()


def _panel(monkeypatch, stored):
    # pylint: disable=import-outside-toplevel
    from grembyte.ui.widgets import scripts

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    row_ids = itertools.count(7)
    repository = SimpleNamespace(
        list_scripts=lambda _process_id: [],
        list_groups=lambda _process_id: [],
        add_script=lambda process_id, **fields: (
            stored.append(("add", process_id, fields)) or next(row_ids)),
        update_script=lambda row_id, **fields: stored.append(("update", row_id, fields)))
    panel = scripts.ScriptPanel(load_translations("en"), repository=repository)
    panel.set_process(4242, process_id=1)
    return panel


def test_the_script_editor_is_not_modal_and_one_at_a_time(qt_app, monkeypatch):
    # pylint: disable=unused-argument,protected-access
    stored = []
    panel = _panel(monkeypatch, stored)
    try:
        first = panel.add_script(ScriptSpec("return 1;", label="One"))
        second = panel.add_script(ScriptSpec("return 2;", label="Two"))
        editor = panel._open_editor(first)
        assert editor.isVisible() and not editor.isModal()
        assert panel._open_editor(first) is editor  # the same script: to the front
        # Another script: the open editor closes first, asking about changes
        editor.code_edit.setPlainText("return 10;")
        _answer(monkeypatch, "Cancel")
        assert panel._open_editor(second) is None and panel.editor is editor
        _answer(monkeypatch, "Discard")
        other = panel._open_editor(second)
        assert other is not editor and panel.editor is other
        # Saving changes the running script and the database
        other.code_edit.setPlainText("return 20;")
        other._accept()
        assert panel._scripts[second]["spec"].source == "return 20;"
        assert stored[-1][0:2] == ("update", 8) and stored[-1][2]["source"] == "return 20;"
        assert panel.editor is None
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_overlay_choice_alone_is_an_edit_and_survives_reopening(qt_app, monkeypatch):
    # pylint: disable=unused-argument,protected-access
    stored = []
    panel = _panel(monkeypatch, stored)
    try:
        script_id = panel.add_script(ScriptSpec('return "7/10";'))
        assert stored[-1][2]["overlay_result"] is False
        assert stored[-1][2]["overlay_duration_ms"] == 1800
        editor = panel._open_editor(script_id)
        assert [editor.tabs.tabText(i) for i in range(editor.tabs.count())] == [
            "Code", "Parameters", "Overlay"]
        editor.tabs.setCurrentIndex(2)
        assert editor.overlay_status.isChecked() and not editor.is_dirty()
        assert editor.overlay_duration.value() == 1.8
        editor.overlay_result.click()
        assert not editor.overlay_status.isChecked() and editor.is_dirty()
        editor._accept()
        assert stored[-1][2]["overlay_result"] is True
        editor = panel._open_editor(script_id)
        assert editor.overlay_result.isChecked() and not editor.is_dirty()
        editor.overlay_duration.setValue(4.7)
        assert editor.is_dirty()
        editor._accept()
        assert stored[-1][2]["overlay_duration_ms"] == 4700
        editor = panel._open_editor(script_id)
        assert editor.overlay_duration.value() == 4.7
        editor.overlay_status.click()
        assert not editor.overlay_result.isChecked()
        editor._accept()
        assert stored[-1][2]["overlay_result"] is False
        assert stored[-1][2]["overlay_duration_ms"] == 4700
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_a_script_edited_while_the_game_exits_is_kept(qt_app, monkeypatch):
    # pylint: disable=unused-argument,protected-access
    stored = []
    panel = _panel(monkeypatch, stored)
    try:
        script_id = panel.add_script(ScriptSpec("return 1;", label="One"))
        editor = panel._open_editor(script_id)
        editor.overlay_result.click()
        panel.set_process(None)  # the game exited
        editor.code_edit.setPlainText("return 5;")
        editor._accept()
        assert stored[-1][0:2] == ("update", 7) and stored[-1][2]["source"] == "return 5;"
        assert stored[-1][2]["overlay_result"] is True
        assert "next time" in panel.status_label.text()

        # A new script without a game: kept for the program it was written for
        panel.set_process(4242, process_id=1)
        editor = panel._open_editor(None)
        editor.overlay_result.click()
        assert editor.overlay_duration.value() == 1.8
        editor.overlay_duration.setValue(6.5)
        panel.set_process(None)
        editor.code_edit.setPlainText("return 6;")
        editor._accept()
        assert stored[-1][0:2] == ("add", 1)
        assert stored[-1][2]["overlay_result"] is True
        assert stored[-1][2]["overlay_duration_ms"] == 6500
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_a_script_editor_refuses_to_save_into_another_game(qt_app, monkeypatch):
    # pylint: disable=unused-argument,protected-access
    stored = []
    panel = _panel(monkeypatch, stored)
    try:
        script_id = panel.add_script(ScriptSpec("return 1;", label="One"))
        editor = panel._open_editor(script_id)
        count = len(stored)
        panel.set_process(5151, process_id=2)  # another game
        editor.code_edit.setPlainText("return 7;")
        editor._accept()
        assert editor.isVisible() and "another game" in editor.error_label.text()
        assert len(stored) == count  # nothing saved, nothing lost
        editor.mark_saved()
        editor.close()
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_the_method_hook_editor_is_not_modal(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.features.catalog import CatalogMethod
    from grembyte.hooks.transforms import example_templates
    from grembyte.ui.widgets.hooks import HookPanel

    stored = []
    repository = SimpleNamespace(
        list_hooks=lambda _process_id: [], list_method_hooks=lambda _process_id: [],
        list_templates=lambda: [],
        add_method_hook=lambda process_id, **fields: stored.append((process_id, fields)) or 3)
    panel = HookPanel(load_translations("en"), repository=repository)
    added = []
    monkeypatch.setattr(panel, "templates", lambda: list(example_templates().values()))
    monkeypatch.setattr(panel, "add_method_hook", added.append)
    monkeypatch.setattr(panel, "set_process", lambda *_args: None)
    panel._pid, panel._process_id = 4242, 1
    method = CatalogMethod("Assembly-CSharp", "Game.Player", "Heal", "(single)", "System.Single",
                           False, 0x06000001, "Game.Player:Heal (single)",
                           argument_names=("amount",))
    try:
        editor = panel.create_method_hook(method)
        assert editor.isVisible() and not editor.isModal() and editor.pin_button is not None
        assert panel.create_method_hook(method) is editor  # the same method: to the front
        editor._accept()
        assert [spec.signature for spec in added] == ["Game.Player:Heal (single)"]
        assert panel.method_editor is None

        # Saved after the game exited: kept for its next start
        editor = panel.create_method_hook(method)
        panel._pid = None
        editor._accept()
        assert len(added) == 1 and stored[-1][0] == 1
        assert "next time" in panel.status_label.text()
    finally:
        panel.deleteLater()


def test_a_script_editor_without_changes_closes_with_the_game(qt_app, monkeypatch):
    # pylint: disable=unused-argument,protected-access
    stored = []
    panel = _panel(monkeypatch, stored)
    try:
        script_id = panel.add_script(ScriptSpec("return 1;", label="One"))
        asked = _answer(monkeypatch, "Cancel")
        editor = panel._open_editor(script_id)
        panel.set_process(None)
        panel.close_saved_editor()  # the game ended: nothing to keep
        assert asked == [] and not editor.isVisible() and panel.editor is None

        # With changes: it stays open, without asking
        panel.set_process(4242, process_id=1)
        script_id = panel.add_script(ScriptSpec("return 1;", label="One"))
        editor = panel._open_editor(script_id)
        editor.code_edit.setPlainText("return 2;")
        panel.set_process(None)
        panel.close_saved_editor()
        assert asked == [] and editor.isVisible() and panel.editor is editor
        editor.mark_saved()
        editor.close()
    finally:
        panel.shutdown()
        panel.deleteLater()


def test_a_method_hook_editor_without_changes_closes_with_the_game(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.features.catalog import CatalogMethod
    from grembyte.hooks.transforms import example_templates
    from grembyte.ui.widgets.hooks import HookPanel

    repository = SimpleNamespace(
        list_hooks=lambda _process_id: [], list_method_hooks=lambda _process_id: [],
        list_templates=lambda: [])
    panel = HookPanel(load_translations("en"), repository=repository)
    monkeypatch.setattr(panel, "templates", lambda: list(example_templates().values()))
    panel._pid, panel._process_id = 4242, 1
    method = CatalogMethod("Assembly-CSharp", "Game.Player", "Heal", "(single)", "System.Single",
                           False, 0x06000001, "Game.Player:Heal (single)",
                           argument_names=("amount",))
    try:
        asked = _answer(monkeypatch, "Cancel")
        editor = panel.create_method_hook(method)
        panel.close_saved_editor()
        assert asked == [] and not editor.isVisible() and panel.method_editor is None

        editor = panel.create_method_hook(method)
        editor.label_input.setText("Changed")
        panel.close_saved_editor()
        assert asked == [] and editor.isVisible() and panel.method_editor is editor
        editor.mark_saved()
        editor.close()
    finally:
        panel.deleteLater()


def test_the_main_window_closes_saved_editors_when_the_game_ends(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.ui import main_window

    window = main_window.MainWindow("en")
    try:
        closed = []
        for panel in (window.script_panel, window.hook_panel):
            monkeypatch.setattr(panel, "close_saved_editor",
                                lambda p=panel: closed.append(p))
        window._detach_process()
        assert closed == [window.script_panel, window.hook_panel]
    finally:
        window.close()


def test_editors_open_in_the_editor_tab_of_the_main_window(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from grembyte.ui import main_window
    from grembyte.ui.widgets import scripts
    from grembyte.ui.widgets.docking import DockManager

    monkeypatch.setattr(scripts, "ScriptWorker", _FakeScriptWorker)
    window = main_window.MainWindow("en")
    window.show()
    try:
        panel, page, tabs = window.script_panel, window.editor_page, window.bottom_tabs
        window._set_scan_area_visible(True)
        assert not page.is_shown()  # no editor: no Editor tab
        panel.set_process(4242)
        first = panel.add_script(ScriptSpec("return 1;", label="One"))
        second = panel.add_script(ScriptSpec("return 2;", label="Two"))

        # Pinned: in the Editor tab, in front; the scan area folds away
        editor = panel._open_editor(first)
        assert editor.isWindow()  # nothing remembered: a window of its own
        editor.pin_button.click()
        assert DockManager.remembered("script_editor")
        assert page.holds(editor) and page.is_shown() and tabs.currentWidget() is page
        assert window._scan_area.isHidden() and not window.btn_scan_area.isVisible()
        tabs.setCurrentWidget(panel)  # another tab: the scan area is back
        assert window._scan_area.isVisible()

        # This once in a window, and back in the tab; the pin button's choice stays
        assert panel._open_editor(first, dock=False) is editor and editor.isWindow()
        assert not page.is_shown() and DockManager.remembered("script_editor")
        assert panel._open_editor(first, dock=True) is editor and page.holds(editor)

        # Closing the last editor hides the tab and gives the scan area back
        close_dialog = page.tabs.tabCloseRequested.emit
        close_dialog(page.tabs.indexOf(editor))
        assert panel.editor is None and not page.is_shown()
        assert window._scan_area.isVisible() and window.btn_scan_area.isVisible()

        # The next one follows the pin button: in the tab, unless asked otherwise
        editor = panel._open_editor(second)
        assert page.holds(editor)
        editor.close()
        editor = panel._open_editor(second, dock=False)
        assert editor.isWindow() and not page.is_shown()
        editor.close()
    finally:
        window.script_panel.shutdown()
        window.close()


def test_the_context_menus_open_the_editor_in_a_window_or_the_tab(qt_app, monkeypatch):
    # pylint: disable=import-outside-toplevel,unused-argument,protected-access
    from PySide6.QtWidgets import QMenu  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui.widgets.editor_window import add_editor_place_actions

    translations = load_translations("de")
    asked = []
    menu = QMenu()
    add_editor_place_actions(menu, translations, asked.append)
    labels = [action.text() for action in menu.actions()]
    assert labels == ["In eigenem Fenster bearbeiten", "Im Editor-Tab bearbeiten"]
    for action in menu.actions():
        action.trigger()  # triggered(checked) must not reach edit as dock
    assert asked == [False, True]

    # The method hook menu has Edit and both places; a value hook's has none
    from grembyte.ui.widgets.hooks import HookPanel

    panel = HookPanel(translations)
    try:
        panel._hooks[1] = {"spec": SimpleNamespace(identity="x"), "kind": "method",
                           "status": "active"}
        labels = [action.text() for action in panel.context_menu(1).actions()]
        assert labels[:3] == ["Bearbeiten", "In eigenem Fenster bearbeiten",
                              "Im Editor-Tab bearbeiten"]
        edits = []
        monkeypatch.setattr(panel, "_edit_selected", lambda dock=None: edits.append(dock))
        panel.btn_edit.setEnabled(True)  # as with the hook selected in a running game
        for action in panel.context_menu(1).actions()[:3]:
            action.trigger()
        assert edits == [None, False, True]
    finally:
        panel.deleteLater()
