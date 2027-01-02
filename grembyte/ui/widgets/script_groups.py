"""Manage a game's script groups, their hotkeys and ordered steps."""

from PySide6.QtCore import Qt, Signal  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import QKeySequence  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from grembyte.core import hotkeys, messages
from grembyte.core.script_groups import ACTIONS, OVERLAY_MODES, ScriptGroup
from grembyte.ui.widgets.code_explorer import BoundedComboBox
from grembyte.ui.widgets.dialog_buttons import dialog_button_row
from grembyte.ui.widgets.icons import set_button_icon, theme_color
from grembyte.ui.widgets.labels import WrappedLabel
from grembyte.ui.widgets.spin_boxes import overlay_duration_box
from grembyte.ui.widgets.table import resizable_columns, set_row_height


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().hide()
    set_row_height(table)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    resizable_columns(table)
    return table


def _button(layout, text, icon, callback):
    button = QPushButton(text)
    button.setAutoDefault(False)
    if icon == "delete":
        button.setObjectName("btn_danger")
    set_button_icon(button, icon)
    button.clicked.connect(callback)
    layout.addWidget(button)
    return button


class GroupEditor(QDialog):
    """Edit a draft. The script picker and the rows use saved ids, never labels."""

    def __init__(self, translations, scripts, groups, group=None, parent=None):
        super().__init__(parent)
        self.translations = t = translations
        self.scripts = scripts
        self.others = [other for other in groups if other != group]
        self.group_id = group.id if group else None
        self.group = None
        self.setWindowTitle(t["scripts.group_edit" if group else "scripts.group_new"])
        self.resize(600, 485)
        outer = QVBoxLayout(self)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        steps = QWidget()
        self.tabs.addTab(steps, t["scripts.group_steps"])
        layout = QVBoxLayout(steps)
        form = QFormLayout()
        self.name = QLineEdit(group.name if group else "")
        form.addRow(t["scripts.param_name"], self.name)
        self.key = QKeySequenceEdit(QKeySequence(group.hotkey if group else ""))
        self.key.setMaximumSequenceLength(1)
        self.key.setClearButtonEnabled(True)
        form.addRow(t["scripts.hotkey"], self.key)
        layout.addLayout(form)
        layout.addWidget(WrappedLabel(t["scripts.group_hint"]))
        self.table = _table([t["scripts.column_label"], t["scripts.group_action"]])
        self.table.verticalHeader().show()
        self.table.itemSelectionChanged.connect(self._selection)
        layout.addWidget(self.table, 1)
        tools = QHBoxLayout()
        self.picker = BoundedComboBox()
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.picker.setAccessibleName(t["scripts.editor_tab"])
        tools.addWidget(self.picker, 1)
        self.add = _button(tools, t["button.add"], "add", self._add)
        self.remove = _button(tools, t["scripts.remove"], "remove", self._remove)
        self.up = _button(tools, "", "expand_less", lambda: self._move(-1))
        self.down = _button(tools, "", "expand_more", lambda: self._move(1))
        for button, key in ((self.up, "scripts.group_up"), (self.down, "scripts.group_down")):
            button.setAccessibleName(t[key])
            button.setToolTip(t[key])
        layout.addLayout(tools)
        self.keep_going = QCheckBox(t["scripts.group_continue"])
        self.keep_going.setChecked(group.continue_on_error if group else True)
        layout.addWidget(self.keep_going)
        overlay = QWidget()
        self.tabs.addTab(overlay, t["scripts.overlay"])
        controls = QFormLayout(overlay)
        controls.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.overlay_mode = QComboBox()
        for mode in OVERLAY_MODES:
            self.overlay_mode.addItem(t[f"scripts.group_overlay_{mode}"], mode)
        self.overlay_mode.setCurrentIndex(OVERLAY_MODES.index(group.overlay_mode) if group else 0)
        controls.addRow(t["scripts.group_overlay_content"], self.overlay_mode)
        self.overlay_duration = overlay_duration_box(t, group)
        controls.addRow(t["scripts.overlay_duration"], self.overlay_duration)
        controls.addRow(WrappedLabel(t["scripts.group_overlay_help"]))
        self.error = WrappedLabel("")
        self.error.setStyleSheet(f"color:{theme_color('danger')};")
        outer.addWidget(self.error)
        outer.addLayout(dialog_button_row(t, "button.save", self._save, self.reject))
        self._show_steps(group.steps if group else (), 0)

    def _steps(self):
        steps = []
        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 1)
            script_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            steps.append((script_id, combo.currentData() if combo else "run"))
        return steps

    def _label(self, script_id):
        spec = self.scripts.get(script_id)
        label = spec.label if spec and spec.label else self.translations["scripts.unnamed"]
        return f"{label}  (#{script_id})"

    def _show_steps(self, steps, selected):
        self.table.setRowCount(0)
        self.table.setRowCount(len(steps))
        for row, (script_id, action) in enumerate(steps):
            item = QTableWidgetItem(self._label(script_id))
            item.setData(Qt.ItemDataRole.UserRole, script_id)
            self.table.setItem(row, 0, item)
            spec = self.scripts.get(script_id)
            if not spec or spec.mode != "repeat":
                self.table.setItem(row, 1, QTableWidgetItem(self.translations["scripts.group_run"]))
                if action != "run":
                    self.error.setText(self.translations["scripts.group_wrong_mode"])
                continue
            combo = QComboBox()
            for choice in ACTIONS:
                combo.addItem(self.translations[f"scripts.group_{choice}"], choice)
            combo.setCurrentIndex(combo.findData(action))
            combo.activated.connect(lambda _index, chosen=row: self.table.selectRow(chosen))
            # Styled table cells pad both sides of their editor.
            cell = QTableWidgetItem()
            size = combo.sizeHint()
            size.setWidth(size.width() + 50)
            cell.setSizeHint(size)
            self.table.setItem(row, 1, cell)
            self.table.setCellWidget(row, 1, combo)
            self.table.setRowHeight(row, max(self.table.rowHeight(row), combo.sizeHint().height()))
        if steps:
            self.table.selectRow(min(selected, len(steps) - 1))
        used = {script_id for script_id, _ in steps}
        self.picker.clear()
        for script_id in self.scripts:
            if script_id not in used:
                self.picker.addItem(self._label(script_id), script_id)
        self.add.setEnabled(self.picker.count() > 0)
        self._selection()

    def _selection(self):
        row = self.table.currentRow()
        self.remove.setEnabled(row >= 0)
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.table.rowCount() - 1)

    def _add(self):
        script_id = self.picker.currentData()
        action = "enable" if self.scripts[script_id].mode == "repeat" else "run"
        steps = self._steps()
        self._show_steps([*steps, (script_id, action)], len(steps))

    def _remove(self):
        steps = self._steps()
        row = self.table.currentRow()
        steps.pop(row)
        self._show_steps(steps, row)

    def _move(self, offset):
        steps = self._steps()
        row = self.table.currentRow()
        steps.insert(row + offset, steps.pop(row))
        self._show_steps(steps, row + offset)

    def _save(self):
        t = self.translations
        name = self.name.text().strip()
        steps = tuple(self._steps())
        try:
            key = hotkeys.normalized(self.key.keySequence().toString(
                QKeySequence.SequenceFormat.PortableText))
        except ValueError as error:
            self.error.setText(messages.describe(error))
            return
        if not name or not steps:
            self.error.setText(t["scripts.group_incomplete"])
        elif any(other.name.casefold() == name.casefold() for other in self.others):
            self.error.setText(t["scripts.group_duplicate"])
        elif key and any(entry.hotkey == key for entry in (*self.others, *self.scripts.values())):
            self.error.setText(t["scripts.group_key_taken"].format(hotkey=key))
        elif any(script_id not in self.scripts for script_id, _ in steps):
            self.error.setText(t["scripts.group_unavailable"])
        else:
            self.group = ScriptGroup(name, steps, key, self.keep_going.isChecked(), self.group_id,
                                     self.overlay_mode.currentData(),
                                     round(self.overlay_duration.value() * 1000))
            self.accept()


