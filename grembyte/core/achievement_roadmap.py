"""The Markdown checklist shared by the notes window and game import."""

import re
from dataclasses import dataclass

# Stable title in game_notes and export files, independent of the UI language.
ROADMAP_TITLE = "Achievement-Roadmap"
_TASK = re.compile(r"^[ \t]*[-+*][ \t]+\[([ xX])\][ \t]+(\S.*)")
_HEADING = re.compile(r"^#{1,6}\s+(.+)")
_SEPARATOR = re.compile(" [–—-] ")


@dataclass(frozen=True)
class Achievement:
    """One task and the column of its check mark in the source line."""

    title: str
    hint: str
    unlocked: bool
    column: int


def achievement(line):
    """Read a single task line. The hint after a spaced dash is optional."""
    match = _TASK.match(line)
    if not match:
        return None
    parts = _SEPARATOR.split(match[2].strip(), maxsplit=1)
    hint = parts[1].strip() if len(parts) == 2 else ""
    return Achievement(parts[0].strip(), hint, match[1] != " ", match.start(1))


def heading(line):
    """Return the heading text of a roadmap section, or None."""
    match = _HEADING.match(line.strip())
    return match[1] if match else None


def merged_roadmap(existing, imported):
    """Keep local order and hints, take unlocks from either copy and add new tasks.

    New tasks go at the end of their section. Headings are for display only,
    so moving a task to another chapter does not affect its identity.
    Return None if there is no change, as for ordinary notes.
    """
    if not imported or not imported.strip() or imported == existing:
        return None
    if not existing.strip():
        return imported
    sections = [[]]
    by_heading = {"": sections[0]}
    known = {}
    seen = set()
    for line in existing.split("\n"):
        if title := heading(line):
            sections.append([])
            by_heading[title] = sections[-1]
        lines = sections[-1]
        task = achievement(line)
        if task:
            known.setdefault(task.title, (lines, len(lines), task))
        lines.append(line)
        seen.add(line.strip())

    section = ""
    for line in imported.splitlines():
        if heading(line):
            section = line
            continue
        task = achievement(line)
        if task and task.title in known:
            lines, index, local = known[task.title]
            if task.unlocked and not local.unlocked:
                text = lines[index]
                lines[index] = text[:local.column] + "x" + text[local.column + 1:]
            continue
        if not task and (not line.strip() or line.strip() in seen):
            continue
        title = heading(section) or ""
        if title not in by_heading:
            if sections[-1][-1].strip():
                sections[-1].append("")
            sections.append([section])
            by_heading[title] = sections[-1]
        lines = by_heading[title]
        index = len(lines)
        while index and not lines[index - 1].strip():
            index -= 1
        if task:
            known[task.title] = (lines, index, task)
        seen.add(line.strip())
        lines.insert(index, line)
    result = "\n".join(line for lines in sections for line in lines)
    return result if result != existing else None
