# agent-desk: agent notes

The portable part of a herdr + Claude Code setup: keys, small tools, settings.
Machines take it with `git pull`; only the owner pushes.

## Rules

- **Public repo, no private facts.** No host or network names, no repo names or repo
  lists, no paths of one person's machine, no secrets. A machine's own facts (which repos
  it works on) live in `~/.config/agent-desk/config.toml` on that machine
  (`agent_desk/repos.py`), never here.
- **Changes are made and tried on the main workstation**, then pulled elsewhere. A
  machine that only pulls never needs a GitHub login.
- **Code changes go through a PR whose tests pass** (`.github/workflows/test.yml`);
  once they pass, the agent merges it itself, no need to ask (2026-11-28).
  Markdown-only changes go straight to `main`.
- `wt.ps1`, `wt-ssh.ps1` and `wt-links.ps1` must stay safe to re-run: they replace only what they added
  and back up first.
- Plan for the rest of the move: `_workspace/docs/plans/ongoing/agent-desk.md` in the
  owner's private workspace.

## Layout

- `install.yml` installs on this machine; `tasks/agent_sessions.yml` is the work, also
  included by a machine's own setup play (variables `agent_desk_home`, `agent_desk_dir`).
- `tasks/dictation.yml` + `files/dictation/`: voxtype dictation on F9 (opt-in,
  `agent_desk_dictation`), skipped on Omarchy, which has its own.
- `files/` what the tasks install: herdr helpers and paused-agents plugin (paused means
  backlog: unfinished work the owner will return to, never a session to close or call
  idle; only finished work gets closed), Claude Code
  status line, keybindings, secret-file denies and the compact-moment mod
  (`files/claude-compact-moment/`, tests: `claude plugin test files/claude-compact-moment`).
- `files/systemd/herdr-server.service`: the herdr server in `session.slice`; `app.slice` is
  what systemd-oomd kills whole, so never start the server from a window or an app scope.
- `bin/cs` + `agent_desk/`: the repo picker (`cs`, `cs --closed`).
- `bin/desk` + `agent_desk/{where,desk,files}.py`: open links and copy text on the machine
  the owner is typing from; `wt-links.ps1` installs `files/windows/desk-links.ps1`, its
  Windows end. Where the owner is comes from the attached herdr client, never from a
  session's own environment, which only says where herdr's server was started.
- `wt.ps1`, `wt-ssh.ps1`, `sheep.ico`: Windows Terminal, for a Windows machine that
  SSHes into a herdr one.

## Setup

`pip install pytest ansible-core` (or your package manager), then `pytest -q`. The
ansible tests run against a throwaway `$HOME` with a stub `herdr`; they take ~6 minutes.
