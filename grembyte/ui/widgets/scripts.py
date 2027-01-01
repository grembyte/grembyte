"""The scripts tab: JavaScript that calls game code by time (see grembyte.features.scripts)."""

import dataclasses
import html
import json
from datetime import datetime

from PySide6.QtCore import Qt, Signal  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import (  # pylint: disable=import-error,no-name-in-module
    QColor,
    QFontDatabase,
    QKeySequence,
)
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMenu,
    QTextBrowser,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from grembyte.core import hotkeys, messages
from grembyte.core.script_groups import GroupRunner
from grembyte.core.settings import DEFAULT_OVERLAY_MS
from grembyte.features.scripts import (
    HOTKEY_MODES, MAX_OVERLAY_MS, MIN_OVERLAY_MS, MIN_REPEAT_SECONDS, MODES, ScriptSpec,
    ScriptWorker, lookups_to_json, params_to_json, spec_from_saved)
from grembyte.platform.keyboard import open_reader
from grembyte.hooks.syntax import BODY
from grembyte.ui.widgets.code_completion import SCRIPT
from grembyte.ui.widgets.code_editor import CodeEditor
from grembyte.ui.widgets.dialog_buttons import dialog_button_row
from grembyte.ui.widgets.editor_window import EditorDialog, add_editor_place_actions
from grembyte.ui.widgets.docking import EDITOR, close_dialog, find_dock_manager
from grembyte.ui.widgets.icons import material_icon, set_button_icon, theme_color
from grembyte.ui.widgets.inspection import Inspections
from grembyte.ui.widgets.labels import DocsHint, WrappedLabel
from grembyte.ui.widgets.member_lookup import MemberLookup
from grembyte.ui.widgets.script_groups import GroupDialog
from grembyte.ui.widgets.script_params import ParamEditor, ScriptRunDialog
from grembyte.ui.widgets.spin_boxes import DoubleSpinBox
from grembyte.ui.widgets.status_switch import StatusColumn
from grembyte.ui.widgets.syntax_hint import SyntaxHint
from grembyte.ui.widgets.table import (
    add_copy_actions, add_delete_action, resizable_columns, select_clicked_row, set_row_height)

# Theme colours (see icons.theme_color) of the states
STATUS_COLORS = {
    "starting": "muted",
    "active": "success",
    "running": "accent",
    "paused": "warning",
    "failed": "danger",
    "disconnected": "muted",
}
# Statuses of scripts the worker no longer runs: saving an edit starts them anew
_STOPPED = frozenset({"failed", "disconnected"})
# Lines the log keeps
MAX_LOG_LINES = 2000
# Characters of a result the table shows
MAX_RESULT_TEXT = 120

# The code a new script starts with: an example for the test game GrembyteQuest
# (see docs/examples/grembytequest-scripts.md).
EXAMPLE = """\
// GrembyteQuest: heal the player by 10 health
const player = ctx.static("GrembyteQuest.GameState.Current").Player;
const healed = player.Heal(10);
return `Healed ${healed.toFixed(1)} health`;
"""


def timing_text(translations, spec):
    """When a script runs, as the table shows it."""
    if spec.mode == "manual":
        if spec.hotkey:
            return translations["scripts.timing_hotkey"].format(hotkey=spec.hotkey)
        return translations["scripts.timing_manual"]
    seconds = f"{spec.seconds:g}"
    text = translations[f"scripts.timing_{spec.mode}"].format(seconds=seconds)
    return f"{text}, {spec.hotkey}" if spec.hotkey else text


def _editor_fields(spec):
    """Fields saved identically for new and existing scripts, even after the game exits."""
    return {"label": spec.label, "source": spec.source, "mode": spec.mode,
            "seconds": spec.seconds, "hotkey": spec.hotkey, "overlay_result": spec.overlay_result,
            "overlay_duration_ms": spec.overlay_duration_ms}


