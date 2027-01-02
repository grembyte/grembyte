"""Hotkeys that run a script while the game has the focus.

A hotkey is written as Qt's QKeySequence writes it in portable text,
``Ctrl+Shift+G``: modifiers (Ctrl, Shift, Alt, Meta) and one key (KEYS).
HotkeyListener asks the keyboard state of the system (see
grembyte.platform.keyboard) a few dozen times a second and reports a hotkey
when its key goes down while its modifiers, and no others, are held, and a
window of the game has the focus. The game gets the keys as well: Grembyte
only reads them.
"""

import json
import string
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal  # pylint: disable=import-error,no-name-in-module

from grembyte.core import logs, messages, settings, sounds
from grembyte.platform import kde

# The modifiers in the order Qt writes them
MODIFIERS = ("ctrl", "shift", "alt", "meta")
_MODIFIER_NAMES = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "meta": "Meta"}
# The keys a hotkey can have, as Qt names them
KEYS = (tuple(string.ascii_uppercase) + tuple(string.digits)
        + tuple(f"F{number}" for number in range(1, 13))
        + ("Ins", "Del", "Home", "End", "PgUp", "PgDown", "Pause", "Space"))
_KEYS = {key.lower(): key for key in KEYS}
# How often the keyboard is read
POLL_MS = 30
# Leave room for the status on each overlay line.
MAX_LABEL = 32
MAX_RESULT = 120


def result_text(run):
    """Keep JSON quotes and escapes in the log only. A result occupies one line."""
    result = run.get("result")
    if run.get("error") or result is None:
        return ""
    if run.get("resultIsString"):
        result = json.loads(result)
    elif result in ("true", "false", "undefined"):
        return ""
    return _single_line(str(result), MAX_RESULT)


def report_run(label, run, *, overlay_result=False, duration_ms=settings.DEFAULT_OVERLAY_MS):
    """Give feedback once a manual script started by its hotkey has run."""
    result = run.get("result")
    outcome = sounds.feedback(result, run.get("error"))
    status = "failed" if outcome == sounds.ERROR else outcome
    text = messages.text(f"scripts.status_{status}")
    if overlay_result and outcome != sounds.ERROR and run.get("resultIsString"):
        text = result_text(run) or text
    _feedback(label, outcome, text, duration_ms)


def report_toggle(label, enabled, *, duration_ms=settings.DEFAULT_OVERLAY_MS):
    """Give feedback when a hotkey resumed or paused a repeating script."""
    status = messages.text("scripts.status_resumed" if enabled else "scripts.status_paused")
    _feedback(label, sounds.ON if enabled else sounds.OFF, status, duration_ms)


def _group_state(results, skipped):
    """Count only confirmed states from this run. A successful call can be a no-op."""
    on = sum(step.enabled is True for step in results)
    off = sum(step.enabled is False for step in results)
    failed = sum(step.failed for step in results)
    unknown = len(results) - on - off - failed
    total = len(results) + skipped
    if on == total or off == total:
        state = "on" if on else "off"
        title = messages.text(f"scripts.status_{state}")
        detail = messages.text(f"scripts.group_all_{state}", total=total)
        return f"{title}\n{detail}", "success" if on else "danger"
    title = messages.text("scripts.group_incomplete_state" if failed or skipped or unknown
                          else "scripts.group_mixed")
    counts = (("on", on), ("off", off), ("unknown", unknown), ("failed", failed),
              ("skipped", skipped))
    detail = " · ".join(messages.text(f"scripts.group_num_{key}", count=n)
                        for key, n in counts if n)
    return f"{title}\n{detail}", "warning"


def _step_line(step):
    if step.failed:
        detail = messages.text("scripts.status_failed")
    elif step.detail:
        detail = step.detail
    elif step.enabled is not None:
        detail = messages.text("scripts.status_on" if step.enabled else "scripts.status_off")
    else:
        detail = messages.text("scripts.status_success")
    return messages.text("scripts.hotkey_overlay", label=_single_line(step.label, MAX_LABEL),
                         status=detail)


def report_group(group, results):
    """One sound and overlay after the whole group, including an early stop."""
    total = len(group.steps)
    count = sum(not step.failed for step in results)
    sound = sounds.SUCCESS if count == total else sounds.ERROR
    status = messages.text("scripts.group_count", count=count, total=total)
    tone = None
    if group.overlay_mode == "state":
        status, tone = _group_state(results, total - len(results))
    elif group.overlay_mode == "results":
        status = "\n".join([status, *(_step_line(step) for step in results)])
    _feedback(group.name, sound, status, group.overlay_duration_ms, tone)


