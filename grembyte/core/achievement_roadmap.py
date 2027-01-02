"""The Markdown checklist shared by the notes window and game import."""

import re
from dataclasses import dataclass

from grembyte.core.markdown import closes_fence, fence_opening

# Stable title in game_notes and export files, independent of the UI language.
ROADMAP_TITLE = "Achievement-Roadmap"
_TASK = re.compile(r"^[ \t]*[-+*][ \t]+\[([ xX])\][ \t]+(\S.*)")
_HEADING = re.compile(r"^#{1,6}\s+(.+)")
_SEPARATOR = re.compile(r" [–—-] (?![^\[\]]*\]\()")
_PREFIX = re.compile(r"^[*_~`\[]*([^\W\d_]+)\d+")
_ANCHOR = re.compile(r"""<a\s+(?:id|name)=["']([^"']+)["']\s*></a>""", re.IGNORECASE)


def categories(value):
    """Keep valid, case-insensitive prefix/label pairs from a saved or imported note."""
    if not isinstance(value, dict):
        return {}
    return {key.upper(): label.strip() for key, label in value.items()
            if isinstance(key, str) and key.isalpha() and isinstance(label, str) and label.strip()}


@dataclass(frozen=True)
class Achievement:
    """One task and the column of its check mark in the source line."""

    title: str
    hint: str
    unlocked: bool
    column: int

    @property
    def prefix(self):
        """The letters before a task number, also inside an emphasis or link."""
        match = _PREFIX.match(self.title)
        return match[1].upper() if match else ""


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


def anchor_name(line):
    """An explicit roadmap jump target on its own line."""
    match = _ANCHOR.fullmatch(line.strip())
    return match[1] if match else None


def heading_id(title):
    """A fragment identifier for a heading without an explicit target."""
    return re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", title.lower()).strip())


def roadmap_lines(text):
    """Keep source line numbers and leave examples inside code fences alone."""
    fence = None
    for line in text.split("\n"):
        if fence:
            if closes_fence(line, fence):
                fence = None
        elif opening := fence_opening(line):
            fence = opening[0]
        else:
            yield line, heading(line), achievement(line), anchor_name(line)
            continue
        yield line, None, None, None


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
    for line, title, task, _anchor in roadmap_lines(existing):
        if title:
            sections.append([])
            by_heading[title] = sections[-1]
        lines = sections[-1]
        if task:
            known.setdefault(task.title, (lines, len(lines), task))
        lines.append(line)
        seen.add(line.strip())

    section = ""
    for line, title, task, _anchor in roadmap_lines(imported):
        if title:
            section = line
            continue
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
