"""The notes window per saved game, its choice of a game, and their storage."""

import pytest

from grembyte.core.achievement_roadmap import ROADMAP_TITLE, achievement, merged_roadmap
from grembyte.db.models import GameNote, Process
from grembyte.db.repository.game_export import (
    GameExportRepository,
    export_counts,
    read_export,
)
from grembyte.db.repository.notes import NoteRepository, merged_text
from tests.test_game_export import (  # noqa: F401  pylint: disable=unused-import
    PROTON_GE,
    _note_bodies,
    _process_id,
    fixture_qt_app,
    fixture_repository,
    fixture_sessions,
    fixture_translations,
)

POE = "/steam/common/PoE/PillarsOfEternity"


@pytest.fixture(name="roadmap_file")
def fixture_roadmap_file(tmp_path, sessions, repository):
    with sessions() as session:
        game = Process(name="Example.exe", path=r"C:\Example.exe")
        session.add(game)
        session.commit()
        target = game.id
    body = "## Exploration\n" + "".join(
        f"- [ ] Key {i} – Find the key and open gate {i}.\n" for i in range(1, 41))
    notes = NoteRepository(sessions)
    notes.save_notes(target, roadmap=body)
    path = tmp_path / "roadmap.json"
    repository.write_export("Example.exe", path)
    notes.save_notes(target, roadmap="")
    return path


def test_merged_text_appends_only_what_is_new():
    assert merged_text("", "Gold") == "Gold"
    assert merged_text("Gold\n", "XP") == "Gold\n\n---\n\nXP"
    assert merged_text("Gold\n\n---\n\nXP", "XP") is None
    assert merged_text("Gold and XP", "XP") == "Gold and XP\n\n---\n\nXP"
    assert merged_text("Gold", "  \n") is None


def test_merged_text_keeps_rules_and_adds_only_new_sections():
    # A rule the user wrote looks like the separator: re-importing adds nothing
    note = "Gold\n\n---\n\nXP"
    assert merged_text(note, note) is None
    assert merged_text(note, "XP\n\n---\n\nGold\n") is None
    # A note merged on another computer brings back only what is new there
    assert merged_text("Gold", "Gold\n\n---\n\nXP") == "Gold\n\n---\n\nXP"
    assert merged_text("Gold\n\n---\n\nXP", "Gold\n\n---\n\nXP\n\n---\n\nItems") == (
        "Gold\n\n---\n\nXP\n\n---\n\nItems")
    assert merged_text("Gold", "XP\n\n---\n\nXP") == "Gold\n\n---\n\nXP"


def test_notes_synced_back_and_forth_do_not_grow(sessions, repository):
    souls = _process_id(sessions, "DarkSoulsIII.ex", PROTON_GE)
    other = _process_id(sessions, "abrt-dbus", "/usr/sbin/abrt-dbus")
    notes = NoteRepository(sessions)
    notes.save_first_note(souls, "Gold\n\n---\n\nXP")
    repository.import_export(repository.export_game("DarkSoulsIII.ex"), other)
    notes.save_first_note(other, notes.first_note(other).body + "\n\n---\n\nItems")
    for _round in range(2):
        repository.import_export(repository.export_game("abrt-dbus"), souls)
        repository.import_export(repository.export_game("DarkSoulsIII.ex"), other)
    expected = "Gold\n\n---\n\nXP\n\n---\n\nItems"
    assert _note_bodies(sessions, souls) == [("", expected)]
    assert _note_bodies(sessions, other) == [("", expected)]


def test_the_first_note_is_saved_and_kept(sessions, repository):
    # pylint: disable=unused-argument
    notes = NoteRepository(sessions)
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    assert notes.first_note(poe) is None
    notes.save_first_note(poe, "Gold")
    notes.save_first_note(poe, "Gold: `AddGold`")
    assert _note_bodies(sessions, poe) == [("", "Gold: `AddGold`")]


def test_empty_notes_are_not_created_and_clearing_removes_the_note(sessions, repository):
    # pylint: disable=unused-argument
    notes = NoteRepository(sessions)
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    assert notes.save_first_note(poe, "") is None
    assert notes.save_first_note(poe, " \n ") is None
    assert _note_bodies(sessions, poe) == []

    notes.save_first_note(poe, "Gold")
    assert notes.save_first_note(poe, " \n ") is None
    assert _note_bodies(sessions, poe) == []


