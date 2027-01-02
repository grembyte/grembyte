"""Editable Markdown checklist for a game's achievement roadmap."""

import math
from collections import Counter
from functools import partial

from PySide6.QtCore import QSize, Qt, QUrl, Signal  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import QDesktopServices, QTextCursor  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from grembyte.core.achievement_roadmap import heading_id, roadmap_lines
from grembyte.ui.widgets.dialog_buttons import dialog_button_row
from grembyte.ui.widgets.icons import set_button_icon, theme_color
from grembyte.ui.widgets.labels import WrappedLabel
from grembyte.ui.widgets.markdown_preview import MarkdownPreview, inline_markdown


class _CategoryDialog(QDialog):
    """Edit the optional prefix map without changing the note itself."""

    def __init__(self, translations, categories, parent):
        super().__init__(parent)
        self.translations = t = translations
        self.setWindowTitle(t["notes.categories"])
        self.resize(400, 310)
        layout = QVBoxLayout(self)
        layout.addWidget(WrappedLabel(t["notes.categories_help"]))
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(t["notes.categories_example"])
        self.editor.setPlainText("\n".join(f"{key} = {label}" for key, label in categories.items()))
        layout.addWidget(self.editor)
        self.error = WrappedLabel("")
        self.error.setStyleSheet(f"color: {theme_color('danger')};")
        layout.addWidget(self.error)
        layout.addLayout(dialog_button_row(t, "button.save", self._save, self.reject))

    def _save(self):
        self.categories = {}
        for number, line in enumerate(self.editor.toPlainText().splitlines(), 1):
            if not line.strip():
                continue
            key, _, label = line.partition("=")
            key = key.strip().upper()
            if not key.isalpha() or key in self.categories or not label.strip():
                self.error.setText(self.translations["notes.categories_invalid"].format(line=number))
                return
            self.categories[key] = label.strip()
        self.accept()


class _RoadmapText(MarkdownPreview):
    """One run of Markdown between tasks. The surrounding list scrolls vertically."""

    def __init__(self, text, follow):
        super().__init__()
        self.setFrameShape(self.Shape.NoFrame)
        self.setStyleSheet("background: transparent; padding: 0; border: 0;")
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.anchorClicked.connect(follow)
        self.document().setDocumentMargin(2)
        self.set_markdown(text)

    def set_markdown(self, text):
        super().set_markdown(text)
        self._fit_height()

    def sizeHint(self):  # pylint: disable=invalid-name
        return QSize(0, self.height())

    def minimumSizeHint(self):  # pylint: disable=invalid-name
        return self.sizeHint()

    def resizeEvent(self, event):  # pylint: disable=invalid-name
        super().resizeEvent(event)
        self._fit_height()

    def _fit_height(self):
        width = self.viewport().width()
        self.document().setTextWidth(width)
        size = self.document().size()
        height = math.ceil(size.height())
        if size.width() > width:
            height += self.horizontalScrollBar().sizeHint().height()
        if height != self.height():
            self.setFixedHeight(height)

    def wheelEvent(self, event):  # pylint: disable=invalid-name
        if event.angleDelta().x() or event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            super().wheelEvent(event)
        else:
            event.ignore()


class _TaskLabel(QLabel):
    """Keep checklist links usable without intercepting clicks on ordinary text."""

    def __init__(self, text, name, follow):
        super().__init__()
        self.markdown = text
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        keys = ("code_string", "surface", "accent")
        self.code_theme_changed({key: theme_color(key) for key in keys})
        if "<a href=" in self.text():
            self.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                         | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            self.linkActivated.connect(follow)
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def code_theme_changed(self, colors):
        plain, rich = inline_markdown(self.markdown, colors)
        self.setAccessibleName(plain)
        self.setText(rich)


class _AchievementBox(QCheckBox):
    """A keyboard-operable check box with a wrapping title and hint."""

    def __init__(self, task, follow):
        super().__init__()
        self.prefix = task.prefix
        self.setChecked(task.unlocked)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 4, 0, 4)
        layout.setSpacing(2)
        title = _TaskLabel(task.title, "title" if task.hint else "task", follow)
        self.setAccessibleName(title.accessibleName())
        layout.addWidget(title)
        if task.hint:
            hint = _TaskLabel(task.hint, "hint", follow)
            self.setAccessibleDescription(hint.accessibleName())
            layout.addWidget(hint)

    def sizeHint(self):  # pylint: disable=invalid-name
        return self.layout().sizeHint()

    def minimumSizeHint(self):  # pylint: disable=invalid-name
        return self.layout().minimumSize()

    def hitButton(self, position):  # pylint: disable=invalid-name
        return self.rect().contains(position)


