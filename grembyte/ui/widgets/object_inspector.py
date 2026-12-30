"""Object inspector for Unity and Unreal games."""

import json
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import QGuiApplication  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from grembyte import __version__
from grembyte.core import messages
from grembyte.core import settings as app_settings
from grembyte.core.programs import program_of
from grembyte.features import object_export
from grembyte.features.object_comparison import join_path, path_options
from grembyte.ui import window_state
from grembyte.ui.export_folder import remember, suggested_path
from grembyte.ui.localization import language_code
from grembyte.ui.widgets.code_explorer import BoundedComboBox
from grembyte.ui.widgets.dialog_buttons import dialog_button_row
from grembyte.ui.widgets.docking import TAB_TITLE, PinButton
from grembyte.ui.widgets.field_value import FieldValueDialog, write_field
from grembyte.ui.widgets.icons import set_button_icon, theme_color, theme_qcolor
from grembyte.ui.widgets.labels import SelectableText
from grembyte.ui.widgets.object_comparison import ObjectComparisonDialog
from grembyte.ui.widgets.table import add_copy_actions, copy_menu, resizable_columns, set_row_height


LIVE_INTERVAL_MS = 500

_FIELD, _TYPE, _VALUE, _OFFSET, _OPEN = range(5)
_P_NAME, _P_TYPE, _P_VALUE, _P_LINK, _P_SET = range(5)
_M_NAME, _M_PARAMS, _M_RETURNS, _M_OWNER, _M_LINK = range(5)
# Data role of the offset cell: the field's {address, valueType, edit} (see monitor.js)
_LOCATION_ROLE = Qt.ItemDataRole.UserRole + 1
# What a static field shows when it has no value to read, by its storage
_STATIC_KINDS = {"const": "inspector.static_const", "thread": "inspector.static_thread"}
# Theme colour (see icons.theme_color) of a value that could not be read
_ERROR = "danger"
# Unreal's containers, whose entries the inspector shows as fields
_CONTAINERS = ("TArray<", "TMap<", "TSet<")
# Largest height Qt allows a widget (QWIDGETSIZE_MAX)
_NO_LIMIT = 16777215


def link_label(text, on_click):
    """A table cell widget with one link."""
    # Qt's default link blue is unreadable on dark themes: the theme's accent.
    label = QLabel(f'<a href="#" style="color: {theme_color("accent")}; '
                   f'text-decoration: none;">{text}</a>')
    label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    label.setContentsMargins(8, 0, 8, 0)
    label.setCursor(Qt.CursorShape.PointingHandCursor)
    label.setObjectName("cell_widget")  # the row's selection shows through (styles.py)
    label.linkActivated.connect(lambda _link: on_click())
    return label


def link_width(widget, texts):
    """Column width that fits a link with any of ``texts`` in ``widget``."""
    widths = []
    for text in texts:
        label = link_label(text, lambda: None)
        label.hide()
        label.setParent(widget)  # styled like the table's cells
        label.ensurePolished()
        # The cells' font may be wider (e.g. monospace) than the label's.
        widths.append(max(label.sizeHint().width(),
                          widget.fontMetrics().horizontalAdvance(text) + 16))
        label.setParent(None)
        label.deleteLater()
    return max(widths) + 48


class InspectorSection(QWidget):
    """A part of the inspector: a header (title, its own controls) above a body.

    With a ``key`` the section folds away to its header through the button
    at the header's right; whether it is open is kept between runs (under
    ``inspector/<key>_open``, ``default`` the first time).
    """

    toggled = Signal(bool)

    def __init__(self, translations, title, tooltip, body, controls=(), key=None, default=True):
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        super().__init__()
        self.translations = translations
        self.body = body
        self.key = key
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.header = QWidget()
        header = QHBoxLayout(self.header)
        header.setContentsMargins(0, 0, 0, 0)
        label = QLabel(title)
        label.setToolTip(tooltip)
        header.addWidget(label)
        header.addStretch()
        self.controls = list(controls)
        for control in self.controls:
            header.addWidget(control)
        self.fold_button = None
        if key is not None:
            self.fold_button = QToolButton()
            self.fold_button.setAutoRaise(True)
            self.fold_button.clicked.connect(lambda: self.set_open(not self.is_open))
            header.addWidget(self.fold_button)
        layout.addWidget(self.header)
        layout.addWidget(body, 1)
        self.is_open = True
        if key is not None:
            self.set_open(window_state.settings().value(
                f"inspector/{key}_open", default, type=bool), remember=False)

    def set_open(self, is_open, remember=True):
        """Show the body, or fold the section away to its header."""
        self.is_open = is_open
        self.body.setVisible(is_open)
        for control in self.controls:
            control.setVisible(is_open)
        # Folded, the splitter must not give it more than the header.
        self.setMaximumHeight(_NO_LIMIT if is_open else self.header.sizeHint().height())
        if self.fold_button is not None:
            set_button_icon(self.fold_button, "expand_less" if is_open else "expand_more")
            self.fold_button.setToolTip(self.translations[
                "inspector.fold" if is_open else "inspector.unfold"])
        if remember and self.key is not None:
            window_state.settings().setValue(f"inspector/{self.key}_open", is_open)
        self.toggled.emit(is_open)


