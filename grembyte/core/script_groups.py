"""Saved script groups and their sequential execution in the window and CLI."""

from collections import deque
from dataclasses import dataclass, replace

from PySide6.QtCore import QObject, Signal, Slot  # pylint: disable=import-error,no-name-in-module

from grembyte.core import hotkeys, messages, settings

ACTIONS = ("run", "enable", "disable", "toggle")
OVERLAY_MODES = ("summary", "state", "results")


@dataclass(frozen=True)
class ScriptGroup:
    """Steps refer to saved script ids, which survive edits and reattaching."""

    name: str
    steps: tuple[tuple[int, str], ...]
    hotkey: str = ""
    continue_on_error: bool = True
    id: int | None = None
    overlay_mode: str = "summary"
    overlay_duration_ms: int = settings.DEFAULT_OVERLAY_MS

    def __post_init__(self):
        if self.overlay_mode not in OVERLAY_MODES:
            object.__setattr__(self, "overlay_mode", "summary")
        duration = settings.overlay_duration(self.overlay_duration_ms)
        object.__setattr__(self, "overlay_duration_ms", duration)


@dataclass(frozen=True)
class StepResult:
    """Only keep the short display result, separate from the confirmed state."""

    label: str
    enabled: bool | None
    detail: str
    failed: bool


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
        self.results = []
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
        self.results.clear()

    def _advance(self):
        while self.queue:
            group = self.queue[0]
            if len(self.results) == len(group.steps):
                self._finish(group)
                continue
            saved_id, action = group.steps[len(self.results)]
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
                    self._result(label, None, enabled=enabled)
                    continue
                update = replace(spec, enabled=enabled)
            request = self.worker.group_step(script_id, update)
            self.pending = (request, script_id, label, update)
            return

    @Slot(int, object)
    def _completed(self, request, run):
        if not self.pending or self.pending[0] != request:
            return
        _, script_id, label, update = self.pending
        self.pending = None
        error = run.get("error")
        if not error and update is not None:
            error = self.changed(script_id, update.enabled)
        self._result(label, error, run.get("enabled"), hotkeys.result_text(run))
        self._advance()

    def _result(self, label, error, enabled=None, detail=""):
        group = self.queue[0]
        action = group.steps[len(self.results)][1]
        self.results.append(StepResult(label, None if error else enabled, detail, bool(error)))
        if error:
            self.log("scripts.group_failure", name=group.name, label=label,
                     message=messages.describe(error).splitlines()[0])
            if not group.continue_on_error:
                self._finish(group)
        else:
            self.log(f"scripts.group_done_{action}", name=group.name, label=label)

    def _finish(self, group):
        results, self.results = self.results, []
        count, total = sum(not step.failed for step in results), len(group.steps)
        self.queue.popleft()
        self.log("scripts.group_summary", name=group.name, count=count, total=total)
        hotkeys.report_group(group, results)
        self.finished.emit(group.id, count, total)
