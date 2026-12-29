"""Each Claude session in its own systemd scope (agent_desk/scope.py)."""
import re
import subprocess

import pytest

from agent_desk import scope

SCOPED = re.compile(r"^systemd-run --user --scope --quiet --collect --unit=agent-session-[A-Za-z0-9_.-]+-[0-9a-f]{8}\.scope -- claude")


@pytest.fixture
def scopes(monkeypatch):
    monkeypatch.setattr(scope, "available", lambda: True)


def test_without_a_user_manager_claude_runs_as_it_is(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert not scope.available()
    assert scope.claude("homelab") == "claude"


def test_a_user_manager_is_seen_by_its_private_socket(monkeypatch, tmp_path):
    (tmp_path / "systemd").mkdir()
    (tmp_path / "systemd" / "private").touch()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(scope.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert scope.available()


def test_without_xdg_runtime_dir_the_users_own_is_checked(monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(scope.shutil, "which", lambda name: f"/usr/bin/{name}")
    asked = []
    monkeypatch.setattr(scope.Path, "exists", lambda path: asked.append(str(path)) or True)
    assert scope.available()
    assert asked == [f"/run/user/{scope.os.getuid()}/systemd/private"]


def test_the_unit_names_the_repo_and_is_unique(scopes):
    first, second = scope.unit("ordago-app/ordago-apps"), scope.unit("ordago-app/ordago-apps")
    assert first.startswith("agent-session-ordago-app-ordago-apps-") and first.endswith(".scope")
    assert first != second
    assert SCOPED.match(scope.claude("ordago-app/ordago-apps"))


def test_cs_starts_the_session_in_its_scope_and_keeps_the_account(tmp_path, monkeypatch, scopes):
    import agent_desk.session as session
    from test_cs import config, git_repo

    root = tmp_path / "work"
    git_repo(root / "zeta")
    token = tmp_path / "second.json"
    token.write_text('{"token": "sk-secret"}')
    opened = []
    monkeypatch.setattr(session, "ensure_server", lambda: None)
    monkeypatch.setattr(session, "open_session", lambda label, path, command: opened.append(command))
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.delenv("CLAUDECODE", raising=False)
    body = f'[repos]\nfolders = ["{root}"]\n[accounts.second]\ntoken_file = "{token}"\n'
    assert session.main(["zeta", "--as", "second"], config(tmp_path, body)) == 0
    (command,) = opened
    env, _, run = command.partition(" systemd-run ")
    assert env.startswith("CLAUDE_ACCOUNT=second ")
    assert SCOPED.match("systemd-run " + run) and run.endswith(" -- claude --remote-control")
    # systemd-run --scope runs the command with the shell's environment: the token reaches Claude.
    done = subprocess.run(["bash", "-c", f"{env} printenv CLAUDE_CODE_OAUTH_TOKEN"], capture_output=True, text=True)
    assert done.stdout.strip() == "sk-secret"


def test_a_moved_session_resumes_in_a_scope_of_its_own(tmp_path, scopes):
    from agent_desk import switch
    from test_cs import _s

    opened = []
    switch.run(_s("sid-2", "n", None, tmp_path), "repo", "login", None,
               lambda *a: {}, lambda label, cwd, command: opened.append(command))
    (command,) = opened
    assert SCOPED.match(command) and command.endswith(" -- claude --remote-control --resume sid-2")