def test_clearing_the_note_keeps_it_when_the_process_has_more(sessions, repository):
    # pylint: disable=unused-argument
    notes = NoteRepository(sessions)
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    notes.save_first_note(poe, "Gold")
    with sessions() as session:
        session.add(GameNote(process_id=poe, title="Imported", body="Souls"))
        session.commit()
    assert notes.save_first_note(poe, "") is None
    # The window keeps showing its (now empty) note, not the imported one
    assert _note_bodies(sessions, poe) == [("", ""), ("Imported", "Souls")]
    assert notes.first_note(poe).body == ""
    counted = next(row for row in repository.list_processes() if row.process_id == poe)
    assert counted.counts["notes"] == 1


def _dialog(translations, sessions, process_id, game="PillarsOfEternity"):
    # pylint: disable=import-outside-toplevel
    from grembyte.ui.widgets.game_notes import GameNotesDialog

    return GameNotesDialog(translations, process_id, game, repository=NoteRepository(sessions))


def test_roadmap_imported_first_stays_separate_when_editing_and_clearing(
        sessions, repository, roadmap_file):
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    notes = NoteRepository(sessions)
    repository.import_export(read_export(roadmap_file), poe)
    assert notes.first_note(poe) is None
    roadmap = notes.window_notes(poe)[1]
    assert roadmap.title == ROADMAP_TITLE
    notes.save_first_note(poe, "Gold")
    assert notes.first_note(poe).body == "Gold"
    notes.save_first_note(poe, "")
    assert notes.list_notes(poe) == [roadmap]
    notes.save_notes(poe, body="XP", roadmap="  \n")
    assert _note_bodies(sessions, poe) == [("", "XP")]


def test_roadmap_merge_keeps_order_hints_and_unlocks_from_both_lists():
    local = "## Start\n- [x] A – my hint\n- [ ] B\n"
    incoming = "## Start\n- [X] B\n- [ ] A – another hint\n\n## End\n- [ ] C"
    merged = merged_roadmap(local, incoming)
    assert merged == "## Start\n- [x] A – my hint\n- [x] B\n\n## End\n- [ ] C"
    assert merged_roadmap(merged, incoming) is None
    assert merged_roadmap(merged, local) is None
    assert merged_roadmap("- [ ] A", "\n- [ ] A\n") is None
    extended = merged_roadmap(merged, "## Start\n- [ ] D\n## End\n- [X] C")
    assert extended == "## Start\n- [x] A – my hint\n- [x] B\n- [ ] D\n\n## End\n- [x] C"


def test_roadmap_edits_and_checks_survive_game_switch_and_close(
        qt_app, translations, sessions, repository):
    # pylint: disable=unused-argument,protected-access
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    souls = _process_id(sessions, "DarkSoulsIII.ex", PROTON_GE)
    dialog = _dialog(translations, sessions, poe)
    roadmap = dialog.roadmap
    body = "## Start\nA note 🏆\n- [ ] A – Find a key.\n  * [X] B - Open the gate.\n"
    try:
        dialog.editor.setPlainText("- [ ] Regular Markdown")
        dialog.tabs.setCurrentWidget(roadmap)
        roadmap.edit_button.click()
        roadmap.editor.setPlainText(body)
        roadmap.edit_button.click()
        assert [box.isChecked() for box in roadmap.boxes] == [False, True]
        assert roadmap.boxes[1].accessibleDescription() == "Open the gate."
        roadmap.boxes[1].click()
        unchecked = body.replace("[X]", "[ ]")
        assert roadmap.editor.toPlainText() == unchecked
        assert dialog.dirty and dialog._autosave.isActive()
        dialog._autosave.timeout.emit()
        assert not dialog.dirty
        assert _note_bodies(sessions, poe) == [
            ("", "- [ ] Regular Markdown"), (ROADMAP_TITLE, unchecked)]
        roadmap.boxes[0].click()
        assert dialog.set_process(souls, "DarkSoulsIII.ex")
        assert not roadmap.boxes and not dialog.text()
        assert dialog.set_process(poe, "PillarsOfEternity")
        assert [box.isChecked() for box in roadmap.boxes] == [True, False]
        roadmap.boxes[0].click()
        dialog.reject()
        assert NoteRepository(sessions).window_notes(poe)[1].body == unchecked
    finally:
        dialog.close()


