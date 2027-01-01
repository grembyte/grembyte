"""The shared status column for scripts, value hooks and method hooks."""

from PySide6.QtCore import QRectF, QSize, Qt  # pylint: disable=import-error,no-name-in-module
from PySide6.QtGui import QPainter  # pylint: disable=import-error,no-name-in-module
from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QCheckBox,
    QStyledItemDelegate,
    QTableWidgetItem,
)

from grembyte.ui.widgets.icons import theme_qcolor


class StatusSwitch(QCheckBox):
    """A two-state switch with the keyboard and accessibility support of a checkbox."""

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Mouse focus on a cell widget makes Qt select just its row, losing
        # the user's multi-selection. Tab and Space still operate the switch.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def sizeHint(self):
        return QSize(52, 24)

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        height = min(18, self.height() - 6, (self.width() - 6) / 2)
        if height <= 0:
            return
        x, y = self.width() / 2 - height, (self.height() - height) / 2
        track = QRectF(x, y, height * 2, height)
        if self.hasFocus() or self.underMouse():
            painter.setPen(theme_qcolor("accent_hover"))
            painter.drawRoundedRect(track.adjusted(-2, -2, 2, 2), height, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme_qcolor("success" if self.isChecked() else "handle"))
        painter.drawRoundedRect(track, height / 2, height / 2)
        painter.setBrush(theme_qcolor("white"))
        if self.isChecked():
            x += height
        painter.drawEllipse(QRectF(x + 2, y + 2, height - 4, height - 4))


class StatusColumn(QStyledItemDelegate):
    """Show a switch for active and paused rows, and text for other states."""

    def __init__(self, table, column, translations, area):
        super().__init__(table)
        self.column = column
        self.translations = translations
        self.area = area
        table.setItemDelegateForColumn(column, self)

    def initStyleOption(self, option, index):  # pylint: disable=invalid-name
        super().initStyleOption(option, index)
        # Keep the translated status in the model for copying and accessibility.
        if self.parent().cellWidget(index.row(), self.column) is not None:
            option.text = ""

    def set_status(self, row, status, color, enabled, name, on_click, tooltip=None):
        """Refresh a row without firing the switch when its state changes in code."""
        table = self.parent()
        item = table.item(row, self.column)
        if item is None:
            item = QTableWidgetItem()
            table.setItem(row, self.column, item)
        text = self.translations[f"{self.area}.status_{status}"]
        item.setText(text)
        item.setForeground(theme_qcolor(color))
        item.setToolTip(tooltip or text)
        switch = table.cellWidget(row, self.column)
        if status not in ("active", "paused"):
            if switch is not None:
                table.removeCellWidget(row, self.column)
            return
        if switch is None:
            switch = StatusSwitch()
            switch.clicked.connect(on_click)
            table.setCellWidget(row, self.column, switch)
        switch.setChecked(enabled)
        switch.setAccessibleName(name)
        action = "disable" if enabled else "enable"
        hint = self.translations[f"{self.area}.switch_{action}"]
        switch.setToolTip(f"{hint}\n{tooltip}" if tooltip else hint)
