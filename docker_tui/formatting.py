"""Display text, clipboard previews, and detail value parsing."""

import json
import re
import unicodedata


def display(value):
    return "".join(char if char.isprintable() else " " for char in str(value))


def copy_confirmation(value, width):
    prefix = "copied '"
    suffix = "' to clipboard"
    preview = display(value)
    cell_widths = [
        0 if unicodedata.combining(char) else
        2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        for char in preview
    ]
    available = width - len(prefix) - len(suffix)
    used = sum(cell_widths)
    if used > available:
        limit = max(0, available - 3)
        used = end = 0
        for size in cell_widths:
            if used + size > limit:
                break
            used += size
            end += 1
        preview = preview[:end] + "..."
        used += 3
    message = f"{prefix}{preview}{suffix}"
    return max(0, available - used), message


def detail_value(lines, row, column, layout):
    line = lines[row]
    if column >= len(line) or not line.strip():
        return None
    if layout == "table":
        for cell in re.finditer(r"\S+(?: \S+)*", line):
            if cell.start() <= column < cell.end():
                return cell.group()
        return None
    if layout == "json":
        field = re.match(r'\s*"(?:[^"\\]|\\.)*"\s*:\s*', line)
        if not field and line.strip() in ("[", "{"):
            return None
        source = "\n".join((line[field.end():] if field else line.lstrip(), *lines[row + 1:]))
        try:
            value, end = json.JSONDecoder().raw_decode(source)
            return value if isinstance(value, str) else source[:end]
        except ValueError:
            return None
    return line.strip()