def short_type_name(name):
    """A type's name without namespace or outer classes, its type arguments kept:
    ``Game.Combat+Health`` → ``Health``, ``System.Collections.Generic.List<Game.Item>``
    → ``List<Game.Item>``."""
    head, bracket, rest = name.partition("<")
    for separator in (".", "+", "/", "::"):
        head = head.rsplit(separator, 1)[-1]
    return head + bracket + rest


class ObjectInspectorDialog(QDialog):
    """Show the fields of an object, array or struct.

    Either ``contents`` recorded at a call (``captured`` names the time) or
    the current fields of ``target``, read through ``request(target, dialog)``
    whose answer comes back through ``show_contents`` or ``show_error``. A
    field holding an object gets a link; ``open_object(target, dialog, name)``
    shows that object in a dialog of its own. ``name`` (the variable, field or
    property the object came from) and ``depth`` (1 for an object of a call,
    one more for each object opened from it) go into the window title.
    ``instance_name`` is the object's own name where the caller knows it
    (the object browser), for when the agent gives none.

    Below the fields, the object's properties (getters) can be evaluated on
    the game's main thread through ``evaluate(target, names, dialog)``; the
    values come back through ``show_properties``. A property with a setter
    can be set, and below the getters the object's methods are listed
    (``list_methods(target, dialog)``, answered through ``show_methods``) to
    call: ``call_method(target, entry, dialog, object_text)`` offers either
    in a method call dialog, whose ``call_done`` comes to ``on_call_done``.
    Getters and methods fold away.

    A field holding a number can be put on the address list, to watch,
    change or freeze its value there. In a live inspector numbers, bools and
    enums can be changed (double click or context menu): Grembyte writes
    them into the game's memory (see grembyte.ui.widgets.field_value). A string (field or property) gets a
    link that shows it whole: ``show_text(value, name, time)``.
    """

    # pylint: disable=too-many-instance-attributes,too-many-arguments,too-many-public-methods
    # pylint: disable=attribute-defined-outside-init  # the _build_* helpers of _build_ui

    # {"address": int, "value_type": str, "label": str} to add to the address list
    address_requested = Signal(object)

    def __init__(self, translations, open_object, target=None, request=None,
                 contents=None, captured=None, evaluate=None, name="", depth=1, parent=None,
                 show_text=None, list_methods=None, call_method=None, instance_name=None,
                 pid=None, show_references=None, field_root=None):
        # pylint: disable=too-many-positional-arguments
        super().__init__(parent)
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.translations = translations
        self.target = target
        self.pid = pid
        self._parent_path = field_root
        self._field_root = field_root
        self._comparison = None
        self._open_object = open_object
        self._request = request
        self._evaluate = evaluate
        self._show_text = show_text
        self._list_methods = list_methods
        self._call_method = call_method
        self._show_references = show_references
        self._captured = captured
        self.name = name
        self.instance_name = instance_name
        self.depth = depth
        self._pending = False
        # The last contents shown, for the export
        self._contents = None
        # The file an export writes once the getters are evaluated
        self._export_path = None
        self._export_note = False
        self._evaluations_pending = 0
        # property name -> value, once evaluated
        self._property_values = {}
        # the object's instance methods once listed; None: not asked yet
        self._methods = None
        self._methods_pending = False
        # Why listing the methods failed, for the export
        self._methods_error = None
        # the property whose setter was called last, to show its new value
        self._setting = None
        self._type_name = "?"
        self._shown_name = None
        self._set_window_title("?")
        self.resize(860, 760)
        self._build_ui(live=contents is None)
        self._timer = QTimer(self)
        self._timer.setInterval(LIVE_INTERVAL_MS)
        self._timer.timeout.connect(self.refresh)
        if contents is not None:
            self.show_contents(contents)
        else:
            self.title_label.setText(target["address"])
            self.refresh()
        self._load_methods()

    def _build_ui(self, live):
        layout = QVBoxLayout(self)
        # The title on a line of its own: beside the buttons a docked, narrow
        # inspector left it a few characters per line
        self.title_label = SelectableText()
        layout.addWidget(self.title_label)
        bar = QHBoxLayout()
        bar.addStretch(1)
        self.live_check = QCheckBox(self.translations["inspector.live"])
        self.live_check.setToolTip(self.translations["inspector.live_tooltip"])
        self.live_check.toggled.connect(self._toggle_live)
        self.refresh_button = QPushButton(self.translations["inspector.refresh"])
        set_button_icon(self.refresh_button, "refresh")
        self.refresh_button.clicked.connect(self.refresh)
        self.compare_button = QPushButton(self.translations["inspector.compare"], self)
        set_button_icon(self.compare_button, "grid_on")
        self.compare_button.clicked.connect(self.open_comparison)
        self.compare_button.setEnabled(False)
        self.compare_button.setVisible(live)
        bar.addWidget(self.compare_button)
        self.references_button = QPushButton(self.translations["inspector.references"])
        set_button_icon(self.references_button, "account_tree")
        self.references_button.setToolTip(self.translations["inspector.references_tooltip"])
        self.references_button.setEnabled(False)
        self.references_button.clicked.connect(self.show_references)
        # Only for a live object, in a game whose engine can name the holders
        self.references_button.setVisible(live and self._show_references is not None)
        bar.addWidget(self.references_button)
        # Short, for narrow windows; the tooltip says it is HTML
        self.export_button = QPushButton(self.translations["inspector.save"])
        set_button_icon(self.export_button, "save")
        self.export_button.setToolTip(self.translations["inspector.export_tooltip"])
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_html)
        bar.addWidget(self.export_button)
        if live:
            bar.addWidget(self.live_check)
            bar.addWidget(self.refresh_button)
        else:
            self.live_check.hide()
            self.refresh_button.hide()
        self.pin_button = PinButton(self.translations)
        bar.addWidget(self.pin_button)
        layout.addLayout(bar)

        self.fields_section = InspectorSection(
            self.translations, self.translations["inspector.fields"],
            self.translations["inspector.fields_tooltip"], self._build_fields_table(),
            controls=[self.field_filter])
        self.properties_section = InspectorSection(
            self.translations, self.translations["inspector.properties"],
            self.translations["inspector.properties_tooltip"], self._build_properties_table(),
            controls=[self.property_filter, self.evaluate_button], key="getters")
        self.methods_section = InspectorSection(
            self.translations, self.translations["inspector.methods"],
            self.translations["inspector.methods_tooltip"], self._build_methods_table(),
            controls=[self.method_filter, self.base_classes_check], key="methods",
            default=False)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.sections = (self.fields_section, self.properties_section, self.methods_section)
        for section in self.sections:
            self.splitter.addWidget(section)
            section.toggled.connect(self._on_section_toggled)
        self._share_space()
        layout.addWidget(self.splitter, 1)

        self.status_label = QLabel(self.translations[
            "inspector.hint" if live else "inspector.hint_captured"])
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

    def _build_fields_table(self):
        self.field_filter = QLineEdit()
        self.field_filter.setPlaceholderText(self.translations["inspector.field_filter"])
        self.field_filter.setClearButtonEnabled(True)
        self.field_filter.setMinimumWidth(260)
        self.field_filter.textChanged.connect(lambda _text: self._filter_fields())
        self.table = QTableWidget(0, 5)
        # One line per field: long values are shortened, not broken at a space.
        self.table.setWordWrap(False)
        self.table.setHorizontalHeaderLabels([
            self.translations["inspector.column_field"],
            self.translations["inspector.column_type"],
            self.translations["inspector.column_value"],
            self.translations["inspector.column_offset"],
            "",
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        set_row_height(self.table)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(_FIELD, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_TYPE, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(_VALUE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(_OFFSET, QHeaderView.ResizeMode.ResizeToContents)
        # Cell widgets do not count for ResizeToContents; keep a measured start width,
        # but let the user adjust it like the other columns.
        header.setSectionResizeMode(_OPEN, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(_OPEN, link_width(self.table, [
            self.translations["inspector.open"], self.translations["inspector.text"]]))
        header.resizeSection(_TYPE, 200)
        resizable_columns(self.table)
        self.table.cellDoubleClicked.connect(lambda row, _column: self._on_double_click(row))
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_field_menu)
        return self.table

    def _build_properties_table(self):
        self.property_filter = QLineEdit()
        self.property_filter.setPlaceholderText(self.translations["inspector.getter_filter"])
        self.property_filter.setClearButtonEnabled(True)
        self.property_filter.textChanged.connect(lambda _text: self._filter_properties())
        self.evaluate_button = QPushButton(self.translations["inspector.evaluate_all"])
        set_button_icon(self.evaluate_button, "calculate")
        self.evaluate_button.setToolTip(self.translations["inspector.properties_tooltip"])
        self.evaluate_button.clicked.connect(lambda: self.evaluate_properties(None))
        self.evaluate_button.setEnabled(False)
        self.properties_table = QTableWidget(0, 5)
        self.properties_table.setWordWrap(False)
        self.properties_table.setHorizontalHeaderLabels([
            self.translations["inspector.column_property"],
            self.translations["inspector.column_type"],
            self.translations["inspector.column_value"],
            "",
            "",
        ])
        self.properties_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.properties_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.properties_table.verticalHeader().setVisible(False)
        set_row_height(self.properties_table)
        properties_header = self.properties_table.horizontalHeader()
        properties_header.setSectionResizeMode(_P_NAME, QHeaderView.ResizeMode.ResizeToContents)
        properties_header.setSectionResizeMode(_P_TYPE, QHeaderView.ResizeMode.Interactive)
        properties_header.setSectionResizeMode(_P_VALUE, QHeaderView.ResizeMode.Stretch)
        properties_header.setSectionResizeMode(_P_LINK, QHeaderView.ResizeMode.Interactive)
        properties_header.setSectionResizeMode(_P_SET, QHeaderView.ResizeMode.Interactive)
        properties_header.resizeSection(_P_TYPE, 200)
        properties_header.resizeSection(_P_LINK, link_width(self.properties_table, [
            self.translations["inspector.open"], self.translations["inspector.evaluate"],
            self.translations["inspector.text"]]))
        properties_header.resizeSection(_P_SET, link_width(
            self.properties_table, [self.translations["inspector.set"]]))
        resizable_columns(self.properties_table)
        copy_menu(self.properties_table, self.translations)
        return self.properties_table

    def _build_methods_table(self):
        self.method_filter = QLineEdit()
        self.method_filter.setPlaceholderText(self.translations["inspector.method_filter"])
        self.method_filter.setClearButtonEnabled(True)
        self.method_filter.textChanged.connect(lambda _text: self._filter_methods())
        self.base_classes_check = QCheckBox(self.translations["inspector.base_classes"])
        self.base_classes_check.setToolTip(self.translations["inspector.base_classes_tooltip"])
        self.base_classes_check.toggled.connect(lambda _checked: self._filter_methods())
        self.methods_table = QTableWidget(0, 5)
        self.methods_table.setWordWrap(False)
        self.methods_table.setHorizontalHeaderLabels([
            self.translations["inspector.column_method"],
            self.translations["inspector.column_params"],
            self.translations["inspector.column_returns"],
            self.translations["inspector.column_owner"],
            "",
        ])
        self.methods_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.methods_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.methods_table.verticalHeader().setVisible(False)
        set_row_height(self.methods_table)
        header = self.methods_table.horizontalHeader()
        header.setSectionResizeMode(_M_NAME, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(_M_PARAMS, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(_M_RETURNS, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(_M_OWNER, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(_M_LINK, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(_M_NAME, 200)
        header.resizeSection(_M_RETURNS, 140)
        header.resizeSection(_M_OWNER, 160)
        header.resizeSection(_M_LINK, link_width(
            self.methods_table, [self.translations["inspector.call"]]))
        resizable_columns(self.methods_table)
        copy_menu(self.methods_table, self.translations)
        self.methods_table.cellDoubleClicked.connect(lambda row, _column: self._call_row(row))
        return self.methods_table

    # --- Sections ----------------------------------------------------------------
    def _on_section_toggled(self, is_open):
        self._share_space()
        if is_open:
            self._load_methods()

    def _share_space(self):
        """Give the open sections equal parts of the height; folded ones keep their header."""
        heights = [section.header.sizeHint().height() for section in self.sections]
        total = max(sum(self.splitter.sizes()), self.height())
        folded = sum(height for section, height in zip(self.sections, heights)
                     if not section.is_open)
        opened = [section for section in self.sections if section.is_open]
        share = max(0, total - folded) // max(1, len(opened))
        self.splitter.setSizes([share if section.is_open else height
                                for section, height in zip(self.sections, heights)])

    # --- Reading -----------------------------------------------------------------
    @property
    def live(self):
        return self._captured is None

    def refresh(self):
        if self.live and not self._pending:
            self._pending = True
            self._request(self.read_target(), self)

    @property
    def type_name(self):
        return self._type_name

    def read_target(self):
        """Re-read children reached through a field from the same live root."""
        if self._parent_path:
            return {**self.target, "fromRoot": self._parent_path}
        return self.target

    def open_comparison(self):
        if self._comparison is None:
            self._comparison = ObjectComparisonDialog(self)
        self._comparison.show()
        self._comparison.raise_()
        self._comparison.activateWindow()

    def request_comparison(self, dialog, depth):
        self._request({**self.read_target(), "compareDepth": depth}, dialog)

    def _set_window_title(self, type_name):
        # e.g. "Objekt-Inspektor - attacker (UnityEngine.GameObject) (1)"
        self.setWindowTitle(self.translations["inspector.window_title"].format(
            name=self.name or "?", type=type_name, depth=self.depth))
        # Docked, the tab shows a short title (see DockHost): the object's own
        # name, else its class without namespace (``Health``)
        if self._shown_name:
            short = self._shown_name
        elif type_name != "?":
            short = short_type_name(type_name)
        else:
            short = self.name or "?"
        self.setProperty(TAB_TITLE, short)

    def _toggle_live(self, live):
        if live:
            self._timer.start()
        else:
            self._timer.stop()

    def _on_double_click(self, row):
        if self.field_edit(row) is not None:
            self.edit_field(row)
        else:
            self.open_row(row)

    def open_row(self, row):
        """Open the object in field ``row`` in a dialog of its own."""
        item = self.table.item(row, _FIELD)
        target = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if target:
            self._open_object(target, self, item.text())

    # --- Changing a field --------------------------------------------------------
    def field_edit(self, row):
        """How the field in ``row`` can be changed (``edit``, see monitor.js), or
        None: not a number, bool or enum, or not a live object of a running game."""
        if not self.live or self.pid is None or row < 0:
            return None
        item = self.table.item(row, _OFFSET)
        location = item.data(_LOCATION_ROLE) if item is not None else None
        return (location or {}).get("edit") or None

    def edit_field(self, row):
        """Ask for a new value of the field in ``row`` and write it into the game."""
        edit = self.field_edit(row)
        if edit is None:
            return
        name = self.table.item(row, _FIELD).text()
        dialog = FieldValueDialog(self.translations, name, self.table.item(row, _TYPE).text(),
                                  self.table.item(row, _VALUE).text(), edit, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        value = dialog.value()
        try:
            write_field(self.pid, edit, value)
        except (OSError, ValueError) as error:
            self.status_label.setText(self.translations["inspector.write_failed"].format(
                field=name, message=messages.describe(error)))
            return
        self.status_label.setText(self.translations["inspector.value_written"].format(
            field=name, value=str(value).lower() if isinstance(value, bool) else value))
        self.refresh()

    # --- Address list ------------------------------------------------------------
    def child_path(self, target, name):
        """Carry the root through fields only, never through an evaluated getter."""
        if (not self._field_root or self._type_name.startswith(("TMap<", "TSet<"))
                or (not name.startswith("[") and any(c in name for c in ".[]|="))):
            return None
        fields = self._contents["fields"]
        if not any(f["name"] == name and not f.get("static")
                   and f["value"].get("target") == target for f in fields):
            return None
        return {**self._field_root, "field": join_path(self._field_root["field"], name)}

    def can_track_path(self, field):
        """Only live numeric storage under a searchable object is a path target."""
        return (self._field_root is not None and field.get("trackable", True)
                and not field.get("static")
                and field.get("address") and field.get("valueType")
                and not self._type_name.startswith(("TMap<", "TSet<")))

    def send_field(self, field, action):
        """Pass the selected snapshot field to the main window."""
        root = self._field_root or {"className": self._type_name, "field": ""}
        path = join_path(root["field"], field["name"])
        self.address_requested.emit({
            "action": action, "address": int(field.get("address") or "0", 16),
            "label": root["className"] + "." + path, "value_type": field.get("valueType")})

    def track_path(self, field, fields):
        if not self.can_track_path(field):
            return
        root = self._field_root
        prefix = root["field"]
        path = join_path(prefix, field["name"])
        siblings = [{"name": join_path(prefix, f["name"]), "static": f.get("static"),
                     "text": f.get("text", f.get("value", {}).get("text", ""))}
                    for f in fields]
        t = self.translations
        dialog = QDialog(self)
        dialog.setWindowTitle(t["inspector.track_path"])
        layout = QVBoxLayout(dialog)
        label = QLabel(t["inspector.path_help"].format(name=root["className"]))
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        choice = BoundedComboBox(dialog)
        choice.setMinimumWidth(440)
        choice.setEditable(True)
        choice.addItems(path_options(path, siblings))
        layout.addWidget(choice)
        match_name = QCheckBox(t["inspector.path_name"].format(name=root["name"]), dialog)
        match_name.setToolTip(t["inspector.path_name_hint"])
        match_name.setChecked(bool(root["name"]))
        match_name.setVisible(bool(root["name"]))
        layout.addWidget(match_name)
        layout.addLayout(dialog_button_row(t, "button.add", dialog.accept, dialog.reject))
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            path = choice.currentText().strip()
            name = root["name"] if match_name.isChecked() else ""
        finally:
            dialog.deleteLater()
        if not path or "|" in path:
            self.status_label.setText(t["inspector.invalid_path"])
            return
        self.address_requested.emit({
            "address": int(field["address"], 16), "value_type": field["valueType"],
            "label": root["className"] + "." + path,
            "path": {**root, "field": path, "name": name}})

    def _field_location(self, row):
        """``(address, value type or None)`` of the field in ``row``; address None if unknown."""
        item = self.table.item(row, _OFFSET) if row >= 0 else None
        location = item.data(_LOCATION_ROLE) if item is not None else None
        if not location or not location.get("address"):
            return None, None
        return int(location["address"], 16), location.get("valueType")

    def address_entry(self, row):
        """What ``address_requested`` sends for the field in ``row``, or None if no number."""
        address, value_type = self._field_location(row)
        if address is None or value_type is None:
            return None
        # e.g. "CharacterStats.BaseMight"
        owner = self._type_name.rsplit(".", 1)[-1]
        field = self.table.item(row, _FIELD).text()
        if self._type_name.startswith(_CONTAINERS) and self.name:
            # an entry of a TArray, TMap or TSet: "Inventory[3]", "Spread[Might (…)]"
            label = self.name + (field if field.startswith("[") else f"[{field}]")
        elif owner == "?":
            label = field
        elif field.startswith("[") and owner.endswith("[]"):
            label = owner[:-2] + field  # an element, e.g. "Int32[3]"
        else:
            label = f"{owner}.{field}"
        return {"address": address, "value_type": value_type, "label": label}

    def add_address(self, row):
        """Ask to put the field in ``row`` on the address list."""
        entry = self.address_entry(row)
        if entry is not None:
            self.address_requested.emit(entry)
            self.status_label.setText(self.translations["inspector.address_added"].format(
                label=entry["label"], address=f"0x{entry['address']:X}",
                type=entry["value_type"]))

    def _show_field_menu(self, position):
        row = self.table.rowAt(position.y())
        if row < 0:
            return
        address, _value_type = self._field_location(row)
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        change = menu.addAction(self.translations["inspector.edit_value"])
        change.setToolTip(self.translations["inspector.edit_value_tooltip"])
        change.setEnabled(self.field_edit(row) is not None)
        change.triggered.connect(lambda: self.edit_field(row))
        add = menu.addAction(self.translations["inspector.add_address"])
        add.setToolTip(self.translations["inspector.add_address_tooltip"])
        add.setEnabled(self.address_entry(row) is not None)
        add.triggered.connect(lambda: self.add_address(row))
        fields = self._contents["fields"]
        if self.can_track_path(fields[row]):
            track = menu.addAction(self.translations["inspector.track_path"])
            track.triggered.connect(lambda: self.track_path(fields[row], fields))
        copy = menu.addAction(self.translations["inspector.copy_address"])
        copy.setEnabled(address is not None)
        copy.triggered.connect(lambda: QGuiApplication.clipboard().setText(f"0x{address:X}"))
        open_object = menu.addAction(self.translations["inspector.open"])
        item = self.table.item(row, _FIELD)
        open_object.setEnabled(bool(item and item.data(Qt.ItemDataRole.UserRole)))
        open_object.triggered.connect(lambda: self.open_row(row))
        add_copy_actions(menu, self.table, position, self.translations)
        menu.exec(self.table.viewport().mapToGlobal(position))

    # --- Answers -----------------------------------------------------------------
    def show_contents(self, contents):
        self._pending = False
        if "error" in contents:
            self.show_error(messages.describe(contents["error"]))
            return
        fields = contents.get("fields", [])
        self._contents = contents
        if self._parent_path:
            self.splitter.setEnabled(True)
        self.compare_button.setEnabled(self.live)
        if self.live and contents.get("currentTarget"):
            self.target = contents["currentTarget"]
        if self.live and not self._parent_path:
            self._field_root = None
            if contents.get("pathRoot") and "|" not in contents["name"]:
                self._field_root = {"className": contents["name"], "object": contents["address"],
                                    "name": contents.get("instanceName") or self.instance_name or "",
                                    "field": ""}
        self.export_button.setEnabled(self._export_path is None)
        self.references_button.setEnabled(bool(contents.get("address")))
        class_name = contents.get("name", "?")
        address = contents.get("address", "")
        instance_name = contents.get("instanceName") or self.instance_name
        # The object's own name, from the agent or the caller
        self._shown_name = instance_name
        title = (f"{class_name} {json.dumps(instance_name, ensure_ascii=False)}@{address}"
                 if instance_name is not None else f"{class_name} @ {address}")
        if "length" in contents:
            title += "  ·  " + self.translations["inspector.length"].format(
                length=contents["length"])
        if not self.live:
            title += "  ·  " + self.translations["inspector.captured"].format(
                time=self._captured)
        self.title_label.setText(title)
        known = self._type_name != "?"
        self._type_name = contents.get("name", "?")
        self._set_window_title(self._type_name)
        selected = self.table.currentRow()
        self.table.setRowCount(len(fields))
        for row, field in enumerate(fields):
            value = field.get("value", {})
            static = field.get("static", False)
            # A static field without a place to read it from: a constant, a
            # thread static, or the class's static data is not known.
            unread = static and not field.get("address") and not value.get("text")
            target = None if unread else value.get("target")
            if unread:
                text = self.translations[_STATIC_KINDS.get(field.get("storage"), "inspector.static")]
            else:
                text = messages.describe(value.get("text", ""))
            texts = (
                field.get("name", ""),
                # Marked as in the properties table
                field.get("type", "") + (
                    f"  {self.translations['inspector.static']}" if static else ""),
                text,
                f"0x{field.get('offset', 0):x}",
            )
            for column, text in enumerate(texts):
                item = QTableWidgetItem(text)
                if static:
                    item.setForeground(theme_qcolor("muted"))
                self.table.setItem(row, column, item)
            self.table.item(row, _FIELD).setData(Qt.ItemDataRole.UserRole, target)
            self.table.item(row, _OFFSET).setData(_LOCATION_ROLE, {
                "address": field.get("address"), "valueType": field.get("valueType"),
                "edit": field.get("edit")})
            if field.get("address"):
                self.table.item(row, _OFFSET).setToolTip(
                    self.translations["inspector.static_offset"].format(address=field["address"])
                    if static else field["address"])
            self.table.removeCellWidget(row, _OPEN)
            if target:
                self.table.setCellWidget(row, _OPEN, link_label(
                    self.translations["inspector.open"], lambda row=row: self.open_row(row)))
            elif not unread and self._shows_text(value):
                self.table.setCellWidget(row, _OPEN, self._text_link(value, field.get("name", "")))
        self._filter_fields()
        if 0 <= selected < len(fields):
            self.table.selectRow(selected)

        self._show_property_names(contents.get("properties", []))
        if not known:
            self._filter_methods()  # the own class is known now

    def show_references(self):
        """Open the reference graph of the object shown (see reference_graph)."""
        contents = self._contents
        if self._show_references is None or not contents or not contents.get("address"):
            return
        self._show_references(int(contents["address"], 16), contents.get("name", ""),
                              contents.get("instanceName") or self.instance_name)

    def show_error(self, message):
        self._pending = False
        if self._parent_path:
            self.splitter.setEnabled(False)
            self.compare_button.setEnabled(False)
            self.references_button.setEnabled(False)
            self.export_button.setEnabled(False)
        self.status_label.setText(self.translations["inspector.failed"].format(message=message))

    def _restore_hint(self):
        self.status_label.setText(self.translations[
            "inspector.hint" if self.live else "inspector.hint_captured"])

    # --- Properties --------------------------------------------------------------
    def _show_property_names(self, properties):
        names = [prop["name"] for prop in properties]
        if names == self._property_names():
            return
        self.properties_table.setRowCount(len(properties))
        for row, prop in enumerate(properties):
            name = QTableWidgetItem(prop["name"])
            name.setData(Qt.ItemDataRole.UserRole, prop)
            kind = QTableWidgetItem(prop["type"] + (
                f"  {self.translations['inspector.static']}" if prop.get("static") else ""))
            self.properties_table.setItem(row, _P_NAME, name)
            self.properties_table.setItem(row, _P_TYPE, kind)
            self.properties_table.setItem(row, _P_VALUE, QTableWidgetItem(""))
            self._show_property(row, self._property_values.get(prop["name"]))
            self.properties_table.removeCellWidget(row, _P_SET)
            if prop.get("setter") and not prop.get("static") and self._can_call():
                link = link_label(self.translations["inspector.set"],
                                  lambda prop=prop: self.set_property(prop))
                link.setToolTip(self.translations["inspector.set_tooltip"])
                self.properties_table.setCellWidget(row, _P_SET, link)
        self.evaluate_button.setEnabled(bool(properties) and self._can_evaluate())
        self._filter_properties()

    def _property_names(self):
        return [self.properties_table.item(row, _P_NAME).text()
                for row in range(self.properties_table.rowCount())]

    def _can_evaluate(self):
        return self._evaluate is not None and self.target is not None

    def _show_property(self, row, value):
        """Show an evaluated value (or a link to evaluate it) in ``row``."""
        name = self.properties_table.item(row, _P_NAME).text()
        item = self.properties_table.item(row, _P_VALUE)
        self.properties_table.removeCellWidget(row, _P_LINK)
        if value is None:
            item.setText("")
            if self._can_evaluate():
                self.properties_table.setCellWidget(row, _P_LINK, link_label(
                    self.translations["inspector.evaluate"],
                    lambda name=name: self.evaluate_properties([name])))
            return
        text = messages.describe(value.get("text", ""))
        item.setText(text)
        item.setToolTip(text)
        if value.get("error"):
            item.setForeground(theme_qcolor(_ERROR))
        else:
            item.setData(Qt.ItemDataRole.ForegroundRole, None)
        if value.get("target"):
            self.properties_table.setCellWidget(row, _P_LINK, link_label(
                self.translations["inspector.open"],
                lambda target=value["target"]: self._open_object(target, self, name)))
        elif self._shows_text(value):
            self.properties_table.setCellWidget(row, _P_LINK, self._text_link(value, name))

    def _shows_text(self, value):
        """Whether ``value`` is a string the text link can show whole."""
        return self._show_text is not None and bool(value.get("string"))

    def _text_link(self, value, name):
        """A link that shows the string ``value`` (of field or property ``name``) whole."""
        link = link_label(self.translations["inspector.text"], lambda: self._show_text(
            value, name, self._captured if not self.live
            else datetime.now().strftime("%H:%M:%S")))
        link.setToolTip(self.translations["inspector.text_tooltip"])
        return link

    def evaluate_properties(self, names):
        """Evaluate the named properties, or all of them for ``None``."""
        if not self._can_evaluate():
            return
        names = self._property_names() if names is None else names
        self.status_label.setText(self.translations["inspector.evaluating"])
        self._evaluations_pending += 1
        self._evaluate(self.target, names, self)

    def show_properties(self, results):
        self._evaluations_pending = max(0, self._evaluations_pending - 1)
        rows = {name: row for row, name in enumerate(self._property_names())}
        for result in results:
            self._property_values[result["name"]] = result["value"]
            if result["name"] in rows:
                self._show_property(rows[result["name"]], result["value"])
        self._restore_hint()
        self._finish_export()

    def show_property_error(self, message):
        self._evaluations_pending = max(0, self._evaluations_pending - 1)
        self.status_label.setText(self.translations["inspector.evaluate_failed"].format(
            message=message))
        # The page shows the getters as not evaluated.
        self._finish_export(keep_status=True)

    def set_property(self, prop):
        """Offer to call the setter of the property ``prop`` (an entry of the contents)."""
        self._setting = prop["name"]
        self._call_method(self.target, {
            "name": f"set_{prop['name']}", "method": prop["setter"], "owner": self._type_name,
            "params": f"{prop['type']} value", "returns": "System.Void",
        }, self, self.title_label.text())

    # --- Methods -----------------------------------------------------------------
    def _can_call(self):
        return self._call_method is not None and self.target is not None

    def _load_methods(self, force=False):
        """List the object's methods once their section is open (or an export needs them)."""
        if (self._methods is not None or self._methods_pending
                or not (force or self.methods_section.is_open)
                or self._list_methods is None or self.target is None):
            return
        self._methods_pending = True
        self.status_label.setText(self.translations["inspector.methods_loading"])
        self._list_methods(self.target, self)

    def show_methods(self, methods):
        self._methods_pending = False
        self._methods = methods
        self.methods_table.setRowCount(len(methods))
        for row, entry in enumerate(methods):
            texts = (entry["name"], entry["params"], entry["returns"], entry["owner"])
            for column, text in enumerate(texts):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.methods_table.setItem(row, column, item)
            self.methods_table.item(row, _M_NAME).setData(Qt.ItemDataRole.UserRole, entry)
            if self._can_call():
                self.methods_table.setCellWidget(row, _M_LINK, link_label(
                    self.translations["inspector.call"], lambda row=row: self._call_row(row)))
        self._filter_methods()
        self._restore_hint()
        self._finish_export()

    def show_methods_error(self, message):
        self._methods_pending = False
        self._methods_error = message
        self.status_label.setText(self.translations["inspector.methods_failed"].format(
            message=message))
        self._finish_export(keep_status=True)

    def _filter_fields(self):
        """Show the fields whose name or type contains every word of the search."""
        words = self.field_filter.text().lower().split()
        for row in range(self.table.rowCount()):
            name, kind = (self.table.item(row, column) for column in (_FIELD, _TYPE))
            text = f"{name.text() if name else ''} {kind.text() if kind else ''}".lower()
            self.table.setRowHidden(row, not all(word in text for word in words))

    def _filter_properties(self):
        """Show the getters whose name or type contains every word of the search."""
        words = self.property_filter.text().lower().split()
        for row in range(self.properties_table.rowCount()):
            name, kind = (self.properties_table.item(row, column) for column in (_P_NAME, _P_TYPE))
            text = f"{name.text() if name else ''} {kind.text() if kind else ''}".lower()
            self.properties_table.setRowHidden(row, not all(word in text for word in words))

    def _filter_methods(self):
        """Show the methods matching the search, of the own class unless base classes are on."""
        text = self.method_filter.text().strip().lower()
        own_only = not self.base_classes_check.isChecked() and self._type_name != "?"
        for row in range(self.methods_table.rowCount()):
            entry = self.methods_table.item(row, _M_NAME).data(Qt.ItemDataRole.UserRole)
            hidden = ((own_only and entry["owner"] != self._type_name)
                      or (text and text not in entry["name"].lower()))
            self.methods_table.setRowHidden(row, bool(hidden))

    def _call_row(self, row):
        item = self.methods_table.item(row, _M_NAME)
        if item is None or not self._can_call():
            return
        self._setting = None
        self._call_method(self.target, item.data(Qt.ItemDataRole.UserRole), self,
                          self.title_label.text())

    def on_call_done(self):
        """A method called from here returned: show what it changed."""
        self.refresh()
        if self._setting is not None:
            self.evaluate_properties([self._setting])

    # --- Export ------------------------------------------------------------------
    def export_html(self):
        """Save the object as an HTML page; all getters are evaluated first."""
        if self._contents is None or self._export_path is not None:
            return
        path, _filter = QFileDialog.getSaveFileName(
            self, self.translations["inspector.export"],
            suggested_path(object_export.file_name(self.snapshot())),
            self.translations["inspector.export_filter"])
        if not path:
            return
        if not path.lower().endswith((".html", ".htm")):
            path += ".html"
        remember(path)
        self._export_path = path
        self._export_note = False
        self.export_button.setEnabled(False)
        # The page shows the getters' values and the methods, base classes' included.
        if self._property_names() and self._can_evaluate():
            self.evaluate_properties(None)
        self._load_methods(force=True)
        self.status_label.setText(self.translations["inspector.exporting"])
        self._finish_export()

    def _finish_export(self, keep_status=False):
        """Write a pending export once no getter or method list is outstanding.

        ``keep_status``: an error shows in the status line; it stays above
        the message that the page was saved.
        """
        if self._export_path is None:
            return
        self._export_note = self._export_note or keep_status
        if self._evaluations_pending or self._methods_pending:
            return
        path, self._export_path = self._export_path, None
        self.export_button.setEnabled(self._contents is not None)
        page = object_export.render_html(self.snapshot(), self.translations,
                                         language_code(app_settings.language()))
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(page)
        except OSError as error:
            self.status_label.setText(self.translations["inspector.export_failed"].format(
                error=error))
            return
        done = self.translations["inspector.exported"].format(path=path)
        self.status_label.setText(
            f"{self.status_label.text()}\n{done}" if self._export_note else done)

    def snapshot(self):
        """What the inspector shows now, for ``object_export.render_html``."""
        contents = self._contents or {}
        fields = []
        for row, field in enumerate(contents.get("fields", [])[:self.table.rowCount()]):
            name, kind, value, offset = (
                self.table.item(row, column).text() if self.table.item(row, column) else ""
                for column in (_FIELD, _TYPE, _VALUE, _OFFSET))
            fields.append({"name": name, "type": kind, "value": value, "offset": offset,
                           "address": field.get("address") or "",
                           "static": bool(field.get("static"))})
        properties = []
        for row in range(self.properties_table.rowCount()):
            prop = self.properties_table.item(row, _P_NAME).data(Qt.ItemDataRole.UserRole)
            value = self._property_values.get(prop["name"])
            properties.append({
                "name": prop["name"], "type": self.properties_table.item(row, _P_TYPE).text(),
                "value": None if value is None else messages.describe(value.get("text", "")),
                "error": bool(value and value.get("error")),
                "static": bool(prop.get("static"))})
        class_name = contents.get("name", "?")
        program = None if self.pid is None else program_of(self.pid)
        return {
            "class_name": class_name,
            "short_class": short_type_name(class_name),
            "instance_name": contents.get("instanceName") or self.instance_name,
            "address": contents.get("address", ""),
            "length": contents.get("length"),
            "captured": self._captured,
            "time": datetime.now(),
            "version": __version__,
            "program": None if program is None else {
                "name": program[0], "path": program[1], "pid": self.pid},
            "fields": fields,
            "properties": properties,
            # None: not listed (an inspector without a worker to ask)
            "methods": None if self._methods is None else [
                {key: entry.get(key, "") for key in ("name", "params", "returns", "owner")}
                for entry in self._methods],
            "methods_error": self._methods_error,
        }

    def closeEvent(self, event):  # pylint: disable=invalid-name
        self._timer.stop()
        super().closeEvent(event)