class AchievementRoadmap(QWidget):
    """The editor holds the saved Markdown. Ticking a box edits just its marker."""

    categories_changed = Signal()

    def __init__(self, translations, editor):
        super().__init__()
        self.translations = translations
        self.editor = editor
        self.boxes = []
        self.sections = []
        self.targets = {}
        self.categories = {}
        self.counts = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        bar = QHBoxLayout()
        self.progress = QLabel()
        self.progress.setWordWrap(True)
        bar.addWidget(self.progress, 1)
        self.open_only = QCheckBox(translations["notes.roadmap_open"])
        self.open_only.toggled.connect(self._update_progress)
        bar.addWidget(self.open_only)
        self.configure = QPushButton()
        self.configure.setAutoDefault(False)
        self.configure.setToolTip(translations["notes.categories"])
        self.configure.setAccessibleName(translations["notes.categories"])
        set_button_icon(self.configure, "tune")
        self.configure.clicked.connect(self._configure)
        bar.addWidget(self.configure)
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
            f"QLabel#count {{ color: {accent}; font-weight: bold; }}"
            f"QLabel#hint {{ color: {muted}; }}"
            "QLabel#title { font-weight: bold; }")

    def code_theme_changed(self, colors):
        """Refresh counter and hint colours with the Markdown editor's theme."""
        self._style(colors["accent"], colors["muted"])

    def load(self, body, categories=None):
        """Start a newly opened roadmap in checklist mode."""
        self.editor.setPlainText(body)
        self.categories = categories or {}
        self.open_only.setChecked(False)
        if self.edit_button.isChecked():
            self.edit_button.setChecked(False)
        else:
            self._set_editing(False)
        self.scroll.verticalScrollBar().setValue(0)

    def _configure(self):
        dialog = _CategoryDialog(self.translations, self.categories, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.categories != self.categories:
            self.categories = dialog.categories
            self._show_list()
            self.categories_changed.emit()
        dialog.deleteLater()

    def _set_editing(self, editing):
        self.open_only.setVisible(not editing)
        self.configure.setVisible(not editing)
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

    def _category_grid(self):
        grid = QGridLayout()
        grid.setContentsMargins(4, 4, 4, 8)
        grid.setHorizontalSpacing(12)
        for index, (prefix, name) in enumerate(self.categories.items()):
            row, col = divmod(index, 2)
            label = QLabel()
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setText(name)
            grid.addWidget(label, row, col * 2)
            count = QLabel()
            count.setObjectName("count")
            count.setAccessibleName(name)
            self.counts[prefix] = count
            grid.addWidget(count, row, col * 2 + 1)
            grid.setColumnStretch(col * 2, 1)
        return grid

    def _show_list(self):
        position = self.scroll.verticalScrollBar().value()
        contents = QWidget()
        layout = QVBoxLayout(contents)
        layout.setContentsMargins(4, 0, 8, 4)
        self.boxes = []
        self.sections = []
        self.targets = {}
        self.counts = {}
        if self.categories:
            layout.addLayout(self._category_grid())
        pending = []
        lines = []

        def add(widget):
            layout.addWidget(widget)
            for target in pending:
                self.targets.setdefault(target, widget)
            pending.clear()

        def flush():
            text = "\n".join(lines).strip("\n")
            lines.clear()
            if text.strip():
                preview = _RoadmapText(text, self._follow)
                add(preview)
                if self.sections:
                    self.sections[-1][1].append(preview)

        source = self.editor.toPlainText()
        for number, (line, title, task, anchor) in enumerate(roadmap_lines(source)):
            if title or task or anchor:
                flush()
            if anchor:
                pending.append(anchor)
                continue
            if title:
                self.sections.append((len(self.boxes), []))
                pending.append(heading_id(title))
            if task:
                box = _AchievementBox(task, self._follow)
                box.toggled.connect(partial(self._toggle, number, task.column))
                add(box)
                self.boxes.append(box)
            else:
                lines.append(line)
        flush()
        if not self.boxes:
            layout.addWidget(WrappedLabel(self.translations["notes.roadmap_empty"]))
        layout.addStretch()
        self.scroll.setWidget(contents)
        self._update_progress()
        self.scroll.verticalScrollBar().setValue(position)

    def _follow(self, link):
        url = QUrl(link)
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        elif url.toString().startswith("#"):
            target = self.targets.get(url.fragment())
            if target:
                if target.isHidden():
                    self.open_only.setChecked(False)
                    self.scroll.widget().layout().activate()
                self.scroll.verticalScrollBar().setValue(target.y())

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
        totals = Counter(box.prefix for box in self.boxes)
        checked = Counter(box.prefix for box in self.boxes if box.isChecked())
        for key, count in self.counts.items():
            count.setText(self.translations["notes.category_count"].format(
                unlocked=checked[key], total=totals[key]))
        key = "notes.roadmap_total" if self.categories else "notes.roadmap_progress"
        self.progress.setText(self.translations[key].format(
            unlocked=checked.total(), total=len(self.boxes)))
