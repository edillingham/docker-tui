"""Curses rendering and mouse hit regions."""

import curses

from .docker import CONTEXTS, STACKS, VIEWS
from .formatting import copy_confirmation, display


def draw(dashboard):
    screen = dashboard.screen
    screen.erase()
    height, width = screen.getmaxyx()
    dashboard.mouse_targets.clear()

    def put(y, x, value, style=0, limit=None):
        available = width - x - 1
        if 0 <= y < height and available > 0:
            size = available if limit is None else min(available, limit)
            try:
                screen.addnstr(y, x, display(value), size, style)
            except curses.error:
                pass

    accent = curses.color_pair(1) or curses.A_BOLD
    selected = curses.color_pair(2) if curses.has_colors() else curses.A_REVERSE

    def draw_copy_status():
        if dashboard.copied_value is None:
            return width - 1
        x, confirmation = copy_confirmation(dashboard.copied_value, width - 1)
        put(height - 1, x, confirmation, accent)
        return x

    put(0, 1, " DOCKER  /  DASHBOARD ", accent | curses.A_BOLD)
    if dashboard.viewer:
        title, lines, _ = dashboard.viewer
        put(2, 2, title, curses.A_BOLD)
        visible = lines[dashboard.viewer_top:dashboard.viewer_top + max(0, height - 6)]
        for index, line in enumerate(visible, dashboard.viewer_top):
            style = selected if dashboard.detail_selection and dashboard.detail_selection[0] == index else 0
            put(4 + index - dashboard.viewer_top, 2, line.expandtabs(4)[dashboard.viewer_left:], style)
        put(height - 2, 2, "Click Select  c Copy  End Bottom  Esc Back", accent)
        draw_copy_status()
        dashboard.mouse_targets.append((height - 2, 2, width - 1, "key", "\x1b"))
        screen.refresh()
        return
    if height < 12 or width < 50:
        put(2, 1, "Resize terminal to at least 50 × 12")
        put(3, 1, "q Quit")
        screen.refresh()
        return

    rows = dashboard.visible_rows()
    sidebar = width >= 82 and height >= 14
    left = 22 if sidebar else 2
    if sidebar:
        put(3, 2, "RESOURCES", curses.A_DIM)
        for index, view in enumerate(VIEWS):
            put(5 + index, 2, f" {index + 1}  {view.title:<13}", selected if index == dashboard.tab else 0)
            dashboard.mouse_targets.append((5 + index, 2, 19, "tab", index))
        for y in range(2, height - 3):
            put(y, 19, "│", curses.A_DIM)
    else:
        x = 2
        labels = ("Ctrs", "Images", "Vols", "Nets", "Ctx", "Stacks")
        for index, label in enumerate(labels):
            item = f"{index + 1} {label}"
            put(2, x, item, selected if index == dashboard.tab else accent)
            dashboard.mouse_targets.append((2, x, x + len(item), "tab", index))
            x += len(item) + 1

    connectivity = " • Docker unavailable" if dashboard.error else ""
    put(3, left, f"{dashboard.view.title}  /  {len(rows)}   •   {dashboard.context_label}{connectivity}", curses.A_BOLD)
    if dashboard.filter:
        put(4, left, f"Filter: {dashboard.filter}", accent)

    available = width - left - 2
    columns = dashboard.view.columns
    gaps = 2 * (len(columns) - 1)
    total = sum(size for _, _, size in columns)
    widths = [min(size, max(1, (available - gaps) * size // total)) for _, _, size in columns]
    widths[-1] += max(0, available - gaps - sum(widths))

    def line(values):
        return "  ".join(display(value)[:size].ljust(size) for value, size in zip(values, widths))

    put(5, left, line(label for label, _, _ in columns), accent | curses.A_BOLD)
    page = height - 8
    dashboard.cursor = min(dashboard.cursor, max(0, len(rows) - 1))
    dashboard.offset = max(0, min(max(dashboard.cursor - page + 1, min(dashboard.offset, dashboard.cursor)), len(rows) - page))
    for index, row in enumerate(rows[dashboard.offset:dashboard.offset + page], dashboard.offset):
        active_context = dashboard.view is CONTEXTS and (
            dashboard.context == row.get("Name") if dashboard.context else row.get("Current")
        )
        y = 6 + index - dashboard.offset
        x = left
        for column, ((_, field, _), size) in enumerate(zip(columns, widths)):
            value = f"✓ {row.get('Name', '')}" if active_context and field == "Name" else row.get(field, "")
            style = selected if index == dashboard.cursor else 0
            if index == dashboard.cursor and column == dashboard.column:
                style |= curses.A_UNDERLINE | curses.A_BOLD
            put(y, x, display(value)[:size].ljust(size), style)
            dashboard.mouse_targets.append((y, x, x + size, "cell", (index, column)))
            x += size + 2
        dashboard.mouse_targets.append((y, left, width - 1, "row", index))
    if not rows:
        message = (dashboard.error.splitlines()[0] + "  [Enter for details]" if dashboard.error
                   else "Loading…" if dashboard.refresh_job and not dashboard.rows
                   else "No matches" if dashboard.filter else f"No {dashboard.view.title.lower()} found")
        put(7, left, message)

    if dashboard.prompt:
        label, _, value, instructions = dashboard.prompt
        put(height - 2, 2, f"{label}  ›  {value[-max(1, width - len(label) - 10):]}▏", accent)
        put(height - 1, 2, instructions)
    else:
        extras = {1: "p Pull  u Run  ", 2: "n Create  ", 3: "n Create  ", 5: "n Deploy  "}.get(dashboard.tab, "")
        actions = "  ".join(f"{key} {title}" for key, title, _ in dashboard.view.actions)
        enter = "Switch" if dashboard.view is CONTEXTS else "Containers" if dashboard.view is STACKS else "Inspect"
        put(height - 2, 2, f"{extras}{actions}  Enter {enter}".lstrip(), accent)
        status_x = draw_copy_status()
        if status_x > 3:
            put(height - 1, 2, "1–6 Views  c Copy  / Filter  r Refresh  ? Help  q Quit",
                curses.A_DIM, status_x - 3)
        if dashboard.status:
            put(0, 25, dashboard.status, accent)
    screen.refresh()
