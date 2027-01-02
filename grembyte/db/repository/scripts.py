"""Persistence of the scripts of known processes."""

from sqlalchemy import delete, select

from grembyte.core import hotkeys, messages
from grembyte.core.script_groups import ACTIONS, ScriptGroup
from grembyte.core.settings import DEFAULT_OVERLAY_MS
from grembyte.db.engine import SESSION_LOCAL
from grembyte.db.models import GameScript, ScriptGroupRecord, ScriptGroupStep


def store_group(session, process_id, group):
    """Write a group, checking that every step belongs to this process."""
    record = (session.get(ScriptGroupRecord, group.id) if group.id is not None
              else ScriptGroupRecord(process_id=process_id))
    if record is None or record.process_id != process_id:
        raise messages.LocalizedValueError("scripts.group_unavailable")
    if not group.name.strip() or not group.steps:
        raise messages.LocalizedValueError("scripts.group_incomplete")
    modes = dict(session.execute(select(GameScript.id, GameScript.mode)
                                 .where(GameScript.process_id == process_id)).all())
    for script_id, action in group.steps:
        if script_id not in modes:
            raise messages.LocalizedValueError("scripts.group_unavailable")
        if action not in ACTIONS or (action != "run" and modes[script_id] != "repeat"):
            raise messages.LocalizedValueError("scripts.group_wrong_mode")
    record.name = group.name.strip()
    record.hotkey = hotkeys.normalized(group.hotkey) or None
    record.continue_on_error = group.continue_on_error
    record.overlay_mode = group.overlay_mode
    record.overlay_duration_ms = group.overlay_duration_ms
    record.steps = [ScriptGroupStep(position=index, script_id=script_id, action=action)
                    for index, (script_id, action) in enumerate(group.steps)]
    session.add(record)
    return record


class ScriptRepository:
    """Create, list, change and delete the saved scripts of a process."""

    def __init__(self, session_factory=SESSION_LOCAL):
        self._sessions = session_factory

    def list_scripts(self, process_id):
        """Return the saved scripts of a process in creation order."""
        with self._sessions() as session:
            return list(session.scalars(
                select(GameScript).where(GameScript.process_id == process_id)
                .order_by(GameScript.id)
            ))

    def add_script(self, process_id, *, label, source, mode, seconds, enabled=True,
                   params=None, hotkey=None, lookups=None, overlay_result=False,
                   overlay_duration_ms=DEFAULT_OVERLAY_MS):
        # pylint: disable=too-many-arguments
        """Save a script and return its id."""
        with self._sessions() as session:
            script = GameScript(process_id=process_id, label=label, source=source, mode=mode,
                                seconds=seconds, enabled=enabled, params=params,
                                hotkey=hotkey or None, lookups=lookups or None,
                                overlay_result=overlay_result, overlay_duration_ms=overlay_duration_ms)
            session.add(script)
            session.commit()
            return script.id

    def update_script(self, script_id, *, label=None, source=None, mode=None, seconds=None,
                      enabled=None, params=None, last_args=None, hotkey=None, lookups=None,
                      overlay_result=None, overlay_duration_ms=None):
        # pylint: disable=too-many-arguments
        """Change the given fields of a saved script; ``None`` keeps a field
        (``params=""`` removes the parameters, ``hotkey=""`` the hotkey).
        New code drops the lookups learned from the old (unless given)."""
        with self._sessions() as session:
            script = session.get(GameScript, script_id)
            if script is None:
                return
            if source is not None and source != script.source and lookups is None:
                lookups = ""
            for name, value in (("label", label), ("source", source), ("mode", mode),
                                ("seconds", seconds), ("enabled", enabled),
                                ("overlay_result", overlay_result),
                                ("overlay_duration_ms", overlay_duration_ms)):
                if value is not None:
                    setattr(script, name, value)
            for name, value in (("params", params), ("last_args", last_args),
                                ("hotkey", hotkey), ("lookups", lookups)):
                if value is not None:
                    setattr(script, name, value or None)
            session.commit()

    def delete_script(self, script_id):
        """Delete a saved script."""
        with self._sessions() as session:
            script = session.get(GameScript, script_id)
            if script is not None:
                session.delete(script)
                session.flush()
                session.execute(delete(ScriptGroupRecord).where(
                    ScriptGroupRecord.process_id == script.process_id,
                    ~ScriptGroupRecord.steps.any()))
                session.commit()

    def list_groups(self, process_id):
        """Return groups with steps in the order chosen in the editor."""
        with self._sessions() as session:
            records = session.scalars(select(ScriptGroupRecord).where(
                ScriptGroupRecord.process_id == process_id).order_by(ScriptGroupRecord.id))
            return [ScriptGroup(row.name, tuple((s.script_id, s.action) for s in row.steps),
                                row.hotkey or "", row.continue_on_error, row.id,
                                row.overlay_mode, row.overlay_duration_ms)
                    for row in records]

    def save_group(self, process_id, group):
        """Create or edit a group, returning its saved id."""
        with self._sessions() as session:
            record = store_group(session, process_id, group)
            session.commit()
            return record.id

    def delete_group(self, process_id, group_id):
        """Delete a group and its steps, keeping the scripts."""
        with self._sessions() as session:
            session.execute(delete(ScriptGroupRecord).where(
                ScriptGroupRecord.process_id == process_id, ScriptGroupRecord.id == group_id))
            session.commit()
