"""Docker CLI commands and resource view definitions."""

import json
import subprocess
from dataclasses import dataclass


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
        ("s", "Start", ("start",)), ("t", "Stop", ("stop",)),
        ("e", "Restart", ("restart",)), ("l", "Logs", ("logs", "--tail", "200")),
        ("d", "Remove", ("rm",)),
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
        ("s", "Start", ("start",)), ("t", "Stop", ("stop",)),
        ("e", "Restart", ("restart",)), ("l", "Logs", ("logs", "--tail", "200", "--no-color")),
        ("d", "Down", ("down",)),
    )),
)
CONTEXTS, STACKS = VIEWS[4:]


def docker(context, *args):
    command = ["docker"]
    if context:
        command.extend(("--context", context))
    command.extend(args)
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(str(error)) from error
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip() or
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