def _single_line(text, limit):
    text = " ".join(text.replace("\0", " ").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _feedback(label, sound, status, duration_ms=settings.DEFAULT_OVERLAY_MS, tone=None):
    if settings.get("hotkey_sounds"):
        sounds.play(sound)
    if settings.get("hotkey_overlay"):
        text = messages.text("scripts.hotkey_overlay", label=_single_line(label, MAX_LABEL),
                             status=status)
        position = settings.get("hotkey_overlay_position")
        if tone:
            kde.show_osd(text, position, duration_ms, tone)
        else:
            kde.show_osd(text, position, duration_ms)


@dataclass(frozen=True)
class Hotkey:
    """A key with the modifiers that have to be held with it."""

    key: str
    modifiers: frozenset = frozenset()

    def text(self):
        """As Qt writes it: ``Ctrl+Shift+G``."""
        return "+".join([_MODIFIER_NAMES[name] for name in MODIFIERS if name in self.modifiers]
                        + [self.key])


def parse(text):
    """The Hotkey of ``text`` (``Ctrl+Shift+G``); LocalizedValueError if it is none."""
    words = [word.strip() for word in (text or "").split("+")]
    if not words or not all(words):
        raise messages.LocalizedValueError("error.hotkeys.invalid", text=text)
    modifiers = set()
    for word in words[:-1]:
        name = word.lower().replace("control", "ctrl")
        if name not in MODIFIERS:
            raise messages.LocalizedValueError("error.hotkeys.invalid", text=text)
        modifiers.add(name)
    key = _KEYS.get(words[-1].lower())
    if key is None:
        raise messages.LocalizedValueError("error.hotkeys.key", name=words[-1])
    return Hotkey(key, frozenset(modifiers))


def normalized(text):
    """``text`` as parse reads it and Qt writes it, or "" for no hotkey."""
    return parse(text).text() if (text or "").strip() else ""


class HotkeyListener(QObject):
    """Report the hotkeys pressed while a window of the processes ``pids`` has the focus.

    ``reader`` reads the keyboard (grembyte.platform.keyboard.open_reader);
    without one the listener reports nothing (``available`` is False).
    """

    # the hotkey as Hotkey.text() writes it
    triggered = Signal(str)

    def __init__(self, pids, reader, parent=None, interval_ms=POLL_MS):
        super().__init__(parent)
        self.pids = set(pids)
        self.reader = reader
        self._hotkeys = {}
        # hotkeys whose keys are held: they do not fire again until let go;
        # None until the keyboard was read (keys held then do not count)
        self._held = None
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.poll)

    @property
    def available(self):
        return self.reader is not None

    def set_hotkeys(self, texts):
        """Listen for these hotkeys (texts parse reads); none stops listening."""
        self._hotkeys = {}
        for text in texts:
            hotkey = parse(text)
            self._hotkeys[hotkey.text()] = hotkey
        # Keys held while the hotkeys change do not count as pressed
        self._held = None
        if self._hotkeys and self.reader is not None:
            self._timer.start()
        else:
            self._timer.stop()

    def poll(self):
        """Read the keyboard once and report the hotkeys that went down."""
        if not self._hotkeys or self.reader is None:
            return
        try:
            focused = self.reader.focused_pid()
            if focused is not None and focused not in self.pids:
                # Keys held while the focus comes back do not count as pressed
                self._held = None
                return
            names = set(MODIFIERS)
            names.update(hotkey.key for hotkey in self._hotkeys.values())
            down = self.reader.pressed(names)
        except OSError as error:
            logs.log.warning("hotkeys: cannot read the keyboard: %s", error)
            self.close()
            return
        modifiers = down & set(MODIFIERS)
        active = {text for text, hotkey in self._hotkeys.items()
                  if hotkey.key in down and modifiers == hotkey.modifiers}
        held, self._held = self._held, active
        if held is None:
            return
        for text in self._hotkeys:
            if text in active and text not in held:
                self.triggered.emit(text)

    def close(self):
        """Stop listening and let go of the keyboard."""
        self._timer.stop()
        reader, self.reader = self.reader, None
        if reader is not None:
            reader.close()