class GroupDialog(QDialog):
    """Manage the attached program's groups. Changes are saved immediately."""

    changed = Signal(list)
    run_requested = Signal(object)

    def __init__(self, translations, repository, process_id, scripts, groups, runner, parent):
        super().__init__(parent)
        self.translations = t = translations
        self.repository = repository
        self.process_id = process_id
        self.scripts = scripts
        self.groups = groups
        self.runner = runner
        self.setWindowTitle(t["scripts.group_title"])
        self.resize(590, 335)
        layout = QVBoxLayout(self)
        tools = QHBoxLayout()
        self.new = _button(tools, t["scripts.new"], "add", lambda: self._edit(None))
        self.edit = _button(tools, t["scripts.edit"], "edit", self._edit_selected)
        self.run = _button(tools, t["scripts.run"], "play_circle", self._run)
        tools.addStretch()
        self.remove = _button(tools, t["scripts.remove"], "delete", self._remove)
        layout.addLayout(tools)
        self.table = _table([t["scripts.param_name"], t["scripts.title"], t["scripts.hotkey"]])
        self.table.itemSelectionChanged.connect(self._selection)
        self.table.doubleClicked.connect(self._edit_selected)
        layout.addWidget(self.table)
        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        _button(bottom, t["templates.close"], "close", self.accept)
        layout.addLayout(bottom)
        self.runner.finished.connect(self._finished)
        self._fill()

    def _fill(self, selected=None):
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.groups))
        current = 0
        for row, group in enumerate(self.groups):
            for col, value in enumerate((group.name, str(len(group.steps)), group.hotkey)):
                self.table.setItem(row, col, QTableWidgetItem(value))
            if group.id == selected:
                current = row
        if self.groups:
            self.table.selectRow(current)
        self.status.setText("" if self.groups else self.translations["scripts.group_empty"])
        self._selection()

    def _selected(self):
        row = self.table.currentRow()
        return self.groups[row] if 0 <= row < len(self.groups) else None

    def _selection(self):
        group = self._selected()
        available = group is not None and not self.runner.busy(group.id)
        for button in (self.edit, self.run, self.remove):
            button.setEnabled(available)

    def _edit_selected(self):
        if self.edit.isEnabled():
            self._edit(self._selected())

    def _edit(self, group):
        dialog = GroupEditor(self.translations, self.scripts, self.groups, group, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and self.isVisible():
            self._change(self.repository.save_group, dialog.group)
        dialog.deleteLater()

    def _remove(self):
        group = self._selected()
        prompt = self.translations["scripts.group_remove"].format(name=group.name)
        answer = QMessageBox.question(self, self.windowTitle(), prompt)
        if answer == QMessageBox.StandardButton.Yes and self.isVisible():
            self._change(self.repository.delete_group, group.id)

    def _change(self, action, value):
        try:
            selected = action(self.process_id, value)
            self.groups = self.repository.list_groups(self.process_id)
        except (SQLAlchemyError, ValueError) as error:
            self.status.setText(self.translations["scripts.db_failed"].format(message=error))
            return
        self.changed.emit(self.groups)
        self._fill(selected)

    def _run(self):
        group = self._selected()
        self.status.setText(self.translations["scripts.group_running"].format(name=group.name))
        self.run_requested.emit(group)
        self._selection()

    def _finished(self, group_id, count, total):
        group = next((g for g in self.groups if g.id == group_id), None)
        if group:
            self.status.setText(self.translations["scripts.group_summary"].format(
                name=group.name, count=count, total=total))
        self._selection()
