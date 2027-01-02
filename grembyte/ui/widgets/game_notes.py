"""The notes the user keeps on a game, as Markdown (View > Notes).

A narrow window that docks to the right of the main window (``pin_button``).
"Write" edits the text with its Markdown syntax coloured, "Preview" shows
it rendered (GitHub's Markdown).
The text is saved shortly after typing stops, when the window closes or
changes game, and with the save button (Ctrl+S), which always saves.

The achievement roadmap is a separate note with an interactive checklist.
"""

from datetime import datetime

from PySide6.QtCore import QSignalBlocker, Qt, QTimer  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import (  # pylint: disable=import-error,no-name-in-module
    QFontDatabase,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
)
from sqlalchemy.exc import SQLAlchemyError

from grembyte.db.repository.notes import NoteRepository
from grembyte.ui.widgets.achievement_roadmap import AchievementRoadmap
from grembyte.ui.widgets.code_editor import MarkdownHighlighter, code_theme_colors
from grembyte.ui.widgets.docking import TAB_TITLE, PinButton
from grembyte.ui.widgets.icons import set_button_icon
from grembyte.ui.widgets.markdown_preview import MarkdownPreview

# How long typing has to pause before the text is saved
AUTOSAVE_MS = 2000
_WRITE, _PREVIEW = range(2)


def _markdown_editor(placeholder):
    editor = QPlainTextEdit()
    editor.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    editor.setPlaceholderText(placeholder)
    editor.markdown_highlighter = MarkdownHighlighter(editor.document(), code_theme_colors())
    return editor


class GameNotesDialog(QDialog):
    """Write and preview notes of the saved process ``process_id``."""

    def __init__(self, translations, process_id, game, repository=None, parent=None,
                 autosave_ms=AUTOSAVE_MS):
        super().__init__(parent)
        self.translations = translations
        self.repository = repository or NoteRepository()
        self.process_id = None
        self.game = None
        self.dirty = False
        self.resize(460, 600)

        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.editor = _markdown_editor(translations["notes.placeholder"])
        self.roadmap = AchievementRoadmap(
            translations, _markdown_editor(translations["notes.roadmap_placeholder"]))
        self._shown_text = self._saved_text = ("", "", {})
        self.editor.textChanged.connect(self._on_text_changed)
        self.roadmap.editor.textChanged.connect(self._on_text_changed)
        self.roadmap.categories_changed.connect(self._on_text_changed)
        self.preview = MarkdownPreview()
        self.preview.setPlaceholderText(translations["notes.preview_empty"])
        self.tabs.addTab(self.editor, translations["notes.write"])
        self.tabs.addTab(self.preview, translations["notes.preview"])
        self.tabs.addTab(self.roadmap, translations["notes.roadmap"])
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        bar = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        self.pin_button = PinButton(translations)
        bar.addWidget(self.pin_button)
        self.save_button = QPushButton(translations["notes.save"])
        self.save_button.setObjectName("btn_primary")
        set_button_icon(self.save_button, "save")
        self.save_button.setToolTip(translations["notes.save_tooltip"])
        self.save_button.setAutoDefault(False)
        self.save_button.clicked.connect(self.save)
        bar.addWidget(self.save_button)
        layout.addLayout(bar)
        save = QShortcut(QKeySequence(QKeySequence.StandardKey.Save), self)
        # Docked, the main window is the dialog's window: only while it has the focus
        save.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        save.activated.connect(self.save)

        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(autosave_ms)
        self._autosave.timeout.connect(self.save)

        self.set_process(process_id, game)

    def text(self):
        return self.editor.toPlainText()

    def _texts(self):
        return self.text(), self.roadmap.editor.toPlainText(), self.roadmap.categories

    def set_process(self, process_id, game):
        """Show the note of another saved process (the text shown is saved first).

        Returns False when the text cannot be saved and the user keeps it.
        """
        if process_id == self.process_id:
            return True
        if not self.save_or_discard():
            return False
        self.process_id = process_id
        self.game = game
        self.setWindowTitle(self.translations["notes.title"].format(game=game))
        self.setProperty(TAB_TITLE, self.translations["notes.tab_title"].format(game=game))
        self.reload()
        return True

    def reload(self):
        """Show the note as saved, dropping changes not saved yet."""
        self._autosave.stop()
        try:
            note, roadmap = self.repository.window_notes(self.process_id)
        except SQLAlchemyError as error:
            note = roadmap = None
            self.status.setText(self.translations["notes.load_failed"].format(error=error))
        else:
            self.status.clear()
        with QSignalBlocker(self.editor), QSignalBlocker(self.roadmap.editor):
            self.editor.setPlainText("" if note is None else note.body)
            self.roadmap.load(roadmap.body if roadmap else "",
                              roadmap.roadmap_categories if roadmap else {})
        self._shown_text = self._saved_text = self._texts()
        self.dirty = False
        self._render_preview()

    def save(self):
        """Save the text now, changed or not; returns whether it was saved."""
        return self._save() is None

    def _save(self):
        """Save the text now; returns the error if it failed, else None."""
        self._autosave.stop()
        if self.process_id is None:
            return None
        body, roadmap, categories = self._texts()
        # A manual save includes the active note even when it has not changed.
        active = self.tabs.currentWidget() is self.roadmap
        save_roadmap = active or (roadmap, categories) != self._saved_text[1:]
        try:
            self.repository.save_notes(
                self.process_id,
                body=body if not active or body != self._saved_text[0] else None,
                roadmap=roadmap if save_roadmap else None,
                roadmap_categories=categories if save_roadmap else None)
        except SQLAlchemyError as error:
            self.status.setText(self.translations["notes.save_failed"].format(error=error))
            return error
        self._saved_text = body, roadmap, categories
        self.dirty = False
        self.status.setText(self.translations["notes.saved"].format(
            time=datetime.now().strftime("%H:%M:%S")))
        return None

    def save_pending(self):
        """Save the text if it changed since it was last saved."""
        if self.dirty:
            self.save()

    def save_or_discard(self):
        """Save changed text before it goes away; returns whether it may go.

        If saving fails the user is asked whether to drop the text.
        """
        if not self.dirty:
            return True
        error = self._save()
        if error is None:
            return True
        if not self.confirm_discard(error):
            return False
        self.dirty = False
        return True

    def confirm_discard(self, error):
        """Ask whether to drop the text that cannot be saved because of ``error``."""
        answer = QMessageBox.warning(
            self, self.translations["notes.discard_title"],
            self.translations["notes.discard_question"].format(error=error),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Discard

    def _on_text_changed(self):
        # Rehighlighting (e.g. a theme change) signals a change without one
        text = self._texts()
        if text == self._shown_text:
            return
        self._shown_text = text
        self.dirty = True
        self.status.setText(self.translations["notes.unsaved"])
        self._autosave.start()

    def _on_tab_changed(self, index):
        if index == _PREVIEW:
            self._render_preview()

    def _render_preview(self):
        self.preview.set_markdown(self.text())

    def closeEvent(self, event):  # pylint: disable=invalid-name
        if not self.save_or_discard():
            event.ignore()
            return
        super().closeEvent(event)

    def done(self, result):  # pylint: disable=invalid-name
        # Escape rejects the dialog without a closeEvent
        if not self.save_or_discard():
            return
        super().done(result)
