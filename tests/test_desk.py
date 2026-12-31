"""`desk`: where the owner is, the link queue, shared files, and the Windows helper (needs pwsh)."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agent_desk import desk, files, where
from agent_desk.where import AWAY, HERE, REMOTE, Place

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / "files" / "windows" / "desk-links.ps1"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(desk, "TAKEN_WITHIN", 0.3)
    monkeypatch.setattr(desk, "hold", lambda: None)
    return home


def client(root: Path, pid: int, argv: list[str], typed: float, ssh: str | None = None) -> None:
    proc = root / str(pid)
    (proc / "fd").mkdir(parents=True)
    (proc / "cmdline").write_text("\0".join(argv) + "\0")
    (proc / "environ").write_text(f"A=1\0SSH_CONNECTION={ssh} 5 10.0.0.1 22\0" if ssh else "A=1\0")
    tty = root / f"tty{pid}"
    tty.write_text("")
    os.utime(tty, (typed, typed))
    (proc / "fd" / "0").symlink_to(tty)


def test_nobody_attached_is_away_even_with_the_server_and_commands_running(tmp_path):
    client(tmp_path / "p", 1, ["/usr/bin/herdr", "server"], 9, ssh="100.0.0.2")
    client(tmp_path / "p", 2, ["herdr", "agent", "list"], 9)
    assert where.where(tmp_path / "p") == Place(AWAY)


@pytest.mark.parametrize("here,there,expected", [(5, 9, Place(REMOTE, "100.0.0.2")), (9, 5, Place(HERE))])
def test_the_client_typed_in_last_wins(tmp_path, here, there, expected):
    client(tmp_path / "p", 1, ["herdr"], here)
    client(tmp_path / "p", 2, ["herdr", "session", "attach", "x"], there, ssh="100.0.0.2")
    assert where.where(tmp_path / "p") == expected


def at(monkeypatch, place):
    monkeypatch.setattr(desk, "where", lambda: place)


def test_here_uses_the_configured_opener(home, tmp_path, monkeypatch, capsys):
    at(monkeypatch, Place(HERE))
    opener = tmp_path / "opener"
    opener.write_text(f'#!/bin/sh\necho "$AGENT_DESK_LOCAL|$*" > {tmp_path}/log\n')
    opener.chmod(0o755)
    config = home / ".config" / "agent-desk" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f'[links]\ncommand = "{opener}"\n')
    assert desk.main(["open", "Profile 2", "https://a.example"]) == 0
    assert (tmp_path / "log").read_text() == "1|Profile 2 https://a.example\n"
    opener.write_text("#!/bin/sh\necho broken >&2; exit 5\n")
    assert desk.main(["open", "Profile 2", "https://a.example"]) == 1
    assert "broken" in capsys.readouterr().err


def test_away_holds_the_link_and_says_so(monkeypatch, capsys):
    at(monkeypatch, Place(AWAY))
    assert desk.main(["open", "Default", "https://a.example"]) == 0
    assert "Not opened yet" in capsys.readouterr().out
    (held,) = desk.pending()
    os.utime(held, (1, 1))
    assert desk.pending() == []


def test_remote_reports_sent_once_the_helper_takes_it(monkeypatch, capsys):
    at(monkeypatch, Place(REMOTE, "100.0.0.2"))
    monkeypatch.setattr(desk, "TAKEN_WITHIN", 5)

    def helper():
        while not desk.pending():
            time.sleep(0.02)
        desk.take(desk.pending()[0])

    threading.Thread(target=helper).start()
    assert desk.main(["open", "Default", "https://a.example"]) == 0
    assert "Sent to" in capsys.readouterr().out


def test_text_nobody_takes_is_not_kept(monkeypatch, capsys):
    at(monkeypatch, Place(REMOTE, "100.0.0.2"))
    assert desk.copy.__name__ == "copy"
    with pytest.raises(desk.DeskError):
        desk.copy("private")
    assert list(desk.state_dir().glob("*.json")) == []


@pytest.mark.parametrize("url", ["javascript:alert(1)", "--flag", "https://a b", "file:///nope/x.pdf"])
def test_other_addresses_are_refused(monkeypatch, url):
    at(monkeypatch, Place(HERE))
    assert desk.main(["open", "Default", url]) == 1


def test_only_loopback_and_files_need_a_port(tmp_path):
    page = tmp_path / "a.pdf"
    page.write_text("x")
    item = {"profile": "Profile 2", "urls": ["https://a.example", "http://localhost:3000/x", page.as_uri()]}
    sent = desk.message(item, 8790)
    assert sent["ports"] == [3000, 8790]
    assert sent["urls"][:2] == item["urls"][:2]
    assert sent["urls"][2].startswith("http://localhost:8790/")


@pytest.fixture
def served(home):
    server = files.serve(files.shared_dir(), 0)
    yield server.server_port
    server.shutdown()


def get(url: str) -> bytes | int:
    try:
        return urllib.request.urlopen(url, timeout=5).read()
    except urllib.error.HTTPError as error:
        return error.code


def test_a_page_brings_its_folder_but_nothing_else(tmp_path, served):
    site = tmp_path / "site"
    (site / "img").mkdir(parents=True)
    (site / "my page.html").write_text("page")
    (site / "img" / "a.png").write_text("png")
    (site / ".secret").write_text("no")
    (tmp_path / "outside").write_text("no")
    (site / "link").symlink_to(tmp_path / "outside")
    url = files.share((site / "my page.html").as_uri() + "#part", served)
    assert url.endswith("/my%20page.html#part")
    base = url.rsplit("/", 1)[0]
    assert get(url) == b"page"
    assert get(f"{base}/img/a.png") == b"png"
    for path in (".secret", "%2e%2e/outside", "link", "img", ""):
        assert get(f"{base}/{path}") == 404, path
    assert get(f"http://localhost:{served}/wrong/my%20page.html") == 404


def test_any_other_file_goes_alone_and_so_does_a_page_in_the_home_folder(home, tmp_path, served):
    for folder, name in ((tmp_path, "a.pdf"), (home, "a.html")):
        (folder / name).write_text("mine")
        (folder / "b.txt").write_text("no")
        url = files.share((folder / name).as_uri(), served)
        assert get(url) == b"mine"
        assert get(url.replace(name, "b.txt")) == 404


def test_links_streams_to_the_machine_that_asks_and_ends_with_it(home, tmp_path):
    """The real command: started over SSH while a herdr client from the same address is attached."""
    (tmp_path / "herdr").symlink_to(shutil.which("sleep"))
    env = {**os.environ, "SSH_CONNECTION": "100.0.0.2 1 100.0.0.1 22"}
    script = (
        "import sys; from agent_desk import desk; from agent_desk.where import Place, REMOTE; "
        "desk.where = lambda: Place(REMOTE, '100.0.0.2'); desk.HEARTBEAT = 0.2; sys.exit(desk.main(['links']))"
    )
    running = subprocess.Popen(["python3", "-c", script], cwd=REPO, env=env, stdout=subprocess.PIPE, text=True)
    desk.put({"profile": "Default", "urls": ["https://a.example"]})
    lines = (json.loads(line) for line in running.stdout)
    assert next(line for line in lines if line)["urls"] == ["https://a.example"]
    running.stdout.close()
    assert running.wait(timeout=10) == 0


# --- the Windows helper ---

SSH_STUB = """#!/bin/sh
echo "$*" >> "{log}.ssh"
case "$*" in *" -N "*) exec python3 -m http.server --bind 127.0.0.1 "$(echo "$*" | sed -E 's/.*127.0.0.1:([0-9]+):.*/\\1/')" ;; esac
cat "{log}.items"
sleep 1
"""


@pytest.fixture
def helper(tmp_path):
    if not shutil.which("pwsh"):
        pytest.skip("missing: pwsh")
    log = tmp_path / "log"
    for name, body in {
        "ssh": SSH_STUB.format(log=log),
        "chrome": f'#!/bin/sh\nfor a in "$@"; do echo "$a" >> "{log}.chrome"; done\n',
    }.items():
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    state = {"case": 1, "Case": 2, "profile": {"info_cache": {
        "Default": {"name": "Main {", "user_name": "main@example.com"},
        "Profile 9": {"name": "Work", "user_name": "work@example.com"},
    }, "other": {}}}
    (tmp_path / "state").write_text(json.dumps(state))

    def run(*items: dict) -> list[str]:
        Path(f"{log}.items").write_text("".join(json.dumps(item) + "\n" for item in items))
        done = subprocess.run(
            ["pwsh", "-NoProfile", "-File", str(HELPER), "-Target", "me@host", "-Ssh", str(tmp_path / "ssh"),
             "-Chrome", str(tmp_path / "chrome"), "-LocalState", str(tmp_path / "state"),
             "-LogDir", str(tmp_path), "-Once"],
            capture_output=True, text=True, timeout=60,
        )
        assert done.returncode == 0, done.stderr
        chrome = Path(f"{log}.chrome")
        time.sleep(0.3)
        return chrome.read_text().splitlines() if chrome.exists() else []

    run.dir = tmp_path
    return run


def link(url: str, *ports: int, email: str = "", name: str = "") -> dict:
    return {"profile": {"dir": "Profile 2", "name": name, "email": email}, "urls": [url], "ports": list(ports)}


def test_helper_picks_the_profile_by_account_then_name_then_default(helper):
    opened = helper(
        {},
        link("https://a.example/?q=1&r=2", email="work@example.com", name="Main {"),
        link("https://b.example", name="Main {"),
        link("https://c.example", email="else@example.com"),
    )
    assert sorted(opened) == sorted([
        "--profile-directory=Profile 9", "https://a.example/?q=1&r=2",
        "--profile-directory=Default", "https://b.example",
        "--profile-directory=Default", "https://c.example",
    ])


def test_helper_refuses_what_is_not_a_web_address(helper):
    assert helper(link("file:///C:/x"), link('https://a" --flag')) == []


def free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_helper_reaches_a_local_page_over_its_own_connection(helper):
    port = free_port()
    opened = helper(link(f"http://localhost:{port}/x", port))
    assert opened == ["--profile-directory=Default", f"http://localhost:{port}/x"]
    assert f"-L 127.0.0.1:{port}:localhost:{port} me@host" in (helper.dir / "log.ssh").read_text()


def test_helper_takes_another_port_when_that_one_is_in_use(helper):
    from http.server import HTTPServer, SimpleHTTPRequestHandler
    busy = HTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)
    threading.Thread(target=busy.serve_forever, daemon=True).start()
    try:
        opened = helper(link(f"http://localhost:{busy.server_port}/x", busy.server_port))
    finally:
        busy.shutdown()
    assert opened[1].endswith("/x") and f":{busy.server_port}/" not in opened[1]


@pytest.mark.parametrize("command,open_", [
    ("ssh.exe -t me@host bash -lc herdr", "True"),
    ("wsl.exe -d Ubuntu -- mosh me@host -- bash -lc herdr", "True"),
    ("ssh.exe -t me@other bash -lc herdr", "False"),
    ("ssh.exe me@host ~/.local/bin/desk links", "False"),
])
def test_helper_sees_a_herdr_window_over_ssh_or_mosh(tmp_path, command, open_):
    if not shutil.which("pwsh"):
        pytest.skip("missing: pwsh")
    script = (
        "function Get-CimInstance($Class, $Filter) { "
        f"if ($Filter -like \"*'{command.split()[0]}'*\") {{ [pscustomobject]@{{ CommandLine = '{command}' }} }} }}; "
        f". '{HELPER}' -Target me@host -LogDir '{tmp_path}'; Test-HerdrOpen"
    )
    done = subprocess.run(["pwsh", "-NoProfile", "-Command", script], capture_output=True, text=True,
                          timeout=60, env={**os.environ, "AGENT_DESK_TEST": "1"})
    assert done.stdout.strip() == open_, done.stderr


@pytest.mark.parametrize("command", [
    "ssh.exe -t me@host.example bash -lc herdr",
    "wsl.exe -d Ubuntu -- mosh me@host.example -- bash -lc herdr",
])
def test_installer_finds_the_machine_in_the_terminal_profile(command):
    pattern = re.search(r"Matches\(.*?, '(.*?)'\)", (REPO / "wt-links.ps1").read_text())[1]
    assert re.search(pattern, f'"commandline": "{command}"')[1] == "me@host.example"
