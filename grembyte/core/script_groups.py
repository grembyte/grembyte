"""Saved script groups and their sequential execution in the window and CLI."""

from collections import deque
from dataclasses import dataclass, replace

from PySide6.QtCore import QObject, Signal, Slot  # pylint: disable=import-error,no-name-in-module

from grembyte.core import hotkeys, messages

ACTIONS = ("run", "enable", "disable", "toggle")


@dataclass(frozen=True)
class ScriptGroup:
    """Steps refer to saved script ids, which survive edits and reattaching."""

    name: str
    steps: tuple[tuple[int, str], ...]
    hotkey: str = ""
    continue_on_error: bool = True
    id: int | None = None


class GroupRunner(QObject):
    """Serialize group requests on one worker. Only the matching reply advances a step.

    resolve(saved_id) returns (worker id, current spec) or None. After a successful
    schedule change, changed(worker id, enabled) updates the window/CLI and database.
    """

    finished = Signal(int, int, int)  # group id, successful, total

    def __init__(self, worker, resolve, changed, log):
        super().__init__()
        self.worker = worker
        self.resolve = resolve
        self.changed = changed
        self.log = log
        self.queue = deque()
        self.pending = None
        self.index = self.successes = 0
        worker.group_step_finished.connect(self._completed)

    def busy(self, group_id):
        return any(group.id == group_id for group in self.queue)

    def pending_script(self, script_id):
        """Do not let a second hotkey claim the result of a running group step."""
        return self.pending is not None and self.pending[1] == script_id

    def start(self, group):
        if self.busy(group.id):
            return
        self.queue.append(group)
        if len(self.queue) == 1:
            self._advance()

    def cancel(self):
        """Forget all requests when the game or its worker goes away."""
        self.queue.clear()
        self.pending = None
        self.index = self.successes = 0

    def _advance(self):
        while self.queue:
            group = self.queue[0]
            if self.index == len(group.steps):
                self._finish(group)
                continue
            saved_id, action = group.steps[self.index]
            found = self.resolve(saved_id)
            if found is None:
                self._result(f"#{saved_id}", messages.text("scripts.group_unavailable"))
                continue
            script_id, spec = found
            label = spec.label or f"#{saved_id}"
            update = None
            if action != "run":
                if action not in ACTIONS or spec.mode != "repeat":
                    self._result(label, messages.text("scripts.group_wrong_mode"))
                    continue
                enabled = not spec.enabled if action == "toggle" else action == "enable"
                if enabled == spec.enabled:
                    self._result(label, None)
                    continue
                update = replace(spec, enabled=enabled)
            request = self.worker.group_step(script_id, update)
            self.pending = (request, script_id, label, update)
            return

    @Slot(int, object)
    def _completed(self, request, error):
        if not self.pending or self.pending[0] != request:
            return
        _, script_id, label, update = self.pending
        self.pending = None
        if not error and update is not None:
            error = self.changed(script_id, update.enabled)
        self._result(label, error)
        self._advance()

    def _result(self, label, error):
        group = self.queue[0]
        action = group.steps[self.index][1]
        self.index += 1
        if error:
            self.log("scripts.group_failure", name=group.name, label=label,
                     message=messages.describe(error).splitlines()[0])
            if not group.continue_on_error:
                self._finish(group)
        else:
            self.successes += 1
            self.log(f"scripts.group_done_{action}", name=group.name, label=label)

    def _finish(self, group):
        count, total = self.successes, len(group.steps)
        self.queue.popleft()
        self.index = self.successes = 0
        self.log("scripts.group_summary", name=group.name, count=count, total=total)
        hotkeys.report_group(group.name, count, total)
        self.finished.emit(group.id, count, total)
