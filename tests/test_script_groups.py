"""Saved script groups, the two dialogs, script switches and group hotkeys."""

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest

from grembyte import cli
from grembyte.core import hotkeys, messages, sounds
from grembyte.core.script_groups import ScriptGroup
from grembyte.db.models import Process
from grembyte.db.repository.game_export import GameExportRepository
from grembyte.db.repository.scripts import ScriptRepository
from grembyte.features.scripts import ScriptSpec
from grembyte.platform import kde
from grembyte.ui.localization import load_translations
from grembyte.ui.widgets import scripts
from grembyte.ui.widgets.script_groups import GroupDialog, GroupEditor
from tests.test_game_export import fixture_sessions  # noqa: F401  pylint: disable=unused-import
from tests.test_hotkeys import FakeKeyboard
from tests.test_scripts import _FakeScriptWorker, fixture_qt_app  # noqa: F401  pylint: disable=unused-import


@pytest.fixture(name="saved")
def fixture_saved(sessions):
    with sessions() as session:
        session.add_all([Process(name="Game", path="/game"), Process(name="Other", path="/other")])
        session.commit()
    repo = ScriptRepository(sessions)
    first = repo.add_script(1, label="Health", mode="manual", seconds=0,
                            source="return 10;", hotkey="F1", overlay_result=True,
                            overlay_duration_ms=5500)
    second = repo.add_script(1, label="Speed", mode="repeat", seconds=10,
                             source="return 2;", enabled=False)
    third = repo.add_script(1, label="Ready", mode="once", seconds=600, source="return true;")
    group = ScriptGroup("Start", ((first, "run"), (second, "enable"), (third, "run")), "Ctrl+F1")
    return repo, replace(group, id=repo.save_group(1, group))


def test_groups_follow_their_scripts_across_edits_and_deletions(saved):
    repo, group = saved
    assert repo.list_groups(1) == [group]
    assert not repo.list_groups(2)
    with pytest.raises(ValueError):
        repo.save_group(2, replace(group, id=None))
    with pytest.raises(ValueError):
        repo.save_group(1, replace(group, steps=((1, "toggle"),)))
    edited = replace(group, steps=group.steps[::-1], hotkey="", continue_on_error=False)
    assert repo.save_group(1, edited) == group.id
    repo.update_script(1, source="return 9;")
    assert repo.list_groups(1) == [edited]
    second_id = repo.save_group(1, ScriptGroup("More", ((1, "run"),)))
    repo.delete_group(1, second_id)
    assert len(repo.list_scripts(1)) == 3
    repo.delete_script(2)
    assert repo.list_groups(1)[0].steps == ((3, "run"), (1, "run"))
    repo.delete_script(3)
    repo.delete_script(1)
    assert not repo.list_groups(1)


def test_import_remaps_group_steps_even_when_mixing_with_existing_scripts(saved, sessions):
    repo, group = saved
    games = GameExportRepository(sessions)
    export = games.export_game("Game")
    local = repo.add_script(2, label="Health", source="return 10;", mode="manual", seconds=0)
    assert local != 1
    result = games.import_export(export, 2)
    assert result.added["script_groups"] == result.skipped["scripts"] == 1
    assert result.added["scripts"] == 2
    [imported] = repo.list_groups(2)
    assert imported.steps == ((local, "run"), (local + 1, "enable"), (local + 2, "run"))
    assert imported.hotkey == group.hotkey
    assert games.import_export(export, 2).skipped["script_groups"] == 1
    assert games.import_export(export, 2, replace=True).added["script_groups"] == 1
    assert len(repo.list_groups(2)) == 1
    # A missing reference must not resolve to a different game's script by its file id.
    export["processes"][0]["script_groups"][0]["steps"][0]["script_id"] = local
    assert games.import_export(export, 2, replace=True).skipped["script_groups"] == 1
    assert not repo.list_groups(2)
    assert games.delete_entries(1, ["scripts"]) == {"scripts": 3, "script_groups": 1}
    assert not repo.list_groups(1)


