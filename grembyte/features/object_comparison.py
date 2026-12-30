"""Compare bounded inspector reads by field path. Keep 64-bit numbers exact."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


def number(field):
    """The numeric part of an inspector value, including named enums."""
    if not field or not field.get("numeric"):
        return None
    try:
        value = Decimal(field["text"].partition(" ")[0])
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


@dataclass(frozen=True)
class Difference:
    """One path, present in either or both snapshots."""

    before: dict | None
    after: dict | None

    @property
    def field(self):
        return self.after or self.before

    @property
    def delta(self):
        a, b = number(self.before), number(self.after)
        return b - a if a is not None and b is not None else None

    @property
    def changed(self):
        if not self.before or not self.after:
            return True
        return self.before["text"] != self.after["text"]

    def matches(self, mode, numeric, amount):
        """Filter by change, direction and absolute difference."""
        if numeric and number(self.field) is None:
            return False
        if mode == "changed" and not self.changed:
            return False
        if mode == "unchanged" and self.changed:
            return False
        if mode in ("up", "down") or amount:
            delta = self.delta
            if delta is None or (mode == "up" and delta <= 0) or (mode == "down" and delta >= 0):
                return False
            if amount:
                try:
                    wanted = Decimal(amount.replace(",", "."))
                except InvalidOperation:
                    return False
                return wanted.is_finite() and delta.copy_abs() == wanted.copy_abs()
        return True


def compare(before, after):
    """Match by path and type, keeping even shadowed names distinct."""
    def indexed(snapshot):
        result = {}
        for field in snapshot["fields"]:
            key = field["name"], field["type"], field.get("static", False)
            index = 0
            while (key, index) in result:
                index += 1
            result[key, index] = field
        return result

    old, new = indexed(before), indexed(after)
    return [Difference(old.get(key), new.get(key)) for key in old | new]


def join_path(prefix, name):
    """A dotted field or an array subscript on its owner."""
    if not prefix or name.startswith("["):
        return prefix + name
    return f"{prefix}.{name}"


def path_options(path, fields):
    """Offer integer keys from the same element, most likely identifiers first."""
    path = re.sub(r"\._items(?=\[)", "", path)
    options = [path]
    for match in re.finditer(r"\[\d+\]", path):
        prefix = path[:match.end()] + "."
        for key in fields:
            name = re.sub(r"\._items(?=\[)", "", key["name"])
            if not name.startswith(prefix) or key.get("static"):
                continue
            member = name[len(prefix):]
            if not member or any(c in member for c in ".[]|=") or not member.lower().endswith("id"):
                continue
            text = key["text"].partition(" ")[0]
            if re.fullmatch(r"-?\d+", text):
                options.append(path[:match.start()] + f"[{member}={text}]" + path[match.end():])
    return options
