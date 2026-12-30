"""Editable Markdown checklist for a game's achievement roadmap."""

from functools import partial

from PySide6.QtCore import Qt  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import QTextCursor  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from grembyte.core.achievement_roadmap import achievement, heading
from grembyte.ui.widgets.icons import set_button_icon, theme_color


def _label(text, name):
    label = QLabel()
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    label.setWordWrap(True)
    return label


class _AchievementBox(QCheckBox):
    """A keyboard-operable check box with a wrapping title and hint."""

    def __init__(self, task):
        super().__init__()
        self.setAccessibleName(task.title)
        self.setAccessibleDescription(task.hint)
        self.setChecked(task.unlocked)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 4, 0, 4)
        layout.setSpacing(2)
        for text, name in ((task.title, "title"), (task.hint, "hint")):
            if text:
                label = _label(text, name)
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                layout.addWidget(label)

    def sizeHint(self):  # pylint: disable=invalid-name
        return self.layout().sizeHint()

    def minimumSizeHint(self):  # pylint: disable=invalid-name
        return self.layout().minimumSize()

    def hitButton(self, position):  # pylint: disable=invalid-name
        return self.rect().contains(position)


class AchievementRoadmap(QWidget):
    """The editor holds the saved Markdown. Ticking a box edits just its marker."""

    def __init__(self, translations, editor):
        super().__init__()
        self.translations = translations
        self.editor = editor
        self.boxes = []
        self.sections = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        bar = QHBoxLayout()
        self.progress = QLabel()
        self.progress.setWordWrap(True)
        bar.addWidget(self.progress, 1)
        self.open_only = QCheckBox(translations["notes.roadmap_open"])
        self.open_only.toggled.connect(self._update_progress)
        bar.addWidget(self.open_only)
        self.edit_button = QPushButton()
        self.edit_button.setAutoDefault(False)
        self.edit_button.setCheckable(True)
        self.edit_button.toggled.connect(self._set_editing)
        bar.addWidget(self.edit_button)
        layout.addLayout(bar)
        self.pages = QStackedLayout()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.pages.addWidget(self.scroll)
        self.pages.addWidget(editor)
        layout.addLayout(self.pages, 1)
        self._style(theme_color("accent"), theme_color("muted"))

    def _style(self, accent, muted):
        self.scroll.setStyleSheet(
            f"QLabel#heading {{ color: {accent}; font-weight: bold; padding-top: 6px; }}"
            f"QLabel#hint {{ color: {muted}; }}"
            "QLabel#title { font-weight: bold; }")

    def code_theme_changed(self, colors):
        """Refresh section and hint colours with the Markdown editor's theme."""
        self._style(colors["accent"], colors["muted"])

    def load(self, body):
        """Start a newly opened roadmap in checklist mode."""
        self.editor.setPlainText(body)
        self.open_only.setChecked(False)
        if self.edit_button.isChecked():
            self.edit_button.setChecked(False)
        else:
            self._set_editing(False)
        self.scroll.verticalScrollBar().setValue(0)

    def _set_editing(self, editing):
        self.open_only.setVisible(not editing)
        self.pages.setCurrentWidget(self.editor if editing else self.scroll)
        if editing:
            self.edit_button.setText(self.translations["notes.roadmap_list"])
            set_button_icon(self.edit_button, "check_box")
            self.progress.setText(self.translations["notes.roadmap_format"])
            self.editor.setFocus()
        else:
            self.edit_button.setText(self.translations["notes.roadmap_edit"])
            set_button_icon(self.edit_button, "edit")
            self._show_list()

    def _show_list(self):
        position = self.scroll.verticalScrollBar().value()
        contents = QWidget()
        layout = QVBoxLayout(contents)
        layout.setContentsMargins(4, 0, 8, 4)
        self.boxes = []
        self.sections = []
        for number, line in enumerate(self.editor.toPlainText().split("\n")):
            if not line.strip():
                continue
            task = achievement(line)
            if task:
                box = _AchievementBox(task)
                box.toggled.connect(partial(self._toggle, number, task.column))
                layout.addWidget(box)
                self.boxes.append(box)
            else:
                title = heading(line)
                label = _label(title or line, "heading" if title else "hint")
                layout.addWidget(label)
                if title:
                    self.sections.append((len(self.boxes), []))
                if self.sections:
                    self.sections[-1][1].append(label)
        if not self.boxes:
            layout.addWidget(_label(self.translations["notes.roadmap_empty"], "hint"))
        layout.addStretch()
        self.scroll.setWidget(contents)
        self._update_progress()
        self.scroll.verticalScrollBar().setValue(position)

    def _toggle(self, number, column, checked):
        block = self.editor.document().findBlockByNumber(number)
        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + column)
        cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText("x" if checked else " ")
        self._update_progress()

    def _update_progress(self):
        hide = self.open_only.isChecked()
        for box in self.boxes:
            box.setVisible(not hide or not box.isChecked())
        end = len(self.boxes)
        for start, labels in reversed(self.sections):
            # Keep introductory text, but hide a completed chapter with its hints.
            visible = not hide or start == end or any(
                not box.isChecked() for box in self.boxes[start:end])
            for label in labels:
                label.setVisible(visible)
            end = start
        self.progress.setText(self.translations["notes.roadmap_progress"].format(
            unlocked=sum(box.isChecked() for box in self.boxes), total=len(self.boxes)))
