# Docker TUI

A terminal dashboard for managing Docker containers, images, volumes, networks, contexts, and Compose projects.

![Docker TUI Containers view with fictional sample data](docs/dashboard.png)

## Run

Use Python 3.9 or newer and the Docker CLI in a terminal with curses support. The selected Docker context must be reachable. The Stacks view also requires the Docker Compose CLI plugin.

```sh
python3 main.py
```

## Views

| Key | View | Actions |
| --- | --- | --- |
| 1 | Containers | Start, stop, restart, inspect, read recent logs, and delete |
| 2 | Images | Pull, run detached with default image settings, inspect, and remove |
| 3 | Volumes | Create, inspect, and remove |
| 4 | Networks | Create, inspect, and remove |
| 5 | Contexts | Switch the dashboard to a local or remote Docker context |
| 6 | Stacks | List Compose projects, show their containers, deploy, rebuild, start, stop, restart, read recent logs, and delete a project |

Use the arrow keys to select a cell, or click it. Press `c` to copy its full value. Right-click also copies when the terminal passes mouse events through. The dashboard uses an available desktop clipboard command or sends the copy request to the terminal via OSC 52.

Press `Enter` to open details or switch contexts. Press `/` to filter, `r` to refresh, `?` for all shortcuts, or `q` to quit. Lists refresh automatically every five seconds.

Press `d` on a selected resource, type `yes`, and press `Enter` to confirm. Press `Esc` to cancel. Deleting a running container forcibly stops and removes it. Deleting a stack brings down all Compose profiles and removes orphaned containers and Compose-managed networks. Both actions preserve volumes and images.

Compose lifecycle actions use the project's local Compose files. Use `n` in the Stacks view to deploy from a local Compose file.

Press `b` in the Stacks view to rebuild the selected project. Compose uses the project's local files to build images for services with a `build` configuration, then recreates and starts services in all profiles. Builds can reuse cached layers. Mounted volumes are preserved.

The rebuild opens a live log of build and startup progress. Scroll up to review earlier output or press `End` to follow the latest lines. Press `Esc` to return to the dashboard and `b` in Stacks to reopen the log while the rebuild is running.
