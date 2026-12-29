"""Files of this machine, for a browser on another one.

`desk links` serves them on loopback only; the other machine reaches that through its own
SSH connection. An address works only with its token, which stands for one file, or for an
HTML page's folder so its images and styles load.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

KEPT_FOR = 7 * 86400
PORT = 8790  # kept while free, so a page still open after a reconnect can reload


class NotShared(RuntimeError):
    pass


def local_path(url: str) -> Path:
    parts = urlsplit(url)
    if parts.netloc not in ("", "localhost"):
        raise NotShared(f"not a file of this machine: {url}")
    path = Path(unquote(parts.path))
    if not path.is_file():
        raise NotShared(f"no such file: {path}")
    return path.resolve()


def shared_dir() -> Path:
    path = Path("~/.local/state/agent-desk/links/shared").expanduser()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def share(url: str, port: int, registry: Path | None = None) -> str:
    path, parts = local_path(url), urlsplit(url)
    registry = registry or shared_dir()
    token = secrets.token_urlsafe(16)
    # A page in the home folder itself, or above it, would take everything along.
    whole = path.suffix.lower() in (".html", ".htm") and not Path.home().resolve().is_relative_to(path.parent)
    (registry / token).write_text(json.dumps({"root": str(path.parent), "only": None if whole else path.name}))
    tail = (f"?{parts.query}" if parts.query else "") + (f"#{parts.fragment}" if parts.fragment else "")
    return f"http://localhost:{port}/{token}/{quote(path.name)}{tail}"


def resolve(request: str, registry: Path) -> Path | None:
    """The file a request may have, or None."""
    token, _, rest = unquote(urlsplit(request).path).lstrip("/").partition("/")
    if not token or token.startswith(".") or not (registry / token).is_file():
        return None
    entry = json.loads((registry / token).read_text())
    if entry["only"] and rest != entry["only"]:
        return None
    if "\0" in rest or any(part.startswith(".") for part in Path(rest).parts):
        return None
    root = Path(entry["root"])
    path = (root / rest).resolve()
    if path.is_dir():
        path = (path / "index.html").resolve()
    inside = path.is_relative_to(root) and not any(p.startswith(".") for p in path.relative_to(root).parts)
    return path if inside and path.is_file() else None


def serve(registry: Path, port: int = PORT) -> ThreadingHTTPServer:
    registry.mkdir(parents=True, exist_ok=True, mode=0o700)
    for entry in registry.iterdir():
        if entry.stat().st_mtime < time.time() - KEPT_FOR:
            entry.unlink()

    class Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path: str) -> str:
            return str(resolve(path, registry) or "/nonexistent")

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            super().end_headers()

        def log_message(self, *_: object) -> None:
            pass

    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