def test_group_editor_reorders_steps_and_checks_hotkeys(qt_app):
    specs = {1: ScriptSpec("return 1;", label="A", hotkey="F1"),
             2: ScriptSpec("return 2;", "repeat", 10, label="B")}
    dialog = GroupEditor(load_translations("de"), specs, [])
    dialog.show()
    dialog._save()
    assert dialog.error.text() and not dialog.group
    dialog.name.setText("Start")
    dialog.add.click()
    dialog.add.click()
    assert not dialog.add.isEnabled()
    assert dialog.table.cellWidget(1, 1).currentData() == "enable"
    dialog.table.cellWidget(1, 1).setCurrentIndex(3)
    dialog.up.click()
    assert dialog._steps() == [(2, "toggle"), (1, "run")]
    dialog.down.click()
    dialog.remove.click()
    assert dialog._steps() == [(1, "run")]
    dialog.add.click()
    dialog.key.setKeySequence(QKeySequence("F1"))
    dialog._save()
    assert dialog.group is None and "F1" in dialog.error.text()
    dialog.key.setKeySequence(QKeySequence("Ctrl+F1"))
    dialog.keep_going.setChecked(False)
    dialog._save()
    assert dialog.group == ScriptGroup("Start", ((1, "run"), (2, "enable")), "Ctrl+F1", False)
    dialog.deleteLater()


class _Worker(_FakeScriptWorker):
    def __init__(self, pid, parent=None, language="en"):
        super().__init__(pid, parent, language)
        self.steps = []

    def group_step(self, script_id, update):
        self.steps.append((script_id, update))
        return len(self.steps)


@pytest.fixture(name="panel")
def fixture_panel(qt_app, saved, monkeypatch):
    repo, _ = saved
    keyboard = FakeKeyboard()
    monkeypatch.setattr(scripts, "ScriptWorker", _Worker)
    monkeypatch.setattr(scripts, "open_reader", lambda: keyboard)
    translations = load_translations("en")
    messages.use(translations)
    panel = scripts.ScriptPanel(translations, repository=repo)
    panel.set_process(4242, 1)
    for script_id in panel._scripts:
        panel._worker.script_added.emit(script_id)
    yield panel
    panel.shutdown()
    panel.deleteLater()


def test_switch_acts_on_its_row_and_saves_the_schedule(panel, saved):
    repo, _ = saved
    panel.show()
    panel.table.selectRow(0)
    switch = panel.table.cellWidget(1, 2)
    assert not switch.isChecked()
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
    assert switch.isChecked() and repo.list_scripts(1)[1].enabled
    assert repo.list_scripts(1)[0].enabled
    QTest.keyClick(switch, Qt.Key.Key_Space)
    assert not switch.isChecked() and not repo.list_scripts(1)[1].enabled
    # A paused manual script is removed from the hotkey listener.
    panel.table.cellWidget(0, 2).click()
    assert list(panel._hotkeys._hotkeys) == ["Ctrl+F1"]


def test_group_hotkey_waits_for_each_step_and_reports_once(panel, saved, monkeypatch):
    repo, group = saved
    played, shown = [], []
    monkeypatch.setattr(sounds, "play", played.append)
    monkeypatch.setattr(kde, "show_osd", lambda text, _position, ms: shown.append((text, ms)))
    worker = panel._worker
    first, second, third = panel._scripts
    assert panel.btn_groups.isEnabled()
    panel._hotkeys.poll()
    panel._hotkeys.reader.down = {"ctrl", "F1"}
    panel._hotkeys.poll()
    panel._on_hotkey(group.hotkey)
    panel._on_hotkey("F1")
    assert not panel._hotkey_runs
    assert not any(command == "run" for command, *_ in worker.requests)
    worker.script_ran.emit(second, {"result": "Timer"})
    worker.group_step_finished.emit(999, {})
    assert worker.steps == [(first, None)] and not shown
    worker.group_step_finished.emit(1, {"error": "Expected failure"})
    assert worker.steps[1][0] == second and worker.steps[1][1].enabled
    assert not repo.list_scripts(1)[1].enabled
    worker.group_step_finished.emit(2, {})
    assert repo.list_scripts(1)[1].enabled and panel.table.cellWidget(1, 2).isChecked()
    assert worker.steps[-1] == (third, None)
    worker.group_step_finished.emit(3, {})
    assert played == [sounds.ERROR] and shown == [("Start – 2/3 successful", 1800)]
    assert "Expected failure" in panel.log_view.toPlainText()
    # Enable an already active script without restarting its timer.
    panel._on_hotkey(group.hotkey)
    assert panel._scripts[first]["spec"].overlay_result
    worker.script_ran.emit(first, {"result": '"Done"', "resultIsString": True, "groupRequest": 4})
    assert len(shown) == 1
    worker.group_step_finished.emit(4, {})
    assert worker.steps[3:] == [(first, None), (third, None)]
    worker.group_step_finished.emit(5, {})
    assert played == [sounds.ERROR, sounds.SUCCESS]
    assert shown[-1] == ("Start – 3/3 successful", 1800)


