"""Spin boxes whose numbers keep the distance of the line edits beside them."""

from PySide6.QtWidgets import (  # pylint: disable=import-error,no-name-in-module
    QDoubleSpinBox,
    QSpinBox,
)

from grembyte.core.settings import DEFAULT_OVERLAY_MS, MAX_OVERLAY_MS, MIN_OVERLAY_MS

# The stylesheet's padding does not reach the text of a spin box: it stuck
# to the left border. This margin puts it where a QLineEdit with its 10px
# padding shows its text.
TEXT_MARGIN = 13


def _pad(spin_box):
    spin_box.lineEdit().setTextMargins(TEXT_MARGIN, 0, 0, 0)


class SpinBox(QSpinBox):
    """QSpinBox with its text indented like a line edit's."""

    def __init__(self, parent=None):
        super().__init__(parent)
        _pad(self)


class DoubleSpinBox(QDoubleSpinBox):
    """QDoubleSpinBox with its text indented like a line edit's."""

    def __init__(self, parent=None):
        super().__init__(parent)
        _pad(self)


def overlay_duration_box(translations, spec):
    """The same display duration control for scripts and groups."""
    box = DoubleSpinBox()
    box.setDecimals(1)
    box.setRange(MIN_OVERLAY_MS / 1000, MAX_OVERLAY_MS / 1000)
    box.setSingleStep(0.1)
    box.setSuffix(translations["scripts.seconds_suffix"])
    box.setValue((spec.overlay_duration_ms if spec else DEFAULT_OVERLAY_MS) / 1000)
    return box
