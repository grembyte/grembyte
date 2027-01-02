"""Persistence of the notes the user keeps per saved process (see GameNote)."""

import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select

from grembyte.core.achievement_roadmap import ROADMAP_TITLE, categories
from grembyte.db.engine import SESSION_LOCAL
from grembyte.db.models import GameNote

# Put between a note's text and a text merged into it by an import
MERGE_SEPARATOR = "\n\n---\n\n"
# The separator as it may look after editing; a rule the user wrote looks the same
_SECTION_BREAK = re.compile(r"\n[ \t]*\n {0,3}---[ \t]*\n(?:[ \t]*\n)+")
# The characters around a note's text that do not count: SQL's trim() takes
# the same, so that the notes counted (game_export) are the notes exported
BLANK = " \t\n\r"


@dataclass(frozen=True)
class Note:
    """A saved note: its id, title, Markdown text and when it last changed."""

    note_id: int
    title: str
    body: str
    updated_at: datetime | None = None
    roadmap_categories: dict = field(default_factory=dict)


def _note(record):
    return Note(record.id, record.title, record.body, record.updated_at,
                categories(record.roadmap_categories))


def _process_notes(process_id):
    return select(GameNote).where(GameNote.process_id == process_id).order_by(GameNote.id)


def _separate(notes):
    """Keep the roadmap out of the regular editor, even if imported first."""
    regular = [note for note in notes if note.title != ROADMAP_TITLE]
    roadmap = next((note for note in notes if note.title == ROADMAP_TITLE), None)
    return regular, roadmap


def _sections(text):
    return [section.strip(BLANK) for section in _SECTION_BREAK.split(text)]


def merged_text(existing, imported):
    """Append the sections of ``imported`` that ``existing`` does not hold.

    Sections are the parts between merge separators (or rules looking the
    same), so a note merged back from another computer only adds what is new
    there. Returns None when nothing changes. Nothing of ``existing`` is dropped.
    """
    imported = (imported or "").strip(BLANK)
    existing = existing or ""
    if not imported:
        return None
    if not existing.strip(BLANK):
        return imported
    known = set(_sections(existing))
    new = []
    for section in _sections(imported):
        if section and section not in known:
            known.add(section)
            new.append(section)
    if not new:
        return None
    return existing.rstrip(BLANK) + MERGE_SEPARATOR + MERGE_SEPARATOR.join(new)


class NoteRepository:
    """Read and save the notes of a process."""

    def __init__(self, session_factory=SESSION_LOCAL):
        self._sessions = session_factory

    def list_notes(self, process_id):
        """The notes (Note) of a process, oldest first."""
        with self._sessions() as session:
            return [_note(record) for record in session.scalars(_process_notes(process_id))]

    def window_notes(self, process_id):
        """The oldest regular note and the roadmap, either of which may be absent."""
        regular, roadmap = _separate(self.list_notes(process_id))
        return regular[0] if regular else None, roadmap

    def first_note(self, process_id):
        """The oldest regular note of a process, or None."""
        return self.window_notes(process_id)[0]

    def save_first_note(self, process_id, body):
        """Save the oldest regular note without changing the roadmap."""
        return self.save_notes(process_id, body=body)

    def save_notes(self, process_id, body=None, roadmap=None, roadmap_categories=None):
        """Save both notes atomically. None leaves the corresponding note alone."""
        with self._sessions() as session:
            regular, checklist = _separate(session.scalars(_process_notes(process_id)).all())
            record = regular[0] if regular else None
            if body is not None:
                # Keep an empty first note if another regular note would take its place.
                record = _save_note(session, process_id, record, "", body, keep=len(regular) > 1)
            if roadmap is not None:
                checklist = _save_note(session, process_id, checklist, ROADMAP_TITLE, roadmap)
            if checklist is not None and roadmap_categories is not None:
                checklist.roadmap_categories = categories(roadmap_categories) or None
            session.commit()
            return _note(record) if record is not None else None


def _save_note(session, process_id, record, title, body, keep=False):
    if not body.strip(BLANK):
        if record is not None:
            if keep:
                record.body = ""
            else:
                session.delete(record)
        return None
    if record is None:
        record = GameNote(process_id=process_id, title=title, body=body)
        session.add(record)
    elif record.body != body:
        record.body = body
    return record
