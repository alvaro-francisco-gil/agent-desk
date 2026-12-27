"""`desk`: open links and copy text on the machine the owner is using right now.

    desk where                          here | remote <ip> | away
    desk open <chrome-profile-dir> <url or file:///path>...
    desk copy < text
    desk links                          the other machine's helper runs this over SSH (wt-links.ps1)

At this machine, `open` runs the opener in ~/.config/agent-desk/config.toml, or Chrome itself:

    [links]
    command = "some-opener"   # called as: some-opener <chrome-profile-dir> <url>...

Attached from another machine, links go into a queue that `desk links` streams to that
machine's helper, over the SSH connection the helper opened. Links that nobody takes wait
up to HELD_FOR and open wherever the owner turns up next.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from agent_desk import files
from agent_desk.where import AWAY, HERE, REMOTE, Place, environ, ssh_ip, where

STATE = Path("~/.local/state/agent-desk/links")
CONFIG = Path("~/.config/agent-desk/config.toml")
CHROME_STATE = Path("~/.config/google-chrome/Local State")
HELD_FOR = 12 * 3600
TAKEN_WITHIN = 6.0
HEARTBEAT = 10.0
POLL = 0.5
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
GRAPHICAL = ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE")


class DeskError(RuntimeError):
    pass


def state_dir() -> Path:
    path = STATE.expanduser()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


# --- this machine ---

def graphical_env() -> dict[str, str]:
    """The desktop's own variables: a herdr server started over SSH passes on none of them."""
    shown = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True).stdout
    current = dict(line.split("=", 1) for line in shown.splitlines() if "=" in line)
    return {**os.environ, **{key: current[key] for key in GRAPHICAL if key in current}, "AGENT_DESK_LOCAL": "1"}


