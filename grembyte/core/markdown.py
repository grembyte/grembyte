"""Markdown code fences shared by the editor, preview and roadmap."""

import re

# A fence and its info string; after backticks the info string has none (CommonMark)
_MD_FENCE_OPEN = re.compile(r" {0,3}(?:(`{3,})([^`]*)|(~{3,})(.*))$")
_MD_INFO_LANGUAGE = re.compile(r"[\w+#.-]*")


def fence_opening(text):
    """``(fence, language)`` if the line ``text`` opens a fenced code block
    (fence like ```` ``` ```` or ``~~~``, language the first word of the info
    string), else None."""
    match = _MD_FENCE_OPEN.match(text)
    if match is None:
        return None
    fence, info = (match.group(1), match.group(2)) if match.group(1) else (
        match.group(3), match.group(4))
    return fence, _MD_INFO_LANGUAGE.match(info.strip()).group()


def closes_fence(text, fence):
    """Whether the line ``text`` closes a code block opened by ``fence``: the
    same character, at least as many times, nothing else."""
    stripped = text.rstrip(" \t")
    indent = len(stripped) - len(stripped.lstrip(" "))
    marks = stripped[indent:]
    return (indent <= 3 and len(marks) >= len(fence)
            and marks == fence[0] * len(marks))