def test_roadmap_check_filter_export_and_reimport(qt_app, translations, sessions, repository,
                                                 roadmap_file):
    # pylint: disable=import-outside-toplevel
    from PySide6.QtCore import Qt  # pylint: disable=import-error,no-name-in-module
    from PySide6.QtTest import QTest  # pylint: disable=import-error,no-name-in-module
    from PySide6.QtWidgets import QLabel  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui.widgets.game_export import GameImportDialog

    export = read_export(roadmap_file)
    counts = export_counts(export)
    assert counts["notes"] == sum(counts.values()) == 1
    assert not export["templates"]
    target = _process_id(sessions, export["game"], export["processes"][0]["path"])
    notes = NoteRepository(sessions)
    notes.save_first_note(target, "Gold")
    importer = GameImportDialog(translations, repository)
    importer.load_file(roadmap_file)
    assert importer.selected_process.process_id == target and importer.merge.isChecked()
    importer.import_button.click()
    assert importer.result.added["notes"] == 1
    original = notes.window_notes(target)[1].body
    tasks = [task for line in original.splitlines() if (task := achievement(line))]
    assert len(tasks) == len({task.title for task in tasks}) == 40
    assert all(task.hint and not task.unlocked for task in tasks)
    assert tasks[0].title == "Key 1" and tasks[-1].title == "Key 40"
    dialog = _dialog(translations, sessions, target, export["game"])
    roadmap = dialog.roadmap
    try:
        dialog.tabs.setCurrentWidget(roadmap)
        dialog.show()
        qt_app.processEvents()
        assert dialog.text() == "Gold" and not dialog.dirty
        assert len(roadmap.boxes) == 40
        first = roadmap.boxes[0]
        for label in first.findChildren(QLabel):
            assert label.height() >= label.fontMetrics().height()
        QTest.mouseClick(first, Qt.MouseButton.LeftButton)
        assert roadmap.progress.text() == translations["notes.roadmap_progress"].format(
            unlocked=1, total=40)
        roadmap.open_only.click()
        assert first.isHidden() and not roadmap.boxes[1].isHidden()
        roadmap.open_only.click()
        assert not first.isHidden()
        dialog.save_button.click()
        checked = original.replace("- [ ]", "- [x]", 1)
        assert notes.window_notes(target)[1].body == checked
        saved = repository.export_game(export["game"])
        other = _process_id(sessions, "abrt-dbus", "/usr/sbin/abrt-dbus")
        repository.import_export(export, other)
        repository.import_export(saved, other, replace=True)
        assert notes.window_notes(other)[1].body == checked
        assert repository.import_export(export, target).skipped["notes"] == 1
        dialog.reload()
        assert roadmap.boxes[0].isChecked() and len(roadmap.boxes) == 40
        QTest.keyClick(roadmap.boxes[0], Qt.Key.Key_Space)
        dialog.save_pending()
        assert notes.window_notes(target)[1].body == original
    finally:
        dialog.close()


def test_notes_save_after_typing_with_the_button_and_on_closing(qt_app, translations, sessions,
                                                                  repository):
    # pylint: disable=unused-argument,import-outside-toplevel
    from grembyte.ui.widgets.code_editor import code_theme_colors

    poe = _process_id(sessions, "PillarsOfEternity", POE)
    dialog = _dialog(translations, sessions, poe)
    try:
        assert dialog.windowTitle() == translations["notes.title"].format(game="PillarsOfEternity")
        # The button saves even when nothing changed, without creating an empty entry.
        dialog.save_button.click()
        assert _note_bodies(sessions, poe) == []
        assert not dialog.dirty
        # Colouring the Markdown again (a theme change) changes no text
        dialog.editor.markdown_highlighter.set_colors(code_theme_colors())
        assert not dialog.dirty and not dialog._autosave.isActive()  # pylint: disable=protected-access

        dialog.editor.setPlainText("## Gold\n- `AddGold(int)`")
        assert dialog.dirty and dialog._autosave.isActive()  # pylint: disable=protected-access
        dialog._autosave.timeout.emit()  # pylint: disable=protected-access
        assert _note_bodies(sessions, poe) == [("", "## Gold\n- `AddGold(int)`")]

        dialog.tabs.setCurrentIndex(1)
        preview = dialog.preview.toPlainText()
        assert "Gold" in preview and "#" not in preview and "`" not in preview

        dialog.editor.setPlainText("Escape keeps this")
        dialog.reject()
        assert _note_bodies(sessions, poe) == [("", "Escape keeps this")]
    finally:
        dialog.close()