def open_here(profile: str, urls: list[str]) -> None:
    config = CONFIG.expanduser()
    command = None
    if config.is_file():
        command = tomllib.loads(config.read_text(encoding="utf-8")).get("links", {}).get("command")
    if command:
        argv = [str(Path(command).expanduser()), profile, *urls]
        done = subprocess.run(argv, env=graphical_env(), capture_output=True, text=True)
        if done.returncode:
            raise DeskError(f"{command} failed ({done.returncode}): {done.stderr.strip()}")
        return
    subprocess.Popen(
        ["google-chrome-stable", f"--profile-directory={profile}", *urls],
        env=graphical_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


# --- the queue ---

def put(item: dict) -> Path:
    path = state_dir() / f"{time.time_ns()}-{uuid.uuid4().hex[:8]}.json"
    draft = path.with_suffix(".tmp")
    draft.touch(mode=0o600)
    draft.write_text(json.dumps({**item, "at": time.time()}), encoding="utf-8")
    draft.rename(path)
    return path


def pending() -> list[Path]:
    fresh = []
    for path in sorted(state_dir().glob("*.json")):
        try:
            if path.stat().st_mtime < time.time() - HELD_FOR:
                path.unlink()
            else:
                fresh.append(path)
        except FileNotFoundError:
            continue
    return fresh


def take(path: Path) -> dict | None:
    """The item, for whoever renames it first; None when another reader has it."""
    mine = path.with_suffix(f".{os.getpid()}")
    try:
        path.rename(mine)
    except FileNotFoundError:
        return None
    item = json.loads(mine.read_text(encoding="utf-8"))
    mine.unlink()
    return item


def taken(path: Path, within: float) -> bool:
    deadline = time.monotonic() + within
    while path.exists():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def hold() -> None:
    """Leave a process behind that opens held links here if this is where the owner turns up."""
    subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "bin" / "desk"), "wait"],
        start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def wait() -> int:
    with (state_dir() / "wait.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        while pending():
            if where().kind == HERE:
                for path in pending():
                    if (item := take(path)) and "urls" in item:
                        open_here(item["profile"], item["urls"])
            time.sleep(2)
    return 0


# --- the other machine ---

def account(profile: str) -> dict[str, str]:
    """The profile's name and Google account: directory names differ between machines."""
    path = CHROME_STATE.expanduser()
    known = json.loads(path.read_text(encoding="utf-8"))["profile"]["info_cache"] if path.is_file() else {}
    info = known.get(profile, {})
    return {"dir": profile, "name": info.get("name", ""), "email": info.get("user_name", "")}


def for_remote(url: str, files_port: int) -> tuple[str, int | None]:
    """The address the other machine opens, and the port of this machine it needs, if any."""
    parts = urlsplit(url)
    if parts.scheme == "file":
        return files.share(url, files_port), files_port
    if parts.hostname in LOOPBACK:
        return url, parts.port or (443 if parts.scheme == "https" else 80)
    return url, None


def message(item: dict, files_port: int) -> dict:
    if "copy" in item:
        return {"copy": item["copy"]}
    opened, ports = [], set()
    for url in item["urls"]:
        try:
            address, port = for_remote(url, files_port)
        except files.NotShared as error:
            print(f"desk: {error}", file=sys.stderr)
            continue
        opened.append(address)
        if port:
            ports.add(port)
    return {"profile": account(item["profile"]), "urls": opened, "ports": sorted(ports)}


def links() -> int:
    """Stream queued items, one JSON line each, while the owner is on the machine that asks."""
    asker = ssh_ip(environ(Path("/proc/self")))
    if not asker:
        raise DeskError("`desk links` is for another machine's helper, over SSH")
    server = files.serve(state_dir() / "shared")
    beat = 0.0
    try:
        while True:
            if where() == Place(REMOTE, asker):
                for path in pending():
                    if item := take(path):
                        print(json.dumps(message(item, server.server_port)), flush=True)
            if time.monotonic() - beat > HEARTBEAT:  # a closed connection shows up as a failed write
                print("{}", flush=True)
                beat = time.monotonic()
            time.sleep(POLL)
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


# --- commands ---

def check(urls: list[str]) -> None:
    for url in urls:
        if not re.match(r"(https?|file)://\S+$", url):
            raise DeskError(f"not a web or file:/// address: {url}")
        if url.startswith("file:"):
            files.local_path(url)


def open_links(profile: str, urls: list[str]) -> int:
    try:
        check(urls)
    except files.NotShared as error:
        raise DeskError(str(error)) from error
    place = where()
    if place.kind == HERE:
        open_here(profile, urls)
        print("Opened on this machine.")
        return 0
    path = put({"profile": profile, "urls": urls})
    if place.kind == REMOTE and taken(path, TAKEN_WITHIN):
        print(f"Sent to the machine the owner is on ({place.ip}).")
        return 0
    hold()
    reason = "the owner is not attached anywhere" if place.kind == AWAY else f"no link helper is connected from {place.ip}"
    print(f"Not opened yet: {reason}. It opens when they are back or it connects, within 12 h. Put the link in your reply too.")
    return 0


def copy(text: str) -> int:
    place = where()
    if place.kind == HERE:
        # wl-copy stays behind to serve the clipboard; given our pipes it would hold them open.
        done = subprocess.run(["wl-copy"], input=text, env=graphical_env(), text=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if done.returncode:
            raise DeskError("wl-copy failed; nothing was copied")
        print("Copied on this machine.")
        return 0
    if place.kind == REMOTE:
        path = put({"copy": text})
        if taken(path, TAKEN_WITHIN):
            print(f"Copied on the machine the owner is on ({place.ip}).")
            return 0
        path.unlink(missing_ok=True)
    raise DeskError("not copied: the owner's machine is not reachable; show the text in your reply")


def main(argv: list[str]) -> int:
    try:
        match argv:
            case ["where"]:
                place = where()
                print(f"{place.kind} {place.ip}" if place.ip else place.kind)
                return 0
            case ["open", profile, _, *_]:
                return open_links(profile, argv[2:])
            case ["copy"]:
                return copy(sys.stdin.read())
            case ["links"]:
                return links()
            case ["wait"]:
                return wait()
    except DeskError as error:
        print(f"desk: {error}", file=sys.stderr)
        return 1
    print("usage: desk where | desk open <chrome-profile-dir> <url>... | desk copy < text", file=sys.stderr)
    return 2
