"""Desktop and terminal clipboard integration."""

import base64
import os
import subprocess
import sys


def copy_to_clipboard(value):
    commands = []
    if os.environ.get("WAYLAND_DISPLAY"):
        commands.append(("wl-copy",))
    if os.environ.get("DISPLAY"):
        commands.append(("xclip", "-selection", "clipboard"))
    if sys.platform == "darwin":
        commands.append(("pbcopy",))
    for command in commands:
        try:
            subprocess.run(command, input=value.encode(), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True, timeout=1)
            return
        except (OSError, subprocess.SubprocessError):
            continue
    encoded = base64.b64encode(value.encode()).decode("ascii")
    sys.stdout.write(f"\x1b]52;c;{encoded}\x1b\\")
    sys.stdout.flush()