class ScriptDialog(EditorDialog):
    """Create or edit a script, its schedule, parameters and hotkey overlay.

    Not modal: the object inspector, the notes and the object browser stay
    usable while it is open, and it docks in the main window (see
    grembyte.ui.widgets.editor_window). ``save_check`` may refuse saving.
    """

    # pylint: disable=too-many-instance-attributes

    # Ctrl+click on a lookup of the code: (code_completion.Link, global position)
    inspect_requested = Signal(object, object)

    def __init__(self, translations, parent=None, spec=None, engine=None, members=None,
                 save_check=None):
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        super().__init__(parent)
        self.translations = translations
        self.spec = None
        # What the script panel saves it to (see ScriptPanel._open_editor)
        self.process_id = None
        self.saved_id = None
        self.script_id = None
        self.setWindowTitle(translations["scripts.dialog_edit" if spec else "scripts.dialog_new"])
        self.resize(700, 600)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.label_edit = QLineEdit(spec.label if spec else "")
        self.label_edit.setPlaceholderText(translations["scripts.label_placeholder"])
        form.addRow(translations["scripts.label"], self.label_edit)

        timing = QHBoxLayout()
        self.mode_combo = QComboBox()
        for mode in MODES:
            self.mode_combo.addItem(translations[f"scripts.mode_{mode}"], mode)
        self.mode_combo.setCurrentIndex(MODES.index(spec.mode) if spec else MODES.index("repeat"))
        self.seconds_spin = DoubleSpinBox()
        self.seconds_spin.setRange(0, 24 * 3600)
        self.seconds_spin.setDecimals(1)
        self.seconds_spin.setSuffix(translations["scripts.seconds_suffix"])
        self.seconds_spin.setValue(spec.seconds if spec else 60)
        timing.addWidget(self.mode_combo, 1)
        timing.addWidget(self.seconds_spin)
        form.addRow(translations["scripts.when"], timing)
        self.hotkey_edit = QKeySequenceEdit(QKeySequence(spec.hotkey if spec else ""))
        self.hotkey_edit.setMaximumSequenceLength(1)
        self.hotkey_edit.setClearButtonEnabled(True)
        self.hotkey_edit.setToolTip(translations["scripts.hotkey_tooltip"])
        form.addRow(translations["scripts.hotkey"], self.hotkey_edit)
        self.mode_combo.currentIndexChanged.connect(self._update_seconds)
        self._update_seconds()

        layout.addLayout(form)

        # The code and the parameters take the height the window grows by
        self.tabs = QTabWidget()
        code_page = QWidget()
        code_layout = QVBoxLayout(code_page)
        code_layout.setContentsMargins(0, 6, 0, 0)
        self.code_edit = CodeEditor(spec.source if spec else EXAMPLE)
        self.code_edit.setMinimumHeight(200)
        self.code_edit.set_completion(translations, SCRIPT, engine, members)
        self.code_edit.set_link_handler(self._link_clicked)
        code_layout.addWidget(self.code_edit, 1)
        self.syntax_hint = SyntaxHint(translations, self.code_edit, BODY)
        code_layout.addWidget(self.syntax_hint)
        help_label = DocsHint(translations, translations["scripts.code_help"],
                              "reference/script-context/")
        code_layout.addWidget(help_label)
        self.tabs.addTab(code_page, translations["scripts.code"])
        self.param_editor = ParamEditor(translations, spec.params if spec else (),
                                        engine=engine, members=members)
        self.tabs.addTab(self.param_editor, translations["scripts.params"])
        self.tabs.addTab(self._overlay_page(spec), translations["scripts.overlay"])
        # The parameters are offered after ctx.args. in the code, also the
        # ones added or renamed before saving
        # (a method, not a lambda: Qt disconnects it when the dialog goes)
        self.param_editor.changed.connect(self._update_args)
        self._update_args()
        layout.addWidget(self.tabs, 1)

        self.error_label = WrappedLabel("")
        self.error_label.setStyleSheet(f"color:{theme_color('danger')};")
        layout.addWidget(self.error_label)
        buttons = dialog_button_row(translations, "button.save" if spec else "scripts.create",
                                    self._accept, self.reject)
        layout.addLayout(buttons)
        self._enabled = spec.enabled if spec else True
        self.setup_editor(translations, (spec.label if spec else "")
                          or translations["scripts.editor_tab"], save_check)
        buttons.insertWidget(0, self.pin_button)

    def _overlay_page(self, spec):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(WrappedLabel(self.translations["scripts.overlay_intro"]))
        self.overlay_status = QRadioButton(self.translations["scripts.overlay_status"])
        self.overlay_result = QRadioButton(self.translations["scripts.overlay_result"])
        layout.addWidget(self.overlay_status)
        layout.addWidget(self.overlay_result)
        if spec and spec.overlay_result:
            self.overlay_result.setChecked(True)
        else:
            self.overlay_status.setChecked(True)
        self.overlay_duration = DoubleSpinBox()
        self.overlay_duration.setDecimals(1)
        self.overlay_duration.setRange(MIN_OVERLAY_MS / 1000, MAX_OVERLAY_MS / 1000)
        self.overlay_duration.setSingleStep(0.1)
        self.overlay_duration.setSuffix(self.translations["scripts.seconds_suffix"])
        duration_ms = spec.overlay_duration_ms if spec else DEFAULT_OVERLAY_MS
        self.overlay_duration.setValue(duration_ms / 1000)
        self.overlay_duration.setToolTip(self.translations["scripts.overlay_duration_tooltip"])
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.addRow(self.translations["scripts.overlay_duration"], self.overlay_duration)
        layout.addLayout(form)
        layout.addWidget(DocsHint(self.translations, self.translations["scripts.overlay_help"],
                                  "guide/scripts/#kde-overlay"))
        layout.addStretch()
        return page

    def _link_clicked(self, link, position):
        self.inspect_requested.emit(link, position)

    def _update_args(self):
        self.code_edit.set_args(self.param_editor.arg_types())

    def _update_seconds(self):
        mode = self.mode_combo.currentData()
        self.seconds_spin.setEnabled(mode != "manual")
        self.hotkey_edit.setEnabled(mode in HOTKEY_MODES)

    def hotkey(self):
        """The hotkey typed in, as Qt writes it ("" for none)."""
        return self.hotkey_edit.keySequence().toString(
            QKeySequence.SequenceFormat.PortableText)

    def _accept(self):
        source = self.code_edit.toPlainText()
        if not source.strip():
            self.error_label.setText(self.translations["scripts.error_empty"])
            return
        problem = self.syntax_hint.problem()
        if problem is not None:
            self.tabs.setCurrentIndex(0)
            self.error_label.setText(problem)
            return
        try:
            params = self.param_editor.params()
        except ValueError as error:
            self.tabs.setCurrentIndex(1)
            self.error_label.setText(messages.describe(error))
            return
        mode = self.mode_combo.currentData()
        seconds = self.seconds_spin.value() if mode != "manual" else 0.0
        if mode == "repeat" and seconds < MIN_REPEAT_SECONDS:
            self.error_label.setText(
                self.translations["scripts.error_interval"].format(seconds=MIN_REPEAT_SECONDS))
            return
        try:
            hotkey = hotkeys.normalized(self.hotkey()) if mode in HOTKEY_MODES else ""
        except ValueError as error:
            self.error_label.setText(messages.describe(error))
            return
        try:
            spec = ScriptSpec(source, mode, seconds, self._enabled,
                              self.label_edit.text().strip(), params, hotkey,
                              overlay_result=self.overlay_result.isChecked(),
                              overlay_duration_ms=round(self.overlay_duration.value() * 1000))
        except ValueError as error:
            self.tabs.setCurrentIndex(1)
            self.error_label.setText(messages.describe(error))
            return
        refused = self.refused()
        if refused is not None:
            self.error_label.setText(refused)
            return
        self.spec = spec
        self.accept()


