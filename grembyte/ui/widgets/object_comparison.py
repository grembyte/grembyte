"""Compare live object fields against a fixed baseline in the inspector."""

from PySide6.QtCore import Qt  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from grembyte.features.object_comparison import compare
from grembyte.ui.widgets.icons import set_button_icon, theme_qcolor
from grembyte.ui.widgets.table import (
    add_copy_actions,
    resizable_columns,
    set_row_height,
)


class ObjectComparisonDialog(QDialog):
    """Two explicit reads, independent of the inspector's live refresh."""

    def __init__(self, inspector):
        super().__init__(inspector)
        self.inspector = inspector
        self.translations = t = inspector.translations
        self.setWindowTitle(t["inspector.compare_title"].format(name=inspector.type_name))
        self.resize(930, 560)
        self.baseline = None
        self.current = None
        self.differences = []
        self.pending = False
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel(t["inspector.compare_depth"]))
        self.depth = QSpinBox()
        self.depth.setRange(0, 4)
        self.depth.setValue(2)
        self.depth.setToolTip(t["inspector.compare_depth_hint"])
        controls.addWidget(self.depth)
        controls.addStretch()
        self.capture = QPushButton(t["inspector.capture"])
        set_button_icon(self.capture, "looks_one")
        self.capture.clicked.connect(lambda: self.read(True))
        controls.addWidget(self.capture)
        self.update_button = QPushButton(t["inspector.compare_now"])
        set_button_icon(self.update_button, "looks_two")
        self.update_button.clicked.connect(lambda: self.read(False))
        self.update_button.setEnabled(False)
        controls.addWidget(self.update_button)
        layout.addLayout(controls)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(t["inspector.field_filter"])
        self.search.setClearButtonEnabled(True)
        self.mode = QComboBox()
        for option in ("changed", "up", "down", "unchanged", "all"):
            self.mode.addItem(t["inspector.compare_" + option], option)
        self.numeric = QCheckBox(t["inspector.numeric"])
        self.amount = QLineEdit()
        self.amount.setPlaceholderText(t["inspector.compare_amount"])
        self.amount.setClearButtonEnabled(True)
        for widget in (self.search, self.mode, self.numeric, self.amount):
            filters.addWidget(widget)
        layout.addLayout(filters)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            t["inspector.column_field"], t["inspector.column_type"],
            t["inspector.before"], t["inspector.after"], t["inspector.difference"]])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setWordWrap(False)
        set_row_height(self.table)
        resizable_columns(self.table)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.field_menu)
        layout.addWidget(self.table)
        bottom = QHBoxLayout()
        self.status = QLabel(t["inspector.compare_help"])
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        bottom.addWidget(self.status, 1)
        self.track = QPushButton(t["inspector.track_path"])
        set_button_icon(self.track, "link")
        self.track.setEnabled(False)
        self.track.clicked.connect(self.track_selected)
        bottom.addWidget(self.track)
        layout.addLayout(bottom)
        self.mode.currentIndexChanged.connect(self.filter_rows)
        self.search.textChanged.connect(self.filter_rows)
        self.amount.textChanged.connect(self.filter_rows)
        self.numeric.toggled.connect(self.filter_rows)
        self.depth.valueChanged.connect(self.reset)
        self.table.itemSelectionChanged.connect(self.selection_changed)

    def reset(self):
        self.baseline = self.current = None
        self.differences = []
        self.table.setRowCount(0)
        self.status.setText(self.translations["inspector.compare_help"])
        self.update_button.setEnabled(False)
        self.track.setEnabled(False)

    def read(self, baseline):
        if self.pending:
            return
        self.pending = True
        self._taking_baseline = baseline
        self.status.setText(self.translations["inspector.comparing"])
        for control in (self.capture, self.update_button, self.depth, self.track):
            control.setEnabled(False)
        self.inspector.request_comparison(self, self.depth.value())

    def _finished(self):
        self.pending = False
        self.depth.setEnabled(True)
        self.capture.setEnabled(True)
        self.update_button.setEnabled(self.baseline is not None)

    def show_error(self, message):
        self._finished()
        self.status.setText(self.translations["inspector.failed"].format(message=message))

    def show_contents(self, contents):
        if self._taking_baseline:
            self.baseline = contents
        elif any(contents.get(key) != self.baseline.get(key)
                 for key in ("name", "instanceName", "address")):
            self.reset()
            self.show_error(self.translations["inspector.compare_mismatch"])
            return
        self.current = contents
        self._finished()
        self.differences = compare(self.baseline, contents)
        self.table.clearSelection()
        self.table.setRowCount(len(self.differences))
        for row, diff in enumerate(self.differences):
            delta = diff.delta
            if diff.before is None or diff.after is None:
                label = self.translations["inspector.removed" if diff.after is None
                                          else "inspector.added"]
            else:
                label = f"{delta:+}" if delta is not None else ""
            for column, value in enumerate((
                    diff.field["name"], diff.field["type"],
                    diff.before["text"] if diff.before else "",
                    diff.after["text"] if diff.after else "", label)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 4 and delta:
                    item.setForeground(theme_qcolor("success" if delta > 0 else "danger"))
                self.table.setItem(row, column, item)
        self.filter_rows()

    def filter_rows(self):
        if self.current is None or self.pending:
            return
        words = self.search.text().lower().split()
        count = 0
        for row, diff in enumerate(self.differences):
            text = (diff.field["name"] + " " + diff.field["type"]).lower()
            show = all(word in text for word in words) and diff.matches(
                self.mode.currentData(), self.numeric.isChecked(), self.amount.text().strip())
            self.table.setRowHidden(row, not show)
            count += int(show)
        t = self.translations
        message = (t["inspector.captured_fields"].format(count=len(self.differences))
                   if self.current is self.baseline else
                   t["inspector.compared_fields"].format(count=count, total=len(self.differences)))
        if any(s.get("truncated") or s.get("unread") for s in (self.baseline, self.current)):
            message += " " + t["inspector.compare_partial"]
        self.status.setText(message)
        self.selection_changed()

    def selected_field(self):
        row = self.table.currentRow()
        if (not self.pending and 0 <= row < len(self.differences)
                and self.table.selectedItems() and not self.table.isRowHidden(row)):
            return self.differences[row].after
        return None

    def selection_changed(self):
        field = self.selected_field()
        self.track.setEnabled(bool(field and self.inspector.can_track_path(field)))

    def track_selected(self):
        field = self.selected_field()
        if field:
            self.inspector.track_path(field, self.current["fields"])

    def field_menu(self, position):
        """Only the current side of a comparison can supply an address."""
        row = self.table.rowAt(position.y())
        if row < 0:
            return
        self.table.selectRow(row)
        field = self.selected_field()
        menu = QMenu(self)
        t = self.translations
        if field:
            if self.inspector.can_track_path(field):
                menu.addAction(t["inspector.track_path"], self.track_selected)
            if field.get("address") and field.get("valueType"):
                menu.addAction(t["inspector.add_address"],
                               lambda: self.inspector.send_field(field, "add"))
                menu.addAction(t["address_table.watch"],
                               lambda: self.inspector.send_field(field, "watch"))
            menu.addAction(t["inspector.open_editor"],
                           lambda: self.inspector.send_field(field, "editor"))
        add_copy_actions(menu, self.table, position, t)
        menu.exec(self.table.viewport().mapToGlobal(position))
