"""Keys: where a person's keys are kept, how a reference stands in for one, and what the programs that OpenTeam starts get of the environment."""
import json
import os

import pytest

from openteam.agents import adapters, tools
from openteam.channels.saved import Store
from openteam.system import config, keys, shellenv

FAKES = os.path.join(os.path.dirname(__file__), "fakes")


@pytest.fixture
def keychain(home, tmp_path, monkeypatch):
    """A computer with a keychain and a 1Password command line, both stand-ins."""
    monkeypatch.delenv("OPENTEAM_KEYS", raising=False)
    monkeypatch.setenv("OPENTEAM_SECURITY_BIN", f"{FAKES}/security")
    monkeypatch.setenv("OPENTEAM_OP_BIN", f"{FAKES}/op")
    monkeypatch.setenv("FAKE_KEYCHAIN", str(tmp_path / "keychain"))
    monkeypatch.setenv("FAKE_OP", str(tmp_path / "op"))
    (tmp_path / "op").mkdir()
    monkeypatch.setattr(keys, "_where", lambda: "keychain")
    return tmp_path / "keychain", tmp_path / "op"


def test_a_saved_key_stands_in_no_file_and_a_reference_is_read_where_a_program_starts(keychain):
    items, vault = keychain
    config.home().mkdir(parents=True, exist_ok=True)
    tools._write({"tracker": {"command": "tracker-mcp", "args": [], "env": {"TRACKER_TOKEN": "s3cret value", "FROM_VAULT": "op://Work/Tracker/token"},
                              "headers": {}, "free": False, "about": "", "tools": None, "client": None}})
    saved = (config.home() / "tools.json").read_text()
    assert "s3cret value" not in saved and keys.POINTER in saved and "op://Work/Tracker/token" in saved, "a pointer, and a reference as it was written"
    assert len(list(items.iterdir())) == 1

    (vault / "op:__Work_Tracker_token").write_text("from-1password")
    given, withheld = tools.of_seat(["tracker"], write=True, asks=False)
    assert given["tracker"]["env"] == {"TRACKER_TOKEN": "s3cret value", "FROM_VAULT": "from-1password"} and not withheld
    shown = json.dumps(tools.shown("tracker", tools.known()["tracker"], True))
    assert "s3cret" not in shown and "from-1password" not in shown and "op://" not in shown, "the page never gets a value"

    answer = keys.check("op://Work/Tracker/token")
    assert answer["ok"] and "from-1password" not in json.dumps(answer)
    assert not keys.check("op://Work/Tracker/other")["ok"] and not keys.check("op://x")["ok"] and not keys.check("rm -rf /")["ok"]

    Store("telegram").save(token="123:chat-token", on=True)
    assert "123:chat-token" not in (config.home() / "telegram.json").read_text() and Store("telegram").load()["token"] == "123:chat-token"
    Store("telegram").save(token=None)
    assert len(list(items.iterdir())) == 1, "a token that is forgotten leaves nothing in the keychain"

    for item in items.iterdir():             # the keychain was emptied by somebody
        item.unlink()
    given, withheld = tools.of_seat(["tracker"], write=True, asks=False)
    assert "tracker" in withheld and "not there any more" in withheld["tracker"]


def test_a_service_gets_the_environment_of_the_persons_shell_and_no_variable_of_its_own_build(tmp_path, monkeypatch):
    shell = tmp_path / "shell"
    shell.write_text("#!/bin/sh\nprintf '__OPENTEAM_ENV__'; printf 'PATH=/nvm/bin:/usr/bin\\0NVM_DIR=/nvm\\0OPENTEAM_TOKEN=x\\0HOME=/elsewhere\\0HTTPS_PROXY=http://proxy:3128\\0'; printf '__OPENTEAM_ENV__'\n")
    shell.chmod(0o755)
    for key, value in {"SHELL": str(shell), "PATH": "/usr/bin:/bin", "npm_config_prefix": "/build", "NODE_OPTIONS": "--inspect", "OAUTH_REFRESH_TOKEN": "r", "NPM_TOKEN": "mine"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(shellenv, "_kept", (float("-inf"), {}))
    monkeypatch.setattr(shellenv, "service", lambda: False)
    plain = adapters.clean_env()
    assert plain["PATH"] == "/usr/bin:/bin" and "NVM_DIR" not in plain, "started by a person, it has what that person's Terminal gave it"
    assert plain["NPM_TOKEN"] == "mine" and not {"npm_config_prefix", "NODE_OPTIONS", "OAUTH_REFRESH_TOKEN"} & set(plain)
    monkeypatch.setattr(shellenv, "service", lambda: True)
    started = adapters.clean_env()
    assert started["PATH"] == "/nvm/bin:/usr/bin:/bin" and started["NVM_DIR"] == "/nvm" and started["HTTPS_PROXY"] == "http://proxy:3128"
    assert "OPENTEAM_TOKEN" not in started and started["HOME"] == os.environ["HOME"]
