"""Browse reflected types, with members read on demand from the running game."""

from collections import defaultdict

from PySide6.QtCore import Qt, QTimer, Signal  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from grembyte.engines.base import OBJECT_BROWSER
from grembyte.features.assemblies import missing_assemblies
from grembyte.features.catalog import TYPES, CatalogWorker, catalog_methods, csharp_name
from grembyte.ui.widgets.busy import BusyDots
from grembyte.ui.widgets.catalog import FILTER_DELAY_MS, word_occurs
from grembyte.ui.widgets.icons import set_button_icon
from grembyte.ui.widgets.labels import DocsHint, SelectableText
from grembyte.ui.widgets.table import RowsModel, rows_table
from grembyte.ui.workers import connect_while_alive, keep_until_finished


class TypeExplorerDialog(QDialog):
    """The live type index and one type's details. Ids are local to this process."""

    # pylint: disable=too-many-instance-attributes,attribute-defined-outside-init
    objects_requested = Signal(str)
    method_requested = Signal(object)

    def __init__(self, translations, pid, engine, panel, assembly_selection=None, parent=None):
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        super().__init__(parent)
        self.translations = translations
        self.pid = pid
        self.engine = engine
        self.panel = panel
        self.selection = assembly_selection
        self._catalog = self._worker = self._pending = None
        self._relays = []
        self._catalog_relays = []
        self._entries = {}
        self._derived = defaultdict(list)
        self._warnings = []
        self.current = None
        self._has_details = False
        self.setWindowTitle(translations["types.title"].format(engine=engine.display_name))
        self.resize(1180, 680)
        self._build_ui()
        if self.selection is not None:
            self.selection.changed.connect(self.reload)
        self.finished.connect(self._stop)
        self.reload()

    def _table(self, columns, widths):
        model = RowsModel([self.translations[key] for key in columns], self,
                          match=lambda text, word: word_occurs(word, text))
        return rows_table(model, 0, self.translations, widths=widths)

    def _button(self, key, icon, slot):
        button = QPushButton(self.translations[key], self)
        button.setAutoDefault(False)
        set_button_icon(button, icon)
        button.clicked.connect(slot)
        return button

    def _build_ui(self):
        # pylint: disable=too-many-statements
        t = self.translations
        layout = QVBoxLayout(self)
        layout.addWidget(DocsHint(t, t["types.hint"], "engines/#data-type-explorer", self))
        bar = QHBoxLayout()
        self.search = QLineEdit(self)
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(t["types.search"])
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(FILTER_DELAY_MS)
        self._filter_timer.timeout.connect(self._filter)
        self.search.textChanged.connect(lambda: self._filter_timer.start())
        bar.addWidget(self.search, 1)
        self.framework = QCheckBox(t["catalog.framework"].replace("&", "&&"), self)
        self.framework.toggled.connect(self.reload)
        bar.addWidget(self.framework)
        self.reload_button = self._button("catalog.reload", "refresh", self.reload)
        bar.addWidget(self.reload_button)
        layout.addLayout(bar)

        split = QSplitter(self)
        split.setChildrenCollapsible(False)
        package = "objects.column_package" if self.engine.id == "unreal" else "catalog.column_assembly"
        self.types = self._table(
            ["catalog.column_type", "assemblies.column_kind", package], [190, 75, 135])
        self.types.selectionModel().currentRowChanged.connect(self._selected)
        split.addWidget(self.types)
        panel = QWidget()
        right = QVBoxLayout(panel)
        right.setContentsMargins(0, 0, 0, 0)
        self.header = SelectableText(parent=panel)
        right.addWidget(self.header)
        self.member_filter = QLineEdit(panel)
        self.member_filter.setClearButtonEnabled(True)
        self.member_filter.setPlaceholderText(t["types.member_filter"])
        right.addWidget(self.member_filter)

        self.tabs = QTabWidget(panel)
        self.fields = self._table(
            ["catalog.column_field", "catalog.column_type", "catalog.column_offset",
             "types.declared", "types.flags", "inspector.column_value", "value_dialog.address"],
            [130, 116, 72, 152, 86, 66, 122])
        self.fields.horizontalHeader().setMinimumSectionSize(64)
        self.methods = self._table(
            ["catalog.column_method", "catalog.column_return", "catalog.column_static"],
            [320, 150, 70])
        self.hierarchy = self._table(
            ["catalog.column_type", "types.relationship", package], [220, 160, 170])
        self.constants = self._table(["types.constant", "inspector.column_value"], [260, 160])
        self._tables = (self.fields, self.methods, self.hierarchy, self.constants)
        for table, key in zip(self._tables, ("catalog.kind_fields", "catalog.kind_methods",
                                              "types.hierarchy", "types.values")):
            self.tabs.addTab(table, t[key])
            self.member_filter.textChanged.connect(table.model().set_filter)
        self.fields.doubleClicked.connect(self._follow_field)
        self.hierarchy.doubleClicked.connect(self._follow_type)
        self.methods.doubleClicked.connect(self._open_method)
        self.methods.selectionModel().currentRowChanged.connect(self._buttons)
        self.methods.model().modelReset.connect(self._buttons)
        self.tabs.currentChanged.connect(self._buttons)
        right.addWidget(self.tabs, 1)
        actions = QHBoxLayout()
        self.refresh_button = self._button("inspector.refresh", "refresh", self._read_details)
        actions.addWidget(self.refresh_button)
        actions.addStretch()
        self.catalog_button = self._button("types.catalog", "functions", self._open_method)
        actions.addWidget(self.catalog_button)
        self.objects_button = self._button("catalog.objects", "account_tree", self._open_objects)
        self.objects_button.setVisible(self.engine.supports(OBJECT_BROWSER))
        actions.addWidget(self.objects_button)
        right.addLayout(actions)
        split.addWidget(panel)
        split.setSizes([400, 760])
        layout.addWidget(split, 1)
        bottom = QHBoxLayout()
        self.busy = BusyDots(self)
        bottom.addWidget(self.busy)
        self.status = QLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        layout.addLayout(bottom)

    def _stop(self):
        if self._catalog is not None:
            self._catalog.requestInterruption()
            self._catalog = None
        self._disconnect_catalog()
        self._pending = None
        self._filter_timer.stop()

    def _disconnect_catalog(self):
        for relay in self._catalog_relays:
            relay.deleteLater()
        self._catalog_relays.clear()

    def reload(self):
        """Read only the selected assemblies, or the game's own by default."""
        self._stop()
        self._entries.clear()
        self._derived.clear()
        self._warnings.clear()
        self.types.model().set_rows([])
        self._clear_details()
        selection = self.selection.selection if self.selection is not None else ()
        self.framework.setEnabled(not selection)
        self.framework.setToolTip(self.translations[
            "catalog.framework_selection_tooltip" if selection else "catalog.framework_tooltip"])
        self.busy.set_busy(True)
        self.status.setText(self.translations["catalog.starting"].format(
            engine=self.engine.display_name))
        worker = CatalogWorker(self.pid, engine=self.engine, selection=selection,
                               kind=TYPES, framework=self.framework.isChecked())
        self._catalog = worker
        for signal, slot in (
                (worker.assemblies_found, self._assemblies),
                (worker.assembly_loaded, self._loaded),
                (worker.assembly_failed, self._failed),
                (worker.catalog_failed, self._warnings.append),
                (worker.finished, self._finished)):
            self._catalog_relays.append(connect_while_alive(
                signal, self, lambda *args, slot=slot: worker is self._catalog and slot(*args)))
        keep_until_finished(worker)
        worker.start()

    def _assemblies(self, found):
        missing = missing_assemblies([a["name"] for a in found], self._catalog.selection)
        if missing:
            self._warnings.append(self.translations["catalog.assemblies_missing"].format(
                assemblies=", ".join(missing)))

    def _loaded(self, assembly, entries):
        self._entries.update((entry["id"], entry) for entry in entries)
        self.status.setText(self.translations["types.loading"].format(
            assembly=assembly, count=len(self._entries)))

    def _failed(self, assembly, message):
        self._warnings.append(f"{assembly} – {message}")

    def _finished(self):
        self._catalog = None
        self._disconnect_catalog()
        self.busy.set_busy(False)
        rows = []
        for entry in sorted(self._entries.values(), key=lambda item: item["name"].lower()):
            if entry["parent"]:
                self._derived[entry["parent"]].append(entry)
            rows.append((entry["id"], [
                self._name(entry["name"]), self.translations["types." + entry["kind"]],
                entry["assembly"]]))
        self.types.model().set_rows(rows)
        self._filter()

    def _name(self, name):
        return csharp_name(name, self.engine.id)

    def _filter(self):
        self._filter_timer.stop()
        model = self.types.model()
        selected = self.current
        model.set_filter(self.search.text())
        row = model.row_of(selected["id"]) if selected else None
        if row is not None:
            self.types.selectRow(row)
        else:
            self._clear_details()
        if self._catalog is None:
            summary = self.translations["types.summary"].format(
                shown=model.rowCount(), total=len(self._entries))
            self.status.setText("  ·  ".join([summary, *self._warnings[:3]]))
            self.status.setToolTip("\n".join(self._warnings))

    def _clear_details(self):
        self.current = self._pending = None
        self._has_details = False
        self.busy.set_busy(self._catalog is not None)
        self.header.setText(self.translations["types.choose"])
        if self.tabs.currentWidget() is self.constants:
            self.tabs.setCurrentWidget(self.fields)
        for table in self._tables:
            table.model().set_rows([])
        self.tabs.setTabVisible(self.tabs.indexOf(self.constants), False)
        self._buttons()

    def _selected(self, index):
        if not index.isValid():
            self._clear_details()
            return
        entry = self._entries[self.types.model().key(index.row())]
        if self.current is entry:
            return
        self._clear_details()
        self.member_filter.clear()
        self.current = entry
        self._read_details()

    def _read_details(self):
        if self.current is None:
            return
        worker = self.panel.worker()
        if worker is None:
            self._clear_details()
            self.header.setText(self.translations["objects.detached"])
            return
        if worker is not self._worker:
            self._worker = worker
            for relay in self._relays:
                relay.deleteLater()
            self._relays = [
                connect_while_alive(worker.type_read, self, self._show_details),
                connect_while_alive(worker.type_failed, self, self._details_failed),
                connect_while_alive(worker.worker_failed, self, self._worker_failed)]
        self.header.setText(self._name(self.current["name"]))
        self._pending = worker.type_details(self.current)
        self.busy.set_busy(True)
        self._buttons()

    def _worker_failed(self, message):
        if self._pending is not None:
            self._details_failed(self._pending, message)

    def _details_failed(self, request, message):
        if request == self._pending:
            self._pending = None
            self._has_details = False
            self.busy.set_busy(False)
            for table in self._tables:
                table.model().set_rows([])
            self.header.setText(message)
            self._buttons()

    def _show_details(self, request, details):
        if request != self._pending:
            return
        if details is None:
            self._details_failed(request, self.translations["types.unloaded"])
            return
        self._pending = None
        self._has_details = True
        self.busy.set_busy(False)
        entry = self.current
        t = self.translations
        heading = [self._name(entry["name"]), entry.get("path", entry["assembly"])]
        if details.get("flags"):
            heading.append(t["types.flags_enum"])
        if details.get("base"):
            heading.append(self._name(details["base"]))
        static = details["statics"].get(entry["id"])
        if static:
            heading.append(t["types.static_data"].format(address=static))
        fields = details["fields"]
        self.fields.model().set_rows([(field, self._field_cells(field)) for field in fields])
        has_values = any(field["storage"] == "data" for field in fields)
        self.fields.setColumnHidden(5, not has_values)
        self.fields.setColumnHidden(6, not has_values)
        methods = catalog_methods(entry["assembly"], [(entry["name"], details["methods"])],
                                  self.engine.id)
        self.methods.model().set_rows([(method, [
            self._name(method.display_signature.partition(":")[2] or method.name),
            self._name(method.return_type), "✓" if method.static else ""]) for method in methods])
        parents = [(item["id"], [self._name(item["name"]), t["types.base"],
                    self._entries.get(item["id"], {}).get("assembly", "")])
                   for item in details["parents"]]
        children = [(item["id"], [self._name(item["name"]), t["types.derived"], item["assembly"]])
                    for item in self._derived.get(entry["id"], ())]
        self.hierarchy.model().set_rows(parents + children)
        enum = entry["kind"] == "enum"
        self.tabs.setTabVisible(self.tabs.indexOf(self.constants), enum)
        if enum:
            values = details.get("values") or {}
            rows = [(name, [name, value]) for value, name in values.items()]
            if not rows:
                rows = [(f["name"], [f["name"], ""]) for f in fields if f["storage"] == "const"]
                heading.append(t["types.no_values"])
            self.constants.model().set_rows(rows)
            self.tabs.setCurrentWidget(self.constants)
        self.header.setText("  ·  ".join(heading))
        self._buttons()

    def _field_cells(self, field):
        storage = field["storage"]
        flags = list(field.get("flags", []))
        if storage:
            key = {"const": "catalog.static_const", "thread": "catalog.static_thread",
                   "data": "catalog.static"}[storage]
            flags.append(self.translations[key])
        declared = self._name(field["declared"])
        if field["owner"] != self.current["id"]:
            declared = self.translations["types.inherited"].format(name=declared)
        return [field["name"], self._name(field["type"]),
                f"0x{field['offset']:x}" if storage in ("", "data") else "",
                declared, ", ".join(flags), field.get("value", ""), field.get("address", "")]

    def _jump(self, key):
        if key not in self._entries:
            self.status.setText(self.translations["types.outside"])
            return
        self.search.clear()
        self._filter()
        self.types.selectRow(self.types.model().row_of(key))

    def _follow_type(self, index):
        self._jump(self.hierarchy.model().key(index.row()))

    def _follow_field(self, index):
        field = self.fields.model().key(index.row())
        if index.column() == 3:
            self._jump(field["owner"])
            return
        if field.get("target"):
            self._jump(field["target"])
            return
        name = field["type"].rstrip("*&")
        names = [name]
        if self.engine.id == "unreal" and name.startswith(("F", "U", "A")):
            names.append(name[1:])
        for candidate in names:
            matches = [key for key, entry in self._entries.items() if entry["name"] == candidate]
            if len(matches) == 1:
                self._jump(matches[0])
                return
            if matches:
                break
        self.status.setText(self.translations["types.outside"])

    def _buttons(self):
        ready = self.current is not None and self._pending is None
        self.refresh_button.setEnabled(ready)
        self.objects_button.setEnabled(ready and self._has_details and self.current["kind"] == "class")
        self.catalog_button.setVisible(self.tabs.currentWidget() is self.methods)
        self.catalog_button.setEnabled(ready and self.tabs.currentWidget() is self.methods
                                       and self.methods.currentIndex().isValid())

    def _open_objects(self):
        if self.objects_button.isEnabled() and self.engine.supports(OBJECT_BROWSER):
            self.objects_requested.emit(self.current["name"])

    def _open_method(self):
        if self.catalog_button.isEnabled():
            self.method_requested.emit(self.methods.model().key(self.methods.currentIndex().row()))