def test_group_changes_and_hotkeys_are_live_after_saving(panel, saved, monkeypatch):
    from PySide6.QtWidgets import QDialog, QMessageBox

    repo, group = saved
    reports = []
    monkeypatch.setattr(hotkeys, "report_group", lambda *args: reports.append(args))

    def edit(editor):
        editor.name.setText("Battle")
        editor.key.setKeySequence(QKeySequence("F5"))
        if editor.group_id is None:
            editor.picker.setCurrentIndex(editor.picker.findData(2))
            editor.add.click()
        combo = editor.table.cellWidget(0, 1)
        combo.setCurrentIndex(combo.findData("toggle" if editor.group_id is None else "disable"))
        editor._save()
        return QDialog.DialogCode.Accepted

    def manage(dialog):
        dialog.show()
        dialog.new.click()
        panel._on_hotkey("F5")
        panel._worker.group_step_finished.emit(1, {})
        dialog.edit.click()
        dialog.run.click()
        panel._worker.group_step_finished.emit(2, {})
        dialog.remove.click()
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(GroupEditor, "exec", edit)
    monkeypatch.setattr(GroupDialog, "exec", manage)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    panel.btn_groups.click()
    assert [(g.name, steps[0].failed) for g, steps in reports] == [
        ("Battle", False), ("Battle", False)]
    assert [spec.enabled for _, spec in panel._worker.steps] == [True, False]
    assert panel._groups == repo.list_groups(1) == [group]
    assert "F5" not in panel._hotkeys._hotkeys
    assert len(repo.list_scripts(1)) == 3


def test_group_step_rejected_by_a_busy_script_does_not_wait_for_a_timer_run(qt_app):
    from types import SimpleNamespace

    from grembyte.features.scripts import ScriptWorker

    worker = ScriptWorker(0)
    completed = []
    worker.group_step_finished.connect(lambda *args: completed.append(args))
    request = worker.group_step(1)
    worker._execute(SimpleNamespace(run_script_now=lambda *_args: False), *worker._commands.get())
    assert completed == [(request, {"error": messages.text("scripts.group_busy")})]


def test_dialog_stops_on_error_and_detach_cancels_the_queue(panel, saved, monkeypatch):
    repo, group = saved
    monkeypatch.setattr(hotkeys, "report_group", lambda *_args: None)
    dialog = GroupDialog(panel.translations, repo, 1, {}, [replace(group, continue_on_error=False)],
                         panel._group_runner, panel)
    dialog.run_requested.connect(panel._group_runner.start)
    dialog.show()
    worker = panel._worker
    dialog.run.click()
    assert not dialog.run.isEnabled()
    worker.group_step_finished.emit(1, {"error": "failure"})
    assert len(worker.steps) == 1 and dialog.run.isEnabled()
    assert "0/3" in dialog.status.text()
    dialog.close()
    panel._on_hotkey(group.hotkey)
    panel.set_process(None)
    worker.group_step_finished.emit(2, {})
    assert len(worker.steps) == 2 and not panel._groups


