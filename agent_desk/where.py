"""Where the owner is: at this machine, at another one attached over SSH, or at neither.

Asked afresh each time. A session's own SSH_CONNECTION says where herdr's server was
started from, not where the owner is now; the attached herdr client's does. With several
clients attached (herdr left open here while away), the one typed in last wins: the
kernel moves a terminal's access time when its program reads input.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

HERE = "here"
REMOTE = "remote"
AWAY = "away"


@dataclass(frozen=True)
class Place:
    kind: str
    ip: str | None = None  # the machine attached over SSH, for REMOTE


def environ(proc: Path) -> dict[str, str]:
    raw = (proc / "environ").read_bytes().decode(errors="replace")
    return dict(entry.split("=", 1) for entry in raw.split("\0") if "=" in entry)


def ssh_ip(env: dict[str, str]) -> str | None:
    return env.get("SSH_CONNECTION", "").split(" ")[0] or None


def is_client(argv: list[str]) -> bool:
    """`herdr`, `herdr --session x` and `herdr session attach x` attach; the rest are one-off commands."""
    if not argv or Path(argv[0]).name != "herdr":
        return False
    return len(argv) == 1 or argv[1] == "--session" and len(argv) == 3 or argv[1:3] == ["session", "attach"]


def clients(proc_root: Path = Path("/proc")) -> list[tuple[float, str | None]]:
    """(last input time, SSH address or None when local) for each attached herdr client."""
    found = []
    for proc in proc_root.glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            argv = (proc / "cmdline").read_bytes().decode(errors="replace").rstrip("\0").split("\0")
            if not is_client(argv):
                continue
            typed = (proc / "fd" / "0").stat().st_atime
            found.append((typed, ssh_ip(environ(proc))))
        except OSError:  # gone meanwhile
            continue
    return found


def where(proc_root: Path = Path("/proc")) -> Place:
    attached = clients(proc_root)
    if not attached:
        return Place(AWAY)
    _, ip = max(attached, key=lambda client: client[0])
    return Place(REMOTE, ip) if ip else Place(HERE)
