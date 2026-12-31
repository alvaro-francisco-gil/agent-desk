# agent-desk

Keyboard shortcuts and small tools for running Claude Code sessions in
[herdr](https://herdr.dev), the same way on every machine.

It holds the shortcuts and the tools, never a list of repos: which repos a machine
works on is a file on that machine.

## Install on Linux

Needs [herdr](https://herdr.dev), Claude Code, Python 3.11+, `fzf`, `jq`,
`wl-clipboard` and `ansible-core`. On Ubuntu:

```sh
sudo apt install fzf jq wl-clipboard pipx && pipx install ansible-core && pipx ensurepath
curl -fsSL https://herdr.dev/install.sh | sh
```

[Ghostty](https://ghostty.org) is optional: with it, Alt+R types `/rename `, and `cs`
opens herdr in it. On Ubuntu, `sudo snap install ghostty --classic`, or add
`-e agent_desk_install_ghostty=true` to the install command below to have it do that
(it asks for your password: add `-K`). Then:

```sh
git clone https://github.com/alvaro-francisco-gil/agent-desk ~/agent-desk
cd ~/agent-desk
ansible-playbook -i localhost, -c local install.yml -e '{"agent_desk_repos_folders": ["~/work"]}'
```

`~/work` is wherever your repos are: `cs` (Alt+N in herdr) offers that folder and every
git repo one or two levels inside it. Update with `git pull` and the same command.

What you get in herdr: Alt+N starts Claude in a repo, Alt+P reopens a closed session,
Alt+S parks an agent in a paused list (the backlog: work not finished that you mean to come
back to; the agent keeps running and comes back on restart), Alt+W closes a tab and lands on
the next active agent (for work that is finished), Alt+Enter opens a shell, Alt+Up/Down move between agents. Alt+R types `/rename `
in Ghostty and foot. Claude Code gets a status line and settings defaults, and
compact-moment: from 300K tokens Claude is asked whether this is a good moment to compact
(such as before waiting on background work),
and compacts then with a summary it steers. Claude Code's own compaction near 450K catches
the rest.

On a systemd desktop the herdr server starts at login as a service of its own
(`files/systemd/herdr-server.service`), so running out of memory kills the heavy command and
not every session. A server started over SSH is already outside the desktop's groups. A
Claude started in tmux from a herdr tab no longer takes that tab over: the install hides the
tab's identity from tmux in `~/.config/tmux/tmux.conf`.

### The Omarchy look elsewhere

On a machine without [Omarchy](https://omarchy.org), the install gives Ghostty and herdr
the look they have on Omarchy: Ghostty's config, with the Tokyo Night colours written in
(`files/ghostty/config`), and herdr's theme on the terminal's palette with blue accents
(`files/herdr/omarchy-look.toml`). The colours are fixed; Omarchy's theme switching stays
on Omarchy. A Ghostty config that already exists, or a herdr config with a `[theme]` of its
own, is left alone, and on Omarchy nothing of this is written. The font is JetBrainsMono
Nerd Font; without it Ghostty uses the JetBrains Mono it carries, which looks the same.
Font size 9 suits a high-density screen; raise `font-size` in `~/.config/ghostty/config`
if it reads small.

### A second Claude account

`cs` starts Claude on the account you logged into with `/login`. To also start sessions on
another account, without logging out: sign in as that account once, run `claude setup-token`,
store the token as `{"token": "..."}` in a file only you can read (mode 0600), and name it in
`~/.config/agent-desk/config.toml`:

```toml
[accounts.second]
token_file = "~/.config/agent-desk/second.json"
```

In the Alt+N picker, Enter starts the session on the `/login` account and Alt+2 on `second`
(Alt+3 on a third). `cs <repo> --as second` does the same from a shell. The status line shows
the account's name in magenta after the session name; no name means the `/login` account.
Settings, history, memory and plugins are shared. In Alt+P, Enter reopens a closed session
on the `/login` account and Alt+2… on the others. It lists every closed session, newest
first; type to filter. Sessions another Claude session started (an orchestrator's workers)
are hidden behind the last row, "show hidden helper sessions".

A conversation keeps the account it started on. To move one, open or closed, to another account:

```sh
cs --sessions                          # id, open or closed, repo, name
cs --switch spend-credits --as second  # by name, id or id prefix; `login` is the /login account
cs --switch here --as second           # from inside a session: an agent moving its own conversation
```

An open session's tab closes and the conversation comes back, whole, in a new tab of its repo on
that account. Any agent can run it for any session, its own included.

Where a systemd user manager runs, each session `cs` opens gets its own scope,
`agent-session-<repo>-<id>.scope`, so `systemd-cgls --user` shows what each one uses. To
cap every session, drop a file in `~/.config/systemd/user/agent-session-.scope.d/`, for
example `[Scope]` `MemoryHigh=10G`: it applies to each new session from then on.

### Dictation (F9)

Speak instead of typing, in English and Spanish, with
[voxtype](https://github.com/peteonrails/voxtype) running on the machine itself:

- **F9 held**: talk while it is down; the text is pasted where you are typing.
- **Alt+F9**: start, and again to stop, for a longer one.
- **Shift+F9**: paste the last dictation again where you are typing; your clipboard is kept.

Once, with sudo (Ubuntu 24.04 or later). Download the `.deb` from voxtype's
[releases page](https://github.com/peteonrails/voxtype/releases) into a folder of its own
(about 500 MB), then:

```sh
sudo apt install ~/Downloads/voxtype/voxtype_*_amd64.deb wl-clipboard xclip libnotify-bin libvulkan1 ydotool
sudo usermod -aG input $USER     # F9 held: voxtype watches the key itself
sudo voxtype setup gpu --enable  # with a graphics card; without it, the CPU does the work
```

Then **reboot**. Logging out isn't enough when your user services linger
(`loginctl show-user $USER -p Linger`): voxtype and ydotool keep running without the new
`input` group, so F9 isn't seen and nothing gets pasted.

`ydotool` is how the text arrives on GNOME: voxtype copies the text and presses
Shift+Insert, and GNOME's Wayland doesn't let `wtype` (which voxtype ships with) press
keys. The Ubuntu package brings the `/dev/uinput` rule for the `input` group and a user
service, `ydotool`, that starts at login. A `.deb` path with a `*` that matches nothing
fails with "Unsupported file", so check the download landed first.

Then add `-e agent_desk_dictation=true` to the install command (each time you run it).
It writes `~/.config/voxtype/config.toml` once (your later edits stay), downloads the
model, starts voxtype, and binds Alt+F9 and Shift+F9 as GNOME custom shortcuts.
Shift+F9 presses Shift+Insert through `ydotool` too.
`voxtype doctor` says what is missing when nothing gets typed. A smaller model is quicker
on the CPU: `-e agent_desk_dictation_model=small`
on the first install (later, `voxtype config set whisper.model small`).

## Windows Terminal (SSH into a herdr machine)

Windows Terminal keeps Alt+Enter, Alt+arrows and Alt+Shift+arrows for itself, so herdr
never sees them. In PowerShell on the Windows machine:

```powershell
irm https://raw.githubusercontent.com/alvaro-francisco-gil/agent-desk/main/wt.ps1 | iex
```

It frees those keys, makes Alt+R type `/rename `, and keeps a copy of the old
settings next to `settings.json`. Running it again changes nothing more. Alt+Esc stays
with Windows; in herdr, Ctrl+Space then X closes a pane.

## Open herdr on another machine with one key

```powershell
irm https://raw.githubusercontent.com/alvaro-francisco-gil/agent-desk/main/wt-ssh.ps1 | iex
```

It asks for the SSH target (`user@host`), a name and a key (Win+H by default), then
adds a Windows Terminal profile that runs `herdr` there over SSH, a Start menu shortcut,
and the key, which opens it from anywhere. A key with Win in it runs through
[AutoHotkey](https://www.autohotkey.com), installed with winget when missing; Win+H
takes over Windows voice typing. Everything carries a sheep icon.

## Links open where you are

Agents open links and copy text with `desk`, which looks at which machine you are typing
from at that moment, so nothing has to be switched:

```sh
desk where                       # here, remote <ip>, or away
desk open Default https://example.com file:///home/me/report.html
echo "some text" | desk copy
```

At the herdr machine, links open in its own Chrome (or through `command` under `[links]` in
`~/.config/agent-desk/config.toml`). Over SSH they open in the Chrome of the Windows machine
you are on, in the profile with the same Google account, once its helper is installed (after
`wt-ssh.ps1`):

```powershell
irm https://raw.githubusercontent.com/alvaro-francisco-gil/agent-desk/main/wt-links.ps1 | iex
```

A profile that runs `wsl.exe -d <distro> -- mosh user@host -- bash -lc herdr` works too: the
helper itself always uses Windows' own `ssh`, which needs a key that machine accepts.

The helper connects out over SSH while a herdr window is open; nothing listens on the network
on either machine. Files and `localhost` pages of the herdr machine travel through that
connection. With nobody attached, links wait up to 12 hours and open where you turn up next.

## Credits

`sheep.ico` is the 🐑 from [Twemoji](https://github.com/jdecked/twemoji), © Twitter and
contributors, [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/).

`files/ghostty/config` and `files/herdr/omarchy-look.toml` follow
[Omarchy](https://github.com/omacom/omarchy)'s configs, © David Heinemeier Hansson,
[MIT](https://opensource.org/license/mit). Its Tokyo Night palette comes from
[Tokyo Night](https://github.com/enkia/tokyo-night-vscode-theme) by enkia, MIT.
