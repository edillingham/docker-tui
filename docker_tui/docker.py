"""Docker CLI commands and resource view definitions."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class View:
    title: str
    command: tuple[str, ...]
    columns: tuple[tuple[str, str, int], ...]
    identity: str
    actions: tuple[tuple[str, str, tuple[str, ...]], ...] = ()


VIEWS = (
    View("Containers", ("ps", "-a", "--no-trunc"), (
        ("NAME", "Names", 26), ("STATUS", "Status", 25),
        ("IMAGE", "Image", 24), ("PROJECT", "Project", 18), ("PORTS", "Ports", 24),
    ), "ID", (
        ("d", "Delete", ("container", "rm", "--force")),
        ("s", "Start", ("start",)), ("t", "Stop", ("stop",)),
        ("e", "Restart", ("restart",)), ("l", "Logs", ("logs", "--tail", "200")),
    )),
    View("Images", ("image", "ls"), (
        ("REPOSITORY", "Repository", 36), ("TAG", "Tag", 16),
        ("IMAGE ID", "ID", 15), ("SIZE", "Size", 12), ("CREATED", "CreatedSince", 25),
    ), "ID", (("d", "Remove", ("image", "rm")),)),
    View("Volumes", ("volume", "ls"), (
        ("NAME", "Name", 40), ("DRIVER", "Driver", 20), ("SCOPE", "Scope", 16),
    ), "Name", (("d", "Remove", ("volume", "rm")),)),
    View("Networks", ("network", "ls", "--no-trunc"), (
        ("NAME", "Name", 32), ("DRIVER", "Driver", 18),
        ("SCOPE", "Scope", 16), ("NETWORK ID", "ID", 16),
    ), "ID", (("d", "Remove", ("network", "rm")),)),
    View("Contexts", ("context", "ls"), (
        ("NAME", "Name", 22), ("ENDPOINT", "DockerEndpoint", 42),
        ("DESCRIPTION", "Description", 30),
    ), "Name"),
    View("Stacks", ("compose", "ls", "--all"), (
        ("PROJECT", "Name", 26), ("STATUS", "Status", 24),
        ("COMPOSE FILES", "ConfigFiles", 50),
    ), "Name", (
        ("b", "Rebuild", ("up", "--detach", "--build", "--force-recreate")),
        ("d", "Delete", ("down", "--remove-orphans")),
        ("s", "Start", ("start",)), ("t", "Stop", ("stop",)),
        ("e", "Restart", ("restart",)), ("l", "Logs", ("logs", "--tail", "200", "--no-color")),
    )),
)
CONTEXTS, STACKS = VIEWS[4:]


class CommandOutput:
    def __init__(self):
        self.directory = TemporaryDirectory()
        path = Path(self.directory.name, "output")
        self.file = path.open("wb")
        self.reader = path.open("rb")
        self.lines = []
        self.partial_line = b""

    def update(self, finished):
        chunk = self.reader.read(-1 if finished else 65536)
        *lines, self.partial_line = (self.partial_line + chunk).split(b"\n")
        if finished:
            if self.partial_line:
                lines.append(self.partial_line)
            self.file.close()
            self.reader.close()
            self.directory.cleanup()
        self.lines.extend(line.decode(errors="replace").rstrip("\r") for line in lines)


def docker(context, *args, timeout=60, output=None):
    command = ["docker"]
    if context:
        command.extend(("--context", context))
    command.extend(args)
    stdout, stderr = (subprocess.PIPE, subprocess.PIPE) if output is None else (output, subprocess.STDOUT)
    try:
        result = subprocess.run(command, stdout=stdout, stderr=stderr, text=True,
                                errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(str(error)) from error
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "").strip() or
                           f"Docker exited with status {result.returncode}")
    return result.stdout, result.stderr


def inventory(context, view):
    if view is STACKS:
        output, _ = docker(context, *view.command, "--format", "json")
        return (json.loads(output) or []) if output.strip() else []
    if view is CONTEXTS:
        context = None
    output, _ = docker(context, *view.command, "--format", "{{json .}}")
    rows = [json.loads(line) for line in output.splitlines() if line.strip()]
    if view is VIEWS[0]:
        for row in rows:
            labels = row.get("Labels", "").split(",")
            row["Project"] = next((label.partition("=")[2] for label in labels
                                   if label.startswith("com.docker.compose.project=")), "")
    return rows
