"""Dashboard state, input handling, and terminal event loop."""

import curses
import os
import time
from concurrent.futures import ThreadPoolExecutor

from .clipboard import copy_to_clipboard
from .docker import CONTEXTS, STACKS, VIEWS, CommandOutput, docker, inventory
from .formatting import detail_value
from .render import draw as draw_dashboard


class Dashboard:
    def __init__(self, screen, worker):
        self.screen = screen
        self.worker = worker
        self.tab = 0
        self.context = None
        self.context_label = os.environ.get("DOCKER_CONTEXT") or os.environ.get("DOCKER_HOST") or "CLI default"
        self.rows = []
        self.cursor = self.offset = 0
        self.column = 0
        self.filter = ""
        self.status = ""
        self.error = ""
        self.refresh_job = None
        self.refresh_at = 0
        self.action_job = None
        self.prompt = None
        self.viewer = None
        self.viewer_top = self.viewer_left = 0
        self.detail_selection = None
        self.copied_value = None
        self.mouse_targets = []

    @property
    def view(self):
        return VIEWS[self.tab]

    def visible_rows(self):
        query = self.filter.casefold()
        return [row for row in self.rows if any(
            query in str(value).casefold() for value in row.values())]

    def switch(self, tab):
        self.tab = tab % len(VIEWS)
        self.rows = []
        self.filter = self.error = ""
        self.cursor = self.offset = 0
        self.column = 0
        self.copied_value = None
        self.refresh_at = 0

    def row_key(self, row):
        if self.view is VIEWS[1]:
            return row["ID"], row.get("Repository"), row.get("Tag")
        return row[self.view.identity]

    def poll(self):
        key = self.context, self.tab
        now = time.monotonic()
        if self.refresh_job:
            request_key, future = self.refresh_job
            if future.done():
                self.refresh_job = None
                if request_key == key:
                    previous = self.visible_rows()
                    selected = self.row_key(previous[self.cursor]) if self.cursor < len(previous) else None
                    try:
                        self.rows = future.result()
                        self.error = ""
                        self.cursor = next((i for i, row in enumerate(self.visible_rows())
                                            if self.row_key(row) == selected), self.cursor)
                    except (RuntimeError, ValueError) as error:
                        self.rows = []
                        self.error = str(error)
                    self.refresh_at = now + 5
        if self.action_job:
            self.poll_action()
        if not self.refresh_job and now >= self.refresh_at:
            self.refresh_job = key, self.worker.submit(inventory, self.context, self.view)

    def poll_action(self):
        title, show_output, layout, progress, future = self.action_job
        finished = future.done()
        showing_progress = progress is not None and self.viewer and self.viewer[1] is progress.lines
        follow = showing_progress and self.viewer_top >= self.viewer_bottom()
        if progress is not None:
            progress.update(finished)
            if follow:
                self.viewer_top = self.viewer_bottom()
        if not finished:
            return

        self.action_job = None
        try:
            output, stderr = future.result()
            self.status = f"{title} completed"
            if show_output:
                body = "\n".join(part.rstrip() for part in (output, stderr) if part)
                self.open_viewer(title, body, layout)
            self.refresh_at = 0
        except RuntimeError as error:
            self.status = f"{title} failed"
            if progress is None:
                self.open_viewer(self.status, str(error))
            else:
                progress.lines.append(str(error))
                if not showing_progress:
                    self.show_progress(progress)
        if showing_progress:
            self.viewer = self.status, progress.lines, None
            if follow:
                self.viewer_top = self.viewer_bottom()

    def viewer_bottom(self):
        page = max(1, self.screen.getmaxyx()[0] - 6)
        return max(0, len(self.viewer[1]) - page)

    def show_progress(self, progress):
        self.show_viewer(self.status, progress.lines)
        self.viewer_top = self.viewer_bottom()

    def open_viewer(self, title, body, layout=None):
        self.show_viewer(title, (body or "(no output)").split("\n"), layout)

    def show_viewer(self, title, lines, layout=None):
        self.viewer = title, lines, layout
        self.viewer_top = self.viewer_left = 0
        self.detail_selection = None
        self.copied_value = None

    def copy_value(self, value):
        copy_to_clipboard(value)
        self.copied_value = value

    def action(self, title, command, show_output=False, layout=None, *, timeout=60, live=False):
        progress = CommandOutput() if live else None
        self.status = f"{title} in progress…"
        future = self.worker.submit(docker, self.context, *command, timeout=timeout,
                                    output=progress.file if progress is not None else None)
        self.action_job = title, show_output, layout, progress, future
        if progress is not None:
            self.show_progress(progress)

    def ask(self, label, callback, value="", *, instructions="Enter Submit   Esc Cancel"):
        self.prompt = [label, callback, value, instructions]

    def confirm_removal(self, title, command):
        def submit(answer):
            if answer == "yes":
                self.action(title, command)

        self.ask(f"{title}?", submit, instructions="Type yes and press Enter   Esc Cancel")

    def stack_action(self, key, row):
        name = row["Name"]
        if key == "\n":
            self.action(f"Containers in {name}", (
                "ps", "-a", "--filter", f"label=com.docker.compose.project={name}",
                "--format", "table {{.Names}}\t{{.Status}}\t{{.Image}}\t{{.Ports}}",
            ), True, "table")
            return
        for shortcut, title, command in STACKS.actions:
            if key != shortcut:
                continue
            files = row.get("ConfigFiles", "")
            paths = files.split(",") if files else []
            if not paths or not all(os.path.isfile(path) for path in paths):
                self.open_viewer("Compose files unavailable",
                                 f"Project {name} requires its Compose files on this machine.\n\n{files}")
                return
            config = tuple(arg for path in paths for arg in ("--file", path))
            compose = ("compose", "--project-name", name, *config)
            if key == "d":
                self.confirm_removal(f"{title} stack {name}", (*compose, "--profile", "*", *command))
            elif key == "b":
                rebuild = (*compose, "--profile", "*", "--ansi", "never", "--progress", "plain", *command)
                self.action(f"{title} stack {name}", rebuild, timeout=1800, live=True)
            else:
                self.action(f"{title} {name}", (*compose, *command), key == "l")
            return

    def deploy_stack(self, value):
        if not value:
            return
        path = os.path.abspath(os.path.expanduser(value))
        if not os.path.isfile(path):
            self.open_viewer("Compose file unavailable", path)
            return
        self.action(f"Deploy {os.path.basename(path)}",
                    ("compose", "--file", path, "up", "--detach"))

    def selected_action(self, key):
        rows = self.visible_rows()
        if not rows or self.cursor >= len(rows):
            return
        row = rows[self.cursor]
        if self.view is STACKS:
            self.stack_action(key, row)
            return
        target = row[self.view.identity]
        name = row.get("Names") or row.get("Name") or target
        if self.view is VIEWS[1]:
            repository, tag = row.get("Repository"), row.get("Tag")
            if repository and tag and "<none>" not in (repository, tag):
                name = target = f"{repository}:{tag}"
        if key == "\n" and self.view is CONTEXTS:
            self.context = target
            self.context_label = target
            self.switch(0)
        elif key == "\n":
            kind = ("container", "image", "volume", "network")[self.tab]
            self.action(f"Inspect {name}", (kind, "inspect", "--", target), True, "json")
        elif key == "u" and self.view is VIEWS[1]:
            self.action(f"Run {name}", ("run", "-d", "--", target))
        else:
            for shortcut, title, command in self.view.actions:
                if key == shortcut:
                    if key == "d":
                        label = f"container {name}" if self.tab == 0 else name
                        self.confirm_removal(f"{title} {label}", (*command, "--", target))
                    else:
                        self.action(f"{title} {name}", (*command, "--", target), key == "l")
                    break

    def handle(self, key):
        if key == curses.KEY_MOUSE:
            return self.handle_mouse()
        if self.prompt and not self.viewer:
            _, callback, value, _ = self.prompt
            if key == "\x1b":
                self.prompt = None
            elif key in ("\n", "\r", curses.KEY_ENTER):
                self.prompt = None
                callback(value.strip())
            elif key in ("\b", "\x7f", curses.KEY_BACKSPACE):
                self.prompt[2] = value[:-1]
            elif isinstance(key, str) and key.isprintable():
                self.prompt[2] += key
            return True
        if self.viewer:
            page = max(1, self.screen.getmaxyx()[0] - 6)
            if key in ("\x1b", "q", "\n"):
                self.viewer = None
            elif key == "c" and self.detail_selection is not None:
                _, value = self.detail_selection
                self.copy_value(value)
            elif key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE):
                step = {curses.KEY_UP: -1, curses.KEY_DOWN: 1,
                        curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page}[key]
                self.viewer_top = max(0, min(self.viewer_top + step, self.viewer_bottom()))
            elif key == curses.KEY_END:
                self.viewer_top = self.viewer_bottom()
            elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
                self.viewer_left = max(0, self.viewer_left + (8 if key == curses.KEY_RIGHT else -8))
            return True
        if key == "q":
            return self.action_job is not None
        if key in ("\t", curses.KEY_BTAB):
            self.switch(self.tab + (1 if key == "\t" else -1))
        elif isinstance(key, str) and key in "123456":
            self.switch(int(key) - 1)
        elif key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE):
            page = max(1, self.screen.getmaxyx()[0] - 8)
            step = {curses.KEY_UP: -1, curses.KEY_DOWN: 1,
                    curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page}[key]
            self.cursor = max(0, min(self.cursor + step, len(self.visible_rows()) - 1))
        elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            step = -1 if key == curses.KEY_LEFT else 1
            self.column = max(0, min(self.column + step, len(self.view.columns) - 1))
        elif key == "c":
            rows = self.visible_rows()
            if self.cursor < len(rows):
                _, field, _ = self.view.columns[self.column]
                self.copy_value(str(rows[self.cursor].get(field, "")))
        elif key == "/":
            self.ask("Filter", self.set_filter, self.filter)
        elif key == "\x1b":
            self.set_filter("")
        elif key == "r":
            self.refresh_at = 0
        elif key == "?":
            self.open_viewer("Keyboard shortcuts", HELP)
        elif key == "\n" and self.error:
            self.open_viewer("Docker error", self.error)
        elif key == "b" and self.view is STACKS and self.action_job and self.action_job[3] is not None:
            self.show_progress(self.action_job[3])
        elif not self.action_job and not self.error:
            if key == "n" and self.view is STACKS:
                self.ask("Compose file to deploy", self.deploy_stack)
            elif key == "p" and self.view is VIEWS[1]:
                self.ask("Image to pull", lambda value: self.action(
                    f"Pull {value}", ("pull", "--", value)) if value else None)
            elif key == "n" and self.tab in (2, 3):
                kind = ("volume", "network")[self.tab - 2]
                self.ask(f"New {kind} name", lambda value: self.action(
                    f"Create {value}", (kind, "create", "--", value)) if value else None)
            else:
                self.selected_action("\n" if key in ("\r", curses.KEY_ENTER) else key)
        return True

    def handle_mouse(self):
        try:
            _, x, y, _, buttons = curses.getmouse()
        except curses.error:
            return True
        if self.prompt and not self.viewer:
            return True
        right_click = buttons & (curses.BUTTON3_CLICKED | curses.BUTTON3_DOUBLE_CLICKED)
        left_click = buttons & (curses.BUTTON1_CLICKED | curses.BUTTON1_DOUBLE_CLICKED)
        if self.viewer and (left_click or right_click):
            height, _ = self.screen.getmaxyx()
            if x >= 2 and 4 <= y < height - 2:
                _, lines, layout = self.viewer
                row = self.viewer_top + y - 4
                if row < len(lines):
                    value = detail_value(lines, row, self.viewer_left + x - 2, layout)
                    if value is not None:
                        self.detail_selection = row, value
                        self.copied_value = None
                        if right_click:
                            return self.handle("c")
                return True
            if right_click:
                return True
        if buttons & curses.BUTTON4_PRESSED:
            return self.handle(curses.KEY_UP)
        if buttons & getattr(curses, "BUTTON5_PRESSED", 0):
            return self.handle(curses.KEY_DOWN)
        if not (left_click or right_click):
            return True
        for row, start, end, kind, value in self.mouse_targets:
            if row != y or not start <= x < end:
                continue
            if kind == "cell":
                self.cursor, self.column = value
                self.copied_value = None
                if right_click:
                    return self.handle("c")
                if buttons & curses.BUTTON1_DOUBLE_CLICKED:
                    return self.handle("\n")
            elif not left_click:
                return True
            elif kind == "tab":
                if value != self.tab:
                    self.switch(value)
            elif kind == "row":
                self.cursor = value
                if buttons & curses.BUTTON1_DOUBLE_CLICKED:
                    return self.handle("\n")
            else:
                return self.handle(value)
            break
        return True

    def set_filter(self, value):
        self.filter = value
        self.cursor = self.offset = 0

    def draw(self):
        draw_dashboard(self)