def test_open_notes_follow_the_attached_game(qt_app, translations, sessions, repository,
                                             monkeypatch):
    # pylint: disable=unused-argument,import-outside-toplevel,protected-access
    from PySide6.QtWidgets import QDialog  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui import main_window
    from grembyte.ui.widgets.game_notes import GameNotesDialog

    poe = _process_id(sessions, "PillarsOfEternity", POE)
    souls = _process_id(sessions, "DarkSoulsIII.ex", PROTON_GE)
    with sessions() as session:
        session.add(GameNote(process_id=poe, body="Gold"))
        session.commit()

    class ProcessPicker:  # pylint: disable=too-few-public-methods
        selected_pid = 12345
        selected_name = "DarkSoulsIII.ex"

        def __init__(self, *_args, **_kwargs):
            pass

        @staticmethod
        def exec():
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(main_window, "ProcessSelectDialog", ProcessPicker)
    monkeypatch.setattr(main_window.activity, "record", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(main_window.activity, "describe_process", lambda *_args: {})
    monkeypatch.setattr(main_window, "is_wine_process", lambda _pid: False)
    monkeypatch.setattr(main_window, "process_start_time", lambda _pid: 0)
    monkeypatch.setattr(main_window.MainWindow, "_take_over_from_cli",
                        lambda *_args: (True, None))
    monkeypatch.setattr(main_window.MainWindow, "_prepare_wine_gadget",
                        lambda *_args: (True, False))
    monkeypatch.setattr(main_window.MainWindow, "_known_process_id", lambda _self, _dlg: souls)
    for method in ("_stop_scan_and_refresh", "_stop_write_monitor", "_stop_freeze_worker",
                   "_close_process_tools", "_switch_pointer_dialogs", "_auto_select_backend",
                   "_load_saved_addresses", "_update_catalog_button"):
        monkeypatch.setattr(main_window.MainWindow, method, lambda *_args: None)
    monkeypatch.setattr(main_window, "GameNotesDialog", lambda *args, **kwargs: GameNotesDialog(
        *args, repository=NoteRepository(sessions), **kwargs))

    window = main_window.MainWindow("en")
    try:
        window._process_id = poe
        window._process_name = "PillarsOfEternity"
        dialog = GameNotesDialog(translations, poe, "PillarsOfEternity",
                                 repository=NoteRepository(sessions), parent=window)
        window._notes_dialog = dialog
        window._open_process_dialog()
        assert dialog.process_id == souls
        assert dialog.game == "DarkSoulsIII.ex"
        assert dialog.text() == ""
        assert _note_bodies(sessions, poe) == [("", "Gold")]
    finally:
        window.close()


class _FailingRepository(NoteRepository):
    """Notes that can be read but not saved (a locked database)."""

    def save_notes(self, process_id, body=None, roadmap=None, roadmap_categories=None):
        # pylint: disable=import-outside-toplevel
        from sqlalchemy.exc import OperationalError

        raise OperationalError("UPDATE", {}, Exception("database is locked"))


def test_notes_that_cannot_be_saved_are_not_dropped_without_asking(
        qt_app, translations, sessions, repository, monkeypatch):
    # pylint: disable=unused-argument,import-outside-toplevel
    from grembyte.ui.widgets.game_notes import GameNotesDialog

    poe = _process_id(sessions, "PillarsOfEternity", POE)
    souls = _process_id(sessions, "DarkSoulsIII.ex", PROTON_GE)
    dialog = GameNotesDialog(translations, poe, "PillarsOfEternity",
                             repository=_FailingRepository(sessions))
    asked = []
    answer = [False]

    def confirm_discard(error):
        asked.append(str(error))
        return answer[0]

    monkeypatch.setattr(dialog, "confirm_discard", confirm_discard)
    try:
        dialog.show()
        dialog.editor.setPlainText("Gold")
        # Cancel: the dialog stays with its text, on its game
        assert not dialog.close()
        assert dialog.isVisible() and dialog.text() == "Gold" and dialog.dirty
        dialog.reject()
        assert dialog.isVisible()
        assert not dialog.set_process(souls, "DarkSoulsIII.ex")
        assert dialog.process_id == poe and dialog.text() == "Gold"
        assert len(asked) == 3 and "locked" in asked[0]
        assert "locked" in dialog.status.text()
        # Discard: it goes
        answer[0] = True
        assert dialog.set_process(souls, "DarkSoulsIII.ex")
        assert dialog.process_id == souls and dialog.text() == ""
        dialog.editor.setPlainText("Souls")
        assert dialog.close()
        assert len(asked) == 5
    finally:
        answer[0] = True
        dialog.close()


def test_notes_change_game_and_save_the_previous_one(qt_app, translations, sessions, repository):
    # pylint: disable=unused-argument
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    souls = _process_id(sessions, "DarkSoulsIII.ex", PROTON_GE)
    with sessions() as session:
        session.add(GameNote(process_id=souls, body="Souls"))
        session.commit()
    dialog = _dialog(translations, sessions, poe)
    try:
        dialog.editor.setPlainText("Gold")
        dialog.set_process(souls, "DarkSoulsIII.ex")
        assert _note_bodies(sessions, poe) == [("", "Gold")]
        assert dialog.text() == "Souls" and not dialog.dirty
    finally:
        dialog.close()


def test_saved_games_dialog_lists_every_saved_process(qt_app, translations, sessions, repository):
    # pylint: disable=unused-argument,import-outside-toplevel
    from grembyte.ui.widgets.saved_games import SavedGamesDialog

    poe = _process_id(sessions, "PillarsOfEternity", POE)
    NoteRepository(sessions).save_first_note(poe, "Gold")
    dialog = SavedGamesDialog(translations, GameExportRepository(sessions), current=poe)
    try:
        names = [dialog.table.item(row, 0).text() for row in range(dialog.table.rowCount())]
        assert names == ["abrt-dbus", "DarkSoulsIII.ex", "DarkSoulsIII.ex", "PillarsOfEternity"]
        row = names.index("PillarsOfEternity")
        assert dialog.table.currentRow() == row
        assert dialog.table.item(row, 2).text() == "1"
        dialog.table.cellDoubleClicked.emit(row, 0)
        assert dialog.process.process_id == poe
    finally:
        dialog.close()


def test_main_window_opens_the_picked_games_notes_and_closes_them_with_the_game(
        qt_app, translations, sessions, repository, monkeypatch):
    # pylint: disable=unused-argument,import-outside-toplevel,protected-access
    from PySide6.QtWidgets import QDialog  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui import main_window
    from grembyte.ui.widgets.game_notes import GameNotesDialog

    poe = _process_id(sessions, "PillarsOfEternity", POE)
    picked = GameExportRepository(sessions).list_processes()[-1]

    class Picker:  # pylint: disable=too-few-public-methods
        process = picked

        def __init__(self, *_args, **_kwargs):
            pass

        @staticmethod
        def exec():
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(main_window, "SavedGamesDialog", Picker)
    monkeypatch.setattr(main_window, "GameNotesDialog", lambda *args, **kwargs: GameNotesDialog(
        *args, repository=NoteRepository(sessions), **kwargs))
    window = main_window.MainWindow("en")
    try:
        window._open_notes()  # nothing attached: the picker's game
        dialog = window._notes_dialog
        assert dialog.process_id == poe and dialog.game == "PillarsOfEternity"
        dialog.editor.setPlainText("Gold")
        window._save_notes()
        assert _note_bodies(sessions, poe) == [("", "Gold")]

        dialog.editor.setPlainText("not saved: the process is gone")
        window._notes_changed({poe}, removed={poe})
        qt_app.processEvents()
        assert window._notes_dialog is None
        assert _note_bodies(sessions, poe) == [("", "Gold")]
    finally:
        window.close()


def test_notes_preview_is_formatted_in_the_theme_colors(qt_app, translations, sessions,
                                                         repository):
    # pylint: disable=unused-argument,import-outside-toplevel
    from PySide6.QtGui import QTextCharFormat  # pylint: disable=import-error,no-name-in-module

    from grembyte.ui.styles.themes import ThemeManager
    from grembyte.ui.widgets.code_editor import apply_code_theme

    manager = ThemeManager(user_theme_dir="/tmp/no-grembyte-themes")
    colors = manager.load_theme("Solarized-Light")["colors"]
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    dialog = _dialog(translations, sessions, poe)
    try:
        dialog.editor.setPlainText(
            "## Gold\n- call `AddGold` in [the wiki](https://example.com)\n\n"
            "```js\nconst gold = 42;\n```\n\n| A | B |\n|---|---|\n| 1 | 2 |\n")
        dialog.tabs.setCurrentIndex(1)
        apply_code_theme(colors)
        document = dialog.preview.document()

        def format_at(token):
            cursor = document.find(token)
            cursor.setPosition(cursor.selectionStart() + 1)
            return QTextCharFormat(cursor.charFormat())

        assert format_at("Gold").foreground().color().name() == colors["code_keyword"]
        assert format_at("AddGold").foreground().color().name() == colors["code_string"]
        assert format_at("AddGold").background().color().name() == colors["surface"]
        assert format_at("the wiki").foreground().color().name() == colors["accent"]
        assert format_at("const").foreground().color().name() == colors["code_keyword"]
        assert format_at("42").foreground().color().name() == colors["code_number"]
        code_frame = document.find("const").currentFrame()
        assert code_frame.frameFormat().background().color().name() == colors["surface"]
        assert dialog.preview.toPlainText().count("`") == 0
    finally:
        apply_code_theme(manager.load_theme("Github-Dark")["colors"])
        dialog.close()


def test_fenced_code_lines_count_each_block():
    # pylint: disable=import-outside-toplevel
    from grembyte.ui.widgets.markdown_preview import fenced_code_lines

    assert fenced_code_lines("```js\na\n```\n\n```js\nb\nc\n```\n") == [1, 2]
    assert fenced_code_lines("```\n```\n> ```c\n> int x;\n> ```\n- item\n\n  ~~~\n  a\n\n  ~~~\n") == [
        1, 2]
    assert fenced_code_lines("````\n```\n````\n```js\nopen") == [1, 1]


def test_preview_frames_each_code_block_of_one_language(qt_app, translations, sessions,
                                                         repository):
    # pylint: disable=unused-argument
    poe = _process_id(sessions, "PillarsOfEternity", POE)
    dialog = _dialog(translations, sessions, poe)
    try:
        dialog.editor.setPlainText("```js\nconst a = `open\n```\n\n```js\nconst b = 1;\n```\n")
        dialog.tabs.setCurrentIndex(1)
        document = dialog.preview.document()
        first = document.find("const a").currentFrame()
        second = document.find("const b").currentFrame()
        assert first is not second
        assert len(document.rootFrame().childFrames()) == 2
        # The string left open in the first block does not colour the second
        cursor = document.find("const b")
        cursor.setPosition(cursor.selectionStart() + 1)
        assert cursor.charFormat().fontWeight() > 400
    finally:
        dialog.close()


def test_roadmap_markdown_navigation_and_checking(qt_app, translations, sessions,
                                                  repository, monkeypatch):
    from PySide6.QtCore import QPoint, Qt, QUrl
    from PySide6.QtGui import QDesktopServices, QTextTable
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel

    target = _process_id(sessions, "PillarsOfEternity", POE)
    body = """## Quick access

| Place | Goal |
| --- | ---: |
| [Go](#village) | **Gold** |

> A *hint*.

1. Look
2. Listen

- [ ] **E01 · First** — [Jump – to the village](#village)
- [ ] **S01** Find `gold` at [the guide](https://example.org/guide).

```md
- [x] Example
## Heading in code
```

""" + "- [ ] More\n" * 25 + """<a id="village"></a>

## The village
- [x] **E02 · Second** — Finished.
"""
    NoteRepository(sessions).save_notes(target, roadmap=body)
    dialog = _dialog(translations, sessions, target)
    view = dialog.roadmap
    try:
        dialog.tabs.setCurrentWidget(view)
        dialog.show()
        qt_app.processEvents()
        qt_app.processEvents()
        assert len(view.boxes) == 28
        assert set(view.targets) == {"quick-access", "the-village", "village"}
        first = view.targets["quick-access"]
        assert first.document().begin().blockFormat().headingLevel() == 2
        assert "A hint." in first.toPlainText()
        tables = [f for f in first.document().rootFrame().childFrames() if isinstance(f, QTextTable)]
        assert len(tables) == 1 and tables[0].rows() == 2
        assert view.boxes[0].accessibleName() == "E01 · First"
        assert view.boxes[0].accessibleDescription() == "Jump – to the village"
        assert view.boxes[1].accessibleName() == "S01 Find gold at the guide."
        hint = view.boxes[0].findChild(QLabel, "hint")
        QTest.mouseClick(hint, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(5, hint.height() // 2))
        assert not view.boxes[0].isChecked()
        scroll = view.scroll.verticalScrollBar()
        assert scroll.value() > 0
        first.anchorClicked.emit(QUrl("#quick-access"))
        assert scroll.value() == first.y()
        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", opened.append)
        view.boxes[1].findChild(QLabel).linkActivated.emit("https://example.org/guide")
        first.anchorClicked.emit(QUrl("file:///tmp/ignore"))
        assert opened == [QUrl("https://example.org/guide")]
        view.open_only.click()
        assert view.targets["village"].isHidden()
        first.anchorClicked.emit(QUrl("#village"))
        assert not view.open_only.isChecked() and not view.targets["village"].isHidden()
        assert not dialog.dirty
        view.boxes[1].click()
        assert view.editor.toPlainText() == body.replace("[ ] **S01", "[x] **S01")
    finally:
        dialog.close()


def test_roadmap_categories_save_separately_and_travel_with_the_note(
        qt_app, translations, sessions, repository, monkeypatch):
    from grembyte.ui.widgets.achievement_roadmap import _CategoryDialog

    source = _process_id(sessions, "PillarsOfEternity", POE)
    other = _process_id(sessions, "abrt-dbus", "/usr/sbin/abrt-dbus")
    notes = NoteRepository(sessions)
    body = "- [x] **E01 · A**\n- [ ] **S02** A stone\n- [ ] e03\n- [x] End\n"
    notes.save_notes(source, roadmap=body)
    dialog = _dialog(translations, sessions, source)
    view = dialog.roadmap

    def configure(editor):
        editor.editor.setPlainText("e = Goals\nE = Duplicate")
        editor._save()
        assert editor.error.text()
        editor.editor.setPlainText("E = Goals\nS = Stones")
        editor._save()
        return editor.result()

    monkeypatch.setattr(_CategoryDialog, "exec", configure)
    try:
        dialog.tabs.setCurrentWidget(view)
        view.configure.click()
        assert dialog.dirty and view.progress.text() == translations["notes.roadmap_total"].format(
            unlocked=2, total=4)
        assert {k: v.text() for k, v in view.counts.items()} == {"E": "1/2", "S": "0/1"}
        dialog.save_pending()
        saved = notes.window_notes(source)[1]
        assert saved.body == body and saved.roadmap_categories == {"E": "Goals", "S": "Stones"}
        view.open_only.click()
        view.boxes[2].click()
        assert view.counts["E"].text() == "2/2"
        dialog.save_pending()
        dialog.reload()
        assert not dialog.dirty and view.counts["E"].text() == "2/2"
        assert dialog.set_process(other, "Other")
        assert not view.counts
        export = repository.export_game("PillarsOfEternity")
        repository.import_export(export, other)
        assert notes.window_notes(other)[1].roadmap_categories == saved.roadmap_categories
        notes.save_notes(other, roadmap_categories={"E": "My labels"})
        repository.import_export(export, other)
        assert notes.window_notes(other)[1].roadmap_categories == {"E": "My labels"}
    finally:
        dialog.close()