def test_cli_loads_manual_scripts_with_only_a_group_hotkey(saved, qt_app, monkeypatch):
    from grembyte.features import scripts as feature
    from grembyte.platform import keyboard

    repo, _ = saved
    repo.update_script(1, hotkey="")
    repo.add_script(1, label="Unused", mode="manual", seconds=0, source="return 7;")
    monkeypatch.setattr(keyboard, "open_reader", FakeKeyboard)
    monkeypatch.setattr(feature, "ScriptWorker", _Worker)
    reported = []
    monkeypatch.setattr(hotkeys, "report_group", lambda *args: reported.append(args))
    game = cli.AttachedGame(4242, "Game", 1, None, repo)
    game._start("scripts")
    try:
        worker = game.workers["scripts"]
        assert len(game.specs) == 3 and not game.hotkeyed
        first, second, third = game.specs
        game.hotkeys.poll()
        game.hotkeys.reader.down = {"ctrl", "F1"}
        game.hotkeys.poll()
        assert worker.steps == [(first, None)]
        for request in (1, 2, 3):
            worker.group_step_finished.emit(request, {})
        assert [step[0] for step in worker.steps] == [first, second, third]
        assert game.specs[second].enabled and repo.list_scripts(1)[1].enabled
        [(group, steps)] = reported
        assert group.name == "Start" and len(steps) == 3 and not any(s.failed for s in steps)
    finally:
        game.stop()


def test_group_overlay_editor_and_export(qt_app, saved, sessions):
    repo, group = saved
    specs = {row.id: scripts.spec_from_saved(row) for row in repo.list_scripts(1)}
    dialog = GroupEditor(load_translations("de"), specs, [group], group)
    dialog.tabs.setCurrentIndex(1)
    assert dialog.overlay_mode.currentData() == "summary"
    dialog.overlay_mode.setCurrentIndex(dialog.overlay_mode.findData("state"))
    dialog.overlay_duration.setValue(3.5)
    dialog._save()
    repo.save_group(1, dialog.group)
    dialog.deleteLater()
    games = GameExportRepository(sessions)
    export = games.export_game("Game")
    games.import_export(export, 2)
    [copy] = repo.list_groups(2)
    assert (copy.overlay_mode, copy.overlay_duration_ms) == ("state", 3500)
    row = export["processes"][0]["script_groups"][0]
    del row["overlay_mode"], row["overlay_duration_ms"]
    games.import_export(export, 2, replace=True)
    [copy] = repo.list_groups(2)
    assert (copy.overlay_mode, copy.overlay_duration_ms) == ("summary", 1800)


def test_group_feedback_uses_only_confirmed_states_of_this_run(panel, saved, monkeypatch):
    _, group = saved
    group = replace(group, overlay_mode="state", overlay_duration_ms=3500)
    shown = []
    monkeypatch.setattr(kde, "show_osd", lambda *args: shown.append(args))
    worker = panel._worker

    def run(*replies):
        panel._group_runner.start(group)
        for reply in replies:
            worker.group_step_finished.emit(len(worker.steps), reply)
        assert not panel._group_runner.busy(group.id)
        assert len(shown) == 1
        text, _, duration, color = shown.pop()
        assert duration == 3500
        return text, color

    on = {"enabled": True}
    off = {"enabled": False}
    assert run(on, on, on) == ("Start – Enabled\n3 of 3 enabled", "success")
    # Already enabled: the middle step completes without another worker call.
    assert run(off, on) == ("Start – Partially enabled\n2 on · 1 off", "warning")
    assert run({"result": '"On"', "resultIsString": True}, {"error": "failed"}) == (
        "Start – Incomplete status\n1 on · 1 unknown · 1 failed", "warning")
    group = replace(group, steps=((1, "run"), (2, "disable"), (3, "run")))
    assert run(off, off, off) == ("Start – Disabled\n3 of 3 disabled", "danger")
    group = replace(group, continue_on_error=False)
    assert run({"error": "failed", "enabled": True}) == (
        "Start – Incomplete status\n1 failed · 2 skipped", "warning")


def test_group_results_keep_each_script_on_one_line(panel, saved, monkeypatch):
    _, group = saved
    shown = []
    monkeypatch.setattr(kde, "show_osd", lambda *args: shown.append(args))
    panel._group_runner.start(replace(group, overlay_mode="results"))
    done = panel._worker.group_step_finished
    done.emit(1, {"result": '"Health\\n100"', "resultIsString": True})
    done.emit(2, {"enabled": True})
    done.emit(3, {"error": "oops"})
    assert shown[0][0].splitlines() == [
        "Start – 2/3 successful", "Health – Health 100", "Speed – Enabled", "Ready – Failed"]
