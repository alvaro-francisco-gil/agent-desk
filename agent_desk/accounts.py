"""Which Claude accounts `cs` can start a session on: [accounts] in ~/.config/agent-desk/config.toml.

    [accounts.second]
    token_file = "~/.config/agent-desk/second.json"   # {"token": "..."} from `claude setup-token`

    [accounts.api]
    api_key_file = "~/.config/agent-desk/api.json"    # {"key": "..."}: an Anthropic Console API key

The account Claude is logged into with /login is always offered first, as "login". Any other
account is either a `claude setup-token` token, passed to that one session as
CLAUDE_CODE_OAUTH_TOKEN, or a Console API key, passed as ANTHROPIC_API_KEY with
CLAUDE_CODE_OAUTH_TOKEN removed, so the session bills the Console organisation. Settings,
history, memory and plugins stay shared; only who pays changes. The secret is read from its
file when the session starts and never written into a command line.
"""
from __future__ import annotations

import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent_desk.repos import CONFIG, ConfigError

LOGIN = "login"
KINDS = {"token_file": ("CLAUDE_CODE_OAUTH_TOKEN", "token", "its `claude setup-token` token"),
         "api_key_file": ("ANTHROPIC_API_KEY", "key", "its Console API key as {\"key\": \"...\"}")}


@dataclass(frozen=True)
class Credential:
    """Where an account's secret is, and which kind it is (a key of KINDS)."""
    kind: str
    file: Path


def load(config: Path = CONFIG) -> dict[str, Credential | None]:
    """Account name → its credential, "login" first (None: the /login account)."""
    config = config.expanduser()
    found: dict[str, Credential | None] = {LOGIN: None}
    if not config.is_file():
        return found
    try:
        table = tomllib.loads(config.read_text(encoding="utf-8")).get("accounts", {})
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{config} is not valid TOML: {e}") from e
    for name, entry in table.items():
        if name == LOGIN:
            raise ConfigError(f"{config}: accounts.{LOGIN} is reserved for the /login account")
        given = [kind for kind in KINDS if isinstance(entry, dict) and entry.get(kind)]
        if len(given) != 1:
            raise ConfigError(f"{config}: accounts.{name} needs a token_file or an api_key_file, not both")
        found[name] = Credential(given[0], Path(entry[given[0]]).expanduser())
    return found


def command(name: str, credential: Credential | None, base: str = "claude") -> str:
    """The line typed into the pane to start `base` on this account."""
    if credential is None:
        return base
    variable, field, what = KINDS[credential.kind]
    if not credential.file.is_file():
        raise ConfigError(f"account {name!r}: {credential.file} is missing; store {what} there")
    read = f"jq -r .{field} {shlex.quote(str(credential.file))}"
    start = f'CLAUDE_ACCOUNT={shlex.quote(name)} {variable}="$({read})"'
    if credential.kind == "api_key_file":
        # A token inherited from the shell would win over the key and bill a subscription instead.
        return f"{start} env -u CLAUDE_CODE_OAUTH_TOKEN {base}"
    return f"{start} {base}"