HELP = """1–6 or Tab     Switch resource view
↑ / ↓          Select a resource
← / →          Select a table column
c              Copy the selected cell
PgUp / PgDn    Move by one page
/              Filter rows (Esc clears)
Enter          Inspect resource or switch context
r              Refresh now (also refreshes every 5 seconds)
q              Quit

Containers     s start · t stop · e restart · l last 200 log lines
Images         p pull · u run detached with default image settings
Volumes        n create
Networks       n create using Docker's default driver
Stacks         n deploy · b rebuild images and recreate services in all profiles
               Rebuild output follows live · scroll to review · End jumps to latest
               Enter containers · s start · t stop · e restart · l logs
d              Delete the selected container, stack, or other removable resource
               Type yes and press Enter to confirm, or press Esc to cancel
Mouse          Click a view or row · double-click a row to open · scroll wheel moves selection
               Click a table cell and press c to copy it, or right-click it
               Click a detail value and press c to copy it, or right-click it

Contexts apply only to this dashboard. Docker CLI configuration is preserved.
The Project column identifies containers managed by Docker Compose.
Stack actions require the project's Compose files on this machine.
"""


def run(screen):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    if curses.has_colors():
        curses.start_color()
        background = curses.COLOR_BLACK
        try:
            curses.use_default_colors()
            background = -1
        except curses.error:
            pass
        curses.init_pair(1, curses.COLOR_CYAN, background)
        curses.init_pair(2, curses.COLOR_BLACK, curses.COLOR_CYAN)
    screen.timeout(125)
    curses.mousemask(curses.ALL_MOUSE_EVENTS)

    with ThreadPoolExecutor(max_workers=2) as worker:
        app = Dashboard(screen, worker)
        while True:
            app.poll()
            app.draw()
            try:
                key = screen.get_wch()
            except curses.error:
                continue
            if not app.handle(key):
                break


def main():
    try:
        curses.wrapper(run)
    except KeyboardInterrupt:
        pass
    except curses.error:
        raise SystemExit("Run this dashboard in an interactive terminal with TERM set.")