class ScriptPanel(QGroupBox):
    """Table of the scripts of the attached process; owns their ScriptWorker.

    With a ``repository`` scripts are saved per program and started again
    whenever it is attached.
    """

    # pylint: disable=too-many-instance-attributes

    count_changed = Signal(int)
    # a field of an inspected object to put on the address list (see ObjectInspectorDialog)
    address_requested = Signal(object)

    _COLUMNS = (
        "scripts.column_label",
        "scripts.column_timing",
        "scripts.column_status",
        "scripts.column_runs",
        "scripts.column_last",
    )

    def __init__(self, translations, parent=None, *, repository=None, language="en",
                 engine=None):
        super().__init__(translations["scripts.title"], parent)
        self.translations = translations
        # () -> the attached game's engine for the code's completion (see
        # grembyte.ui.widgets.code_completion), None while it is not known
        self._engine = engine or (lambda: None)
        # The open script editor (one at a time, see _open_editor), or None
        self.editor = None
        # Ctrl+clicks in its code waiting for the game: request id -> (name, position)
        self._link_requests = {}
        # The game's classes for the completion, read through the worker
        self.members = MemberLookup(
            lambda: self._ensure_worker() if self._pid is not None else None, self)
        self.language = language
        self._repository = repository
        self._pid = None
        self._process_id = None
        self._worker = None
        # runs manual scripts by their hotkeys while the game has the focus
        self._hotkeys = None
        # Script id -> label and overlay choice when the hotkey started the run
        self._hotkey_runs = {}
        self._groups = []
        self._group_runner = None
        self._group_dialog = None
        # the inspectors of objects scripts returned (with the worker's agent)
        self.inspections = None
        # objects scripts returned, by their number in the log's links
        self._results = []
        # script id -> {spec, saved_id, status, runs, last, last_args, options}
        # (last_args: the values typed in for its last run; options: its
        # choices' options by parameter name, while the worker runs)
        self._scripts = {}
        self._build_ui()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        controls = QHBoxLayout()
        self.btn_new = QPushButton(self.translations["scripts.new"])
        set_button_icon(self.btn_new, "add")
        self.btn_new.clicked.connect(self._new_script)
        self.btn_edit = QPushButton(self.translations["scripts.edit"])
        set_button_icon(self.btn_edit, "edit")
        self.btn_edit.clicked.connect(lambda: self._edit_selected())
        self.btn_run = QPushButton(self.translations["scripts.run"])
        set_button_icon(self.btn_run, "play_circle")
        self.btn_run.setToolTip(self.translations["scripts.run_tooltip"])
        self.btn_run.clicked.connect(self._run_selected)
        self.btn_toggle = QPushButton(self.translations["scripts.pause"])
        set_button_icon(self.btn_toggle, "pause")
        self.btn_toggle.clicked.connect(self._toggle_selected)
        self.btn_groups = QPushButton(self.translations["scripts.groups"])
        set_button_icon(self.btn_groups, "playlist_add")
        self.btn_groups.clicked.connect(self._manage_groups)
        self.btn_remove = QPushButton(self.translations["scripts.remove"])
        self.btn_remove.setObjectName("btn_danger")
        set_button_icon(self.btn_remove, "delete")
        self.btn_remove.clicked.connect(self._remove_selected)
        for button in (self.btn_new, self.btn_edit, self.btn_run, self.btn_toggle, self.btn_groups):
            controls.addWidget(button)
        self.status_label = QLabel(self.translations["scripts.hint"])
        self.status_label.setWordWrap(True)
        controls.addWidget(self.status_label, 1)
        controls.addWidget(self.btn_remove)
        layout.addLayout(controls)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, len(self._COLUMNS))
        self.table.setHorizontalHeaderLabels([self.translations[key] for key in self._COLUMNS])
        self._status_column = StatusColumn(self.table, 2, self.translations, "scripts")
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        set_row_height(self.table)
        header = self.table.horizontalHeader()
        if header is not None:
            for column in range(len(self._COLUMNS)):
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(len(self._COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
            resizable_columns(self.table)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        splitter.addWidget(self.table)

        self.log_view = QTextBrowser()
        self.log_view.setOpenLinks(False)
        self.log_view.anchorClicked.connect(self._on_link)
        self.log_view.document().setMaximumBlockCount(MAX_LOG_LINES)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.log_view.setPlaceholderText(self.translations["scripts.log_placeholder"])
        log_panel = QWidget()
        log_layout = QVBoxLayout(log_panel)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_bar = QHBoxLayout()
        log_bar.addWidget(QLabel(self.translations["scripts.log"]))
        log_bar.addStretch()
        clear_button = QPushButton(self.translations["scripts.log_clear"])
        set_button_icon(clear_button, "clear_all")
        clear_button.clicked.connect(self._clear_log)
        log_bar.addWidget(clear_button)
        log_layout.addLayout(log_bar)
        log_layout.addWidget(self.log_view)
        splitter.addWidget(log_panel)
        splitter.setSizes([160, 130])
        layout.addWidget(splitter)
        self._update_buttons()

    def _show_context_menu(self, position):
        """The buttons' actions for the script under the pointer, and copying."""
        row = self.table.rowAt(position.y())
        if row < 0:
            return
        select_clicked_row(self.table, row)
        menu = QMenu(self)
        state = self._scripts.get(self._selected_id())
        paused = state is not None and (not state["spec"].enabled
                                        or state["status"] == "disconnected")
        for button, icon in ((self.btn_edit, "edit"), (self.btn_run, "play_circle"),
                             (self.btn_toggle, "play_arrow" if paused else "pause")):
            menu.addAction(material_icon(icon), button.text(), button.click).setEnabled(
                button.isEnabled())
            if button is self.btn_edit:
                add_editor_place_actions(menu, self.translations, self._edit_selected,
                                         button.isEnabled())
        menu.addAction(material_icon("content_copy"), self.translations["scripts.copy"],
                   self._copy_selected).setEnabled(state is not None)
        add_delete_action(menu, self.table, self.translations, self._remove_selected)
        add_copy_actions(menu, self.table, position, self.translations)
        menu.exec(self.table.viewport().mapToGlobal(position))

    def _selected_id(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        item = self.table.item(rows[0].row(), 0)
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _row_of(self, script_id):
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == script_id:
                return row
        return None

    def _set_cell(self, script_id, column, text, color=None, tooltip=None):
        row = self._row_of(script_id)
        if row is None:
            return
        item = self.table.item(row, column)
        if item is None:
            item = QTableWidgetItem()
            self.table.setItem(row, column, item)
        item.setText(text)
        if color is not None:
            item.setForeground(QColor(color))
        item.setToolTip(tooltip or text)

    def _show(self, script_id):
        state = self._scripts[script_id]
        spec = state["spec"]
        self._set_cell(script_id, 0, spec.label or self.translations["scripts.unnamed"],
                       tooltip=spec.source)
        self._set_cell(script_id, 1, timing_text(self.translations, spec))
        self._set_status(script_id, state["status"], state.get("message"))
        self._set_cell(script_id, 3, str(state["runs"]))
        last = state.get("last") or ""
        self._set_cell(script_id, 4, last[:MAX_RESULT_TEXT], tooltip=last)

    def _set_status(self, script_id, status, message=None):
        state = self._scripts.get(script_id)
        if state is None:
            return
        state["status"] = status
        state["message"] = message
        spec = state["spec"]
        self._status_column.set_status(
            self._row_of(script_id), status, STATUS_COLORS[status], spec.enabled,
            spec.label or self.translations["scripts.unnamed"],
            lambda: self._toggle_script(script_id), message)
        self._update_buttons()

    def _update_buttons(self):
        script_id = self._selected_id()
        state = self._scripts.get(script_id)
        attached = self._pid is not None
        self.btn_new.setEnabled(attached)
        self.btn_groups.setEnabled(self._group_runner is not None and any(
            item["saved_id"] is not None for item in self._scripts.values()))
        for button in (self.btn_edit, self.btn_run, self.btn_toggle, self.btn_remove):
            button.setEnabled(state is not None)
        if state is not None:
            self.btn_run.setEnabled(state["status"] not in _STOPPED | {"starting"})
            # A disconnected script is resumed: started anew, running
            paused = not state["spec"].enabled or state["status"] == "disconnected"
            self.btn_toggle.setText(self.translations[
                "scripts.resume" if paused else "scripts.pause"])
            set_button_icon(self.btn_toggle, "play_arrow" if paused else "pause")

    def _clear_log(self):
        """Empty the log; the objects its links pointed to go with it."""
        self.log_view.clear()
        self._results.clear()

    def _log(self, text, target=None, name=""):
        """Add a line to the log; with ``target`` (an object) a link that inspects it."""
        line = f'<span style="white-space: pre-wrap">{html.escape(text)}</span>'
        if target and self.inspections is not None:
            targets = target if isinstance(target, (list, tuple)) else [target]
            for inspect_target in targets:
                self._results.append((self.inspections, inspect_target, name))
                line += (f'  <a href="inspect:{len(self._results) - 1}">'
                         f'{html.escape(self.translations["scripts.inspect"])}</a>')
        self.log_view.append(line)

    def _on_link(self, url):
        kind, _, number = url.toString().partition(":")
        if kind == "inspect" and number.isdigit() and int(number) < len(self._results):
            inspections, target, name = self._results[int(number)]
            if inspections is self.inspections:  # the game is still attached
                inspections.inspect(target, name=name)

    # ------------------------------------------------------------------
    # Process
    # ------------------------------------------------------------------
    def set_process(self, pid, process_id=None):
        """Switch to another process; its saved scripts start right away."""
        if pid == self._pid:
            return
        self.shutdown()
        self._pid = pid
        self._process_id = process_id
        self.members.clear()
        self._scripts.clear()
        self.table.setRowCount(0)
        self.status_label.setText(self.translations["scripts.hint"])
        self.count_changed.emit(0)
        self._update_buttons()
        self._restore_saved_scripts()
        self._update_hotkeys()

    def close_saved_editor(self):
        """The game ended or another one was attached: close the script
        editor if it holds nothing unsaved (see EditorDialog.close_if_saved)."""
        if self.editor is not None:
            self.editor.close_if_saved()

    def shutdown(self):
        """Stop the worker; the game keeps nothing of the scripts. The object
        inspectors opened from its results close: their objects are gone."""
        worker = self._worker
        self._worker = None
        self._hotkey_runs.clear()
        self._stop_groups()
        self._groups = []
        if self._hotkeys is not None:
            self._hotkeys.close()
            self._hotkeys = None
        self._close_inspections()
        if worker is not None:
            worker.requestInterruption()
            worker.wait(3000)

    def _close_inspections(self):
        inspections = self.inspections
        self.inspections = None
        if inspections is not None:
            for inspector in list(inspections.inspectors):
                close_dialog(inspector)
            inspections.deleteLater()

    def _store(self, action, *args, **kwargs):
        """Run a repository call; report failures instead of raising."""
        if self._repository is None:
            return None
        try:
            return action(*args, **kwargs)
        except SQLAlchemyError as error:
            self.status_label.setText(self.translations["scripts.db_failed"].format(message=error))
            return None

    def _restore_saved_scripts(self):
        if self._repository is None or self._process_id is None:
            return
        saved_scripts = self._store(self._repository.list_scripts, self._process_id) or []
        self._groups = self._store(self._repository.list_groups, self._process_id) or []
        for saved in saved_scripts:
            try:
                spec = spec_from_saved(saved)
                last_args = json.loads(saved.last_args) if saved.last_args else {}
            except (ValueError, KeyError, TypeError) as error:
                self.status_label.setText(self.translations["scripts.restore_failed"].format(
                    label=saved.label or saved.id, message=messages.describe(error)))
                continue
            self.add_script(spec, saved_id=saved.id, last_args=last_args)
        if saved_scripts:
            self.status_label.setText(
                self.translations["scripts.restored"].format(count=len(saved_scripts)))

    def _ensure_worker(self):
        worker = self._worker
        if worker is not None and worker.isRunning():
            return worker
        worker = ScriptWorker(self._pid, self, self.language)
        self._group_runner = GroupRunner(worker, self._group_script, self._group_changed,
                                         self._group_log)
        worker.script_added.connect(lambda script_id: self._on_added(worker, script_id))
        worker.script_updated.connect(lambda script_id: self._on_added(worker, script_id))
        worker.script_removed.connect(lambda script_id: self._on_removed(worker, script_id))
        worker.script_failed.connect(
            lambda script_id, message: self._on_failed(worker, script_id, message))
        worker.script_ran.connect(lambda script_id, run: self._on_ran(worker, script_id, run))
        worker.lookups_learned.connect(
            lambda script_id, lookups: self._on_lookups_learned(worker, script_id, lookups))
        worker.worker_failed.connect(lambda message: self._on_worker_failed(worker, message))
        worker.finished.connect(lambda: self._on_worker_finished(worker))
        worker.expression_inspected.connect(
            lambda request, answer: self._on_link_inspected(worker, request, answer, None))
        worker.expression_failed.connect(
            lambda request, message: self._on_link_inspected(worker, request, None, message))
        self.inspections = Inspections(self.translations, worker, self.window(),
                                       time=lambda: datetime.now().strftime("%H:%M:%S"))
        self.inspections.address_requested.connect(self.address_requested.emit)
        self._worker = worker
        worker.start()
        return worker

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------
    def add_script(self, spec, saved_id=None, last_args=None):
        """Start a script (ScriptSpec); saved unless it is a restored one."""
        if self._pid is None:
            return None
        if saved_id is None and self._process_id is not None:
            saved_id = self._store(self._repository.add_script, self._process_id,
                                   enabled=spec.enabled, params=params_to_json(spec.params),
                                   lookups=lookups_to_json(spec.lookups), **_editor_fields(spec))
        script_id = self._ensure_worker().add_script(spec)
        self._scripts[script_id] = {"spec": spec, "saved_id": saved_id, "status": "starting",
                                    "runs": 0, "last": "", "last_args": last_args or {},
                                    "options": {}}
        row = self.table.rowCount()
        self.table.insertRow(row)
        item = QTableWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, script_id)
        self.table.setItem(row, 0, item)
        self._show(script_id)
        self.table.selectRow(row)
        self.count_changed.emit(len(self._scripts))
        self._update_hotkeys()
        return script_id

    def _new_script(self):
        if self._pid is None:
            return
        self._open_editor(None)

    def open_for_field(self, label):
        """Start a manual draft with the field path. Preserve any open draft."""
        previous = self.editor
        dialog = self._open_editor(None)
        if dialog is not None and dialog is not previous:
            dialog.label_edit.setText(label)
            dialog.mode_combo.setCurrentIndex(MODES.index("manual"))
            dialog.code_edit.setPlainText("// " + json.dumps(label) + "\n")
            dialog.code_edit.moveCursor(dialog.code_edit.textCursor().MoveOperation.End)
            dialog.code_edit.setFocus()

    def _edit_selected(self, dock=None):
        """Edit the selected script; ``dock``: in the Editor tab (True), in a
        window (False), or where the last editor was (None)."""
        script_id = self._selected_id()
        if script_id in self._scripts:
            self._open_editor(script_id, dock)

    # ------------------------------------------------------------------
    # The script editor: one at a time, not modal (see editor_window)
    # ------------------------------------------------------------------
    def _open_editor(self, script_id, dock=None):
        """Open the editor for script ``script_id`` (None: a new one). An
        editor open for another script closes first, asking about changes
        not saved; one open for this script comes to the front. ``dock``
        puts it in the Editor tab (True) or a window (False) this once;
        None: where the pin button put the last one."""
        state = self._scripts.get(script_id) if script_id is not None else None
        saved_id = state["saved_id"] if state is not None else None
        editor = self.editor
        if editor is not None:
            same = (editor.script_id == script_id
                    or (saved_id is not None and editor.saved_id == saved_id))
            if same and editor.process_id == self._process_id:
                self._show_editor(editor, dock)
                return editor
            close_dialog(editor)
            if self.editor is not None:  # the user kept its changes
                self._show_editor(self.editor)
                return None
        dialog = ScriptDialog(self.translations, self, state["spec"] if state else None,
                              engine=self._engine(), members=self.members,
                              save_check=self._editor_refusal)
        dialog.process_id = self._process_id
        dialog.saved_id = saved_id
        dialog.script_id = script_id
        dialog.finished.connect(lambda result: self._editor_finished(dialog, result))
        dialog.inspect_requested.connect(self._inspect_link)
        self.editor = dialog
        manager = find_dock_manager(self)
        if manager is not None:
            # In the main window's Editor tab: the inspector, the notes and
            # the object browser keep the right side
            manager.add(dialog, "script_editor", EDITOR, dock=dock)
        else:
            dialog.show()
        return dialog

    def _inspect_link(self, link, position):
        """Ctrl+click on a lookup in the editor's code: evaluate it in the
        game and open what it gives in the object inspector (see
        code_completion.inspect_link)."""
        editor = self.editor
        if editor is None:
            return
        if self._pid is None or editor.process_id not in (None, self._process_id):
            editor.code_edit.show_link_message(
                self.translations["scripts.inspect_link_no_game"], position)
            return
        request = self._ensure_worker().inspect_expression(link.expression)
        self._link_requests[request] = (link.name, position)

    def _on_link_inspected(self, worker, request, answer, message):
        found = self._link_requests.pop(request, None)
        if found is None or worker is not self._worker:
            return
        name, position = found
        target = (answer or {}).get("target")
        if target and self.inspections is not None:
            self.inspections.inspect(target, name=name)
            return
        if message is None:
            message = self.translations["scripts.inspect_link_no_object"].format(
                name=name, value=(answer or {}).get("text", ""))
        if self.editor is not None:
            self.editor.code_edit.show_link_message(message, position)

    def _show_editor(self, editor, dock=None):
        manager = find_dock_manager(self)
        if manager is not None and dock is not None:
            manager.place(editor, EDITOR, dock)
        elif manager is not None:
            manager.show(editor)
        else:
            editor.show()
            editor.raise_()

    def _editor_refusal(self, editor):
        """Why ``editor`` cannot save now, or None: Grembyte is attached to
        another game than the script's, or to none and nothing can keep it."""
        if self._process_id is not None and editor.process_id not in (None, self._process_id):
            return self.translations["scripts.editor_other_game"]
        if editor.mode_combo.currentData() in HOTKEY_MODES:
            key = editor.hotkey()
            if key and any(group.hotkey == key for group in self._groups):
                return self.translations["scripts.group_key_taken"].format(hotkey=key)
        if self._running_script(editor) is not None or editor.saved_id is not None:
            return None
        if self._pid is None and (self._repository is None or editor.process_id is None):
            return self.translations["scripts.editor_no_game"]
        return None

    def _running_script(self, editor):
        """The script id the editor's script runs under now, or None."""
        if editor.saved_id is not None:
            return next((script_id for script_id, state in self._scripts.items()
                         if state["saved_id"] == editor.saved_id), None)
        return editor.script_id if editor.script_id in self._scripts else None

    def _editor_finished(self, editor, result):
        if self.editor is editor:
            self.editor = None
        if result == QDialog.DialogCode.Accepted and editor.spec is not None:
            self._save_from_editor(editor, editor.spec)
        editor.deleteLater()

    def _save_from_editor(self, editor, spec):
        """Save what ``editor`` holds: into the running script, else (the
        game exited meanwhile) into the database for its next start, else as
        a new script."""
        running = self._running_script(editor)
        if running is not None:
            # A switch or group may have changed the schedule with the editor open.
            self._replace_spec(running, dataclasses.replace(
                spec, enabled=self._scripts[running]["spec"].enabled))
        elif editor.saved_id is not None:
            self._store(self._repository.update_script, editor.saved_id,
                        params=params_to_json(spec.params) or "", **_editor_fields(spec))
            self.status_label.setText(self.translations["scripts.editor_saved_for_later"])
        elif self._pid is not None:
            self.add_script(spec)
        elif self._repository is not None and editor.process_id is not None:
            self._store(self._repository.add_script, editor.process_id,
                        enabled=spec.enabled, params=params_to_json(spec.params),
                        lookups=lookups_to_json(spec.lookups), **_editor_fields(spec))
            self.status_label.setText(self.translations["scripts.editor_saved_for_later"])

    def _copy_selected(self):
        script_id = self._selected_id()
        state = self._scripts.get(script_id)
        if state is None:
            return
        label = state["spec"].label or self.translations["scripts.unnamed"]
        spec = dataclasses.replace(
            state["spec"], label=f"{label} {self.translations['scripts.copy_suffix']}"
        )
        self.add_script(spec)

    def _replace_spec(self, script_id, spec):
        state = self._scripts[script_id]
        if state["spec"].params != spec.params:
            state["options"] = {}  # their code may have changed
        if spec.source == state["spec"].source and not spec.lookups:
            spec = dataclasses.replace(spec, lookups=state["spec"].lookups)
        state["spec"] = spec
        if state["saved_id"] is not None:
            self._store(self._repository.update_script, state["saved_id"],
                        enabled=spec.enabled, params=params_to_json(spec.params) or "",
                        **_editor_fields(spec))
        if state["status"] in _STOPPED:
            # Its code did not compile, or its session ended: try it as a new
            # script of the (new) worker.
            self._drop_row(script_id)
            self.add_script(spec, saved_id=state["saved_id"], last_args=state["last_args"])
            return
        self._ensure_worker().update_script(script_id, spec)
        self._show(script_id)
        self._update_hotkeys()

    def _toggle_selected(self):
        self._toggle_script(self._selected_id())

    def _toggle_script(self, script_id):
        state = self._scripts.get(script_id)
        if state is None:
            return
        spec = state["spec"]
        enabled = True if state["status"] == "disconnected" else not spec.enabled
        self._replace_spec(script_id, dataclasses.replace(spec, enabled=enabled))

    def _run_selected(self):
        script_id = self._selected_id()
        state = self._scripts.get(script_id)
        if state is None or self._worker is None:
            return
        args = None
        if state["spec"].params:
            # Ask for its parameters; the choices' options come from the game
            dialog = ScriptRunDialog(self.translations, state["spec"], worker=self._worker,
                                     script_id=script_id, options_cache=state["options"],
                                     last=state["last_args"], parent=self)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.args is None:
                return
            if self._scripts.get(script_id) is not state or self._worker is None:
                return  # the game exited meanwhile
            args = dialog.args
            state["last_args"] = args
            if state["saved_id"] is not None:
                self._store(self._repository.update_script, state["saved_id"],
                            last_args=json.dumps(args))
        self._set_status(script_id, "running")
        self._worker.run_now(script_id, args)

    def _remove_selected(self):
        self.remove_script(self._selected_id())

    def _stop_groups(self):
        if self._group_dialog is not None:
            self._group_dialog.reject()
        if self._group_runner is not None:
            self._group_runner.cancel()
            self._group_runner = None

    def _manage_groups(self):
        scripts = {state["saved_id"]: state["spec"] for state in self._scripts.values()
                   if state["saved_id"] is not None}
        dialog = GroupDialog(self.translations, self._repository, self._process_id,
                             scripts, self._groups, self._group_runner, self)
        self._group_dialog = dialog
        dialog.changed.connect(self._groups_changed)
        dialog.run_requested.connect(self._group_runner.start)
        dialog.exec()
        self._group_dialog = None
        dialog.deleteLater()

    def _groups_changed(self, groups):
        self._groups = groups
        self._update_hotkeys()

    def _group_script(self, saved_id):
        return next(((script_id, state["spec"]) for script_id, state in self._scripts.items()
                     if state["saved_id"] == saved_id and state["status"] not in _STOPPED), None)

    def _group_changed(self, script_id, enabled):
        state = self._scripts.get(script_id)
        if state is None:
            return self.translations["scripts.group_unavailable"]
        state["spec"] = dataclasses.replace(state["spec"], enabled=enabled)
        self._on_added(self._worker, script_id)
        try:
            self._repository.update_script(state["saved_id"], enabled=enabled)
        except SQLAlchemyError as error:
            return self.translations["scripts.db_failed"].format(message=error)
        return None

    def _group_log(self, key, **params):
        self._log(f"{datetime.now().strftime('%H:%M:%S')} " + self.translations[key].format(**params))

    # ------------------------------------------------------------------
    # Hotkeys
    # ------------------------------------------------------------------
    def _hotkey_scripts(self, hotkey=None):
        """The ids of the scripts with a hotkey (``hotkey`` only): the active
        manual ones, and the repeating ones, paused or not (it resumes them)."""
        return [script_id for script_id, state in self._scripts.items()
                if state["spec"].hotkey
                and (state["spec"].enabled or state["spec"].mode == "repeat")
                and state["status"] not in _STOPPED
                and (hotkey is None or state["spec"].hotkey == hotkey)]

    def _update_hotkeys(self):
        """Listen for the hotkeys of the scripts, or stop when none has one."""
        wanted = {self._scripts[script_id]["spec"].hotkey
                  for script_id in self._hotkey_scripts()}
        wanted.update(group.hotkey for group in self._groups if group.hotkey)
        if self._pid is None or (not wanted and self._hotkeys is None):
            return
        if self._hotkeys is None:
            try:
                reader = open_reader()
            except OSError as error:
                reader = None
                self.status_label.setText(
                    self.translations["scripts.hotkeys_unavailable"].format(message=error))
            self._hotkeys = hotkeys.HotkeyListener({self._pid}, reader, self)
            self._hotkeys.triggered.connect(self._on_hotkey)
        self._hotkeys.set_hotkeys(sorted(wanted))

    def _on_hotkey(self, hotkey):
        if self._worker is None:
            return
        for group in self._groups:
            if group.hotkey == hotkey:
                self._group_runner.start(group)
                return
        for script_id in self._hotkey_scripts(hotkey):
            if (self._scripts[script_id]["status"] == "starting"
                    or self._group_runner.pending_script(script_id)):
                continue
            spec = self._scripts[script_id]["spec"]
            label = spec.label or f"#{script_id}"
            if spec.mode == "repeat":
                self._toggle_by_hotkey(script_id, spec, hotkey, label)
                continue
            self._log(f"{datetime.now().strftime('%H:%M:%S')} " + self.translations[
                "scripts.hotkey_pressed"].format(hotkey=hotkey, label=label))
            self._set_status(script_id, "running")
            self._hotkey_runs[script_id] = (label, spec.overlay_result, spec.overlay_duration_ms)
            self._worker.run_now(script_id)

    # ------------------------------------------------------------------
    # For other windows (e.g. the GAS attributes window)
    # ------------------------------------------------------------------
    def worker(self):
        """The script worker of the attached game, started if needed; None if detached."""
        if self._pid is None:
            return None
        return self._ensure_worker()

    def scripts_labelled(self, prefix):
        """``{script id: ScriptSpec}`` of the scripts whose label starts with ``prefix``."""
        return {script_id: state["spec"] for script_id, state in self._scripts.items()
                if state["spec"].label.startswith(prefix)}

    def put_script(self, spec, prefix):
        """Replace the script whose label starts with ``prefix`` by ``spec``,
        or add ``spec`` if there is none; its id (None when detached)."""
        for script_id in self.scripts_labelled(prefix):
            self._replace_spec(script_id, spec)
            # A replaced stopped script was dropped and added anew
            return next(iter(self.scripts_labelled(prefix)), None)
        return self.add_script(spec)

    def remove_script(self, script_id):
        """Stop and delete a script, also from the saved ones."""
        state = self._scripts.get(script_id)
        if state is None:
            return
        if state["saved_id"] is not None:
            self._store(self._repository.delete_script, state["saved_id"])
            self._groups = self._store(self._repository.list_groups, self._process_id) or []
        if self._worker is not None and state["status"] != "failed":
            self._worker.remove_script(script_id)
        self._drop_row(script_id)
        self._update_hotkeys()

    def _drop_row(self, script_id):
        row = self._row_of(script_id)
        if row is not None:
            self.table.removeRow(row)
        self._scripts.pop(script_id, None)
        self._hotkey_runs.pop(script_id, None)
        self.count_changed.emit(len(self._scripts))
        self._update_buttons()

    # ------------------------------------------------------------------
    # Worker signals
    # ------------------------------------------------------------------
    def _on_added(self, worker, script_id):
        if worker is not self._worker or script_id not in self._scripts:
            return
        enabled = self._scripts[script_id]["spec"].enabled
        self._set_status(script_id, "active" if enabled else "paused")

    def _on_removed(self, worker, script_id):
        if worker is self._worker:
            self._drop_row(script_id)

    def _on_failed(self, worker, script_id, message):
        if worker is not self._worker or script_id not in self._scripts:
            return
        message = message.splitlines()[0] if message else message
        self._report_hotkey_run(script_id, {"error": message or True})
        self._set_status(script_id, "failed", message)
        self.status_label.setText(self.translations["scripts.failed"].format(message=message))

    def _on_lookups_learned(self, worker, script_id, lookups):
        # Kept with the saved script: the next session finds them before the
        # first run (see ScriptSpec.lookups)
        state = self._scripts.get(script_id)
        if worker is not self._worker or state is None:
            return
        state["spec"] = dataclasses.replace(state["spec"], lookups=tuple(map(tuple, lookups)))
        if state["saved_id"] is not None:
            self._store(self._repository.update_script, state["saved_id"],
                        lookups=lookups_to_json(state["spec"].lookups) or "")

    def _on_ran(self, worker, script_id, run):
        state = self._scripts.get(script_id)
        if worker is not self._worker or state is None:
            return
        state["runs"] = run.get("runs", state["runs"] + 1)
        error = messages.describe(run["error"]) if run.get("error") else None
        label = state["spec"].label or f"#{script_id}"
        time = datetime.fromtimestamp(run.get("time", 0) / 1000).strftime("%H:%M:%S")
        thread = run.get("gameThread")
        if thread:
            key = "scripts.native_thread" if thread.get("main") else "scripts.native_thread_other"
            self._log(f"{time} " + self.translations[key].format(
                name=thread.get("name", "?"), thread=thread.get("thread", "?")))
        for entry in run.get("logs") or []:
            if isinstance(entry, dict):
                self._log(f"{time} {label}: {entry.get('text', '')}",
                          entry.get("targets"), label)
            else:
                self._log(f"{time} {label}: {entry}")
        if error:
            state["last"] = error.splitlines()[0]
            self._log(f"{time} {label}: {self.translations['scripts.log_error']} {error}")
        else:
            state["last"] = run.get("result") or "—"
            if run.get("result"):
                self._log(f"{time} {label}: = {run['result']}", run.get("target"), label)
        if run.get("groupRequest") is None:
            self._report_hotkey_run(script_id, run)
        self._show(script_id)
        if state["status"] == "running":
            self._set_status(script_id, "active" if state["spec"].enabled else "paused")

    def _toggle_by_hotkey(self, script_id, spec, hotkey, label):
        """Pause or resume a repeating script and save the change as the pause button does."""
        enabled = not spec.enabled
        self._replace_spec(script_id, dataclasses.replace(spec, enabled=enabled))
        key = "scripts.hotkey_resumed" if enabled else "scripts.hotkey_paused"
        self._log(f"{datetime.now().strftime('%H:%M:%S')} "
                  + self.translations[key].format(hotkey=hotkey, label=label))
        hotkeys.report_toggle(label, enabled, duration_ms=spec.overlay_duration_ms)

    def _report_hotkey_run(self, script_id, run):
        pending = self._hotkey_runs.pop(script_id, None)
        if pending is not None:
            label, overlay_result, duration_ms = pending
            hotkeys.report_run(label, run, overlay_result=overlay_result, duration_ms=duration_ms)

    def _on_worker_failed(self, worker, message):
        if worker is not self._worker:
            return
        self._worker = None
        self._stop_groups()
        for script_id in list(self._scripts):
            self._set_status(script_id, "failed", message)
        self.status_label.setText(self.translations["scripts.worker_failed"].format(
            message=message.splitlines()[0] if message else message))

    def _on_worker_finished(self, worker):
        """The worker ended (e.g. its session was ended in the sessions
        window): its scripts no longer run."""
        # Not our child any more: deleting the worker releases its slots, and
        # with them maybe the last reference to this panel; a panel without
        # a parent would then delete the worker a second time (PySide6).
        worker.setParent(None)
        worker.deleteLater()
        if worker is not self._worker:
            return
        self._worker = None
        self._stop_groups()
        tooltip = self.translations["scripts.disconnected_tooltip"]
        for script_id, state in self._scripts.items():
            if state["status"] != "failed":
                self._set_status(script_id, "disconnected", tooltip)
        if self._scripts:
            self.status_label.setText(tooltip)
