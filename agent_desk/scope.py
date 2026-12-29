"""Each Claude session `cs` opens runs in its own systemd scope, `agent-session-<repo>-<id>.scope`.

Without it every session shares the herdr server's scope, so one runaway session takes memory
from all of them and the machine's limits can only see herdr as a whole. A machine sets its
limits on the prefix with a drop-in, which systemd applies to the transient scope as it starts:
`~/.config/systemd/user/agent-session-.scope.d/*.conf` (for example `MemoryHigh=`). This repo
sets no limit: the right number depends on the machine's RAM.

`systemd-run --scope` execs the command, so Claude stays the pane shell's own child, and it
keeps the shell's environment, so `VAR=… systemd-run … -- claude` passes an account's token.
"""
from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path

UNIT_PREFIX = "agent-session-"


def available() -> bool:
    """A systemd user manager runs here (not under WSL without systemd, nor on a Mac)."""
    # A herdr server started over SSH may have no XDG_RUNTIME_DIR; systemd-run finds the manager anyway.
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return bool(shutil.which("systemd-run") and (Path(runtime) / "systemd" / "private").exists())


def unit(label: str) -> str:
    """A unique scope name that says which repo's session it holds."""
    return f"{UNIT_PREFIX}{re.sub(r'[^A-Za-z0-9_.]+', '-', label).strip('-')}-{uuid.uuid4().hex[:8]}.scope"


def claude(label: str) -> str:
    """The word that starts Claude for a session in `label`'s workspace: scoped where systemd can."""
    if not available():
        return "claude"
    return f"systemd-run --user --scope --quiet --collect --unit={unit(label)} -- claude"
